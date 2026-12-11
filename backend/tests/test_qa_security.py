from test_achievement import env,api,local_today,PW
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from fastapi.testclient import TestClient
from server.app import app,hasher
from server import db

def test_concurrent_invite(env,monkeypatch):
 c,_,_,_,_,_,_=env
 s=api(c,'POST','/api/coach/students',{'name':'Race Student','email':'race@example.test','track':'Sayısal'}).json()
 original=hasher.hash; barrier=Barrier(2)
 def synchronized_hash(self,p,*a,**kw):
  barrier.wait(timeout=5);return original(p,*a,**kw)
 monkeypatch.setattr(type(hasher),'hash',synchronized_hash)
 def try_activate(n):
  with TestClient(app) as client:return api(client,'POST','/api/auth/activate',{'email':'race@example.test','invitation':s['invitation'],'password':PW+str(n)}).status_code
 with ThreadPoolExecutor(2) as pool:results=list(pool.map(try_activate,[1,2]))
 print('Concurrent activation',results);assert sorted(results)==[200,400]

def test_track_change_exam_errors(env):
 c,_,_,_,s,t,_=env
 exam={'studentId':s,'date':str(local_today()),'type':'AYT','subjects':[{'name':n,'correct':1,'wrong':1} for n in ['Matematik','Fizik','Kimya','Biyoloji']]}
 r=api(c,'POST','/api/v1/exams',exam);assert r.status_code==201,r.text
 e=r.json()['id'];topic=next(x['id'] for x in c.get('/api/v1/snapshot').json()['topics'] if x['examType']=='AYT' and x['subject']=='Fizik');assert api(c,'PATCH',f'/api/v1/students/{s}/profile',{'track':'Eşit Ağırlık'}).status_code==200
 with TestClient(app,raise_server_exceptions=False) as c2:
  c2.cookies.update(c.cookies);r=api(c2,'PUT',f'/api/v1/exams/{e}/errors',{'errors':[{'topicId':topic,'wrongCount':1,'blankCount':0}]});print('track changed edit',r.status_code);assert r.status_code==200
