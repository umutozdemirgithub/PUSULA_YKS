import os,sys,tempfile,json,traceback
from pathlib import Path
from datetime import timedelta
from io import BytesIO
sys.path.insert(0,os.getcwd())
from server import db
from server.app import app,hasher,SUBJECTS
from server.insights import local_today
from fastapi.testclient import TestClient
from pypdf import PdfReader
from playwright.sync_api import sync_playwright
H={'X-Pusula-Request':'1'}; PW='SyntheticTest!12345'; today=local_today(); day=str(today); results=[]
def check(group,label,fn):
 try:
  detail=fn(); results.append(dict(group=group,test=label,status='PASS',detail=str(detail or '')))
 except Exception as e: results.append(dict(group=group,test=label,status='FAIL',detail=str(e) or type(e).__name__))
 print(results[-1],flush=True)
def req(c,m,p,b=None,status=200):
 r=c.request(m,p,json=b,headers=H); assert r.status_code==status,f'{m} {p}: expected {status}, got {r.status_code}: {r.text[:300]}'; return r
def snap(c):return req(c,'GET','/api/v1/snapshot').json()
def login(email):
 c=TestClient(app);req(c,'POST','/api/auth/login',{'email':email,'password':PW});return c
def same(a,b): assert a==b,f'expected {b!r}, got {a!r}'
def yes(v):assert v
with tempfile.TemporaryDirectory() as tmp:
 db.DB_PATH=Path(tmp)/'five.sqlite';db.init_db()
 with db.connect(write=True) as conn:
  for u in ['coach','outsider']:conn.execute('INSERT INTO users(id,email,password_hash,role,name,active,created_at) VALUES(?,?,?,?,?,1,?)',(u,u+'@example.test',hasher.hash(PW),'coach',u,db.now()))
 coach=login('coach@example.test');outsider=login('outsider@example.test');students=[]
 for i,(name,track) in enumerate(zip(['Ada Test','Bora Test','Cem Test','Deniz Test','Ece Test'],['Sayısal','Eşit Ağırlık','Sözel','Dil','Sayısal'])):
  email=f'p{i}@example.test';r=req(coach,'POST','/api/coach/students',{'name':name,'email':email,'track':track,'notes':'PRIVATE_'+str(i)},201).json();req(TestClient(app),'POST','/api/auth/activate',{'email':email,'invitation':r['invitation'],'password':PW});students.append((r['id'],login(email),name,track,email));check('Hesap',name+' aktivasyon',lambda:same(len(snap(students[-1][1])['students']),1))
 ids=[x[0] for x in students];check('Hesap','Koç 5 öğrenci',lambda:same(len(snap(coach)['students']),5));check('Hesap','Diğer koç boş',lambda:same(len(snap(outsider)['students']),0));check('Kokpit','Koçun beş öğrencisi',lambda:same(len(req(coach,'GET','/api/v1/command-center/workspace').json()['students']),5));check('Kokpit','Diğer koç kapsamı',lambda:same(req(outsider,'GET','/api/v1/command-center/workspace').json()['students'],[]));check('Kokpit','Öğrenci erişemez',lambda:req(students[0][1],'GET','/api/v1/command-center/workspace',status=403))
 def team(role,name,assigned,edit=False):
  email=name+'@example.test';r=req(coach,'POST','/api/v1/coach/team',{'name':name,'email':email,'role':role,'studentIds':assigned,'canEdit':edit},201).json();req(TestClient(app),'POST','/api/auth/activate',{'email':email,'invitation':r['invitation'],'password':PW});return login(email),r['id']
 parent,_=team('parent','veli',ids[:1]);read,_=team('assistant','asistan-read',ids[1:3]);edit,_=team('assistant','asistan-edit',ids[2:4],True)
 for c,expected,label in [(parent,ids[:1],'Veli'),(read,ids[1:3],'Salt okunur asistan'),(edit,ids[2:4],'Yetkili asistan')]:check('Yetki',label+' öğrenci kapsamı',lambda c=c,expected=expected:same(set(x['id'] for x in snap(c)['students']),set(expected)))
 topics=snap(coach)['topics']; tasks=[]; topicids=[]
 for i,(sid,p,name,track,email) in enumerate(students):
  if i==4:continue
  topic=next(t for t in topics if t['examType']=='TYT' and t['subject']=='Matematik' and t['id'] not in topicids); tid=topic['id'];topicids.append(tid); path=f'/api/v1/students/{sid}/topics/{tid}'
  check('Konu',name+' eksik konu ata',lambda:req(coach,'PUT',path,{'status':'missing','priority':'high','notes':'COACH_SECRET_'+str(i)}))
  r=req(coach,'POST',path+'/quick-task',{'minutes':40,'questionGoal':20},201).json();task=r['id'];tasks.append(task)
  check('Görev',name+' mükerrer görev engeli',lambda:req(coach,'POST',path+'/quick-task',{'minutes':40,'questionGoal':20},409))
  work={'date':day,'actualMinutes':30+i,'correct':12+i,'wrong':4,'blank':1,'note':'WORK_'+str(i),'expectedTaskVersion':0,'expectedRecordedAt':None,'clientRequestId':f'five_work_request_{i}'}
  wp=f'/api/v1/tasks/{task}/work'
  for c,code,label in [(coach,403,'koç'),(students[(i+1)%5][1],404,'başka öğrenci'),(outsider,404,'başka koç')]:check('Yetki',name+' '+label+' sonuç giremez',lambda c=c,code=code:req(c,'PUT',wp,work,code))
  check('Görev',name+' tik engeli',lambda:req(p,'PATCH',f'/api/tasks/{task}',{'done':True,'version':0},409))
  check('Görev',name+' geçersiz süre',lambda:req(p,'PUT',wp,{**work,'actualMinutes':0},422))
  check('Görev',name+' sonuç kaydı',lambda:req(p,'PUT',wp,work))
  check('Görev',name+' tekrar gönderim tek günlük',lambda:(req(p,'PUT',wp,work),same(len([s for s in snap(p)['studySessions'] if s['taskId']==task]),1)))
  check('Görev',name+' eski sürüm çatışması',lambda:req(p,'PUT',wp,{**work,'clientRequestId':f'five_stale_request_{i}'},409))
  check('Onay',name+' öğrenci onaylayamaz',lambda:req(p,'POST',f'/api/v1/tasks/{task}/review',{'decision':'approved','expectedTaskVersion':1},403))
  check('Onay',name+' gönderildi tamamlanmadı',lambda:same(next(t for t in snap(p)['tasks'] if t['id']==task)['reviewStatus'],'submitted'))
  check('Onay',name+' koç onaylar',lambda:req(coach,'POST',f'/api/v1/tasks/{task}/review',{'decision':'approved','expectedTaskVersion':1}))
  check('Onay',name+' sonuç silinemez',lambda:req(coach,'DELETE',f'/api/coach/tasks/{task}',status=409))
  check('Günlük',name+' bağımsız oturum',lambda:req(p,'POST','/api/v1/study-sessions',{'studentId':sid,'date':day,'subject':'Türkçe','minutes':15},201))
  check('Günlük',name+' haftalık gerçek süre',lambda:same(snap(p)['insights'][0]['periods']['week']['recordedMinutes'],45+i))
  check('Konu',name+' öğrenci ölçümü',lambda:req(p,'POST','/api/v1/topic-assessments',{'studentId':sid,'topicId':tid,'date':day,'stage':'initial','correct':8,'wrong':2,'blank':0,'actualMinutes':20},201))
  check('Konu',name+' öğrenci onay veremez',lambda:req(p,'POST',path+'/verify',{},403))
  check('Konu',name+' tek ölçümle koç onay veremez',lambda:req(coach,'POST',path+'/verify',{},409))
  check('Konu',name+' koç notu öğrenciye sızmıyor',lambda:yes('COACH_SECRET' not in json.dumps(snap(p))))
  check('Görüşme',name+' görüşme oluştur',lambda:req(coach,'POST','/api/v1/meetings',{'studentId':sid,'date':day,'time':'14:00','topic':'Haftalık izleme','privateNotes':'MEETING_SECRET','sharedSummary':'Özet'},201))
  check('Görüşme',name+' özel not gizli',lambda:yes('MEETING_SECRET' not in json.dumps(snap(p))))
  check('Hedef',name+' haftalık hedef',lambda:req(coach,'PUT','/api/v1/period-goals',{'studentId':sid,'periodType':'week','periodStart':str(today-timedelta(days=today.weekday())),'minutesGoal':600}))
  check('Hedef',name+' motivasyon',lambda:req(coach,'POST','/api/v1/motivation',{'studentId':sid,'message':'Sentetik mesaj'},201))
  for kind in ['TYT', 'YDT' if track=='Dil' else 'AYT']:
   key=kind if kind!='AYT' else 'AYT-'+track
   for j in range(2):
    pct=([.50,.75],[.75,.50],[.60,.60],[.40,.65])[i][j]
    sections=[{'name':n,'correct':int(m*pct),'wrong':0} for n,m in SUBJECTS[key]]
    check('Deneme',f'{name} {kind} {j+1}',lambda:req(coach,'POST','/api/v1/exams',{'studentId':sid,'date':day,'type':kind,'examName':f'{kind} {j+1}','subjects':sections},201))
   check('Deneme',f'{name} {kind} yönü',lambda kind=kind,i=i:same((lambda d:(d>0)-(d<0))(snap(p)['insights'][0]['comparison'][kind]['delta']),[1,-1,0,1][i]))
  check('İzolasyon',name+' diğer öğrencinin raporu',lambda:req(p,'GET',f'/api/v1/students/{ids[(i+1)%5]}/report.pdf',status=404))
 for sid,p,name,track,email in students:
  check('İzolasyon',name+' snapshot sadece kendisi',lambda:same([s['id'] for s in snap(p)['students']],[sid]))
  check('Rapor',name+' JSON tek öğrenci',lambda:same([s['id'] for s in req(coach,'GET',f'/api/v1/students/{sid}/export.json').json()['students']],[sid]))
  for period in ['week','month','all']:
   def pdf():
    response=req(coach,'GET',f'/api/v1/students/{sid}/report.pdf?period={period}')
    pages=PdfReader(BytesIO(response.content)).pages
    assert pages
    text=' '.join(page.extract_text() for page in pages)
    assert name in text
    assert all(other[2] not in text for other in students if other[0]!=sid)
    return f'{len(pages)} sayfa'
   check('Rapor',name+' PDF '+period,pdf)
  check('Öneri',name+' öneri',lambda:req(coach,'GET',f'/api/v1/students/{sid}/plan-suggestions'))
  check('Öneri',name+' karar destek',lambda:req(coach,'GET',f'/api/v1/students/{sid}/decision-support'))
 check('Yetki','Veli öğrenci çalışması göremez: başka öğrenci',lambda:req(parent,'GET',f'/api/v1/students/{ids[1]}/export.json',status=404))
 check('Yetki','Salt okunur asistan görev atayamaz',lambda:req(read,'POST','/api/v1/tasks',{'studentId':ids[1],'date':day,'subject':'Türkçe','title':'Deneme','minutes':20},404))
 check('Yetki','Yetkili asistan görev atar',lambda:req(edit,'POST','/api/v1/tasks',{'studentId':ids[2],'date':day,'subject':'Türkçe','title':'Asistan görevi','minutes':20},201))
 check('Yetki','Yetkili asistan kapsam dışına görev atayamaz',lambda:req(edit,'POST','/api/v1/tasks',{'studentId':ids[0],'date':day,'subject':'Türkçe','title':'Deneme','minutes':20},404))
 check('Güvenlik','Veli özel not yok',lambda:yes('WORK_0' not in json.dumps(snap(parent)) and 'COACH_SECRET' not in json.dumps(snap(parent))))
 # New exploratory acceptance criteria, independent student empty until probe.
 sid,p,*_=students[4];tid=topicids[0];top=next(t for t in topics if t['id']==tid)
 check('Kenar durum','Boş öğrencide görev/konu/deneme yok',lambda:same([len(snap(p)[k]) for k in ['tasks','studentTopics','exams']],[0,0,0]))
 check('Kenar durum','Atanmamış konuya ölçüm engeli',lambda:req(p,'POST','/api/v1/topic-assessments',{'studentId':sid,'topicId':tid,'date':day,'stage':'initial','correct':8,'wrong':2,'blank':0},403))
 # Business-identity regression across all five accounts, after empty-state checks.
 for stid,pc,pname,track,mail in students:
  payload={'studentId':stid,'date':day,'type':'TYT','examName':'QA Mükerrer Deneme','subjects':[{'name':n,'correct':7,'wrong':1} for n,_ in SUBJECTS['TYT']]}
  sub=req(pc,'POST','/api/v1/exams',payload,201).json()['id']
  check('Mükerrer',pname+' ikinci bildirim reddedilir',lambda:req(pc,'POST','/api/v1/exams',{**payload,'examName':'  qa  mükerrer deneme '},409))
  check('Mükerrer',pname+' koç paralel kayıt oluşturamaz',lambda:req(coach,'POST','/api/v1/exams',payload,409))
  check('Mükerrer',pname+' iade',lambda:req(coach,'POST',f'/api/v1/exam-submissions/{sub}/review',{'decision':'returned','feedback':'Kontrol'}))
  revised=req(pc,'POST','/api/v1/exams',payload,201).json()['id']
  check('Mükerrer',pname+' revizyon bağlantısı',lambda: same(next(x for x in snap(pc)['examSubmissions'] if x['id']==revised)['previousId'],sub))
  check('Mükerrer',pname+' onay',lambda:req(coach,'POST',f'/api/v1/exam-submissions/{revised}/review',{'decision':'approved'}))
  check('Mükerrer',pname+' onaylı kayıt tekrar gönderilemez',lambda:req(pc,'POST','/api/v1/exams',payload,409))
  check('Mükerrer',pname+' tek onaylı kayıt',lambda:same(sum(x['examName']==payload['examName'] for x in snap(pc)['exams']),1))
 # Keep one submitted linked task per pupil with assignments to verify cross-screen states.
 for ix,(stid,pc,pname,track,mail) in enumerate(students[:4]):
  tid2=topicids[ix]
  pending=req(coach,'POST','/api/v1/tasks',{'studentId':stid,'date':day,'subject':'Matematik','title':'QA Durum Denetimi','minutes':30,'topicId':tid2,'questionGoal':10},201).json()['id']
  req(pc,'PUT',f'/api/v1/tasks/{pending}/work',{'date':day,'actualMinutes':20,'correct':8,'wrong':2,'blank':0,'note':'QA','expectedTaskVersion':0})
 # Browser: actual Chromium DOM, API bridge with separate login per role; no live HTTP transport.
 try:
  with sync_playwright() as pw:
   browser=pw.chromium.launch(executable_path=os.environ.get('PUSULA_CHROMIUM') or ('/usr/bin/chromium' if Path('/usr/bin/chromium').exists() else None),headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
   for email,expected,role in [('coach@example.test',5,'coach')]+[(x[4],1,'student') for x in students]+[('veli@example.test',1,'parent'),('asistan-read@example.test',2,'assistant'),('asistan-edit@example.test',2,'assistant')]:
    api=TestClient(app);page=browser.new_page(viewport={'width':1440,'height':900},reduced_motion='reduce');page.set_default_timeout(12000);errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
    def bridge(path,method,body):
     headers={**H,'Content-Type':'application/json'} if body is not None else H
     r=api.request(method,path,headers=headers,content=body);return {'status':r.status_code,'body':r.text}
    page.expose_function('testApi',bridge);page.set_content('<html lang="tr"><body><div id="root"></div><div id="toast"></div></body></html>');page.evaluate("()=>{window.fetch=async (path,opts={})=>{const r=await window.testApi(path,opts.method||'GET',opts.body||null);return {status:r.status,ok:r.status>=200&&r.status<300,json:async()=>JSON.parse(r.body)}}}")
    for css in ['style.css','premium.css']:page.add_style_tag(path='static/'+css)
    page.add_script_tag(content='\n'.join(Path('static',f).read_text(encoding='utf-8') for f in ['app.js','features.js','decisions.js','measurement.js','premium.js','experience.js','offline.js','milestones.js','work.js','outbox.js','coaching.js','command_center.js','ecosystem.js','advanced.js','push.js','offline_ecosystem.js']))
    page.locator('#email').fill(email);page.locator('#password').fill(PW);page.locator('#loginForm button[type=submit]').click();page.locator('.side [data-nav=overview]').wait_for(timeout=10000)
    nav=page.locator('.side [data-nav]').evaluate_all('els=>els.map(e=>e.dataset.nav)')
    for key in nav:
     def menu():
      errors.clear();page.locator(f'.side [data-nav={key}]').click();assert page.locator('#content').inner_text().strip();assert not errors,errors
      if role=='coach' and key=='overview':page.locator('.cc-student').first.wait_for(timeout=10000);assert page.locator('.cc-student').count()==5
      if role!='student' and key in ['study','tasks']:assert page.locator('[data-work],[data-task-toggle]').count()==0
      if role=='student' and key=='topics' and email=='p4@example.test':assert page.locator('.topic-line').count()==0
      if key=='topics' and (role=='coach' or role=='student' and email!='p4@example.test'):
       page.locator('[data-lesson=Matematik]').click();assert 'Koç onayı bekliyor' in page.locator('.topic-list').inner_text()
      if role=='student':assert page.locator('#v1Student,[data-task-review],[data-exam-review]').count()==0
      if role=='assistant' and email=='asistan-read@example.test':assert page.locator('[data-vopen=task],[data-vopen=goal],[data-vopen=exam],[data-vopen=meeting],[data-vopen=motivation],[data-topic-add],[data-topic-task],[data-task-review],[data-exam-review]').count()==0
      assert ('reviews' in nav)==(role=='coach') and ('feedback' in nav)==(role=='student')
     check('Chromium',email+' '+key,menu)
    page.close();api.close()
   browser.close()
 except Exception as e: check('Chromium','Tarayıcı çalıştırma',lambda:(_ for _ in ()).throw(RuntimeError(str(e))))
 check('Kenar durum','Öğrenci günlükten atanmamış konu oluşturamaz',lambda:req(p,'POST','/api/v1/study-sessions',{'studentId':sid,'date':day,'subject':top['subject'],'topicId':tid,'minutes':15},403))
 check('Kenar durum','Gelecek tarihli gerçekleşmiş günlük reddedilmeli',lambda:req(p,'POST','/api/v1/study-sessions',{'studentId':sid,'date':str(today+timedelta(days=7)),'subject':'Türkçe','minutes':15},422))
 check('Kenar durum','Atanmamış konuyu ölçümle açma (günlükten sonra)',lambda:req(p,'POST','/api/v1/topic-assessments',{'studentId':sid,'topicId':tid,'date':day,'stage':'initial','correct':8,'wrong':2,'blank':0},403))
 # New task-bound workflow for all five students; keep old scenario results distinct.
 for wsid,wp,wname,wtrack,wemail in students:
  def unified_case():
   before=snap(wp);used={x['topicId'] for x in before['studentTopics']}|{x['topicId'] for x in before['tasks'] if x.get('topicId')}
   catalog=snap(coach)['topics'];wt=next(x for x in catalog if x['examType']=='TYT' and x['subject']=='Matematik' and x['id'] not in used)
   start=str(today-timedelta(days=3));task=req(coach,'POST','/api/v1/tasks',{'studentId':wsid,'date':start,'subject':'Matematik','topicId':wt['id'],'title':'Birleşik eksik konu','minutes':30,'questionGoal':20,'kind':'practice','workflowType':'missing','autoRepeat':True},201).json()['id']
   work={'date':start,'actualMinutes':30,'correct':17,'wrong':2,'blank':1,'note':'Birleşik çalışma','expectedTaskVersion':0,'expectedRecordedAt':None,'clientRequestId':'unified_five_'+wsid}
   url=f'/api/v1/tasks/{task}/work';req(coach,'PUT',url,work,403);first=req(wp,'PUT',url,work).json();same(req(wp,'PUT',url,work).json(),first)
   pending=snap(wp);same(len(pending['topicAssessments']),len(before['topicAssessments']));same(len(pending['studySessions']),len(before['studySessions'])+1)
   req(coach,'POST',f'/api/v1/tasks/{task}/review',{'decision':'approved','expectedTaskVersion':1})
   fresh=snap(wp);same(len([x for x in fresh['topicAssessments'] if x.get('taskId')==task]),1)
   repeat=[x for x in fresh['tasks'] if x.get('workflowType')=='repeat' and x['topicId']==wt['id']];same(len(repeat),1);rt=repeat[0]['id']
   req(wp,'PUT',f'/api/v1/tasks/{rt}/work',{**work,'date':day,'correct':16,'wrong':4,'blank':0,'clientRequestId':'unified_again_'+wsid})
   req(coach,'POST',f'/api/v1/tasks/{rt}/review',{'decision':'approved','expectedTaskVersion':1})
   fresh=snap(wp);same(len(fresh['studySessions']),len(before['studySessions'])+2);same(len([x for x in fresh['topicAssessments'] if x['topicId']==wt['id']]),2)
   req(wp,'POST',f'/api/v1/students/{wsid}/topics/{wt["id"]}/verify',{},403)
   req(coach,'POST',f'/api/v1/students/{wsid}/topics/{wt["id"]}/verify',{})
   same(next(x['status'] for x in snap(wp)['studentTopics'] if x['topicId']==wt['id']),'mastered')
  check('Birleşik görev',wname+' görev → ölçüm → tekrar → koç onayı',unified_case)
 check('Arşiv','Öğrenci arşivleme',lambda:req(coach,'POST',f'/api/v1/coach/students/{sid}/archive'))
 check('Arşiv','Arşiv sonrası koç 4 öğrenci',lambda:same(len(snap(coach)['students']),4))
 check('Arşiv','Arşivlenen oturum iptal',lambda:req(p,'GET','/api/v1/snapshot',status=401))
Path(os.environ.get('PUSULA_QA_REPORT','five_student_results.json')).write_text(json.dumps(results,ensure_ascii=False,indent=2), encoding='utf-8')
print('TOTAL',len(results),'PASS',sum(x['status']=='PASS' for x in results),'FAIL',sum(x['status']=='FAIL' for x in results),flush=True)

if any(r['status']!='PASS' for r in results):sys.exit(1)
