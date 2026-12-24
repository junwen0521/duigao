@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PY=%LocalAppData%\Programs\Python\Python312\pythonw.exe"
if not exist "%PY%" set "PY=%LocalAppData%\Programs\Python\Python312\python.exe"
if not exist "%PY%" set "PY=pythonw"
if exist "%PY%" (
  start "" "%PY%" "%~dp0對稿.py" %*
  exit /b 0
)
echo 找不到 Python，沒辦法打開對稿。
pause
