#!/usr/bin/env python3
"""Exact resolved Maven graph OSV evidence; findings are not auto-accepted."""
import argparse, datetime, hashlib, json, pathlib, sys, urllib.request, urllib.error, time
URL='https://api.osv.dev/v1/querybatch'
def sha(b):return hashlib.sha256(b).hexdigest()
def encoded(x):return (json.dumps(x,indent=2,ensure_ascii=False,sort_keys=True)+'\n').encode('utf-8')
def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def require(ok,msg):
    if not ok:raise ValueError(msg)
def request(queries):
    data=encoded({'queries':queries}); req=urllib.request.Request(URL,data=data,headers={'Content-Type':'application/json','Accept':'application/json','User-Agent':'Pusula-RC08-lock-audit/1'},method='POST')
    for i in range(3):
        try:
            with urllib.request.urlopen(req,timeout=35) as r:
                require(r.status==200,'OSV non-200 HTTP status'); raw=r.read(32*1024*1024+1); require(len(raw)<=32*1024*1024,'OSV response too large'); return json.loads(raw)
        except urllib.error.HTTPError as e:
            if e.code not in (429,500,502,503,504) or i==2:raise
        except (urllib.error.URLError,TimeoutError):
            if i==2:raise
        time.sleep(2**(i+1))
def scan(items,call,record):
    hits=[{} for _ in items]; completed=set(); seen=set()
    for start in range(0,len(items),25):
        pending=[(i,{'package':{'ecosystem':q['ecosystem'],'name':q['name']},'version':q['version']}) for i,q in enumerate(items[start:start+25],start)]
        for _ in range(100):
            if not pending:break
            response=call([q for _,q in pending]);record({'indices':[i for i,_ in pending],'request':{'queries':[q for _,q in pending]},'response':response})
            require(isinstance(response,dict) and 'error' not in response and isinstance(response.get('results'),list) and len(response['results'])==len(pending),'Incomplete or malformed OSV response')
            next_pending=[]
            for (i,q),r in zip(pending,response['results']):
                require(isinstance(r,dict) and not (set(r)-{'vulns','next_page_token'}),'Unexpected OSV result fields')
                vs=r.get('vulns',[]);require(isinstance(vs,list),'Invalid vulnerability list')
                for v in vs:
                    require(isinstance(v,dict) and isinstance(v.get('id'),str) and bool(v['id']) and isinstance(v.get('modified'),str),'Invalid advisory identifier')
                    hits[i][v['id']]=v
                if 'next_page_token' in r:
                    t=r['next_page_token'];require(isinstance(t,str) and bool(t) and (i,t) not in seen,'Invalid or repeated pagination token');seen.add((i,t));next_pending.append((i,{**q,'page_token':t}))
                else:completed.add(i)
            pending=next_pending
        require(not pending,'OSV pagination limit exceeded')
    require(len(completed)==len(items),'Not every package/version was queried')
    return [{**q,'advisories':list(h.values())} for q,h in zip(items,hits)]
def selftest():
    q=[{'ecosystem':'PyPI','name':'demo','version':'1','profiles':['test']}]; rec=lambda x:None
    require(scan(q,lambda x:{'results':[{}]},rec)[0]['advisories']==[],'empty result failure')
    v={'id':'TEST-1','modified':'2026-01-01T00:00:00Z'}
    require(scan(q,lambda x:{'results':[{'vulns':[v]}]},rec)[0]['advisories']==[v],'hit lost')
    def paged(x):return {'results':[{'vulns':[v]}] if 'page_token' in x[0] else [{'next_page_token':'abc'}]}
    require(scan(q,paged,rec)[0]['advisories']==[v],'pagination failure')
    for bad in [None,{}, {'results':[]},{'results':[{'error':'fake'}]},{'results':[{'vulns':[{}]}]},{'results':[{'next_page_token':'loop'}]}]:
        try:scan(q,lambda x:bad,rec)
        except ValueError:pass
        else:raise AssertionError('malformed response accepted')
    print('SELFTEST: 9/9 PASS (synthetic; not security clearance)')

def inventory(graph):
    graphs=graph['graphs']; scopes=[g['scope'] for g in graphs]
    require(len(scopes)==len(set(scopes)), 'Duplicate configuration scope')
    for scope in (':app:debugRuntimeClasspath', ':app:debugCompileClasspath'):
        require(any(g['scope']==scope and g['modules'] for g in graphs), 'Missing or empty '+scope)
    items={}
    for g in graphs:
        for m in g['modules']:
            require(all(isinstance(m.get(k),str) and m[k].strip() for k in ('group','artifact','version')), 'Invalid Maven coordinate')
            require(not any(c in m['version'] for c in '+[](),*') and not m['version'].lower().startswith('latest.'), 'Non-exact version')
            k=(m['group']+':'+m['artifact'],m['version']);items.setdefault(k,[]).append(g['scope'])
    return [{'ecosystem':'Maven','name':k[0],'version':k[1],'profiles':sorted(set(v))} for k,v in sorted(items.items())]

def main():
    p=argparse.ArgumentParser();p.add_argument('--graph',type=pathlib.Path);p.add_argument('--out',type=pathlib.Path);p.add_argument('--self-test',action='store_true');a=p.parse_args()
    if a.self_test:
        selftest(); m={'group':'g','artifact':'a','version':'1.2'}; g={'graphs':[{'scope':s,'modules':[m]} for s in (':app:debugRuntimeClasspath',':app:debugCompileClasspath')]};require(len(inventory(g))==1,'Dedup failed')
        for bad in ({'graphs':[]},{'graphs':[g['graphs'][0],g['graphs'][0]]},{'graphs':[{'scope':x['scope'],'modules':[{**m,'version':'1.+'}]} for x in g['graphs']]}):
            try:inventory(bad)
            except ValueError:pass
            else:raise AssertionError('Bad inventory accepted')
        print('MAVEN INVENTORY: 4/4 synthetic PASS');return 0
    require(a.graph and a.out,'Graph and output required');a.out.mkdir(parents=True,exist_ok=True)
    raw=[];report={'started_utc':now(),'scope':'resolved Android debug runtime/compile plus observed project buildscript classpaths; not included-build or release closure','production_acceptance':False}
    try:
        items=inventory(json.loads(a.graph.read_text(encoding='utf-8')));report['graph_sha256']=sha(a.graph.read_bytes());report['query_count']=len(items)
        results=scan(items,request,raw.append);report.update(status='FINDINGS_REVIEW_REQUIRED' if any(x['advisories'] for x in results) else 'NO_KNOWN_OSV_MATCHES_IN_SCOPE',results=results,completed_count=len(results));code=0
    except Exception as e:
        report.update(status='BLOCKED_INCOMPLETE',error=type(e).__name__+': '+str(e));code=3
    report['finished_utc']=now();(a.out/'maven-osv.json').write_bytes(encoded(report));(a.out/'maven-osv-raw.json').write_bytes(encoded(raw));print(report['status']);return code
if __name__=='__main__':sys.exit(main())
