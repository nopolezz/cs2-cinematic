@echo off
setlocal
pushd "%~dp0" || exit /b 1
call Start.cmd --guard
set "RESULT=%ERRORLEVEL%"
popd
if "%~1"=="" pause
exit /b %RESULT%
