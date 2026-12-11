"""Fail closed if an acceptance run does not use the declared package versions."""
import argparse,json,sys
from packaging.requirements import Requirement
from importlib.metadata import PackageNotFoundError,version
from pathlib import Path

def expected(path,seen=None):
    path=Path(path).resolve();seen=set() if seen is None else seen
    if path in seen:return {}
    seen.add(path);result={}
    for line in path.read_text(encoding='utf-8').splitlines():
        line=line.strip()
        if not line or line.startswith('#'):continue
        if line.startswith('-r '):result.update(expected(path.parent/line[3:].strip(),seen));continue
        req=Requirement(line)
        if not req.specifier:raise ValueError('Version constraint required: '+line)
        result[req.name]=str(req.specifier)
    return result

def verify(path):
    result=[]
    for name,pin in expected(path).items():
        try:actual=version(name)
        except PackageNotFoundError:actual=None
        result.append({'package':name,'expected':pin,'installed':actual,'ok':actual is not None and Requirement(name+pin).specifier.contains(actual)})
    return {'ok':all(x['ok'] for x in result),'packages':result}

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('requirements',type=Path);a=p.parse_args()
    result=verify(a.requirements);print(json.dumps(result,indent=2));sys.exit(0 if result['ok'] else 1)
