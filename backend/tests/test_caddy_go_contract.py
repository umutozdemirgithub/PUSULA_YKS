"""Source checks only: real Caddy compilation and scan are remote acceptance gates."""
from pathlib import Path
import pytest
ROOT = Path(__file__).resolve().parents[1]
SCRIPT = (ROOT/'qa/native_audit/build_caddy_go.sh').read_text()
DOCKER = (ROOT/'Dockerfile.caddy').read_text()
WORKFLOW = (ROOT.parent/'.github/workflows/native-security.yml').read_text()

@pytest.mark.parametrize('needle', ['GOTOOLCHAIN=local', 'GOPROXY=https://proxy.golang.org', 'GOSUMDB=sum.golang.org', 'CGO_ENABLED=0', 'github.com/caddyserver/caddy/v2/cmd/caddy@v2.11.9', 'sha256sum -c -', 'go version -m /out/caddy', 'cmp /out/evidence/original-dependencies.txt /out/evidence/rebuilt-dependencies.txt', 'cmp /tmp/original-modules.sorted /tmp/rebuilt-modules.sorted'])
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
