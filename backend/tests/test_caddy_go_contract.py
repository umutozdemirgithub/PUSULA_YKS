"""Source checks only: real Caddy compilation and scan are remote acceptance gates."""
from pathlib import Path
import pytest
import os
import shutil
import subprocess
ROOT = Path(__file__).resolve().parents[1]
SCRIPT = (ROOT/'qa/native_audit/build_caddy_go.sh').read_text()
DOCKER = (ROOT/'Dockerfile.caddy').read_text()
WORKFLOW = (ROOT.parent/'.github/workflows/native-security.yml').read_text()

@pytest.mark.parametrize('needle', ['GOTOOLCHAIN=local', 'GOPROXY=https://proxy.golang.org', 'GOSUMDB=sum.golang.org', 'CGO_ENABLED=0', 'go mod edit -require=github.com/caddyserver/caddy/v2@v2.11.9', 'sha256sum -c -', 'go version -m /out/caddy', 'cmp /out/evidence/original-dependencies.txt /out/evidence/rebuilt-dependencies.txt', 'cmp /tmp/original-modules.sorted /tmp/rebuilt-modules.sorted'])
def test_build_contract(needle):
    assert needle in SCRIPT

def test_toolchain_hashes():
    assert '174b28eaedab04ef98bf14ee72d24122d14f66fcde618c76028b61d9f88fff91' in SCRIPT
    assert '6646f0fca41f88090aef3ebbfc2b93a80b33c329f16f8a140302809eea0ebbdb' in SCRIPT
    assert 'Unsupported Caddy build architecture' in SCRIPT

def test_runtime_stage_boundary():
    final = DOCKER.split('FROM caddy-os AS caddy-runtime', 1)[1]
    assert 'COPY --from=caddy-builder /out/caddy /usr/bin/caddy' in final
    assert 'COPY --from=caddy-builder /out/evidence/' in final
    assert 'test ! -e /opt/pusula-go/go/bin/go' in final
    assert 'go install' not in final and 'apk add' not in final
    assert 'setcap cap_net_bind_service=+ep' in final
    assert 'Unexpected original Caddy capability' in final

def test_actual_proxy_evidence():
    assert '/usr/share/pusula/caddy-build/$name' in WORKFLOW
    assert 'caddy-rebuilt-binary.sha256' in WORKFLOW
    assert 'cmp "$OUT/caddy-original-dependencies.txt" "$OUT/caddy-rebuilt-dependencies.txt"' in WORKFLOW


def test_authenticated_wrapper_contract():
    assert 'go mod init pusula.local/caddy-build' in SCRIPT
    assert 'go mod download github.com/caddyserver/caddy/v2@v2.11.9' in SCRIPT
    assert '$(go env GOMODCACHE)/github.com/caddyserver/caddy/v2@v2.11.9/cmd/caddy/main.go' in SCRIPT
    assert 'cp "$upstream" main.go' in SCRIPT
    assert 'go mod verify' in SCRIPT
    assert 'go build -mod=readonly' in SCRIPT
    assert 'go install -trimpath' not in SCRIPT
    assert 'Caddy build failed at stage:' in SCRIPT
    assert 'wrapper-go-mod.txt wrapper-go-sum.txt' in WORKFLOW


@pytest.mark.skipif(os.name == 'nt' or not shutil.which('sh') or not shutil.which('awk'), reason='POSIX build acceptance simulation')
@pytest.mark.parametrize('case', ['exact','compiler','main-only','wrong-caddy','missing-checksum','duplicate-caddy','cli-version','replacement','dep-version','dep-checksum','module-drift','empty-modules'])
def test_actual_binary_acceptance(tmp_path, case):
    # Execute the production acceptance shell against synthetic evidence (not a real Go build).
    out=tmp_path/'out'; evidence=out/'evidence'; evidence.mkdir(parents=True)
    temp=tmp_path/'tmp'; temp.mkdir()
    dep='\tdep\texample.org/module\tv1.2.3\th1:dep\n'
    caddy='\tdep\tgithub.com/caddyserver/caddy/v2\tv2.11.9\th1:caddy\n'
    original='/usr/bin/caddy: go1.27.3\n'+caddy+dep
    rebuilt='/out/caddy: go1.27.5\n\tmod\tpusula.local/caddy-build\t(devel)\n'+caddy+dep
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
    elif case=='dep-checksum': rebuilt=rebuilt.replace('h1:dep','h1:other')
    elif case=='module-drift': rebuilt_modules+='http.handlers.extra\n'
    elif case=='empty-modules': rebuilt_modules=''
    for name,value in {'original-buildinfo.txt':original,'rebuilt-buildinfo.txt':rebuilt,'rebuilt-version.txt':version,'original-modules.txt':modules,'rebuilt-modules.txt':rebuilt_modules}.items():
        (evidence/name).write_text(value)
    (out/'caddy').write_bytes(b'candidate binary')
    code=SCRIPT.split('# BEGIN BINARY ACCEPTANCE',1)[1].split('# END BINARY ACCEPTANCE',1)[0]
    # Substitute original container-local paths only, using placeholders to avoid nested replacements.
    code=code.replace('/out/','__OUT__/').replace('/tmp/','__TMP__/').replace('__OUT__',str(out)).replace('__TMP__',str(temp))
    result=subprocess.run(['sh','-c','set -eu\n'+code],capture_output=True,text=True)
    assert (result.returncode==0)==(case=='exact'),result.stdout+result.stderr
    assert (evidence/'rebuilt-binary.sha256').exists()==(case=='exact')
