import pytest
from cryptography.fernet import Fernet
from server import db
from ops_cycle import cycle,check_fresh

def test_periodic_backup_verified(tmp_path,monkeypatch):
    monkeypatch.setattr(db,'DB_PATH',tmp_path/'db.sqlite')
    monkeypatch.setenv('PUSULA_BACKUP_KEY',Fernet.generate_key().decode())
    db.init_db(); d=tmp_path/'backups'
    first=cycle(d); second=cycle(d)
    assert first['backup']!=second['backup']
    assert check_fresh(d,26)['status']=='ok'
    assert not (d/first['backup']).read_bytes().startswith(b'SQLite format 3')
    assert len(list(d.glob('*.fernet')))==2
    (d/second['backup']).unlink()
    with pytest.raises(RuntimeError):check_fresh(d,26)

def test_missing_db_not_created(tmp_path,monkeypatch):
    monkeypatch.setattr(db,'DB_PATH',tmp_path/'absent.sqlite')
    with pytest.raises(RuntimeError):cycle(tmp_path/'backups')
    assert not db.DB_PATH.exists()

def test_same_size_backup_tampering_detected(tmp_path,monkeypatch):
    monkeypatch.setattr(db,'DB_PATH',tmp_path/'db.sqlite')
    monkeypatch.setenv('PUSULA_BACKUP_KEY',Fernet.generate_key().decode())
    db.init_db(); directory=tmp_path/'backups'; info=cycle(directory)
    path=directory/info['backup']; raw=bytearray(path.read_bytes()); raw[-2]^=1; path.write_bytes(raw)
    with pytest.raises(RuntimeError,match='bütünlük'):check_fresh(directory,26)
