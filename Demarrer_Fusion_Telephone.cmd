@echo off
setlocal DisableDelayedExpansion
set "VIBRAROVER_FUSION_SOURCE="
set /p "VIBRAROVER_FUSION_SOURCE=URL du flux video du telephone : "
if not defined VIBRAROVER_FUSION_SOURCE exit /b 1
call "%~dp0Demarrer_Simulation.cmd" --continu --csv "temps_reel\logs\telephone.csv"
