@echo off
setlocal
cd /d "%~dp0"
set PUSULA_ENV=development
set PUSULA_COOKIE_SECURE=0
if not exist ".venv\Scripts\python.exe" (
  echo Pusula Python ortami bulunamadi. Once BASLAT_WINDOWS.bat dosyasini calistirin.
  pause
  exit /b 1
)
echo.
echo Pusula YKS v10.0.1 - Local WiFi PHONE TEST only
echo Previous backend window must be closed before running this file.
echo Server listens on all local network interfaces, port 8000.
echo Use trusted PRIVATE WiFi only. No real student information during testing.
echo DO NOT expose port 8000 to the Internet/router forwarding.
set "PUSULA_DB_PATH=%~dp0data\lan-test.sqlite3"
echo Dedicated test database: %PUSULA_DB_PATH%
.venv\Scripts\python.exe qa\dependency_lock.py verify runtime
if errorlevel 1 (pause & exit /b 1)
.venv\Scripts\python.exe manage.py has-coach
if errorlevel 1 (
  echo Create a dedicated test coach with synthetic information.
  .venv\Scripts\python.exe manage.py create-coach
  if errorlevel 1 (pause & exit /b 1)
)
echo.
.venv\Scripts\python.exe -m uvicorn server.app:app --host 0.0.0.0 --port 8000
if errorlevel 1 pause
