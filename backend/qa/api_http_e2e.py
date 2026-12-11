"""Real Uvicorn TCP end-to-end API acceptance (not browser UI). Synthetic database."""
import os,sys,tempfile,subprocess,time,socket
from pathlib import Path
from local_server import stop_server
from datetime import date
import httpx
os.chdir(Path(__file__).resolve().parents[1]);sys.path.insert(0,os.getcwd())
from server import db
from server.app import hasher
with tempfile.TemporaryDirectory() as tmp:
 db.DB_PATH=Path(tmp)/'http.sqlite';db.init_db()
 with db.connect(write=True) as c:
  for uid in ('coach','other'):
   c.execute('INSERT INTO users(id,email,password_hash,role,name,active,created_at) VALUES(?,?,?,?,?,1,?)',(uid,uid+'@example.test',hasher.hash('SafeExample!12345'),'coach','Test Koç',db.now()))
 with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
 proc=subprocess.Popen([sys.executable,'-m','uvicorn','server.app:app','--host','127.0.0.1','--port',str(port)],env={**os.environ,'PUSULA_DB_PATH':str(db.DB_PATH),'PUSULA_ENV':'development','PUSULA_COOKIE_SECURE':'0'},stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
 base=f'http://127.0.0.1:{port}'; h={'X-Pusula-Request':'1'}
 try:
  with httpx.Client(base_url=base,trust_env=False,timeout=5,headers=h) as coach,httpx.Client(base_url=base,trust_env=False,timeout=5,headers=h) as other:
   for _ in range(60):
    try:
     if coach.get('/api/health').json()=={'status':'ok','version':'10.0.1'}:break
    except httpx.HTTPError:pass
    time.sleep(.1)
   else:raise RuntimeError('HTTP server did not start')
   assert coach.get('/').status_code==200 and coach.get('/assets/experience.js').status_code==200
   assert coach.get('/api/v1/snapshot').status_code==401
   assert coach.post('/api/auth/login',json={'email':'coach@example.test','password':'SafeExample!12345'},headers={'Origin':'https://bad.example'}).status_code==403
   login=coach.post('/api/auth/login',json={'email':'coach@example.test','password':'SafeExample!12345'});assert login.status_code==200 and 'httponly' in login.headers['set-cookie'].lower()
   assert other.post('/api/auth/login',json={'email':'other@example.test','password':'SafeExample!12345'}).status_code==200
   student=coach.post('/api/coach/students',json={'name':'Ada HTTP','email':'pupil@example.test'});assert student.status_code==201,student.text;sid=student.json()['id']
   payload={'studentId':sid,'date':date.today().isoformat(),'subject':'Matematik','title':'HTTP E2E','minutes':30,'clientRequestId':'http_e2e_1234567890'}
   a=coach.post('/api/v1/tasks',json=payload);b=coach.post('/api/v1/tasks',json=payload);assert a.status_code==b.status_code==201 and a.json()==b.json();tid=a.json()['id']
   assert other.post('/api/v1/tasks',json=payload).status_code==404
   assert coach.patch('/api/tasks/'+tid,json={'done':True,'version':0}).status_code==403
   with httpx.Client(base_url=base,trust_env=False,timeout=5,headers=h) as pupil:
    assert pupil.post('/api/auth/activate',json={'email':'pupil@example.test','invitation':student.json()['invitation'],'password':'SafeExample!12345'}).status_code==200
    assert pupil.post('/api/auth/login',json={'email':'pupil@example.test','password':'SafeExample!12345'}).status_code==200
    work={'date':date.today().isoformat(),'actualMinutes':30,'correct':8,'wrong':2,'blank':0,'expectedTaskVersion':0}
    assert coach.put('/api/v1/tasks/'+tid+'/work',json=work).status_code==403
    assert pupil.put('/api/v1/tasks/'+tid+'/work',json=work).status_code==200
    assert pupil.put('/api/v1/tasks/'+tid+'/work',json=work).status_code==409
   assert coach.patch('/api/tasks/'+tid,json={'done':False,'version':0}).status_code==403
   assert coach.get('/api/v1/snapshot').json()['tasks'][0]['reviewStatus']=='submitted'
   assert coach.post('/api/v1/tasks/'+tid+'/review',json={'decision':'approved','expectedTaskVersion':1}).status_code==200
   snap=coach.get('/api/v1/snapshot');assert snap.status_code==200 and len(snap.json()['tasks'])==1 and snap.json()['tasks'][0]['done'] and snap.headers['cache-control']=='no-store'
   report=coach.get(f'/api/v1/students/{sid}/report.pdf?preview=true');assert report.status_code==200 and report.content.startswith(b'%PDF')
   assert other.get(f'/api/v1/students/{sid}/report.pdf').status_code==404
   assert coach.post('/api/auth/logout').status_code==200 and coach.get('/api/v1/snapshot').status_code==401
   print('PASS Uvicorn HTTP: health, static, login, origin, cookie, create, replay, conflict, isolation, PDF, logout')
 finally:stop_server(proc)
