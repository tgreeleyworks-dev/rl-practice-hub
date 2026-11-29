@echo off
rem Opens the RLBot LAN launcher window (no console).
start "" powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%~dp0launcher\RLBotLan.ps1"

