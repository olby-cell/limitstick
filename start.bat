@echo off
cd /d "%~dp0"

REM === Paste your claude.ai sessionKey cookie after the = sign (no quotes) ===
set CLAUDE_SESSION=PASTE_SESSIONKEY_HERE

if "%CLAUDE_SESSION%"=="PASTE_SESSIONKEY_HERE" (
  echo Open start.bat in Notepad and paste your sessionKey first.
  pause
  exit /b
)

set PY=python
where py >nul 2>nul && set PY=py
%PY% --version >nul 2>nul || (
  echo Python not found. Install it from python.org with "Add to PATH" checked, then run again.
  pause
  exit /b
)

%PY% -m pip install --quiet curl_cffi

echo.
echo IP of this computer (the Stick finds it by itself):
ipconfig | findstr /i "IPv4"
echo.

set PYTHONIOENCODING=utf-8
%PY% server.py
pause
