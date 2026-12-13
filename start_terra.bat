@echo off
rem Terra command deck - live on http://127.0.0.1:7777 (localhost only)
cd /d "%~dp0"
start "" http://127.0.0.1:7777
python server.py
