@echo off
rem Terminal penceresi olmadan açar. Hata ayıklamak için baslat.bat kullanın.
cd /d "%~dp0"
start "" pythonw app.py %*
