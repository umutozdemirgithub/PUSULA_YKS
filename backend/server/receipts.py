"""Atomic replay receipts: checked after authorization, stored in the mutation transaction."""
import hashlib,json
from fastapi import HTTPException
from .db import now

def fingerprint(p, *, legacy_without_start=False):
    data=p.model_dump(mode='json',exclude={'clientRequestId'})
    # Default-only additions keep historical task-create receipt identities compatible.
    if type(p).__name__=='TaskInV1':
        for k,v in {'approvalMode':'manual','minAccuracy':50,'minCompletion':80,'resourceName':'','pageOrTestRange':'','workflowType':None,'autoRepeat':False}.items():
            if data.get(k)==v:data.pop(k,None)
        if legacy_without_start and data.get('startMinute') is None:
            data.pop('startMinute',None)
    if type(p).__name__=='TaskWorkIn':
        for k in ('resourceStart','resourceEnd','exam'):
            if data.get(k) is None:data.pop(k,None)
    if type(p).__name__=='ErrorNote' and data.get('crop') is None:data.pop('crop',None)
    if type(p).__name__=='Checkin' and data.get('expectedRevision') is None:data.pop('expectedRevision',None)
    return hashlib.sha256(json.dumps(data,sort_keys=True,separators=(',',':')).encode()).hexdigest()

def replay(db,u,p,operation):
    if not p.clientRequestId:return None
    row=db.execute('SELECT * FROM operation_receipts WHERE actor_id=? AND request_id=?',(u['id'],p.clientRequestId)).fetchone()
    if row is None:return None
    # Keep the v10.0.0 canonical hash; only a genuinely unscheduled task may
    # also match the pre-v10 hash. Non-null schedule values are never ignored.
    matches=row['payload_hash']==fingerprint(p)
    if not matches and operation=='create-task' and type(p).__name__=='TaskInV1' and p.startMinute is None:
        matches=row['payload_hash']==fingerprint(p,legacy_without_start=True)
    if row['operation']!=operation or not matches:
        raise HTTPException(409,'Gönderim kimliği farklı bir işlem için kullanılmış.')
    return json.loads(row['response_json'])

def receipt(db,u,p,operation,response):
    if p.clientRequestId:
        db.execute('INSERT INTO operation_receipts VALUES(?,?,?,?,?,?)',(u['id'],p.clientRequestId,operation,fingerprint(p),json.dumps(response),now()))
    return response
