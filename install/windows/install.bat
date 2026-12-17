@echo off
rem ================================================================================================
rem install.bat - install the Thor Stress Test Monitor on a Windows PC that reaches the Thor over the network.
rem ------------------------------------------------------------------------------------------------
rem Double-click this file in Explorer, or from the tool's folder in a Command Prompt:
rem
rem     install\windows\install.bat                 the installer's window: a checklist, each step checked
rem                                                 first and done only when it is missing
rem     install\windows\install.bat --check         report the state of every step, change nothing
rem     install\windows\install.bat --no-gui        the same checklist in this window, with no installer window
rem     install\windows\install.bat --thor-setup    only the Thor's steps: for every further Thor
rem     install\windows\install.bat --pc-only       only this PC's steps, with no Thor at hand
rem     install\windows\install.bat --thor apptronik@10.42.0.55
rem
rem WHERE: by default the tool is copied into a folder of its version in your user folder, thor_perf_test_v[version],
rem and installed there: its venv with everything in requirements.txt, its settings, the shortcut's target. The folder
rem this file is in is left as it is.   --here: install in this folder instead.   --dest FOLDER: another folder.
rem
rem The same installer as on Ubuntu (install\run_thor_install.py, src\install_steps.py, src\gui_install.py).
rem What is installed ON THE THOR is the same from every system: the scripts in thor_setup, copied to the
rem Thor with ssh and run there. Windows' own ssh is used (the optional feature "OpenSSH Client").
rem
rem Python 3.8 or newer WITH Tk is the one thing this script needs. It looks for one (the py launcher,
rem then python) and says where to get it when there is none.
rem ================================================================================================
setlocal EnableExtensions
chcp 65001 >nul 2>&1
for %%I in ("%~dp0..\..") do set "ROOT=%%~fI"
if not exist "%ROOT%\install\run_thor_install.py" goto :notroot
cd /d "%ROOT%"

set "PY="
set "NOTK="
if defined THOR_PYTHON call :try "%THOR_PYTHON%"
if not defined PY call :try py -3
if not defined PY call :try python
if not defined PY call :try python3
if not defined PY goto :nopython

echo Using this Python [%PY%]:
%PY% --version
%PY% "%ROOT%\install\run_thor_install.py" %*
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" echo.
if not "%RC%"=="0" pause
exit /b %RC%

:try
rem  sets PY when the command given is a Python 3.8 or newer that has Tk; NOTK when it is a Python without Tk
%* -c "import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)" >nul 2>&1
if errorlevel 1 exit /b 0
%* -c "import tkinter" >nul 2>&1
if errorlevel 1 set "NOTK=%*"
if errorlevel 1 exit /b 0
set "PY=%*"
exit /b 0

:notroot
echo This script belongs in the tool's folder as install\windows\install.bat.
echo "%ROOT%" is not the tool's folder.
pause
exit /b 1

:nopython
echo.
if defined NOTK goto :notk
echo [X] No Python 3.8 or newer was found on this PC.
echo.
echo     Install Python from   https://www.python.org/downloads/windows/
echo     In its installer keep "tcl/tk and IDLE" ticked, and tick "Add python.exe to PATH".
echo     Or, in a Command Prompt:   winget install Python.Python.3.12
goto :offer

:notk
echo [X] Python was found [%NOTK%], but it has no Tk, which the tool's windows need.
echo.
echo     Run the Python installer from   https://www.python.org/downloads/windows/   again,
echo     choose Modify, and tick "tcl/tk and IDLE".

:offer
echo.
echo     Then close this window and run install\windows\install.bat again.
echo.
choice /c YN /m "    Open the download page now"
if errorlevel 2 goto :end
start "" "https://www.python.org/downloads/windows/"

:end
echo.
pause
exit /b 1
