from test_achievement import env,api,local_today
from server import db
from datetime import timedelta
C='/api/v1/coaching'
def test_auto_approval_and_exception(env):
    c,o,par,p,sid,topic,task=env
    day=str(local_today())
    def new(mode,priority='medium',kind='practice'):
        r=api(c,'POST','/api/v1/tasks',{'studentId':sid,'date':day,'subject':'Matematik','title':'Akıllı görev','minutes':40,'topicId':topic,'questionGoal':20,'approvalMode':mode,'priority':priority,'kind':kind,'resourceName':'3D TYT','pageOrTestRange':'112–118'})
        assert r.status_code==201,r.text;return r.json()['id']
    for mode,pri,kind,minutes,correct,wrong,expected in [('direct','medium','practice',10,1,0,'submitted'),('direct','medium','practice',40,12,5,'approved'),('direct','medium','practice',40,2,18,'submitted'),('conditional','medium','practice',35,12,5,'approved'),('conditional','medium','practice',10,1,4,'submitted'),('conditional','medium','practice',40,2,18,'submitted'),('direct','high','practice',40,20,0,'submitted'),('direct','medium','exam',40,20,0,'submitted'),('manual','medium','practice',40,20,0,'submitted')]:
        tid=new(mode,pri,kind);body={'date':day,'actualMinutes':minutes,'correct':correct,'wrong':wrong,'blank':0,'expectedTaskVersion':0,'clientRequestId':'replay_'+tid}
        assert api(c,'PUT',f'/api/v1/tasks/{tid}/work',body).status_code==403
        r=api(p,'PUT',f'/api/v1/tasks/{tid}/work',body);assert r.status_code==200,r.text;assert r.json()['reviewStatus']==expected
        assert api(p,'PUT',f'/api/v1/tasks/{tid}/work',body).json()==r.json()
        snap=p.get('/api/v1/snapshot').json();t=next(x for x in snap['tasks'] if x['id']==tid);assert t['done']==(expected=='approved');assert t['resourceName']=='3D TYT';assert t['approvalSource']==('automatic' if expected=='approved' else '')
        assert len([x for x in snap['studySessions'] if x['taskId']==tid])==1
        assert not snap['topicVerifications']
    assert api(p,'POST',C+'/bulk-review',{'tasks':[{'id':task,'version':0}]}).status_code==403
    assert api(c,'POST',C+'/bulk-review',{'tasks':[{'id':tid,'version':1},{'id':task,'version':0}]}).json()['results'][0]['ok']

def test_proposal_and_policy(env):
    c,o,par,p,sid,topic,task=env
    topics=p.get(f'{C}/students/{sid}/catalog').json();tid=next(x['id'] for x in topics if x['id']!=topic and x['subject']=='Matematik')
    body={'studentId':sid,'topicId':tid,'date':str(local_today()),'minutes':20,'correct':7,'wrong':3,'blank':0,'note':'Ek çalışma','clientRequestId':'proposal_request_123'}
    assert api(c,'POST',C+'/proposals',body).status_code==403
    r=api(p,'POST',C+'/proposals',body);assert r.status_code==201,r.text;ident=r.json()['id'];assert api(p,'POST',C+'/proposals',body).json()==r.json()
    assert tid not in [t['id'] for t in p.get('/api/v1/snapshot').json()['topics']]
    assert api(o,'POST',C+f'/proposals/{ident}/review',{'decision':'approved'}).status_code==404
    assert api(p,'POST',C+f'/proposals/{ident}/review',{'decision':'approved'}).status_code==403
    assert api(c,'POST',C+f'/proposals/{ident}/review',{'decision':'approved'}).status_code==200
    assert tid in [t['id'] for t in p.get('/api/v1/snapshot').json()['topics']]
    assert len(p.get('/api/v1/snapshot').json()['studySessions'])==1
    policy={'scope':'topic:'+tid,'firstPercent':65,'secondPercent':60,'delayDays':1,'minQuestions':10}
    assert api(p,'PUT',C+f'/students/{sid}/policy',policy).status_code==403
    assert api(c,'PUT',C+f'/students/{sid}/policy',policy).status_code==200
    for d,stage,correct in [(local_today()-timedelta(days=1),'initial',7),(local_today(),'retention',6)]:
        r=api(p,'POST','/api/v1/topic-assessments',{'studentId':sid,'topicId':tid,'date':str(d),'stage':stage,'correct':correct,'wrong':10-correct,'blank':0});assert r.status_code==201,r.text
    state=next(x for x in c.get('/api/v1/snapshot').json()['premium']['pipeline'] if x['topicId']==tid);assert state['stage']=='ready' and state['policy']['first_pct']==65
    assert api(c,'POST',f'/api/v1/students/{sid}/topics/{tid}/verify',{'firstAssessmentId':state['firstAssessmentId'],'secondAssessmentId':state['secondAssessmentId']}).status_code==200
    with db.connect() as cx:assert cx.execute('SELECT count(*) FROM mastery_policy_history').fetchone()[0]==1

