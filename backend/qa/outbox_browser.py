"""Real Chromium secure-context UI, synthetic route bridge to a real isolated API.
This does not claim live HTTP or service-worker cold-start acceptance.
"""
import os,sys,tempfile,json,time
from pathlib import Path
os.chdir(Path(__file__).resolve().parents[1]);sys.path.insert(0,str(Path.cwd()))
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright
from outbox_modal_wait import inspect_and_close_pending, verify_modal_race
from server import db
from server.app import app,hasher
from server.insights import local_today
PW='SyntheticOutbox!123';H={'X-Pusula-Request':'1'}
with tempfile.TemporaryDirectory() as tmp:
 db.DB_PATH=Path(tmp)/'outbox.sqlite';db.init_db()
 with db.connect(write=True) as c:c.execute('INSERT INTO users(id,email,password_hash,role,name,active,created_at) VALUES(?,?,?,?,?,1,?)',('coach','coach@example.test',hasher.hash(PW),'coach','QA Koç',db.now()))
 coach=TestClient(app);student=TestClient(app)
 def call(c,m,p,b=None,status=200):
  r=c.request(m,p,json=b,headers=H);assert r.status_code==status,(r.status_code,r.text);return r.json()
 call(coach,'POST','/api/auth/login',{'email':'coach@example.test','password':PW});s=call(coach,'POST','/api/coach/students',{'name':'QA Student','email':'student@example.test'},201);sid=s['id'];call(student,'POST','/api/auth/activate',{'email':'student@example.test','invitation':s['invitation'],'password':PW});call(student,'POST','/api/auth/login',{'email':'student@example.test','password':PW});tid=call(coach,'POST','/api/v1/tasks',{'studentId':sid,'date':str(local_today()),'subject':'Matematik','title':'QA görev','minutes':30},201)['id']
 with sync_playwright() as pw:
  browser=pw.chromium.launch(executable_path=os.getenv('PUSULA_CHROMIUM') or ('/usr/bin/chromium' if Path('/usr/bin/chromium').exists() else None),headless=True,args=['--no-sandbox','--disable-dev-shm-usage']);verify_modal_race(browser,Path('static'));context=browser.new_context(service_workers='block');page=context.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
  offline=False;replayed=[]
  def route(r):
   req=r.request;p=req.url.split('https://pusula.test',1)[1]
   if offline and p.startswith('/api/'):r.abort();return
   response=student.request(req.method,p,content=req.post_data,headers={**H,**({'Content-Type':'application/json'} if req.post_data else {}),**({'X-Pusula-Replay-Actor':req.headers['x-pusula-replay-actor']} if 'x-pusula-replay-actor' in req.headers else {})})
   if req.method in ('PUT','POST') and 'x-pusula-replay-actor' in req.headers:
    replayed.append({'method':req.method,'path':p,'status':response.status_code});print('REPLAY',replayed[-1],flush=True)
   r.fulfill(status=response.status_code,body=response.content,content_type=response.headers.get('content-type','application/octet-stream'))
  context.route('https://pusula.test/**',route)
  page.goto('https://pusula.test/');page.locator('.side').wait_for(timeout=10000);assert page.evaluate('isSecureContext && !!navigator.locks && !!crypto.subtle')
  page.locator('.side [data-nav=settings]').click();page.locator('[data-offline-save]').click();page.locator('#vaultPass').fill('Separate offline password 123');page.locator('#offlineSaveForm button[type=submit]').click();page.locator('#modalWrap').wait_for(state='detached');assert page.evaluate('!!localStorage.getItem(offlineVaultKey)')
  offline=True;page.evaluate('offlineLanding()');page.locator('#offlinePass').fill('Separate offline password 123');page.locator('#offlineUnlock button[type=submit]').click();page.locator('[data-offline-write=task]').wait_for(timeout=10000);page.locator('[data-offline-write=task]').click();page.locator('#offlineWrite [name=minutes]').fill('25');page.locator('#offlineWrite [name=correct]').fill('10');page.locator('#offlineWrite [name=note]').fill('QA offline evidence');page.locator('#offlineWrite button[type=submit]').click();page.locator('#modalWrap').wait_for(state='detached');assert page.evaluate('async()=>{const raw=await outboxStored();return !!raw&&!raw.includes("QA offline evidence")}')
  page.locator('[data-offline-write=checkin]').click();page.locator('#offlineWrite [name=energy]').fill('2');page.locator('#offlineWrite [name=note]').fill('QA private checkin');page.locator('#offlineWrite button[type=submit]').click();page.locator('#modalWrap').wait_for(state='detached')
  page.locator('[data-offline-write=error]').click();page.locator('#offlineWrite [name=note]').fill('QA error note');from io import BytesIO
  from PIL import Image
  photo=BytesIO();Image.new('RGB',(16,16),'red').save(photo,format='PNG');page.locator('#offlineWrite [name=photo]').set_input_files({'name':'qa.png','mimeType':'image/png','buffer':photo.getvalue()});page.locator('#offlineWrite button[type=submit]').click();page.locator('#modalWrap').wait_for(state='detached')
  page.locator('[data-offline-write=proposal]').click();page.locator('#offlineWrite [name=minutes]').fill('15');page.locator('#offlineWrite [name=note]').fill('QA extra topic');page.locator('#offlineWrite button[type=submit]').click();page.locator('#modalWrap').wait_for(state='detached')
  assert not call(coach,'GET','/api/v1/snapshot')['taskResults']
  assert not call(coach,'GET','/api/v1/coaching/workspace')['checkins']
  page.locator('[data-offline-lock]').first.click();page.locator('#offlinePass').fill('Separate offline password 123');page.locator('#offlineUnlock button[type=submit]').click();page.locator('[data-outbox-open]').wait_for()
  # Validate the durable encrypted queue before reconnecting, including lock/reopen.
  pending=page.evaluate("async()=>withOutbox(async items=>items.map(x=>({method:x.method,path:x.path,id:x.id})))")
  expected=[('PUT',f'/api/v1/tasks/{tid}/work'),('PUT','/api/v1/coaching/checkins'),('POST','/api/v1/coaching/errors'),('POST','/api/v1/coaching/proposals')]
  assert [(x['method'],x['path']) for x in pending]==expected,pending
  assert len({x['id'] for x in pending})==4,pending
  print('PENDING',len(pending),flush=True)
  inspect_and_close_pending(page,[x['id'] for x in pending])
  print('QUEUE DIALOG CLOSED; ROOT INTERACTIVE',flush=True)
  offline=False;page.locator('.offline-banner [data-offline-reconnect]').click()
  # wait_for_function with an async predicate can treat a Promise as truthy.
  # Evaluate and await its actual result on every bounded poll; pump Playwright events.
  deadline=time.monotonic()+30;status=None
  while time.monotonic()<deadline:
   status=page.evaluate("async()=>({empty:(await outboxStored())===null,busy:outboxBusy,online:!offlineView&&state.me?.role==='student'})")
   if status['empty'] and not status['busy'] and status['online']:break
   page.wait_for_timeout(100)
  else:raise AssertionError(('Replay did not complete',status,replayed,errors))
  assert [(x['method'],x['path']) for x in replayed]==expected,replayed
  assert all(200<=x['status']<300 for x in replayed),replayed
  snap=call(coach,'GET','/api/v1/snapshot');w=call(coach,'GET','/api/v1/coaching/workspace')
  counts={'taskResults':len(snap['taskResults']),'studySessions':len(snap['studySessions']),'checkins':len(w['checkins']),'errors':len(w['errors']),'proposals':len(w['proposals'])}
  print('SERVER COUNTS',counts,flush=True)
  assert counts=={'taskResults':1,'studySessions':2,'checkins':1,'errors':1,'proposals':1},counts
  assert len(snap['tasks'])==1 and snap['tasks'][0]['id']==tid and snap['tasks'][0]['reviewStatus']=='submitted',snap['tasks']
  assert sum(x['taskId']==tid for x in snap['studySessions'])==1,snap['studySessions']
  assert w['errors'][0]['has_image'],w['errors'];assert not errors,errors
  browser.close()
 print('PASS Chromium secure-context UI: archive save, unlock, encrypted task/check-in/photo/proposal queue, lock/reopen, real API replay and review status (route bridge)')
