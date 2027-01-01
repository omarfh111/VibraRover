@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoProfile -STA -File "%~dp0uno\RoverKeyboard.ps1" -Port COM3 -Connect
if errorlevel 1 pause
