@echo off
rem Terminal penceresi olmadan açar. Hata ayıklamak için baslat.bat kullanın.
cd /d "%~dp0"
set "PYW=pythonw"
if exist ".venv\Scripts\pythonw.exe" set "PYW=.venv\Scripts\pythonw.exe"
start "" "%PYW%" app.py %*
