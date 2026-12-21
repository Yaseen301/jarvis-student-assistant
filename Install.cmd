@echo off
setlocal
title Jarvis Student Assistant Setup
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File "%~dp0Install.ps1"
if errorlevel 1 echo Setup stopped. See INSTALL.md for help.
pause
