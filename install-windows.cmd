@echo off
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install-windows.ps1" %*
set code=%errorlevel%
if not defined VLESS_EXT_NO_PAUSE pause
exit /b %code%
