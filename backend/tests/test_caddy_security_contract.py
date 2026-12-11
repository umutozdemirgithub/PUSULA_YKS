"""Source contract regression: actual build and vulnerability scan remain CI gates."""
from pathlib import Path
import re
import pytest

ROOT = Path(__file__).resolve().parents[1]
PINS = {'busybox':'1.37.0-r32','busybox-binsh':'1.37.0-r32','ssl_client':'1.37.0-r32','libcrypto3':'3.5.10-r0','libssl3':'3.5.10-r0','zlib':'1.4-r0'}


def test_pinned_proxy_base_and_binary_integrity():
    source = (ROOT/'Dockerfile.caddy').read_text()
    assert re.search(r'^FROM caddy:2\.11\.9-alpine@sha256:[a-f0-9]{64}$', source, re.M)
    assert 'sha256sum /usr/bin/caddy > /tmp/caddy-original.sha256' in source
    assert 'sha256sum -c /tmp/caddy-original.sha256' in source
    assert 'apk add --no-cache ' in source and 'apk info -v "$name" | grep -Fx "$name-$version"' in source


@pytest.mark.parametrize('name,version', PINS.items())
def test_exact_package_pin(name, version):
    source = (ROOT/'Dockerfile.caddy').read_text()
    install = next(line for line in source.splitlines() if 'apk add --no-cache ' in line)
    check = next(line for line in source.splitlines() if 'for spec in ' in line)
    assert f'{name}={version}' in install.split(";", 1)[0].split()
    assert f'{name}={version}' in check.split(";", 1)[0].split()


def test_proxy_uses_same_build_as_native_scan():
    compose = (ROOT/'compose.tls.yaml').read_text()
    workflow = (ROOT.parent/'.github/workflows/native-security.yml').read_text()
    assert 'image: pusula-caddy:2.11.9-alpine-hf01' in compose
    assert 'dockerfile: Dockerfile.caddy' in compose and 'pull_policy: build' in compose
    assert 'docker compose -f backend/compose.tls.yaml build --pull proxy' in workflow
    assert 'services"]["proxy"]["image"]' in workflow
    assert "'backend/Dockerfile.caddy'" in workflow
