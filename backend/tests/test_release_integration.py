"""Static distribution checks for the consolidated source tree.

These checks do not replace `flutter analyze`, Android compilation, or device tests.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_debug_apk_allows_private_wifi_only_and_release_requires_https():
    source = (ROOT / 'mobile' / 'KUR_FLUTTER_WINDOWS.ps1').read_text('utf-8-sig')
    assert "'DebugApk'" in source
    assert "$isPrivate" in source
    assert "($a -eq 192 -and $b -eq 168)" in source
    assert "($a -eq 172 -and $b -ge 16 -and $b -le 31)" in source
    assert "Assert-ReleaseUrl -Url $ApiBase" in source
    assert "$uri.Scheme -ne 'https'" in source


def test_lan_server_launcher_does_not_modify_database():
    path = ROOT / 'backend' / 'BASLAT_LAN_TEST_WINDOWS.bat'
    launch = path.read_text('utf-8')
    assert '--host 0.0.0.0 --port 8000' in launch
    assert '.venv\\Scripts\\python.exe' in launch
    assert 'data\\lan-test.sqlite3' in launch
    for dangerous in ('del /', 'rmdir ', 'format '):
        assert dangerous not in launch.lower()


def test_invitation_is_full_screen_and_has_four_inputs():
    main = (ROOT / 'mobile' / 'lib' / 'main.dart').read_text('utf-8')
    assert 'MaterialPageRoute<String>' in main
    assert "part 'invite_activation.dart';" in main
    main = (ROOT / 'mobile' / 'lib' / 'invite_activation.dart').read_text('utf-8')
    assert 'class InviteActivationPage extends StatefulWidget' in main
    assert 'SingleChildScrollView' in main
    for identifier in ['invite-email', 'invite-code', 'invite-password', 'invite-password-confirm']:
        assert f"Key('{identifier}')" in main
    assert "widget.api.activate(" in main
    widget_test = ROOT / 'mobile' / 'test' / 'invite_activation_test.dart'
    assert "testWidgets('Activation screen" in widget_test.read_text('utf-8')


def test_windows_powershell_header_has_exactly_one_bom():
    source = (ROOT / 'mobile' / 'KUR_FLUTTER_WINDOWS.ps1').read_bytes()
    assert source.startswith(b'\xef\xbb\xbf')
    assert not source[3:].startswith(b'\xef\xbb\xbf')
    content = source.decode('utf-8-sig')
    prelude, after = content.split('[CmdletBinding()]', 1)
    assert all(not line.strip() or line.lstrip().startswith('#') for line in prelude.splitlines())
    assert after.lstrip().startswith('param(')


def test_windows_android_gradle_cross_drive_build_contract():
    script = (ROOT / 'mobile/KUR_FLUTTER_WINDOWS.ps1').read_text('utf-8-sig')
    props = (ROOT / 'mobile/android/gradle.properties').read_text('utf-8').splitlines()
    assert '$cacheDrive -ne $projectDrive' in script
    assert "$env:PUB_CACHE = Join-Path $projectRoot '.pub-cache'" in script
    assert script.index("Invoke-Flutter -Arguments @('clean')") < script.index("Invoke-Flutter -Arguments @('pub', 'get', '--enforce-lockfile')")
    assert 'kotlin.incremental=false' in props
    assert 'kotlin.compiler.execution.strategy=in-process' in props
    assert "Invoke-Flutter -Arguments @('analyze', '--no-pub')" in script
    assert "Invoke-Flutter -Arguments @('test', '--no-pub')" in script
