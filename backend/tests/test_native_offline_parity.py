"""Server-side replay and isolation of new mobile queue operations. No native compilation claim."""
import base64
from io import BytesIO
from datetime import timedelta
from PIL import Image
from test_achievement import env, api, local_today
from server import db
C='/api/v1/coaching'

def test_image_receipt_and_replay_after_limit(env):
    c,o,par,p,sid,topic,task=env
    stream=BytesIO();Image.new('RGB',(32,32),'red').save(stream,format='PNG')
    b={'studentId':sid,'taskId':task,'reason':'attention','note':'Soru','imageBase64':base64.b64encode(stream.getvalue()).decode(),'clientRequestId':'error_replay_00001'}
    r=api(p,'POST',C+'/errors',b);assert r.status_code==201,r.text
    for i in range(2):assert api(p,'POST',C+'/errors',{**b,'clientRequestId':f'error_replay_0001{i}'}).status_code==201
    assert api(p,'POST',C+'/errors',b).json()==r.json()
    assert api(p,'POST',C+'/errors',{**b,'note':'Farklı'}).status_code==409
    assert api(c,'POST',C+'/errors',b).status_code==403
    assert len(p.get(C+'/workspace').json()['errors'])==3
    path=C+'/errors/'+r.json()['id']+'/image'
    assert p.get(path).content.startswith(b'\xff\xd8')
    assert par.get(path).status_code==403 and o.get(path).status_code==404

def test_checkin_replay_does_not_undo_newer_update(env):
    c,o,par,p,sid,topic,task=env
    b={'studentId':sid,'day':str(local_today()),'energy':2,'focus':3,'note':'İlk','clientRequestId':'checkin_replay_001'}
    r=api(p,'PUT',C+'/checkins',b);assert r.status_code==200,r.text
    revision=p.get(C+'/workspace').json()['checkins'][0]['revision']
    assert api(p,'PUT',C+'/checkins',{**b,'energy':5,'note':'Yeni','clientRequestId':'checkin_replay_002'}).status_code==409
    assert api(p,'PUT',C+'/checkins',{**b,'energy':5,'note':'Yeni','clientRequestId':'checkin_replay_002','expectedRevision':revision}).status_code==200
    assert api(p,'PUT',C+'/checkins',b).json()==r.json()
    assert p.get(C+'/workspace').json()['checkins'][0]['energy']==5
    assert api(p,'PUT',C+'/checkins',{**b,'energy':4}).status_code==409
    assert api(par,'PUT',C+'/checkins',b).status_code==403
    assert par.get(C+'/workspace').status_code==403

def test_reschedule_replay_after_coach_decision(env):
    c,o,par,p,sid,topic,task=env
    b={'date':str(local_today()+timedelta(days=2)),'reason':'Plan değişikliği','expectedTaskVersion':0,'clientRequestId':'reschedule_replay_01'}
    path=C+f'/tasks/{task}/reschedule'
    r=api(p,'POST',path,b);assert r.status_code==201,r.text
    assert api(p,'POST',path,b).json()==r.json()
    assert api(c,'POST',C+f'/reschedule/{r.json()["id"]}/review',{'decision':'approved'}).status_code==200
    assert api(p,'POST',path,b).json()==r.json()
    assert api(p,'POST',path,{**b,'reason':'Değişti'}).status_code==409
    assert len(p.get(C+'/workspace').json()['reschedules'])==1
    assert api(c,'POST',path,b).status_code==403

def test_native_source_contract():
    from pathlib import Path
    root=Path(__file__).resolve().parents[2]
    mobile=root/'mobile/lib';api=(mobile/'api.dart').read_text(encoding='utf-8');ui=(mobile/'coaching_ui.dart').read_text(encoding='utf-8')
    for path in ('/api/v1/coaching/errors','/api/v1/coaching/checkins','/api/v1/coaching/proposals','/reschedule'):
        assert path in api
    for key in ('imageParts','_coachingKey','offlineLifetime','_deleteImage'):
        assert key in api
    for key in ('InteractiveViewer','LongPressDraggable','DragTarget','bulk-review','clone-week','NativeTools.photo'):
        assert key in ui
