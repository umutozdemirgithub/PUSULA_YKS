from test_achievement import legacy_completed_task, env,api,local_today
from concurrent.futures import ThreadPoolExecutor
from fastapi.testclient import TestClient
from server.app import app
from server import db

def req_id(n):return f'release_request_{n:08d}'
def test_create_replay_and_conflict(env):
    coach,other,parent,pupil,sid,tid,task=env
    body={'studentId':sid,'date':str(local_today()),'subject':'Matematik','minutes':30,'clientRequestId':req_id(1)}
    a=api(pupil,'POST','/api/v1/study-sessions',body)
    b=api(pupil,'POST','/api/v1/study-sessions',body)
    assert a.status_code==b.status_code==201 and a.json()==b.json()
    assert api(pupil,'POST','/api/v1/study-sessions',{**body,'minutes':45}).status_code==409
    assert api(other,'POST','/api/v1/study-sessions',body).status_code==404
    assert api(parent,'POST','/api/v1/study-sessions',body).status_code==403
    with db.connect() as c: assert c.execute('SELECT count(*) FROM study_sessions WHERE id=?',(a.json()['id'],)).fetchone()[0]==1

def test_task_create_concurrent_replay(env):
    coach,other,parent,pupil,sid,tid,task=env
    body={'studentId':sid,'date':str(local_today()),'subject':'Matematik','title':'Kuyruk görevi','minutes':30,'clientRequestId':req_id(2)}
    def send(_):
        with TestClient(app) as c:
            c.cookies.update(coach.cookies); res=api(c,'POST','/api/v1/tasks',body); return res.status_code,res.json()
    with ThreadPoolExecutor(8) as pool: results=list(pool.map(send,range(8)))
    assert all(status==201 and payload==results[0][1] for status,payload in results)
    assert api(coach,'POST','/api/v1/tasks',{**body,'title':'different'}).status_code==409
    with db.connect() as c: assert c.execute('SELECT count(*) FROM tasks WHERE title=?',('Kuyruk görevi',)).fetchone()[0]==1

def test_exam_replay_and_operation_scope(env):
    coach,other,parent,pupil,sid,tid,task=env
    body={'studentId':sid,'date':str(local_today()),'type':'TYT','subjects':[{'name':n,'correct':10,'wrong':1} for n in ['Türkçe','Sosyal','Matematik','Fen']],'clientRequestId':req_id(3)}
    a=api(coach,'POST','/api/v1/exams',body); b=api(coach,'POST','/api/v1/exams',body)
    assert a.status_code==b.status_code==201 and a.json()==b.json()
    assert api(coach,'POST','/api/v1/tasks',{'studentId':sid,'date':str(local_today()),'subject':'Matematik','title':'Görev','minutes':30,'clientRequestId':req_id(3)}).status_code==409
    assert api(other,'POST','/api/v1/exams',body).status_code==404

def test_legacy_toggle_cannot_change_submitted_work(env):
    coach,other,parent,pupil,sid,tid,task=env
    path=f'/api/tasks/{task}'
    body={'done':False,'version':0,'clientRequestId':req_id(4)}
    assert api(coach,'PATCH',path,body).status_code==403
    work={'date':str(local_today()),'actualMinutes':20,'correct':8,'wrong':2,'blank':0,'expectedTaskVersion':0,'clientRequestId':req_id(5)}
    assert api(pupil,'PUT',f'/api/v1/tasks/{task}/work',work).status_code==200
    assert api(coach,'PATCH',path,body).status_code==403
    assert api(other,'PATCH',path,body).status_code==404
    with db.connect() as c: assert tuple(c.execute('SELECT done,version,review_status FROM tasks WHERE id=?',(task,)).fetchone())==(0,1,'submitted')

def test_result_replay_and_conflict(env):
    coach,other,parent,pupil,sid,tid,task=env
    path=f'/api/v1/tasks/{task}/work'; body={'date':str(local_today()),'correct':8,'wrong':2,'blank':0,'actualMinutes':20,'expectedTaskVersion':0,'expectedRecordedAt':None,'clientRequestId':req_id(6)}
    a=api(pupil,'PUT',path,body);assert a.status_code==200,a.text
    assert api(pupil,'PUT',path,body).json()==a.json()
    assert api(pupil,'PUT',path,{**body,'clientRequestId':req_id(7)}).status_code==409
    assert api(coach,'PUT',path,body).status_code==403
    assert api(pupil,'PUT',path,{**body,'correct':6}).status_code==409
    assert api(coach,'POST',f'/api/v1/tasks/{task}/review',{'decision':'approved','expectedTaskVersion':1}).status_code==200
    assert api(pupil,'PUT',path,body).json()==a.json()
    with db.connect() as c: assert c.execute('SELECT correct FROM task_results WHERE task_id=?',(task,)).fetchone()[0]==8
    assert api(parent,'PUT',path,body).status_code==403

def test_preview_scoped_and_not_cached(env):
    coach,other,parent,pupil,sid,tid,task=env
    path=f'/api/v1/students/{sid}/report.pdf?period=week&preview=true'
    res=parent.get(path);assert res.status_code==200
    assert res.headers['content-disposition'].startswith('inline;')
    assert res.headers['cache-control']=='no-store' and res.content.startswith(b'%PDF')
    assert other.get(path).status_code==404


def test_meeting_motivation_replay(env):
    coach,other,parent,pupil,sid,tid,task=env
    for path,body in [('/api/v1/meetings',{'studentId':sid,'date':str(local_today()),'time':'17:00','topic':'Görüşme','clientRequestId':req_id(8)}),('/api/v1/motivation',{'studentId':sid,'message':'Planı değerlendir','clientRequestId':req_id(9)})]:
        a=api(coach,'POST',path,body);b=api(coach,'POST',path,body)
        assert a.status_code==b.status_code==201 and a.json()==b.json()
        assert api(other,'POST',path,body).status_code==404
        assert api(parent,'POST',path,body).status_code==403

def test_receipt_schema_upgrade(tmp_path,monkeypatch):
    monkeypatch.setattr(db,'DB_PATH',tmp_path/'upgrade.sqlite')
    db.init_db()
    with db.connect(write=True) as c:
        c.execute('DROP TABLE operation_receipts');c.execute('PRAGMA user_version=10004')
    db.init_db()
    with db.connect() as c:
        assert c.execute('PRAGMA user_version').fetchone()[0]==10015
        assert c.execute("SELECT name FROM sqlite_master WHERE name='operation_receipts'").fetchone()[0]=='operation_receipts'
        assert c.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
