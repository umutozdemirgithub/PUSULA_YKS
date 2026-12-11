"""Bounded process-local API metrics, no request bodies or user identifiers."""
import os, secrets, time
from collections import defaultdict, deque
from threading import Lock
from fastapi import APIRouter, Request, HTTPException

router=APIRouter(); lock=Lock(); samples=defaultdict(lambda:deque(maxlen=1000))

def observe(route,method,status,ms):
    if not isinstance(route,str) or not route.startswith('/api/'):return
    with lock:samples[(method,route)].append((time.monotonic(),status,ms))

@router.get('/admin/telemetry',include_in_schema=False)
def telemetry(request:Request):
    token=os.getenv('PUSULA_TELEMETRY_TOKEN','')
    supplied=request.headers.get('authorization','')
    if len(token)<32 or not secrets.compare_digest(supplied,'Bearer '+token):raise HTTPException(404,'Not found')
    cutoff=time.monotonic()-3600
    with lock:copy={k:list(v) for k,v in samples.items()}
    rows=[]
    for (method,path),items in sorted(copy.items()):
        current=[x for x in items if x[0]>=cutoff]
        if not current:continue
        delays=sorted(x[2] for x in current);n=len(delays)
        rows.append({'method':method,'route':path,'samples':n,'errors5xx':sum(x[1]>=500 for x in current),'p95Ms':round(delays[(95*n+99)//100-1],2)})
    return {'scope':'single_process','windowSeconds':3600,'maxSamplesPerRoute':1000,'routes':rows,'queueStatus':'unknown; disconnected clients are not observable'}
