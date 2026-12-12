"""Source checks only: real Caddy compilation and scan are remote acceptance gates."""
from pathlib import Path
import pytest
import os
import shutil
import subprocess
import base64
import hashlib
ROOT = Path(__file__).resolve().parents[1]
SCRIPT = (ROOT/'qa/native_audit/build_caddy_go.sh').read_text()
DOCKER = (ROOT/'Dockerfile.caddy').read_text()
WORKFLOW = (ROOT.parent/'.github/workflows/native-security.yml').read_text()

@pytest.mark.parametrize('needle', ['GOTOOLCHAIN=local', 'GOPROXY=https://proxy.golang.org', 'GOSUMDB=sum.golang.org', 'CGO_ENABLED=0', 'go mod edit -require=github.com/caddyserver/caddy/v2@v2.11.9', 'sha256sum -c -', 'go version -m /out/caddy', 'awk -f /tmp/verify_caddy_go_upgrade.awk /tmp/caddy_go_upgrade.tsv', 'cmp /tmp/original-modules.sorted /tmp/rebuilt-modules.sorted'])
def test_build_contract(needle):
    assert needle in SCRIPT

def test_toolchain_hashes():
    assert '174b28eaedab04ef98bf14ee72d24122d14f66fcde618c76028b61d9f88fff91' in SCRIPT
    assert '6646f0fca41f88090aef3ebbfc2b93a80b33c329f16f8a140302809eea0ebbdb' in SCRIPT
    assert 'Unsupported Caddy build architecture' in SCRIPT

def test_runtime_stage_boundary():
    final = DOCKER.split('FROM caddy-os AS caddy-runtime', 1)[1].split('\nFROM ',1)[0]
    assert 'COPY --from=caddy-builder /out/caddy /usr/bin/caddy' in final
    assert 'COPY --from=caddy-builder /out/evidence/' in final
    assert 'test ! -e /opt/pusula-go/go/bin/go' in final
    assert 'go install' not in final and 'apk add' not in final
    assert 'setcap cap_net_bind_service=p /usr/bin/caddy' in final
    assert 'setcap cap_net_bind_service=ep /usr/bin/caddy' in final
    assert 'Unexpected original Caddy capability' in final

def test_actual_proxy_evidence():
    assert '/usr/share/pusula/caddy-candidate/$name' in WORKFLOW
    assert 'backend/qa/caddy_candidate_runtime/locks/buildinfo.txt' in WORKFLOW
    assert 'backend/qa/caddy_candidate_runtime/review_production.py' in WORKFLOW
    assert 'PUSULA_QA_JOSE_CANDIDATE=0' in WORKFLOW


def test_authenticated_wrapper_contract():
    assert 'go mod init pusula.local/caddy-build' in SCRIPT
    assert 'go mod download github.com/caddyserver/caddy/v2@v2.11.9' in SCRIPT
    assert '$(go env GOMODCACHE)/github.com/caddyserver/caddy/v2@v2.11.9/cmd/caddy/main.go' in SCRIPT
    assert 'cp "$upstream" main.go' in SCRIPT
    assert 'go mod verify' in SCRIPT
    assert 'go build -mod=readonly -tags=nobadger,nomysql,nopgx -trimpath' in SCRIPT
    assert 'go install -trimpath' not in SCRIPT
    assert 'Caddy build failed at stage:' in SCRIPT
    assert 'wrapper-go-mod.txt' in SCRIPT and 'wrapper-go-sum.txt' in SCRIPT


