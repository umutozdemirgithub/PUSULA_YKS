"""Non-compilation static contracts. Flutter analyzer still required in Windows acceptance."""
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]

def test_mobile_roles_and_source_routes():
    main=(ROOT/'mobile/lib/main.dart').read_text('utf-8')
    coach=(ROOT/'mobile/lib/coach_home.dart').read_text('utf-8')
    api=(ROOT/'mobile/lib/api.dart').read_text('utf-8')
    assert "'coach', 'assistant'" in main
    assert "CoachHome(api: api" in main
    assert "Koç paneli web üzerinden kullanılır" not in main
    assert 'studentPermissions' in coach
    assert 'if(canEdit)' in coach
    for route in ('/api/coach/students', '/api/v1/tasks', '/api/v1/exams',
                  '/api/v1/meetings', '/api/v1/motivation', '/api/v1/topics',
                  '/api/v1/coach/team', '/api/v1/notifications/read'):
        assert route in api
    assert (ROOT/'mobile/test/coach_home_test.dart').exists()

def test_windows_script_bom_and_version():
    script=(ROOT/'mobile/KUR_FLUTTER_WINDOWS.ps1').read_bytes()
    assert script.startswith(b'\xef\xbb\xbf')
    assert not script.startswith(b'\xef\xbb\xbf'*2)
    assert b'DebugApk' in script and b'PUSULA_API_BASE' in script
    assert b'v10.0.1' in script

def test_native_queue_role_guard_source():
    api=(ROOT/'mobile/lib/api.dart').read_text('utf-8')
    assert '_studentOperation(method,path)' in api
    assert "item['role']!=role" in api
    assert "if(offline && _user?['role']!='student')" in api
    assert "'role':_user?['role'],'body'" in api
