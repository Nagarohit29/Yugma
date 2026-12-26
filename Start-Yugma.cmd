@echo off
setlocal
pushd "%~dp0"
docker info >nul 2>&1
if errorlevel 1 (
  docker desktop start --timeout 150
  if errorlevel 1 goto failed
)
pwsh -NoProfile -File ".\scripts\local.ps1" up -d --wait --wait-timeout 180 --no-build
if errorlevel 1 goto failed
popd
if "%~1"=="--check" exit /b 0
start "" "http://localhost:3000"
exit /b 0

:failed
echo Yugma could not start. Check Docker Desktop and the initial build steps in README.md.
popd
if "%~1"=="--check" exit /b 1
pause
exit /b 1
