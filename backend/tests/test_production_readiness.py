from pathlib import Path
import xml.etree.ElementTree as ET
from fastapi.testclient import TestClient
from test_achievement import env
from server import db
import server.app as appmod

ROOT=Path(__file__).resolve().parents[2]

def test_readiness_and_host_guard(env,monkeypatch):
    coach,*_=env
    assert coach.get('/api/ready').json()=={'status':'ready','version':'10.0.1'}
    monkeypatch.setattr(appmod,'PRODUCTION',True); monkeypatch.setattr(appmod,'COOKIE_SECURE',True)
    monkeypatch.setattr(appmod,'ALLOWED_HOSTS',{'pusula.example.test'})
    with TestClient(appmod.app,base_url='https://pusula.example.test') as c:
        assert c.get('/api/ready').status_code==200
        assert c.get('/api/ready',headers={'Host':'unknown.example.test'}).status_code==400
        assert c.post('/api/auth/login',headers={'Content-Length':str(2*1024*1024+1),'X-Pusula-Request':'1'},content=b'{}').status_code==413
        with db.connect(write=True) as conn:conn.execute('PRAGMA user_version=0')
        assert c.get('/api/ready').status_code==503
        with db.connect(write=True) as conn:conn.execute('PRAGMA user_version=10012')

def test_android_manifest_configuration():
    src=ROOT/'mobile/android/app/src'
    main=src/'main/AndroidManifest.xml'
    ns='{http://schemas.android.com/apk/res/android}'
    a=ET.parse(main).getroot().find('application');assert a.get(ns+'allowBackup')=='false' and a.get(ns+'usesCleartextTraffic')=='false'
    assert any(p.get(ns+'name')=='android.permission.INTERNET' for p in ET.parse(main).getroot().findall('uses-permission'))
    debug=ET.parse(src/'debug/AndroidManifest.xml').getroot().find('application')
    assert debug.get(ns+'usesCleartextTraffic')=='true'
    assert debug.get('{http://schemas.android.com/tools}replace')=='android:usesCleartextTraffic'

def test_windows_consumes_the_packaged_android_project_and_lock():
    s=(ROOT/'mobile/KUR_FLUTTER_WINDOWS.ps1').read_text(encoding='utf-8-sig')
    assert '--enforce-lockfile' in s and 'key.properties' in s and 'subst.exe' in s
    assert 'flutter create' not in s and 'Configure-AndroidManifest' not in s
    # S002: formal builds consume a reviewed lock, never regenerate it.
    assert "@('pub', 'get')" not in s
    assert 'Reviewed pubspec.lock required' in s and 'pubspec.lock changed during acceptance' in s

def test_backup_key_file(tmp_path,monkeypatch):
    from cryptography.fernet import Fernet
    from server.secure_backup import cipher
    key=Fernet.generate_key();secret=tmp_path/'secret';secret.write_bytes(key+b'\n')
    monkeypatch.delenv('PUSULA_BACKUP_KEY',raising=False);monkeypatch.setenv('PUSULA_BACKUP_KEY_FILE',str(secret))
    assert Fernet(key).decrypt(cipher().encrypt(b'isolated'))==b'isolated'
    monkeypatch.setenv('PUSULA_BACKUP_KEY',key.decode())
    import pytest
    with pytest.raises(RuntimeError):cipher()

def test_actual_chunked_request_body_limit(env,monkeypatch):
    import asyncio
    monkeypatch.setattr(appmod,'MAX_REQUEST_BYTES',32)
    seen=[]
    async def downstream(scope,receive,send):
        seen.append((await receive())['body'])
    async def run(chunks,headers=()):
        incoming=iter([{'type':'http.request','body':x,'more_body':i<len(chunks)-1} for i,x in enumerate(chunks)])
        sent=[]
        async def receive():return next(incoming)
        async def send(x):sent.append(x)
        await appmod.BoundedRequestBody(downstream)({'type':'http','method':'POST','path':'/api/auth/login','headers':headers},receive,send)
        return sent
    assert asyncio.run(run([b'a'*16,b'b'*17]))[0]['status']==413
    assert asyncio.run(run([b'a'*16,b'b'*17],[(b'content-length',b'2')]))[0]['status']==413
    assert seen==[]
    assert asyncio.run(run([b'a'*16,b'b'*16]))==[]
    assert seen==[b'a'*16+b'b'*16]
