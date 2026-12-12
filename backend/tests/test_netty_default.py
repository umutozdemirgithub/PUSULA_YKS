"""Synthetic negative tests plus pinned real RC26 reference; actual Gradle CI required."""
import copy
import json
import pytest
from qa.native_audit import review_netty_default as r
from qa.native_audit import maven_osv as osv
from qa.android_netty_candidate import review as n
from qa.android_maven_candidate import review as j

PIN=json.loads((r.HERE/'rc26_netty_reference.json').read_bytes())
REF=json.loads((n.HERE/'rc25-reference.json').read_bytes())


def fixture(out,case):
    graph=copy.deepcopy(REF)
    for g in graph['graphs']:
        g.update(root='root',edges=[],jdom_artifacts=[],netty_artifacts=[])
        for m in g['modules']:
            name=m['group']+':'+m['artifact']
            if m['group']=='io.netty':
                m['version']=n.NEW
                g['netty_artifacts'].append({'artifact':m['artifact'],'version':n.NEW,'filename':f"{m['artifact']}-{n.NEW}.jar",'sha256':PIN['netty_sha256'][m['artifact']]})
            g['edges'].append({'from':'root','to':name+':'+m['version'],'requested':name,'constraint':False})
        if g['scope'] in j.SCOPES:
            g['jdom_artifacts']=[{'version':j.NEW,'filename':f'jdom2-{j.NEW}.jar','sha256':PIN['jdom_sha256']}]
    target=next(g for g in graph['graphs'] if g['scope'] in j.SCOPES)
    if case=='wrong-jar':target['netty_artifacts'][0]['sha256']='1'*64
    if case=='missing-jar':target['netty_artifacts'].pop()
    if case=='duplicate-jar':target['netty_artifacts'].append(copy.deepcopy(target['netty_artifacts'][0]))
    if case=='old-version':next(m for m in target['modules'] if m['group']=='io.netty')['version']=n.OLD
    if case=='jdom-regression':target['jdom_artifacts'][0]['sha256']='2'*64
    if case=='scope-drift':graph['graphs'].pop()
    if case=='extra-module':target['modules'].append(dict(group='other',artifact='extra',version='1'))
    if case=='app-drift':graph['graphs'][0]['modules'][0]['version']='0.0.1'
    hits={tuple(x) for x in PIN['approved_observed_hits']}
    if case=='removed-other':hits.remove(sorted(hits)[0])
    if case=='netty-finding':hits.add(('io.netty:netty-codec',n.NEW,'NEW-NETTY'))
    if case=='jdom-finding':hits.add((j.TARGET,j.NEW,'NEW-JDOM'))
    items=osv.inventory(graph);raw=[]
    if case=='new-finding':hits.add((items[0]['name'],items[0]['version'],'NEW-ADVISORY'))
    def call(q):
        return {'results':[{'vulns':[{'id':a,'modified':'2026-12-12T00:00:00Z'} for name,v,a in sorted(hits) if name==x['package']['name'] and v==x['version']]} for x in q]}
    results=osv.scan(items,call,raw.append)
    (out/'gradle-graph.json').write_bytes(osv.encoded(graph))
    report={'graph_sha256':osv.sha((out/'gradle-graph.json').read_bytes()),'query_count':len(items),'completed_count':len(items),'production_acceptance':False,'results':results}
    if case=='incomplete':report['completed_count']-=1
    if case=='wrong-query':raw[0]['request']['queries'][0]['version']='fake'
    if case=='wrong-graph-hash':report['graph_sha256']='0'*64
    (out/'maven-osv.json').write_bytes(osv.encoded(report));(out/'maven-osv-raw.json').write_bytes(osv.encoded(raw))
    (out/'apk.sha256').write_text(('bad' if case=='bad-apk' else 'a'*64)+'  build/app/outputs/flutter-apk/app-debug.apk\n')


@pytest.mark.parametrize('case',['exact','removed-other','wrong-jar','missing-jar','duplicate-jar','old-version','jdom-regression','scope-drift','extra-module','app-drift','netty-finding','jdom-finding','new-finding','incomplete','wrong-query','wrong-graph-hash','bad-apk'])
def test_default_evidence(tmp_path,case):
    fixture(tmp_path,case)
    if case in ('exact','removed-other'):
        v=r.verify(tmp_path);assert v['status']=='DEFAULT_JDOM_NETTY_TARGETS_VERIFIED' and v['production_acceptance'] is False
        assert v['current_matches']==(12 if case=='exact' else 11)
    else:
        with pytest.raises(ValueError):r.verify(tmp_path)


def test_exact_reference():
    assert PIN['rc26_artifact_sha256']=='89b630badd93815442c864ab649c20f8405c19e0674f1b8dabd1a37ae7210523'
    assert set(PIN['netty_sha256'])==n.MODULES and all(j.HEX.fullmatch(h) for h in PIN['netty_sha256'].values())
    assert len({tuple(x) for x in PIN['approved_observed_hits']})==12
    assert not any(x[0].startswith('io.netty:') or x[0]==j.TARGET for x in PIN['approved_observed_hits'])


def test_scoped_default_build_and_ci():
    root=r.HERE.parents[2];build=(root/'mobile/android/build.gradle.kts').read_text();w=(root/'.github/workflows/native-security.yml').read_text().split('  android-native:')[1].split('  ios-native-inventory:')[0]
    assert all('"'+m+'"' in build for m in n.MODULES)
    assert 'if (path in pusulaJdomBuildscriptProjects)' in build
    assert 'requested.group == "io.netty" && requested.name in pusulaNettyModules' in build
    assert 'useVersion("4.1.142.Final")' in build and 'useVersion("2.0.6.1")' in build
    assert build.index('resolutionStrategy.eachDependency')<build.index('project.evaluationDependsOn(":app")')
    assert 'PUSULA_NETTY_CANDIDATE' not in build
    assert 'test ! -e "$GRADLE_USER_HOME/init.d/pusula-netty.init.gradle"' in w
    assert 'pusula-rc27-default-gradle' in w and 'flutter build apk --debug --no-pub' in w
    assert 'pusulaNettyCandidateInventory' in w and 'qa.native_audit.review_netty_default' in w
