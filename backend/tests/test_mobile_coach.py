"""Mobile coach / assistant API authorization and isolation acceptance tests."""
from fastapi.testclient import TestClient
from server.app import app, hasher
from server import db

H={'X-Pusula-Request':'1'}
PASS='DemoTeacherPass123!'

def start_coach(tmp_path, monkeypatch):
    monkeypatch.setattr(db,'DB_PATH',tmp_path/'v12.sqlite3')
    db.init_db()
    with db.connect() as cx:
        cx.execute('INSERT INTO users(id,email,password_hash,role,name,active,created_at) VALUES(?,?,?,?,?,1,?)',
                   ('owner','coach@example.test',hasher.hash(PASS),'coach','Koç Test',db.now()))
    coach=TestClient(app)
    assert coach.post('/api/auth/login',headers=H,json={'email':'coach@example.test','password':PASS}).status_code==200
    return coach

def post(client,path,payload):
    return client.post(path,json=payload,headers=H)

def activate(client,email,invitation):
    assert post(client,'/api/auth/activate',{'email':email,'invitation':invitation,'password':PASS}).status_code==200

def login(email):
    c=TestClient(app)
    r=post(c,'/api/auth/login',{'email':email,'password':PASS})
    assert r.status_code==200,r.text
    return c

def student(coach,name,email):
    r=post(coach,'/api/coach/students',{'name':name,'email':email,'profileTheme':'sky'})
    assert r.status_code==201,r.text
    return r.json()

def team(coach,name,email,role,ids,can_edit=False):
    r=post(coach,'/api/v1/coach/team',{'name':name,'email':email,'role':role,
                                     'studentIds':ids,'canEdit':can_edit})
    assert r.status_code==201,r.text
    return r.json()

def test_coach_mobile_can_login_list_students_create_task_exam_and_meeting(tmp_path,monkeypatch):
    coach=start_coach(tmp_path,monkeypatch)
    alice=student(coach,'Ayşe Test','alice@example.test')
    sid=alice['id']
    assert coach.get('/api/auth/me').json()['user']['role']=='coach'
    view=coach.get('/api/v1/snapshot').json()
    assert view['studentPermissions'][sid] is True
    assert len(view['students'])==1
    task=post(coach,'/api/v1/tasks',{'studentId':sid,'date':'2026-11-23','subject':'Matematik',
      'title':'Polinom tekrar et','minutes':60,'topicId':None,'kind':'review','priority':'high',
      'difficulty':'medium','questionGoal':35})
    assert task.status_code==201,task.text
    exam=post(coach,'/api/v1/exams',{'studentId':sid,'date':'2026-11-23','type':'TYT',
      'examName':'Deneme 1','subjects':[{'name':'Türkçe','correct':35,'wrong':5},
                                      {'name':'Sosyal','correct':15,'wrong':5},
                                      {'name':'Matematik','correct':30,'wrong':10},
                                      {'name':'Fen','correct':17,'wrong':3}]})
    assert exam.status_code==201,exam.text
    meeting=post(coach,'/api/v1/meetings',{'studentId':sid,'date':'2026-11-23','time':'18:30',
      'topic':'Haftalık görüşme','agenda':'Deneme analizi','decisions':'Matematik öncelikli',
      'nextSteps':'Günde 20 soru','privateNotes':'Koça özel not','sharedSummary':'Matematiğe odaklan'})
    assert meeting.status_code==201,meeting.text
    data=coach.get('/api/v1/snapshot').json()
    assert len(data['tasks'])==1 and len(data['exams'])==1 and len(data['meetings'])==1
    assert data['meetings'][0]['privateNotes']=='Koça özel not'
    activate(coach,'alice@example.test',alice['invitation'])
    student_client=login('alice@example.test')
    student_view=student_client.get('/api/v1/snapshot').json()
    assert 'privateNotes' not in student_view['meetings'][0]
    assert 'studentPermissions' not in student_view
    assert post(student_client,'/api/v1/tasks',{'studentId':sid,'date':'2026-11-23','subject':'Matematik','title':'Yetkisiz görev','minutes':60}).status_code==403

def test_assistant_read_only_and_edit_permissions_and_parent_boundary(tmp_path,monkeypatch):
    coach=start_coach(tmp_path,monkeypatch)
    first=student(coach,'Birinci Test','first@example.test')
    second=student(coach,'İkinci Test','second@example.test')
    aid=team(coach,'Asistan Test','helper@example.test','assistant',[first['id']],False)
    activate(coach,'helper@example.test',aid['invitation'])
    assistant=login('helper@example.test')
    response=assistant.get('/api/v1/snapshot').json()
    assert [s['id'] for s in response['students']]==[first['id']]
    assert response['studentPermissions']=={first['id']:False}
    payload={'studentId':first['id'],'date':'2026-11-23','subject':'Matematik',
      'title':'Konu çalış','minutes':60,'kind':'practice','priority':'medium','difficulty':'medium','questionGoal':0}
    assert post(assistant,'/api/v1/tasks',payload).status_code==404
    assert post(assistant,'/api/v1/coach/team',{'role':'parent'}).status_code==403
    perms=coach.put(f"/api/v1/coach/team/{aid['id']}/assignments",headers=H,
      json={'studentIds':[first['id']],'canEdit':True})
    assert perms.status_code==200,perms.text
    assert assistant.get('/api/v1/snapshot').json()['studentPermissions'][first['id']] is True
    assert post(assistant,'/api/v1/tasks',payload).status_code==201
    assert post(assistant,'/api/v1/tasks',{**payload,'studentId':second['id']}).status_code==404
    parent_info=team(coach,'Veli Test','parent@example.test','parent',[first['id']])
    activate(coach,'parent@example.test',parent_info['invitation'])
    parent=login('parent@example.test')
    parent_snapshot=parent.get('/api/v1/snapshot').json()
    assert [s['id'] for s in parent_snapshot['students']]==[first['id']]
    assert 'studentPermissions' not in parent_snapshot
    assert post(parent,'/api/v1/tasks',payload).status_code==403
    assert 'notes' not in str(parent_snapshot['students'])
    export=coach.get(f"/api/v1/students/{first['id']}/export.json").json()
    assert second['id'] not in str(export)
