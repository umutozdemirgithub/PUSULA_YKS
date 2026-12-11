from test_achievement import env,api,local_today
from server import db,push
from datetime import datetime,timezone
import base64

P='/api/v1/push'
def setup(monkeypatch):
    monkeypatch.setenv('PUSULA_FCM_PROJECT','test-project');monkeypatch.setenv('GOOGLE_APPLICATION_CREDENTIALS','/not-a-real-key.json')
    monkeypatch.setenv('PUSULA_VAPID_PUBLIC','test-public');monkeypatch.setenv('PUSULA_VAPID_PRIVATE_FILE','/not-a-real-key.pem');monkeypatch.setenv('PUSULA_VAPID_SUBJECT','mailto:test@example.test')
def reg(client,token):return api(client,'POST',P+'/devices',{'provider':'fcm','endpoint':token})
def test_registration_isolation_and_logout(env,monkeypatch):
    c,o,par,p,sid,topic,task=env;setup(monkeypatch)
    a=reg(p,'device-student-00001');assert a.status_code==201,a.text
    assert reg(p,'device-student-00001').json()==a.json()
    assert reg(o,'device-student-00001').status_code==409
    assert o.get(P+'/status').json()['devices']==[]
    assert o.delete(P+'/devices/'+a.json()['id'],headers={'X-Pusula-Request':'1'}).status_code==200
    assert len(p.get(P+'/status').json()['devices'])==1
    assert api(p,'POST','/api/auth/logout',{}).status_code==200
    with db.connect() as cx:assert cx.execute('SELECT count(*) FROM push_devices').fetchone()[0]==0

def test_delivery_retries_quiet_hours_and_revocation(env,monkeypatch):
    c,o,par,p,sid,topic,task=env;setup(monkeypatch)
    assert reg(p,'device-student-00002').status_code==201
    assert reg(o,'device-outsider-0002').status_code==201
    assert api(c,'POST','/api/v1/tasks',{'studentId':sid,'date':str(local_today()),'subject':'Matematik','title':'Özel görev','minutes':45}).status_code==201
    with db.connect(write=True) as cx:
        rows=cx.execute('SELECT q.*,s.user_id FROM push_delivery q JOIN push_devices d ON d.id=q.device_id JOIN sessions s ON s.token_hash=d.session_hash').fetchall();assert len(rows)==1
        cx.execute('INSERT INTO ecosystem_preferences VALUES(?,?,?)',(rows[0]['user_id'],0,1439))
    clock=datetime.now(timezone.utc).replace(hour=10,minute=0,second=0,microsecond=0).timestamp();received=[]
    assert not push.dispatch_one(lambda j:received.append(j),lambda:clock)
    assert not received
    with db.connect(write=True) as cx:cx.execute('UPDATE ecosystem_preferences SET quiet_start=0,quiet_end=0');cx.execute('UPDATE push_delivery SET due=0')
    def fail(j):raise OSError('simulated transport failure')
    assert push.dispatch_one(fail,lambda:clock)
    with db.connect() as cx:assert tuple(cx.execute('SELECT state,attempts FROM push_delivery').fetchone())==('pending',1)
    assert not push.dispatch_one(lambda j:received.append(j),lambda:clock)
    assert push.dispatch_one(lambda j:received.append(j),lambda:clock+31)
    assert len(received)==1 and received[0]['endpoint']=='device-student-00002'
    with db.connect() as cx:assert tuple(cx.execute('SELECT state,attempts FROM push_delivery').fetchone())==('accepted',2)
    assert not push.dispatch_one(lambda j:received.append(j),lambda:clock+32)
    assert api(c,'POST','/api/v1/ecosystem/students/'+sid+'/messages',{'text':'Özel mesaj','clientRequestId':'push-test-message-001'}).status_code==201
    assert push.dispatch_one(lambda j:(_ for _ in ()).throw(push.Gone()),lambda:clock+33)
    assert p.get(P+'/status').json()['devices']==[]

def test_endpoint_validation_and_unconfigured(env,monkeypatch):
    c,*_=env
    monkeypatch.delenv('PUSULA_FCM_PROJECT',raising=False)
    assert reg(c,'test-device-token-0001').status_code==503
    setup(monkeypatch)
    keys={k:base64.urlsafe_b64encode(b'x'*n).decode().rstrip('=') for k,n in [('auth',16),('p256dh',65)]}
    for endpoint in ['http://fcm.googleapis.com/test','https://fcm.googleapis.com.evil.test/test','https://127.0.0.1/test','https://fcm.googleapis.com:444/test','https://evil@fcm.googleapis.com/test']:
        assert api(c,'POST',P+'/devices',{'provider':'web','endpoint':endpoint,'keys':keys}).status_code==422
    assert api(c,'POST',P+'/devices',{'provider':'web','endpoint':'https://fcm.googleapis.com/fcm/send/fake','keys':keys}).status_code==201
