"""S002-T08: candidate generation + real locked install; never release acceptance."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
HEX = re.compile(r'[0-9a-f]{64}\Z')
PROFILES = {'dev': 'linux-cp313-x86_64', 'qa': 'linux-cp313-x86_64',
            'runtime': 'linux-cp312-x86_64', 'runtime-push': 'linux-cp312-x86_64'}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_manifest(root=ROOT):
    manifest = root / 'MANIFEST_SHA256.txt'
    seen = set()
    for line in manifest.read_text(encoding='utf-8').splitlines():
        h, name = line.split('  ', 1)
        if not HEX.fullmatch(h) or not name.startswith('Kaynak Kodlar/'):
            raise ValueError('Invalid manifest line')
        rel = name.removeprefix('Kaynak Kodlar/')
        parts = rel.split('/')
        if not rel or '\\' in rel or ':' in rel or any(p in ('', '.', '..') for p in parts) or rel in seen:
            raise ValueError('Invalid or repeated manifest path: ' + rel)
        file = root / rel
        if not file.resolve().is_relative_to(root.resolve()) or file.is_symlink() or not file.is_file() or digest(file) != h:
            raise ValueError('Source manifest mismatch: ' + rel)
        seen.add(rel)
    if not seen:
        raise ValueError('Empty source manifest')
    return {'manifest_sha256': digest(manifest), 'source_files': len(seen)}


def expected_image(root=ROOT):
    rows = [line.split()[1] for line in (root/'backend/Dockerfile').read_text().splitlines() if line.startswith('FROM ')]
    if len(rows) != 1 or not re.fullmatch(r'python:3\.12-slim@sha256:[0-9a-f]{64}', rows[0]):
        raise ValueError('Exact single Python 3.12 slim digest required')
    return rows[0]


def validate_target(profile, target, image=None, root=ROOT):
    if target != PROFILES[profile]:
        raise ValueError(f'Wrong target: {target}; expected {PROFILES[profile]}')
    if profile in ('runtime', 'runtime-push'):
        if image != expected_image(root):
            raise ValueError('Docker base image mismatch or missing image provenance')
    elif image:
        raise ValueError('Linux host profile cannot claim a Docker image')


def current_target():
    if sys.implementation.name != 'cpython':
        raise ValueError('CPython required')
    machine = {'amd64': 'x86_64'}.get(platform.machine().lower(), platform.machine().lower())
    return f'{sys.platform}-cp{sys.version_info.major}{sys.version_info.minor}-{machine}'


def publish_pair(lock, meta, output, profile, target):
    if not lock.is_file() or not meta.is_file():
        raise ValueError('Missing lock pair')
    doc = json.loads(meta.read_text(encoding='utf-8'))
    data = lock.read_bytes().replace(b'\r\n', b'\n')
    if doc.get('profile') != profile or doc.get('target') != target or doc.get('lock_sha256') != hashlib.sha256(data).hexdigest():
        raise ValueError('Candidate lock metadata mismatch')
    if not data or len(data.splitlines()) != doc.get('package_count'):
        raise ValueError('Candidate lock count mismatch')
    dest = output/'locks'
    dest.mkdir(exist_ok=False)
    for path in (lock,meta):
        shutil.copyfile(path, dest/path.name)
    return {'package_count': doc['package_count'], 'files': {f'locks/{p.name}': digest(dest/p.name) for p in (lock,meta)}}


def run(logdir, name, command, cwd, timeout=1200):
    log = logdir/(name+'.log')
    print('START', name, flush=True)
    with log.open('wb') as out:
        out.write(('COMMAND: '+repr(command)+'\n').encode()); out.flush()
        result = subprocess.run(command, cwd=cwd, stdout=out, stderr=subprocess.STDOUT, timeout=timeout)
        out.write(f'\nEXIT_CODE={result.returncode}\n'.encode())
    if result.returncode:
        raise RuntimeError(f'{name} failed with exit code {result.returncode}')
    print('PASS', name, flush=True)


def python_candidate(profile, output, result):
    target = current_target()
    image = os.environ.get('PUSULA_T08_IMAGE')
    validate_target(profile, target, image)
    result.update(target=target, python=platform.python_version(), base_image=image)
    backend = ROOT/'backend'
    lock = backend/'locks'/f'{profile}-{target}.txt'
    meta = lock.with_suffix('.json')
    if lock.exists() or meta.exists():
        raise ValueError('Refusing to replace an existing target lock')
    with tempfile.TemporaryDirectory(prefix='pusula-t08-') as temp:
        venv = Path(temp)/'venv'
        run(output,'venv',[sys.executable,'-m','venv',str(venv)],backend)
        py = str(venv/'bin/python')
        command = [py,'-B',str(backend/'qa/dependency_lock.py')]
        for action in ('generate','check','install','verify'):
            run(output,action,[*command,action,profile],backend)
        run(output,'pip_version',[py,'-m','pip','--version'],backend)
        run(output,'pip_list',[py,'-m','pip','list','--format=json'],backend)
        # No publication before all four independent subprocesses passed.
        result.update(publish_pair(lock,meta,output,profile,target))


def flutter_candidate(output, result):
    mobile = ROOT/'mobile'
    lock = mobile/'pubspec.lock'
    if lock.exists():
        raise ValueError('Refusing to replace existing pubspec.lock')
    if sys.platform != 'linux' or platform.machine().lower() not in ('x86_64','amd64'):
        raise ValueError('Flutter candidate job requires Linux x86_64')
    flutter = shutil.which('flutter')
    if not flutter:
        raise ValueError('Flutter SDK not found')
    # JSON is written separately from the command log for exact version inspection.
    version = subprocess.run([flutter,'--version','--machine'],cwd=mobile,check=True,capture_output=True,timeout=180)
    (output/'flutter_version.json').write_bytes(version.stdout)
    if version.stderr:
        (output/'flutter_version.stderr.log').write_bytes(version.stderr)
    sdk = json.loads(version.stdout)
    if sdk.get('frameworkVersion') != '3.47.9':
        raise ValueError('Flutter SDK 3.47.9 required')
    result['sdk'] = sdk
    run(output,'pub_get',[flutter,'pub','get'],mobile)
    if not lock.is_file() or lock.stat().st_size == 0:
        raise ValueError('No Flutter lock produced')
    before = digest(lock)
    run(output,'pub_enforce',[flutter,'pub','get','--enforce-lockfile'],mobile)
    if digest(lock) != before:
        raise ValueError('Flutter lock changed during enforcement')
    verify_manifest()
    shutil.copyfile(lock,output/'pubspec.lock')
    result['files']={'pubspec.lock':before}
    result['pubspec_sha256']=digest(mobile/'pubspec.yaml')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('profile',choices=[*PROFILES,'flutter'])
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    output=args.output.resolve()
    if output.is_relative_to(ROOT.resolve()):
        parser.error('Evidence output must be outside source tree')
    output.mkdir(parents=True,exist_ok=True)
    if any(output.iterdir()):
        parser.error('Evidence directory must be empty')
    result={'stage':'S002-T08','profile':args.profile,'status':'FAIL','formal_acceptance':False,
            'git_sha':os.environ.get('GITHUB_SHA'),'run_id':os.environ.get('GITHUB_RUN_ID'),
            'run_attempt':os.environ.get('GITHUB_RUN_ATTEMPT')}
    try:
        result.update(verify_manifest())
        if args.profile=='flutter': flutter_candidate(output,result)
        else: python_candidate(args.profile,output,result)
        verify_manifest()
        result['status']='PASS_CANDIDATE'
    except Exception as exc:
        result['error']=str(exc)
        print('T08 GATE FAILED:',exc,file=sys.stderr)
        # A failed run must not publish usable locks.
        shutil.rmtree(output/'locks',ignore_errors=True)
        (output/'pubspec.lock').unlink(missing_ok=True)
        result.pop('files',None)
    finally:
        result['evidence_sha256']={str(p.relative_to(output)):digest(p) for p in sorted(output.rglob('*')) if p.is_file() and p.name!='RESULT.json'}
        (output/'RESULT.json').write_text(json.dumps(result,indent=2,sort_keys=True)+'\n',encoding='utf-8')
    return int(result['status']!='PASS_CANDIDATE')

if __name__=='__main__': raise SystemExit(main())
