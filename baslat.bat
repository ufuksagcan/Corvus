@echo off
chcp 65001 > nul
title Kişisel Asistan
cd /d "%~dp0"
rem install.ps1 ile kurulduysa .venv içindeki Python kullanılır.
set "PY=python"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
"%PY%" app.py %*
if errorlevel 1 pause
