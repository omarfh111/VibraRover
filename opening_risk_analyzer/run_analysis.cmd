@echo off
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0"
set "PY=..\Damacia\PC\.camera-env\Scripts\python.exe"
if not exist "%PY%" (
    echo Error: ..\Damacia\PC\.camera-env not found. Run ..\Damacia\PC\1-Setup.cmd first.
    pause
    exit /b 1
)
set "IMG=%~1"
if "%IMG%"=="" set /p "IMG=Drag and drop an image path here and press Enter: "
set "IMG=%IMG:"=%"
if "%IMG%"=="" exit /b 1
"%PY%" -B analyze_image.py "%IMG%"
pause
