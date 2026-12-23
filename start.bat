@echo off
cd /d "%~dp0"
set PY=python
where py >nul 2>nul && set PY=py
%PY% --version >nul 2>nul || (
  echo Python not found. Install it from python.org with "Add to PATH" checked.
  pause
  exit /b
)
%PY% -c "import curl_cffi,pystray,PIL,serial" 2>nul || (
  echo First start: installing components, about a minute...
  %PY% -m pip install --quiet curl_cffi pystray pillow pyserial || (pause & exit /b)
)
start "" %PY%w app\main.py
