from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Event

from fastapi.testclient import TestClient
from server import app as server_app
from server.app import token_hash
from server import db
from server.insights import local_today
from test_achievement import api, env, PW


def test_coach_confirms_the_pair_rendered_in_the_snapshot(env):
    coach, _, _, student, sid, tid, _ = env
    endpoint='/api/v1/topic-assessments'
    verify=f'/api/v1/students/{sid}/topics/{tid}/verify'
    initial={'studentId':sid,'topicId':tid,'date':(local_today()-timedelta(days=2)).isoformat(),
             'stage':'initial','correct':8,'wrong':2,'blank':0}
    retention={**initial,'date':local_today().isoformat(),'stage':'retention','correct':9,'wrong':3}
    first=api(student,'POST',endpoint,initial).json()['id']
    previous=api(student,'POST',endpoint,retention).json()['id']
    ready=coach.get('/api/v1/snapshot').json()['premium']['pipeline'][0]
    assert (ready['firstAssessmentId'],ready['secondAssessmentId'])==(first,previous)
    latest=api(student,'POST',endpoint,retention).json()['id']
    assert api(coach,'POST',verify,{'firstAssessmentId':first,'secondAssessmentId':previous}).status_code==409
    assert api(coach,'POST',verify,{'firstAssessmentId':first,'secondAssessmentId':latest}).status_code==200
    approval=coach.get('/api/v1/snapshot').json()['topicVerifications'][0]
    assert (approval['firstAssessmentId'],approval['secondAssessmentId'])==(first,latest)


def test_student_archive_revokes_sessions_and_pending_invitations(env):
    coach, _, parent, student, sid, _, _ = env
    pending=api(coach,'POST','/api/coach/students',{'name':'Bekleyen Öğrenci','email':'pending@example.test'}).json()
    for student_id in (sid,pending['id']):
        assert api(coach,'POST',f'/api/v1/coach/students/{student_id}/archive',{}).status_code==200
    assert coach.get('/api/snapshot').json()['students']==[]
    assert coach.get('/api/v1/snapshot').json()['students']==[]
    assert parent.get('/api/v1/snapshot').json()['students']==[]
    assert student.get('/api/auth/me').status_code==401
    with db.connect() as conn:
        assert conn.execute('SELECT 1 FROM invitations WHERE token_hash=?',(token_hash(pending['invitation']),)).fetchone() is None
        assert conn.execute('SELECT count(*) FROM students WHERE archived=1').fetchone()[0]==2


def test_upgrade_reconciles_existing_archived_student(env):
    coach, _, _, student, sid, _, _=env
    with db.connect(write=True) as conn:
        conn.execute('PRAGMA user_version=10007')
        conn.execute('UPDATE students SET archived=1 WHERE id=?',(sid,))
    db.init_db()
    assert student.get('/api/auth/me').status_code==401
    assert coach.get('/api/snapshot').json()['students']==[]
    with db.connect() as conn:
        assert conn.execute('PRAGMA user_version').fetchone()[0]==db.SCHEMA_VERSION
        assert conn.execute('SELECT archived FROM students WHERE id=?',(sid,)).fetchone()[0]==1


def test_password_verification_allows_archive_and_rechecks_active_account(env, monkeypatch):
    coach, _, _, _, sid, _, _=env
    entered=Event()
    release=Event()
    hasher=server_app.hasher

    class PausedHasher:
        def verify(self, password_hash, password):
            entered.set()
            assert release.wait(10)
            return hasher.verify(password_hash,password)

    monkeypatch.setattr(server_app,'hasher',PausedHasher())
    with TestClient(server_app.app) as student, ThreadPoolExecutor(max_workers=2) as pool:
        login=pool.submit(api,student,'POST','/api/auth/login',{'email':'pupil@example.test','password':PW})
        try:
            assert entered.wait(5)
            archived=pool.submit(api,coach,'POST',f'/api/v1/coach/students/{sid}/archive',{})
            assert archived.result(timeout=5).status_code==200
        finally:
            release.set()
        assert login.result(timeout=5).status_code==401
        assert student.get('/api/auth/me').status_code==401
