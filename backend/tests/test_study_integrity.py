from datetime import timedelta
from test_achievement import env, api
from server.insights import local_today

def test_unassigned_study_cannot_open_topic_or_measurement(env):
    coach,other,parent,pupil,sid,topic,task=env
    t=next(x for x in coach.get('/api/v1/snapshot').json()['topics'] if x['id']!=topic and x['subject']=='Matematik')
    tid=t['id']; day=str(local_today())
    study={'studentId':sid,'topicId':tid,'date':day,'subject':t['subject'],'minutes':15,'clientRequestId':'unassigned_study_test_1'}
    measure={'studentId':sid,'topicId':tid,'date':day,'stage':'initial','correct':8,'wrong':2,'blank':0}
    assert api(pupil,'POST','/api/v1/study-sessions',study).status_code==403
    assert api(pupil,'POST','/api/v1/topic-assessments',measure).status_code==403
    snap=pupil.get('/api/v1/snapshot').json()
    assert not snap['studySessions'] and not snap['studentTopics'] and not snap['topicAssessments']
    assert api(coach,'PUT',f'/api/v1/students/{sid}/topics/{tid}',{'status':'missing','priority':'high','notes':'coach note'}).status_code==200
    assert api(pupil,'POST','/api/v1/study-sessions',study).status_code==201
    assert api(pupil,'POST','/api/v1/study-sessions',study).status_code==201
    snap=coach.get('/api/v1/snapshot').json()
    assert len(snap['studySessions'])==1
    row=next(x for x in snap['studentTopics'] if x['topicId']==tid)
    assert (row['status'],row['priority'],row['notes'])==('missing','high','coach note')
    assert api(pupil,'POST','/api/v1/topic-assessments',measure).status_code==201

def test_study_date_and_task_only_assignment(env):
    coach,other,parent,pupil,sid,topic,task=env
    day=local_today(); base={'studentId':sid,'subject':'Matematik','minutes':15}
    assert api(pupil,'POST','/api/v1/study-sessions',{**base,'date':str(day+timedelta(days=1))}).status_code==422
    assert api(pupil,'POST','/api/v1/study-sessions',{**base,'topicId':topic,'date':str(day+timedelta(days=1))}).status_code==422
    assert not pupil.get('/api/v1/snapshot').json()['studySessions']
    assert api(pupil,'POST','/api/v1/study-sessions',{**base,'date':str(day)}).status_code==201
    assert api(pupil,'POST','/api/v1/study-sessions',{**base,'topicId':topic,'date':str(day)}).status_code==201
    assert len(pupil.get('/api/v1/snapshot').json()['studySessions'])==2
    assert api(coach,'POST','/api/v1/tasks',{'studentId':sid,'date':str(day+timedelta(days=7)),'subject':'Matematik','title':'Gelecek plan','minutes':20}).status_code==201
