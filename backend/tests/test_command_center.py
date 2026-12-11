from datetime import timedelta
from test_achievement import env,api,local_today
from server import db

PATH='/api/v1/command-center/workspace'

def test_coach_scope_and_inbox(env):
    c,o,par,p,sid,topic,task=env
    assert p.get(PATH).status_code==403
    assert par.get(PATH).status_code==403
    assert o.get(PATH).json()['students']==[]
    before=c.get(PATH).json()['students'][0]
    assert before['studentId']==sid and before['score']==0
    assert api(p,'PUT',f'/api/v1/tasks/{task}/work',{'correct':4,'wrong':16,'blank':0,'actualMinutes':25,'note':'test','date':str(local_today()),'expectedTaskVersion':0}).status_code==200
    after=c.get(PATH).json()['students'][0]
    assert after['inbox']==[{'kind':'task','id':task,'title':'Problemler çalışması'}]
    assert after['score']>=5
    assert 'test' not in str(o.get(PATH).json())

def test_low_focus_requires_three_consecutive_days(env):
    c,o,par,p,sid,topic,task=env
    for i in (0,2):
        assert api(p,'PUT','/api/v1/coaching/checkins',{'studentId':sid,'day':str(local_today()-timedelta(days=i)),'energy':2,'focus':2}).status_code==200
    assert not any(s['code'].startswith('low_') for s in c.get(PATH).json()['students'][0]['signals'])
    assert api(p,'PUT','/api/v1/coaching/checkins',{'studentId':sid,'day':str(local_today()-timedelta(days=1)),'energy':2,'focus':2,'note':'private'}).status_code==200
    row=c.get(PATH).json()['students'][0]
    assert {'low_focus','low_energy'}<={s['code'] for s in row['signals']}
    assert row['score']==30
    assert 'private' not in str(row)
    assert not any(s['code']=='effort' for s in row['signals'])

def test_refresh_is_read_only_and_requires_evidence(env):
    c,o,par,p,sid,topic,task=env
    day=str(local_today()-timedelta(days=25))
    with db.connect(write=True) as cx:
        cx.execute("INSERT INTO student_topics(student_id,topic_id,status,updated_at) VALUES(?,?,'mastered',?)",(sid,topic,db.now()))
        cx.execute("INSERT INTO topic_assessments(id,student_id,topic_id,assessment_date,stage,correct,wrong,blank,recorded_by,recorded_at) VALUES('test-evidence',?,?,?,'retention',10,0,0,(SELECT user_id FROM students WHERE id=?),?)",(sid,topic,day,sid,db.now()))
    row=c.get(PATH).json()['students'][0]
    assert row['refresh'][0]['topicId']==topic
    with db.connect(read=True) as cx:assert cx.execute('SELECT status FROM student_topics WHERE student_id=? AND topic_id=?',(sid,topic)).fetchone()[0]=='mastered'
    with db.connect(write=True) as cx:cx.execute("INSERT INTO study_sessions(id,student_id,created_by,date,subject,minutes,created_at,topic_id) VALUES('new-study',?,(SELECT user_id FROM students WHERE id=?),?,'Matematik',30,?,?)",(sid,sid,str(local_today()),db.now(),topic))
    assert not c.get(PATH).json()['students'][0]['refresh']

def test_resource_coverage_no_double_count_or_fake_denominator():
    from server.resource_progress import coverage
    r={'id':'r','name':'Kitap','subject':'Matematik','edition':'2026'}
    t={'resourceName':'Kitap','subject':'Matematik','reviewStatus':'approved','date':'2026-11-01','title':'Test'}
    rows=coverage([{**t,'id':'a','pageOrTestRange':'Sayfa 1-5'},{**t,'id':'b','pageOrTestRange':'Sayfa 4–8'},{**t,'id':'c','pageOrTestRange':'Test 1-3','reviewStatus':'assigned'},{**t,'id':'d','pageOrTestRange':'1-7'}],[r])[0]
    assert rows['approvedTaskPages']==8 and rows['plannedPages']==8
    assert rows['approvedTaskTests']==0 and rows['plannedTests']==3
    assert rows['unknownRanges']==1 and len(rows['overlaps'])==1

def test_operator_telemetry_is_disabled_without_secret(env,monkeypatch):
    c,o,par,p,sid,topic,task=env
    monkeypatch.delenv('PUSULA_TELEMETRY_TOKEN',raising=False)
    assert c.get('/admin/telemetry').status_code==404
    monkeypatch.setenv('PUSULA_TELEMETRY_TOKEN','x'*40)
    assert c.get('/admin/telemetry').status_code==404
    assert c.get(PATH).status_code==200
    result=c.get('/admin/telemetry',headers={'Authorization':'Bearer '+'x'*40})
    assert result.status_code==200
    assert any(x['route']==PATH for x in result.json()['routes'])
    assert sid not in result.text
