"""E2E API kabul testleri: gerçek SQLite, iki istemci, koç/öğrenci sınırları."""
import importlib
import json
import os
import uuid
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

@pytest.fixture
def setup(tmp_path,monkeypatch):
    import server.db as db
    monkeypatch.setattr(db,'DB_PATH',tmp_path/'test.sqlite3')
    from server.app import app,hasher
    db.init_db()
    def add_coach(email):
        cid=uuid.uuid4().hex
        with db.connect() as conn:
            conn.execute('INSERT INTO users(id,email,password_hash,role,name,active,created_at) VALUES(?,?,?,?,?,1,?)',
             (cid,email,hasher.hash('Password123456!'),'coach',email.split('@')[0],db.now()))
        return cid
    coach_a_id=add_coach('koc1@example.org')
    coach_b_id=add_coach('koc2@example.org')
    a=TestClient(app); b=TestClient(app); other=TestClient(app)
    def api(c,method,path,data=None):
        return c.request(method,path,headers={'X-Pusula-Request':'1'},json=data)
    assert api(a,'POST','/api/auth/login',{'email':'koc1@example.org','password':'Password123456!'}).status_code==200
    assert api(b,'POST','/api/auth/login',{'email':'koc1@example.org','password':'Password123456!'}).status_code==200
    assert api(other,'POST','/api/auth/login',{'email':'koc2@example.org','password':'Password123456!'}).status_code==200
    yield db,api,a,b,other,coach_a_id,coach_b_id
    a.close();b.close();other.close()

def test_full_coach_student_cycle_and_isolation(setup):
    db,api,coach,desktop,other,cid,_=setup
    new=api(coach,'POST','/api/coach/students',{'name':'Ayşe Öğrenci','email':'ayse@example.org','track':'Sayısal','notes':'Yalnız koç görmeli','target':'Tıp Fakültesi'})
    assert new.status_code==201,new.text
    sid=new.json()['id'];invite=new.json()['invitation']
    # Aynı koçun iki cihazı senkron durumu okur
    assert desktop.get('/api/snapshot').json()['students'][0]['id']==sid
    assert api(other,'POST','/api/coach/tasks',{'studentId':sid,'date':'2026-11-25','subject':'Matematik','title':'Problemler','minutes':60}).status_code==404
    assert api(other,'PUT',f'/api/coach/students/{sid}',{'name':'XX','grade':'12','track':'Sayısal','target':'','weeklyGoal':900,'notes':''}).status_code==404
    assert api(coach,'POST','/api/auth/activate',{'email':'ayse@example.org','invitation':invite,'password':'NewPassword123!'}).status_code==200
    assert api(coach,'POST','/api/auth/activate',{'email':'ayse@example.org','invitation':invite,'password':'NewPassword123!'}).status_code==400
    student=TestClient(coach.app)
    assert api(student,'POST','/api/auth/login',{'email':'ayse@example.org','password':'NewPassword123!'}).status_code==200
    assert api(student,'POST','/api/coach/students',{'name':'Yetkisiz'}).status_code==403
    task=api(desktop,'POST','/api/coach/tasks',{'studentId':sid,'date':'2026-11-25','subject':'Matematik','title':'Problemler 40 soru','minutes':60})
    assert task.status_code==201,task.text
    tid=task.json()['id']
    # Görev öğrenciye görünür, başkasına görünmez.
    st=student.get('/api/snapshot').json()
    assert [x['id'] for x in st['tasks']]==[tid]
    assert 'notes' not in st['students'][0]
    assert 'email' not in st['students'][0]
    assert 'notes' in coach.get('/api/snapshot').json()['students'][0]
    assert len(other.get('/api/snapshot').json()['tasks'])==0
    assert api(student,'PATCH',f'/api/tasks/{tid}',{'done':True,'version':0}).status_code==409
    from server.insights import local_today
    assert api(student,'PUT',f'/api/v1/tasks/{tid}/work',{'date':local_today().isoformat(),'actualMinutes':60,'correct':35,'wrong':5,'blank':0,'expectedTaskVersion':0}).status_code==200
    assert desktop.get('/api/snapshot').json()['tasks'][0]['done'] is False
    assert api(coach,'POST',f'/api/v1/tasks/{tid}/review',{'decision':'approved','expectedTaskVersion':1}).status_code==200
    assert desktop.get('/api/snapshot').json()['tasks'][0]['done'] is True
    assert api(coach,'PATCH',f'/api/tasks/{tid}',{'done':False,'version':0}).status_code==403
    bad_exam=api(coach,'POST','/api/coach/exams',{'studentId':sid,'date':'2026-11-25','type':'TYT','subjects':[
      {'name':'Türkçe','correct':41,'wrong':0},{'name':'Sosyal','correct':0,'wrong':0},{'name':'Matematik','correct':0,'wrong':0},{'name':'Fen','correct':0,'wrong':0}]})
    assert bad_exam.status_code==422
    good_exam=api(coach,'POST','/api/coach/exams',{'studentId':sid,'date':'2026-11-25','type':'TYT','subjects':[
      {'name':'Türkçe','correct':30,'wrong':8},{'name':'Sosyal','correct':14,'wrong':4},{'name':'Matematik','correct':25,'wrong':8},{'name':'Fen','correct':12,'wrong':4}]})
    assert good_exam.status_code==201,good_exam.text
    assert len(student.get('/api/snapshot').json()['exams'])==1
    meeting=api(coach,'POST','/api/coach/meetings',{'studentId':sid,'date':'2026-11-26','time':'18:00','topic':'Haftalık görüşme','notes':'Özel değerlendirme'})
    assert meeting.status_code==201
    assert 'notes' not in student.get('/api/snapshot').json()['meetings'][0]
    assert 'notes' in coach.get('/api/snapshot').json()['meetings'][0]
    # Oturum sonlandırma
    assert api(student,'POST','/api/auth/logout',{}).status_code==200
    assert student.get('/api/snapshot').status_code==401
    student.close()

def test_headers_session_reinvite_and_account_disabled(setup):
    db,api,coach,other_device,other,cid,_=setup
    assert coach.post('/api/coach/students',json={'name':'No CSRF'}).status_code==403
    new=api(coach,'POST','/api/coach/students',{'name':'Deniz Öğrenci','email':'deniz@example.org'})
    sid=new.json()['id'];token=new.json()['invitation']
    replace=api(coach,'POST',f'/api/coach/students/{sid}/invite',{})
    assert replace.status_code==200
    assert api(coach,'POST','/api/auth/activate',{'email':'deniz@example.org','invitation':token,'password':'StrongPassword!123'}).status_code==400
    assert api(coach,'POST','/api/auth/activate',{'email':'deniz@example.org','invitation':replace.json()['invitation'],'password':'StrongPassword!123'}).status_code==200
    student=TestClient(coach.app)
    assert api(student,'POST','/api/auth/login',{'email':'deniz@example.org','password':'StrongPassword!123'}).status_code==200
    with db.connect() as conn:
        conn.execute("UPDATE users SET active=0 WHERE email='deniz@example.org'")
    assert student.get('/api/snapshot').status_code==401
    # Bir cihazdaki çıkış diğer koç oturumunu kapatmaz.
    assert api(coach,'POST','/api/auth/logout',{}).status_code==200
    assert other_device.get('/api/snapshot').status_code==200
    student.close()
