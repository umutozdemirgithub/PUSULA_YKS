"""Source contract regression: actual build and vulnerability scan remain CI gates."""
from pathlib import Path
import re
import os
import shutil
import subprocess
import pytest

ROOT = Path(__file__).resolve().parents[1]
PINS = {'busybox':'1.37.0-r32','busybox-binsh':'1.37.0-r32','ssl_client':'1.37.0-r32','libcrypto3':'3.5.10-r0','libssl3':'3.5.10-r0','zlib':'1.4-r0'}


def test_pinned_proxy_base_and_binary_integrity():
    source = (ROOT/'Dockerfile.caddy').read_text()
    assert re.search(r'^FROM caddy:2\.11\.9-alpine@sha256:[a-f0-9]{64} AS caddy-os$', source, re.M)
    assert 'sha256sum /usr/bin/caddy > /tmp/caddy-original.sha256' in source
    assert 'sha256sum -c /tmp/caddy-original.sha256' in source
    assert 'apk add --no-cache ' in source
    assert 'apk list --manifest > /tmp/caddy-apk-installed.txt' in source
    assert 'apk info -v "$name"' not in source
    assert 'n == 1 && ok == 1' in source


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
    assert 'image: pusula-caddy:2.11.9-alpine-go1.27.5-jose-locked-rc23' in compose
    assert 'dockerfile: Dockerfile.caddy' in compose and 'pull_policy: build' in compose
    assert 'PUSULA_QA_JOSE_CANDIDATE=0 bash backend/qa/compose_local_acceptance.sh' in workflow
    assert 'up -d --build --wait' in (ROOT/'qa/compose_local_acceptance.sh').read_text()
    assert 'services"]["proxy"]["image"]' in workflow
    assert "'backend/Dockerfile.caddy'" in workflow


@pytest.mark.skipif(os.name == 'nt' or not shutil.which('sh') or not shutil.which('awk'), reason='POSIX Docker RUN shell simulation; real Docker CI runs on Linux')
@pytest.mark.parametrize('case', ['exact', 'missing', 'wrong', 'duplicate', 'query-failed', 'binary-changed', 'install-failed', 'empty'])
def test_caddy_run_with_mock_apk(tmp_path, case):
    # Execute the actual Docker RUN shell, substituting only container-local paths.
    source = (ROOT/'Dockerfile.caddy').read_text().split('RUN ', 1)[1].split('\nFROM ', 1)[0]
    binary = tmp_path/'caddy'
    binary.write_text('original binary')
    source = source.replace('/usr/bin/caddy', str(binary)).replace('/tmp/caddy-', str(tmp_path/'caddy-'))
    rows = [f'{name} {version}' for name, version in PINS.items()]
    if case == 'missing':
        rows.pop()
    elif case == 'wrong':
        rows[-1] = 'zlib 1.3.2-r1'
    elif case == 'duplicate':
        rows.append(rows[0])
    elif case == 'empty':
        rows = []
    inventory = tmp_path/'inventory'
    inventory.write_text(''.join(row+'\n' for row in rows))
    apk = tmp_path/'apk'
    apk.write_text('#!/bin/sh\n'
                   'if [ "$1" = add ]; then\n'
                   '  [ "$CASE" != install-failed ] || exit 11\n'
                   '  if [ "$CASE" = binary-changed ]; then echo changed > "$BINARY"; fi\n'
                   '  exit 0\n'
                   'elif [ "$1" = list ] && [ "$2" = --manifest ]; then\n'
                   '  [ "$CASE" != query-failed ] || exit 12\n'
                   '  cat "$INVENTORY"\n'
                   'else exit 13; fi\n')
    apk.chmod(0o755)
    env = dict(os.environ, PATH=str(tmp_path)+os.pathsep+os.environ['PATH'], CASE=case, BINARY=str(binary), INVENTORY=str(inventory))
    result = subprocess.run(['sh', '-c', source], env=env, capture_output=True, text=True)
    assert (result.returncode == 0) == (case == 'exact'), result.stdout+result.stderr
    if case == 'exact':
        assert result.stdout.count('Verified installed:') == 6
    elif case in {'missing', 'wrong', 'duplicate'}:
        assert 'Installed version mismatch:' in result.stderr
