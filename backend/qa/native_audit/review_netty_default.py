"""RC27: verify the normal Gradle build against independently reviewed RC26 evidence."""
import json
import pathlib
import sys
from qa.android_netty_candidate import review as netty
from qa.android_maven_candidate import review as jdom

HERE = pathlib.Path(__file__).resolve().parent
need = netty.need


def verify(out):
    pin = json.loads((HERE/'rc26_netty_reference.json').read_bytes())
    ref = json.loads((netty.HERE/'rc25-reference.json').read_bytes())
    jpin = json.loads((HERE/'rc24_jdom_reference.json').read_bytes())
    graph = json.loads((out/'gradle-graph.json').read_bytes())
    netty.compare(ref, ref, graph)
    report = jdom.load_scan(out, graph)
    ev = jdom.origins(graph, report, jdom.NEW)
    need(ev['jdom_sha256'] == pin['jdom_sha256'] == jpin['jdom_sha256'] == ref['jdom_sha256'], 'JDOM JAR regression')
    hashes = netty.artifacts(graph, netty.NEW)
    need(hashes == pin['netty_sha256'], 'Netty JAR differs from RC26')
    hits = jdom.hit_set(report)
    observed = {tuple(row) for row in pin['approved_observed_hits']}
    need(len(observed) == len(pin['approved_observed_hits']) == 12, 'Reference advisory count mismatch')
    need(not any(n == jdom.TARGET or n.startswith('io.netty:') for n,v,a in hits), 'JDOM or Netty advisory remains')
    need(not hits-observed, 'New advisory relative to RC26; review required')
    apk = (out/'apk.sha256').read_text().split()
    need(len(apk)==2 and jdom.HEX.fullmatch(apk[0]) and apk[1]=='build/app/outputs/flutter-apk/app-debug.apk', 'Invalid APK hash evidence')
    return {'status':'DEFAULT_JDOM_NETTY_TARGETS_VERIFIED','reference':pin,'current_matches':len(hits),'removed_since_rc26':[list(row) for row in sorted(observed-hits)],'new_matches':0,'query_count':report['query_count'],'apk_sha256':apk[0],**ev,'netty_sha256':hashes,'production_acceptance':False,'scope':'Observed debug and project buildscript classpaths only; not included builds or release closure'}


if __name__ == '__main__':
    out=pathlib.Path(sys.argv[1]); result=verify(out)
    (out/'netty-default-review.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(result['status'])
