"""Inspect candidate evidence; no promotion, VEX or production acceptance."""
import json
import re
from pathlib import Path
import sys
from qa.caddy_risk.review import stream

CERT = 'github.com/smallstep/certificates'
JOSE3 = 'github.com/go-jose/go-jose/v3'
JOSE4 = 'github.com/go-jose/go-jose/v4'
CRYPTO = 'go.step.sm/crypto'
CHI = 'github.com/go-chi/chi/v5'
CADDY = 'github.com/caddyserver/caddy/v2'
CERT_SUFFIX = '20261105213751-6d5a251fbe01'
TARGETS = {'GO-2026-6810', 'GO-2026-6811', 'GO-2026-6812', 'GO-2026-6813', 'GO-2026-6824'}
ALIASES = {'GHSA-mgcc-cww5-fp2q', 'GHSA-4w3g-jfj2-cw2q', 'GHSA-vvm8-gf78-28g4', 'GHSA-6mp9-8xrw-74r4', 'GHSA-rqrp-8cg2-5958', 'CVE-2026-116587', 'CVE-2026-116585', 'CVE-2026-116586'}
HASH = re.compile(r'h1:[A-Za-z0-9+/]{43}=')

def need(ok, why):
    if not ok:
        raise ValueError(why)

def deps(text):
    lines = text.splitlines()
    need(bool(lines) and lines[0].split()[-1] == 'go1.27.5', 'Compiler mismatch')
    result = {}
    for line in lines[1:]:
        fields = line.split()
        if fields and fields[0] == '=>':
            raise ValueError('Replacement forbidden')
        if fields and fields[0] == 'dep':
            need(len(fields) == 4 and fields[1] not in result and HASH.fullmatch(fields[3]), 'Invalid or duplicate dependency')
            result[fields[1]] = tuple(fields[2:])
    need(bool(result), 'Empty dependency inventory')
    return result

def compare(old, new, pins, cert_version, sums, packages, old_modules, new_modules):
    need(cert_version.endswith(CERT_SUFFIX), 'Wrong upstream commit version')
    need(old.get(CADDY) == new.get(CADDY) and new.get(CADDY, ('',))[0] == 'v2.11.9', 'Caddy version or checksum changed')
    need(JOSE3 in old and JOSE3 not in new, 'JOSE v3 was not removed from binary')
    need(not any(p == JOSE3 or p.startswith(JOSE3+'/') for p in packages), 'JOSE v3 still imported')
    need(len(pins) == 14, 'Accepted policy count changed')
    for name, version in pins.items():
        need(name in old and old[name] == new.get(name) and old[name][0] == version, 'Accepted pin changed: '+name)
    for name, version in {CERT: cert_version, CRYPTO: 'v0.92.0', JOSE4: 'v4.1.9', CHI: 'v5.5.0'}.items():
        need(new.get(name, ('',))[0] == version, 'Candidate pin mismatch: '+name)
    for name, (version, digest) in new.items():
        need(sums.get((name, version)) == digest, 'go.sum mismatch: '+name)
    need(bool(old_modules.strip()) and sorted(old_modules.splitlines()) == sorted(new_modules.splitlines()), 'Module registry changed')
    return {'added': {k:new[k] for k in sorted(new.keys()-old.keys())}, 'removed': {k:old[k] for k in sorted(old.keys()-new.keys())},
            'changed': {k:{'old':old[k],'new':new[k]} for k in sorted(old.keys() & new.keys()) if old[k]!=new[k]}, 'unchanged':sum(old[k]==new[k] for k in old.keys() & new.keys())}

def scan(text, mode):
    records = stream(text)
    config = [o['config'] for o in records if 'config' in o]
    need(len(config)==1 and config[0].get('scan_mode')==mode and config[0].get('scanner_version')=='v1.11.0' and config[0].get('scan_level')=='symbol' and config[0].get('db_last_modified'), 'Scanner metadata mismatch')
    need(any('SBOM' in o for o in records), 'Missing scanner SBOM')
    entries = {o['osv']['id']:o['osv'] for o in records if 'osv' in o}
    findings = [o['finding'] for o in records if 'finding' in o]
    need(all(f.get('osv') in entries and f.get('trace') for f in findings), 'Malformed finding')
    ids = {i for i,o in entries.items() if i in TARGETS or set(o.get('aliases',[])) & ALIASES}
    found = sorted({f['osv'] for f in findings})
    return {'config':config[0], 'advisory_count':len(entries),'finding_count':len(findings),'finding_ids':found, 'target_advisories':sorted(ids), 'target_findings':sorted(ids & set(found)), 'coverage_missing':sorted(TARGETS-ids)}

def main(out, policy):
    get=lambda n:(out/n).read_text(encoding='utf-8')
    pins={}
    for line in policy.read_text().splitlines():
        name,_,target=line.split(); need(name not in pins,'Duplicate policy pin');pins[name]=target
    sums={}
    for line in get('candidate-go.sum.txt').splitlines():
        name,version,digest=line.split()
        if version.endswith('/go.mod'): continue
        need((name,version) not in sums and HASH.fullmatch(digest), 'Invalid go.sum record');sums[name,version]=digest
    packages={o['ImportPath'] for o in stream(get('candidate-package-graph.json'))}
    need(bool(packages),'Empty package graph')
    need(get('baseline-before.txt') == get('baseline-after.txt') and get('baseline-before.txt').count(': OK')==6, 'Baseline check mismatch')
    need(get('candidate-stage.txt').strip()=='completed exit=0','Collection not completed')
    cert=get('cert-version.txt').strip()
    download=json.loads(get('cert-download.json'))
    need(download.get('Path')==CERT and download.get('Version')==cert and download.get('Sum')==sums.get((CERT,cert)), 'Certificate module resolution mismatch')
    diff=compare(deps(get('baseline-buildinfo.txt')),deps(get('candidate-buildinfo.txt')),pins,cert,sums,packages,get('baseline-modules.txt'),get('candidate-modules.txt'))
    source=scan(get('source-scan.jsonl'),'source');binary=scan(get('binary-scan.jsonl'),'binary')
    report={'status':'CANDIDATE_EVIDENCE_ONLY_MANUAL_REVIEW_REQUIRED','production_acceptance':False,'vex_issued':False,'candidate_promoted':False,'compiled_dependency_diff':diff,'source':source,'binary':binary}
    (out/'migration-review.json').write_text(json.dumps(report,indent=2)+'\n')
    need(not source['target_findings'] and not binary['target_findings'], 'Target advisory still reported')

if __name__=='__main__':
    main(Path(sys.argv[1]),Path(sys.argv[2]))
