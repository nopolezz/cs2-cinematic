@echo off
setlocal DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
if "%~1"=="" (
 echo Drag the selected plan.json onto Edit.cmd to render from existing captures.
 popd
 pause
 exit /b 1
)
set "CS2_EDIT_PLAN=%~f1"
call Start.cmd --edit
set "RESULT=%ERRORLEVEL%"
popd
pause
exit /b %RESULT%
