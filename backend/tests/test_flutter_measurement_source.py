"""Static regression guard. Flutter analyzer is required for full validation."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

def test_measurement_verification_displays_the_approved_evidence():
    src = (ROOT / 'mobile/lib/measurement_ui.dart').read_text(encoding='utf-8')
    assert "approvedEvidence.contains(t['id'])" in src
    assert "firstAssessmentId" in src and "secondAssessmentId" in src

def test_measurement_widget_uses_package_imports():
    src = (ROOT / 'mobile/test/measurement_widget_test.dart').read_text(encoding='utf-8')
    assert "import 'package:pusula_yks_mobile/api.dart';" in src
    assert "import 'package:pusula_yks_mobile/measurement_ui.dart';" in src
    assert "import '../lib/" not in src
