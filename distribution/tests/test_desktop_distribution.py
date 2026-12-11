import json
from pathlib import Path
import sys
from types import SimpleNamespace
import pytest

SOURCE=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(SOURCE/'distribution/windows'))
sys.path.insert(0,str(SOURCE/'backend'))
import desktop_common as dc
import offline_core as oc

@pytest.mark.parametrize('address',['http://example.org','https://user:secret@example.org','https://example.org/path','https://example.org?','https://example.org/#x','file:///tmp/foo','https://foo bar','https://foo\\bar','https://host:99999','https://host:0'])
def test_rejects_unsafe_address(address):
    with pytest.raises(ValueError): dc.normalize_address(address)

def test_address_storage(tmp_path,monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA',str(tmp_path))
    p=dc.data_dir('Online')/'connection.json'
    assert dc.load_address(p)==''
    assert dc.save_address(p,' HTTPS://Example.org:443/ ')=='https://example.org'
    assert dc.load_address(p)=='https://example.org'
    assert json.loads(p.read_text(encoding='utf-8'))=={'server':'https://example.org'}
    assert dc.data_dir('Offline')!=dc.data_dir('Online')

def test_probe_no_credentials_and_version():
    class Response:
        status=200
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def read(self,n):return self.body
    r=Response();r.body=b'{"status":"ok","version":"10.0.1"}'
    def opened(req,timeout):
        assert req.full_url=='https://example.org/api/health' and timeout==8
        assert 'Cookie' not in req.headers and 'Authorization' not in req.headers
        return r
    opener=SimpleNamespace(open=opened)
    assert dc.probe('https://example.org',opener)=='https://example.org'
    r.body=b'{"status":"ok","version":"1.0.0"}'
    with pytest.raises(ValueError):dc.probe('https://example.org',opener)

def test_offline_first_account_and_backup(tmp_path,monkeypatch):
    from server import db
    from argon2 import PasswordHasher
    monkeypatch.setattr(db,'DB_PATH',tmp_path/'live.sqlite3')
    assert oc.needs_coach()
    with pytest.raises(ValueError):oc.create_first_coach('a@example.test','Test Coach','short','short')
    oc.create_first_coach('A@example.test','Test Coach','Synthetic!12345','Synthetic!12345')
    assert not oc.needs_coach()
    with pytest.raises(RuntimeError):oc.create_first_coach('b@example.test','Test Coach','Synthetic!12345','Synthetic!12345')
    with db.connect() as conn:
        row=conn.execute('SELECT * FROM users').fetchone()
        assert row['email']=='a@example.test' and row['role']=='coach'
        assert PasswordHasher().verify(row['password_hash'],'Synthetic!12345')
    out=tmp_path/'backup.sqlite3';oc.backup(out)
    import sqlite3
    with sqlite3.connect(out) as conn:assert conn.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
    with pytest.raises(FileExistsError):oc.backup(out)
    with pytest.raises(ValueError):oc.backup(db.DB_PATH)

def test_stage_excludes_secrets(tmp_path):
    sys.path.insert(0,str(SOURCE/'distribution'))
    from stage_sources import stage
    a=tmp_path/'source';b=tmp_path/'stage';b.mkdir()
    for path in ['backend/server/app.py','backend/data/live.sqlite3','backend/.venv-acceptance/secret.txt','backend/.venv-lock/secret.txt','mobile/lib/main.dart','mobile/android/key.properties','mobile/android/app/google-services.json','mobile/.pub-cache/cache','distribution/windows/online_launcher.py']:
        p=a/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_text('dummy', encoding='utf-8')
    stage(a,b)
    assert (b/'backend/server/app.py').exists() and (b/'mobile/lib/main.dart').exists()
    assert (b/'distribution/windows/online_launcher.py').exists()
    assert not (b/'backend/data').exists() and not (b/'mobile/android/key.properties').exists() and not (b/'mobile/android/app/google-services.json').exists()
    assert not (b/'mobile/.pub-cache').exists()
    assert not (b/'backend/.venv-acceptance').exists() and not (b/'backend/.venv-lock').exists()


def test_windows_build_entrypoints_match_staged_tree():
    script=(SOURCE/'distribution/BUILD_WINDOWS.ps1').read_text(encoding='utf-8-sig')
    assert "$env:PYTHONUTF8='1'" in script
    assert r"distribution\windows\'+$m.ToLowerInvariant()+'_launcher.py'" in script
    for mode in ('offline','online'):
        assert (SOURCE/'distribution/windows'/f'{mode}_launcher.py').is_file()
