from datetime import timedelta
from test_achievement import env,api
from server.insights import local_today
from server import db

def test_unified_task_evidence_and_auto_repeat(env):
    coach,outsider,parent,pupil,sid,topic,_=env
    day=local_today()-timedelta(days=3)
    body=dict(studentId=sid,date=str(day),subject='Matematik',title='Eksik konu çalışması',minutes=40,questionGoal=20,topicId=topic,kind='practice',workflowType='missing',autoRepeat=True,clientRequestId='unified_create_0001')
    path='/api/v1/tasks'
    assert api(pupil,'POST',path,body).status_code==403
    assert api(outsider,'POST',path,body).status_code==404
    r=api(coach,'POST',path,body);assert r.status_code==201,r.text
    tid=r.json()['id'];assert api(coach,'POST',path,body).json()==r.json()
    snap=pupil.get('/api/v1/snapshot').json();assert any(t['topicId']==topic and t['status']=='missing' for t in snap['studentTopics'])
    work=dict(date=str(day),actualMinutes=40,correct=17,wrong=2,blank=1,note='Konu çalıştım',expectedTaskVersion=0,expectedRecordedAt=None,clientRequestId='unified_work_0001')
    path=f'/api/v1/tasks/{tid}/work'
    assert api(coach,'PUT',path,work).status_code==403
    assert api(pupil,'PUT',path,{**work,'correct':0,'wrong':0,'blank':0}).status_code==422
    assert api(pupil,'POST','/api/v1/topic-assessments',dict(studentId=sid,topicId=topic,date=str(day),stage='initial',correct=17,wrong=2,blank=1)).status_code==409
    r=api(pupil,'PUT',path,work);assert r.status_code==200,r.text
    assert api(pupil,'PUT',path,work).json()==r.json()
    snap=pupil.get('/api/v1/snapshot').json();assert not snap['topicAssessments'] and len(snap['studySessions'])==1
    review=f'/api/v1/tasks/{tid}/review'
    assert api(coach,'POST',review,dict(decision='approved',expectedTaskVersion=1)).status_code==200
    snap=pupil.get('/api/v1/snapshot').json();assert len(snap['topicAssessments'])==1 and snap['topicAssessments'][0]['taskId']==tid
    repeat=[t for t in snap['tasks'] if t.get('workflowType')=='repeat'];assert len(repeat)==1
    t=repeat[0];assert t['date']==str(local_today())
    path=f"/api/v1/tasks/{t['id']}/work"
    work={**work,'date':str(local_today()),'correct':16,'wrong':4,'blank':0,'clientRequestId':'unified_repeat_0001'}
    assert api(pupil,'PUT',path,{**work,'date':str(day)}).status_code==422
    r=api(pupil,'PUT',path,work);assert r.status_code==200,r.text
    assert api(coach,'POST',f"/api/v1/tasks/{t['id']}/review",dict(decision='approved',expectedTaskVersion=1)).status_code==200
    snap=pupil.get('/api/v1/snapshot').json();assert len(snap['topicAssessments'])==len(snap['studySessions'])==2 and not snap['topicVerifications']
    r=api(coach,'POST',f'/api/v1/students/{sid}/topics/{topic}/verify',{});assert r.status_code==200,r.text
    assert pupil.get('/api/v1/snapshot').json()['studentTopics'][0]['status']=='mastered'

def test_unified_weak_auto_approval_and_rollback(env):
    coach,_,_,pupil,sid,topic,_=env
    body=dict(studentId=sid,date=str(local_today()),subject='Matematik',title='Eksik konu',minutes=40,questionGoal=20,topicId=topic,kind='practice',workflowType='missing',autoRepeat=True,approvalMode='direct')
    assert api(coach,'POST','/api/v1/tasks',{**body,'topicId':None}).status_code==422
    r=api(coach,'POST','/api/v1/tasks',body);assert r.status_code==201,r.text
    tid=r.json()['id']
    p=dict(date=str(local_today()),actualMinutes=40,correct=12,wrong=8,blank=0,note='',expectedTaskVersion=0,expectedRecordedAt=None)
    r=api(pupil,'PUT',f'/api/v1/tasks/{tid}/work',p);assert r.status_code==200,r.text
    s=pupil.get('/api/v1/snapshot').json();assert len(s['topicAssessments'])==1 and s['studentTopics'][0]['status']=='learning'
    assert not any(t.get('workflowType')=='repeat' for t in s['tasks'])

def test_unified_schema_migration_preserves_history(env):
    coach,_,_,pupil,sid,topic,task=env
    work=dict(date=str(local_today()),actualMinutes=30,correct=9,wrong=1,blank=0,note='Önceki çalışma',expectedTaskVersion=0,expectedRecordedAt=None)
    assert api(pupil,'PUT',f'/api/v1/tasks/{task}/work',work).status_code==200
    before=pupil.get('/api/v1/snapshot').json()
    with db.connect(write=True) as c:
        c.execute('DROP TABLE task_workflows');c.execute('PRAGMA user_version=10010')
    db.init_db();db.init_db()
    after=pupil.get('/api/v1/snapshot').json()
    for key in ('tasks','taskResults','studySessions','topicAssessments'):assert before[key]==after[key]
    with db.connect() as c:
        assert c.execute('PRAGMA user_version').fetchone()[0]==10015
        assert c.execute('PRAGMA foreign_key_check').fetchall()==[]
        assert c.execute('PRAGMA integrity_check').fetchone()[0]=='ok'

def test_unified_clone_preserves_type_not_results(env):
    coach,_,_,pupil,sid,topic,_=env
    today=local_today();body=dict(studentId=sid,date=str(today),subject='Matematik',title='Birleşik konu',minutes=40,questionGoal=20,topicId=topic,kind='practice',workflowType='missing',autoRepeat=True)
    r=api(coach,'POST','/api/v1/tasks',body);assert r.status_code==201,r.text
    tid=r.json()['id'];assert api(pupil,'PUT',f'/api/v1/tasks/{tid}/work',dict(date=str(today),actualMinutes=40,correct=17,wrong=2,blank=1,expectedTaskVersion=0,expectedRecordedAt=None)).status_code==200
    path='/api/v1/coaching/clone-week';params=dict(studentId=sid,sourceWeek=str(today-timedelta(days=today.weekday())),targetWeek=str(today-timedelta(days=today.weekday())+timedelta(days=7)))
    r=api(coach,'POST',path,params);assert r.status_code==200,r.text
    snap=pupil.get('/api/v1/snapshot').json();copies=[t for t in snap['tasks'] if t.get('workflowType')=='missing' and t['id']!=tid];assert len(copies)==1 and copies[0]['autoRepeat'] and not copies[0]['done']
    assert len(snap['studySessions'])==1 and len(snap['taskResults'])==1 and not snap['topicAssessments']
    assert api(coach,'POST',path,params).json()['created']==0
