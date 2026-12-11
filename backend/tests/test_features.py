"""Version 1.0 API acceptance: real SQLite, user permissions, academic analytics, reports."""
from datetime import timedelta
from pathlib import Path
import sqlite3
import uuid
import pytest
from fastapi.testclient import TestClient
from server.insights import local_today

PASSWORD='StrongPassword!123'

@pytest.fixture
def ctx(tmp_path,monkeypatch):
    from server import db
    from server.app import app,hasher
    monkeypatch.setattr(db,'DB_PATH',tmp_path/'features_test.sqlite3')
    db.init_db()
    with db.connect() as conn:
        for cid,email in [('coach-1','coach1@example.test'),('coach-2','coach2@example.test')]:
            conn.execute("INSERT INTO users(id,email,password_hash,role,name,active,created_at) VALUES(?,?,?,?,?,1,?)",
               (cid,email,hasher.hash(PASSWORD),'coach','Koç '+cid,db.now()))
    clients=[]
    def client(email=None,password=PASSWORD):
        cl=TestClient(app);clients.append(cl)
        if email:
            r=req(cl,'POST','/api/auth/login',{'email':email,'password':password})
            assert r.status_code==200,r.text
        return cl
    one=client('coach1@example.test');two=client('coach2@example.test')
    yield db,client,one,two
    for cl in clients:cl.close()

def req(c,method,path,data=None):
    return c.request(method,path,headers={'X-Pusula-Request':'1'},json=data)

def student(c,name='Ada Test',email='ada@example.test'):
    resp=req(c,'POST','/api/coach/students',{'name':name,'email':email,'track':'Sayısal','target':'Bilgisayar Mühendisliği','notes':'Koç gizli açıklaması'})
    assert resp.status_code==201,resp.text
    return resp.json()

def activate(ctx,email,invitation):
    _,client,coach,_=ctx
    r=req(coach,'POST','/api/auth/activate',{'email':email,'invitation':invitation,'password':PASSWORD})
    assert r.status_code==200,r.text
    return client(email)

def exam_payload(sid,day,m,exam_type='TYT'):
    return {'studentId':sid,'date':day,'type':exam_type,'examName':'Ölçme '+day,
      'subjects':[{'name':'Türkçe','correct':30,'wrong':4}, {'name':'Sosyal','correct':15,'wrong':4},
                  {'name':'Matematik','correct':m,'wrong':4},{'name':'Fen','correct':12,'wrong':4}]}

def test_profile_subject_history_drops_alerts_and_isolation(ctx,monkeypatch):
    db,client,coach,other=ctx
    created=student(coach);sid=created['id'];pupil=activate(ctx,'ada@example.test',created['invitation'])
    profile={'targetUniversity':'İTÜ','rankMin':2000,'rankMax':12000,'estimatedRank':14500,
       'targetTytNet':105.5,'targetAytNet':65.0,'strongSubjects':'Türkçe','weakSubjects':'Matematik',
       'notes':'Sadece koçun gizli notu','motivationNotes':'Hassas koç gözlemi',
       'guardianName':'Veli Test','guardianContact':'0000000000'}
    assert req(coach,'PATCH',f'/api/v1/students/{sid}/profile',profile).status_code==200
    assert req(other,'PATCH',f'/api/v1/students/{sid}/profile',{'targetTytNet':111}).status_code==404
    assert req(pupil,'PATCH',f'/api/v1/students/{sid}/profile',{'notes':'değiştir'}).status_code==404
    assert req(coach,'PATCH',f'/api/v1/students/{sid}/profile',{'rankMin':13000,'rankMax':9000}).status_code==422
    for ix,m in enumerate((29,20,11)):
        day=(local_today()-timedelta(days=3-ix)).isoformat()
        r=req(coach,'POST','/api/v1/exams',exam_payload(sid,day,m))
        assert r.status_code==201,r.text
    snap=coach.get('/api/v1/snapshot').json()
    p=snap['students'][0]
    assert p['targetUniversity']=='İTÜ' and p['targetTytNet']==105.5
    assert p['notes']=='Sadece koçun gizli notu'
    ins=snap['insights'][0]
    assert ins['comparison']['TYT']['delta']==-9
    assert ins['comparison']['TYT']['lastFive'][-1]['net']<ins['comparison']['TYT']['lastFive'][0]['net']
    assert len(ins['series']['TYT']['subjects']['Matematik'])==3
    assert any(a['code']=='net_drop_TYT' for a in ins['alerts'])
    assert any(a['code']=='subject_drop_TYT_Matematik' for a in ins['alerts'])
    assert any(a['subject']=='Matematik' for a in ins['weakSubjects'])
    own=pupil.get('/api/v1/snapshot').json()
    assert len(own['exams'])==3 and 'notes' not in own['students'][0]
    assert 'guardianContact' not in own['students'][0] and 'estimatedRank' not in own['students'][0]
    assert 'motivationNotes' not in own['students'][0]
    assert other.get('/api/v1/snapshot').json()['students']==[]
    notifs=coach.get('/api/v1/snapshot').json()['notifications']
    assert any(n['kind']=='net_drop_TYT' for n in notifs)
    assert len(notifs)==len(coach.get('/api/v1/snapshot').json()['notifications']) # dedupe


