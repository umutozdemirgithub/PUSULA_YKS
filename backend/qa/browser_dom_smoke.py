import sys,tempfile,os
from pathlib import Path
os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0,str(Path.cwd()))
from server import db
from server.app import app,hasher
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright
with tempfile.TemporaryDirectory() as tmp:
 db.DB_PATH=Path(tmp)/'browser.sqlite';db.init_db()
 with db.connect(write=True) as c:c.execute('INSERT INTO users(id,email,password_hash,role,name,active,created_at) VALUES(?,?,?,?,?,1,?)',('coach','coach@example.test',hasher.hash('SafeExample!12345'),'coach','Test Koç',db.now()))
 with TestClient(app) as api, sync_playwright() as pw:
  browser=pw.chromium.launch(executable_path=os.getenv('PUSULA_CHROMIUM') or None,headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
  page=browser.new_page(viewport={'width':1440,'height':900},reduced_motion='reduce');page.set_default_timeout(12000);errors=[]
  page.on('pageerror',lambda err:errors.append(str(err)))
  def request(path,method,body):
   r=api.request(method,path,headers={'X-Pusula-Request':'1','Content-Type':'application/json'},content=body)
   return {'status':r.status_code,'body':r.text}
  page.expose_function('testApi',request)
  page.set_content('<html lang="tr"><body><div id="root"></div><div id="toast"></div></body></html>')
  for css in ['style.css','premium.css']:page.add_style_tag(path=str(Path('static')/css))
  page.evaluate("()=>{window.fetch=async (path,opts={})=>{const r=await window.testApi(path,opts.method||'GET',opts.body||null);return {status:r.status,ok:r.status>=200&&r.status<300,json:async()=>JSON.parse(r.body)}}}")
  # One script preserves production global scope and module order; no request to external host.
  page.add_script_tag(content='\n'.join(Path('static',f).read_text(encoding='utf-8') for f in ['app.js','features.js','decisions.js','measurement.js','premium.js','experience.js','offline.js','milestones.js','work.js','outbox.js','coaching.js','command_center.js','ecosystem.js','advanced.js','push.js','offline_ecosystem.js']))
  page.locator('#email').fill('coach@example.test');page.locator('#password').fill('SafeExample!12345');page.locator('#loginForm button[type=submit]').click();page.locator('.premium-kpis').wait_for(timeout=8000)
  assert page.locator('#actionCenterTitle').count()==1
  page.locator('[data-intro-dismiss]').click();assert page.locator('.intro-strip').count()==0
  # Regression: a fresh coach has no visible students and suggestions is null.
  page.locator('.side [data-nav=tasks]').click()
  assert page.get_by_text('Haftalık ve aylık çalışma planı',exact=True).count()==1
  assert page.locator('[data-vaction=suggestions]').count()==0
  assert not errors,errors
  def all_pages():
   for key in page.locator('.side [data-nav]').evaluate_all('els=>els.map(e=>e.dataset.nav)'):
    page.locator(f'.side [data-nav={key}]').click()
    assert page.locator('#content').inner_text().strip(),key
    assert not errors,(key,errors)
  all_pages()
  page.locator('.side [data-nav=overview]').click()
  page.locator('[data-open=student]').first.click();page.locator('#studentForm [name=name]').fill('Ada Deneme');page.locator('#studentForm button[type=submit]').click();page.wait_for_timeout(500)
  page.locator('.side [data-nav=tasks]').click()
  assert page.get_by_text('Haftalık ve aylık çalışma planı',exact=True).count()==1
  assert page.locator('[data-vaction=suggestions]').is_enabled()
  page.locator('[data-vaction=suggestions]').click()
  page.wait_for_function('v1.suggestions !== null')
  assert not errors,errors
  page.locator('.side [data-nav=students]').click();page.locator('.premium-person').wait_for(timeout=8000);page.locator('#premiumSearch').fill('not found');assert page.locator('.premium-person').count()==0;page.locator('#premiumSearch').fill('Ada');assert page.locator('.premium-person').count()==1
  page.locator('[data-theme-choice=dark]').click();assert page.locator('html').get_attribute('data-theme')=='dark';page.keyboard.press('Control+k');page.locator('#premiumCommandSearch').fill('Ada');page.locator('[data-premium-student]').click();page.locator('.premium-section').last.wait_for();page.locator('.side [data-nav=topics]').click();page.locator('.premium-section').first.wait_for();assert 'pekiştirme' in page.locator('.premium-section h2').first.inner_text().lower()
  page.locator('[data-experience-help]').first.click();page.get_by_role('dialog').wait_for();page.get_by_text('Başlayalım').click();page.locator('.side [data-nav=reports]').click();assert page.locator('a[href*=preview]').count()==3
  page.set_viewport_size({'width':390,'height':844});assert not errors,errors
  page.emulate_media(reduced_motion='reduce');page.locator('[data-theme-choice=light]').click();assert not page.locator('html').evaluate("e=>e.classList.contains('theme-transition')")
  page.keyboard.press('Control+k');page.locator('#premiumCommandSearch').fill('Deneme ekle');assert page.locator('[data-premium-action=exam]').count()==1;page.keyboard.press('Escape');assert page.locator('#modalWrap').count()==0
  page.set_viewport_size({'width':1440,'height':900})
  all_pages()
  # Multiple students and each role, backed by real API and SQLite permissions.
  page.locator('.side [data-nav=overview]').click()
  page.locator('[data-open=student]').first.click();page.locator('#studentForm [name=name]').fill('Bora Deneme');page.locator('#studentForm button[type=submit]').click();page.locator('#modalWrap').wait_for(state='detached')
  all_pages()
  sid=api.get('/api/v1/snapshot').json()['students'][0]['id']
  with db.connect(write=True) as c:
   for role in ('assistant','parent','student'):
    c.execute('INSERT INTO users(id,email,password_hash,role,name,active,created_at) VALUES(?,?,?,?,?,1,?)',(role,role+'@example.test',hasher.hash('SafeExample!12345'),role,role,db.now()))
   c.execute('INSERT INTO assistant_assignments(assistant_id,coach_id,student_id,can_edit) VALUES(?,?,?,?)',('assistant','coach',sid,0))
   c.execute('INSERT INTO parent_links(parent_id,student_id) VALUES(?,?)',('parent',sid))
   c.execute('UPDATE students SET user_id=? WHERE id=?',('student',sid))
  from server.insights import local_today
  with db.connect(write=True) as c:
   topic=c.execute("SELECT id FROM topics WHERE exam_type='TYT' AND subject='Matematik' LIMIT 1").fetchone()[0]
   c.execute("INSERT INTO tasks(id,student_id,created_by,date,subject,title,minutes,topic_id,question_goal,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",('worktest',sid,'coach',local_today().isoformat(),'Matematik','Ayrıntılı görev',35,topic,20,db.now()))
  for role in ('coach','assistant','parent','student'):
   page.locator('[data-signout]').click();page.locator('#email').fill(role+'@example.test');page.locator('#password').fill('SafeExample!12345');page.locator('#loginForm button[type=submit]').click();page.locator('.side [data-nav=overview]').wait_for(timeout=8000);all_pages()
   if role!='student':
    page.locator('.side [data-nav=tasks]').click();assert page.locator('[data-task-toggle],[data-work],[data-measure=task]').count()==0
    page.locator('.side [data-nav=study]').click();assert page.locator('[data-work],[data-vopen=study],[data-vaction=delete-study]').count()==0
    page.locator('.side [data-nav=topics]').click();assert page.locator('[data-measure=assessment]').count()==0
    if role=='coach':
     page.locator('[data-lesson=Fizik]').click();page.locator('[data-topic-add]').first.click();form=page.locator('#v1-task');assert form.locator('[name=kind]').input_value()=='missing';form.locator('[name=topicId]').select_option(label='TYT · Fen · Elektrik');form.locator('[name=title]').fill('Elektrik — Eksik konu çalışması');form.locator('[name=minutes]').fill('40');form.locator('[name=questionGoal]').fill('20');form.locator('[type=submit]').click();page.locator('#modalWrap').wait_for(state='detached');page.locator('.topic-line').wait_for();assert page.locator('.topic-line').count()==1
     page.get_by_text('Plan: 40 dk / 20 soru',exact=False).wait_for()

  page.locator('.side [data-nav=tasks]').click()
  assert page.locator('[data-task-toggle]').count()==0
  page.locator('[data-work=worktest]').click()
  form=page.locator('#task-work-form');form.locator('[name=actualMinutes]').fill('31');form.locator('[name=correct]').fill('12');form.locator('[name=wrong]').fill('3');form.locator('[name=blank]').fill('1');form.locator('[name=note]').fill('Çalışma notu');form.locator('[type=submit]').click();page.locator('#modalWrap').wait_for(state='detached');page.get_by_text('Koç onayı bekliyor',exact=True).first.wait_for()
  page.locator('.side [data-nav=study]').click();assert page.get_by_text('Koçun atadığı çalışmalar',exact=True).count()==1;assert page.get_by_text('Göreve bağlı',exact=True).count()==1
  page.locator('[data-work=worktest]').first.click();assert page.locator('#task-work-form').count()==0;assert '31 dk' in page.locator('#modalWrap').inner_text();page.keyboard.press('Escape')
  page.locator('.side [data-nav=topics]').click();page.locator('[data-lesson=Fizik]').click();assert page.locator('.topic-line').count()==1;assert 'Elektrik' in page.locator('.topic-list').inner_text();assert 'Hücre' not in page.locator('.topic-list').inner_text()
  assert page.locator('[data-topic-add],[data-topic-task],[data-vopen=topicStatus],[data-measure=assessment]').count()==0
  page.locator('.topic-list [data-work]').first.click();form=page.locator('#task-work-form');assert form.locator('[name=stage]').count()==0;form.locator('[name=actualMinutes]').fill('20');form.locator('[name=correct]').fill('8');form.locator('[name=wrong]').fill('2');form.locator('[type=submit]').click();page.locator('#modalWrap').wait_for(state='detached');page.get_by_text('Koç onayı bekliyor',exact=True).first.wait_for();assert not errors,errors
  # Reopen as coach: student evidence and actual task result are read-only and visible.
  page.locator('[data-signout]').click();page.locator('#email').fill('coach@example.test');page.locator('#password').fill('SafeExample!12345');page.locator('#loginForm button[type=submit]').click();page.locator('.side [data-nav=topics]').wait_for();page.locator('.side [data-nav=topics]').click();page.locator('#v1Student').select_option(sid);page.locator('[data-lesson=Fizik]').click();assert '8 D / 2 Y / 0 B' in page.locator('.topic-list').inner_text();assert page.locator('[data-measure=assessment],[data-work]').count()==0
  page.locator('[data-lesson=Matematik]').click();assert '12 D / 3 Y / 1 B' in page.locator('.topic-list').inner_text()
  page.locator('.side [data-nav=tasks]').click();page.locator('[data-task-review=worktest]').first.click();form=page.locator('#coach-review-form');form.locator('[name=feedback]').fill('İyi çalışma');form.locator('[type=submit]').click();page.locator('#modalWrap').wait_for(state='detached');page.get_by_text('Koç onayladı',exact=True).first.wait_for()
  page.locator('.side [data-nav=coaching]').click();page.locator('[data-coaching=load]').click();page.locator('[data-coaching=resource]').filter(has_text='Kaynak').first.click();form=page.locator('#coaching-form');form.locator('[name=name]').fill('Tarayıcı kaynak testi');form.locator('[name=subject]').select_option('Matematik');form.locator('[type=submit]').click();page.locator('#modalWrap').wait_for(state='detached');page.get_by_text('Tarayıcı kaynak testi',exact=True).wait_for();assert not errors,errors
  page.locator('[data-coaching=resource-edit]').click();form=page.locator('#coaching-form');form.locator('[name=name]').fill('Düzenlenen kaynak');form.locator('[type=submit]').click();page.locator('#modalWrap').wait_for(state='detached');page.get_by_text('Düzenlenen kaynak',exact=True).wait_for()
  page.locator('[data-coaching=resource-archive]').click();page.locator('#coaching-form [type=submit]').click();page.locator('#modalWrap').wait_for(state='detached');page.get_by_text('Geri al',exact=True).wait_for();assert not api.get('/api/v1/snapshot').json()['coachingResources']
  page.get_by_text('Geri al',exact=True).click();page.locator('#coaching-form [type=submit]').click();page.locator('#modalWrap').wait_for(state='detached');page.get_by_text('Arşivle',exact=True).wait_for();assert api.get('/api/v1/snapshot').json()['coachingResources'][0]['name']=='Düzenlenen kaynak'
  assert not errors,errors
  # Deliberately reverse UUID lexical order, same day chronological entry order.
  import json
  with db.connect(write=True) as c:
   for eid,correct in [('zzz-first',10),('aaa-second',20)]:c.execute('INSERT INTO exams(id,student_id,created_by,date,type,sections_json,exam_name,created_at) VALUES(?,?,?,?,?,?,?,?)',(eid,sid,'coach',str(local_today()),'TYT',json.dumps([{'name':'Matematik','correct':correct,'wrong':0}]),eid,db.now()))
  page.locator('[data-refresh]').click();page.wait_for_function('state.data.exams.length===2');page.locator('.side [data-nav=exams]').click();assert 'İyileşme' in page.locator('#content').inner_text();assert page.locator('.chart polyline').first.get_attribute('stroke')=='#16876b';assert not errors,errors
  print('PASS Chromium DOM + TestClient API: all visible menus, zero/one/multiple students, four roles, dark/light, command, responsive viewport');browser.close()
