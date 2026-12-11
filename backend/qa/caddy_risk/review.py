"""Validate govulncheck JSON streams; never issue a VEX or production acceptance."""
import json
from pathlib import Path
import sys
TARGETS = {
    "CVE-2026-116587": "GHSA-mgcc-cww5-fp2q",
    "CVE-2026-116585": "GHSA-4w3g-jfj2-cw2q",
    "CVE-2026-116586": "GHSA-vvm8-gf78-28g4",
}
def stream(text):
    decoder = json.JSONDecoder()
    result = []
    i = 0
    while i < len(text):
        if text[i].isspace():
            i += 1
            continue
        obj, i = decoder.raw_decode(text, i)
        if not isinstance(obj, dict):
            raise ValueError("Expected JSON object")
        result.append(obj)
    if not result:
        raise ValueError("Empty stream")
    return result

def review(text, mode):
    objects = stream(text)
    configs = [o["config"] for o in objects if "config" in o]
    if len(configs) != 1 or not configs[0].get("scanner_version"):
        raise ValueError("Missing scanner config")
    entries = {o["osv"]["id"]: o["osv"] for o in objects if "osv" in o}
    findings = [o["finding"] for o in objects if "finding" in o]
    if any(f.get("osv") not in entries for f in findings):
        raise ValueError("Finding without advisory")
    summary = {}
    for cve, ghsa in TARGETS.items():
        matches = sorted(k for k, o in entries.items() if {cve, ghsa} & ({k} | set(o.get("aliases", []))))
        traces = [f.get("trace", []) for f in findings if f.get("osv") in matches]
        summary[cve] = {"advisory_ids": matches, "traces": traces,
            "status": "FINDING_REVIEW_REQUIRED" if traces else "NO_MATCHING_FINDING_NOT_PROOF_OF_SAFETY" if matches else "ADVISORY_NOT_OBSERVED_COVERAGE_UNKNOWN"}
    return {"mode": mode, "config": configs[0], "advisory_count": len(entries), "finding_count": len(findings), "targets": summary}

def main(out):
    report = {"status": "MANUAL_RISK_REVIEW_REQUIRED", "production_acceptance": False,
              "vex_issued": False, "source": review((out / "source-scan.jsonl").read_text(), "source"),
              "binary": review((out / "binary-scan.jsonl").read_text(), "binary")}
    (out / "reachability-review.json").write_text(json.dumps(report, indent=2) + "\n")
if __name__ == "__main__":
    main(Path(sys.argv[1]))
