from test_achievement import env, api, local_today
from server import db
from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor
from fastapi.testclient import TestClient
from server.app import app

def test_review_roles_and_preservation(env):
    coach,other,parent,pupil,sid,tid,task=env
    work=f'/api/v1/tasks/{task}/work';review=f'/api/v1/tasks/{task}/review'
    day=str(local_today());date=str(local_today()+timedelta(days=20))
    assert api(coach,'PUT',f'/api/v1/students/{sid}/topics/{tid}',{'status':'missing','priority':'low','nextReview':date,'notes':'private coach'}).status_code==200
    p={'date':day,'actualMinutes':10,'correct':1,'wrong':0,'blank':0,'note':'own evidence','expectedTaskVersion':0}
    assert api(coach,'POST',review,{'decision':'approved','expectedTaskVersion':0}).status_code==409
    assert api(pupil,'PUT',work,p).status_code==200
    s=coach.get('/api/v1/snapshot').json();t=s['tasks'][0];assert (t['done'],t['reviewStatus'])==(False,'submitted')
    for c,code in [(other,404),(parent,403),(pupil,403)]:assert api(c,'POST',review,{'decision':'approved','expectedTaskVersion':1}).status_code==code
    assert api(coach,'POST',review,{'decision':'returned','expectedTaskVersion':1}).status_code==422
    assert api(coach,'POST',review,{'decision':'approved','expectedTaskVersion':0}).status_code==409
    assert api(coach,'DELETE',f'/api/coach/tasks/{task}',{}).status_code==409
    assert api(coach,'PUT',f'/api/v1/tasks/{task}',{'date':day,'subject':'Matematik','title':'Yeni hedef','minutes':20,'topicId':tid}).status_code==409
    assert api(coach,'POST',review,{'decision':'returned','feedback':'Ek çalışma','expectedTaskVersion':1}).status_code==200
    s=pupil.get('/api/v1/snapshot').json();assert s['tasks'][0]['reviewFeedback']=='Ek çalışma' and s['taskResults'][0]['note']=='own evidence'
    assert s['studySessions'][0]['minutes']==10 and len(s['topics'])==1
    assert api(pupil,'POST','/api/v1/topic-assessments',{'studentId':sid,'topicId':tid,'date':day,'stage':'initial','correct':8,'wrong':2,'blank':0,'note':'own topic note'}).status_code==201
    s=pupil.get('/api/v1/snapshot').json();assert s['topicAssessments'][0]['note']=='own topic note' and s['studentTopics'][0]['priority']=='low' and s['studentTopics'][0]['nextReview']==date and s['studentTopics'][0]['status']=='missing'
    assert 'private coach' not in str(s)
    assert api(pupil,'PUT',work,{**p,'expectedTaskVersion':2,'expectedRecordedAt':s['taskResults'][0]['recordedAt'],'actualMinutes':40,'correct':20}).status_code==200
    assert api(coach,'POST',review,{'decision':'approved','expectedTaskVersion':3,'feedback':'İyi'}).status_code==200
    s=coach.get('/api/v1/snapshot').json();assert s['tasks'][0]['done'] and s['tasks'][0]['reviewStatus']=='approved'
    assert len(s['studySessions'])==1 and s['studySessions'][0]['minutes']==40 and s['achievement'][0]['approvedQuestions']==20
    assert [e['decision'] for e in s['taskReviewEvents']]==['submitted','returned','submitted','approved']
    assert api(coach,'DELETE',f'/api/coach/tasks/{task}',{}).status_code==409
    assert api(coach,'PATCH',f'/api/tasks/{task}',{'done':False,'version':4}).status_code==403
    assert api(pupil,'PUT',work,{**p,'expectedTaskVersion':4,'expectedRecordedAt':s['taskResults'][0]['recordedAt']}).status_code==409
    assert api(coach,'POST',review,{'decision':'returned','feedback':'Yeniden','expectedTaskVersion':4}).status_code==409
    with db.connect() as c:
        assert c.execute('SELECT count(*) FROM task_result_history WHERE task_id=?',(task,)).fetchone()[0]==1
        assert c.execute('PRAGMA foreign_key_check').fetchall()==[]
    assert not parent.get('/api/v1/snapshot').json()['taskReviewEvents']

