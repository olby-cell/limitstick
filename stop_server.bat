@echo off
REM Closes LimitStick (same as "Quit" in the tray menu)
curl -s -m 5 -X POST -H "X-LimitStick: 1" -d "{}" http://127.0.0.1:8770/api/quit
timeout /t 2 >nul
