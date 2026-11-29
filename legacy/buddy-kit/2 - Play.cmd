@echo off
rem Starts Rocket League without anti-cheat (same as the "Rocket League LAN" Desktop shortcut).
start "" powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%~dp0files\play.ps1"
