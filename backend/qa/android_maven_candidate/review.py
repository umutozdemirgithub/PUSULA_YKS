"""Compare a real isolated Android candidate against exact RC23 observed scopes."""
import collections
import json
import pathlib
import re
import sys
from qa.native_audit import maven_osv

HERE = pathlib.Path(__file__).resolve().parent
TARGET = 'org.jdom:jdom2'
OLD = '2.0.6'
NEW = '2.0.6.1'
ADVISORY = 'GHSA-2363-cqg2-863c'
SCOPES = {':' + p + ':buildscript:classpath' for p in ('flutter_plugin_android_lifecycle', 'image_picker_android', 'sqflite_android')}
HEX = re.compile(r'[0-9a-f]{64}\Z')
need = maven_osv.require


def graph_rows(graph):
    maven_osv.inventory(graph)
    result = {}
    for g in graph['graphs']:
        rows = [(m['group'] + ':' + m['artifact'], m['version']) for m in g['modules']]
        need(len(rows) == len(set(rows)), 'Duplicate module row')
        projects = g['nonMavenComponents']
        need(len(projects) == len(set(projects)), 'Duplicate non-Maven component')
        result[g['scope']] = (set(rows), set(projects))
    return result


def compare(pinned, baseline, candidate):
    need(pinned['gradle'] == baseline['gradle'] == candidate['gradle'] == '9.3.1', 'Gradle drift')
    p, b, c = map(graph_rows, (pinned, baseline, candidate))
    need(p == b, 'Baseline graph changed since RC23')
    need(set(b) == set(c), 'Scope drift')
    need({s for s,(r,_) in b.items() if (TARGET, OLD) in r} == SCOPES, 'Baseline JDOM scope mismatch')
    for scope,(rows,projects) in b.items():
        expected = rows - {(TARGET, OLD)} | {(TARGET, NEW)} if scope in SCOPES else rows
        need(c[scope] == (expected,projects), 'Unapproved dependency delta: ' + scope)


def load_scan(folder, graph):
    report = json.loads((folder/'maven-osv.json').read_bytes())
    items = maven_osv.inventory(graph)
    need(report['graph_sha256'] == maven_osv.sha((folder/'gradle-graph.json').read_bytes()), 'Graph hash mismatch')
    need(report['query_count'] == report['completed_count'] == len(items), 'Incomplete query coverage')
    need(report['production_acceptance'] is False, 'Invalid scope declaration')
    raw = iter(json.loads((folder/'maven-osv-raw.json').read_bytes()))
    current = [None]
    def call(queries):
        current[0] = next(raw)
        need(current[0]['request'] == {'queries':queries}, 'Raw OSV request mismatch')
        return current[0]['response']
    def record(event):
        need(event == current[0], 'Raw OSV index/response mismatch')
    replay = maven_osv.scan(items,call,record)
    need(next(raw,None) is None and replay == report['results'], 'Raw OSV result mismatch')
    return report


def hit_set(report):
    return {(r['name'],r['version'],a['id']) for r in report['results'] for a in r['advisories']}


def verify_hits(baseline,candidate):
    before, after = hit_set(baseline), hit_set(candidate)
    target = (TARGET, OLD, ADVISORY)
    need(target in before, 'Baseline target advisory missing')
    need(before-after == {target}, 'Unexpected removed advisory')
    need(not after-before, 'New advisory detected')
    need(not any(n == TARGET for n,v,a in after), 'Candidate JDOM findings remain')
    return before, after


def origins(graph, report, version):
    affected = {(r['name'],r['version']):r['profiles'] for r in report['results'] if r['advisories']}
    paths=[]; hashes=set(); observed=set()
    for g in graph['graphs']:
        scope=g['scope']; edges=g['edges']; root=g['root']; need(isinstance(root,str) and bool(root), 'Missing graph root')
        adjacency=collections.defaultdict(set)
        for edge in edges:
            need(all(isinstance(edge[k],str) and edge[k] for k in ('from','to','requested')) and isinstance(edge['constraint'],bool), 'Invalid graph edge')
            if not edge['constraint']: adjacency[edge['from']].add(edge['to'])
        chain={root:[root]}; queue=collections.deque([root])
        while queue:
            node=queue.popleft()
            for child in sorted(adjacency[node]):
                if child not in chain: chain[child]=chain[node]+[child]; queue.append(child)
        for (name,v),profiles in affected.items():
            if scope in profiles:
                key=f'{name}:{v}'; need(key in chain, 'No dependency path: '+scope+' '+key)
                paths.append({'scope':scope,'package':name,'version':v,'path':chain[key]})
        jars=g['jdom_artifacts']
        if scope in SCOPES:
            need(len(jars)==1, 'Missing/ambiguous JDOM jar in '+scope)
            jar=jars[0]; need(jar['version']==version and jar['filename']==f'jdom2-{version}.jar' and HEX.fullmatch(jar['sha256']), 'Invalid JDOM artifact')
            need(f'{TARGET}:{version}' in chain, 'No JDOM dependency path')
            hashes.add(jar['sha256']); observed.add(scope)
        else: need(not jars, 'Unexpected JDOM artifact scope')
    need(observed==SCOPES and len(hashes)==1, 'JDOM artifact scope/hash disagreement')
    return {'paths':paths,'jdom_sha256':next(iter(hashes))}


def verify(out):
    pinned=json.loads((HERE/'rc23-graph.json').read_bytes()); graphs=[]; reports=[]; ev=[]
    for name,version in [('baseline',OLD),('candidate',NEW)]:
        folder=out/name; graph=json.loads((folder/'gradle-graph.json').read_bytes()); report=load_scan(folder,graph)
        apk=(folder/'apk.sha256').read_text().split(); need(len(apk)==2 and HEX.fullmatch(apk[0]) and apk[1]=='build/app/outputs/flutter-apk/app-debug.apk', 'Invalid APK hash evidence')
        graphs.append(graph); reports.append(report); ev.append({**origins(graph,report,version),'apk_sha256':apk[0]})
    compare(pinned,*graphs); before,after=verify_hits(*reports); need(ev[0]['jdom_sha256']!=ev[1]['jdom_sha256'], 'JDOM artifact did not change')
    return {'status':'ISOLATED_CANDIDATE_EVIDENCE_ONLY','baseline_matches':len(before),'candidate_matches':len(after),'removed':[list(x) for x in sorted(before-after)],'new_matches':0,'baseline':ev[0],'candidate':ev[1],'production_acceptance':False,'candidate_promoted':False,'scope':'RC23 observed debug app and project buildscript classpaths; included builds and release closure not audited'}


if __name__=='__main__':
    out=pathlib.Path(sys.argv[1]); result=verify(out); (out/'candidate-review.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8'); print(result['status'])
