@echo off
setlocal
rem Called in the project root by Install.cmd. All data stays under an owned .local.
if not exist "Start.cmd" exit /b 1
if not exist ".agents\skills\cs2-cinematic\scripts\setup_env.py" exit /b 1
set "SYS=%SystemRoot%\System32"
if not exist "%SYS%\tar.exe" exit /b 1
if not exist "%SYS%\certutil.exe" exit /b 1
if exist ".local" goto existing
mkdir ".local" || exit /b 1
<nul set /p "=cs2-cinematic-local/1" >".local\owner.txt"
:existing
for %%A in (".local") do set "ATTR=%%~aA"
if not "%ATTR:l=%"=="%ATTR%" exit /b 1
if not exist ".local\owner.txt" exit /b 1
for %%A in (".local\owner.txt") do set "ATTR=%%~aA"
if not "%ATTR:l=%"=="%ATTR%" exit /b 1
"%SYS%\findstr.exe" /L /B /C:"cs2-cinematic-local/1" ".local\owner.txt" >nul || exit /b 1
for %%A in (".local\owner.txt") do if not "%%~zA"=="21" exit /b 1
if exist ".local\python312" exit /b 1
set "FILE=python.3.12.10.nupkg"
set "HASH=bbda4dcf688a94211b62d50968a91b38f305d0b8d1ecd90269f74a86f8a0a4fcebb7ca162a0753a47691eb3df0c964009bd3d8194c6fd19afae8d5fd01e1cc0f"
set "STAGE=.local\py-stage-%RANDOM%-%RANDOM%"
mkdir "%STAGE%" || exit /b 1
set "ARCHIVE=%STAGE%.nupkg"
if exist "%ARCHIVE%" exit /b 1
if not exist "packages\%FILE%" goto download
copy /B "packages\%FILE%" "%ARCHIVE%" >nul || exit /b 1
goto verify
:download
if /I "%~1"=="--offline" (
 echo Missing offline package: packages\%FILE%
 exit /b 1
)
echo Downloading private Python 3.12.10 from NuGet...
"%SYS%\curl.exe" -q --fail --silent --show-error --location --proto "=https" --proto-redir "=https" --max-time 200 --retry 1 --output "%ARCHIVE%" "https://api.nuget.org/v3-flatcontainer/python/3.12.10/%FILE%" || exit /b 1
:verify
"%SYS%\certutil.exe" -hashfile "%ARCHIVE%" SHA512 | "%SYS%\findstr.exe" /I /X /L /C:"%HASH%" >nul
if errorlevel 1 (
 echo Python SHA512 mismatch. No files extracted.
 exit /b 1
)
"%SYS%\tar.exe" -xf "%ARCHIVE%" -C "%STAGE%" --strip-components 1 "tools/*" || exit /b 1
"%STAGE%\python.exe" -I -B -c "import ensurepip,venv,ssl,sys;sys.exit(int(sys.version_info[:2]!=(3,12) or sys.maxsize<2**32))" || exit /b 1
for %%A in ("%STAGE%") do if /I not "%%~dpA"=="%CD%\.local\" exit /b 1
if exist ".local\python312" exit /b 1
rename "%STAGE%" python312 || exit /b 1
echo Private Python ready.
exit /b 0
