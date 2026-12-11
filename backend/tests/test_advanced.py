from datetime import timedelta
from test_achievement import env,api,local_today
from server import db
from server.coaching import latest_report_week
import base64
A='/api/v1/advanced'
E='/api/v1/ecosystem'

def test_atomic_exam_and_review(env):
    c,o,par,p,sid,topic,_=env;day=str(local_today())
    task=api(c,'POST','/api/v1/tasks',{'studentId':sid,'date':day,'subject':'Matematik','title':'TYT denemesi','minutes':165,'kind':'exam','workflowType':'exam'}).json()['id']
    url=f'/api/v1/tasks/{task}/work';sections=[{'name':n,'correct':10,'wrong':2} for n in ('Türkçe','Sosyal','Matematik','Fen')]
    exam={'studentId':sid,'date':day,'type':'TYT','examName':'Deneme 1','subjects':sections}
    body={'date':day,'actualMinutes':165,'correct':40,'wrong':8,'blank':72,'expectedTaskVersion':0,'exam':exam,'clientRequestId':'test-exam-atomic-00001'}
    assert api(p,'PUT',url,{**body,'blank':71}).status_code==422
    with db.connect() as cx:
        assert cx.execute('SELECT count(*) FROM exam_submissions').fetchone()[0]==0
        assert cx.execute('SELECT count(*) FROM task_results').fetchone()[0]==0
    assert api(c,'PUT',url,body).status_code==403
    result=api(p,'PUT',url,body);assert result.status_code==200,result.text
    assert api(p,'PUT',url,body).json()==result.json()
    snap=p.get('/api/v1/snapshot').json();sub=snap['examSubmissions'][0];assert sub['linkedTaskId']==task and not snap['exams']
    assert api(c,'POST',f'/api/v1/exam-submissions/{sub["id"]}/review',{'decision':'approved'}).status_code==409
    review=f'/api/v1/tasks/{task}/review';assert api(o,'POST',review,{'decision':'approved','expectedTaskVersion':1}).status_code==404
    assert api(c,'POST',review,{'decision':'returned','feedback':'Düzelt','expectedTaskVersion':1}).status_code==200
    assert api(p,'POST','/api/v1/exams',exam).status_code==409
    snap=p.get('/api/v1/snapshot').json();r=next(x for x in snap['taskResults'] if x['taskId']==task)
    body.update(expectedTaskVersion=2,expectedRecordedAt=r['recordedAt'],clientRequestId='test-exam-atomic-00002')
    assert api(p,'PUT',url,body).status_code==200
    assert api(c,'POST',review,{'decision':'approved','expectedTaskVersion':3}).status_code==200
    snap=p.get('/api/v1/snapshot').json();assert len(snap['exams'])==1 and len([x for x in snap['studySessions'] if x['taskId']==task])==1
    assert sorted(s['status'] for s in snap['examSubmissions'])==['approved','returned']

def test_move_publish_profile(env):
    c,o,par,p,sid,topic,task=env;day=local_today();week=day-timedelta(days=day.weekday());path=A+f'/tasks/{task}/move'
    body={'day':str(day),'startMinute':600,'expectedTaskVersion':0}
    assert api(o,'PUT',path,body).status_code==404;assert api(c,'PUT',path,body).status_code==200;assert api(c,'PUT',path,body).status_code==409
    path=A+f'/students/{sid}/plans';b={'weekStart':str(week),'expectedRevision':0,'reason':'İlk plan'}
    assert api(p,'POST',path,b).status_code==403;assert api(c,'POST',path,b).status_code==201;assert api(c,'POST',path,b).status_code==409
    assert api(c,'PUT',A+f'/tasks/{task}/move',{**body,'startMinute':660,'expectedTaskVersion':1}).status_code==200
    assert api(c,'POST',path,{**b,'expectedRevision':1,'reason':'Güncellendi'}).status_code==201
    rows=p.get(path+'?weekStart='+str(week)).json();assert [x['tasks'][0]['start_minute'] for x in rows]==[660,600] and rows[0]['reason'] is None
    path=A+f'/students/{sid}/profile';b={'expectedRevision':0,'obp':450,'targetRank':10000,'availableFrom':540,'availableTo':1260}
    assert api(o,'PUT',path,b).status_code==404;assert api(c,'PUT',path,b).status_code==200;assert api(c,'PUT',path,b).status_code==409;assert p.get(path).json()['obp']==450

def test_report_sharing_and_billing(env):
    c,o,par,p,sid,topic,task=env;week=str(latest_report_week());assert c.get(f'/api/v1/coaching/students/{sid}/weekly-summary?weekStart={week}').status_code==200
    path=A+f'/students/{sid}/report-share';body={'parentId':'parent','weekStart':week,'hours':1}
    assert api(o,'POST',path,body).status_code==404;result=api(c,'POST',path,body);assert result.status_code==201,result.text
    r=result.json();assert api(p,'POST',A+'/report-share/read',{'token':r['token']}).status_code==403
    assert api(par,'POST',A+'/report-share/read',{'token':r['token']}).json()['weekStart']==week
    assert c.delete(A+'/report-share/'+r['shareId'],headers={'X-Pusula-Request':'1'}).status_code==200
    assert api(par,'POST',A+'/report-share/read',{'token':r['token']}).status_code==404
    path=A+f'/students/{sid}/billing';body={'expectedRevision':0,'endDate':str(local_today()),'amountMinor':100000,'state':'paid'}
    assert api(c,'PUT',path,body).status_code==200;assert api(c,'PUT',path,body).status_code==409;assert p.get(path).status_code==403;assert o.get(path).status_code==404