def test_topics_errors_plan_study_meetings_and_pdf(ctx):
    db,client,coach,_=ctx
    created=student(coach);sid=created['id'];pupil=activate(ctx,'ada@example.test',created['invitation'])
    snap=coach.get('/api/v1/snapshot').json()
    topic=next(t for t in snap['topics'] if t['examType']=='TYT' and t['subject']=='Matematik')
    tid=topic['id']
    assert req(coach,'PUT',f'/api/v1/students/{sid}/topics/{tid}',{'status':'review','priority':'high','nextReview':local_today().isoformat(),'notes':'Koçun gizli açıklaması'}).status_code==200
    pupil_snap=pupil.get('/api/v1/snapshot').json()
    assert 'notes' not in pupil_snap['studentTopics'][0]
    assert req(pupil,'PUT',f'/api/v1/students/{sid}/topics/{tid}',{'status':'learning','priority':'medium'}).status_code==403
    with db.connect() as conn:
        assert conn.execute('SELECT notes FROM student_topics WHERE student_id=?',(sid,)).fetchone()['notes']=='Koçun gizli açıklaması'
    date=local_today().isoformat()
    ex=req(coach,'POST','/api/v1/exams',exam_payload(sid,date,17))
    assert ex.status_code==201,ex.text
    eid=ex.json()['id']
    assert req(coach,'PUT',f'/api/v1/exams/{eid}/errors',{'errors':[{'topicId':tid,'wrongCount':8}]}).status_code==422
    marked=req(coach,'PUT',f'/api/v1/exams/{eid}/errors',{'errors':[{'topicId':tid,'wrongCount':2,'blankCount':1}]})
    assert marked.status_code==200,marked.text
    assert marked.json()['markedMissing']==1
    suggestions=coach.get(f'/api/v1/students/{sid}/plan-suggestions')
    assert suggestions.status_code==200
    assert suggestions.json()['suggestions'][0]['topicId']==tid
    assert pupil.get(f'/api/v1/students/{sid}/plan-suggestions').status_code==403
    task=req(coach,'POST','/api/v1/tasks',{'studentId':sid,'date':date,'subject':'Matematik','title':'Temel kavramlar tekrar','minutes':50,'topicId':tid,'kind':'review','priority':'high','difficulty':'medium','questionGoal':30})
    assert task.status_code==201,task.text
    assert req(pupil,'PUT',f"/api/v1/tasks/{task.json()['id']}/work",{'date':date,'actualMinutes':65,'correct':25,'wrong':5,'blank':0,'expectedTaskVersion':0,'note':'30 soru çözümü'}).status_code==200
    goal=req(coach,'PUT','/api/v1/period-goals',{'studentId':sid,'periodType':'week','periodStart':(local_today()-timedelta(days=local_today().weekday())).isoformat(),'minutesGoal':600,'questionsGoal':180,'examsGoal':2})
    assert goal.status_code==200,goal.text
    meeting=req(coach,'POST','/api/v1/meetings',{'studentId':sid,'date':date,'time':'16:00','topic':'Hafta hedefleri','agenda':'Matematik','decisions':'40 soru','nextSteps':'Tekrar','privateNotes':'Koça özel','sharedSummary':'Matematik çalışılacak'})
    assert meeting.status_code==201,meeting.text
    assert req(coach,'POST','/api/v1/motivation',{'studentId':sid,'message':'Çalışma düzeni kurmaya devam!'}).status_code==201
    ss=pupil.get('/api/v1/snapshot').json()
    assert ss['insights'][0]['periods']['week']['recordedMinutes']==65
    assert ss['insights'][0]['periods']['week']['done']==0
    assert req(coach,'POST',f"/api/v1/tasks/{task.json()['id']}/review",{'decision':'approved','expectedTaskVersion':1}).status_code==200
    ss=pupil.get('/api/v1/snapshot').json()
    assert ss['insights'][0]['periods']['week']['done']==1
    assert ss['insights'][0]['topics']['missing']==1  # Student evidence cannot overwrite coach plan
    assert ss['motivation'][0]['message'].startswith('Çalışma')
    assert 'privateNotes' not in ss['meetings'][0]
    assert 'agenda' not in ss['meetings'][0]
    pdf=coach.get(f'/api/v1/students/{sid}/report.pdf?period=week')
    assert pdf.status_code==200,pdf.text[:300] if pdf.status_code!=200 else ''
    assert pdf.headers['content-type']=='application/pdf'
    assert pdf.content.startswith(b'%PDF') and len(pdf.content)>2000
    assert coach.get(f'/api/v1/students/{sid}/export.json').status_code==200


