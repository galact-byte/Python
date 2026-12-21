@echo off
chcp 65001 >nul 2>&1
title ReportAssistant
python "%~dp0launch.py"
if errorlevel 1 pause
