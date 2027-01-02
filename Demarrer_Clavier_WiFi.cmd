@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoProfile -STA -File "%~dp0uno\RoverKeyboard.ps1" -Wifi -Connect
if errorlevel 1 pause
