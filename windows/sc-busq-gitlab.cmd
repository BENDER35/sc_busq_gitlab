@echo off
rem Lanzador Windows para Interactive mode: search, choose repos and decide what to download (delega en el .ps1 de esta carpeta)
setlocal
powershell -ExecutionPolicy Bypass -File "%~dp0sc-busq-gitlab.ps1" %*
exit /b %ERRORLEVEL%
