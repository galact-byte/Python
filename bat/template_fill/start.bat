@echo off
chcp 65001 >nul 2>&1
title Template Fill
python "%~dp0launch.py" %*
if errorlevel 1 pause
