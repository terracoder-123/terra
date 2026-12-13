@echo off
rem Terra command deck - http://127.0.0.1:7777 (localhost only)
cd /d "%~dp0"
rem First run only: choose your two codes in this window.
if not exist terra.secret.json python server.py --setup
if not exist terra.publish.json python server.py --setup
rem Terra then runs in the background with no window, so closing a window cannot stop it.
netstat -ano | findstr /c:"127.0.0.1:7777" | findstr LISTENING >nul || start "" pythonw server.py
timeout /t 2 /nobreak >nul
start "" http://127.0.0.1:7777
