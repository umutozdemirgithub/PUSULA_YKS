from io import BytesIO
import base64
from PIL import Image
from fastapi.testclient import TestClient
from server import db
from server.app import app,hasher
from server.insights import local_today

H={'X-Pusula-Request':'1'}
def test_profile_media_palette_resources_and_atomic_schedule(tmp_path,monkeypatch):
    monkeypatch.setattr(db,'DB_PATH',tmp_path/'v10.sqlite3');db.init_db()
    with db.connect(write=True) as cx:
        for i in ('a','b'):
            cx.execute('INSERT INTO users(id,email,password_hash,role,name,active,created_at) VALUES(?,?,?,?,?,1,?)',(i,i+'@example.test',hasher.hash('SafeExample!12345'),'coach','Coach',db.now()))
    img=BytesIO();Image.new('RGB',(800,400),'red').save(img,'PNG');photo=base64.b64encode(img.getvalue()).decode()
    with TestClient(app) as client, TestClient(app) as other:
        for c,i in [(client,'a'),(other,'b')]:assert c.post('/api/auth/login',json={'email':i+'@example.test','password':'SafeExample!12345'},headers=H).status_code==200
        assert client.post('/api/coach/students',json={'name':'Bad photo','photoBase64':'invalid!'},headers=H).status_code==422
        r=client.post('/api/coach/students',json={'name':'Student','profileTheme':'burgundy','photoBase64':photo},headers=H);assert r.status_code==201,r.text;sid=r.json()['id']
        path=f'/api/v1/students/{sid}/photo';row=client.get('/api/v1/snapshot').json()['students'][0];assert row['profileTheme']=='burgundy' and row['hasPhoto'] and 'photoBase64' not in row
        assert other.get(path).status_code==404
        response=client.get(path);assert response.status_code==200 and response.headers['cache-control']=='no-store';assert Image.open(BytesIO(response.content)).size==(256,256)
        for color in ('mint','rose','sky','violet','lime','amber','orange','red','burgundy','lilac','cyan','electric'):
            assert client.patch(f'/api/v1/students/{sid}/profile',json={'profileTheme':color},headers=H).status_code==200
            assert client.get('/api/v1/snapshot').json()['students'][0]['profileTheme']==color
        assert client.put('/api/coach/students/'+sid,json={'name':'Student','grade':'12','track':'Sayısal','target':'','weeklyGoal':900,'profileTheme':'burgundy','photoBase64':None},headers=H).status_code==200
        assert client.get(path).status_code==404
        assert other.patch(f'/api/v1/students/{sid}/profile',json={'photoBase64':photo},headers=H).status_code==404
        assert client.patch(f'/api/v1/students/{sid}/profile',json={'photoBase64':photo},headers=H).status_code==200
        assert client.get(path).status_code==200
        assert client.patch(f'/api/v1/students/{sid}/profile',json={'photoBase64':None},headers=H).status_code==200
        assert client.get(path).status_code==404
        res=client.post('/api/v1/coaching/resources',json={'name':'Soru bankası','subject':'Matematik','resourceType':'question_bank','level':'advanced','description':'Test kitabı'},headers=H);assert res.status_code==201,res.text
        assert client.get('/api/v1/snapshot').json()['coachingResources'][0]['level']=='advanced'
        data={'studentId':sid,'date':local_today().isoformat(),'subject':'Matematik','title':'Saatli görev','minutes':60,'startMinute':540}
        r=client.post('/api/v1/tasks',json=data,headers=H);assert r.status_code==201,r.text
        assert client.post('/api/v1/tasks',json={**data,'startMinute':570},headers=H).status_code==409
        assert client.post('/api/v1/tasks',json={**data,'startMinute':1430},headers=H).status_code==422
        assert client.post('/api/v1/tasks',json={**data,'startMinute':600},headers=H).status_code==201
        with db.connect() as cx:assert cx.execute('SELECT COUNT(*) FROM tasks').fetchone()[0]==2 and cx.execute('SELECT COUNT(*) FROM schedule_blocks').fetchone()[0]==2

def test_v9_schema_migration_preserves_theme_and_records(tmp_path,monkeypatch):
    monkeypatch.setattr(db,'DB_PATH',tmp_path/'old.sqlite3');db.init_db()
    with db.connect(write=True) as cx:
        cx.execute("INSERT INTO users(id,email,role,name,active,created_at) VALUES('coach','c@example.test','coach','Coach',1,?)",(db.now(),))
        cx.execute("INSERT INTO students(id,coach_id,name,created_at,profile_theme) VALUES('student','coach','Student',?,'rose')",(db.now(),))
        for col in ('profile_theme_v10','profile_photo'):cx.execute('ALTER TABLE students DROP COLUMN '+col)
        for col in ('resource_type','level','description'):cx.execute('ALTER TABLE resource_library DROP COLUMN '+col)
        cx.execute('PRAGMA user_version=10014')
    db.init_db()
    with db.connect() as cx:
        assert cx.execute("SELECT name,COALESCE(profile_theme_v10,profile_theme) FROM students WHERE id='student'").fetchone()[:]==('Student','rose')
        assert cx.execute('PRAGMA user_version').fetchone()[0]==10015
        assert cx.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
