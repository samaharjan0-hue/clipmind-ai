@echo off
title ClipMind AI - One-Click App Builder
powershell -ExecutionPolicy Bypass -File "%~dp0build-app.ps1" %*
pause
