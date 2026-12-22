@echo off
REM Stops the hidden Claude Limit server
for /f "tokens=5" %%p in ('netstat -ano ^| findstr ":8765" ^| findstr "LISTENING"') do taskkill /PID %%p /F
echo Done.
timeout /t 2 >nul
