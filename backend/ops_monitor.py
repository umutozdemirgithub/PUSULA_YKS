"""Operator-run, read-only readiness and recovery monitor; no credentials or pupil data."""
import argparse,json,shutil,sys,time
from datetime import datetime,timezone
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import build_opener,HTTPRedirectHandler,Request
from ops_cycle import check_fresh

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None

def probe(base,backup,disk,min_free=512,max_hours=26,timeout=5):
    checks={}
    def record(name,fn):
        try: checks[name]={'ok':True,**fn()}
        except Exception as e: checks[name]={'ok':False,'error_type':type(e).__name__}
    def readiness():
        u=urlsplit(base)
        if u.scheme!='https' or not u.hostname or u.username or u.password or u.path not in ('','/') or u.query or u.fragment: raise ValueError('HTTPS origin required')
        start=time.monotonic()
        with build_opener(NoRedirect()).open(Request(base.rstrip('/')+'/api/ready',headers={'Accept':'application/json'}),timeout=timeout) as r:
            if r.status!=200 or json.loads(r.read(8192))!={'status':'ready','version':'10.0.1'}:raise RuntimeError('Readiness mismatch')
        return {'elapsed_ms':round((time.monotonic()-start)*1000,2)}
    def space():
        free=shutil.disk_usage(disk).free//(1024**2)
        if free<min_free:raise RuntimeError('Disk space below threshold')
        return {'free_mib':free}
    record('https_readiness',readiness);record('backup_integrity',lambda:check_fresh(backup,max_hours));record('disk',space)
    return {'at':datetime.now(timezone.utc).isoformat(),'ok':all(x['ok'] for x in checks.values()),'checks':checks}

def main():
    p=argparse.ArgumentParser();p.add_argument('--base',required=True);p.add_argument('--backup-directory',type=Path,required=True);p.add_argument('--disk',type=Path,required=True);p.add_argument('--min-free-mib',type=int,default=512);p.add_argument('--max-hours',type=float,default=26);a=p.parse_args()
    if a.min_free_mib<1 or a.max_hours<=0:p.error('Positive thresholds required')
    report=probe(a.base,a.backup_directory,a.disk,a.min_free_mib,a.max_hours);print(json.dumps(report,ensure_ascii=False));return 0 if report['ok'] else 2
if __name__=='__main__':sys.exit(main())
