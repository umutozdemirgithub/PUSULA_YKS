"""RC23 default proxy evidence; this is not S002 or production acceptance."""
import json
import sys
from pathlib import Path
try:
    from .review import review, need
except ImportError:
    from review import review, need

IMAGE = "pusula-caddy:2.11.9-alpine-go1.27.5-jose-locked-rc23"
LOCKS = Path(__file__).resolve().parent / "locks"

def verify(out):
    get=lambda n: (out/n).read_text(encoding="utf-8")
    proxy=json.loads(get("compose-config.json"))["services"]["proxy"]
    need(proxy["image"]==IMAGE and proxy.get("platform")=="linux/amd64" and proxy.get("pull_policy")=="build", "Wrong default proxy image/platform/pull policy")
    build=proxy.get("build") or {}
    need(build.get("dockerfile")=="Dockerfile.caddy" and build.get("target")=="caddy-jose-runtime", "Wrong default proxy build target")
    for name in ("buildinfo.txt", "modules.txt"):
        need((out/name).read_bytes()==(LOCKS/name).read_bytes(), "Exact lock mismatch: "+name)
    r=review(out, mode="production")
    scanned=json.loads(get("trivy-vulnerabilities.json"))
    results=scanned["Results"]
    os=[x for x in results if x.get("Class")=="os-pkgs" and x.get("Type")=="alpine"]
    need(len(os)==1 and len(results)==2, "Unexpected scanned OS or binary target")
    rows=[tuple(line.split()) for line in get("apk-inventory.txt").splitlines()]
    pkgs=[(p["Name"],p["Version"]) for p in os[0]["Packages"]]
    need(len(rows)==len(set(rows))==len(pkgs)==len(set(pkgs)) and set(rows)==set(pkgs) and len(rows)==32, "Alpine inventory mismatch")
    image=json.loads(get("image-inspect.json"))[0]
    need(image.get("Architecture")=="amd64" and image.get("Os")=="linux", "Wrong image architecture")
    r.pop("candidate_promoted")
    r.update(status="DEFAULT_PROXY_EVIDENCE_ONLY", alpine_inventory_count=len(rows), candidate_promoted_in_source=True, production_acceptance=False)
    return r

if __name__=="__main__":
    out=Path(sys.argv[1]); result=verify(out)
    (out/"default-proxy-review.json").write_text(json.dumps(result,indent=2)+"\n")
    need(result["finding_count"]==0,"Caddy findings require review; no automatic risk exception")
