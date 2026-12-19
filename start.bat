@echo off
REM One-click start for Windows: installs what's missing, builds the app,
REM starts the backtest server and opens http://localhost:8000
setlocal
cd /d "%~dp0"

set PY=python
where python >nul 2>nul || set PY=py
where %PY% >nul 2>nul || (echo Python was not found on PATH. Install Python 3.10+ and try again. & pause & exit /b 1)
where npm >nul 2>nul || (echo Node.js / npm was not found on PATH. & pause & exit /b 1)

echo Installing Python packages...
%PY% -m pip install --quiet -r requirements.txt || (echo pip install failed. & pause & exit /b 1)

pushd frontend
if not exist node_modules (
  echo Installing frontend packages...
  call npm install || (popd & echo npm install failed. & pause & exit /b 1)
)
echo Building the app...
call npm run build || (popd & echo Frontend build failed. & pause & exit /b 1)
popd

echo.
echo Starting the backtest server. Keep this window open; close it to stop.
%PY% -m backtest.server --open
pause
