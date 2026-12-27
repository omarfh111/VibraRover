@echo off
setlocal
cd /d "%~dp0"
set "VR_WORLD=%~dp0simulation\worlds\VibraRover_Six_Blocs.wbt"
if defined WEBOTS_HOME call :chercher "%WEBOTS_HOME%"
if not defined VR_WEBOTS call :chercher "%ProgramFiles%\Webots"
if not defined VR_WEBOTS call :chercher "%ProgramFiles%\Cyberbotics\Webots"
if not defined VR_WEBOTS call :chercher "%~dp0..\.validation\webots-runtime"
if not defined VR_WEBOTS for /f "delims=" %%i in ('where webots.exe 2^>nul') do if not defined VR_WEBOTS set "VR_WEBOTS=%%i"
if not defined VR_WEBOTS (
    echo Webots est introuvable. Definissez WEBOTS_HOME ou ouvrez le monde depuis Webots.
    pause
    exit /b 1
)
if exist "%USERPROFILE%\anaconda3\envs\tp_yolo\python.exe" set "PATH=%USERPROFILE%\anaconda3\envs\tp_yolo;%PATH%"
if exist "%~dp0..\.validation\litert\ai_edge_litert" set "PYTHONPATH=%~dp0..\.validation\litert;%PYTHONPATH%"
"%VR_WEBOTS%" --mode=realtime "%VR_WORLD%"
exit /b %ERRORLEVEL%

:chercher
for %%i in ("%~1\msys64\ucrt64\bin\webots.exe" "%~1\msys64\mingw64\bin\webots.exe" "%~1\webots.exe") do if not defined VR_WEBOTS if exist "%%~i" set "VR_WEBOTS=%%~i"
exit /b 0
