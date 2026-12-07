@echo off
rem One-time setup on Windows (cmd). Runs the PowerShell script.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup.ps1" %*
