@echo off
setlocal
cd /d "%~dp0"

where py >nul 2>nul
if errorlevel 1 (
  echo Python launcher not found. Install Python 3.10+ from python.org and enable the py launcher.
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo Creating the project environment...
  py -m venv .venv
  if errorlevel 1 goto failed
)

echo Installing the required Flask package if needed...
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 goto failed

echo.
echo CloudVault is starting. Open http://127.0.0.1:5000 in Microsoft Edge or Chrome.
echo Keep this window open while using the app. Press Ctrl+C to stop it.
echo.
.venv\Scripts\python.exe app.py
pause
exit /b 0

:failed
echo.
echo Setup failed. Check the message above, then send it to Codex for help.
pause
exit /b 1
