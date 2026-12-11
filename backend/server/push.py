"""Opt-in remote push. Durable leased delivery, no student data in payload."""
import os,json,time,base64,logging
from datetime import datetime, timezone
from urllib.parse import urlsplit
from fastapi import APIRouter,Depends,Request
from pydantic import BaseModel,Field
from .app import current_user,COOKIE,token_hash,http_error,uid
from .db import connect,now
router=APIRouter(prefix='/api/v1/push',tags=['push'])
log=logging.getLogger('pusula.push')
def configured(provider):
    if provider=='web':return bool(os.getenv('PUSULA_VAPID_PUBLIC') and os.getenv('PUSULA_VAPID_PRIVATE_FILE') and os.getenv('PUSULA_VAPID_SUBJECT'))
    return bool(os.getenv('PUSULA_FCM_PROJECT') and os.getenv('GOOGLE_APPLICATION_CREDENTIALS'))

class Device(BaseModel):
    provider:str
    endpoint:str=Field(min_length=10,max_length=2048)
    keys:dict[str,str]=Field(default_factory=dict)

def decode_key(value):
    return base64.b64decode(value+'='*((-len(value))%4),altchars=b'-_',validate=True)
def validate_device(p):
    if p.provider=='fcm':
        if p.keys or not all(c.isascii() and (c.isalnum() or c in '_:-') for c in p.endpoint):http_error(422,'FCM token geçersiz.')
    elif p.provider=='web':
        try:
            u=urlsplit(p.endpoint)
            allowed={'fcm.googleapis.com','updates.push.services.mozilla.com','web.push.apple.com','wns.windows.com'}
            assert u.scheme=='https' and u.hostname in allowed and u.port in (None,443) and not u.username and not u.password and not u.fragment and u.path.startswith('/')
            assert set(p.keys)=={'p256dh','auth'} and len(decode_key(p.keys['p256dh']))==65 and len(decode_key(p.keys['auth']))==16
        except Exception:http_error(422,'Web Push adresi veya anahtarları geçersiz.')
    else:http_error(422,'Bildirim sağlayıcısı desteklenmiyor.')

@router.get('/config')
def config(u=Depends(current_user)):
    return {'web':configured('web'),'fcm':configured('fcm'),'vapidPublic':os.getenv('PUSULA_VAPID_PUBLIC','') if configured('web') else ''}

@router.post('/devices',status_code=201)
def register(p:Device,request:Request,u=Depends(current_user)):
    validate_device(p)
    if not configured(p.provider):http_error(503,'Push sağlayıcısı yapılandırılmamış.')
    sh=token_hash(request.cookies[COOKIE])
    with connect(write=True) as db:
        db.execute('DELETE FROM push_devices WHERE session_hash IN (SELECT token_hash FROM sessions WHERE expires_at<=?)',(now(),))
        row=db.execute('SELECT d.id,s.user_id,d.session_hash FROM push_devices d JOIN sessions s ON s.token_hash=d.session_hash WHERE endpoint=?',(p.endpoint,)).fetchone()
        # Do not allow a different user to hijack a live device subscription.
        if row and row['user_id']!=u['id']:http_error(409,'Cihaz başka bir aktif hesaba bağlı. Önce eski oturumu kapatın.')
        if row and row['session_hash']==sh:
            db.execute('UPDATE push_devices SET keys_json=? WHERE id=?',(json.dumps(p.keys),row['id']));return {'id':row['id']}
        if row:db.execute('DELETE FROM push_devices WHERE id=?',(row['id'],))
        if db.execute('SELECT count(*) FROM push_devices WHERE session_hash=?',(sh,)).fetchone()[0]>=10:http_error(429,'Cihaz sınırı doldu.')
        ident=uid();db.execute('INSERT INTO push_devices VALUES(?,?,?,?,?,?)',(ident,sh,p.provider,p.endpoint,json.dumps(p.keys),now()));return {'id':ident}

@router.delete('/devices/{ident}')
def unregister(ident:str,request:Request,u=Depends(current_user)):
    with connect(write=True) as db:db.execute('DELETE FROM push_devices WHERE id=? AND session_hash=?',(ident,token_hash(request.cookies[COOKIE])))
    return {'ok':True}

@router.get('/status')
def status(request:Request,u=Depends(current_user)):
    with connect(read=True) as db:
        return {'devices':[dict(r) for r in db.execute('SELECT id,provider,created_at FROM push_devices WHERE session_hash=?',(token_hash(request.cookies[COOKIE]),))]}

class Gone(Exception):pass

