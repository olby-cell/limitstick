@echo off
REM Stops LimitStick (same as "Quit" in the tray menu)
for /f "tokens=5" %%p in ('netstat -ano ^| findstr ":8770 " ^| findstr "LISTENING"') do taskkill /PID %%p /F
timeout /t 2 >nul
