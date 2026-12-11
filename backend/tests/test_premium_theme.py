"""Premium UI theme contract: explicitly selected accent is persisted, never inferred."""
from fastapi.testclient import TestClient
from server.app import app, hasher
from server import db


def test_profile_theme_persists_and_isolated(tmp_path,monkeypatch):
    monkeypatch.setattr(db,'DB_PATH',tmp_path/'premium.sqlite3')
    db.init_db()
    with db.connect() as cx:
        cx.execute("INSERT INTO users(id,email,password_hash,role,name,active,created_at) VALUES(?,?,?,?,?,1,?)",
            ('coach-p','coach@demo.test',hasher.hash('VeryLongPass123!'),'coach','Test Koç',db.now()))
    with TestClient(app) as coach:
        h={'X-Pusula-Request':'1'}
        assert coach.post('/api/auth/login',json={'email':'coach@demo.test','password':'VeryLongPass123!'},headers=h).status_code==200
        a=coach.post('/api/coach/students',json={'name':'Örnek Öğrenci','profileTheme':'rose','email':'student@demo.test'},headers=h)
        assert a.status_code==201,a.text
        sid=a.json()['id']
        row=coach.get('/api/v1/snapshot').json()['students'][0]
        assert row['profileTheme']=='rose'
        assert coach.patch(f'/api/v1/students/{sid}/profile',json={'profileTheme':'sky'},headers=h).status_code==200
        assert coach.get('/api/v1/snapshot').json()['students'][0]['profileTheme']=='sky'
        assert coach.patch(f'/api/v1/students/{sid}/profile',json={'profileTheme':'purple'},headers=h).status_code==422
        assert coach.put(f'/api/coach/students/{sid}',json={'name':'Örnek Öğrenci','grade':'12','track':'Sayısal','target':'','weeklyGoal':900,'profileTheme':'rose'},headers=h).status_code==200
        assert coach.get('/api/v1/snapshot').json()['students'][0]['profileTheme']=='rose'
        assert coach.post('/api/auth/activate',json={'email':'student@demo.test','invitation':a.json()['invitation'],'password':'VeryLongPass123!'},headers=h).status_code==200
        with TestClient(app) as student:
            assert student.post('/api/auth/login',json={'email':'student@demo.test','password':'VeryLongPass123!'},headers=h).status_code==200
            s=student.get('/api/v1/snapshot').json()['students'][0]
            assert s['profileTheme']=='rose'
            assert 'notes' not in s
            assert student.patch(f'/api/v1/students/{sid}/profile',json={'profileTheme':'sky'},headers=h).status_code==404


def test_theme_migration_keeps_existing_student_rows(tmp_path,monkeypatch):
    monkeypatch.setattr(db,'DB_PATH',tmp_path/'previous_1_0.sqlite3')
    db.init_db()
    with db.connect() as cx:
        cx.execute('INSERT INTO users(id,email,role,name,active,created_at) VALUES(?,?,?,?,1,?)',('test-coach','example@demo.test','coach','Coach',db.now()))
        cx.execute('INSERT INTO students(id,coach_id,name,created_at) VALUES(?,?,?,?)',('st-1','test-coach','Persistent Student',db.now()))
        # Simulate pre-redesign v1 table without the new column.
        # SQLite DROP COLUMN requires supported modern SQLite; skip on unsupported runtimes.
        cx.execute('ALTER TABLE students DROP COLUMN profile_theme')
        cx.execute('PRAGMA user_version=10000')
    db.init_db()
    with db.connect() as cx:
        row=cx.execute('SELECT name,profile_theme FROM students WHERE id=?',('st-1',)).fetchone()
        assert row['name']=='Persistent Student' and row['profile_theme']=='mint'
        assert cx.execute('PRAGMA user_version').fetchone()[0]==10015