def test_student_exam_review(env):
    coach,other,parent,pupil,sid,tid,task=env
    body={'studentId':sid,'date':str(local_today()),'type':'TYT','examName':'Öğrenci bildirimi','subjects':[{'name':n,'correct':10,'wrong':1} for n in ['Türkçe','Sosyal','Matematik','Fen']],'clientRequestId':'new_exam_submission_01'}
    r=api(pupil,'POST','/api/v1/exams',body);assert r.status_code==201 and r.json()['status']=='submitted'
    assert api(pupil,'POST','/api/v1/exams',body).json()==r.json()
    assert api(pupil,'POST','/api/v1/exams',{**body,'examName':'Başka'}).status_code==409
    eid=r.json()['id'];url=f'/api/v1/exam-submissions/{eid}/review'
    assert not coach.get('/api/v1/snapshot').json()['exams']
    assert not parent.get('/api/v1/snapshot').json()['examSubmissions']
    assert api(pupil,'POST',url,{'decision':'approved'}).status_code==403
    assert api(other,'POST',url,{'decision':'approved'}).status_code==404
    assert api(coach,'POST',url,{'decision':'returned'}).status_code==422
    assert api(coach,'POST',url,{'decision':'returned','feedback':'Kontrol et'}).status_code==200
    assert pupil.get('/api/v1/snapshot').json()['examSubmissions'][0]['feedback']=='Kontrol et'
    assert api(coach,'POST',url,{'decision':'approved'}).status_code==409
    r=api(pupil,'POST','/api/v1/exams',{**body,'clientRequestId':'new_exam_submission_02'});assert r.status_code==201
    url=f"/api/v1/exam-submissions/{r.json()['id']}/review"
    def send(_):
        with TestClient(app) as c:
            c.cookies.update(coach.cookies);return api(c,'POST',url,{'decision':'approved'}).status_code
    with ThreadPoolExecutor(4) as pool: statuses=list(pool.map(send,range(4)))
    assert statuses.count(200)==1 and statuses.count(409)==3
    s=pupil.get('/api/v1/snapshot').json();assert len(s['exams'])==1 and len(s['examSubmissions'])==2
    assert s['examSubmissions'][0]['status']=='approved' or s['examSubmissions'][1]['status']=='approved'

def test_task_review_schema_upgrade_preserves_history(env):
    coach,other,parent,pupil,sid,tid,task=env
    with db.connect(write=True) as c:
        c.execute('UPDATE tasks SET done=1 WHERE id=?',(task,))
        c.execute('ALTER TABLE tasks DROP COLUMN review_status')
        c.execute('PRAGMA user_version=10005')
        c.execute('CREATE TRIGGER task_work_cleanup AFTER DELETE ON task_work_sessions BEGIN DELETE FROM study_sessions WHERE id=OLD.session_id; END')
    db.init_db()
    s=coach.get('/api/v1/snapshot').json();assert s['tasks'][0]['reviewStatus']=='legacy' and s['tasks'][0]['done']
    with db.connect() as c:
        assert c.execute("SELECT count(*) FROM sqlite_master WHERE type='trigger' AND name='task_work_cleanup'").fetchone()[0]==0
        assert c.execute('PRAGMA user_version').fetchone()[0]==10015

def test_duplicate_exam_identity_and_revision(env):
    coach,other,parent,pupil,sid,tid,task=env
    payload={'studentId':sid,'date':str(local_today()),'type':'TYT','examName':'Örnek 1','subjects':[{'name':n,'correct':10,'wrong':1} for n in ['Türkçe','Sosyal','Matematik','Fen']]}
    r=api(pupil,'POST','/api/v1/exams',payload);assert r.status_code==201
    sub=r.json()['id']
    assert api(pupil,'POST','/api/v1/exams',{**payload,'examName':'  örnek  1 '}).status_code==409
    assert api(coach,'POST','/api/v1/exams',payload).status_code==409
    assert api(coach,'POST',f'/api/v1/exam-submissions/{sub}/review',{'decision':'returned','feedback':'Düzelt'}).status_code==200
    r=api(pupil,'POST','/api/v1/exams',payload);assert r.status_code==201
    revised=r.json()['id'];assert next(x for x in pupil.get('/api/v1/snapshot').json()['examSubmissions'] if x['id']==revised)['previousId']==sub
    assert api(coach,'POST',f'/api/v1/exam-submissions/{revised}/review',{'decision':'approved'}).status_code==200
    assert api(pupil,'POST','/api/v1/exams',payload).status_code==409
    assert api(coach,'POST','/api/v1/exams',payload).status_code==409
    assert api(coach,'POST','/api/v1/exams',{**payload,'examName':'Örnek 2'}).status_code==201
    assert len(pupil.get('/api/v1/snapshot').json()['exams'])==2

def test_duplicate_legacy_pending_cannot_both_approve(env):
    coach,other,parent,pupil,sid,tid,task=env
    payload={'studentId':sid,'date':str(local_today()),'type':'TYT','examName':'Legacy duplicate','subjects':[{'name':n,'correct':10,'wrong':1} for n in ['Türkçe','Sosyal','Matematik','Fen']]}
    sub=api(pupil,'POST','/api/v1/exams',payload).json()['id']
    with db.connect(write=True) as c:
        c.execute("INSERT INTO exam_submissions(id,student_id,actor_id,payload_json,created_at) SELECT 'legacy_duplicate',student_id,actor_id,payload_json,created_at FROM exam_submissions WHERE id=?",(sub,))
    assert api(coach,'POST',f'/api/v1/exam-submissions/{sub}/review',{'decision':'approved'}).status_code==200
    assert api(coach,'POST','/api/v1/exam-submissions/legacy_duplicate/review',{'decision':'approved'}).status_code==409
    assert len(pupil.get('/api/v1/snapshot').json()['exams'])==1
