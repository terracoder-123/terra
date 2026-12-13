@echo off
rem Choose new Terra codes: stops Terra, asks for both codes, starts Terra again.
cd /d "%~dp0"
for /f "tokens=5" %%p in ('netstat -ano ^| findstr /c:"127.0.0.1:7777" ^| findstr LISTENING') do taskkill /pid %%p /f >nul
python server.py --setup --set-code --set-publish-code
call start_terra.bat
