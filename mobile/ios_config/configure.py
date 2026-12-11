"""Apply Pusula overlay to Flutter-generated iOS runner."""
import plistlib, re, shutil
from pathlib import Path
root=Path(__file__).resolve().parents[1]
runner=root/'ios'/'Runner'
p=runner/'Info.plist'
with p.open('rb') as f: info=plistlib.load(f)
info.update(CFBundleDisplayName='Pusula YKS', NSCameraUsageDescription='Hata defterine soru fotoğrafı eklemek için kamera kullanılır.', NSPhotoLibraryUsageDescription='Hata defterine soru görseli seçmek için fotoğraf kitaplığı kullanılır.', BGTaskSchedulerPermittedIdentifiers=['app.pusulayks.mobile.student-sync'], UIBackgroundModes=['fetch'])
with p.open('wb') as f: plistlib.dump(info,f,sort_keys=False)
shutil.copyfile(root/'ios_config'/'AppDelegate.swift',runner/'AppDelegate.swift')
pbx=root/'ios'/'Runner.xcodeproj'/'project.pbxproj'
s=pbx.read_text(encoding='utf-8');s=re.sub(r'IPHONEOS_DEPLOYMENT_TARGET = ([0-9.]+);', lambda m: 'IPHONEOS_DEPLOYMENT_TARGET = '+(m[1] if tuple(map(int,m[1].split('.'))) >= (14,0) else '14.0')+';',s);pbx.write_text(s, encoding='utf-8')
print('iOS overlay applied. Xcode signing/device acceptance still required.')
