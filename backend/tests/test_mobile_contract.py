"""Source contract tests for the Android client and web UI; not Flutter compilation."""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]

def test_flutter_endpoint_contract():
    api=(ROOT/'mobile'/'lib'/'api.dart').read_text('utf-8')
    routes=(ROOT/'backend'/'server'/'features.py').read_text('utf-8')
    basic=(ROOT/'backend'/'server'/'app.py').read_text('utf-8')
    assert "prefix='/api/v1'" in routes
    for verb,path in [('GET','/snapshot'),('POST','/study-sessions')]:
        assert f"@router.{verb.lower()}('{path}'" in routes
    for path in ('/api/auth/login','/api/auth/me','/api/auth/logout','/api/auth/activate',
                 '/api/v1/tasks/','/api/v1/exam-submissions/','/api/v1/snapshot','/api/v1/study-sessions'):
        assert path in api
    measurement=(ROOT/'backend'/'server'/'measurement.py').read_text('utf-8')
    assert "@router.post('/tasks/{task_id}/review')" in measurement
    assert "@router.post('/exam-submissions/{ident}/review')" in measurement
    assert "@app.patch('/api/tasks/{task_id}')" in basic
    assert "'/api/tasks/" not in api
    assert "'version':'10.0.1'" in basic

def test_no_old_version_frontend_assets():
    static=ROOT/'backend'/'static'
    html=(static/'index.html').read_text('utf-8')
    assert '/assets/features.js' in html
    assert '<script src="/assets/features.js"' in html or '/assets/features.js' in html
    sw=(static/'sw.js').read_text('utf-8')
    assert 'pusula-shell-v10001-rc22' in sw
    assert '/api/v1/snapshot' in (static/'features.js').read_text('utf-8')
    assert (ROOT/'mobile'/'test'/'widget_test.dart').read_text('utf-8').find('PusulaApp')>0
