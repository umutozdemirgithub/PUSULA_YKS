#!/usr/bin/env python3
import hashlib,json,os,pathlib,subprocess,sys,datetime
root=pathlib.Path(__file__).resolve().parents[3]
out=pathlib.Path(sys.argv[1]).resolve();out.mkdir(parents=True,exist_ok=True)
if len(sys.argv)>2 and sys.argv[2]=='verify':
    seen=set()
    for line in (root/'MANIFEST_SHA256.txt').read_text(encoding='utf-8').splitlines():
        h,n=line.split('  ',1); assert n.startswith('Kaynak Kodlar/');n=n.removeprefix('Kaynak Kodlar/'); assert n not in seen and hashlib.sha256((root/n).read_bytes()).hexdigest()==h,n;seen.add(n)
    tracked=set(subprocess.check_output(['git','ls-files','-z'],cwd=root).decode().strip('\0').split('\0'));assert tracked==seen|{'MANIFEST_SHA256.txt'}
    (out/'source.json').write_text(json.dumps({'commit':subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip(),'tree':subprocess.check_output(['git','rev-parse','HEAD^{tree}'],cwd=root,text=True).strip(),'manifest_count':len(seen),'manifest_sha256':hashlib.sha256((root/'MANIFEST_SHA256.txt').read_bytes()).hexdigest(),'run_id':os.getenv('GITHUB_RUN_ID'),'attempt':os.getenv('GITHUB_RUN_ATTEMPT'),'utc':datetime.datetime.now(datetime.timezone.utc).isoformat()},indent=2)+'\n')
else:
    assert (out/'source.json').is_file(),'Missing source provenance'
    (out/'SHA256SUMS.txt').write_text(''.join(hashlib.sha256(p.read_bytes()).hexdigest()+'  '+p.relative_to(out).as_posix()+'\n' for p in sorted(out.rglob('*')) if p.is_file() and p.name!='SHA256SUMS.txt'),encoding='utf-8')
