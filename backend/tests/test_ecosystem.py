from datetime import timedelta
from test_achievement import env,api,local_today
from server import db
E='/api/v1/ecosystem'
def ws(c,sid):return c.get(f'{E}/students/{sid}/workspace').json()

def test_blocks_and_buffer(env):
    c,o,par,p,sid,topic,task=env;day=local_today();path=E+f'/tasks/{task}/block';b={'startMinute':540,'expectedTaskVersion':0}
    assert api(o,'PUT',path,b).status_code==404
    assert api(p,'PUT',path,b).status_code==403
    assert api(c,'PUT',path,{**b,'startMinute':1420}).status_code==422
    assert api(c,'PUT',path,b).status_code==200
    assert api(c,'PUT',path,b).status_code==409
    assert ws(p,sid)['blocks'][0]['start_minute']==540
    assert par.get(f'{E}/students/{sid}/workspace').status_code==403
    path2=E+f'/students/{sid}/reserve';r={'day':str(day),'startMinute':560,'endMinute':620,'kind':'rest'}
    assert api(c,'POST',path2,r).status_code==409
    a=api(c,'POST',path2,{**r,'startMinute':600,'endMinute':660,'kind':'buffer'});assert a.status_code==201;rid=a.json()['id']
    assert api(c,'PUT',path,{'startMinute':600,'expectedTaskVersion':1}).status_code==409
    assert api(c,'PATCH',f'/api/v1/coaching/tasks/{task}/date',{'date':str(day-timedelta(days=1)),'expectedTaskVersion':1}).status_code==200
    assert ws(c,sid)['blocks'][0]['start_minute'] is None
    assert api(c,'POST',E+f'/tasks/{task}/catch-up',{'reserveId':rid,'expectedTaskVersion':2}).status_code==200
    w=ws(c,sid);assert w['blocks'][0]['start_minute']==600 and w['reserves'][0]['start_minute']==645
    assert api(c,'POST',E+f'/tasks/{task}/catch-up',{'reserveId':rid,'expectedTaskVersion':3}).status_code==409

def test_resource_evidence_and_overlap(env):
    c,o,par,p,sid,topic,task=env;day=str(local_today())
    r=api(c,'POST','/api/v1/coaching/resources',{'name':'Kitap','subject':'Matematik'}).json()['id'];path=E+f'/resources/{r}/metadata';meta={'unit':'test','totalUnits':100,'difficulty':'intermediate'}
    assert api(o,'PUT',path,meta).status_code==404;assert api(c,'PUT',path,meta).status_code==200
    body={'resourceId':r,'start':1,'end':10,'expectedTaskVersion':0};link=E+f'/tasks/{task}/resource'
    assert api(c,'PUT',link,{**body,'end':101}).status_code==422;assert api(c,'PUT',link,body).status_code==200
    actual=E+f'/tasks/{task}/resource-progress';x={'start':1,'end':6,'expectedTaskVersion':1}
    assert api(c,'PUT',actual,x).status_code==403;assert api(p,'PUT',actual,{**x,'end':11}).status_code==422;assert api(p,'PUT',actual,x).status_code==200
    assert ws(p,sid)['resources'][0]['percent']==0
    assert api(p,'PUT',f'/api/v1/tasks/{task}/work',{'date':day,'actualMinutes':45,'correct':15,'wrong':5,'blank':0,'expectedTaskVersion':1}).status_code==200
    assert ws(p,sid)['resources'][0]['percent']==0
    assert api(c,'POST',f'/api/v1/tasks/{task}/review',{'decision':'approved','expectedTaskVersion':2}).status_code==200
    assert ws(c,sid)['resources'][0]['percent']==6
    assert api(c,'PUT',path,{**meta,'totalUnits':200}).status_code==409
    other=api(c,'POST','/api/v1/tasks',{'studentId':sid,'date':day,'subject':'Matematik','title':'Tekrar','minutes':20}).json()['id'];payload={**body,'start':4,'end':12}
    assert api(c,'PUT',E+f'/tasks/{other}/resource',payload).status_code==409
    assert api(c,'PUT',E+f'/tasks/{other}/resource',{**payload,'intentionalRepeat':True}).status_code==200
    assert api(p,'PUT',E+f'/tasks/{other}/resource-progress',{'start':4,'end':8,'expectedTaskVersion':1}).status_code==200
    assert api(p,'PUT',f'/api/v1/tasks/{other}/work',{'date':day,'actualMinutes':20,'correct':5,'wrong':0,'blank':0,'expectedTaskVersion':1}).status_code==200
    assert api(c,'POST',f'/api/v1/tasks/{other}/review',{'decision':'approved','expectedTaskVersion':2}).status_code==200
    assert ws(c,sid)['resources'][0]['completedUnits']==8

