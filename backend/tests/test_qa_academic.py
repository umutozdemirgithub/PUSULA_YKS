from test_achievement import legacy_completed_task, env, api, local_today, timedelta
from server import db
from concurrent.futures import ThreadPoolExecutor
from fastapi.testclient import TestClient
from server.app import app

def assess(c,s,t,stage,days,correct):
 return api(c,'POST','/api/v1/topic-assessments',{'studentId':s,'topicId':t,'stage':stage,'date':(local_today()-timedelta(days=days)).isoformat(),'correct':correct,'wrong':10-correct,'blank':0})
def verify(c,s,t):return api(c,'POST',f'/api/v1/students/{s}/topics/{t}/verify',{})
def status(c,t):
 x=c.get('/api/v1/snapshot').json();return next(r['status'] for r in x['studentTopics'] if r['topicId']==t),x['achievement'][0]['verifiedTopics']
def test_low_after_approval(env):
 c,_,_,p,s,t,_=env
 assert assess(p,s,t,'initial',6,9).status_code==201
 assert assess(p,s,t,'retention',3,8).status_code==201
 assert verify(c,s,t).status_code==200
 assert assess(p,s,t,'retention',0,4).status_code==201
 print('low after approval',status(c,t)); assert status(c,t)==('review',0)
def test_reopen_preserves_evidence(env):
 c,_,_,p,s,t,task=env
 assert api(p,'PUT',f'/api/v1/tasks/{task}/work',{'correct':10,'wrong':0,'blank':0,'actualMinutes':15,'date':str(local_today()),'expectedTaskVersion':0}).status_code==200
 assert api(c,'POST',f'/api/v1/tasks/{task}/review',{'decision':'returned','feedback':'Tekrar kontrol et','expectedTaskVersion':1}).status_code==200
 assert api(c,'DELETE',f'/api/coach/tasks/{task}',{}).status_code==409
 a=c.get('/api/v1/snapshot').json()['achievement'][0];assert a['tasksWithEvidence']==1 and a['completedTasks']==0 and a['reportedQuestions']==10 and a['reportedTaskMinutes']==15
def test_old_initial_after_failure(env):
 c,_,_,p,s,t,_=env
 for stage,days,correct in [('initial',8,9),('initial',6,2),('retention',0,8)]:assert assess(p,s,t,stage,days,correct).status_code==201
 r=verify(c,s,t);print('old initial after failure',r.status_code);assert r.status_code==409

def test_future_exam(env):
 c,_,_,p,s,t,_=env
 r=api(c,'POST','/api/v1/exams',{'studentId':s,'date':(local_today()+timedelta(days=365)).isoformat(),'type':'TYT','subjects':[{'name':n,'correct':1,'wrong':0} for n in ['Türkçe','Sosyal','Matematik','Fen']]});print('future exam',r.status_code);assert r.status_code==422

def test_backdated_evidence_after_reset(env):
 c,_,_,p,s,t,_=env
 assert api(c,'PUT',f'/api/v1/students/{s}/topics/{t}',{'status':'missing','priority':'high'}).status_code==200
 assert assess(p,s,t,'initial',30,9).status_code==201
 assert assess(p,s,t,'retention',25,8).status_code==201
 r=verify(c,s,t);print('backdated after reset',r.status_code);assert r.status_code==409
