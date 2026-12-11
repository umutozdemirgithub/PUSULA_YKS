"""Local HTTPS transport with an ephemeral certificate, not public ACME acceptance."""
import os,sys,tempfile,subprocess,time,socket,ssl
from pathlib import Path
from local_server import stop_server
from datetime import datetime,timedelta,timezone
import httpx
from cryptography import x509
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
os.chdir(Path(__file__).resolve().parents[1]);sys.path.insert(0,os.getcwd())
from server import db
from server.app import hasher
with tempfile.TemporaryDirectory() as tmp:
 p=Path(tmp);db.DB_PATH=p/'tls.sqlite';db.init_db()
 with db.connect(write=True) as c:c.execute('INSERT INTO users(id,email,password_hash,role,name,active,created_at) VALUES(?,?,?,?,?,1,?)',('coach','coach@example.test',hasher.hash('SafeExample!12345'),'coach','TLS Test',db.now()))
 key=rsa.generate_private_key(public_exponent=65537,key_size=2048);name=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,'localhost')]);now=datetime.now(timezone.utc)
 cert=x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(x509.random_serial_number()).not_valid_before(now-timedelta(minutes=1)).not_valid_after(now+timedelta(days=1)).add_extension(x509.SubjectAlternativeName([x509.DNSName('localhost')]),critical=False).sign(key,hashes.SHA256())
 (p/'cert.pem').write_bytes(cert.public_bytes(serialization.Encoding.PEM));(p/'key.pem').write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
 with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
 env={**os.environ,'PUSULA_DB_PATH':str(db.DB_PATH),'PUSULA_ENV':'production','PUSULA_COOKIE_SECURE':'1'}
 cmd=[sys.executable,'-m','uvicorn','server.app:app','--host','127.0.0.1','--port',str(port)]
 proc=subprocess.Popen(cmd+['--ssl-keyfile',str(p/'key.pem'),'--ssl-certfile',str(p/'cert.pem')],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
 try:
  context=ssl.create_default_context(cafile=str(p/'cert.pem'))
  with httpx.Client(base_url=f'https://localhost:{port}',verify=context,trust_env=False,timeout=3,headers={'X-Pusula-Request':'1'}) as c:
   for _ in range(60):
    try:
     if c.get('/api/health').json()['version']=='10.0.1':break
    except (httpx.HTTPError,ValueError):time.sleep(.1)
   else:raise RuntimeError('TLS server not ready')
   assert c.get('/api/health').headers['strict-transport-security']=='max-age=31536000'
   r=c.post('/api/auth/login',json={'email':'coach@example.test','password':'SafeExample!12345'});assert r.status_code==200,r.text
   cookie=r.headers['set-cookie'].lower();assert 'secure' in cookie and 'httponly' in cookie and 'samesite=lax' in cookie
   assert c.get('/api/v1/snapshot').status_code==200
   assert c.post('/api/auth/logout').status_code==200 and c.get('/api/v1/snapshot').status_code==401
 finally:stop_server(proc)
 proc=subprocess.Popen(cmd,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
 try:
  for _ in range(60):
   try:
    r=httpx.get(f'http://127.0.0.1:{port}/api/health',trust_env=False,timeout=1);break
   except httpx.HTTPError:time.sleep(.1)
  else:raise RuntimeError('HTTP server not ready')
  assert r.status_code==400 and 'HTTPS' in r.text
 finally:stop_server(proc)
 print('PASS local verified TLS, HSTS, Secure/HttpOnly/SameSite cookie, session, HTTP refusal')