def test_curriculum_matrix_and_attachments(env):
    c,o,par,p,sid,topic,task=env;path=A+'/curriculum/import';body={'year':2027,'sourceUrl':'https://www.meb.gov.tr/example','topics':[{'examType':'TYT','subject':'Matematik','unit':'Deneme ünite','title':'Deneme konusu'}]}
    assert api(c,'POST',path,{**body,'sourceUrl':'https://meb.gov.tr.evil.test'}).status_code==422
    assert api(c,'POST',path,body).status_code==201;assert api(c,'POST',path,body).json()['alreadyImported'];assert o.get(A+'/curriculum/imports').json()==[]
    r=api(c,'POST','/api/v1/coaching/resources',{'name':'Kitap','subject':'Matematik'}).json()['id'];assert api(c,'PUT',E+f'/resources/{r}/metadata',{'totalUnits':100,'unit':'test','difficulty':'beginner'}).status_code==200
    assert api(c,'PUT',A+f'/resources/{r}/topics',{'topicId':topic,'start':1,'end':10}).status_code==200
    assert api(c,'PUT',E+f'/tasks/{task}/resource',{'resourceId':r,'start':1,'end':10,'expectedTaskVersion':0}).status_code==200
    assert api(p,'PUT',f'/api/v1/tasks/{task}/work',{'date':str(local_today()),'actualMinutes':45,'correct':10,'wrong':0,'blank':0,'expectedTaskVersion':1,'resourceStart':1,'resourceEnd':6}).status_code==200
    assert api(c,'POST',f'/api/v1/tasks/{task}/review',{'decision':'approved','expectedTaskVersion':2}).status_code==200
    assert p.get(A+f'/students/{sid}/resource-matrix').json()[0]['completed']==6
    msg=api(c,'POST',E+f'/students/{sid}/messages',{'text':'Dosya','clientRequestId':'attachment-test-0001'}).json()['id'];path=A+f'/messages/{msg}/attachment';body={'filename':'not.txt','mime':'text/plain','dataBase64':base64.b64encode(b'abc').decode()}
    assert api(p,'PUT',path,body).status_code==404;assert api(c,'PUT',path,body).status_code==200;assert p.get(path).content==b'abc' and par.get(path).status_code==404 and o.get(path).status_code==404

def test_institution_and_reference(env):
    c,o,par,p,sid,topic,task=env;assert api(c,'POST',A+'/institutions',{'name':'Kurum A'}).status_code==201
    inv=api(c,'POST',A+'/institutions/invite',{'email':'other@example.test'}).json()['token'];assert api(p,'POST',A+'/institutions/join',{'token':inv}).status_code==403;assert api(o,'POST',A+'/institutions/join',{'token':inv}).status_code==200
    assert len(c.get(A+'/institutions/mine').json()['members'])==2;assert o.get(f'/api/v1/students/{sid}/plan-suggestions').status_code==404
    points=[{'tyt':90,'ayt':60+(i%5),'obp':450,'rank':10000+i*100} for i in range(20)]
    ref=api(c,'POST',A+'/rank-references',{'year':2025,'track':'Sayısal','source':'Sentetik test verisi','points':points});assert ref.status_code==201,ref.text
    body={'referenceId':ref.json()['id'],'tyt':90,'ayt':60,'obp':450,'deltaAyt':5}
    result=api(p,'POST',A+f'/students/{sid}/rank-scenario',body);assert result.status_code==200,result.text;assert result.json()['scenario']['count']>=5
    assert api(o,'POST',A+f'/students/{sid}/rank-scenario',body).status_code==404

def test_normalization_and_crop_replay(env):
    from PIL import Image
    from io import BytesIO
    c,o,par,p,sid,topic,task=env;day=str(local_today());sections=[{'name':n,'correct':10,'wrong':2} for n in ('Türkçe','Sosyal','Matematik','Fen')]
    assert api(c,'POST','/api/v1/exams',{'studentId':sid,'date':day,'type':'TYT','examName':'Referans sınav','subjects':sections}).status_code==201
    body={'examType':'TYT','examName':'Referans sınav','examDate':day,'source':'Sentetik norm referansı','mean':28,'sd':10,'n':100}
    assert api(c,'POST',A+'/normalization/reference',body).status_code==201
    n=p.get(A+f'/students/{sid}/normalization').json()[0];assert n['z']==1 and not n['verifiedNational']
    image=BytesIO();Image.new('RGB',(100,80),'white').save(image,'PNG');body={'studentId':sid,'reason':'knowledge','note':'Kırpılan soru','imageBase64':base64.b64encode(image.getvalue()).decode(),'crop':[0,0,.5,.5],'clientRequestId':'cropped-image-00001'}
    result=api(p,'POST','/api/v1/coaching/errors',body);assert result.status_code==201,result.text
    assert api(p,'POST','/api/v1/coaching/errors',body).json()==result.json()
    with Image.open(BytesIO(p.get('/api/v1/coaching/errors/'+result.json()['id']+'/image').content)) as im:assert im.size==(50,40)
    with db.connect(write=True) as cx:
        rep=cx.execute('SELECT id FROM ecosystem_repeats WHERE student_id=? ORDER BY due',(sid,)).fetchone()[0];cx.execute('UPDATE ecosystem_repeats SET due=? WHERE id=?',(day,rep))
    path=E+f'/repeats/{rep}/result';body={'outcome':'understood','clientRequestId':'repeat-replay-000001'}
    assert api(p,'POST',path,body).status_code==200;assert api(p,'POST',path,body).status_code==200;assert api(p,'POST',path,{**body,'outcome':'retry'}).status_code==409
    with db.connect(write=True) as cx:cx.execute('PRAGMA user_version=10012')
    db.init_db()
    with db.connect() as cx:assert cx.execute('PRAGMA user_version').fetchone()[0]==10015 and cx.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
