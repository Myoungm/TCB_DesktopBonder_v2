@echo off
cd /d "%~dp0"
"%~dp0..\work\cad-env\Scripts\python.exe" "%~dp0tcb_simulator_v2.py"
if errorlevel 1 pause
