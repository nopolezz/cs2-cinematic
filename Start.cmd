@echo off
setlocal
pushd "%~dp0" || exit /b 1
set "CS2_MODE=init"
set "CS2_FLAGS="
set "CS2_NET="
set "SCRIPTS=.agents\skills\cs2-cinematic\scripts"
set "PS=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"
if /i "%~1"=="--check" set "CS2_MODE=doctor"
if /i "%~1"=="--guard" set "CS2_MODE=guard"
if /i "%~1"=="--demo" set "CS2_MODE=demo"
if /i "%~1"=="--edit" set "CS2_MODE=edit"
if /i "%~1"=="--install-approved" set "CS2_MODE=install"
if /i "%~2"=="--offline" if "%CS2_MODE%"=="install" (
  set "CS2_FLAGS=--offline"
  set "CS2_NET=--offline"
)
"%PS%" -NoLogo -NoProfile -NonInteractive -Command "$ErrorActionPreference='Stop'; $paths=@(); if (Test-Path -LiteralPath '.local\python312') { foreach($k in '.local','.local\owner.txt','.local\python312','.local\python312\python.exe') { if ((Get-Item -Force -LiteralPath $k).Attributes -band [IO.FileAttributes]::ReparsePoint) {throw 'Linked runtime path'} }; if ([IO.File]::ReadAllText((Resolve-Path '.local\owner.txt').Path) -ne 'cs2-cinematic-local/1') {throw 'Unknown workspace'}; $paths += (Resolve-Path '.local\python312\python.exe').Path }; foreach ($v in '312','313','311','310','314','315') { $paths += (Join-Path $env:LOCALAPPDATA ('Programs\Python\Python'+$v+'\python.exe')); $paths += (Join-Path $env:ProgramFiles ('Python'+$v+'\python.exe')) }; $paths+=@(Get-Command python.exe -CommandType Application -All -ErrorAction SilentlyContinue | ForEach-Object { $_.Source } | Where-Object { $_ -notlike '*\Microsoft\WindowsApps\*' }); foreach ($p in $paths) { if (Test-Path -LiteralPath $p -PathType Leaf) { & $p -I -B -c 'import sys;sys.exit(int(sys.version_info[:2]<(3,10) or sys.maxsize<2**32))' 2>$null; if ($LASTEXITCODE -eq 0) { if ($env:CS2_MODE -eq 'guard') { & $p -I -B -X utf8 '.agents\skills\cs2-cinematic\scripts\config_guard.py' audit; exit $LASTEXITCODE }; if ($env:CS2_MODE -eq 'edit') { & $p -I -B -X utf8 '.agents\skills\cs2-cinematic\scripts\edit.py' --render -- $env:CS2_EDIT_PLAN; exit $LASTEXITCODE }; if ($env:CS2_MODE -eq 'demo') { & $p -I -B -X utf8 '.agents\skills\cs2-cinematic\scripts\demo.py' --interactive; exit $LASTEXITCODE }; $opts=@();if ($env:CS2_FLAGS) { $opts+=$env:CS2_FLAGS }; & $p -I -B -X utf8 '.agents\skills\cs2-cinematic\scripts\setup_env.py' $env:CS2_MODE @opts; exit $LASTEXITCODE } } }; if ($env:CS2_MODE -ne 'install') { [Console]::WriteLine([IO.File]::ReadAllText((Join-Path (Get-Location) '.agents\skills\cs2-cinematic\scripts\python-needed.txt'))) };exit 3"
set "CS2_RESULT=%ERRORLEVEL%"
if not "%CS2_MODE%"=="install" goto finish
if not "%CS2_RESULT%"=="3" if not "%CS2_RESULT%"=="4" goto finish
call "%SCRIPTS%\bootstrap.cmd" %CS2_NET%
set "CS2_RESULT=%ERRORLEVEL%"
if not "%CS2_RESULT%"=="0" goto finish
".local\python312\python.exe" -I -B -X utf8 "%SCRIPTS%\setup_env.py" install %CS2_FLAGS%
set "CS2_RESULT=%ERRORLEVEL%"
:finish
popd
if "%~1"=="" pause
exit /b %CS2_RESULT%
