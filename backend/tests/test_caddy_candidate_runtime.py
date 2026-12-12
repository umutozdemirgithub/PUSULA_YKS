"""Test fail-closed evidence verifier and isolation contract using synthetic fixtures."""
import json, hashlib
from pathlib import Path
import pytest
from qa.caddy_candidate_runtime.review import review, EXPECTED, PINS
ROOT=Path(__file__).resolve().parents[1]
LOCKS=ROOT/'qa/caddy_candidate_runtime/locks'
IMAGE='sha256:'+'a'*64

def setup(out):
    deps=[line.split()[1:3] for line in (LOCKS/'buildinfo.txt').read_text().splitlines() if line.split() and line.split()[0]=='dep']
    pkgs=[{'Name':n,'Version':v} for n,v in deps]+[{'Name':'stdlib','Version':'v1.27.5'},{'Name':'pusula.local/caddy-build'}]
    vals={
        'binary.sha256':EXPECTED+'\n','running-binary.sha256':EXPECTED+'  /usr/bin/caddy\n',
        'image-inspect.json':json.dumps([{'Id':IMAGE}]),
        'compose-acceptance.log':f'PASS candidate running image: {IMAGE}; binary: {EXPECTED}\nPASS local Caddy TLS\nPASS non-root backup service\n',
        'apk-inventory.txt':''.join(f'{n} {v}\n' for n,v in PINS.items()),
        'original-capability.txt':'cap_net_bind_service=p\n','final-capability.txt':'/usr/bin/caddy cap_net_bind_service=p\n',
        'trivy-vulnerabilities.json':json.dumps({'Metadata':{'ImageID':IMAGE},'Results':[{'Class':'os-pkgs','Packages':[{'Name':'busybox'}]},{'Type':'gobinary','Target':'usr/bin/caddy','Packages':pkgs}]}),
        'container.cdx.json':json.dumps({'bomFormat':'CycloneDX','components':[{'name':'caddy'}]})}
    for n,v in vals.items():(out/n).write_text(v)

@pytest.mark.parametrize('case',['exact','wrong-binary','wrong-running','wrong-image','no-tls','wrong-alpine','duplicate-alpine','wrong-cap','no-go','jose3','wrong-jose4','empty-sbom','new-finding','scan-wrong-image','missing-stdlib','extra-dep'])
def test_runtime_evidence_gate(tmp_path,case):
    setup(tmp_path)
    def change(n,fn):p=tmp_path/n;p.write_text(fn(p.read_text()))
    if case=='wrong-binary':change('binary.sha256',lambda s:'0'*64)
    elif case=='wrong-running':change('running-binary.sha256',lambda s:'0'*64+'  /usr/bin/caddy')
    elif case=='wrong-image':change('compose-acceptance.log',lambda s:s.replace(IMAGE,'sha256:'+'b'*64))
    elif case=='no-tls':change('compose-acceptance.log',lambda s:s.replace('PASS local Caddy TLS',''))
    elif case=='wrong-alpine':change('apk-inventory.txt',lambda s:s.replace('1.4-r0','1.3.2-r1'))
    elif case=='duplicate-alpine':change('apk-inventory.txt',lambda s:s+'zlib 1.4-r0\n')
    elif case=='wrong-cap':change('final-capability.txt',lambda s:s.replace('=p','=ep'))
    elif case=='no-go':change('trivy-vulnerabilities.json',lambda s:s.replace('gobinary','other'))
    elif case=='jose3':change('trivy-vulnerabilities.json',lambda s:s.replace('/v4','/v3'))
    elif case=='wrong-jose4':change('trivy-vulnerabilities.json',lambda s:s.replace('v4.1.9','v4.1.6'))
    elif case=='empty-sbom':change('container.cdx.json',lambda s:'{}')
    elif case=='scan-wrong-image':change('trivy-vulnerabilities.json',lambda s:s.replace(IMAGE,'sha256:'+'b'*64))
    elif case in ('missing-stdlib','extra-dep'):
        p=tmp_path/'trivy-vulnerabilities.json';r=json.loads(p.read_text());pkgs=r['Results'][1]['Packages']
        if case=='missing-stdlib':pkgs[:]=[v for v in pkgs if v['Name']!='stdlib']
        else:pkgs.append({'Name':'unexpected.example/dependency','Version':'v1.0.0'})
        p.write_text(json.dumps(r))
    elif case=='new-finding':
        p=tmp_path/'trivy-vulnerabilities.json';r=json.loads(p.read_text());r['Results'][0]['Vulnerabilities']=[{'VulnerabilityID':'SYNTHETIC-TEST','Severity':'HIGH'}];p.write_text(json.dumps(r))
    if case in ('exact','new-finding'):
        r=review(tmp_path);assert r['finding_count']==int(case=='new-finding') and not r['production_acceptance'] and not r['candidate_promoted'] and not r['risk_exceptions']
    else:
        with pytest.raises(ValueError):review(tmp_path)

def test_locked_candidate_source_contract():
    p=ROOT/'qa/caddy_candidate_runtime';script=(p/'build_locked.sh').read_text();fragment=(p/'Dockerfile.fragment').read_text();w=(ROOT.parent/'.github/workflows/caddy-candidate-runtime.yml').read_text()
    assert 'go mod tidy' not in script and 'go build -mod=readonly' in script and 'sha256sum -c /tmp/rc21-locks/binary.sha256' in script
    assert script.count('sha256sum -c /tmp/rc19-baseline.sha256')==2
    for name in ['go.mod','go.sum','module-graph.txt','buildinfo.txt','modules.txt']:assert name in script
    assert 'FROM caddy-builder AS caddy-jose-builder' in fragment and 'FROM caddy-os AS caddy-jose-runtime' in fragment
    assert 'COPY --from=caddy-jose-builder /out/jose-caddy /usr/bin/caddy' in fragment
    assert '--target caddy-jose-runtime' in w and 'PUSULA_QA_JOSE_CANDIDATE=1' in w
    compose=(ROOT/'compose.tls.yaml').read_text();assert 'rc21-locked-runtime' not in compose and 'target: caddy-jose-runtime' in compose and 'platform: linux/amd64' in compose
    test=(ROOT/'qa/compose_local_acceptance.sh').read_text();assert 'build: !reset null' in test and 'pull_policy: never' in test and 'docker inspect "$proxy"' in test and 'docker exec "$proxy" sha256sum' in test
    assert (LOCKS/'binary.sha256').read_text().split()[0]==EXPECTED
    assert 'v0.30.3-0.20261105213751-6d5a251fbe01' in (LOCKS/'go.mod').read_text()
    assert 'github.com/go-jose/go-jose/v3' not in (LOCKS/'buildinfo.txt').read_text()
