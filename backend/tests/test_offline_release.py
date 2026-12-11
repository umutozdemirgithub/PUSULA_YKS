from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
def test_offline_web_source_contract():
    static=ROOT/'backend/static'; js=(static/'offline.js').read_text(encoding='utf-8'); sw=(static/'sw.js').read_text(encoding='utf-8'); app=(static/'app.js').read_text(encoding='utf-8')
    assert 'AES-GCM' in js and 'iterations:600000' in js and 'offlineMaxAge=24*60*60*1000' in js
    assert "url.pathname.startsWith('/api/')" in sw and "'/assets/offline.js'" in sw
    assert 'offlineView)throw Error' in app and 'eraseVault()' in app
    assert 'milestones.js' in (static/'index.html').read_text(encoding='utf-8')
def test_mobile_offline_source_contract():
    api=(ROOT/'mobile/lib/api.dart').read_text(encoding='utf-8'); main=(ROOT/'mobile/lib/main.dart').read_text(encoding='utf-8')
    assert 'restoreWorkspace()' in api and 'await api.restoreWorkspace()' in main
    assert 'Duration(hours: 24)' in api and "envelope['session'] != _cookie" in api
    assert 'on NetworkUnavailable' in api and 'await _deleteLocal(_snapshotKey)' in api
    assert 'offlineExpired' in main and 'confirmedMilestones' in main
