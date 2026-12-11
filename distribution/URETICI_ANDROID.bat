@echo off
setlocal
set "PUSULA_ANDROID_SCRIPT=%~dp0BUILD_ANDROID.ps1"
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; & $env:PUSULA_ANDROID_SCRIPT -ApiBase (Read-Host 'Gercek HTTPS sunucu adresi')"
set "RC=%ERRORLEVEL%"
pause
exit /b %RC%
