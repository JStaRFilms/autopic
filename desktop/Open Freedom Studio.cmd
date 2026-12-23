@echo off
cd /d "%~dp0"
".venv\Scripts\python.exe" shoot.py
if errorlevel 1 pause
