import copy
import json
import pathlib
import pytest
from qa.android_bc_candidate import review as r


def graphs():
    ref=json.loads((r.HERE/'rc27-reference.json').read_bytes())
    b=copy.deepcopy(ref);c=copy.deepcopy(ref)
    for graph, version, digest in [(b,r.OLD,'a'*64),(c,r.NEW,'b'*64)]:
        for g in graph['graphs']:
            g['bc_artifacts']=[]
            for m in g['modules']:
                if m['group']=='org.bouncycastle':
                    m['version']=version
                    g['bc_artifacts'].append({'artifact':m['artifact'],'version':version,'filename':f"{m['artifact']}-{version}.jar",'sha256':digest})
    return ref,b,c


def scans():
    ref,_,_=graphs()
    def make(rows):
        return {'results':[{'name':n,'version':v,'advisories':[{'id':a}]} for n,v,a in rows]}
    return ref,make(ref['hits']),make([x for x in ref['hits'] if not x[0].startswith('org.bouncycastle:')])


def scope(g):return next(x for x in g['graphs'] if x['scope'] in r.SCOPES)


def test_exact_graph():
    ref,b,c=graphs();r.compare(ref,b,c)


@pytest.mark.parametrize('bad',['gradle','baseline','missing_scope','extra_scope','netty_version','missing_module','extra_module','non_netty','project','duplicate'])
def test_graph_rejects(bad):
    ref,b,c=graphs();g=scope(c)
    if bad=='gradle':c['gradle']='9.4'
    elif bad=='baseline':scope(b)['modules'][0]['version']='0'
    elif bad=='missing_scope':c['graphs'].remove(g)
    elif bad=='extra_scope':c['graphs'].append({**copy.deepcopy(g),'scope':':unexpected'})
    elif bad=='netty_version':next(m for m in g['modules'] if m['group']=='org.bouncycastle')['version']=r.OLD
    elif bad=='missing_module':g['modules'].pop()
    elif bad=='extra_module':g['modules'].append({'group':'org.bouncycastle','artifact':'bc-new','version':r.NEW})
    elif bad=='non_netty':next(m for m in g['modules'] if m['group']!='org.bouncycastle')['version']='0'
    elif bad=='project':g['nonMavenComponents'].append('extra project')
    elif bad=='duplicate':g['modules'].append(copy.deepcopy(g['modules'][0]))
    with pytest.raises(ValueError):r.compare(ref,b,c)


def test_artifact_coverage():
    _,b,c=graphs();assert len(r.artifacts(b,r.OLD))==len(r.artifacts(c,r.NEW))==3


@pytest.mark.parametrize('bad',['missing','duplicate','version','filename','sha','disagree','scope'])
def test_artifact_rejects(bad):
    _,_,c=graphs();g=scope(c);a=g['bc_artifacts'][0]
    if bad=='missing':g['bc_artifacts'].pop()
    elif bad=='duplicate':g['bc_artifacts'][-1]=copy.deepcopy(a)
    elif bad=='version':a['version']=r.OLD
    elif bad=='filename':a['filename']='wrong.jar'
    elif bad=='sha':a['sha256']='wrong'
    elif bad=='disagree':a['sha256']='c'*64
    elif bad=='scope':next(x for x in c['graphs'] if x['scope'] not in r.SCOPES)['bc_artifacts'].append(copy.deepcopy(a))
    with pytest.raises(ValueError):r.artifacts(c,r.NEW)


def test_advisory_delta():
    ref,b,c=scans();before,after,target=r.verify_hits(ref,b,c);assert (len(before),len(after),len(target))==(12,6,6)


@pytest.mark.parametrize('bad',['missing_baseline','new','netty_residual','unrelated_removed','reference_duplicate'])
def test_advisory_rejects(bad):
    ref,b,c=scans()
    if bad=='missing_baseline':b['results'].pop()
    elif bad=='new':c['results'].append({'name':'other:module','version':'1','advisories':[{'id':'NEW'}]})
    elif bad=='netty_residual':c['results'].append({'name':'org.bouncycastle:bcprov-jdk18on','version':r.NEW,'advisories':[{'id':'NEW'}]})
    elif bad=='unrelated_removed':c['results'].pop()
    elif bad=='reference_duplicate':ref['hits'].append(ref['hits'][0])
    with pytest.raises(ValueError):r.verify_hits(ref,b,c)


def test_rule_scope_and_isolation():
    rule=(r.HERE/'bc-candidate.init.gradle').read_text()
    assert all("'"+n+"'" in rule for n in r.MODULES)
    assert "PUSULA_BC_CANDIDATE') == '1'" in rule
    assert "p.rootProject.projectDir.canonicalFile == root" in rule
    assert "it.name == 'classpath'" in rule
    assert "details.useVersion('1.87')" in rule
    root=r.HERE.parents[2];w=(root/'.github/workflows/android-bc-candidate.yml').read_text()
    assert 'flutter build apk --debug' in w and 'for profile in baseline candidate' in w
    assert 'trap ' in w and 'git diff --exit-code' in w
    assert 'qa.android_bc_candidate.review' in w
    assert 'bc-candidate' not in (root/'mobile/android/build.gradle.kts').read_text()


def test_prior_hashes_preserved(monkeypatch):
    ref,_,_=graphs()
    monkeypatch.setattr(r.jdom,'origins',lambda *args:{'jdom_sha256':ref['jdom_sha256']})
    monkeypatch.setattr(r.netty,'artifacts',lambda *args:ref['netty_sha256'])
    assert r.preserve_previous(ref,{}, {})['jdom_sha256']==ref['jdom_sha256']


@pytest.mark.parametrize('bad',['jdom','netty'])
def test_prior_hash_regression_rejected(monkeypatch,bad):
    ref,_,_=graphs()
    monkeypatch.setattr(r.jdom,'origins',lambda *args:{'jdom_sha256':'0'*64 if bad=='jdom' else ref['jdom_sha256']})
    monkeypatch.setattr(r.netty,'artifacts',lambda *args:{} if bad=='netty' else ref['netty_sha256'])
    with pytest.raises(ValueError,match='regression'):r.preserve_previous(ref,{}, {})
