"""Independent negative tests; no synthetic lock is installed or shipped."""
import hashlib
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
import pytest

spec = importlib.util.spec_from_file_location('dependency_lock',Path(__file__).resolve().parents[1]/'qa/dependency_lock.py')
L = importlib.util.module_from_spec(spec);spec.loader.exec_module(L)


def item(name='Example_Package',ver='1.2.3',digest='a'*64,url='https://files.pythonhosted.org/packages/example.whl'):
    return {'metadata':{'name':name,'version':ver},'download_info':{'url':url,'archive_info':{'hashes':{'sha256':digest}}},'is_direct':False,'is_yanked':False}


def report(*items):return {'version':'1','install':list(items)}


def fixture_lock(tmp_path):
    (tmp_path/'requirements.txt').write_text('example-package==1.2.3\n')
    lock,meta=L.paths('runtime',tmp_path);lock.parent.mkdir()
    raw=L.lock_from_report(report(item()))
    lock.write_text(raw)
    doc={'schema':1,'target':L.target(),'profile':'runtime','inputs':L.inputs('runtime',tmp_path),'package_count':1,'lock_sha256':L.sha(raw.encode())}
    meta.write_text(json.dumps(doc));return lock,meta,doc


def test_report_canonical_sorted():
    assert L.lock_from_report(report(item(),item('A','2.0'))).splitlines()==['a==2.0 --hash=sha256:'+'a'*64,'example-package==1.2.3 --hash=sha256:'+'a'*64]


@pytest.mark.parametrize('bad',[report(),report(item(digest='')),report(item(digest='x'*64)),report(item(url='http://files.pythonhosted.org/a.whl')),report(item(url='https://evil.test/a.whl')),report(item(url='https://files.pythonhosted.org/a.tar.gz')),report(item(),item('example.package')),report({**item(),'is_yanked':True}),report({**item(),'is_direct':True}),report(item(ver='1.2.3\n-r evil.txt'))])
def test_bad_resolver_reports_rejected(bad):
    with pytest.raises(ValueError):L.lock_from_report(bad)


def test_missing_lock(tmp_path):
    with pytest.raises(ValueError,match='Missing reviewed lock'):L.read_lock('runtime',tmp_path)


def test_valid_lock(tmp_path):
    fixture_lock(tmp_path);assert L.read_lock('runtime',tmp_path)[1]=={'example-package':'1.2.3'}


@pytest.mark.parametrize('field,value',[('target','wrong'),('profile','qa'),('schema',2),('package_count',2),('lock_sha256','b'*64)])
def test_invalid_metadata(tmp_path,field,value):
    lock,meta,doc=fixture_lock(tmp_path);doc[field]=value;meta.write_text(json.dumps(doc))
    with pytest.raises(ValueError):L.read_lock('runtime',tmp_path)


def test_stale_input(tmp_path):
    fixture_lock(tmp_path);(tmp_path/'requirements.txt').write_text('example-package==1.2.4\n')
    with pytest.raises(ValueError,match='inputs'):L.read_lock('runtime',tmp_path)


def test_tampered_lock(tmp_path):
    lock,*_=fixture_lock(tmp_path);lock.write_text(lock.read_text().replace('1.2.3','1.2.4'))
    with pytest.raises(ValueError,match='lock_sha256'):L.read_lock('runtime',tmp_path)


def test_missing_direct_requirement_even_if_hash_rebuilt(tmp_path):
    lock,meta,doc=fixture_lock(tmp_path);raw=L.lock_from_report(report(item('Other')));lock.write_text(raw);doc['lock_sha256']=L.sha(raw.encode());meta.write_text(json.dumps(doc))
    with pytest.raises(ValueError,match='Missing direct'):L.read_lock('runtime',tmp_path)


def test_recursive_input(tmp_path):
    (tmp_path/'requirements.txt').write_text('-r requirements.txt\n')
    with pytest.raises(ValueError,match='Recursive'):L.inputs('runtime',tmp_path)


def test_path_escape(tmp_path):
    (tmp_path/'requirements.txt').write_text('-r ../outside.txt\n')
    with pytest.raises(ValueError,match='outside'):L.inputs('runtime',tmp_path)


@pytest.mark.parametrize('installed',[[],[('example-package','2')],[('example-package','1'),('unexpected','1')],[('Example-Package','1'),('example_package','1')]])
def test_installed_drift(monkeypatch,installed):
    monkeypatch.setattr(L.metadata,'distributions',lambda:[SimpleNamespace(metadata={'Name':n},version=v) for n,v in installed])
    with pytest.raises(ValueError):L.verify_installed({'example-package':'1'})


def test_installed_exact(monkeypatch):
    monkeypatch.setattr(L.metadata,'distributions',lambda:[SimpleNamespace(metadata={'Name':'Example-Package'},version='1'),SimpleNamespace(metadata={'Name':'pip'},version='25')]);calls=[]
    monkeypatch.setattr(L,'pip',lambda *a:calls.append(a));L.verify_installed({'example-package':'1'});assert calls==[('check',)]


def test_failed_resolution_does_not_publish(tmp_path,monkeypatch):
    (tmp_path/'requirements.txt').write_text('example-package==1.2.3\n')
    def fail(*args):raise RuntimeError('resolver failed')
    monkeypatch.setattr(L,'pip',fail)
    with pytest.raises(RuntimeError):L.generate('runtime',root=tmp_path)
    assert not any(p.exists() for p in L.paths('runtime',tmp_path))


def test_generation_refuses_overwrite(tmp_path):
    fixture_lock(tmp_path)
    with pytest.raises(ValueError,match='Existing lock'):L.generate('runtime',root=tmp_path)
