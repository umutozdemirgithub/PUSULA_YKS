import io,json
from types import SimpleNamespace
import ops_monitor as m

class Response(io.BytesIO):
    status=200

def test_monitor_success_and_failure(tmp_path,monkeypatch):
    monkeypatch.setattr(m,'build_opener',lambda *a:SimpleNamespace(open=lambda *a,**kw:Response(json.dumps({'status':'ready','version':'10.0.1'}).encode())))
    monkeypatch.setattr(m,'check_fresh',lambda *a:{'age_hours':1})
    monkeypatch.setattr(m.shutil,'disk_usage',lambda *a:SimpleNamespace(free=1024**3))
    report=m.probe('https://qa.example.test',tmp_path,tmp_path)
    assert report['ok'] and all(x['ok'] for x in report['checks'].values())
    assert not m.probe('http://qa.example.test',tmp_path,tmp_path)['ok']
    assert not m.probe('https://qa.example.test',tmp_path,tmp_path,min_free=2048)['ok']
    monkeypatch.setattr(m,'check_fresh',lambda *a:(_ for _ in ()).throw(RuntimeError('secret path')))
    report=m.probe('https://qa.example.test',tmp_path,tmp_path)
    assert not report['ok'] and 'secret path' not in json.dumps(report)
