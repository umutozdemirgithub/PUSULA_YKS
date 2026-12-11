"""v1.3: verified coach actions, transparent evidence, and isolation."""
from datetime import timedelta
from fastapi.testclient import TestClient
import pytest
from server import db
from server.app import app, hasher
from server.insights import local_today

HEADERS={'X-Pusula-Request':'1'}
PASSWORD='ExamplePass!2026'

def req(client,method,path,data=None):
    return client.request(method,path,json=data,headers=HEADERS)

@pytest.fixture
def env(tmp_path,monkeypatch):
    monkeypatch.setattr(db,'DB_PATH',tmp_path/'v13.sqlite')
    db.init_db()
    with db.connect() as cx:
        for owner in ('owner','stranger'):
            cx.execute('INSERT INTO users(id,email,password_hash,role,name,active,created_at) VALUES(?,?,?,?,?,1,?)',
                       (owner,owner+'@example.test',hasher.hash(PASSWORD),'coach',owner,db.now()))
    clients=[]
    def login(email):
        c=TestClient(app);clients.append(c)
        assert req(c,'POST','/api/auth/login',{'email':email,'password':PASSWORD}).status_code==200
        return c
    coach=login('owner@example.test');stranger=login('stranger@example.test')
    def add(name,email):
        r=req(coach,'POST','/api/coach/students',{'name':name,'email':email,'track':'Sayısal'})
        assert r.status_code==201,r.text
        return r.json()
    first=add('Ece Deneme','ece@example.test')
    second=add('Ali Deneme','ali@example.test')
    snap=coach.get('/api/v1/snapshot').json()
    tid=next(t['id'] for t in snap['topics'] if t['examType']=='TYT' and t['subject']=='Matematik')
    yield coach,stranger,login,first,second,tid
    for client in clients:client.close()

def exam(sid,day):
    return {'studentId':sid,'date':day,'type':'TYT',
            'subjects':[{'name':'Türkçe','correct':26,'wrong':2},
                        {'name':'Sosyal','correct':12,'wrong':3},
                        {'name':'Matematik','correct':22,'wrong':5},
                        {'name':'Fen','correct':12,'wrong':3}]}

def test_exam_error_recommendation_and_quick_task_review(env):
    c,other,login,first,second,tid=env
    sid=first['id'];day=local_today().isoformat()
    created=req(c,'POST','/api/v1/exams',exam(sid,day))
    assert created.status_code==201,created.text
    # Total wrong answers MUST NOT imply any specific topic without tagging.
    empty=c.get(f'/api/v1/students/{sid}/decision-support').json()
    assert not empty['hasTopicEvidence'] and not empty['topErrorTopics']
    eid=created.json()['id']
    r=req(c,'PUT',f'/api/v1/exams/{eid}/errors',{'errors':[{'topicId':tid,'wrongCount':2,'blankCount':1}]})
    assert r.status_code==200,r.text
    plan=c.get(f'/api/v1/students/{sid}/decision-support').json()
    assert plan['hasTopicEvidence']
    focus=plan['topErrorTopics'][0]
    assert focus['topicId']==tid and focus['wrongCount']==2 and focus['blankCount']==1
    assert focus['evidenceExams']==1 and focus['suggestedAction']
    quick=req(c,'POST',f'/api/v1/students/{sid}/topics/{tid}/quick-task',{'minutes':30})
    assert quick.status_code==201,quick.text
    task_id=quick.json()['id']
    assert req(c,'POST',f'/api/v1/students/{sid}/topics/{tid}/quick-task',{'minutes':30}).status_code==409
    snap=c.get('/api/v1/snapshot').json()
    assert snap['actionPlans'][0]['studentId']==sid or len(snap['actionPlans'])==2
    assert any(t['id']==task_id and t['topicId']==tid for t in snap['tasks'])
    assert req(c,'POST','/api/auth/activate',{'email':'ece@example.test','invitation':first['invitation'],'password':PASSWORD}).status_code==200
    pupil=login('ece@example.test')
    work={'date':day,'actualMinutes':30,'correct':8,'wrong':2,'blank':0,'expectedTaskVersion':0}
    completed=req(pupil,'PUT',f'/api/v1/tasks/{task_id}/work',work)
    assert completed.status_code==200,completed.text
    updated=c.get(f'/api/v1/students/{sid}/decision-support').json()
    rec=next(t for t in updated['topicRecommendations'] if t['topicId']==tid)
    assert rec['status']=='missing' and rec['nextReview'] is None
    assert rec['completedTasks']==0 and rec['hasPendingTask']
    assert req(c,'POST',f'/api/v1/tasks/{task_id}/review',{'decision':'approved','expectedTaskVersion':1}).status_code==200
    rec=next(t for t in c.get(f'/api/v1/students/{sid}/decision-support').json()['topicRecommendations'] if t['topicId']==tid)
    assert rec['completedTasks']==1 and not rec['hasPendingTask']
    # Replaying same version / completing does not advance a topic to mastered.
    assert req(c,'PATCH',f'/api/tasks/{task_id}',{'done':True,'version':0}).status_code==403
    assert req(pupil,'PUT',f'/api/v1/tasks/{task_id}/work',work).status_code==409
    with db.connect() as cx:
        assert cx.execute('SELECT status FROM student_topics WHERE student_id=? AND topic_id=?',(sid,tid)).fetchone()['status']=='missing'

