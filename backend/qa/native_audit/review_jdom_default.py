"""Fail closed on drift from RC24's independently reviewed JDOM candidate."""
import json
import pathlib
import sys
from qa.android_maven_candidate import review as candidate

HERE = pathlib.Path(__file__).resolve().parent
need = candidate.need


def verify(out):
    pin = json.loads((HERE/'rc24_jdom_reference.json').read_bytes())
    baseline = json.loads((candidate.HERE/'rc23-graph.json').read_bytes())
    graph = json.loads((out/'gradle-graph.json').read_bytes())
    candidate.compare(baseline, baseline, graph)
    scan = candidate.load_scan(out, graph)
    evidence = candidate.origins(graph, scan, candidate.NEW)
    need(evidence['jdom_sha256'] == pin['jdom_sha256'], 'JDOM JAR differs from RC24')
    hits = candidate.hit_set(scan)
    observed = {tuple(row) for row in pin['approved_observed_hits']}
    need(len(observed) == len(pin['approved_observed_hits']) == 50, 'Reference advisory count mismatch')
    need(not any(n == candidate.TARGET for n,v,a in hits), 'JDOM advisory remains')
    need(not hits-observed, 'New advisory relative to RC24; review required')
    apk = (out/'apk.sha256').read_text().split()
    need(len(apk)==2 and candidate.HEX.fullmatch(apk[0]) and apk[1]=='build/app/outputs/flutter-apk/app-debug.apk', 'Invalid APK hash evidence')
    return {'status':'DEFAULT_JDOM_TARGET_VERIFIED','reference':pin,'current_matches':len(hits),'removed_since_rc24':[list(row) for row in sorted(observed-hits)],'new_matches':0,'query_count':scan['query_count'],'apk_sha256':apk[0],**evidence,'production_acceptance':False,'scope':'Observed debug and project buildscript classpaths only; not included builds or release closure'}


if __name__ == '__main__':
    out = pathlib.Path(sys.argv[1]); result=verify(out)
    (out/'jdom-default-review.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(result['status'])
