"""Inventory SDK used by the actual Flutter APK build, independent of sdkmanager PATH."""
import argparse
import json
import tempfile
from pathlib import Path


def inventory(properties):
    # Flutter writes sdk.dir into local.properties during Android builds.
    roots = [line.split('=', 1)[1].strip() for line in properties.read_text(encoding='utf-8').splitlines() if line.startswith('sdk.dir=')]
    if len(roots) != 1 or not roots[0]:
        raise ValueError('Expected exactly one sdk.dir in Android local.properties')
    root = Path(roots[0]).resolve(strict=True)
    if not root.is_dir():
        raise ValueError('SDK directory missing')
    packages = []
    for f in sorted(root.rglob('source.properties')):
        data = dict(line.split('=', 1) for line in f.read_text(encoding='utf-8').splitlines() if '=' in line and not line.lstrip().startswith('#'))
        rel = f.parent.relative_to(root).as_posix()
        rev = data.get('Pkg.Revision', '').strip()
        if rev:
            packages.append({'path': rel, 'revision': rev, 'properties': data})
    for category in ('platforms/', 'build-tools/'):
        if not any(p['path'].startswith(category) for p in packages):
            raise ValueError('Missing installed SDK evidence: '+category)
    return {'sdk_root': str(root), 'source': str(properties), 'packages': packages, 'status': 'INVENTORY_ONLY', 'production_acceptance': False}


def self_test():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)/'sdk'; root.mkdir(); p = Path(tmp)/'local.properties'
        p.write_text('sdk.dir='+str(root)+'\n', encoding='utf-8')
        for rel, rev in [('platforms/android-36', '2'), ('build-tools/36.0.0', '36.0.0')]:
            f=root/rel/'source.properties'; f.parent.mkdir(parents=True); f.write_text('Pkg.Revision='+rev+'\n',encoding='utf-8')
        assert len(inventory(p)['packages']) == 2
        (root/'build-tools/36.0.0/source.properties').unlink()
        try: inventory(p)
        except ValueError: pass
        else: raise AssertionError('Incomplete SDK accepted')
        p.write_text('flutter.sdk=/tmp/flutter\n',encoding='utf-8')
        try: inventory(p)
        except ValueError: pass
        else: raise AssertionError('Missing sdk.dir accepted')
        p.write_text('sdk.dir=/nonexistent/pusula-sdk\n',encoding='utf-8')
        try: inventory(p)
        except FileNotFoundError: pass
        else: raise AssertionError('Missing SDK directory accepted')
    print('SDK inventory self-test: 4/4 PASS')


if __name__ == '__main__':
    a=argparse.ArgumentParser(); a.add_argument('--self-test',action='store_true'); a.add_argument('--properties',type=Path); a.add_argument('--out',type=Path); args=a.parse_args()
    if args.self_test: self_test()
    else:
        if not args.properties or not args.out: a.error('--properties and --out required')
        args.out.write_text(json.dumps(inventory(args.properties),indent=2)+'\n',encoding='utf-8')