def test_study_session_topic_link_and_student_permissions(env):
    c,other,login,first,second,tid=env
    sid=first['id'];day=local_today().isoformat()
    # A student can record their own work, but not create tasks.
    assert req(c,'POST','/api/auth/activate',{'email':'ece@example.test','invitation':first['invitation'],'password':PASSWORD}).status_code==200
    pupil=login('ece@example.test')
    assert req(c,'PUT',f'/api/v1/students/{sid}/topics/{tid}',{'status':'missing'}).status_code==200
    ok=req(pupil,'POST','/api/v1/study-sessions',{'studentId':sid,'date':day,'subject':'Matematik',
                                                  'minutes':42,'note':'Hazırlık','topicId':tid})
    assert ok.status_code==201,ok.text
    snap=pupil.get('/api/v1/snapshot').json()
    assert any(x['topicId']==tid for x in snap['studySessions'])
    assert next(x['status'] for x in snap['studentTopics'] if x['topicId']==tid)=='missing'
    assert 'todayWorkspace' not in snap and 'actionPlans' in snap
    assert pupil.get(f'/api/v1/students/{sid}/decision-support').status_code==200
    assert pupil.get(f'/api/v1/students/{second["id"]}/decision-support').status_code==404
    assert req(pupil,'POST',f'/api/v1/students/{sid}/topics/{tid}/quick-task',{}).status_code==403
    assert other.get(f'/api/v1/students/{sid}/decision-support').status_code==404
    bad=req(pupil,'POST','/api/v1/study-sessions',{'studentId':sid,'date':day,'subject':'Türkçe','minutes':12,'topicId':tid})
    assert bad.status_code==422

def test_bulk_atomic_isolation_and_daily_workspace(env):
    c,other,login,first,second,tid=env
    day=local_today().isoformat()
    data={'studentIds':[first['id'],second['id']],'date':day,'subject':'Matematik',
          'title':'Problemler test seti','minutes':45,'questionGoal':25,'kind':'practice','priority':'high'}
    resp=req(c,'POST','/api/v1/coach/tasks/bulk',data)
    assert resp.status_code==201 and resp.json()['count']==2
    bad=req(c,'POST','/api/v1/coach/tasks/bulk',{**data,'studentIds':[first['id'],'foreign']})
    assert bad.status_code==404
    dup=req(c,'POST','/api/v1/coach/tasks/bulk',{**data,'studentIds':[first['id'],first['id']]})
    assert dup.status_code==422
    assert other.get('/api/v1/coach/today').json()['evaluatedStudents']==0
    with db.connect() as cx:
        assert cx.execute('SELECT count(*) FROM tasks').fetchone()[0]==2
        cx.execute('UPDATE tasks SET date=? WHERE student_id=?',((local_today()-timedelta(days=2)).isoformat(),first['id']))
    work=c.get('/api/v1/coach/today').json()
    assert work['evaluatedStudents']==2
    assert any(x['studentId']==first['id'] and x['overdueTasks']>=1 for x in work['items'])
    assert 'todayWorkspace' in c.get('/api/v1/snapshot').json()

def test_study_schema_migrates_nondestructively(tmp_path,monkeypatch):
    monkeypatch.setattr(db,'DB_PATH',tmp_path/'old.sqlite')
    db.init_db()
    with db.connect() as cx:
        cx.execute('ALTER TABLE study_sessions DROP COLUMN topic_id')
        cx.execute('PRAGMA user_version=10001')
        cx.execute('INSERT INTO users(id,email,role,name,active,created_at) VALUES(?,?,?,?,1,?)',
                   ('retained','retained@example.test','coach','Kayıtlı Koç',db.now()))
    db.init_db()
    with db.connect() as cx:
        assert 'topic_id' in {r['name'] for r in cx.execute('PRAGMA table_info(study_sessions)')}
        assert cx.execute('SELECT name FROM users WHERE id="retained"').fetchone()['name']=='Kayıtlı Koç'
        assert cx.execute('PRAGMA user_version').fetchone()[0]==10015
