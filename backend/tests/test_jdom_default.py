"""Synthetic policy tests; real Gradle build is required on CI."""
import copy
import json
from pathlib import Path
import pytest
from qa.native_audit import review_jdom_default as r
from qa.android_maven_candidate import review as c
from qa.native_audit import maven_osv as osv

PIN=json.loads((r.HERE/'rc24_jdom_reference.json').read_bytes())
BASE=json.loads((c.HERE/'rc23-graph.json').read_bytes())


def fixture(out, case):
    graph=copy.deepcopy(BASE)
    for g in graph['graphs']:
        g.update(root='root',edges=[],jdom_artifacts=[])
        for m in g['modules']:
            name=m['group']+':'+m['artifact']
            if name==c.TARGET and case!='old-version': m['version']=c.NEW
            g['edges'].append({'from':'root','to':name+':'+m['version'],'requested':name,'constraint':False})
        if g['scope'] in c.SCOPES:
            version=c.OLD if case=='old-version' else c.NEW
            g['jdom_artifacts']=[{'version':version,'filename':f'jdom2-{version}.jar','sha256':PIN['jdom_sha256']}]
    target=next(g for g in graph['graphs'] if g['scope'] in c.SCOPES)
    if case=='wrong-jar': target['jdom_artifacts'][0]['sha256']='1'*64
    if case=='missing-jar': target['jdom_artifacts']=[]
    if case=='missing-path': target['edges']=[e for e in target['edges'] if not e['to'].startswith(c.TARGET+':')]
    if case=='extra-module': target['modules'].append(dict(group='other',artifact='extra',version='1'))
    if case=='app-drift': graph['graphs'][0]['modules'][0]['version']='0.0.1'
    raw=[];items=osv.inventory(graph);before={tuple(x) for x in PIN['approved_observed_hits']}
    if case=='removed-other': before.remove(sorted(before)[0])
    if case=='jdom-finding': before.add((c.TARGET,c.NEW,'NEW-JDOM'))
    if case=='new-finding': before.add((items[0]['name'],items[0]['version'],'NEW-ADVISORY'))
    def call(q):
        return {'results':[{'vulns':[{'id':a,'modified':'2026-12-12T00:00:00Z'} for n,v,a in sorted(before) if n==x['package']['name'] and v==x['version']]} for x in q]}
    results=osv.scan(items,call,raw.append)
    (out/'gradle-graph.json').write_bytes(osv.encoded(graph))
    report={'graph_sha256':osv.sha((out/'gradle-graph.json').read_bytes()),'query_count':len(items),'completed_count':len(items),'production_acceptance':False,'results':results}
    if case=='incomplete': report['completed_count']-=1
    if case=='wrong-graph-hash': report['graph_sha256']='0'*64
    if case=='wrong-query': raw[0]['request']['queries'][0]['version']='fake'
    (out/'maven-osv.json').write_bytes(osv.encoded(report));(out/'maven-osv-raw.json').write_bytes(osv.encoded(raw))
    (out/'apk.sha256').write_text(('bad' if case=='bad-apk' else 'a'*64)+'  build/app/outputs/flutter-apk/app-debug.apk\n')


@pytest.mark.parametrize('case',['exact','removed-other','old-version','wrong-jar','missing-jar','missing-path','extra-module','app-drift','jdom-finding','new-finding','incomplete','wrong-graph-hash','wrong-query','bad-apk'])
def test_default_evidence(tmp_path,case):
    fixture(tmp_path,case)
    if case in ('exact','removed-other'):
        result=r.verify(tmp_path)
        assert result['status']=='DEFAULT_JDOM_TARGET_VERIFIED' and result['production_acceptance'] is False
        assert result['current_matches']==(50 if case=='exact' else 49)
    else:
        with pytest.raises(ValueError):r.verify(tmp_path)


def test_pinned_real_rc24_evidence():
    assert PIN['rc24_artifact_sha256']=='7950868ad05c1b8a81f330c9490cefec0e2ea08eeb787a11297f30cb7ef1eaf1'
    assert PIN['jdom_sha256']=='0b20f45e3a0fd8f0d12cdc5316b06776e902b1365db00118876f9175c60f302c'
    assert len({tuple(x) for x in PIN['approved_observed_hits']})==50
    assert not any(x[0]==c.TARGET for x in PIN['approved_observed_hits'])


def test_scoped_default_build_and_ci():
    root=r.HERE.parents[2]; build=(root/'mobile/android/build.gradle.kts').read_text(); workflow=(root/'.github/workflows/native-security.yml').read_text(); android=workflow.split('  android-native:')[1].split('  ios-native-inventory:')[0]
    assert all('"'+s.split(':buildscript:')[0]+'"' in build for s in c.SCOPES)
    assert 'if (path in pusulaJdomBuildscriptProjects)' in build
    assert 'buildscript.configurations.matching { it.name == "classpath" }.configureEach' in build
    assert 'requested.group == "org.jdom" && requested.name == "jdom2"' in build
    assert build.index('resolutionStrategy.eachDependency') < build.index('project.evaluationDependsOn(":app")')
    assert 'useVersion("2.0.6.1")' in build and 'PUSULA_ANDROID_CANDIDATE' not in build
    assert 'pusula-rc27-default-gradle' in android and 'test ! -e "$GRADLE_USER_HOME/init.d/pusula-jdom.init.gradle"' in android
    assert 'flutter build apk --debug --no-pub' in android and 'flutter pub get --enforce-lockfile' in android
    assert 'pusulaNettyCandidateInventory' in android and 'qa.native_audit.review_netty_default' in android
