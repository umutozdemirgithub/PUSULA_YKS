"""Synthetic checks of candidate evidence policy; no real Go build implied."""
import hashlib,base64,json
import pytest
from qa.caddy_migration.review import compare,deps,scan,CADDY,JOSE3,JOSE4,CERT,CRYPTO,CHI

def h(s): return 'h1:'+base64.b64encode(hashlib.sha256(s.encode()).digest()).decode()
def fixtures():
    cert='v0.30.3-0.20261105213751-6d5a251fbe01'
    pins={f'example.com/p{i}':'v1.1.0' for i in range(14)}
    old={k:(v,h(k)) for k,v in pins.items()}
    old.update({CADDY:('v2.11.9',h(CADDY)),JOSE3:('v3.0.5',h(JOSE3)),JOSE4:('v4.1.6',h(JOSE4)),CERT:('v0.30.2',h(CERT)),CRYPTO:('v0.91.0',h(CRYPTO)),CHI:('v5.4.0',h(CHI))})
    new=old.copy();del new[JOSE3]
    for k,v in {CERT:cert,JOSE4:'v4.1.9',CRYPTO:'v0.92.0',CHI:'v5.5.0'}.items():new[k]=(v,h(k+v))
    sums={(k,v):d for k,(v,d) in new.items()}
    return old,new,pins,cert,sums,{CADDY+'/modules/standard'},'tls\nhttp\n','http\ntls\n'
@pytest.mark.parametrize('case',['exact','v3-binary','v3-import','old-pin','caddy','cert','target','checksum','registry','policy-count'])
def test_candidate_policy(case):
    old,new,pins,cert,sums,packages,a,b=fixtures()
    if case=='v3-binary':new[JOSE3]=old[JOSE3]
    elif case=='v3-import':packages.add(JOSE3+'/jwt')
    elif case=='old-pin':new[next(iter(pins))]=('v2.0.0',h('bad'))
    elif case=='caddy':new[CADDY]=('v2.11.9',h('bad'))
    elif case=='cert':cert='v0.30.2'
    elif case=='target':new[CHI]=old[CHI]
    elif case=='checksum':sums.pop((CHI,'v5.5.0'))
    elif case=='registry':b+='extra\n'
    elif case=='policy-count':pins.pop(next(iter(pins)))
    if case=='exact':
        d=compare(old,new,pins,cert,sums,packages,a,b)
        assert set(d['removed'])=={JOSE3} and len(d['changed'])==4
    else:
        with pytest.raises(ValueError):compare(old,new,pins,cert,sums,packages,a,b)
@pytest.mark.parametrize('case',['wrong-go','duplicate','replacement'])
def test_buildinfo_rejects(case):
    text='/out/caddy: go1.27.5\n\tdep\t'+CADDY+'\tv2.11.9\t'+h(CADDY)+'\n'
    if case=='wrong-go':text=text.replace('go1.27.5','go1.27.3')
    elif case=='duplicate':text+=text.splitlines(True)[1]
    else:text+='\t=> example.org/replacement v1.0.0\n'
    with pytest.raises(ValueError):deps(text)

def test_target_finding_is_visible():
    records=[{'config':{'scan_mode':'source','scan_level':'symbol','scanner_version':'v1.11.0','db_last_modified':'date'}},{'SBOM':{}},{'osv':{'id':'GO-2026-6810'}},{'finding':{'osv':'GO-2026-6810','trace':[{'module':JOSE3}]}}]
    r=scan('\n'.join(json.dumps(x) for x in records),'source')
    assert r['target_findings']==['GO-2026-6810'] and r['coverage_missing']
