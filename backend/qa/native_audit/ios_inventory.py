#!/usr/bin/env python3
"""Record actual native lockfiles and linked binaries, not a security clearance."""
import hashlib,json,pathlib,subprocess,sys
mobile=pathlib.Path(sys.argv[1]).resolve(); out=pathlib.Path(sys.argv[2]).resolve();out.mkdir(parents=True,exist_ok=True)
app=mobile/'build/ios/iphonesimulator/Runner.app'
if not (app/'Runner').is_file():raise SystemExit('Missing actual Runner binary')
locks=[]
for p in sorted((mobile/'ios').rglob('*')):
    if p.is_file() and p.name in {'Podfile.lock','Manifest.lock','Package.resolved'}:
        b=p.read_bytes();locks.append({'path':str(p.relative_to(mobile)),'sha256':hashlib.sha256(b).hexdigest(),'text':b.decode('utf-8')})
binaries=[]
for p in sorted(app.rglob('*')):
    if p.is_file() and not p.is_symlink():
        desc=subprocess.check_output(['file','-b',str(p)],text=True).strip()
        if 'Mach-O' in desc:
            linked=subprocess.check_output(['otool','-L',str(p)],text=True)
            binaries.append({'path':str(p.relative_to(app)),'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'file':desc,'linked':linked})
if not any(x['path']=='Runner' for x in binaries):raise SystemExit('Missing Mach-O Runner inventory')
(out/'ios-native.json').write_text(json.dumps({'status':'INVENTORY_ONLY','locks':locks,'binaries':binaries,'limits':'No lock file is not proof of no native dependencies; SDK, source-integrated plugins and static links need separate review.'},indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
