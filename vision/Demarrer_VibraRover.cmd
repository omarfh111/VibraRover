@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0"
set "PYTHONDONTWRITEBYTECODE=1"
set "VIBRAROVER_PYTHON=%USERPROFILE%\anaconda3\envs\tp_yolo\python.exe"
if not exist "%VIBRAROVER_PYTHON%" set "VIBRAROVER_PYTHON=python"
"%VIBRAROVER_PYTHON%" -c "import cv2, numpy" 2>nul
if errorlevel 1 (
    echo Activez un environnement Anaconda qui contient OpenCV et NumPy.
    pause
    exit /b 1
)

:menu
set "VIBRAROVER_SOURCE="
echo.
echo  VibraRover
echo.
echo  1. Lancer la simulation
echo  2. Ouvrir la webcam du PC
echo  3. Telephone a main levee, sans calibration
echo  4. Choisir un index de camera ^(USB ou webcam virtuelle^)
echo  5. Verifier le detecteur sur les scenes simulees
echo  6. Ouvrir la webcam avec le modele affine local
echo  7. Essai guide de la piste avec la webcam du PC
echo  8. Essai guide de la piste avec le telephone
echo  9. Quitter
echo.
choice /c 123456789 /n /m "Votre choix : "
if errorlevel 9 exit /b 0
if errorlevel 8 goto piste_telephone
if errorlevel 7 goto piste
if errorlevel 6 goto affine
if errorlevel 5 goto test
if errorlevel 4 goto index
if errorlevel 3 goto telephone
if errorlevel 2 goto webcam
if errorlevel 1 goto simulation
exit /b 1

:simulation
"%VIBRAROVER_PYTHON%" vibra_rover.py simulation
goto menu

:webcam
"%VIBRAROVER_PYTHON%" vibra_rover.py webcam
goto menu

:telephone
set "VIBRAROVER_SOURCE="
set /p "VIBRAROVER_SOURCE=URL du flux video : "
if defined VIBRAROVER_SOURCE "%VIBRAROVER_PYTHON%" vibra_rover.py telephone --mobile
goto menu

:index
set "VIBRAROVER_SOURCE="
set /p "VIBRAROVER_SOURCE=Index de camera (par exemple 1) : "
if defined VIBRAROVER_SOURCE "%VIBRAROVER_PYTHON%" vibra_rover.py webcam
goto menu

:test
"%VIBRAROVER_PYTHON%" vibra_rover.py test
goto menu

:affine
"%VIBRAROVER_PYTHON%" vibra_rover.py webcam --poids-affines execution\entrainement\weights\best.pt
goto menu

:piste
"%VIBRAROVER_PYTHON%" vibra_rover.py webcam --essai-piste
goto menu

:piste_telephone
set /p "VIBRAROVER_SOURCE=URL du flux video : "
if defined VIBRAROVER_SOURCE "%VIBRAROVER_PYTHON%" vibra_rover.py telephone --essai-piste
goto menu
