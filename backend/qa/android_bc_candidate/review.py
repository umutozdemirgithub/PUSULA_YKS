"""Fail-closed isolated Bouncy Castle candidate, anchored to the real RC27 evidence."""
import json
import pathlib
import sys
from qa.android_maven_candidate import review as jdom
from qa.android_netty_candidate import review as netty

HERE = pathlib.Path(__file__).resolve().parent
OLD, NEW = '1.79', '1.87'
MODULES = {'bcpkix-jdk18on','bcprov-jdk18on','bcutil-jdk18on'}
SCOPES = jdom.SCOPES
need = jdom.need


def compare(ref, before, after):
    need(ref['gradle'] == before['gradle'] == after['gradle'] == '9.3.1', 'Gradle drift')
    r,b,c = map(jdom.graph_rows,(ref,before,after))
    need(r == b, 'RC27 baseline graph drift')
    need(set(b) == set(c), 'Scope drift')
    for scope,(rows,projects) in b.items():
        bc = {x for x in rows if x[0].startswith('org.bouncycastle:')}
        expected = {('org.bouncycastle:'+n, OLD) for n in MODULES} if scope in SCOPES else set()
        need(bc == expected, 'Unexpected Bouncy Castle baseline scope/version: '+scope)
        dest = (rows-bc)|{(n,NEW) for n,v in bc}
        need(c[scope] == (dest,projects), 'Unapproved dependency delta: '+scope)


def artifacts(graph, version):
    hashes = {}
    for g in graph['graphs']:
        scope = g['scope']; jars = g['bc_artifacts']
        if scope not in SCOPES:
            need(not jars,'Unexpected Bouncy Castle JAR scope'); continue
        need(len(jars)==len(MODULES) and {a['artifact'] for a in jars}==MODULES,'Missing/duplicate Bouncy Castle JAR')
        for a in jars:
            n=a['artifact']; digest=a['sha256']
            need(a['version']==version and a['filename']==f'{n}-{version}.jar' and jdom.HEX.fullmatch(digest),'Invalid Bouncy Castle JAR evidence')
            need(n not in hashes or hashes[n]==digest,'Bouncy Castle JAR hash disagreement'); hashes[n]=digest
    need(set(hashes)==MODULES,'Incomplete Bouncy Castle JAR coverage')
    return hashes


def verify_hits(ref, before, after):
    b,c = jdom.hit_set(before),jdom.hit_set(after)
    expected={tuple(x) for x in ref['hits']}
    need(len(expected)==len(ref['hits'])==12 and b==expected,'RC27 baseline advisory drift')
    target={x for x in b if x[0].startswith('org.bouncycastle:')}
    need(len(target)==6,'Unexpected Bouncy Castle baseline finding count')
    need(not any(x[0].startswith('org.bouncycastle:') for x in c),'Residual Bouncy Castle advisory')
    need(not c-b,'New advisory detected')
    need(b-c==target,'Unexpected non-Bouncy Castle advisory removal')
    return b,c,target


def preserve_previous(ref, graph, scan):
    evidence=jdom.origins(graph,scan,jdom.NEW)
    need(evidence['jdom_sha256']==ref['jdom_sha256'],'JDOM regression')
    need(netty.artifacts(graph,netty.NEW)==ref['netty_sha256'],'Netty JAR regression')
    return evidence


def verify(out):
    ref=json.loads((HERE/'rc27-reference.json').read_bytes()); graphs=[]; scans=[]; ev=[]
    for name, version in [('baseline',OLD),('candidate',NEW)]:
        folder=out/name; graph=json.loads((folder/'gradle-graph.json').read_bytes()); scan=jdom.load_scan(folder,graph)
        apk=(folder/'apk.sha256').read_text().split();need(len(apk)==2 and jdom.HEX.fullmatch(apk[0]) and apk[1]=='build/app/outputs/flutter-apk/app-debug.apk','Invalid APK hash evidence')
        evidence=preserve_previous(ref,graph,scan)
        ev.append({**evidence,'netty_sha256':ref['netty_sha256'],'bc_sha256':artifacts(graph,version),'apk_sha256':apk[0]});graphs.append(graph);scans.append(scan)
    compare(ref,*graphs);b,c,target=verify_hits(ref,*scans)
    need(all(ev[0]['bc_sha256'][n]!=ev[1]['bc_sha256'][n] for n in MODULES),'Bouncy Castle JAR did not change')
    return {'status':'ISOLATED_BC_CANDIDATE_EVIDENCE_ONLY','baseline_matches':len(b),'candidate_matches':len(c),'removed':[list(x) for x in sorted(target)],'new_matches':0,'baseline':ev[0],'candidate':ev[1],'production_acceptance':False,'candidate_promoted':False,'scope':'RC27 observed debug and project buildscript classpaths; not included builds or release closure'}


if __name__=='__main__':
    out=pathlib.Path(sys.argv[1]);result=verify(out);(out/'candidate-review.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8');print(result['status'])