@pytest.mark.skipif(os.name == 'nt' or not shutil.which('sh') or not shutil.which('awk'), reason='POSIX build acceptance simulation')
@pytest.mark.parametrize('case', ['exact','compiler','main-only','wrong-caddy','missing-checksum','duplicate-caddy','cli-version','replacement','dep-version','dep-checksum','source-checksum','extra-dep','missing-dep','module-drift','empty-modules','target-version','target-checksum','target-missing','target-original','target-duplicate','target-sum-missing','target-sum-duplicate','unexpected-duplicate'])
def test_actual_binary_acceptance(tmp_path, case):
    # Execute the production acceptance shell against synthetic evidence (not a real Go build).
    out=tmp_path/'out'; evidence=out/'evidence'; evidence.mkdir(parents=True)
    temp=tmp_path/'tmp'; temp.mkdir()
    h=lambda s:'h1:'+base64.b64encode(hashlib.sha256(s.encode()).digest()).decode()
    dep=f'\tdep\texample.org/module\tv1.2.3\t{h("dep")}\n'
    pins=(ROOT/'qa/native_audit/caddy_go_upgrade.tsv').read_text()
    (temp/'caddy_go_upgrade.tsv').write_text(pins)
    shutil.copyfile(ROOT/'qa/native_audit/verify_caddy_go_upgrade.awk',temp/'verify_caddy_go_upgrade.awk')
    records=[line.split() for line in pins.splitlines()]
    target_sums=''.join(f'{n} {new} {h(n+new)}\n' for n,old,new in records)
    old_pins=''.join(f'\tdep\t{n}\t{old}\t{h(n+old)}\n' for n,old,new in records)
    new_pins=''.join(f'\tdep\t{n}\t{new}\t{h(n+new)}\n' for n,old,new in records)
    caddy='\tdep\tgithub.com/caddyserver/caddy/v2\tv2.11.9\th1:caddy\n'
    original='/usr/bin/caddy: go1.27.3\n'+caddy+dep+old_pins
    rebuilt='/out/caddy: go1.27.5\n\tmod\tpusula.local/caddy-build\t(devel)\n'+caddy+dep+new_pins
    version='v2.11.9 h1:caddy\n'; modules='http.handlers.reverse_proxy\ntls\n'
    rebuilt_modules=modules
    if case=='compiler': rebuilt=rebuilt.replace('go1.27.5','go1.27.3')
    elif case=='main-only': rebuilt=rebuilt.replace(caddy,caddy.replace('dep','mod',1))
    elif case=='wrong-caddy': rebuilt=rebuilt.replace('v2.11.9','v2.11.8')
    elif case=='missing-checksum': rebuilt=rebuilt.replace('h1:caddy','')
    elif case=='duplicate-caddy': rebuilt+=caddy
    elif case=='cli-version': version='unknown\n'
    elif case=='replacement': rebuilt+='\t=>\texample.org/replacement\tv1.0.0\n'
    elif case=='dep-version': rebuilt=rebuilt.replace('v1.2.3','v1.2.4')
    elif case=='dep-checksum': rebuilt=rebuilt.replace(h('dep'),h('other'))
    elif case=='source-checksum': rebuilt=rebuilt.replace('h1:caddy','h1:changed')
    elif case=='extra-dep': rebuilt+='\tdep\texample.org/extra\tv1.0.0\th1:extra\n'
    elif case=='missing-dep': rebuilt=rebuilt.replace(dep,'')
    elif case=='module-drift': rebuilt_modules+='http.handlers.extra\n'
    elif case=='empty-modules': rebuilt_modules=''
    elif case=='target-version': rebuilt=rebuilt.replace(records[0][2],records[0][1])
    elif case=='target-checksum': rebuilt=rebuilt.replace(h(records[0][0]+records[0][2]),h('wrong target'))
    elif case=='target-missing': rebuilt=rebuilt.replace(new_pins.splitlines(True)[0],'')
    elif case=='target-original': original=original.replace(records[0][1],'v0.0.1')
    elif case=='target-duplicate': rebuilt+=new_pins.splitlines(True)[0]
    elif case=='target-sum-missing': target_sums=''.join(target_sums.splitlines(True)[1:])
    elif case=='target-sum-duplicate': target_sums+=target_sums.splitlines(True)[0]
    elif case=='unexpected-duplicate': rebuilt+=dep
    (evidence/'wrapper-go-sum.txt').write_text(target_sums)
    for name,value in {'original-buildinfo.txt':original,'rebuilt-buildinfo.txt':rebuilt,'rebuilt-version.txt':version,'original-modules.txt':modules,'rebuilt-modules.txt':rebuilt_modules}.items():
        (evidence/name).write_text(value)
    (out/'caddy').write_bytes(b'candidate binary')
    code=SCRIPT.split('# BEGIN BINARY ACCEPTANCE',1)[1].split('# END BINARY ACCEPTANCE',1)[0]
    # Substitute original container-local paths only, using placeholders to avoid nested replacements.
    code=code.replace('/out/','__OUT__/').replace('/tmp/','__TMP__/').replace('__OUT__',str(out)).replace('__TMP__',str(temp))
    result=subprocess.run(['sh','-c','set -eu\n'+code],capture_output=True,text=True)
    assert (result.returncode==0)==(case=='exact'),result.stdout+result.stderr
    assert (evidence/'rebuilt-binary.sha256').exists()==(case=='exact')


