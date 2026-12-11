"""Behavioral acceptance: transactional rollback, persistent throttling, production policy, evidence renewal."""
from datetime import timedelta, datetime, timezone
import json
import pytest
from fastapi.testclient import TestClient
from server import db
from server.app import app
import server.app as app_module
from test_achievement import legacy_completed_task, env, api, local_today, PW
from test_qa_academic import assess, verify, status


def test_transaction_rolls_back_every_statement(env):
    c,_,_,_,sid,_,_=env
    with pytest.raises(RuntimeError):
        with db.connect(write=True) as conn:
            conn.execute('UPDATE students SET name=? WHERE id=?',('Not committed',sid))
            conn.execute('DELETE FROM tasks WHERE student_id=?',(sid,))
            raise RuntimeError('fault injected')
    snap=c.get('/api/v1/snapshot').json()
    assert snap['students'][0]['name']!='Not committed'
    assert len(snap['tasks'])==1


def test_rate_limit_persists_across_clients(env):
    for _ in range(8):
        with TestClient(app) as c:
            assert api(c,'POST','/api/auth/login',{'email':'wrong@example.test','password':'bad'}).status_code==401
    with TestClient(app) as c:
        assert api(c,'POST','/api/auth/login',{'email':'wrong@example.test','password':'bad'}).status_code==429
    with db.connect() as conn:
        assert conn.execute('SELECT max(attempts) FROM login_limits').fetchone()[0]==8


def test_production_https_and_secure_cookie(env,monkeypatch):
    monkeypatch.setattr(app_module,'PRODUCTION',True)
    monkeypatch.setattr(app_module,'COOKIE_SECURE',True)
    with TestClient(app) as c:
        assert c.get('/api/health').status_code==400
    with TestClient(app,base_url='https://testserver') as c:
        r=api(c,'POST','/api/auth/login',{'email':'owner@example.test','password':PW})
        assert r.status_code==200
        assert 'Secure' in r.headers['set-cookie'] and 'HttpOnly' in r.headers['set-cookie']
        assert r.headers['strict-transport-security']=='max-age=31536000'
        assert c.post('/api/auth/logout',headers={'X-Pusula-Request':'1','Origin':'http://testserver'}).status_code==403
    monkeypatch.setattr(app_module,'COOKIE_SECURE',False)
    with pytest.raises(RuntimeError,match='Secure cookie'):
        with TestClient(app):pass


def test_reopen_archive_and_recompletion(env):
    c,_,_,p,s,t,task=env
    body={'correct':10,'wrong':0,'blank':0,'actualMinutes':15,'date':str(local_today()),'expectedTaskVersion':0}
    assert api(p,'PUT',f'/api/v1/tasks/{task}/work',body).status_code==200
    assert api(c,'POST',f'/api/v1/tasks/{task}/review',{'decision':'returned','feedback':'Düzelt','expectedTaskVersion':1}).status_code==200
    snap=c.get('/api/v1/snapshot').json()
    assert api(p,'PUT',f'/api/v1/tasks/{task}/work',{**body,'correct':11,'expectedTaskVersion':2,'expectedRecordedAt':snap['taskResults'][0]['recordedAt']}).status_code==200
    assert api(c,'POST',f'/api/v1/tasks/{task}/review',{'decision':'approved','expectedTaskVersion':3}).status_code==200
    with db.connect() as conn:
        old=json.loads(conn.execute('SELECT payload_json FROM task_result_history WHERE task_id=?',(task,)).fetchone()[0]);assert old['correct']==10 and old['studySession']['minutes']==15


def test_new_cycle_after_weak_test(env):
    c,_,_,p,s,t,_=env
    for stage,days,n in [('initial',12,9),('retention',9,8)]: assert assess(p,s,t,stage,days,n).status_code==201
    assert verify(c,s,t).status_code==200
    assert assess(p,s,t,'retention',8,4).status_code==201
    assert status(c,t)==('review',0)
    assert assess(p,s,t,'retention',6,9).status_code==201
    assert verify(c,s,t).status_code==409
    for stage,days,n in [('initial',5,9),('retention',2,8)]: assert assess(p,s,t,stage,days,n).status_code==201
    assert verify(c,s,t).status_code==200
    assert status(c,t)==('mastered',1)


