@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
where py >nul 2>nul
if errorlevel 1 goto usepython
py -3.12 -c "import sys" >nul 2>nul
if errorlevel 1 goto usepython
py -3.12 launch.py %*
exit /b %errorlevel%
:usepython
where python >nul 2>nul
if errorlevel 1 (
  echo Install Python 3.12 from python.org and enable Add Python to PATH.
  exit /b 1
)
python launch.py %*
exit /b %errorlevel%
