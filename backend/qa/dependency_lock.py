"""Target-specific wheel locks. Generation is explicit; acceptance never resolves anew."""
import argparse
import hashlib
import importlib.metadata as metadata
import json
import os
import platform
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
PROFILES = {'runtime': 'requirements.txt', 'runtime-push': 'requirements-runtime-push.txt',
            'dev': 'requirements-dev.txt', 'qa': 'requirements-qa.txt',
            'desktop': 'requirements-desktop.txt'}
HEX = re.compile(r'[0-9a-f]{64}\Z')
NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]*\Z')
VERSION = re.compile(r'[A-Za-z0-9][A-Za-z0-9.!+_-]*\Z')


def canonical(name):
    if not NAME.fullmatch(name):
        raise ValueError('Invalid package name')
    return re.sub(r'[-_.]+', '-', name).lower()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def target():
    machine = platform.machine().lower()
    machine = {'amd64': 'x86_64', 'aarch64': 'arm64'}.get(machine, machine)
    if not re.fullmatch(r'[a-z0-9_]+', machine):
        raise ValueError('Unsupported machine')
    if sys.implementation.name != 'cpython':
        raise ValueError('CPython required')
    return f'{sys.platform}-cp{sys.version_info.major}{sys.version_info.minor}-{machine}'


def inputs(profile, root=ROOT):
    root = root.resolve()
    hashes, active = {}, set()
    def visit(name):
        p = (root / name).resolve()
        if p.parent != root or not p.is_file():
            raise ValueError('Requirement input outside backend or missing: ' + name)
        if p.name in active:
            raise ValueError('Recursive requirement input')
        if p.name in hashes:
            return
        active.add(p.name)
        raw = p.read_bytes()
        hashes[p.name] = sha(raw.replace(b'\r\n', b'\n'))
        for line in raw.decode('utf-8').splitlines():
            line = line.strip()
            if line.startswith('-r '):
                visit(line[3:].strip())
            elif line and not line.startswith('#') and (line.startswith('-') or '@' in line):
                raise ValueError('Unsupported requirement input: ' + line)
        active.remove(p.name)
    visit(PROFILES[profile])
    return hashes


def lock_from_report(report):
    if report.get('version') != '1' or not report.get('install'):
        raise ValueError('Missing or unsupported pip report')
    rows = {}
    for item in report['install']:
        info = item['download_info']; meta = item['metadata']
        url = urlsplit(info['url'])
        if item.get('is_direct') or item.get('is_yanked') or url.scheme != 'https' or url.hostname != 'files.pythonhosted.org' or url.username or url.password or not url.path.endswith('.whl'):
            raise ValueError('Only non-yanked PyPI wheels allowed')
        digest = info.get('archive_info', {}).get('hashes', {}).get('sha256', '')
        name = canonical(meta['name']); ver = meta['version']
        if not HEX.fullmatch(digest) or not VERSION.fullmatch(ver) or name in rows:
            raise ValueError('Invalid hash, version or duplicate package')
        rows[name] = (ver, digest)
    return ''.join(f'{n}=={v} --hash=sha256:{h}\n' for n, (v,h) in sorted(rows.items()))


def paths(profile, root=ROOT):
    base = root / 'locks' / f'{profile}-{target()}'
    return base.with_suffix('.txt'), base.with_suffix('.json')


