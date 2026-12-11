"""Fresh v1 installation and independent artifact checks."""
import uuid
from fastapi.testclient import TestClient
from server import db
from server.app import app

def test_fresh_schema_is_idempotent_and_sealed(tmp_path,monkeypatch):
    dbfile=tmp_path/'fresh.sqlite3'
    monkeypatch.setattr(db,'DB_PATH',dbfile)
    assert not dbfile.exists()
    db.init_db()
    db.init_db()
    with db.connect() as conn:
        assert conn.execute('PRAGMA user_version').fetchone()[0]==10015
        assert len(conn.execute('SELECT id FROM topics').fetchall())>=75
        assert conn.execute('PRAGMA foreign_key_check').fetchall()==[]
        assert conn.execute('SELECT count(*) FROM users').fetchone()[0]==0
        assert conn.execute('SELECT count(*) FROM students').fetchone()[0]==0
        assert conn.execute('SELECT count(*) FROM sessions').fetchone()[0]==0
        tables={r['name'] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert 'app_migrations' not in tables
    with TestClient(app) as client:
        response=client.get('/api/health')
        assert response.status_code==200
        assert response.json()=={'status':'ok','version':'10.0.1'}
        assert client.get('/api/v1/snapshot').status_code==401
        assert client.get('/').status_code==200
        assert client.get('/assets/features.js').status_code==200
        assert client.get('/assets/manifest.webmanifest').status_code==200

def test_reject_unknown_existing_schema(tmp_path,monkeypatch):
    from sqlite3 import connect
    dbfile=tmp_path/'preexisting.sqlite3'
    monkeypatch.setattr(db,'DB_PATH',dbfile)
    with connect(dbfile) as conn:
        conn.execute('CREATE TABLE students (id TEXT PRIMARY KEY)')
    import pytest
    with pytest.raises(RuntimeError,match='Eski ya da bilinmeyen'):
        db.init_db()
