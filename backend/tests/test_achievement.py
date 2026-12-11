"""Measurement evidence regression: real SQLite, roles, date separation, no false mastery."""
from datetime import timedelta
import pytest
from fastapi.testclient import TestClient
from server import db
from server.app import app,hasher
from server.insights import local_today

H={'X-Pusula-Request':'1'}
PW='SafeExample!12345'

def api(c,method,path,body):
    return c.request(method,path,headers=H,json=body)

@pytest.fixture
def env(tmp_path,monkeypatch):
    monkeypatch.setattr(db,'DB_PATH',tmp_path/'clean.sqlite')
    db.init_db()
    with db.connect() as con:
        for role,user in [('coach','owner'),('coach','other'),('parent','parent')]:
            con.execute('INSERT INTO users(id,email,password_hash,role,name,active,created_at) VALUES(?,?,?,?,?,1,?)',
                        (user,user+'@example.test',hasher.hash(PW),role,user,db.now()))
    clients=[]
    def login(email):
        c=TestClient(app);clients.append(c)
        assert api(c,'POST','/api/auth/login',{'email':email,'password':PW}).status_code==200
        return c
    coach=login('owner@example.test')
    outsider=login('other@example.test')
    parent=login('parent@example.test')
    created=api(coach,'POST','/api/coach/students',{'name':'Test Öğrenci','email':'pupil@example.test','track':'Sayısal'}).json()
    sid=created['id']
    with db.connect() as con:
        con.execute('INSERT INTO parent_links(parent_id,student_id) VALUES(?,?)',('parent',sid))
    assert api(coach,'POST','/api/auth/activate',{'email':'pupil@example.test','invitation':created['invitation'],'password':PW}).status_code==200
    pupil=login('pupil@example.test')
    topic=next(x['id'] for x in coach.get('/api/v1/snapshot').json()['topics'] if x['examType']=='TYT' and x['subject']=='Matematik')
    task=api(coach,'POST','/api/v1/tasks',{'studentId':sid,'date':local_today().isoformat(),'subject':'Matematik',
               'title':'Problemler çalışması','minutes':45,'topicId':topic,'questionGoal':20}).json()['id']
    yield coach,outsider,parent,pupil,sid,topic,task
    for c in clients:c.close()


def legacy_completed_task(task):
    """Historical completed-only rows from pre-evidence releases; never a live API action."""
    with db.connect(write=True) as con:
        con.execute("UPDATE tasks SET done=1,review_status='legacy',version=1,completed_at=? WHERE id=?",(db.now(),task))

def test_record_real_task_work_not_guessed(env):
    coach,outsider,parent,pupil,sid,topic,task=env
    p={'correct':14,'wrong':4,'blank':2,'actualMinutes':37,'note':'kişisel çalışma notu'}
    assert api(pupil,'PUT',f'/api/v1/tasks/{task}/result',p).status_code==409
    assert api(coach,'PATCH',f'/api/tasks/{task}',{'done':True,'version':0}).status_code==403
    result=api(pupil,'PUT',f'/api/v1/tasks/{task}/work',{**p,'date':str(local_today()),'expectedTaskVersion':0})
    assert result.status_code==200
    assert api(coach,'POST',f'/api/v1/tasks/{task}/review',{'decision':'approved','expectedTaskVersion':1}).status_code==200
    summary=coach.get('/api/v1/snapshot').json()['achievement'][0]
    assert summary['tasksWithEvidence']==1 and summary['reportedQuestions']==20
    assert summary['taskAccuracyPercent']==70 and summary['verifiedTopics']==0
    assert api(parent,'PUT',f'/api/v1/tasks/{task}/result',p).status_code==403
    assert api(outsider,'PUT',f'/api/v1/tasks/{task}/result',p).status_code==404
    # Parent sees aggregated achievement but not free-text result note.
    par=parent.get('/api/v1/snapshot').json()
    assert par['achievement'][0]['reportedQuestions']==20
    assert 'note' not in par['taskResults'][0]
    assert pupil.get('/api/v1/snapshot').json()['taskResults'][0]['note']==p['note']
    assert coach.get('/api/v1/snapshot').json()['taskResults'][0]['note']==p['note']
    assert api(pupil,'PUT',f'/api/v1/tasks/{task}/result',{**p,'wrong':4001}).status_code==422

