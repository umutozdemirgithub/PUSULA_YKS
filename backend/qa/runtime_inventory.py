"""Post-install immutable runtime verification; deliberately does not invoke pip."""
import argparse
import importlib.metadata as metadata
import importlib.util
import json
import shutil
import sys

if __package__:
    from .dependency_lock import canonical, read_lock
else:
    from dependency_lock import canonical, read_lock


def validate(rows, distributions, pip_importable, pip_executables):
    installed = {}
    for name, version in distributions:
        name = canonical(name)
        if name in installed:
            raise ValueError('Duplicate installed distribution: ' + name)
        installed[name] = version
    if pip_importable or pip_executables or 'pip' in installed:
        raise ValueError('pip still present in runtime')
    mismatch = {n: (v, installed.get(n)) for n, v in rows.items() if installed.get(n) != v}
    extra = sorted(set(installed) - set(rows))
    if mismatch or extra:
        raise ValueError(f'Runtime lock mismatch: {mismatch}; unexpected: {extra}')
    return installed


def inventory(profile):
    lock, rows = read_lock(profile)
    installed = validate(rows, [(d.metadata['Name'], d.version) for d in metadata.distributions()],
                         importlib.util.find_spec('pip') is not None,
                         [name for name in ('pip', 'pip3', f'pip{sys.version_info.major}.{sys.version_info.minor}') if shutil.which(name)])
    return {'status': 'PASS', 'profile': profile, 'lock': lock.name,
            'package_count': len(installed), 'installed': dict(sorted(installed.items())),
            'pip_importable': False, 'pip_executables': [], 'production_acceptance': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('profile', choices=('runtime', 'runtime-push'))
    args = parser.parse_args()
    print(json.dumps(inventory(args.profile), sort_keys=True))


if __name__ == '__main__':
    main()
