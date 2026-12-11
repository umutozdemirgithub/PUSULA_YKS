"""Independent integrity regressions using real API and temporary SQLite."""
import hashlib,json
from datetime import timedelta
import pytest
from test_achievement import env,api,local_today
from server import db
from server.features import TaskInV1
V='/api/v1'; E=V+'/ecosystem'; C=V+'/coaching'
def payload(sid,**kw):
    return dict(studentId=sid,date=str(local_today()),subject='Matematik',title='Stabilizasyon görevi',minutes=30)|kw

def resource(c):
    body=dict(name='Stabilizasyon kitabı',subject='Matematik',publisher='Yayınevi',edition='1',resourceType='question_bank')
    r=api(c,'POST',C+'/resources',body);assert r.status_code==201,r.text
    rid=r.json()['id']
    assert api(c,'PUT',E+f'/resources/{rid}/metadata',dict(totalUnits=100,unit='page',difficulty='intermediate')).status_code==200
    return rid,body

@pytest.mark.parametrize('field,value',[('subject','Türkçe'),('name','Başka kitap'),('publisher','Başka yayınevi'),('edition','2'),('resourceType','video')])
def test_linked_identity_immutable(env,field,value):
    c,o,_,_,sid,topic,tid=env; rid,body=resource(c)
    assert api(c,'PUT',E+f'/tasks/{tid}/resource',dict(resourceId=rid,start=1,end=10,expectedTaskVersion=0)).status_code==200
    assert api(o,'PUT',C+f'/resources/{rid}',body|{field:value}).status_code==404
    r=api(c,'PUT',C+f'/resources/{rid}',body|{field:value});assert r.status_code==409,r.text
    assert api(c,'PUT',C+f'/resources/{rid}',body|{'description':'Not düzeltmesi','level':'advanced'}).status_code==200
    with db.connect() as cx:
        assert cx.execute('SELECT t.subject,r.subject,t.resource_name,r.name FROM task_resource_links l JOIN tasks t ON t.id=l.task_id JOIN resource_library r ON r.id=l.resource_id WHERE t.id=?',(tid,)).fetchone()[:]==('Matematik','Matematik',body['name'],body['name'])
        assert cx.execute('PRAGMA foreign_key_check').fetchall()==[]

def test_mapped_resource_identity_and_extent(env):
    c,_,_,_,sid,topic,tid=env;rid,body=resource(c)
    assert api(c,'PUT',V+f'/advanced/resources/{rid}/topics',dict(topicId=topic,start=1,end=10)).status_code==200
    assert api(c,'PUT',C+f'/resources/{rid}',body|{'subject':'Türkçe'}).status_code==409
    assert api(c,'PUT',E+f'/resources/{rid}/metadata',dict(totalUnits=5,unit='page',difficulty='intermediate')).status_code==409
    assert api(c,'PUT',E+f'/resources/{rid}/metadata',dict(totalUnits=100,unit='page',difficulty='advanced')).status_code==200

def historical_hash(p,include_start):
    data=TaskInV1(**p).model_dump(mode='json',exclude={'clientRequestId'})
    for k,v in {'approvalMode':'manual','minAccuracy':50,'minCompletion':80,'resourceName':'','pageOrTestRange':'','workflowType':None,'autoRepeat':False}.items():
        if data.get(k)==v:data.pop(k,None)
    if not include_start:data.pop('startMinute',None)
    return hashlib.sha256(json.dumps(data,sort_keys=True,separators=(',',':')).encode()).hexdigest()

@pytest.mark.parametrize('include_start',[False,True])
def test_historical_receipts_and_conflicts(env,include_start):
    c,_,_,_,sid,topic,tid=env;p=payload(sid,clientRequestId='stabilization-old-receipt-01')
    with db.connect(write=True) as cx:cx.execute('INSERT INTO operation_receipts VALUES(?,?,?,?,?,?)',('owner',p['clientRequestId'],'create-task',historical_hash(p,include_start),json.dumps({'id':tid}),db.now()))
    for body in (p,p|{'startMinute':None}):
        r=api(c,'POST',V+'/tasks',body);assert r.status_code==201,r.text;assert r.json()=={'id':tid}
    for changed in ({'startMinute':600},{'title':'Farklı görev'},{'minutes':45}):assert api(c,'POST',V+'/tasks',p|changed).status_code==409
    with db.connect() as cx:
        assert cx.execute('SELECT COUNT(*) FROM tasks').fetchone()[0]==1
        assert cx.execute('SELECT COUNT(*) FROM operation_receipts').fetchone()[0]==1

def test_new_scheduled_receipt_does_not_ignore_time(env):
    c,_,_,_,sid,topic,tid=env;p=payload(sid,clientRequestId='stabilization-new-receipt-01',startMinute=600)
    r=api(c,'POST',V+'/tasks',p);assert r.status_code==201,r.text
    assert api(c,'POST',V+'/tasks',p).json()==r.json()
    for changed in (None,601):assert api(c,'POST',V+'/tasks',p|{'startMinute':changed}).status_code==409

@pytest.mark.parametrize('field,value',[('title','   '),('subject','\t \n'),('title',' A '),('subject','\u00a0\u00a0')])
def test_blank_task_fields_all_entrypoints(env,field,value):
    c,_,_,_,sid,topic,tid=env;bad=payload(sid)|{field:value};edit={k:v for k,v in bad.items() if k!='studentId'}
    assert api(c,'POST',V+'/tasks',bad).status_code==422
    assert api(c,'POST','/api/coach/tasks',bad).status_code==422
    assert api(c,'PUT',V+f'/tasks/{tid}',edit).status_code==422
    assert api(c,'POST',V+'/coach/tasks/bulk',edit|{'studentIds':[sid]}).status_code==422
    with db.connect() as cx:assert cx.execute('SELECT COUNT(*) FROM tasks').fetchone()[0]==1

def test_past_schedule_rejected_without_data_loss(env):
    c,_,_,_,sid,topic,tid=env;p=payload(sid,date=str(local_today()-timedelta(days=1)))
    assert api(c,'POST',V+'/tasks',p|{'startMinute':600}).status_code==422
    r=api(c,'POST',V+'/tasks',p);assert r.status_code==201,r.text;past=r.json()['id']
    assert api(c,'PUT',E+f'/tasks/{past}/block',dict(startMinute=600,expectedTaskVersion=0)).status_code==422
    with db.connect() as cx:
        assert cx.execute('SELECT date,version FROM tasks WHERE id=?',(past,)).fetchone()[:]==(p['date'],0)
        assert cx.execute('SELECT COUNT(*) FROM schedule_blocks WHERE task_id=?',(past,)).fetchone()[0]==0
    assert api(c,'PUT',E+f'/tasks/{tid}/block',dict(startMinute=600,expectedTaskVersion=0)).status_code==200
