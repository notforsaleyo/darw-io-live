@echo off
setlocal
"%~dp0.venv\Scripts\python.exe" -I -B -m drawio_live start
if errorlevel 1 (
  echo Could not start drawio-live. Check README.md.
  pause
  exit /b 1
)
start "" "http://localhost:41874/"
