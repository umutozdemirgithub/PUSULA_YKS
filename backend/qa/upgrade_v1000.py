"""Exact v10.0.0 producer ZIP -> current source, isolated synthetic DB only.
Requires original source ZIP; never opens a real user's database.
"""
import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import sqlite3
import subprocess
import sys
import tempfile
import zipfile

BASE_SHA='8476a9111d3d7b222c50eaf9edafcdcb800dad407d836b55d6b49ee828bf0908'
PREFIX='Pusula_YKS_v10.0.0_PREMIUM/Kaynak Kodlar/backend/'
ROOT=Path(__file__).resolve().parents[1]
COMMON='''
import json, os
from pathlib import Path
from fastapi.testclient import TestClient
from server import db
from server.app import app,hasher
from server.insights import local_today
H={'X-Pusula-Request':'1'}
PW='SyntheticUpgrade!12345'
def call(client,method,path,payload=None,code=200):
    r=client.request(method,path,json=payload,headers=H)
    assert r.status_code==code,(r.status_code,r.text)
    return r.json()
'''
OLD=COMMON+'''
assert db.SCHEMA_VERSION==10015
db.init_db()
with db.connect(write=True) as c:
    c.execute('INSERT INTO users(id,email,password_hash,role,name,active,created_at) VALUES(?,?,?,?,?,1,?)',('coach','upgrade-coach@example.test',hasher.hash(PW),'coach','Synthetic coach',db.now()))
with TestClient(app) as coach, TestClient(app) as student:
    assert coach.get('/api/health').json()['version']=='10.0.0'
    call(coach,'POST','/api/auth/login',{'email':'upgrade-coach@example.test','password':PW})
    s=call(coach,'POST','/api/coach/students',{'name':'Synthetic student','email':'upgrade-student@example.test','profileTheme':'burgundy'},201)
    call(student,'POST','/api/auth/activate',{'email':'upgrade-student@example.test','invitation':s['invitation'],'password':PW})
    call(student,'POST','/api/auth/login',{'email':'upgrade-student@example.test','password':PW})
    base={'studentId':s['id'],'date':str(local_today()),'subject':'Matematik','title':'Original task','minutes':30,'clientRequestId':'upgrade_old_unscheduled_01'}
    scheduled={**base,'title':'Scheduled original','clientRequestId':'upgrade_old_scheduled_02','startMinute':600}
    records=[]
    for p in (base,scheduled):
        r=call(coach,'POST','/api/v1/tasks',p,201)
        assert call(coach,'POST','/api/v1/tasks',p,201)==r
        records.append({'payload':p,'response':r})
    tid=records[0]['response']['id']
    call(student,'PUT','/api/v1/tasks/'+tid+'/work',{'date':base['date'],'actualMinutes':30,'correct':8,'wrong':2,'blank':0,'expectedTaskVersion':0,'clientRequestId':'upgrade_old_work_03'})
    call(coach,'POST','/api/v1/tasks/'+tid+'/review',{'decision':'approved','expectedTaskVersion':1})
    Path(os.environ['PUSULA_UPGRADE_FIXTURE']).write_text(json.dumps(records),encoding='utf-8')
'''
NEW=COMMON+'''
assert db.SCHEMA_VERSION==10015
db.init_db()
'''
REPLAY=COMMON+'''
with TestClient(app) as coach:
    assert coach.get('/api/health').json()['version']=='10.0.1'
    call(coach,'POST','/api/auth/login',{'email':'upgrade-coach@example.test','password':PW})
    records=json.loads(Path(os.environ['PUSULA_UPGRADE_FIXTURE']).read_text(encoding='utf-8'))
    for row in records:
        p=row['payload'];assert call(coach,'POST','/api/v1/tasks',p,201)==row['response']
        call(coach,'POST','/api/v1/tasks',{**p,'title':'Conflicting task'},409)
        call(coach,'POST','/api/v1/tasks',{**p,'startMinute':601},409)
    snap=call(coach,'GET','/api/v1/snapshot');assert len(snap['tasks'])==2 and len(snap['studySessions'])==1
    assert sum(x['reviewStatus']=='approved' for x in snap['tasks'])==1
    with db.connect() as c:
        assert c.execute('SELECT COUNT(*) FROM operation_receipts').fetchone()[0]==3
        assert c.execute('SELECT COUNT(*) FROM schedule_blocks').fetchone()[0]==1
        assert c.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
        assert c.execute('PRAGMA foreign_key_check').fetchall()==[]
'''


def snapshot(path):
    with closing(sqlite3.connect(path)) as c:
        assert c.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
        assert c.execute('PRAGMA foreign_key_check').fetchall()==[]
        assert c.execute('PRAGMA user_version').fetchone()[0]==10015
        names=[x[0] for x in c.execute("SELECT name FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        return {n:sorted(c.execute('SELECT * FROM "'+n.replace('"','""')+'"').fetchall(),key=repr) for n in names}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('original_zip',type=Path);a=p.parse_args()
    if hashlib.sha256(a.original_zip.read_bytes()).hexdigest()!=BASE_SHA:raise SystemExit('Original v10.0.0 exact SHA-256 mismatch')
    with tempfile.TemporaryDirectory(prefix='pusula-upgrade-') as tmp:
        base=Path(tmp);old=base/'old';old.mkdir();live=base/'old.sqlite';copy=base/'copy.sqlite';fixture=base/'records.json'
        with zipfile.ZipFile(a.original_zip) as z:
            assert z.testzip() is None
            for entry in z.infolist():
                if entry.is_dir() or not entry.filename.startswith(PREFIX):continue
                relative=PurePosixPath(entry.filename[len(PREFIX):])
                if relative.is_absolute() or '..' in relative.parts:raise ValueError('Unsafe ZIP entry')
                out=old.joinpath(*relative.parts);out.parent.mkdir(parents=True,exist_ok=True);out.write_bytes(z.read(entry))
        def run(code,cwd,path):
            env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1','PUSULA_DB_PATH':str(path),'PUSULA_UPGRADE_FIXTURE':str(fixture),'PUSULA_ENV':'development','PUSULA_COOKIE_SECURE':'0'}
            subprocess.run([sys.executable,'-c',code],cwd=cwd,env=env,check=True)
        run(OLD,old,live);before=snapshot(live)
        with closing(sqlite3.connect(live)) as src,closing(sqlite3.connect(copy)) as dest:src.backup(dest)
        assert snapshot(copy)==before
        run(NEW,ROOT,copy);after=snapshot(copy)
        assert before==after, [n for n in before if before[n]!=after.get(n)]
        run(NEW,ROOT,copy);assert snapshot(copy)==after
        run(REPLAY,ROOT,copy);assert snapshot(live)==before
        print(json.dumps({'status':'PASS','source_sha256':BASE_SHA,'schema':10015,'tables_preserved':len(before),'rows_preserved':sum(map(len,before.values())),'replayed_old_receipts':2,'conflicts_rejected':4,'original_unchanged':True,'sqlite_integrity':'ok','foreign_key_errors':0}))

if __name__=='__main__':main()
