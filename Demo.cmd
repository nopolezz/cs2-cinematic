@echo off
setlocal
pushd "%~dp0" || exit /b 1
set "CS2_DEMO_INPUT=%~1"
call Start.cmd --demo
set "RESULT=%ERRORLEVEL%"
popd
pause
exit /b %RESULT%
