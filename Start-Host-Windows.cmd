@echo off
setlocal
cd /d "%~dp0"
title SI2026 WatchRTM - PC Host
python -c "import OpenRTM_aist, RTC" >nul 2>&1
if errorlevel 1 (
  echo OpenRTM-aist 2.1 Python edition is required. See README.md.
  pause
  exit /b 1
)
set "PYTHONPATH=%~dp0.deps;%PYTHONPATH%"
python -c "import websockets.sync.server, serial" >nul 2>&1
if errorlevel 1 (
  python -m pip install --target .deps -r requirements.txt
  if errorlevel 1 (
    pause
    exit /b 1
  )
)
if not defined WATCHRTM_TOKEN for /f "delims=" %%T in ('python -c "import secrets; print(secrets.token_urlsafe(24))"') do set "WATCHRTM_TOKEN=%%T"
set "WATCHRTM_CONFIG=config.example.json"
if exist config.json set "WATCHRTM_CONFIG=config.json"
if not "%~1"=="" set "WATCHRTM_CONFIG=%~1"
echo iPhone connection token: %WATCHRTM_TOKEN%
python -m watchrtm --config "%WATCHRTM_CONFIG%" --open-dashboard
if errorlevel 1 pause
