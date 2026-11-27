@echo off
rem Build ONE portable executable: dist\run_automag-cpu-onefile.exe
rem
rem Models, enumlib and the whole Python stack travel inside the file, so it can
rem be copied to any directory / machine with the same Windows version and run
rem from any project directory.  The price is start-up time: PyInstaller
rem unpacks the archive (~1 GB) into %TEMP% every time the program starts, and
rem once per calculation helper call, so a many-configuration coll run is slower
rem than with the directory bundle (tools\build_cpu_bundle.bat).
rem
rem Usage:
rem   tools\build_onefile.bat                 models inside (portable)
rem   tools\build_onefile.bat --no-models     checkpoints outside, PROPHET_MODEL
rem   tools\build_onefile.bat --no-prophet    no torch at all (~360 MB)
rem
rem Environment:
rem   AUTOMAG_CPU_ENV       build venv (default %LOCALAPPDATA%\automag\cpuenv)
rem   AUTOMAG_ONEFILE_NAME  output name (default run_automag-cpu-onefile)
setlocal
set "ROOT=%~dp0.."
pushd "%ROOT%" || (echo ERROR: cannot enter "%ROOT%" & exit /b 1)

if "%AUTOMAG_CPU_ENV%"=="" set "AUTOMAG_CPU_ENV=%LOCALAPPDATA%\automag\cpuenv"
set "PY=%AUTOMAG_CPU_ENV%\Scripts\python.exe"
if not exist "%PY%" (
    echo WARNING: no build venv in "%AUTOMAG_CPU_ENV%" - using the active python.
    echo          Create it with: tools\build_cpu_bundle.bat --setup-only
    set "PY=python"
)
if "%AUTOMAG_ONEFILE_NAME%"=="" set "AUTOMAG_ONEFILE_NAME=run_automag-cpu-onefile"

"%PY%" tools\build_executable.py --name "%AUTOMAG_ONEFILE_NAME%" %*
set "RC=%ERRORLEVEL%"
popd
if not "%RC%"=="0" (
    echo.
    echo ERROR: the single-file build failed with exit code %RC%.
    exit /b %RC%
)
echo.
echo Portable single file: "%ROOT%\dist\%AUTOMAG_ONEFILE_NAME%.exe"
echo Copy it anywhere and run it from the project directory:
echo     cd C:\path\to\project
echo     C:\where\you\put\it\%AUTOMAG_ONEFILE_NAME%.exe --wait
exit /b 0
