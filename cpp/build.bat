@echo off
rem Build cpp\build\evcengine.dll with MSVC, without GNU make (same flags as the Makefile).
rem Usage: cpp\build.bat  (from any directory). Set VCVARS to override the vcvars64.bat path.
rem The DLL architecture must match the Python interpreter (vcvars64 -> x64 Python).
setlocal
set "VSINSTALLER=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer"
set "VSWHERE=%VSINSTALLER%\vswhere.exe"
if not defined VCVARS set "VCVARS=C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat"
if exist "%VCVARS%" goto found
if not exist "%VSWHERE%" goto missing
for /f "usebackq delims=" %%i in (`"%VSWHERE%" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set "VCVARS=%%i\VC\Auxiliary\Build\vcvars64.bat"
if exist "%VCVARS%" goto found
:missing
echo vcvars64.bat not found: install MSVC Build Tools or set VCVARS. 1>&2
exit /b 1
:found
rem vcvars64.bat runs vswhere.exe via PATH; without this it prints a harmless
rem "'vswhere.exe' is not recognized" warning on stderr (exit code is unaffected).
if exist "%VSWHERE%" set "PATH=%VSINSTALLER%;%PATH%"
call "%VCVARS%" >nul || exit /b 1
pushd "%~dp0"
if not exist build mkdir build
cl /nologo /O2 /std:c++17 /EHsc /fp:precise /LD engine.cpp /Fobuild\ /Febuild\evcengine.dll
set ERR=%ERRORLEVEL%
popd
exit /b %ERR%
