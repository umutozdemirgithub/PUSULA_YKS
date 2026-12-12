"""RC24 review tests; real Gradle and Android builds remain remote gates."""
import copy
import json
from pathlib import Path
import pytest
from qa.android_maven_candidate import review as r
from qa.native_audit import maven_osv as osv

PIN = json.loads((r.HERE/'rc23-graph.json').read_text())


def candidate():
    c=copy.deepcopy(PIN)
    for g in c['graphs']:
        for m in g['modules']:
            if m['group']+':'+m['artifact']==r.TARGET: m['version']=r.NEW
    return c


def test_real_rc23_graph_and_exact_delta():
    assert osv.sha((r.HERE/'rc23-graph.json').read_bytes())=='3d78428d32ec19d559daa2fa1af8c8f521e0c99e714b200c946a5e2c47755225'
    assert len(osv.inventory(PIN))==256
    r.compare(PIN,PIN,candidate())


@pytest.mark.parametrize('case', ['baseline-drift','extra-module','missing-module','wrong-version','app-change','scope-change','gradle-drift','duplicate','project-change'])
def test_graph_fail_closed(case):
    b=copy.deepcopy(PIN); c=candidate(); g=next(g for g in c['graphs'] if g['scope'] in r.SCOPES)
    target=next(m for m in g['modules'] if m['group']+':'+m['artifact']==r.TARGET)
    if case=='baseline-drift': b['graphs'][0]['modules'][0]['version']='0.0.1'
    elif case=='extra-module': g['modules'].append(dict(group='fake',artifact='extra',version='1'))
    elif case=='missing-module': g['modules'].remove(target)
    elif case=='wrong-version': target['version']=r.OLD
    elif case=='app-change': c['graphs'][0]['modules'][0]['version']='0.0.1'
    elif case=='scope-change': c['graphs'].pop()
    elif case=='gradle-drift': c['gradle']='9.4'
    elif case=='duplicate': g['modules'].append(copy.deepcopy(target))
    elif case=='project-change': g['nonMavenComponents'].append('new project')
    with pytest.raises(ValueError): r.compare(PIN,b,c)


def hit(name,version,advisory):
    return dict(name=name,version=version,advisories=[dict(id=advisory,modified='2026-12-12T00:00:00Z')])


@pytest.mark.parametrize('case',['exact','baseline-missing','still-affected','new-hit','other-removed'])
def test_advisory_delta(case):
    target=hit(r.TARGET,r.OLD,r.ADVISORY); other=hit('g:a','1','OTHER')
    b={'results':[target,other]}; c={'results':[other]}
    if case=='baseline-missing': b['results'].remove(target)
    elif case=='still-affected': c['results'].append(hit(r.TARGET,r.NEW,r.ADVISORY))
    elif case=='new-hit': c['results'].append(hit('g:b','1','NEW'))
    elif case=='other-removed': c['results']=[]
    if case=='exact': assert len(r.verify_hits(b,c)[1])==1
    else:
        with pytest.raises(ValueError): r.verify_hits(b,c)


def graph_with_paths():
    g=copy.deepcopy(PIN)
    for scope in g['graphs']:
        scope['root']='root'; scope['edges']=[]; scope['jdom_artifacts']=[]
        for m in scope['modules']:
            scope['edges'].append(dict(**{'from':'root'},to=m['group']+':'+m['artifact']+':'+m['version'],requested='fixture',constraint=False))
        if scope['scope'] in r.SCOPES: scope['jdom_artifacts']=[dict(version=r.OLD,filename='jdom2-2.0.6.jar',sha256='a'*64)]
    return g


@pytest.mark.parametrize('case',['exact','missing-path','constraint-only','wrong-jar-version','wrong-jar-name','wrong-jar-hash','jar-disagreement','unexpected-jar','missing-jar'])
def test_paths_and_jar_evidence(case):
    g=graph_with_paths(); scope=next(x for x in g['graphs'] if x['scope'] in r.SCOPES); e=next(x for x in scope['edges'] if x['to']==r.TARGET+':'+r.OLD); jar=scope['jdom_artifacts'][0]
    a={'results':[dict(**hit(r.TARGET,r.OLD,r.ADVISORY),profiles=sorted(r.SCOPES))]}
    if case=='missing-path': scope['edges'].remove(e)
    elif case=='constraint-only': e['constraint']=True
    elif case=='wrong-jar-version': jar['version']=r.NEW
    elif case=='wrong-jar-name': jar['filename']='fake.jar'
    elif case=='wrong-jar-hash': jar['sha256']='abc'
    elif case=='jar-disagreement': jar['sha256']='b'*64
    elif case=='unexpected-jar': g['graphs'][0]['jdom_artifacts']=[jar]
    elif case=='missing-jar': scope['jdom_artifacts']=[]
    if case=='exact': assert len(r.origins(g,a,r.OLD)['paths'])==3
    else:
        with pytest.raises(ValueError): r.origins(g,a,r.OLD)


@pytest.mark.parametrize('case',['exact','wrong-graph-hash','incomplete','wrong-index','wrong-query','wrong-result','extra-batch'])
def test_raw_scan_replay(tmp_path,case):
    g=graph_with_paths(); (tmp_path/'gradle-graph.json').write_bytes(osv.encoded(g)); items=osv.inventory(g); raw=[]
    results=osv.scan(items,lambda q:{'results':[{} for _ in q]},raw.append)
    report={'graph_sha256':osv.sha((tmp_path/'gradle-graph.json').read_bytes()),'query_count':len(items),'completed_count':len(items),'production_acceptance':False,'results':results}
    if case=='wrong-graph-hash': report['graph_sha256']='0'*64
    elif case=='incomplete': report['completed_count']-=1
    elif case=='wrong-index': raw[0]['indices'][0]=99
    elif case=='wrong-query': raw[0]['request']['queries'][0]['version']='fake'
    elif case=='wrong-result': report['results'][0]['advisories']=[{'id':'X','modified':'now'}]
    elif case=='extra-batch': raw.append(copy.deepcopy(raw[0]))
    (tmp_path/'maven-osv.json').write_bytes(osv.encoded(report)); (tmp_path/'maven-osv-raw.json').write_bytes(osv.encoded(raw))
    if case=='exact': assert r.load_scan(tmp_path,g)==report
    else:
        with pytest.raises(ValueError): r.load_scan(tmp_path,g)


def test_candidate_isolated_in_source():
    root=r.HERE.parents[2]
    workflow=(root/'.github/workflows/android-maven-candidate.yml').read_text()
    hook=(r.HERE/'jdom-candidate.init.gradle').read_text()
    assert 'GRADLE_USER_HOME="$RUNNER_TEMP/pusula-rc24-gradle"' in workflow
    assert 'for profile in baseline candidate' in workflow and 'flutter build apk --debug --no-pub' in workflow
    assert 'flutter pub get --enforce-lockfile' in workflow and 'git diff --exit-code' in workflow
    assert 'PUSULA_ANDROID_CANDIDATE' in hook and "it.name == 'classpath'" in hook
    assert "details.useVersion('2.0.6.1')" in hook
    assert 'p.rootProject.projectDir.canonicalFile == root' in hook
