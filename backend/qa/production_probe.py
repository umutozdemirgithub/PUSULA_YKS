"""Read-only acceptance probe for an operator-provided HTTPS deployment.
No credentials, student records, load generation or TLS bypass.
"""
import argparse, json, ssl, urllib.request, urllib.error, urllib.parse
from pathlib import Path
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

def main():
    p=argparse.ArgumentParser();p.add_argument('origin');p.add_argument('--report',type=Path,default=Path('production_probe.json'));a=p.parse_args()
    u=urllib.parse.urlsplit(a.origin)
    if u.scheme!='https' or not u.hostname or u.username or u.password or u.path not in ('','/') or u.query or u.fragment: p.error('Provide exact HTTPS origin, without path or credentials')
    base=f'https://{u.netloc}'; checks=[]
    opener=urllib.request.build_opener(NoRedirect(),urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    def check(name,fn):
        try:fn();checks.append({'check':name,'status':'PASS'})
        except Exception as e:checks.append({'check':name,'status':'FAIL','reason':str(e)})
    def response(path,expected=200,scheme='https'):
        url=f'{scheme}://{u.netloc}{path}'
        try:r=opener.open(url,timeout=10)
        except urllib.error.HTTPError as e:r=e
        with r:
            assert r.status==expected,(path,r.status,expected)
            return r.headers,r.read(1024*1024)
    def health():
        h,b=response('/api/health');assert json.loads(b)=={'status':'ok','version':'10.0.1'};assert 'max-age=' in h.get('Strict-Transport-Security','');assert h.get('Cache-Control')=='no-store'
    def readiness():
        h,b=response('/api/ready');assert json.loads(b)=={'status':'ready','version':'10.0.1'}
    def auth():
        h,_=response('/api/v1/snapshot',401);assert h.get('Cache-Control')=='no-store'
    def headers():
        h,_=response('/');assert h.get('X-Frame-Options')=='DENY' and h.get('X-Content-Type-Options')=='nosniff';assert "frame-ancestors 'none'" in h.get('Content-Security-Policy','')
    def redirect():
        # Public 80 may be disabled entirely by policy; this specific check expects HTTPS redirect.
        req=urllib.request.Request(f'http://{u.hostname}/');
        try:r=opener.open(req,timeout=10)
        except urllib.error.HTTPError as e:r=e
        with r:
            assert r.status in (301,302,307,308);assert urllib.parse.urlsplit(r.headers.get('Location','')).scheme=='https';assert urllib.parse.urlsplit(r.headers['Location']).hostname==u.hostname
    for n,f in [('Trusted TLS and version',health),('Database readiness',readiness),('Anonymous snapshot denied',auth),('Security headers',headers),('HTTP redirect',redirect)]:check(n,f)
    a.report.write_text(json.dumps({'origin':base,'checks':checks,'scope':'read-only; not penetration, load or device acceptance'},indent=2),encoding='utf-8');print(json.dumps(checks,indent=2));return int(any(c['status']=='FAIL' for c in checks))
if __name__=='__main__':raise SystemExit(main())