def send_remote(job):
    """Generic payload only. Provider acceptance != device delivery."""
    if job['provider']=='web':
        from pywebpush import webpush,WebPushException
        import requests
        class NoRedirect(requests.Session):
            def request(self,*args,**kwargs):
                kwargs['allow_redirects']=False
                return super().request(*args,**kwargs)
        try:webpush(subscription_info={'endpoint':job['endpoint'],'keys':json.loads(job['keys_json'])},data=json.dumps({'kind':'update'}),vapid_private_key=os.environ['PUSULA_VAPID_PRIVATE_FILE'],vapid_claims={'sub':os.environ['PUSULA_VAPID_SUBJECT']},ttl=300,timeout=10,requests_session=NoRedirect())
        except WebPushException as e:
            if e.response is not None and e.response.status_code in (404,410):raise Gone() from None
            raise
    else:
        from google.oauth2 import service_account
        from google.auth.transport.requests import Request as GoogleRequest
        import urllib.request,urllib.error
        project=os.environ['PUSULA_FCM_PROJECT']
        if not project or not all(c.isascii() and (c.isalnum() or c=='-') for c in project):raise ValueError('FCM project')
        credentials=service_account.Credentials.from_service_account_file(os.environ['GOOGLE_APPLICATION_CREDENTIALS'],scopes=['https://www.googleapis.com/auth/firebase.messaging']);credentials.refresh(GoogleRequest())
        payload={'message':{'token':job['endpoint'],'notification':{'title':'Pusula YKS','body':'Yeni bir güncelleme var. Uygulamayı açın.'},'android':{'ttl':'300s','notification':{'tag':'pusula-update','visibility':'PRIVATE'}},'apns':{'headers':{'apns-expiration':str(int(time.time())+300)}}}}
        request=urllib.request.Request(f'https://fcm.googleapis.com/v1/projects/{project}/messages:send',data=json.dumps(payload).encode(),headers={'Authorization':'Bearer '+credentials.token,'Content-Type':'application/json'})
        try:
            with urllib.request.urlopen(request,timeout=10) as r:r.read(65536)
        except urllib.error.HTTPError as e:
            try:details=json.loads(e.read(65536))['error'].get('details',[])
            except Exception:details=[]
            if any(d.get('errorCode')=='UNREGISTERED' for d in details):raise Gone() from None
            raise

def dispatch_one(sender=send_remote,clock=time.time):
    ts=clock();minute=(datetime.fromtimestamp(ts,timezone.utc).hour*60+datetime.fromtimestamp(ts,timezone.utc).minute+180)%1440
    with connect(write=True) as db:
        db.execute('DELETE FROM push_devices WHERE session_hash IN (SELECT s.token_hash FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.expires_at<=? OR u.active=0)',(now(),))
        db.execute('DELETE FROM push_events WHERE julianday(created_at)<julianday(?,\'-7 days\')',(now(),))
        rows=db.execute("""SELECT q.*,d.provider,d.endpoint,d.keys_json,s.user_id,COALESCE(p.quiet_start,1260) qs,COALESCE(p.quiet_end,540) qe FROM push_delivery q JOIN push_devices d ON d.id=q.device_id JOIN sessions s ON s.token_hash=d.session_hash JOIN users u ON u.id=s.user_id LEFT JOIN ecosystem_preferences p ON p.user_id=s.user_id WHERE q.state IN ('pending','leased') AND q.due<=? AND s.expires_at>? AND u.active=1 ORDER BY q.due,q.event_id LIMIT 100""",(ts,now())).fetchall()
        job=None
        for r in rows:
            qs,qe=r['qs'],r['qe'];quiet=qs!=qe and (qs<=minute<qe if qs<qe else minute>=qs or minute<qe)
            if quiet:db.execute('UPDATE push_delivery SET due=? WHERE event_id=? AND device_id=?',(ts+max(60,((qe-minute)%1440)*60),r['event_id'],r['device_id']));continue
            if not configured(r['provider']):db.execute('UPDATE push_delivery SET due=? WHERE event_id=? AND device_id=?',(ts+300,r['event_id'],r['device_id']));continue
            job=dict(r);break
        if job is None:return False
        lease=uid();db.execute("UPDATE push_delivery SET state='leased',lease=?,due=? WHERE event_id=? AND device_id=?",(lease,ts+120,job['event_id'],job['device_id']))
    state='accepted';due=0
    try:sender(job)
    except Gone:
        with connect(write=True) as db:db.execute('DELETE FROM push_devices WHERE id=?',(job['device_id'],))
        return True
    except Exception:
        state='failed' if job['attempts']>=7 else 'pending';due=ts+min(3600,30*2**job['attempts']);log.warning('Push provider error; retry state=%s',state)
    with connect(write=True) as db:db.execute('UPDATE push_delivery SET state=?,due=?,attempts=attempts+1,lease=NULL WHERE event_id=? AND device_id=? AND lease=?',(state,due,job['event_id'],job['device_id'],lease))
    return True