def read_lock(profile, root=ROOT):
    lock, manifest = paths(profile, root)
    if not lock.is_file() or not manifest.is_file():
        raise ValueError(f'Missing reviewed lock: {lock.name} / {manifest.name}; generate explicitly, review and commit both files')
    data = lock.read_bytes().replace(b'\r\n', b'\n')
    meta = json.loads(manifest.read_text(encoding='utf-8'))
    for k,v in {'schema': 1, 'profile': profile, 'target': target(), 'inputs': inputs(profile,root), 'lock_sha256': sha(data)}.items():
        if meta.get(k) != v:
            raise ValueError('Stale or invalid lock metadata: ' + k)
    rows = {}
    for line in data.decode('ascii').splitlines():
        m = re.fullmatch(r'([a-z0-9-]+)==([A-Za-z0-9.!+_-]+) --hash=sha256:([0-9a-f]{64})', line)
        if not m or m[1] in rows:
            raise ValueError('Invalid or duplicate lock entry')
        rows[m[1]] = m[2]
    if not rows or meta.get('package_count') != len(rows):
        raise ValueError('Empty or incomplete lock')
    # Reject omitted direct requirements and inconsistent exact pins even if metadata is rebuilt.
    for filename in meta['inputs']:
        for line in (root/filename).read_text(encoding='utf-8').splitlines():
            line=line.strip()
            if not line or line.startswith(('#','-r ')): continue
            m=re.fullmatch(r'([A-Za-z0-9._-]+)(.+)',line)
            if not m or canonical(m[1]) not in rows:
                raise ValueError('Missing direct requirement: '+line)
            if m[2].startswith('==') and rows[canonical(m[1])]!=m[2][2:]:
                raise ValueError('Direct pin mismatch: '+line)
    return lock, rows


def pip(*args):
    subprocess.run([sys.executable, '-m', 'pip', '--isolated', '--disable-pip-version-check', *args], check=True)


def generate(profile, replace=False, root=ROOT):
    lock, manifest = paths(profile,root)
    if not replace and (lock.exists() or manifest.exists()):
        raise ValueError('Existing lock; use --replace only for an intentional reviewed update')
    before = inputs(profile,root)
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp)/'report.json'
        pip('install','--dry-run','--ignore-installed','--only-binary=:all:', '--retries','1','--timeout','10','--index-url','https://pypi.org/simple','--report',str(report),'-r',str(root/PROFILES[profile]))
        text = lock_from_report(json.loads(report.read_text(encoding='utf-8')))
    if before != inputs(profile,root):
        raise ValueError('Requirement inputs changed during resolution')
    info = {'schema':1,'profile':profile,'target':target(),'inputs':before,'lock_sha256':sha(text.encode('ascii')),'package_count':len(text.splitlines()),'python':platform.python_version(),'pip':metadata.version('pip')}
    lock.parent.mkdir(parents=True,exist_ok=True)
    for path,data in ((lock,text),(manifest,json.dumps(info,indent=2,sort_keys=True)+'\n')):
        with tempfile.NamedTemporaryFile(mode='w',encoding='ascii',newline='\n',dir=path.parent,delete=False) as f:
            f.write(data); temp = Path(f.name)
        try: os.replace(temp,path)
        finally: temp.unlink(missing_ok=True)
    read_lock(profile,root)
    print('CANDIDATE GENERATED; review and commit:',lock,manifest)


def verify_installed(rows):
    installed = {}
    for dist in metadata.distributions():
        name = canonical(dist.metadata['Name'])
        if name in installed:
            raise ValueError('Duplicate installed package: '+name)
        installed[name] = dist.version
    mismatch = {n:(v,installed.get(n)) for n,v in rows.items() if installed.get(n)!=v}
    extra = sorted(set(installed)-set(rows)-{'pip','setuptools','wheel'})
    if mismatch or extra:
        raise ValueError(f'Installed environment mismatch: {mismatch}; unexpected: {extra}')
    pip('check')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('action',choices=['generate','check','install','verify'])
    p.add_argument('profile',choices=PROFILES)
    p.add_argument('--replace',action='store_true')
    a=p.parse_args()
    try:
        if a.action=='generate': generate(a.profile,a.replace)
        else:
            if a.replace: raise ValueError('--replace is generation-only')
            lock,rows=read_lock(a.profile)
            if a.action=='install':
                pip('install','--require-hashes','--only-binary=:all:','--index-url','https://pypi.org/simple','--force-reinstall','-r',str(lock))
            if a.action in ('install','verify'):
                verify_installed(rows)
                # No index: verify all original direct constraints, including ranges, against installed packages.
                pip('install','--dry-run','--no-index','--no-deps','-r',str(ROOT/PROFILES[a.profile]))
            print(f'PASS {a.action}: {lock.name}; {len(rows)} packages')
    except (ValueError,OSError,KeyError,TypeError,subprocess.CalledProcessError) as e:
        print(f'LOCK GATE FAILED: {e}',file=sys.stderr);return 1
    return 0

if __name__=='__main__': raise SystemExit(main())