def test_parent_assistant_and_revocation(ctx):
    db,client,coach,other=ctx
    first=student(coach);sid=first['id'];second=student(coach,'Bora Test','bora@example.test');sid2=second['id']
    pupil=activate(ctx,'ada@example.test',first['invitation'])
    team=req(coach,'POST','/api/v1/coach/team',{'name':'Asistan Test','email':'asistan@example.test','role':'assistant','studentIds':[sid],'canEdit':False})
    assert team.status_code==201,team.text
    aid=team.json()['id'];assistant=activate(ctx,'asistan@example.test',team.json()['invitation'])
    assert {s['id'] for s in assistant.get('/api/v1/snapshot').json()['students']}=={sid}
    assert req(coach,'POST','/api/v1/meetings',{'studentId':sid,'date':local_today().isoformat(),
        'time':'16:00','topic':'Özel görüşme','privateNotes':'Gizli koç notu'}).status_code==201
    assert 'privateNotes' not in assistant.get('/api/v1/snapshot').json()['meetings'][0]
    assert 'privateNotes' in coach.get('/api/v1/snapshot').json()['meetings'][0]
    # read only assistant cannot edit
    denied=req(assistant,'POST','/api/v1/tasks',{'studentId':sid,'date':local_today().isoformat(),'subject':'Matematik','title':'Soru çözümü','minutes':30})
    assert denied.status_code==404
    permitted=req(coach,'PUT',f'/api/v1/coach/team/{aid}/assignments',{'studentIds':[sid],'canEdit':True})
    assert permitted.status_code==200,permitted.text
    allowed=req(assistant,'POST','/api/v1/tasks',{'studentId':sid,'date':local_today().isoformat(),'subject':'Matematik','title':'Soru çözümü','minutes':30})
    assert allowed.status_code==201,allowed.text
    parent_inv=req(coach,'POST','/api/v1/coach/team',{'name':'Veli Test','email':'veli@example.test','role':'parent','studentIds':[sid],'canEdit':False})
    assert parent_inv.status_code==201,parent_inv.text
    parent=activate(ctx,'veli@example.test',parent_inv.json()['invitation'])
    own=parent.get('/api/v1/snapshot').json()
    assert [x['id'] for x in own['students']]==[sid]
    assert 'guardianContact' not in own['students'][0]
    assert own['examErrors']==[] and own['meetings']==[]
    assert req(parent,'POST','/api/v1/study-sessions',{'studentId':sid,'date':local_today().isoformat(),'subject':'Matematik','minutes':30}).status_code==403
    assert req(parent,'PATCH',f'/api/v1/students/{sid}/profile',{'notes':'test'}).status_code==404
    assert req(coach,'PUT',f'/api/v1/coach/team/{aid}/assignments',{'studentIds':[],'canEdit':False}).status_code==200
    assert assistant.get('/api/v1/snapshot').json()['students']==[]
    assert req(coach,'PUT',f'/api/v1/coach/team/{aid}/assignments',{'studentIds':[sid2],'canEdit':True}).status_code==200
    assert {s['id'] for s in assistant.get('/api/v1/snapshot').json()['students']}=={sid2}
    assert req(other,'POST',f'/api/v1/coach/team/{aid}/deactivate',{}).status_code==404
    assert req(coach,'POST',f'/api/v1/coach/team/{aid}/deactivate',{}).status_code==200
    assert assistant.get('/api/v1/snapshot').status_code==401


def test_export_isolation_and_password(ctx):
    db,client,coach,_=ctx
    first=student(coach);sid=first['id'];second=student(coach,'Bora Test','bora@example.test');sid2=second['id']
    assert req(coach,'POST',f'/api/v1/coach/students/{sid}/consent',{'status':'consent_recorded','source':'file-1'}).status_code==200
    assert req(coach,'POST',f'/api/v1/coach/students/{sid2}/consent',{'status':'consent_recorded','source':'file-2'}).status_code==200
    export=coach.get(f'/api/v1/students/{sid}/export.json').json()
    assert len(export['students'])==1
    assert len(export['consents'])==1 and export['consents'][0]['studentId']==sid
    assert sid2 not in str(export)
    pupil=activate(ctx,'ada@example.test',first['invitation'])
    assert 'notes' not in pupil.get(f'/api/v1/students/{sid}/export.json').json()['students'][0]
    assert pupil.get(f'/api/v1/students/{sid2}/report.pdf').status_code==404
    assert req(coach,'POST','/api/v1/auth/change-password',{'oldPassword':PASSWORD,'newPassword':'TotallyNewPassword!123'}).status_code==200
    assert coach.get('/api/v1/snapshot').status_code==401
    assert req(coach,'POST','/api/auth/login',{'email':'coach1@example.test','password':'TotallyNewPassword!123'}).status_code==200