def test_repeats_and_self_assessment(env):
    c,o,par,p,sid,topic,task=env;body={'studentId':sid,'topicId':topic,'reason':'knowledge','note':'Hata','clientRequestId':'ecosystem-error-test-0001'}
    a=api(p,'POST','/api/v1/coaching/errors',body);assert a.status_code==201;assert api(p,'POST','/api/v1/coaching/errors',body).json()==a.json()
    w=ws(p,sid);assert [r['offset_days'] for r in w['repeats']]==[7,21];r=w['repeats'][0];path=E+f'/repeats/{r["id"]}/result'
    assert api(p,'POST',path,{'outcome':'understood'}).status_code==409
    assert api(o,'POST',path,{'outcome':'retry'}).status_code==403
    with db.connect(write=True) as cx:cx.execute('UPDATE ecosystem_repeats SET due=? WHERE id=?',(str(local_today()),r['id']))
    assert api(p,'POST',path,{'outcome':'retry'}).status_code==200;assert api(p,'POST',path,{'outcome':'retry'}).status_code==409
    assert len(ws(c,sid)['repeats'])==3
    assert api(p,'PUT',E+f'/students/{sid}/topics/{topic}/self-assessment',{'level':'confident'}).status_code==200
    assert not p.get('/api/v1/snapshot').json()['topicVerifications']
    assert api(c,'PUT',E+f'/students/{sid}/topics/{topic}/self-assessment',{'level':'confident'}).status_code==403

def test_message_isolation_replay_and_groups(env):
    c,o,par,p,sid,topic,task=env;path=E+f'/students/{sid}/messages';body={'text':'Öğrenciye özel','clientRequestId':'ecosystem-message-00001'}
    a=api(c,'POST',path,body);assert a.status_code==201;assert api(c,'POST',path,body).json()==a.json();assert api(c,'POST',path,{**body,'text':'Değişik'}).status_code==409
    assert len(p.get(path).json())==1 and par.get(path).json()==[] and o.get(path).status_code==404
    assert api(par,'POST',path,{'text':'Veli','channel':'parent','clientRequestId':'ecosystem-parent-0001'}).status_code==201
    assert len(p.get(path).json())==len(par.get(path).json())==1
    assert api(p,'POST',path,{'text':'Yetkisiz','channel':'parent','clientRequestId':'ecosystem-parent-0002'}).status_code==403
    mid=a.json()['id'];assert api(par,'POST',E+f'/messages/{mid}/read',{}).status_code==404;assert api(p,'POST',E+f'/messages/{mid}/read',{}).status_code==200
    assert p.get(path).json()[0]['read_at']
    assert api(c,'POST',E+'/groups',{'name':'Mezun','studentIds':[sid]}).status_code==201;assert o.get(E+'/groups').json()==[] and len(c.get(E+'/groups').json())==1
    assert api(c,'POST',E+'/announcements',{'studentIds':[sid,sid],'text':'Kamp','clientRequestId':'ecosystem-announcement-001'}).json()['sent']==1
    assert len(p.get(path).json())==2 and len(par.get(path).json())==1

def test_meeting_links_and_actions(env):
    c,o,par,p,sid,topic,task=env;day=str(local_today())
    m=api(c,'POST','/api/v1/meetings',{'studentId':sid,'date':day,'time':'17:00','topic':'Görüşme'});assert m.status_code==201;mid=m.json()['id']
    path=E+f'/meetings/{mid}/link';assert api(c,'PUT',path,{'url':'https://meet.google.com.evil.test/a'}).status_code==422
    assert api(c,'PUT',path,{'url':'https://meet.google.com/abc-defg-hij'}).status_code==200;assert ws(p,sid)['meetingLinks'][0]['url'].startswith('https://meet.google.com/')
    assert api(o,'PUT',path,{'url':'https://zoom.us/j/123'}).status_code==404
    a={'actionKey':'1','title':'Problem testi','subject':'Matematik','date':day,'minutes':20,'questionGoal':10};path=E+f'/meetings/{mid}/actions'
    assert api(c,'POST',path,a).status_code==201;assert api(c,'POST',path,a).status_code==409;assert len(ws(p,sid)['meetingActions'])==1;assert api(p,'POST',path,a).status_code==403

def test_atomic_resource_submission_and_migration(env):
    c,o,par,p,sid,topic,task=env;day=str(local_today())
    r=api(c,'POST','/api/v1/coaching/resources',{'name':'Atomik kitap','subject':'Matematik'}).json()['id']
    assert api(c,'PUT',E+f'/resources/{r}/metadata',{'unit':'page','totalUnits':50,'difficulty':'beginner'}).status_code==200
    assert api(c,'PUT',E+f'/tasks/{task}/resource',{'resourceId':r,'start':5,'end':10,'expectedTaskVersion':0}).status_code==200
    b={'date':day,'actualMinutes':45,'correct':15,'wrong':5,'blank':0,'expectedTaskVersion':1,'resourceStart':5,'resourceEnd':11,'clientRequestId':'atomic-resource-0001'}
    path=f'/api/v1/tasks/{task}/work';assert api(p,'PUT',path,b).status_code==422
    assert not p.get('/api/v1/snapshot').json()['taskResults']
    b['resourceEnd']=8;a=api(p,'PUT',path,b);assert a.status_code==200;assert api(p,'PUT',path,b).json()==a.json()
    assert api(c,'POST',f'/api/v1/tasks/{task}/review',{'decision':'approved','expectedTaskVersion':2}).status_code==200
    assert ws(p,sid)['resources'][0]['completedUnits']==4
    with db.connect(write=True) as cx:cx.execute('PRAGMA user_version=10011')
    db.init_db()
    assert ws(p,sid)['resources'][0]['completedUnits']==4
    with db.connect() as cx:assert cx.execute('PRAGMA user_version').fetchone()[0]==10015 and cx.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
