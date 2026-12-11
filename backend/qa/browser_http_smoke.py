import tempfile,os,sys,subprocess,time,socket
from pathlib import Path
from local_server import stop_server
os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0,os.getcwd())
from playwright.sync_api import sync_playwright
from server import db
from server.app import hasher
import httpx
with tempfile.TemporaryDirectory() as tmp:
 db.DB_PATH=Path(tmp)/'real.sqlite';db.init_db()
 with db.connect(write=True) as c:c.execute('INSERT INTO users(id,email,password_hash,role,name,active,created_at) VALUES(?,?,?,?,?,1,?)',('coach','coach@example.test',hasher.hash('SafeExample!12345'),'coach','Test Koç',db.now()))
 with socket.socket() as sock:
  sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
 proc=subprocess.Popen([sys.executable,'-m','uvicorn','server.app:app','--host','127.0.0.1','--port',str(port)],env={**os.environ,'PUSULA_DB_PATH':str(db.DB_PATH)},stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
 url=f'http://127.0.0.1:{port}'
 try:
  for _ in range(50):
   try:
    if httpx.get(url+'/api/health',trust_env=False,timeout=1).status_code==200:break
   except Exception:pass
   time.sleep(.1)
  else:raise RuntimeError('Loopback HTTP unavailable')
  with sync_playwright() as pw:
   browser=pw.chromium.launch(executable_path=os.getenv('PUSULA_CHROMIUM') or None,headless=True,args=['--no-sandbox','--disable-dev-shm-usage','--no-proxy-server'])
   page=browser.new_page(viewport={'width':1440,'height':900});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
   api_events=[]
   page.on('response',lambda r:api_events.append((r.url,r.status)) if '/api/' in r.url else None)
   page.on('requestfailed',lambda r:api_events.append((r.url,r.failure)))
   page.goto(url,timeout=8000);page.locator('#email').fill('coach@example.test',timeout=8000);page.locator('#password').fill('SafeExample!12345');page.locator('#loginForm button[type=submit]').click();page.locator('.premium-kpis').wait_for(timeout=8000)
   assert any(c['name']=='pusula_session' and c['httpOnly'] for c in page.context.cookies())
   page.locator('[data-open=student]').first.click();page.locator('#studentForm [name=name]').fill('Ada Deneme');page.locator('#studentForm button[type=submit]').click();page.locator('#modalWrap').wait_for(state='detached');page.locator('.side [data-nav=students]').click();page.locator('.premium-person').wait_for(timeout=8000)
   page.locator('[data-experience-help]').first.click();page.get_by_role('dialog').wait_for();page.get_by_text('Başlayalım').click();page.locator('[data-theme-choice=dark]').click();assert page.locator('html').get_attribute('data-theme')=='dark'
   page.reload();page.locator('.premium-kpis').wait_for(timeout=8000)
   page.wait_for_function('navigator.serviceWorker.controller !== null',timeout=12000)
   page.locator('.side [data-nav=settings]').click()
   page.locator('[data-offline-save]').click()
   page.locator('#vaultPass').fill('Synthetic offline test password 2026')
   page.locator('#offlineSaveForm button[type=submit]').click()
   page.locator('#modalWrap').wait_for(state='detached')
   stop_server(proc)
   page.goto(url+'/?offline=1',wait_until='domcontentloaded',timeout=12000)
   try:
    page.locator('#offlinePass').fill('Synthetic offline test password 2026',timeout=12000)
   except Exception:
    print('Offline document:',page.locator('body').inner_text(timeout=3000)[:450])
    print('Offline state:',page.evaluate("({secure:isSecureContext,archive:!!localStorage.getItem('pusula-offline-vault'),controller:!!navigator.serviceWorker.controller})"))
    print('Network events:',api_events[-12:])
    print('Page script errors:',errors)
    raise
   page.locator('#offlineUnlock button[type=submit]').click()
   page.locator('section.offline-banner').wait_for(timeout=8000)
   assert page.evaluate("async()=>{const key='pusula-shell-v10001-rc22';if(!(await caches.keys()).includes(key))return false;const urls=(await (await caches.open(key)).keys()).map(r=>new URL(r.url));return urls.length>0&&urls.every(u=>!u.pathname.startsWith('/api/'))}")
   assert not errors,errors
   print('PASS real Chromium HTTP, session cookie, student creation, theme, Service Worker, offline reload and vault unlock')
   browser.close()
 finally:
  stop_server(proc)
