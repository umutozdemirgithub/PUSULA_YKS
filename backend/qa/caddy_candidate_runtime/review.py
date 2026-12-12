"""Evidence checks for exact isolated candidate. No automatic promotion."""
import json
import re
import sys
from pathlib import Path

EXPECTED = 'a480f722a09eede7c5d1800b783318f6ba3185f1f87ef79e2583c72b0ba4d15c'
PINS = {'busybox':'1.37.0-r32','busybox-binsh':'1.37.0-r32','ssl_client':'1.37.0-r32','libcrypto3':'3.5.10-r0','libssl3':'3.5.10-r0','zlib':'1.4-r0'}

def need(ok, why):
    if not ok: raise ValueError(why)

def review(out, *, mode="candidate"):
    need(mode in ("candidate", "production"), "Invalid evidence mode")
    get=lambda n:(out/n).read_text(encoding='utf-8')
    need(get('binary.sha256').strip()==EXPECTED and get('running-binary.sha256').split()[0]==EXPECTED,'Wrong candidate binary')
    image=json.loads(get('image-inspect.json'))[0]['Id']
    need(bool(re.fullmatch(r'sha256:[0-9a-f]{64}',image)), 'Invalid image identity')
    log=get('compose-acceptance.log')
    need(f'PASS {mode} running image: {image}; binary: {EXPECTED}' in log and 'PASS local Caddy TLS' in log and 'PASS non-root backup service' in log,'Candidate Compose acceptance absent')
    rows=[line.split() for line in get('apk-inventory.txt').splitlines()]
    for name,ver in PINS.items(): need([r for r in rows if r and r[0]==name]==[[name,ver]],'Alpine pin mismatch: '+name)
    cap=get('original-capability.txt').strip()
    need(cap in ('','cap_net_bind_service=p','cap_net_bind_service=ep'),'Unexpected capability')
    actual=get('final-capability.txt').split()
    need((actual==['/usr/bin/caddy',cap] if cap else not actual),'Capability mismatch')
    r=json.loads(get('trivy-vulnerabilities.json')); sb=json.loads(get('container.cdx.json'))
    need(r.get('Metadata',{}).get('ImageID')==image,'Trivy image identity mismatch')
    results=r.get('Results') or []
    need(any(x.get('Class')=='os-pkgs' and x.get('Packages') for x in results),'No OS package evidence')
    go=[x for x in results if x.get('Type')=='gobinary' and x.get('Packages')]
    need(bool(go),'Missing Go binary inventory')
    need(len(go)==1 and go[0].get('Target')=='usr/bin/caddy','Unexpected Go binary target')
    pkgs=[p for x in go for p in x['Packages']]
    buildinfo=(Path(__file__).resolve().parent/'locks'/'buildinfo.txt').read_text(encoding='utf-8')
    deps=[tuple(line.split()[1:3]) for line in buildinfo.splitlines() if line.split() and line.split()[0]=='dep']
    expected=set(deps)|{('stdlib','v1.27.5'),('pusula.local/caddy-build',None)}
    actual=[(p.get('Name'),p.get('Version')) for p in pkgs]
    need(len(deps)==147 and len(set(deps))==147 and len(actual)==len(expected) and set(actual)==expected,'Trivy Go inventory mismatch')
    need(any(p.get('Name')=='github.com/go-jose/go-jose/v4' and p.get('Version','').removeprefix('v')=='4.1.9' for p in pkgs),'Missing target JOSE v4')
    need(not any(p.get('Name')=='github.com/go-jose/go-jose/v3' for p in pkgs),'JOSE v3 still in scanned binary')
    need(sb.get('bomFormat')=='CycloneDX' and sb.get('components'),'Missing SBOM')
    hits=[v for x in results for v in x.get('Vulnerabilities') or []]
    return {'status':'CANDIDATE_RUNTIME_EVIDENCE_ONLY','image':image,'binary_sha256':EXPECTED,'go_inventory_count':len(actual),'finding_count':len(hits),'finding_ids':sorted({v['VulnerabilityID'] for v in hits}),'by_severity':{s:sum(v.get('Severity')==s for v in hits) for s in ('UNKNOWN','LOW','MEDIUM','HIGH','CRITICAL')},'production_acceptance':False,'candidate_promoted':False,'risk_exceptions':False}

if __name__=='__main__':
    out=Path(sys.argv[1]); (out/'candidate-runtime-review.json').write_text(json.dumps(review(out),indent=2)+'\n')