@pytest.mark.skipif(os.name == 'nt' or not shutil.which('sh') or not shutil.which('awk'), reason='POSIX capability simulation')
@pytest.mark.parametrize('cap,case', [('','exact'),('cap_net_bind_service=p','exact'),('cap_net_bind_service=ep','exact'),('cap_sys_admin=ep','unexpected'),('cap_net_bind_service=p','not-restored'),('cap_net_bind_service=p','setcap-failed')])
def test_final_capability_contract(tmp_path, cap, case):
    # Execute the actual final RUN body against command doubles, not a real kernel capability.
    import hashlib
    binary=tmp_path/'caddy'; binary.write_bytes(b'candidate')
    evidence=tmp_path/'evidence'; evidence.mkdir()
    (evidence/'rebuilt-binary.sha256').write_text(hashlib.sha256(binary.read_bytes()).hexdigest()+'\n')
    (evidence/'original-capability.txt').write_text(cap+'\n')
    state=tmp_path/'cap-state'; state.write_text('')
    commands={'setcap': '#!/bin/sh\n[ "$CASE" != setcap-failed ] || exit 11\n[ "$CASE" = not-restored ] || printf "%s" "$1" > "$STATE"\n', 'getcap':'#!/bin/sh\nif [ -s "$STATE" ]; then printf "%s %s\\n" "$1" "$(cat "$STATE")"; fi\n', 'caddy':'#!/bin/sh\necho v2.11.9\n'}
    for name,content in commands.items():
        p=tmp_path/name if name!='caddy' else tmp_path/'bin'/'caddy'; p.parent.mkdir(exist_ok=True); p.write_text(content); p.chmod(0o755)
    code=DOCKER.split('FROM caddy-os AS caddy-runtime',1)[1].split('\nFROM ',1)[0].split('RUN ',1)[1]
    code=code.replace('/usr/bin/caddy',str(binary)).replace('/usr/share/pusula/caddy-build/',str(evidence)+'/').replace('/tmp/caddy-final-capability.txt',str(tmp_path/'final-cap')).replace('/opt/pusula-go/go/bin/go',str(tmp_path/'absent-go'))
    env=dict(os.environ, PATH=str(tmp_path/'bin')+os.pathsep+str(tmp_path)+os.pathsep+os.environ['PATH'],CASE=case,STATE=str(state))
    r=subprocess.run(['sh','-c',code],env=env,capture_output=True,text=True)
    assert (r.returncode==0)==(case=='exact'),r.stdout+r.stderr
    if case=='exact': assert state.read_text()==cap


def test_cumulative_reviewed_upgrade_policy():
    rows=[tuple(line.split()) for line in (ROOT/'qa/native_audit/caddy_go_upgrade.tsv').read_text().splitlines()]
    assert len(rows)==len({r[0] for r in rows})==14
    assert dict((n,(o,t)) for n,o,t in rows)=={
        'github.com/klauspost/compress': ('v1.20.1', 'v1.20.2'),
        'golang.org/x/crypto': ('v0.57.0', 'v0.60.0'),
        'golang.org/x/net': ('v0.60.0', 'v0.64.0'),
        'golang.org/x/sync': ('v0.23.0', 'v0.25.0'),
        'golang.org/x/sys': ('v0.48.0', 'v0.50.0'),
        'golang.org/x/term': ('v0.46.0', 'v0.48.0'),
        'golang.org/x/text': ('v0.42.0', 'v0.44.0'),
        'go.opentelemetry.io/otel': ('v1.46.0', 'v1.47.0'),
        'go.opentelemetry.io/otel/log': ('v0.22.0', 'v1.47.0'),
        'go.opentelemetry.io/otel/metric': ('v1.46.0', 'v1.47.0'),
        'go.opentelemetry.io/otel/sdk': ('v1.46.0', 'v1.47.0'),
        'go.opentelemetry.io/otel/sdk/log': ('v0.22.0', 'v1.47.0'),
        'go.opentelemetry.io/otel/sdk/metric': ('v1.46.0', 'v1.47.0'),
        'go.opentelemetry.io/otel/trace': ('v1.46.0', 'v1.47.0'),
    }
    assert 'np!=14' in (ROOT/'qa/native_audit/verify_caddy_go_upgrade.awk').read_text()
