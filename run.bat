@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Missing .venv. See README.md.
  exit /b 1
)
if /I "%~1"=="live" (
  if exist STOP (
    echo STOP is present. Check for an existing player before removing it.
    exit /b 2
  )
  ".venv\Scripts\python.exe" -B -X utf8 autoplay.py live
) else (
  ".venv\Scripts\python.exe" -B -X utf8 autoplay.py dry
)
