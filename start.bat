@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Python environment is missing. Create it once with: python -m venv .venv
  pause
  exit /b 1
)
echo Installing Python packages...
".venv\Scripts\python.exe" -m pip install -r "apps\api\requirements.txt"
if exist ".tools\node\npm.cmd" (
  set "PATH=%~dp0.tools\node;%PATH%"
)
where npm >nul 2>&1
if not errorlevel 1 (
  echo Building the website...
  pushd "apps\web"
  call npm install
  call npm run build
  popd
) else (
  echo Node.js is not installed, so the page cannot be built.
  pause
  exit /b 1
)
echo Opening http://localhost:8000
start "" "http://localhost:8000"
".venv\Scripts\python.exe" -m uvicorn app.main:app --app-dir apps/api --host 0.0.0.0 --port 8000
