# Producer release only. Existing Android debug BAT remains available inside source.
[CmdletBinding()]
param([Parameter(Mandatory=$true)][string]$ApiBase,[string]$ApkSigner='')
$ErrorActionPreference='Stop';Set-StrictMode -Version Latest
$source=Split-Path -Parent $PSScriptRoot;$release=Split-Path -Parent $source;$mobile=Join-Path $source 'mobile'
if(-not(Test-Path -LiteralPath (Join-Path $mobile 'android\key.properties') -PathType Leaf)){throw 'Configure android/key.properties and a privately held release keystore first.'}
if(-not $ApkSigner){
    $sdk=$env:ANDROID_SDK_ROOT;if(-not $sdk){$sdk=$env:ANDROID_HOME};if(-not $sdk){$sdk=Join-Path $env:LOCALAPPDATA 'Android\sdk'}
    $found=Get-ChildItem -LiteralPath (Join-Path $sdk 'build-tools') -Filter 'apksigner.bat' -File -Recurse | Sort-Object FullName -Descending | Select-Object -First 1
    if($found){$ApkSigner=$found.FullName}
}
if(-not $ApkSigner -or -not(Test-Path -LiteralPath $ApkSigner -PathType Leaf)){throw 'Android SDK apksigner.bat missing; specify -ApkSigner.'}
& (Join-Path $mobile 'KUR_FLUTTER_WINDOWS.ps1') -Mode ReleaseApk -ApiBase $ApiBase -Obfuscate
if(-not $?){throw 'Flutter build failed.'}
$apk=Join-Path $mobile 'build\app\outputs\flutter-apk\app-release.apk'
if(-not(Test-Path -LiteralPath $apk -PathType Leaf)){throw 'Release APK missing.'}
& $ApkSigner verify --verbose --print-certs $apk
if($LASTEXITCODE -ne 0){throw 'APK signature verification failed.'}
$folder=Join-Path $release 'Android';$null=New-Item -ItemType Directory -Force -Path $folder
Copy-Item -LiteralPath $apk -Destination (Join-Path $folder 'android_mobil_uygulama.apk') -Force
Get-FileHash -Algorithm SHA256 -LiteralPath (Join-Path $folder 'android_mobil_uygulama.apk')
Write-Host 'Release APK produced; device and server acceptance still required.' -ForegroundColor Green
