@echo off
setlocal EnableExtensions DisableDelayedExpansion
title Pusula YKS v10.0.1 PREMIUM - Android APK
pushd "%~dp0" || goto :path_error
if not exist "KUR_FLUTTER_WINDOWS.ps1" goto :missing
if not exist "pubspec.yaml" goto :missing
if not exist "lib\main.dart" goto :missing
where powershell.exe >nul 2>&1 || goto :no_ps

echo ====================================================
echo  PUSULA YKS v10.0.1 PREMIUM - ANDROID APK OLUSTURMA
echo ====================================================
echo  1 - Fiziksel telefon icin dinamik sunuculu APK (Debug)
echo  2 - Android emulator icin test APK (Debug)
echo  3 - HTTPS sunucu icin imzali APK (Release)
echo.
choice /C 123 /N /M "Seciminiz [1/2/3]: "
if errorlevel 255 goto :failed
if errorlevel 3 goto :release
if errorlevel 2 goto :emulator
if errorlevel 1 goto :phone
goto :failed

:phone
set "PUSULA_BUILD_MODE=DebugApk"
set "PUSULA_BUILD_TARGET=phone"
echo.
echo Bilgisayarin IPv4 adresini asagidaki listeden bulun.
ipconfig
echo HTTPS / Tailscale veya guvenilir yerel ag kullanin.
echo Sunucu daha sonra APK icinden degistirilebilir.
echo Sunucu telefondan erisilebilir olmalidir. HTTP sadece test icindir.
goto :build

:emulator
set "PUSULA_BUILD_MODE=DebugApk"
set "PUSULA_BUILD_TARGET=emulator"
goto :build

:release
set "PUSULA_BUILD_MODE=ReleaseApk"
set "PUSULA_BUILD_TARGET=release"
echo Uretim icin HTTPS ve android\key.properties gereklidir.
goto :build

:build
set "PUSULA_BUILD_SCRIPT=%CD%\KUR_FLUTTER_WINDOWS.ps1"
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; try { $mode=$env:PUSULA_BUILD_MODE; if($env:PUSULA_BUILD_TARGET -eq 'emulator'){ $api='http://10.0.2.2:8000' } elseif($env:PUSULA_BUILD_TARGET -eq 'phone'){ $api=(Read-Host 'Varsayilan sunucu (HTTPS veya test IP)').Trim(); if(-not $api){throw 'Sunucu adresi girilmelidir.'}; $u=[Uri]$api; if($u.Host -eq '10.0.2.2' -or $u.IsLoopback){throw 'Telefon icin bilgisayarin yerel ag IP adresini girin.'} } else { $api=(Read-Host 'Gercek HTTPS sunucu adresi').Trim(); if(-not $api){throw 'Sunucu adresi girilmelidir.'} }; & $env:PUSULA_BUILD_SCRIPT -Mode $mode -ApiBase $api; if(-not $?){exit 1}; exit 0 } catch { Write-Host $_.Exception.Message -ForegroundColor Red; exit 1 }"
if errorlevel 1 goto :failed
set "APK=build\app\outputs\flutter-apk\app-debug.apk"
if "%PUSULA_BUILD_MODE%"=="ReleaseApk" set "APK=build\app\outputs\flutter-apk\app-release.apk"
if not exist "%APK%" goto :failed
for %%F in ("%APK%") do echo APK: %%~fF
echo.
echo APK olusturuldu.
start "" explorer.exe /select,"%CD%\%APK%"
popd
pause
exit /b 0

:missing
echo HATA: Bu BAT dosyasini v10.0.1 paketinin mobile klasorune koyun.
goto :failed
:no_ps
echo HATA: Windows PowerShell bulunamadi.
goto :failed
:failed
echo.
echo APK olusturulamadi. Yukaridaki hata mesajini kontrol edin.
popd
pause
exit /b 1
:path_error
echo HATA: Proje klasoru acilamadi.
pause
exit /b 1
