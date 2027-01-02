@echo off
setlocal
cd /d "%~dp0"
python -V >nul 2>&1
if errorlevel 1 (
  py -3 run.py %*
) else (
  python run.py %*
)
if errorlevel 1 (
  echo Consultez la section Depannage du README.
  pause
  exit /b 1
)
