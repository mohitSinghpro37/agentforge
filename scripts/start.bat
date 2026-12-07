@echo off
rem Start AgentForge on Windows (cmd). Runs the PowerShell script.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1" %*
