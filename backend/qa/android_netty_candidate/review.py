"""Fail-closed isolated Netty candidate, anchored to the real RC25 evidence."""
import json
import pathlib
import sys
from qa.android_maven_candidate import review as jdom

HERE = pathlib.Path(__file__).resolve().parent
OLD, NEW = '4.1.110.Final', '4.1.142.Final'
MODULES = {'netty-buffer','netty-codec','netty-codec-http','netty-codec-http2','netty-codec-socks','netty-common','netty-handler','netty-handler-proxy','netty-resolver','netty-transport','netty-transport-native-unix-common'}
SCOPES = jdom.SCOPES
need = jdom.need


def compare(ref, before, after):
    need(ref['gradle'] == before['gradle'] == after['gradle'] == '9.3.1', 'Gradle drift')
    r,b,c = map(jdom.graph_rows,(ref,before,after))
    need(r == b, 'RC25 baseline graph drift')
    need(set(b) == set(c), 'Scope drift')
    for scope,(rows,projects) in b.items():
        netty = {x for x in rows if x[0].startswith('io.netty:')}
        expected = {('io.netty:'+n, OLD) for n in MODULES} if scope in SCOPES else set()
        need(netty == expected, 'Unexpected Netty baseline scope/version: '+scope)
        dest = (rows-netty)|{(n,NEW) for n,v in netty}
        need(c[scope] == (dest,projects), 'Unapproved dependency delta: '+scope)


def artifacts(graph, version):
    hashes = {}
    for g in graph['graphs']:
        scope = g['scope']; jars = g['netty_artifacts']
        if scope not in SCOPES:
            need(not jars,'Unexpected Netty JAR scope'); continue
        need(len(jars)==len(MODULES) and {a['artifact'] for a in jars}==MODULES,'Missing/duplicate Netty JAR')
        for a in jars:
            n=a['artifact']; digest=a['sha256']
            need(a['version']==version and a['filename']==f'{n}-{version}.jar' and jdom.HEX.fullmatch(digest),'Invalid Netty JAR evidence')
            need(n not in hashes or hashes[n]==digest,'Netty JAR hash disagreement'); hashes[n]=digest
    need(set(hashes)==MODULES,'Incomplete Netty JAR coverage')
    return hashes


def verify_hits(ref, before, after):
    b,c = jdom.hit_set(before),jdom.hit_set(after)
    expected={tuple(x) for x in ref['hits']}
    need(len(expected)==len(ref['hits'])==50 and b==expected,'RC25 baseline advisory drift')
    target={x for x in b if x[0].startswith('io.netty:')}
    need(len(target)==38,'Unexpected Netty baseline finding count')
    need(not any(x[0].startswith('io.netty:') for x in c),'Residual Netty advisory')
    need(not c-b,'New advisory detected')
    need(b-c==target,'Unexpected non-Netty advisory removal')
    return b,c,target


def verify(out):
    ref=json.loads((HERE/'rc25-reference.json').read_bytes()); graphs=[]; scans=[]; ev=[]
    for name, version in [('baseline',OLD),('candidate',NEW)]:
        folder=out/name; graph=json.loads((folder/'gradle-graph.json').read_bytes()); scan=jdom.load_scan(folder,graph)
        apk=(folder/'apk.sha256').read_text().split();need(len(apk)==2 and jdom.HEX.fullmatch(apk[0]) and apk[1]=='build/app/outputs/flutter-apk/app-debug.apk','Invalid APK hash evidence')
        evidence=jdom.origins(graph,scan,jdom.NEW);need(evidence['jdom_sha256']==ref['jdom_sha256'],'JDOM regression')
        ev.append({**evidence,'netty_sha256':artifacts(graph,version),'apk_sha256':apk[0]});graphs.append(graph);scans.append(scan)
    compare(ref,*graphs);b,c,target=verify_hits(ref,*scans)
    need(all(ev[0]['netty_sha256'][n]!=ev[1]['netty_sha256'][n] for n in MODULES),'Netty JAR did not change')
    return {'status':'ISOLATED_NETTY_CANDIDATE_EVIDENCE_ONLY','baseline_matches':len(b),'candidate_matches':len(c),'removed':[list(x) for x in sorted(target)],'new_matches':0,'baseline':ev[0],'candidate':ev[1],'production_acceptance':False,'candidate_promoted':False,'scope':'RC25 observed debug and project buildscript classpaths; not included builds or release closure'}


if __name__=='__main__':
    out=pathlib.Path(sys.argv[1]);result=verify(out);(out/'candidate-review.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8');print(result['status'])
