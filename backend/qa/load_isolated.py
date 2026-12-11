"""Bounded local synthetic load; never targets a live server or real student data."""
import argparse, concurrent.futures, json, os, socket, subprocess, sys, tempfile, time, statistics
from pathlib import Path
from local_server import stop_server
import httpx
ROOT=Path(__file__).resolve().parents[1];os.chdir(ROOT);sys.path.insert(0,str(ROOT))
from server import db
from server.app import hasher
from server.insights import local_today

def main():
 p=argparse.ArgumentParser();p.add_argument('--students',type=int,default=25,choices=[5,25,50,100,250,500]);p.add_argument('--workers',type=int,default=8,choices=[4,8,16]);p.add_argument('--report',type=Path,default=Path('load_results.json'));a=p.parse_args()
 password='SyntheticLoad!12345';headers={'X-Pusula-Request':'1'};times=[];outcomes=[]
 with tempfile.TemporaryDirectory() as tmp:
  db.DB_PATH=Path(tmp)/'isolated.sqlite';db.init_db()
  with db.connect(write=True) as c:c.execute('INSERT INTO users(id,email,password_hash,role,name,active,created_at) VALUES(?,?,?,?,?,1,?)',('coach','load-coach@example.test',hasher.hash(password),'coach','Load QA',db.now()))
  with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
  base=f'http://127.0.0.1:{port}';env={**os.environ,'PUSULA_DB_PATH':str(db.DB_PATH),'PUSULA_ENV':'development','PUSULA_COOKIE_SECURE':'0'}
  proc=subprocess.Popen([sys.executable,'-m','uvicorn','server.app:app','--host','127.0.0.1','--port',str(port),'--limit-concurrency','64'],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
  def client():return httpx.Client(base_url=base,headers=headers,trust_env=False,timeout=30)
  def check(r,code):assert r.status_code==code,(r.status_code,r.text[:250]);return r.json()
  try:
   with client() as coach:
    for _ in range(100):
     try:
      if coach.get('/api/ready').status_code==200:break
     except httpx.HTTPError:pass
     time.sleep(.1)
    else:raise RuntimeError('server not ready')
    check(coach.post('/api/auth/login',json={'email':'load-coach@example.test','password':password}),200)
    students=[]
    for i in range(a.students):
     email=f'load{i}@example.test';row=check(coach.post('/api/coach/students',json={'name':f'Load pupil {i:02d}','email':email}),201);sid=row['id']
     check(coach.post('/api/auth/activate',json={'email':email,'invitation':row['invitation'],'password':password}),200)
     task=check(coach.post('/api/v1/tasks',json={'studentId':sid,'date':str(local_today()),'subject':'Matematik','title':'Load task','minutes':30}),201)['id'];students.append((i,email,sid,task))
    def run(item):
     i,email,sid,tid=item;measure=[]
     with client() as c:
      def call(method,path,body=None,code=200):
       start=time.perf_counter();r=c.request(method,path,json=body);measure.append((time.perf_counter()-start)*1000);return check(r,code)
      call('POST','/api/auth/login',{'email':email,'password':password});s=call('GET','/api/v1/snapshot');assert [x['id'] for x in s['students']]==[sid]
      work={'date':str(local_today()),'actualMinutes':25,'correct':10,'wrong':2,'blank':0,'expectedTaskVersion':0,'clientRequestId':f'load_test_work_{i:05d}'}
      first=call('PUT',f'/api/v1/tasks/{tid}/work',work);assert call('PUT',f'/api/v1/tasks/{tid}/work',work)==first
      s=call('GET','/api/v1/snapshot');assert len(s['studySessions'])==1 and s['tasks'][0]['reviewStatus']=='submitted'
      call('POST','/api/auth/logout',{});return measure
    start=time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=a.workers) as pool:
     futures={pool.submit(run,x):x[0] for x in students}
     for f in concurrent.futures.as_completed(futures):
      try:times+=f.result();outcomes.append({'student':futures[f],'status':'PASS'})
      except Exception as e:outcomes.append({'student':futures[f],'status':'FAIL','error':str(e)})
    elapsed=time.perf_counter()-start
    snapshot=check(coach.get('/api/v1/snapshot'),200);assert len(snapshot['students'])==a.students
    for t in snapshot['tasks']:
     if t['reviewStatus']=='submitted':check(coach.post(f"/api/v1/tasks/{t['id']}/review",json={'decision':'approved','expectedTaskVersion':t['version']}),200)
    s=check(coach.get('/api/v1/snapshot'),200);approved=sum(t['reviewStatus']=='approved' for t in s['tasks']);journal=len(s['studySessions'])
    with db.connect(read=True) as c:integrity=c.execute('PRAGMA integrity_check').fetchone()[0];fk=len(c.execute('PRAGMA foreign_key_check').fetchall())
   finally_ok=approved==journal==a.students and integrity=='ok' and fk==0
   ordered=sorted(times);report={'students':a.students,'workers':a.workers,'passed':sum(x['status']=='PASS' for x in outcomes),'failed':sum(x['status']=='FAIL' for x in outcomes),'measured_requests':len(times),'elapsed_seconds':round(elapsed,3),'p50_ms':round(statistics.median(times),2) if times else None,'p95_ms':round(ordered[min(len(ordered)-1,int(.95*len(ordered)))],2) if times else None,'max_ms':round(max(times),2) if times else None,'approved':approved,'journal_rows':journal,'sqlite_integrity':integrity,'foreign_key_errors':fk,'results':sorted(outcomes,key=lambda x:x['student'])}
   a.report.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps({k:v for k,v in report.items() if k!='results'},ensure_ascii=False));return 0 if finally_ok and report['failed']==0 else 1
  finally:stop_server(proc)
if __name__=='__main__':raise SystemExit(main())