def test_assessment_does_not_create_mastery_without_coach(env):
    coach,_,_,pupil,sid,topic,_=env
    initial={'studentId':sid,'topicId':topic,'date':(local_today()-timedelta(days=3)).isoformat(),
             'stage':'initial','correct':9,'wrong':1,'blank':0,'note':'private'}
    follow={**initial,'date':local_today().isoformat(),'stage':'retention','correct':8,'wrong':2}
    assert api(pupil,'POST','/api/v1/topic-assessments',initial).status_code==201
    assert api(pupil,'POST','/api/v1/topic-assessments',follow).status_code==201
    snap=pupil.get('/api/v1/snapshot').json()
    assert snap['achievement'][0]['assessmentCount']==2
    assert snap['achievement'][0]['verifiedTopics']==0
    assert not any(t['topicId']==topic and t['status']=='mastered' for t in snap['studentTopics'])
    assert api(pupil,'POST',f'/api/v1/students/{sid}/topics/{topic}/verify',{}).status_code==403
    assert api(coach,'PUT',f'/api/v1/students/{sid}/topics/{topic}',
               {'status':'mastered','priority':'low'}).status_code==409
    assert api(coach,'POST',f'/api/v1/students/{sid}/topics/{topic}/verify',{}).status_code==200
    snap=coach.get('/api/v1/snapshot').json()
    assert snap['achievement'][0]['verifiedTopics']==1
    assert any(x['topicId']==topic and x['status']=='mastered' for x in snap['studentTopics'])

def test_reject_short_or_same_day_assessments(env):
    coach,_,_,pupil,sid,topic,_=env
    day=local_today().isoformat()
    short={'studentId':sid,'topicId':topic,'date':day,'stage':'initial','correct':6,'wrong':0,'blank':0}
    same={**short,'stage':'retention','correct':9,'wrong':1}
    assert api(pupil,'POST','/api/v1/topic-assessments',short).status_code==201
    assert api(pupil,'POST','/api/v1/topic-assessments',same).status_code==201
    assert api(coach,'POST',f'/api/v1/students/{sid}/topics/{topic}/verify',{}).status_code==409
    future={**same,'date':(local_today()+timedelta(days=1)).isoformat()}
    assert api(pupil,'POST','/api/v1/topic-assessments',future).status_code==422
    assert api(pupil,'POST','/api/v1/topic-assessments',{**same,'wrong':300}).status_code==422

def test_cross_student_and_parent_access_restricted(env):
    coach,outsider,parent,pupil,sid,topic,task=env
    data={'studentId':sid,'topicId':topic,'date':local_today().isoformat(),
          'stage':'initial','correct':10,'wrong':0,'blank':0}
    assert api(parent,'POST','/api/v1/topic-assessments',data).status_code==403
    assert api(outsider,'POST','/api/v1/topic-assessments',data).status_code==404
    assert api(pupil,'POST','/api/v1/topic-assessments',{**data,'studentId':'not_their_student'}).status_code==404
    assert api(pupil,'PUT',f'/api/v1/tasks/{task}/result',{'correct':0,'wrong':0,'blank':0,'actualMinutes':0}).status_code==409

def test_clean_migration_preserves_existing_student(tmp_path,monkeypatch):
    monkeypatch.setattr(db,'DB_PATH',tmp_path/'v1.sqlite')
    db.init_db()
    with db.connect() as con:
        con.execute('INSERT INTO users(id,email,name,role,active,created_at) VALUES(?,?,?,?,1,?)',
                    ('coach','saved@example.test','Saved Coach','coach',db.now()))
        con.execute('PRAGMA user_version=10002')
    db.init_db()
    with db.connect() as con:
        assert con.execute('PRAGMA user_version').fetchone()[0]==10015
        assert con.execute('SELECT name FROM users WHERE id="coach"').fetchone()['name']=='Saved Coach'
        assert con.execute("SELECT count(*) FROM sqlite_master WHERE type='table' AND name IN ('task_results','topic_assessments','topic_verifications')").fetchone()[0]==3