def test_templates_resources_and_reschedule(env):
    c,o,par,p,sid,topic,task=env
    start=local_today()-timedelta(days=local_today().weekday());target=start+timedelta(days=7)
    assert api(c,'POST',C+'/resources',{'name':'3D TYT','subject':'Matematik'}).status_code==201
    assert api(p,'POST',C+'/resources',{'name':'Kötü','subject':'Matematik'}).status_code==403
    r=api(c,'POST',C+'/templates',{'studentId':sid,'weekStart':str(start),'name':'Kamp'});assert r.status_code==201,r.text
    path=C+f'/templates/{r.json()["id"]}/apply';body={'studentIds':[sid],'weekStart':str(target)}
    assert api(o,'POST',path,body).status_code==404;assert api(p,'POST',path,body).status_code==403
    assert api(c,'POST',path,body).json()['created']==1;assert api(c,'POST',path,body).json()['created']==0
    tasks=p.get('/api/v1/snapshot').json()['tasks'];cloned=next(t for t in tasks if t['id']!=task);assert cloned['reviewStatus']=='assigned' and not cloned['done'];assert not p.get('/api/v1/snapshot').json()['taskResults']
    r=api(p,'POST',C+f'/tasks/{task}/reschedule',{'date':str(target),'reason':'Program değişti','expectedTaskVersion':0});assert r.status_code==201,r.text
    path=C+f'/reschedule/{r.json()["id"]}/review';assert api(p,'POST',path,{'decision':'approved'}).status_code==403;assert api(c,'POST',path,{'decision':'approved'}).status_code==200
    assert next(t for t in p.get('/api/v1/snapshot').json()['tasks'] if t['id']==task)['date']==str(target)

def test_errors_checkin_and_parent_summary(env):
    c,o,par,p,sid,topic,task=env
    b={'studentId':sid,'taskId':task,'reason':'attention','note':'Özel çözüm notu'}
    assert api(c,'POST',C+'/errors',b).status_code==403
    assert api(p,'POST',C+'/errors',{**b,'imageBase64':'PGh0bWw+'}).status_code==422
    r=api(p,'POST',C+'/errors',b);assert r.status_code==201,r.text
    assert api(c,'PUT',C+f'/errors/{r.json()["id"]}/review',{'status':'retry','feedback':'Yeniden çöz'}).status_code==200
    for i in range(3):
        assert api(p,'PUT',C+'/checkins',{'studentId':sid,'day':str(local_today()-timedelta(days=i)),'energy':2,'focus':3,'note':'GİZLİ CHECKIN'}).status_code==200
    assert c.get(C+'/workspace').json()['lowEnergyStudents']==[sid]
    assert par.get(C+'/workspace').status_code==403;assert o.get(C+'/workspace').json()['checkins']==[]
    assert 'GİZLİ CHECKIN' not in par.get('/api/v1/snapshot').text
    assert par.get(C+f'/students/{sid}/weekly-summary').status_code==200
    assert o.get(C+f'/students/{sid}/weekly-summary').status_code==404

def test_exam_strategy_approval_and_privacy(env):
    c,o,par,p,sid,topic,task=env
    body={'studentId':sid,'date':str(local_today()),'type':'TYT','examName':'Süre testi','subjects':[{'name':n,'correct':10,'wrong':1,'minutes':30,'strategy':'second_pass'} for n in ['Türkçe','Sosyal','Matematik','Fen']]}
    invalid={**body,'subjects':[{**x,'minutes':60} for x in body['subjects']]};assert api(p,'POST','/api/v1/exams',invalid).status_code==422
    r=api(p,'POST','/api/v1/exams',body);assert r.status_code==201,r.text
    assert api(c,'POST',f'/api/v1/exam-submissions/{r.json()["id"]}/review',{'decision':'approved'}).status_code==200
    assert p.get('/api/v1/snapshot').json()['exams'][0]['subjects'][0]['minutes']==30
    assert 'strategy' not in par.get('/api/v1/snapshot').json()['exams'][0]['subjects'][0]

def test_clone_target_move_image_and_week_boundary(env):
    from server.coaching import latest_report_week
    from datetime import datetime
    from io import BytesIO
    from PIL import Image
    import base64
    c,o,par,p,sid,topic,task=env
    start=local_today()-timedelta(days=local_today().weekday());target=start+timedelta(days=7)
    body={'studentId':sid,'sourceWeek':str(start),'targetWeek':str(target)}
    assert api(p,'POST',C+'/clone-week',body).status_code==403
    assert api(c,'POST',C+'/clone-week',body).json()['created']==1
    assert api(c,'POST',C+'/clone-week',body).json()['created']==0
    assert api(c,'PATCH',C+f'/tasks/{task}/date',{'date':str(target),'expectedTaskVersion':0}).status_code==200
    assert api(c,'PATCH',C+f'/tasks/{task}/date',{'date':str(target),'expectedTaskVersion':0}).status_code==409
    assert api(p,'PUT',C+f'/students/{sid}/target-date',{'date':str(target)}).status_code==403
    assert api(c,'PUT',C+f'/students/{sid}/target-date',{'date':str(target)}).status_code==200
    assert p.get(C+'/workspace').json()['targets'][0]['exam_date']==str(target)
    assert latest_report_week(datetime(2026,11,22,19,59)).isoformat()=='2026-11-09'
    assert latest_report_week(datetime(2026,11,22,20,0)).isoformat()=='2026-11-16'
    path=C+f'/students/{sid}/weekly-summary'
    first=par.get(path).json();assert first==par.get(path).json() and first['generatedAt']
    image=BytesIO();Image.new('RGB',(20,20),'red').save(image,format='PNG')
    r=api(p,'POST',C+'/errors',{'studentId':sid,'taskId':task,'reason':'attention','note':'Fotoğraf testi','imageBase64':base64.b64encode(image.getvalue()).decode()});assert r.status_code==201,r.text
    imgpath=C+f'/errors/{r.json()["id"]}/image';assert c.get(imgpath).content.startswith(b'\xff\xd8')
    assert par.get(imgpath).status_code==403 and o.get(imgpath).status_code==404
