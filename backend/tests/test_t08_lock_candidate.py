"""Local negative tests: no fabricated dependency locks are released."""
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import pytest

spec=importlib.util.spec_from_file_location('t08_lock_candidate',Path(__file__).resolve().parents[1]/'qa/t08_lock_candidate.py')
T=importlib.util.module_from_spec(spec);spec.loader.exec_module(T)


def test_exact_manifest(tmp_path):
    file=tmp_path/'test.txt';file.write_bytes(b'abc\r\n')
    (tmp_path/'MANIFEST_SHA256.txt').write_text(T.digest(file)+'  Kaynak Kodlar/test.txt\n')
    assert T.verify_manifest(tmp_path)['source_files']==1
    file.write_bytes(b'abc\n')
    with pytest.raises(ValueError,match='mismatch'):T.verify_manifest(tmp_path)


@pytest.mark.parametrize('path',['../outside','a/../../outside','a//b','a\\b','C:/file'])
def test_manifest_escape(tmp_path,path):
    (tmp_path/'MANIFEST_SHA256.txt').write_text('a'*64+'  Kaynak Kodlar/'+path+'\n')
    with pytest.raises(ValueError,match='path'):T.verify_manifest(tmp_path)


def test_duplicate_manifest(tmp_path):
    f=tmp_path/'a';f.write_text('a');line=T.digest(f)+'  Kaynak Kodlar/a\n'
    (tmp_path/'MANIFEST_SHA256.txt').write_text(line*2)
    with pytest.raises(ValueError,match='repeated'):T.verify_manifest(tmp_path)


@pytest.mark.parametrize('profile,target,image',[('dev','win32-cp313-x86_64',None),('qa','linux-cp312-x86_64',None),('runtime','linux-cp312-x86_64',None),('runtime-push','linux-cp312-x86_64','python:3.12-slim'),('dev','linux-cp313-x86_64','image')])
def test_wrong_target_or_image(profile,target,image):
    with pytest.raises(ValueError):T.validate_target(profile,target,image)


def test_exact_docker_target():
    image=T.expected_image()
    T.validate_target('runtime','linux-cp312-x86_64',image)
    T.validate_target('runtime-push','linux-cp312-x86_64',image)
    T.validate_target('dev','linux-cp313-x86_64')
    T.validate_target('qa','linux-cp313-x86_64')


def test_publish_pair_guard(tmp_path):
    lock=tmp_path/'dev-linux-cp313-x86_64.txt'; meta=lock.with_suffix('.json')
    lock.write_text('example==1 --hash=sha256:'+'a'*64+'\n')
    meta.write_text(json.dumps({'profile':'dev','target':'linux-cp313-x86_64','lock_sha256':T.digest(lock),'package_count':1}))
    out=tmp_path/'evidence';out.mkdir()
    with pytest.raises(ValueError):T.publish_pair(lock,meta,out,'qa','linux-cp313-x86_64')
    assert not (out/'locks').exists()
    lock.write_text('tampered')
    with pytest.raises(ValueError):T.publish_pair(lock,meta,out,'dev','linux-cp313-x86_64')
    assert not (out/'locks').exists()


def test_process_failure_logged(tmp_path):
    with pytest.raises(RuntimeError,match='exit code 7'):
        T.run(tmp_path,'bad',[sys.executable,'-c','print("error");raise SystemExit(7)'],tmp_path)
    assert 'EXIT_CODE=7' in (tmp_path/'bad.log').read_text()


def test_failed_candidate_not_published(tmp_path,monkeypatch):
    out=tmp_path/'evidence'
    monkeypatch.setattr(T,'verify_manifest',lambda:{'source_files':1,'manifest_sha256':'a'*64})
    def fail(profile,output,result):
        (output/'locks').mkdir();(output/'locks'/'bad.txt').write_text('bad');result['files']={'bad':'bad'}
        raise RuntimeError('install failed')
    monkeypatch.setattr(T,'python_candidate',fail)
    monkeypatch.setattr(sys,'argv',['candidate','dev','--output',str(out)])
    assert T.main()==1
    assert not (out/'locks').exists()
    result=json.loads((out/'RESULT.json').read_text())
    assert result['status']=='FAIL' and result['formal_acceptance'] is False and 'files' not in result


def test_workflow_and_docker_version_contract():
    root=T.ROOT
    workflow=(root/'.github/workflows/lock-candidates.yml').read_text()
    assert 'profile: [dev, qa]' in workflow and 'profile: [runtime, runtime-push]' in workflow
    assert 'windows-latest' not in workflow and '--replace' not in workflow
    assert 'docker pull --platform linux/amd64' in workflow and 'docker run --rm --platform linux/amd64' in workflow
    assert "flutter-version: '3.47.9'" in workflow
    app=(root/'backend/server/app.py').read_text()
    compose=(root/'backend/qa/compose_local_acceptance.sh').read_text()
    assert "'version':'10.0.1'" in compose and "'version':'1.17.0'" not in compose
    assert '10.0.1' in app
