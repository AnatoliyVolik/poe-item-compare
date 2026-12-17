@echo off
chcp 65001 >nul
title PoE Item Compare
python -I "%~dp0src\overlay.py" %*
pause
