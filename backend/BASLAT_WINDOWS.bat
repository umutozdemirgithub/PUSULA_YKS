@echo off
setlocal
cd /d "%~dp0"
set PUSULA_ENV=development
set PUSULA_COOKIE_SECURE=0
if not exist .venv\Scripts\python.exe (
  py -3.13 -m venv .venv
  if not exist .venv\Scripts\python.exe (echo Python 3 bulunamadi & pause & exit /b 1)
)
.venv\Scripts\python.exe qa\dependency_lock.py verify runtime
if errorlevel 1 (
  .venv\Scripts\python.exe qa\dependency_lock.py install runtime
  if errorlevel 1 (pause & exit /b 1)
)
.venv\Scripts\python.exe manage.py has-coach
if errorlevel 1 (
 echo Ilk koc hesabi olusturulacak.
 .venv\Scripts\python.exe manage.py create-coach
 if errorlevel 1 (pause & exit /b 1)
)
echo.
echo Bilgisayar: http://127.0.0.1:8000
echo Telefonun da baglanabilmesi icin once README'deki ag ve HTTPS notlarini okuyun.
.venv\Scripts\python.exe -m uvicorn server.app:app --host 127.0.0.1 --port 8000
pause
