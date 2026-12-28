@echo off
setlocal
cd /d "%~dp0.."
if not exist ".venv\Scripts\python.exe" (
  echo Project .venv not found. Check README.md.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m streamlit run "demos\face_demo.py" --server.address 127.0.0.1 --browser.serverAddress localhost --browser.gatherUsageStats false --server.fileWatcherType none
if errorlevel 1 pause
