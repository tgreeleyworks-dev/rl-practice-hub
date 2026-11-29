@echo off
rem One-time setup: Radmin VPN + Rocket Plugin + Desktop shortcut.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0files\setup.ps1"
echo.
pause
