@echo off
chcp 65001 > nul
title Kişisel Asistan
cd /d "%~dp0"
python app.py %*
if errorlevel 1 pause
