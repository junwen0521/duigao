@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PY="
if exist "%LocalAppData%\Programs\Python\Python313\pythonw.exe" set "PY=%LocalAppData%\Programs\Python\Python313\pythonw.exe"
if not defined PY if exist "%LocalAppData%\Programs\Python\Python312\pythonw.exe" set "PY=%LocalAppData%\Programs\Python\Python312\pythonw.exe"
if not defined PY if exist "%LocalAppData%\Programs\Python\Python311\pythonw.exe" set "PY=%LocalAppData%\Programs\Python\Python311\pythonw.exe"
if not defined PY if exist "%LocalAppData%\Programs\Python\Python310\pythonw.exe" set "PY=%LocalAppData%\Programs\Python\Python310\pythonw.exe"
if not defined PY (
  where py >nul 2>&1 && set "PY=py"
)
if not defined PY set "PY=pythonw"
if exist "%~dp0對稿.py" (
  if /I "%PY%"=="py" (
    start "" py -3 "%~dp0對稿.py" %*
  ) else (
    start "" "%PY%" "%~dp0對稿.py" %*
  )
  exit /b 0
)
echo 找不到 Python，沒辦法打開對稿。
pause
