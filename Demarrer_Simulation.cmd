@echo off
setlocal
cd /d "%~dp0"
set "VR_PYTHON=%USERPROFILE%\anaconda3\envs\tp_yolo\python.exe"
if not exist "%VR_PYTHON%" set "VR_PYTHON=python"
"%VR_PYTHON%" -B temps_reel\simuler.py %*
if errorlevel 1 (
  echo Verifiez que l'environnement Python contient OpenCV et NumPy.
  pause
  exit /b 1
)
