@echo off
cd /d "%~dp0"
python -m tracelens --open
if errorlevel 1 pause
