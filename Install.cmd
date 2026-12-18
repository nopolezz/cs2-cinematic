@echo off
setlocal
pushd "%~dp0" || exit /b 1
set "CS2_OPT="
if /I "%~1"=="--offline" set "CS2_OPT=--offline"
if /I "%~1"=="--yes" goto approved
if /I "%~1"=="--offline" if /I "%~2"=="--yes" goto approved
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -Command "[Console]::WriteLine([IO.File]::ReadAllText((Join-Path (Get-Location) '.agents\skills\cs2-cinematic\scripts\consent.txt')))"
if errorlevel 1 goto cancelled
"%SystemRoot%\System32\choice.exe" /C YN /N /M "[Y/N] "
if not "%ERRORLEVEL%"=="1" goto cancelled
:approved
call Start.cmd --install-approved %CS2_OPT%
set "RESULT=%ERRORLEVEL%"
popd
if "%~1"=="" pause
exit /b %RESULT%
:cancelled
popd
exit /b 5
