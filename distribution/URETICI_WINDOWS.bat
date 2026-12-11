@echo off
setlocal
cd /d "%~dp0"
echo Pusula YKS v10.0.1 - Producer Windows installer build
 echo 1 - Offline + Online unsigned LOCAL TEST installers
 echo 2 - Offline + Online signed RELEASE installers
choice /C 12 /N /M "Secim: "
if errorlevel 2 goto signed
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0BUILD_WINDOWS.ps1" -LocalTest
goto done
:signed
set "PUSULA_BUILD_SCRIPT=%~dp0BUILD_WINDOWS.ps1"
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; & $env:PUSULA_BUILD_SCRIPT -CertificateThumbprint (Read-Host 'Code signing certificate thumbprint') -SignTool (Read-Host 'Full signtool.exe path')"
:done
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" echo Build failed. Check the error above.
pause
exit /b %RC%
