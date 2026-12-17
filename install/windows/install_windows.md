# Thor Stress Test Monitor: the Windows Installer

`install.bat` installs the tool on a Windows PC that reaches the Thor over the network. It runs the same checklist as the Ubuntu
installer (`install\run_thor_install.py`, with the steps in `src\install_steps.py`).

Double-click `install.bat` in Explorer, or from the tool's folder in a Command Prompt:

    install\windows\install.bat                    the installer's window
    install\windows\install.bat --check            report every step, change nothing
    install\windows\install.bat --thor-setup       only the Thor's steps, for every further Thor

- **Python.** The script needs Python 3.8 or newer with Tk. It tries the `py` launcher and `python`, and says where to get one
  when none is found: https://www.python.org/downloads/windows/ (keep "tcl/tk and IDLE" ticked and tick "Add python.exe to
  PATH"), or `winget install Python.Python.3.12`.
- **ssh.** Windows' own ssh is used: the optional feature "OpenSSH Client" (Settings, System, Optional features). It is there
  on most Windows 10 and 11 PCs.
- **The Thor's side is the same as from Ubuntu.** stress-ng, CUDA and gpu-burn, and the fan helper are installed by the scripts
  in `thor_setup`, copied to the Thor and run there; the Thor's password is typed in the console window.
- **This PC's network address is not changed by the installer.** When the Thor is not in this PC's range, the installer says how
  to set it in Settings, or gives the Thor an address in this PC's range.
- **The icon** is the shortcut "Thor Stress Test Monitor" on the Desktop. It starts the tool without a console window.
- **If Windows shows "Windows protected your PC"** for a downloaded `install.bat`: choose More info, Run anyway; or start it
  from a Command Prompt.
- **Uninstalling.** The uninstall scripts are shell scripts. Copy `install\linux\uninstall_thor.sh` and
  `verify_thor_uninstalled.sh` to the Thor and run them there, or run them from Git Bash or WSL on this PC. For this PC itself,
  delete the Desktop shortcut, the folder `venv` and the file `thor_monitor_settings.json`.

As of version 0.1.33 this installer has been checked against a stand-in for Windows only; it has not been run on a real Windows
PC yet.
