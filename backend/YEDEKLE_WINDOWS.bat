@echo off
setlocal
cd /d "%~dp0"
if "%~1"=="" (echo Kullanim: YEDEKLE_WINDOWS.bat "D:\PusulaYedek" & exit /b 2)
if not defined PUSULA_BACKUP_KEY (echo PUSULA_BACKUP_KEY tanimlanmali. & exit /b 2)
if not exist .venv\Scripts\python.exe (echo Once kurulum yapin. & exit /b 2)
.venv\Scripts\python.exe manage.py backup-encrypted --directory "%~1"
exit /b %errorlevel%
