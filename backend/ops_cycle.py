"""Operator backup and verified restore drill; no plaintext backup on disk."""
import argparse,hashlib,hmac,json,os,sqlite3,tempfile,time
from pathlib import Path
from datetime import datetime,timezone
from server import db
from server.secure_backup import scheduled,cipher
from manage import check_copy

def file_digest(path):
    with Path(path).open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()

def cycle(directory):
    directory=Path(directory).resolve()
    if not db.DB_PATH.is_file(): raise RuntimeError('Canlı veritabanı bulunamadı; boş veritabanı oluşturulmadı.')
    directory.mkdir(parents=True,exist_ok=True)
    started=time.monotonic()
    src=sqlite3.connect(db.DB_PATH.resolve().as_uri()+'?mode=ro',uri=True)
    try: path=scheduled(src,directory,check_copy)
    finally: src.close()
    restored=sqlite3.connect(':memory:')
    try:
        restored.deserialize(cipher().decrypt(path.read_bytes()))
        check_copy(restored)
    finally: restored.close()
    result={'status':'ok','verified_at':datetime.now(timezone.utc).isoformat(),'backup':path.name,'bytes':path.stat().st_size,'sha256':file_digest(path),'elapsed_seconds':round(time.monotonic()-started,3)}
    fd,tmp=tempfile.mkstemp(prefix='.status-',dir=directory)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as f:
            json.dump(result,f);f.flush();os.fsync(f.fileno())
        os.replace(tmp,directory/'latest_verified.json')
    finally: Path(tmp).unlink(missing_ok=True)
    return result

def check_fresh(directory,max_hours):
    directory=Path(directory)
    status=json.loads((directory/'latest_verified.json').read_text(encoding='utf-8'))
    age=(datetime.now(timezone.utc)-datetime.fromisoformat(status['verified_at'])).total_seconds()/3600
    name=status['backup']
    if Path(name).name!=name or not (directory/name).is_file() or (directory/name).stat().st_size!=status['bytes'] or not 0<=age<=max_hours:raise RuntimeError('Son doğrulanmış yedek yok veya süresi geçmiş.')
    if not isinstance(status.get('sha256'),str) or not hmac.compare_digest(file_digest(directory/name),status['sha256']):raise RuntimeError('Yedek bütünlük özeti uyuşmuyor; yeni doğrulanmış yedek gerekli.')
    return {'status':'ok','age_hours':round(age,3)}

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('action',choices=['backup','check']);p.add_argument('--directory',type=Path,required=True);p.add_argument('--max-hours',type=float,default=26);a=p.parse_args()
    print(json.dumps(cycle(a.directory) if a.action=='backup' else check_fresh(a.directory,a.max_hours)))
