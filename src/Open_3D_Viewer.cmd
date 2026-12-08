@echo off
"%~dp0..\work\cad-env\Scripts\python.exe" "%~dp0view_model.py" %*
if errorlevel 1 pause