def test_reset_allows_only_new_dates(env):
    c,_,_,p,s,t,_=env
    assert api(c,'PUT',f'/api/v1/students/{s}/topics/{t}',{'status':'missing','priority':'high'}).status_code==200
    with db.connect(write=True) as conn:
        reset=(datetime.now(timezone.utc)-timedelta(days=10)).isoformat()
        conn.execute('UPDATE topic_evidence_resets SET reset_at=? WHERE student_id=? AND topic_id=?',(reset,s,t))
    assert assess(p,s,t,'initial',8,9).status_code==201
    assert assess(p,s,t,'retention',5,8).status_code==201
    assert verify(c,s,t).status_code==200


def test_legacy_future_exam_rejected(env):
    c,_,_,p,s,t,_=env
    r=api(c,'POST','/api/coach/exams',{'studentId':s,'date':(local_today()+timedelta(days=1)).isoformat(),'type':'TYT','subjects':[{'name':n,'correct':1,'wrong':0} for n in ['Türkçe','Sosyal','Matematik','Fen']]})
    assert r.status_code==422


def test_old_approval_migration_is_revalidated(env):
    c,_,_,p,s,t,_=env
    assert assess(p,s,t,'initial',6,9).status_code==201
    assert assess(p,s,t,'retention',3,8).status_code==201
    assert verify(c,s,t).status_code==200
    with db.connect(write=True) as conn:
        v=conn.execute('SELECT second_assessment_id FROM topic_verifications').fetchone()[0]
        conn.execute('UPDATE topic_assessments SET correct=1,wrong=9 WHERE id=?',(v,))
        conn.execute('PRAGMA user_version=10003')
    db.init_db()
    assert status(c,t)==('review',0)
    with db.connect() as conn:
        assert conn.execute('SELECT count(*) FROM topic_assessments').fetchone()[0]==2


def test_backup_and_restore_preserve_records(env,tmp_path,monkeypatch):
    import sqlite3
    from manage import copy_database,check_copy
    c,_,_,_,sid,_,_=env
    backup=tmp_path/'backup.sqlite';restored=tmp_path/'restored.sqlite'
    with db.connect() as source:
        copy_database(source,backup)
        with pytest.raises(FileExistsError):copy_database(source,backup)
    with sqlite3.connect(backup) as source:copy_database(source,restored)
    with sqlite3.connect(restored) as target:
        check_copy(target)
        assert target.execute('SELECT id FROM students').fetchone()[0]==sid
        assert target.execute('SELECT count(*) FROM tasks').fetchone()[0]==1


def test_concurrent_task_version_consistency(env):
    from concurrent.futures import ThreadPoolExecutor
    c,_,_,p,s,t,task=env
    def update(_):
        with TestClient(app) as client:
            client.cookies.update(p.cookies)
            return api(client,'PUT',f'/api/v1/tasks/{task}/work',{'date':local_today().isoformat(),'actualMinutes':15,'correct':10,'wrong':0,'blank':0,'expectedTaskVersion':0}).status_code
    with ThreadPoolExecutor(max_workers=8) as pool:results=list(pool.map(update,range(8)))
    assert results.count(200)==1 and results.count(409)==7
    assert c.get('/api/v1/snapshot').json()['achievement'][0]['completedTasks']==0
    assert api(c,'POST',f'/api/v1/tasks/{task}/review',{'decision':'approved','expectedTaskVersion':1}).status_code==200
    assert c.get('/api/v1/snapshot').json()['achievement'][0]['completedTasks']==1


def test_late_backdated_failure_cannot_be_hidden(env):
    c,_,_,p,s,t,_=env
    assert assess(p,s,t,'initial',6,9).status_code==201
    assert assess(p,s,t,'initial',9,2).status_code==201
    assert assess(p,s,t,'retention',2,8).status_code==201
    assert verify(c,s,t).status_code==409
