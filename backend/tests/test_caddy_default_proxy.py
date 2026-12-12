"""RC23 source promotion and evidence validation; remote Docker still required."""
import json
from pathlib import Path
import pytest
from qa.caddy_candidate_runtime.review_production import verify, IMAGE, LOCKS
from test_caddy_candidate_runtime import setup, PINS, EXPECTED
ROOT=Path(__file__).resolve().parents[1]

def setup_default(out):
    setup(out)
    def mutate(n, fn):
        p=out/n; p.write_text(json.dumps(fn(json.loads(p.read_text()))))
    (out/'compose-acceptance.log').write_text((out/'compose-acceptance.log').read_text().replace('PASS candidate running image:', 'PASS production running image:'))
    (out/'compose-config.json').write_text(json.dumps({'services':{'proxy':{'image':IMAGE,'platform':'linux/amd64','pull_policy':'build','build':{'dockerfile':'Dockerfile.caddy','target':'caddy-jose-runtime'}}}}))
    for n in ('buildinfo.txt','modules.txt'): (out/n).write_bytes((LOCKS/n).read_bytes())
    rows=list(PINS.items())+[(f'synthetic-{i}', '1.0') for i in range(26)]
    (out/'apk-inventory.txt').write_text(''.join(f'{n} {v}\n' for n,v in rows))
    mutate('image-inspect.json', lambda d: [dict(d[0],Architecture='amd64',Os='linux')])
    def scan(d):
        d['Results'][0].update(Type='alpine',Packages=[dict(Name=n,Version=v) for n,v in rows]); return d
    mutate('trivy-vulnerabilities.json',scan)

@pytest.mark.parametrize('case',['exact','old-image','old-target','wrong-platform','wrong-pull','wrong-dockerfile','wrong-buildinfo','wrong-modules','candidate-log','missing-os-pkg','wrong-os-version','wrong-arch','extra-target','finding'])
def test_default_proxy_evidence(tmp_path,case):
    setup_default(tmp_path)
    def mutate(n,fn):
        p=tmp_path/n;p.write_text(fn(p.read_text()))
    if case=='old-image':mutate('compose-config.json',lambda s:s.replace(IMAGE,'old-image'))
    elif case=='old-target':mutate('compose-config.json',lambda s:s.replace('caddy-jose-runtime','caddy-runtime'))
    elif case=='wrong-platform':mutate('compose-config.json',lambda s:s.replace('linux/amd64','linux/arm64'))
    elif case=='wrong-pull':mutate('compose-config.json',lambda s:s.replace('"pull_policy": "build"','"pull_policy": "always"'))
    elif case=='wrong-dockerfile':mutate('compose-config.json',lambda s:s.replace('Dockerfile.caddy','Dockerfile.other'))
    elif case=='wrong-buildinfo':mutate('buildinfo.txt',lambda s:s+'x')
    elif case=='wrong-modules':mutate('modules.txt',lambda s:s+'x')
    elif case=='candidate-log':mutate('compose-acceptance.log',lambda s:s.replace('PASS production','PASS candidate'))
    elif case=='missing-os-pkg':mutate('apk-inventory.txt',lambda s:s.replace('synthetic-1 1.0\n',''))
    elif case=='wrong-os-version':mutate('apk-inventory.txt',lambda s:s.replace('synthetic-1 1.0','synthetic-1 2.0'))
    elif case=='wrong-arch':mutate('image-inspect.json',lambda s:s.replace('amd64','arm64'))
    elif case in ('extra-target','finding'):
        p=tmp_path/'trivy-vulnerabilities.json';d=json.loads(p.read_text())
        if case=='extra-target':d['Results'].append({'Type':'unknown'})
        else:d['Results'][0]['Vulnerabilities']=[{'VulnerabilityID':'TEST','Severity':'HIGH'}]
        p.write_text(json.dumps(d))
    if case in ('exact','finding'):
        r=verify(tmp_path);assert r['finding_count']==int(case=='finding') and r['alpine_inventory_count']==32 and not r['production_acceptance']
    else:
        with pytest.raises(ValueError):verify(tmp_path)

def test_exact_final_stage_and_compose():
    d=(ROOT/'Dockerfile.caddy').read_text();f=(ROOT/'qa/caddy_candidate_runtime/Dockerfile.fragment').read_text().split('\n',1)[1]
    assert d.endswith(f) and d.count(' AS caddy-jose-runtime')==1
    compose=(ROOT/'compose.tls.yaml').read_text()
    assert 'image: '+IMAGE in compose and 'target: caddy-jose-runtime' in compose and 'platform: linux/amd64' in compose
    assert 'pull_policy: build' in compose
    w=(ROOT.parent/'.github/workflows/native-security.yml').read_text();qa=(ROOT/'qa/compose_local_acceptance.sh').read_text()
    assert 'PUSULA_QA_JOSE_CANDIDATE=0' in w and 'review_production.py' in w
    assert 'PASS production running image:' in qa and 'docker inspect "$proxy"' in qa and 'docker exec "$proxy" sha256sum' in qa


def test_cli_findings_preserved_but_fail(tmp_path):
    import subprocess, sys
    setup_default(tmp_path)
    p=tmp_path/'trivy-vulnerabilities.json'; d=json.loads(p.read_text());d['Results'][0]['Vulnerabilities']=[{'VulnerabilityID':'TEST','Severity':'HIGH'}];p.write_text(json.dumps(d))
    script=ROOT/'qa/caddy_candidate_runtime/review_production.py'
    r=subprocess.run([sys.executable,str(script),str(tmp_path)],capture_output=True,text=True)
    assert r.returncode!=0 and 'no automatic risk exception' in r.stderr
    assert json.loads((tmp_path/'default-proxy-review.json').read_text())['finding_count']==1
