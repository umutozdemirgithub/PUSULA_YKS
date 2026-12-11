# Windows 11 x64 producer build. No installation dependencies are downloaded by end users.
[CmdletBinding()]
param([ValidateSet('Both','Offline','Online')][string]$Mode='Both',
      [string]$PythonVersion='3.13', [string]$Iscc='',
      [string]$SignTool='', [string]$CertificateThumbprint='',
      [switch]$LocalTest)
$ErrorActionPreference='Stop';Set-StrictMode -Version Latest
# Python subprocesses use UTF-8 regardless of the Windows ANSI code page.
$env:PYTHONUTF8='1'
$source=Split-Path -Parent $PSScriptRoot
$release=Split-Path -Parent $source
function Run([string]$Exe,[string[]]$Argv) {
    & $Exe @Argv
    if($LASTEXITCODE -ne 0){throw "Command failed: $Exe ($LASTEXITCODE)"}
}
if (-not $Iscc) {
    $cmd=Get-Command ISCC.exe -ErrorAction SilentlyContinue
    if($cmd){$Iscc=$cmd.Source}else{$Iscc=Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6\ISCC.exe'}
}
if(-not(Test-Path -LiteralPath $Iscc -PathType Leaf)){throw 'Install Inno Setup 6 on the producer PC, or pass -Iscc.'}
if(-not $LocalTest){
    if($CertificateThumbprint -notmatch '^[A-Fa-f0-9]{40}$'){throw 'Release requires a code-signing certificate thumbprint. Use -LocalTest only for pilot EXEs.'}
    if(-not $SignTool){$cmd=Get-Command signtool.exe -ErrorAction SilentlyContinue;if($cmd){$SignTool=$cmd.Source}}
    if(-not $SignTool -or -not(Test-Path -LiteralPath $SignTool -PathType Leaf)){throw 'Provide Windows SDK signtool.exe via -SignTool.'}
}
$stage=Join-Path $env:SystemDrive ('PusulaBuild\v10_'+[Guid]::NewGuid().ToString('N'))
$null=New-Item -ItemType Directory -Path $stage
try {
    # The source folder contains spaces and may contain non-ASCII chars; stage on a simple path.
    $pyLauncher=(Get-Command py.exe -ErrorAction Stop).Source
    Run $pyLauncher @("-$PythonVersion",(Join-Path $PSScriptRoot 'stage_sources.py'),$source,$stage)
    Run $pyLauncher @("-$PythonVersion",'-m','venv',(Join-Path $stage 'venv'))
    $py=Join-Path $stage 'venv\Scripts\python.exe'
    Run $py @('-c','import sys; sys.exit(int(sys.maxsize.bit_length()!=63))')
    Run $py @((Join-Path $stage 'backend\qa\dependency_lock.py'),'install','desktop')
    $modes=if($Mode -eq 'Both'){@('Offline','Online')}else{@($Mode)}
    if('Offline' -in $modes){
        Run $py @('-m','pip','check')
        Push-Location (Join-Path $stage 'backend')
        try {Run $py @('qa/verify_dependencies.py','requirements-dev.txt');Run $py @('-m','pytest','-q','tests','../distribution/tests')} finally {Pop-Location}
    }
    $dist=Join-Path $stage 'dist';$output=Join-Path $stage 'output';$null=New-Item -ItemType Directory -Path $output
    Push-Location $stage
    try {
        foreach($m in $modes){
            $name="Pusula_YKS_$m"
            $argv=@('-m','PyInstaller','--noconfirm','--clean','--onedir','--windowed','--name',$name,'--distpath',$dist,'--workpath',(Join-Path $stage 'work'),'--specpath',$stage,'--icon',(Join-Path $stage 'distribution\windows\pusula.ico'),'--version-file',(Join-Path $stage 'distribution\windows\version_info.txt'))
            if($m -eq 'Offline'){
                $argv+=@('--paths',(Join-Path $stage 'backend'),'--add-data',((Join-Path $stage 'backend\static')+';static'),'--collect-submodules','server','--collect-submodules','uvicorn','--collect-all','reportlab','--collect-all','tzdata','--hidden-import','argon2','--hidden-import','cryptography','--collect-submodules','pystray')
            }
            $entry=Join-Path $stage ('distribution\windows\'+$m.ToLowerInvariant()+'_launcher.py')
            if(-not(Test-Path -LiteralPath $entry -PathType Leaf)){throw "Launcher source missing: $entry"}
            $argv+= $entry
            Run $py $argv
            $exe=Join-Path $dist "$name\$name.exe"
            if(-not(Test-Path -LiteralPath $exe -PathType Leaf)){throw 'Frozen launcher missing.'}
            if(-not $LocalTest){Run $SignTool @('sign','/sha1',$CertificateThumbprint,'/fd','SHA256','/tr','http://timestamp.digicert.com','/td','SHA256',$exe);Run $SignTool @('verify','/pa',$exe)}
            Run $Iscc @("/DMode=$m","/DDistRoot=$dist","/O$output",(Join-Path $stage 'distribution\windows\setup.iss'))
            $installer=Join-Path $output "${name}_Setup.exe"
            if(-not(Test-Path -LiteralPath $installer -PathType Leaf)){throw 'Installer output missing.'}
            if(-not $LocalTest){Run $SignTool @('sign','/sha1',$CertificateThumbprint,'/fd','SHA256','/tr','http://timestamp.digicert.com','/td','SHA256',$installer);Run $SignTool @('verify','/pa',$installer)}
        }
        # Publish only after all requested builds succeed. Local-test files never masquerade as release builds.
        foreach($m in $modes){
            $folder=if($LocalTest){Join-Path $source 'LOCAL_TEST_OUTPUT'}elseif($m -eq 'Offline'){Join-Path $release 'OFFLine'}else{Join-Path $release 'ONLine'}
            $null=New-Item -ItemType Directory -Force -Path $folder
            $file="Pusula_YKS_${m}_Setup.exe"
            Copy-Item -LiteralPath (Join-Path $output $file) -Destination (Join-Path $folder $file) -Force
            Get-FileHash -Algorithm SHA256 -LiteralPath (Join-Path $folder $file)
        }
        Run $py @('-m','pip','freeze')
    } finally {Pop-Location}
    Write-Host 'Build completed. Clean-machine installation and runtime acceptance still required.' -ForegroundColor Green
} catch {
    Write-Host "Build failed. Stage preserved for diagnosis: $stage" -ForegroundColor Red
    throw
}
# Stage contains no academic data or credentials. Remove only our unique staging directory.
Remove-Item -LiteralPath $stage -Recurse -Force
