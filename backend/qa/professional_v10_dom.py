"""Chromium DOM with real TestClient API + temporary SQLite; no live network navigation."""
import os,sys,tempfile
from pathlib import Path
from io import BytesIO
from PIL import Image
os.chdir(Path(__file__).resolve().parents[1]);sys.path.insert(0,os.getcwd())
from playwright.sync_api import sync_playwright, expect
from server import db
from server.insights import local_today
from server.app import app,hasher
from fastapi.testclient import TestClient
with tempfile.TemporaryDirectory() as tmp:
    db.DB_PATH=Path(tmp)/'test.sqlite3';db.init_db()
    with db.connect(write=True) as c:c.execute('INSERT INTO users(id,email,password_hash,role,name,active,created_at) VALUES(?,?,?,?,?,1,?)',('coach','coach@example.test',hasher.hash('SafeExample!12345'),'coach','Test Koç',db.now()))
    with TestClient(app) as api,sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.getenv('PUSULA_CHROMIUM') or None,headless=True,args=['--no-sandbox','--disable-dev-shm-usage']);page=browser.new_page(viewport={'width':1440,'height':900},reduced_motion='reduce',timezone_id='UTC');page.set_default_timeout(12000);errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        def request(path,method,body):
            r=api.request(method,path,headers={'X-Pusula-Request':'1','Content-Type':'application/json'},content=body)
            if path == '/api/v1/tasks' and method == 'POST' and r.status_code >= 400:
                print('Task creation rejected:',r.status_code,r.text,flush=True)
            return {'status':r.status_code,'body':r.text}
        page.expose_function('testApi',request);page.set_content('<html lang="tr"><body><div id="root"></div><div id="toast"></div></body></html>')
        for css in ['style.css','premium.css']:page.add_style_tag(path=str(Path('static')/css))
        page.evaluate("()=>{window.fetch=async (path,opts={})=>{const r=await window.testApi(path,opts.method||'GET',opts.body||null);return {status:r.status,ok:r.status>=200&&r.status<300,json:async()=>JSON.parse(r.body)}}}")
        page.add_script_tag(content='\n'.join(Path('static',f).read_text(encoding='utf-8') for f in ['app.js','features.js','decisions.js','measurement.js','premium.js','experience.js','offline.js','milestones.js','work.js','outbox.js','coaching.js','command_center.js','ecosystem.js','advanced.js','push.js','offline_ecosystem.js']))
        page.locator('#email').fill('coach@example.test');page.locator('#password').fill('SafeExample!12345');page.locator('#loginForm button[type=submit]').click();page.locator('.premium-kpis').wait_for()
        page.locator('[data-open=student]').first.click();f=page.locator('#studentForm');f.locator('[name=name]').fill('Test Öğrenci');assert f.locator('[name=profileTheme]').count()==12;f.locator('[name=profileTheme][value=burgundy]').check()
        b=BytesIO();Image.new('RGB',(400,300),'#b72e65').save(b,'PNG');f.locator('[name=profilePhoto]').set_input_files({'name':'test.png','mimeType':'image/png','buffer':b.getvalue()});f.locator('button[type=submit]').click();page.locator('#modalWrap').wait_for(state='detached');page.locator('.side [data-nav=students]').click();card=page.locator('.premium-person');card.wait_for();assert card.get_attribute('data-student-theme')=='burgundy';src=card.locator('img.student-photo').get_attribute('src');assert Image.open(BytesIO(api.get(src).content)).size==(256,256)
        print('PASS 12 colors, burgundy, upload and card image URL',flush=True)
        card.locator('[data-vaction=profile]').click();page.locator('[data-vopen=profile]').first.click();f=page.locator('#v1-profile');assert f.locator('[name=strongSubjects]').count()>5;f.locator('[name=strongSubjects]').first.check();f.locator('[name=weakSubjects]').nth(1).check();f.locator('button[type=submit]').click();page.locator('#modalWrap').wait_for(state='detached');page.locator('[data-vopen=profile]').first.click();assert page.locator('#v1-profile [name=strongSubjects]:checked').count()==1;assert page.locator('#v1-profile [name=weakSubjects]:checked').count()==1;page.locator('[data-close]').last.click()
        print('PASS strong/weak multi-select persistence',flush=True)
        page.locator('.side [data-nav=tasks]').click()
        slots=page.locator('[data-pro-slot]:enabled')
        slots.first.wait_for()
        # Capture semantic coordinates, rather than relying on a mutable DOM position.
        source=slots.first.evaluate("b=>({day:b.parentElement.dataset.a6Day, minute:b.parentElement.dataset.a6Minute})")
        target=slots.nth(8).evaluate("b=>({day:b.parentElement.dataset.a6Day, minute:b.parentElement.dataset.a6Minute})")
        assert source!=target,(source,target)
        assert page.evaluate('today()') == local_today().isoformat(), 'Browser/server academic day mismatch'
        assert source['day'] >= local_today().isoformat(), source
        def cell(c):return page.locator(f'[data-a6-day="{c["day"]}"][data-a6-minute="{c["minute"]}"] [data-pro-slot]')
        def saved_task():
            with db.connect(read=True) as c:
                return [dict(r) for r in c.execute("SELECT t.id,t.date,t.version,b.start_minute FROM tasks t JOIN schedule_blocks b ON b.task_id=t.id WHERE t.title=?",('Saatli çalışma',))]
        cell(source).click()
        f=page.locator('#v1-task');f.wait_for();f.locator('[name=title]').fill('Saatli çalışma')
        f.locator('button[type=submit]').click();page.locator('#modalWrap').wait_for(state='detached')
        expect(cell(source)).to_have_text('Saatli çalışma',timeout=15000)
        assert page.locator('[data-pro-slot]').filter(has_text='Saatli çalışma').count()==1
        before=saved_task();assert len(before)==1 and before[0]['date']==source['day'] and before[0]['start_minute']==int(source['minute']),before
        print('CREATED',before,flush=True)
        cell(target).click();f=page.locator('#pro-slot-form');f.wait_for()
        assert f.get_attribute('data-day')==target['day'] and f.get_attribute('data-minute')==target['minute']
        assert f.locator('[name=task]').input_value()==before[0]['id']
        f.locator('button[type=submit]').click();page.locator('#modalWrap').wait_for(state='detached')
        # Modal closes before asynchronous snapshot and grid reload. Wait for the destination,
        # not a generic title match which also matches the stale source cell.
        expect(cell(target)).to_have_text('Saatli çalışma',timeout=15000)
        expect(cell(source)).not_to_have_text('Saatli çalışma',timeout=15000)
        expect(page.locator('[data-pro-slot]').filter(has_text='Saatli çalışma')).to_have_count(1)
        after=saved_task();assert len(after)==1 and after[0]['id']==before[0]['id'] and after[0]['date']==target['day'] and after[0]['start_minute']==int(target['minute']) and after[0]['version']==before[0]['version']+1,(before,after)
        print('MOVED',after,flush=True)
        print('PASS click-to-create task and click-to-move existing task',flush=True)
        page.locator('.side [data-nav=coaching]').click();assert page.locator('[data-e5-mode=repeats]').count()==0;page.locator('[data-coaching=resource]').first.click();f=page.locator('#coaching-form');f.wait_for();f.locator('[name=name]').fill('Yeni test kitabı');f.locator('[name=resourceType]').select_option('question_bank');f.locator('[name=level]').select_option('advanced');f.locator('[name=description]').fill('Sentetik not');f.locator('button[type=submit]').click();page.locator('#modalWrap').wait_for(state='detached');page.get_by_text('Yeni test kitabı',exact=True).first.wait_for();assert 'İleri' in page.locator('#coaching-content').inner_text()
        print('PASS resource creation, classification, removal of separate repeats panel',flush=True)
        page.locator('.side [data-nav=topics]').click();page.get_by_text('Ölçüm bekliyor',exact=True).first.wait_for();assert not errors,errors
        print('PASS topic dashboard KPI and no browser script exceptions',flush=True)
        browser.close()
