"""Isolated real Chromium DOM and interaction acceptance, with TestClient API bridge.
No network, native device or production claim. Synthetic database only.
"""
import os,sys,tempfile,json
from pathlib import Path
os.chdir(Path(__file__).resolve().parents[1]);sys.path.insert(0,str(Path.cwd()))
from server import db
from server.app import app,hasher
from server.insights import local_today
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright
H={'X-Pusula-Request':'1','Content-Type':'application/json'}; PW='SyntheticTest!12345';results=[]
def test(name,fn):
 try:fn();results.append({'test':name,'status':'PASS'})
 except Exception as e:results.append({'test':name,'status':'FAIL','detail':str(e)});print(results[-1],flush=True);raise
 print(results[-1],flush=True)
with tempfile.TemporaryDirectory() as tmp:
 db.DB_PATH=Path(tmp)/'ux.sqlite';db.init_db()
 with db.connect(write=True) as c:
  c.execute('INSERT INTO users(id,email,password_hash,role,name,active,created_at) VALUES(?,?,?,?,?,1,?)',('coach','coach@example.test',hasher.hash(PW),'coach','Koç Test',db.now()))
 with TestClient(app) as api, sync_playwright() as pw:
  r=api.post('/api/auth/login',json={'email':'coach@example.test','password':PW},headers=H);assert r.status_code==200
  ids=[]
  for name in ['Ada','Bora','Cem','Deniz','Ece']:
   email=name.lower()+'@example.test';r=api.post('/api/coach/students',json={'name':name,'email':email,'track':'Sayısal'},headers=H);assert r.status_code==201,r.text;student=r.json();ids.append(student['id']);a=TestClient(app);r=a.post('/api/auth/activate',json={'email':email,'invitation':student['invitation'],'password':PW},headers=H);assert r.status_code==200,r.text;a.close()
  r=api.patch('/api/v1/students/'+ids[0]+'/profile',json={'target':'Tıp Fakültesi / Hacettepe'},headers=H);assert r.status_code==200,r.text
  for sid in ids:
   r=api.post('/api/v1/tasks',json={'studentId':sid,'date':str(local_today()),'subject':'Matematik','title':'Günlük problemler','minutes':40,'questionGoal':20},headers=H);assert r.status_code==201,r.text
  api.post('/api/auth/logout',headers=H)
  browser=pw.chromium.launch(executable_path=os.getenv('PUSULA_CHROMIUM') or ('/usr/bin/chromium' if Path('/usr/bin/chromium').exists() else None),headless=True,args=['--no-sandbox','--disable-dev-shm-usage']);page=browser.new_page(viewport={'width':1440,'height':900},reduced_motion='reduce');page.set_default_timeout(10000);errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
  def bridge(path,method,body):
   r=api.request(method,path,headers=H,content=body);return {'status':r.status_code,'body':r.text}
  page.expose_function('testApi',bridge);page.set_content('<html lang="tr"><body><div id="root"></div><div id="toast"></div></body></html>');page.evaluate("()=>{window.fetch=async (path,opts={})=>{const r=await window.testApi(path,opts.method||'GET',opts.body||null);return {status:r.status,ok:r.status>=200&&r.status<300,json:async()=>JSON.parse(r.body)}}}")
  for f in ['style.css','premium.css']:page.add_style_tag(path='static/'+f)
  page.add_script_tag(content='\n'.join(Path('static',f).read_text(encoding='utf-8') for f in ['app.js','features.js','decisions.js','measurement.js','premium.js','experience.js','offline.js','milestones.js','work.js','outbox.js','coaching.js','command_center.js','ecosystem.js','advanced.js','push.js','offline_ecosystem.js']))
  def login(email):
   page.locator('#email').fill(email);page.locator('#password').fill(PW);page.locator('#loginForm button[type=submit]').click();page.locator('.side [data-nav=overview]').wait_for()
  def nav(key):page.locator('.side [data-nav='+key+']').click()
  login('coach@example.test')
  def menu():
   assert page.locator('.ux-nav-group').count()==4
   assert page.locator('.side [data-nav]').evaluate_all('a=>a.map(b=>b.dataset.nav)')==['overview','students','tasks','reviews','exams','topics','coaching','study','meetings','reports','messages','team','settings']
   assert page.locator('.side [data-nav] svg').count()==13
   assert page.locator('.side-footer').count()==0
   assert page.locator('.side [data-nav=tasks]').bounding_box()['height']==40
   assert page.locator('.ux-profile').bounding_box()['y']+page.locator('.ux-profile').bounding_box()['height']<=900
   assert not errors,errors
  test('Koç: grup sırası, SVG, kompakt satır ve profil',menu)
  def collapse():
   page.locator('[data-ux-collapse]').click();assert page.locator('.side').bounding_box()['width']==68
   nav('exams');assert page.locator('.side').bounding_box()['width']==68
   page.locator('[data-ux-collapse]').click();assert page.locator('.side').bounding_box()['width']==256
  test('Daraltma, navigasyonda koruma, genişletme',collapse)
  def bulk():
   nav('exams');page.locator('[data-ux-bulk-exam]').click();form=page.locator('#ux-bulk-exam');form.locator('[name=examName]').fill('UX toplu resmî test')
   for row in form.locator('[data-ux-exam-sid]').all():
    row.locator('.ux-exam-select').check()
    for field in row.locator('[data-c]').all():field.fill('12')
    for field in row.locator('[data-w]').all():field.fill('2')
   form.locator('[type=submit]').click();page.wait_for_function("document.querySelectorAll('#ux-bulk-exam [data-saved=\"1\"]').length===5")
   assert len(api.get('/api/v1/snapshot',headers=H).json()['exams'])==5
   form.locator('[data-close]').click();assert not errors,errors
  test('Beş öğrencinin resmî TYT sonuçlarını tek ekrandan kaydetme',bulk)
  def horizontal():
   for width in [1440,1024,820,800,390,360]:
    page.set_viewport_size({'width':width,'height':900});assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth+1'),(width,page.evaluate('document.documentElement.scrollWidth'))
   page.set_viewport_size({'width':1440,'height':900})
  test('Deneme ekranı 6 genişlikte sayfa taşması yok',horizontal)
  if os.getenv('PUSULA_UX_SCREENSHOT'):page.screenshot(path=os.getenv('PUSULA_UX_SCREENSHOT'))
  def new_schedule():
   nav('tasks');a=page.locator('[data-e5-mode=schedule]');a.locator('[data-e5=load]').click();a.locator('[data-e5=block]').first.wait_for();a.locator('[data-e5=block]').first.click();f=page.locator('#e5-form');f.locator('[name=start]').fill('09:15');f.locator('[type=submit]').click();page.locator('#modalWrap').wait_for(state='detached');page.wait_for_function("document.querySelector('[data-e5-mode=schedule]')?.innerText.includes('09:15')");assert not errors,errors
  test('Yeni saat bloğu gerçek API ile kaydediliyor',new_schedule)
  def new_message():
   nav('messages');a=page.locator('[data-e5-mode=messages]');a.locator('[data-e5=load]').click();a.locator('[data-e5=send]').click();f=page.locator('#e5-form');f.locator('[name=text]').fill('UX güvenli mesaj');f.locator('[type=submit]').click();page.locator('#modalWrap').wait_for(state='detached');page.wait_for_function("document.querySelector('[data-e5-mode=messages]')?.innerText.includes('UX güvenli mesaj')");assert not errors,errors
  test('Koç mesajı API üzerinden yazıyor',new_message)
  def new_ayt():
   nav('exams');page.locator('[data-e5-bulk=AYT]').click();page.locator('[data-e5-track=Sayısal]').click();f=page.locator('#ux-bulk-exam');f.locator('[name=examName]').fill('UX toplu AYT');r=f.locator('[data-ux-exam-sid]').first;r.locator('.ux-exam-select').check()
   for field in r.locator('[data-c]').all():field.fill('5')
   for field in r.locator('[data-w]').all():field.fill('1')
   f.locator('[type=submit]').click();page.wait_for_function("document.querySelectorAll('#ux-bulk-exam [data-saved=\"1\"]').length===1");assert any(e['type']=='AYT' for e in api.get('/api/v1/snapshot',headers=H).json()['exams']);f.locator('[data-close]').click()
  test('Toplu AYT alan seçimi ve kayıt',new_ayt)
  page.locator('[data-signout]').click();login('ada@example.test')
  def student():
   assert page.locator('.side [data-nav]').evaluate_all('a=>a.map(b=>b.dataset.nav)')==['overview','tasks','study','topics','exams','errors','reports','coaching','messages','feedback','meetings','settings']
   assert 'Hedef: Tıp Fakültesi / Hacettepe' in page.locator('.heading').first.inner_text();assert 'belirlenmedi' not in page.locator('.heading').first.inner_text()
   assert page.locator('.side [data-count-for=tasks]').inner_text()=='1';assert page.locator('.ux-today [data-work]').count()==1;assert page.locator('[data-task-toggle]').count()==0
   page.keyboard.press('Control+k');page.locator('#premiumCommandSearch').fill('Programım');assert page.locator('[data-premium-page=tasks]').count()==1;assert page.locator('[data-premium-action],[data-premium-student]').count()==0;page.keyboard.press('Escape')
  test('Öğrenci: hedef, sayım, aksiyon ve yetkili hızlı erişim',student)
  def student_message():
   nav('messages');a=page.locator('[data-e5-mode=messages]');a.locator('[data-e5=load]').click();a.locator('[data-e5=read]').wait_for();assert 'UX güvenli mesaj' in a.inner_text();a.locator('[data-e5=read]').click();page.wait_for_function("!document.querySelector('[data-e5-mode=messages] [data-e5=read]')");assert not errors,errors
  test('Öğrenci kendi mesajını görüyor ve okundu yapıyor',student_message)
  nav('overview')
  def timer():
   page.locator('#uxTimerMode').select_option('stopwatch');page.locator('#uxTimerTask').select_option(index=1);page.locator('[data-ux-timer=toggle]').click();nav('study');assert page.locator('[data-ux-timer=toggle]').inner_text()=='Duraklat'
   page.evaluate('uxFocus.start=Date.now()-125000;uxTick()');page.locator('[data-ux-timer=transfer]').click();form=page.locator('#task-work-form');assert form.locator('[name=actualMinutes]').input_value()=='2'
   assert len(api.get('/api/v1/snapshot',headers=H).json()['studySessions'])==0
   form.locator('[name=correct]').fill('17');form.locator('[name=wrong]').fill('3');form.locator('[type=submit]').click();page.locator('#modalWrap').wait_for(state='detached');page.wait_for_function("state.data.studySessions.length===1")
   assert api.get('/api/v1/snapshot',headers=H).json()['studySessions'][0]['minutes']==2
  test('Sayaç gezinmede korunur, süre formda; tek oturum yalnız gönderimle',timer)
  nav('overview')
  test('Öğrenci ana ekranı 6 genişlikte taşmıyor',horizontal)
  if os.getenv('PUSULA_UX_STUDENT_SCREENSHOT'):page.screenshot(path=os.getenv('PUSULA_UX_STUDENT_SCREENSHOT'))
  assert not errors,errors
  browser.close()
Path(os.getenv('PUSULA_UX_REPORT','ux_acceptance_results.json')).write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
print('TOTAL',len(results),'PASS',sum(r['status']=='PASS' for r in results),flush=True)
