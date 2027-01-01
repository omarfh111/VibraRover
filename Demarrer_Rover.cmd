@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0"
set "VR_PYTHON=.camera-env\Scripts\python.exe"
if not exist "%VR_PYTHON%" set "VR_PYTHON=python"
"%VR_PYTHON%" -B temps_reel\rover.py
if errorlevel 1 pause
