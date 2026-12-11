import base64
from io import BytesIO
from PIL import Image
from test_achievement import env,api,local_today
C='/api/v1/coaching'

def test_checkin_compare_and_swap_and_replay(env):
    c,o,par,p,sid,topic,task=env
    body={'studentId':sid,'day':str(local_today()),'energy':2,'focus':4,'expectedRevision':'','clientRequestId':'checkin_final_00001'}
    r=api(p,'PUT',C+'/checkins',body);assert r.status_code==200,r.text
    revision=p.get(C+'/workspace').json()['checkins'][0]['revision'];assert len(revision)==64
    stale={**body,'energy':5,'clientRequestId':'checkin_final_00002'}
    assert api(p,'PUT',C+'/checkins',stale).status_code==409
    fresh={**stale,'expectedRevision':revision}
    assert api(p,'PUT',C+'/checkins',fresh).status_code==200
    assert api(p,'PUT',C+'/checkins',body).json()==r.json()
    assert p.get(C+'/workspace').json()['checkins'][0]['energy']==5
    assert par.get(C+'/workspace').status_code==403

def test_error_photo_exif_and_empty_note(env):
    c,o,par,p,sid,topic,task=env
    image=Image.new('RGB',(40,20),'red');exif=image.getexif();exif[274]=6
    out=BytesIO();image.save(out,format='JPEG',exif=exif)
    body={'studentId':sid,'reason':'attention','note':'Çözüm','imageBase64':base64.b64encode(out.getvalue()).decode()}
    assert api(p,'POST',C+'/errors',{**body,'note':'   '}).status_code==422
    r=api(p,'POST',C+'/errors',body);assert r.status_code==201,r.text
    saved=Image.open(BytesIO(p.get(C+'/errors/'+r.json()['id']+'/image').content));assert saved.size==(20,40) and not saved.getexif()
