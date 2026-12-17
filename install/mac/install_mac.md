# Thor Stress Test Monitor: the macOS Installer

`install.command` installs the tool on a Mac that reaches the Thor over the network. It runs the same checklist as the Ubuntu
installer (`install/run_thor_install.py`, with the steps in `src/install_steps.py`).

Double-click `install.command` in Finder, or from the tool's folder in Terminal:

    bash install/mac/install.command               # the installer's window
    bash install/mac/install.command --check       # report every step, change nothing
    bash install/mac/install.command --thor-setup  # only the Thor's steps, for every further Thor

- **Python.** The script needs Python 3.8 or newer with Tk. It looks for python.org's, Homebrew's and Apple's, and says where to
  get one when none is found: https://www.python.org/downloads/macos/ (it brings Tk), or `brew install python python-tk`.
- **If macOS refuses the double-click** ("unidentified developer"): right-click the file and choose Open, or use the Terminal
  command. If it says "permission denied": `chmod +x install/mac/install.command`.
- **The Thor's side is the same as from Ubuntu.** ssh is part of macOS. stress-ng, CUDA and gpu-burn, and the fan helper are
  installed by the scripts in `thor_setup`, copied to the Thor and run there; the Thor's password is typed in Terminal.
- **This Mac's network address is not changed by the installer.** When the Thor is not in this Mac's range, the installer says
  how to set it in System Settings, or gives the Thor an address in this Mac's range.
- **The icon** is the application "Thor Stress Test Monitor" on the Desktop, with the Thor logo. A double-click opens the
  tool, with no Terminal window. It can be dragged to the Dock or into Applications. While the tool runs, the Dock also shows
  Python's own icon; that is the tool's window. The file "Thor Stress Test Monitor.command" beside it starts the tool too,
  in Terminal. If macOS does not open the application: right-click it and choose Open, once.
- **Uninstalling.** `bash install/linux/uninstall_thor.sh` and `bash install/linux/verify_thor_uninstalled.sh` work from a Mac
  as they are. For this Mac itself, delete the Desktop icon, the folder `venv` and the file `thor_monitor_settings.json`.

Version 0.1.42 was installed with this installer on a real Mac (a MacBook Pro, with the Thor on a USB Ethernet adapter):
19 of 19 steps. An application icon built by hand there opened the tool once its permissions were set; the installer sets
them since 0.1.44. The installer making that icon itself has been checked against a stand-in for macOS only.