def test_last_test_must_pass_and_repeated_exam_error_invalidates(env):
    coach,_,_,pupil,sid,topic,_=env
    initial={'studentId':sid,'topicId':topic,'date':(local_today()-timedelta(days=6)).isoformat(),
            'stage':'initial','correct':9,'wrong':1,'blank':0}
    retention={**initial,'date':(local_today()-timedelta(days=3)).isoformat(),
            'stage':'retention','correct':8,'wrong':2}
    assert api(pupil,'POST','/api/v1/topic-assessments',initial).status_code==201
    assert api(pupil,'POST','/api/v1/topic-assessments',retention).status_code==201
    assert api(coach,'POST',f'/api/v1/students/{sid}/topics/{topic}/verify',{}).status_code==200
    # Subsequent low result must not be ignored in favor of older passes.
    assert api(pupil,'POST','/api/v1/topic-assessments',
        {**retention,'date':local_today().isoformat(),'correct':4,'wrong':6}).status_code==201
    assert api(coach,'POST',f'/api/v1/students/{sid}/topics/{topic}/verify',{}).status_code==409
    exam={'studentId':sid,'date':local_today().isoformat(),'type':'TYT',
          'subjects':[{'name':'Türkçe','correct':25,'wrong':2},{'name':'Sosyal','correct':12,'wrong':3},
                      {'name':'Matematik','correct':22,'wrong':5},{'name':'Fen','correct':12,'wrong':3}]}
    created=api(coach,'POST','/api/v1/exams',exam)
    assert created.status_code==201,created.text
    eid=created.json()['id']
    assert api(coach,'PUT',f'/api/v1/exams/{eid}/errors',
               {'errors':[{'topicId':topic,'wrongCount':2,'blankCount':0}]}).status_code==200
    snap=coach.get('/api/v1/snapshot').json()
    assert snap['achievement'][0]['verifiedTopics']==0
    assert any(x['topicId']==topic and x['status']=='missing' for x in snap['studentTopics'])
    # Passing tests logged before the new tagged exam error can no longer verify.
    assert api(coach,'POST',f'/api/v1/students/{sid}/topics/{topic}/verify',{}).status_code==409


def test_pdf_and_export_show_measurements_without_other_students(env):
    coach,_,_,pupil,sid,topic,task=env
    assert api(coach,'PATCH',f'/api/tasks/{task}',{'done':True,'version':0}).status_code==403
    assert api(pupil,'PUT',f'/api/v1/tasks/{task}/work',
               {'correct':15,'wrong':5,'blank':0,'actualMinutes':34,'note':'private','date':str(local_today()),'expectedTaskVersion':0}).status_code==200
    res=coach.get(f'/api/v1/students/{sid}/export.json')
    assert res.status_code==200,res.text
    x=res.json()
    assert len(x['taskResults'])==1 and x['taskResults'][0]['correct']==15
    assert len(x['achievement'])==1 and x['achievement'][0]['reportedQuestions']==20
    assert x['achievement'][0]['studentId']==sid
    pdf=coach.get(f'/api/v1/students/{sid}/report.pdf?period=all')
    assert pdf.status_code==200 and pdf.content.startswith(b'%PDF-')
    from io import BytesIO
    from pypdf import PdfReader
    pages=PdfReader(BytesIO(pdf.content)).pages
    txt=' '.join(p.extract_text() for p in pages)
    assert 'Görev ve konu' in txt and '15' in txt


def test_only_responsible_coach_can_confirm_mastery(env):
    coach,outsider,parent,pupil,sid,topic,_=env
    data={'studentId':sid,'topicId':topic,'date':(local_today()-timedelta(days=4)).isoformat(),
          'stage':'initial','correct':10,'wrong':0,'blank':0}
    assert api(pupil,'POST','/api/v1/topic-assessments',data).status_code==201
    assert api(pupil,'POST','/api/v1/topic-assessments',
        {**data,'date':local_today().isoformat(),'stage':'retention'}).status_code==201
    assert api(parent,'POST',f'/api/v1/students/{sid}/topics/{topic}/verify',{}).status_code==403
    assert api(outsider,'POST',f'/api/v1/students/{sid}/topics/{topic}/verify',{}).status_code in (403,404)
    with db.connect() as con:
        con.execute('INSERT INTO users(id,email,password_hash,role,name,active,created_at) VALUES(?,?,?,?,?,1,?)',
                    ('assistant','assistant@example.test',hasher.hash(PW),'assistant','assistant',db.now()))
    c=TestClient(app)
    try:
        assert api(c,'POST','/api/auth/login',{'email':'assistant@example.test','password':PW}).status_code==200
        assert api(c,'POST',f'/api/v1/students/{sid}/topics/{topic}/verify',{}).status_code==403
    finally:c.close()
    assert api(coach,'POST',f'/api/v1/students/{sid}/topics/{topic}/verify',{}).status_code==200
