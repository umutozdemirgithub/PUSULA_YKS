from datetime import timedelta
from test_achievement import env,api
from server.insights import local_today

def payload(**kw):
    return dict(date=local_today().isoformat(),actualMinutes=42,correct=12,wrong=3,blank=1,note='Problemler çalıştım',expectedTaskVersion=0,expectedRecordedAt=None,clientRequestId='task_work_request_01',**kw)

def test_atomic_task_work_and_diary(env):
    coach,outsider,parent,pupil,sid,topic,task=env
    path=f'/api/v1/tasks/{task}/work'; p=payload()
    assert api(parent,'PUT',path,p).status_code==403
    assert api(outsider,'PUT',path,p).status_code==404
    assert api(pupil,'PUT',path,{**p,'actualMinutes':0}).status_code==422
    assert api(pupil,'PUT',path,{**p,'correct':0,'wrong':0,'blank':0,'note':''}).status_code==422
    assert api(pupil,'PUT',path,{**p,'date':(local_today()+timedelta(days=1)).isoformat()}).status_code==422
    assert api(pupil,'PATCH',f'/api/tasks/{task}',{'done':True,'version':0}).status_code==409
    assert not pupil.get('/api/v1/snapshot').json()['tasks'][0]['done']
    r=api(pupil,'PUT',path,p);assert r.status_code==200,r.text
    assert api(pupil,'PUT',path,p).json()==r.json()
    snap=coach.get('/api/v1/snapshot').json();assert not snap['tasks'][0]['done'] and snap['tasks'][0]['reviewStatus']=='submitted'
    assert len(snap['studySessions'])==1 and snap['studySessions'][0]['taskId']==task and snap['studySessions'][0]['minutes']==42
    assert snap['taskResults'][0]['correct']==12
    assert snap['insights'][0]['periods']['week']['recordedMinutes']==42
    assert snap['achievement'][0]['verifiedTopics']==0
    assert api(pupil,'PUT',path,{**p,'clientRequestId':'task_work_request_02','actualMinutes':45}).status_code==409
    assert api(coach,'POST',f'/api/v1/tasks/{task}/review',{'decision':'returned','feedback':'Bir daha kontrol et','expectedTaskVersion':1}).status_code==200
    new={**p,'clientRequestId':'task_work_request_03','actualMinutes':45,'expectedTaskVersion':2,'expectedRecordedAt':snap['taskResults'][0]['recordedAt']}
    assert api(pupil,'PUT',path,new).status_code==200
    snap=coach.get('/api/v1/snapshot').json();assert len(snap['studySessions'])==1 and snap['studySessions'][0]['minutes']==45
    assert api(pupil,'DELETE','/api/v1/study-sessions/'+r.json()['sessionId'],{}).status_code==409
    assert api(pupil,'PUT',f'/api/v1/tasks/{task}/result',{'actualMinutes':50,'correct':1,'wrong':0,'blank':0}).status_code==409
    assert api(coach,'PATCH',f'/api/tasks/{task}',{'done':False,'version':3}).status_code==403
    assert api(coach,'POST',f'/api/v1/tasks/{task}/review',{'decision':'approved','expectedTaskVersion':3}).status_code==200
    snap=coach.get('/api/v1/snapshot').json();assert len(snap['studySessions'])==len(snap['taskResults'])==1 and snap['tasks'][0]['done']

def test_direct_repeat_duration(env):
    coach,_,parent,pupil,sid,topic,task=env
    p={'studentId':sid,'topicId':topic,'date':local_today().isoformat(),'stage':'retention','correct':8,'wrong':1,'blank':1,'actualMinutes':22,'note':'Tekrar yaptım','clientRequestId':'repeat_request_001'}
    path='/api/v1/topic-assessments'
    assert api(parent,'POST',path,p).status_code==403
    r=api(pupil,'POST',path,p);assert r.status_code==201,r.text
    assert api(pupil,'POST',path,p).json()==r.json()
    snap=coach.get('/api/v1/snapshot').json();assert snap['topicAssessments'][0]['actualMinutes']==22
    assert snap['achievement'][0]['verifiedTopics']==0


def test_student_only_workflow(env):
    coach,outsider,parent,pupil,sid,topic,task=env
    work=payload()
    result={k:work[k] for k in ('actualMinutes','correct','wrong','blank','note')}
    repeat={'studentId':sid,'topicId':topic,'date':str(local_today()),'stage':'retention','correct':8,'wrong':2,'blank':0}
    study={'studentId':sid,'date':str(local_today()),'subject':'Matematik','minutes':30}
    for method,path,body in [('PUT',f'/api/v1/tasks/{task}/work',work),('PUT',f'/api/v1/tasks/{task}/result',result),('PATCH',f'/api/tasks/{task}',{'done':True,'version':0}),('POST','/api/v1/topic-assessments',repeat),('POST','/api/v1/study-sessions',study)]:
        assert api(coach,method,path,body).status_code==403,(method,path)
        assert api(outsider,method,path,body).status_code==404,(method,path)
    assert not coach.get('/api/v1/snapshot').json()['tasks'][0]['done']
    assert api(pupil,'PUT',f'/api/v1/tasks/{task}/work',work).status_code==200
    assert api(pupil,'POST','/api/v1/topic-assessments',repeat).status_code==201
    r=api(pupil,'POST','/api/v1/study-sessions',study);assert r.status_code==201
    assert api(coach,'DELETE','/api/v1/study-sessions/'+r.json()['id'],{}).status_code==403
    snap=coach.get('/api/v1/snapshot').json();assert not snap['tasks'][0]['done'] and snap['tasks'][0]['reviewStatus']=='submitted' and snap['taskResults'][0]['correct']==12
    assert len(snap['studySessions'])==2


def test_editable_assistant_cannot_submit_student_work(env):
    coach,_,_,pupil,sid,topic,task=env
    from server import db
    from server.app import hasher,app
    from fastapi.testclient import TestClient
    from test_achievement import PW
    with db.connect(write=True) as c:
        c.execute('INSERT INTO users(id,email,password_hash,role,name,active,created_at) VALUES(?,?,?,?,?,1,?)',('assistant','assistant@example.test',hasher.hash(PW),'assistant','Assistant',db.now()))
        c.execute('INSERT INTO assistant_assignments(assistant_id,coach_id,student_id,can_edit) VALUES(?,?,?,?)',('assistant','owner',sid,1))
    with TestClient(app) as a:
        assert api(a,'POST','/api/auth/login',{'email':'assistant@example.test','password':PW}).status_code==200
        assert api(a,'PUT',f'/api/v1/tasks/{task}/work',payload()).status_code==403
        assert api(a,'PATCH',f'/api/tasks/{task}',{'done':True,'version':0}).status_code==403
        assert api(a,'POST','/api/v1/study-sessions',{'studentId':sid,'date':str(local_today()),'subject':'Matematik','minutes':30}).status_code==403
        assert api(a,'POST','/api/v1/topic-assessments',{'studentId':sid,'topicId':topic,'date':str(local_today()),'stage':'retention','correct':8,'wrong':2,'blank':0}).status_code==403
        assert api(a,'POST','/api/v1/tasks',{'studentId':sid,'date':str(local_today()),'subject':'Matematik','title':'Yetkili plan','minutes':30}).status_code==201
