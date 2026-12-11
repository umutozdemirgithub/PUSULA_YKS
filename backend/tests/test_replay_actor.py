from test_achievement import env

def test_replay_actor_guard(env):
    coach,*_=env
    me=coach.get('/api/auth/me').json()['user']
    assert coach.get('/api/v1/snapshot',headers={'X-Pusula-Replay-Actor':me['id']}).status_code==409
    assert coach.get('/api/v1/snapshot',headers={'X-Pusula-Replay-Actor':'different'}).status_code==409
    assert coach.get('/api/v1/snapshot').status_code==200

def test_replay_four_student_operations(env):
    from server.insights import local_today
    from server.app import SUBJECTS
    coach,outsider,parent,pupil,sid,topic,task=env
    actor=pupil.get('/api/auth/me').json()['user']['id'];day=str(local_today());head={'X-Pusula-Request':'1','X-Pusula-Replay-Actor':actor}
    data=[('PUT',f'/api/v1/tasks/{task}/work',{'date':day,'actualMinutes':35,'correct':10,'wrong':2,'blank':0,'expectedTaskVersion':0},200),('POST','/api/v1/study-sessions',{'studentId':sid,'date':day,'subject':'Matematik','minutes':20},201),('POST','/api/v1/topic-assessments',{'studentId':sid,'date':day,'topicId':topic,'stage':'initial','correct':8,'wrong':2,'blank':0},201),('POST','/api/v1/exams',{'studentId':sid,'date':day,'type':'TYT','examName':'Offline QA','subjects':[{'name':name,'correct':1,'wrong':0} for name,_ in SUBJECTS['TYT']]},201)]
    for i,(method,path,body,code) in enumerate(data):
        body={**body,'clientRequestId':f'offline_replay_qa_{i:03d}'}
        assert coach.request(method,path,json=body,headers=head).status_code==409
        assert parent.request(method,path,json=body,headers=head).status_code==409
        r=pupil.request(method,path,json=body,headers=head);assert r.status_code==code,r.text
        r2=pupil.request(method,path,json=body,headers=head);assert r2.status_code==code and r2.json()==r.json()
    snap=coach.get('/api/v1/snapshot').json()
    assert len(snap['taskResults'])==1 and len(snap['studySessions'])==2 and len(snap['topicAssessments'])==1
    assert len(snap['examSubmissions'])==1 and len(snap['exams'])==0 and snap['tasks'][0]['reviewStatus']=='submitted'
