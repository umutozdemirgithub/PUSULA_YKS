import os, sqlite3
from pathlib import Path
import pytest
from cryptography.fernet import Fernet
from server import db
from server.secure_backup import backup, restore
from manage import check_copy
from test_achievement import env

def test_encrypted_backup_roundtrip(tmp_path,monkeypatch):
    monkeypatch.setattr(db,'DB_PATH',tmp_path/'live.sqlite')
    monkeypatch.setenv('PUSULA_BACKUP_KEY',Fernet.generate_key().decode())
    db.init_db()
    with db.connect(write=True) as c:
        c.execute("INSERT INTO users(id,email,password_hash,role,name,active,created_at) VALUES('u','u@example.test','x','coach','Güvenli Test',1,?)",(db.now(),))
    dest=tmp_path/'snapshot.enc'; out=tmp_path/'restored.sqlite'
    with db.connect() as c: backup(c,dest,check_copy)
    assert not dest.read_bytes().startswith(b'SQLite format 3')
    assert b'G\xc3\xbcvenli Test' not in dest.read_bytes()
    restore(dest,out,check_copy)
    with sqlite3.connect(out) as c:
        check_copy(c); assert c.execute('select name from users').fetchone()[0]=='Güvenli Test'
    with pytest.raises(FileExistsError):restore(dest,out,check_copy)
    monkeypatch.setenv('PUSULA_BACKUP_KEY',Fernet.generate_key().decode())
    with pytest.raises(RuntimeError):restore(dest,tmp_path/'wrong.sqlite',check_copy)
    assert not (tmp_path/'wrong.sqlite').exists()

def test_backup_missing_key_and_tamper(tmp_path,monkeypatch):
    monkeypatch.setattr(db,'DB_PATH',tmp_path/'live.sqlite');db.init_db()
    monkeypatch.delenv('PUSULA_BACKUP_KEY',raising=False)
    path=tmp_path/'x.enc'
    with db.connect() as c:
        with pytest.raises(RuntimeError):backup(c,path,check_copy)
        monkeypatch.setenv('PUSULA_BACKUP_KEY',Fernet.generate_key().decode())
        backup(c,path,check_copy)
    data=bytearray(path.read_bytes()); data[len(data)//2]^=1;path.write_bytes(data)
    with pytest.raises(RuntimeError):restore(path,tmp_path/'bad.sqlite',check_copy)
    assert not (tmp_path/'bad.sqlite').exists()

def test_release_web_assets(env):
    coach,*_=env
    html=coach.get('/').text
    assert '/assets/experience.js' in html
    assert coach.get('/assets/experience.js').status_code==200
    assert 'pusula-shell-v10001-rc22' in coach.get('/sw.js').text
    assert 'aria-current' in coach.get('/assets/experience.js').text
