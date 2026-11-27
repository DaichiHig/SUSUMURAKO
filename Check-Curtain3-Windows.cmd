@echo off
setlocal
cd /d "%~dp0"
set "PYTHONPATH=%~dp0.deps;%PYTHONPATH%"
python -c "import bleak" >nul 2>&1
if errorlevel 1 (
  python -m pip install --target .deps -r requirements-ble.txt
  if errorlevel 1 (
    pause
    exit /b 1
  )
)
python -m watchrtm.curtain_ble --check
pause
