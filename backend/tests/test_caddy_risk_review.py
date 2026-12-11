import importlib.util
import json
from pathlib import Path
import pytest
P = Path(__file__).resolve().parents[1] / "qa/caddy_risk/review.py"
spec = importlib.util.spec_from_file_location("caddy_risk_review", P)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
CONFIG = {"config": {"scanner_version": "v1.11.0"}}
OSV = {"osv": {"id": "GO-example", "aliases": ["CVE-2026-116587"]}}
def encode(*objects):
    return "\n".join(json.dumps(o, indent=2) for o in objects)
def test_multiline_stream():
    assert m.stream(encode(CONFIG, OSV)) == [CONFIG, OSV]
def test_detected():
    r = m.review(encode(CONFIG, OSV, {"finding": {"osv": "GO-example", "trace": [{"module": "example"}]}}), "source")
    assert r["targets"]["CVE-2026-116587"]["status"] == "FINDING_REVIEW_REQUIRED"
def test_missing_advisory_not_clean():
    assert m.review(encode(CONFIG), "source")["targets"]["CVE-2026-116587"]["status"] == "ADVISORY_NOT_OBSERVED_COVERAGE_UNKNOWN"
def test_no_finding_not_safe():
    assert m.review(encode(CONFIG, OSV), "binary")["targets"]["CVE-2026-116587"]["status"] == "NO_MATCHING_FINDING_NOT_PROOF_OF_SAFETY"
@pytest.mark.parametrize("bad", ["", "{}", "[]", "{", encode(CONFIG, CONFIG), encode(CONFIG, {"finding": {"osv": "unknown"}})])
def test_reject_invalid(bad):
    with pytest.raises(ValueError):
        m.review(bad, "source")
