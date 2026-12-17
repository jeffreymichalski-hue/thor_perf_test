# Thor Stress Test Monitor User Guide

Version 0.1.45. The Thor Stress Test Monitor runs on a PC, starts stress tests on an NVIDIA Jetson AGX Thor over ssh, and plots the Thor's temperatures, power and load live while they run. It is a stand-alone tool built in the style of AxonDrive.

![The header: the logo with its version, the title and the running figure](images/header.png)

## What the Tool Does

- Records the Thor's statistics (`tegrastats`) over ssh and plots them as they arrive.
- Starts a CPU load (`stress-ng` on every ARM core), a GPU load (`gpu-burn`), a memory load (`stress-ng` writing half of the free memory), or all three together, for a set time.
- Records the fan's speed, the NVMe drive's temperature and the board sensor's temperature with the chip's temperatures, when the Thor reports them.
- Stops the loads when asked, when the temperature limit is reached, when the recording stops and when the window closes.
- Shows a result line for every test: idle temperature, peak, margin to the pass limit, power, cool-down time, and PASS or FAIL against the limits in `test_limits.json`.
- Saves the record as a CSV file with a text summary, and opens saved files again.

## Linux Installation

**Where the tool is installed.** The installer copies the tool into a folder of its own in your home folder, named with the version, and installs it there:

```
~/thor_perf_test_v<version>
```

For version 0.1.38 that is `~/thor_perf_test_v0.1.38`.

| In that folder | What |
|---|---|
| The tool's files | Copied from the folder the installer was started from, which is left as it is. |
| `venv/` | The tool's own Python environment, made by the installer, with every package named in `requirements.txt` loaded into it (Pillow, and pytest for the checks). |
| `thor_monitor_settings.json` | The settings. They are taken along from the folder the files came from, when that one has them. |
| `perf_data/`, `test_results/`, `status_logs/`, `install_logs/` | The recordings, results and logs made from then on. |

The desktop icon starts the tool from that folder.

**Several versions side by side.** Each version gets its own folder, so a new version is installed beside the one in use. The version in use is not removed first, and nothing of it is touched while the new one is installed:

- **If the installation fails,** the version you had keeps working. The desktop icon is pointed at the new version only once the new version loads; until then it starts the version it started before.
- **Earlier recordings are always offered.** After a successful installation the installer lists where recordings, test results and status logs made before are (the other installed versions, and the folder the installer was started from) and asks whether to copy them into the new version's `perf_data`, `test_results` and `status_logs`. They are copied, not moved: the folders they are in stay as they are. Nothing is overwritten; a file of the same name with other contents is copied beside it with the folder it came from in its name, such as `run_from_thor_perf_test_v0.1.36.csv`. Answering no loses nothing either: the files stay where they are and **Load CSV** opens them from there.
- **Then** the installer lists the versions that are installed and asks whether the older ones are to be removed. **Keep them** is the answer when you press nothing else.
- **Removing an older version** first moves what it recorded (`perf_data`, `test_results`, `status_logs`) into the new version's folder; nothing recorded is deleted. A version with a Monitor running from it is left alone, and so is one that has a recording of the same name but other contents than one already in the new folder.
- **The settings** (the Thor's address, the theme) of the newest version already installed are taken along into a new one.

Things to know when several versions are installed:

| | |
|---|---|
| The desktop icon | There is one. It starts the version installed last. An older version is started from its own folder: `cd ~/thor_perf_test_v<its version> && venv/bin/python run_thor_monitor.py`. |
| The Thor | What is installed on the Thor (stress-ng, gpu-burn, the fan helper) is shared by all versions. A newer version may install a newer fan helper; older versions keep working with it. |
| Recordings | Each version records into its own folder. The copy offered at the end of an installation brings the earlier ones into the new version; recordings of any layout load in it (see Saved Files). |
| Edited limits | A `test_limits.json` edited in an older version is not carried over; edit the new one again. |
| Two Monitors at once | Do not run tests from two versions against the same Thor at the same time; they would start and stop each other's loads. |

| To install somewhere else | Command |
|---|---|
| In the folder the files are in (as before 0.1.38) | `bash install/linux/install.sh --here` |
| In a folder you name | `bash install/linux/install.sh --dest ~/thor_tools/monitor` |

A check (`--check`), the Thor setup (`--thor-setup`) and a folder marked `SAFE_TEST_COPY` always work in the folder they are in and copy nothing.

**So the installer needs the tool's files in some folder first; any folder will do.** When the tool came as one folder (a zip that was unpacked, or a git clone), start the installer from it and skip to step 5. The steps below are for files that were downloaded one by one: make a folder, copy the files into it, and make the scripts executable. They are the same on an Ubuntu PC and on the Thor itself.

The folder used here for the downloaded files is `~/thor_perf_test`.

**1. Make the folder and its subfolders.**

```
mkdir -p ~/thor_perf_test/{src,simulation,help,images,thor_setup,documentation/images,install/linux,install/mac,install/windows}
```

**2. Copy the files into the folders.** The tool is 72 files in 12 folders (71 files and `sha256sums`, the list that checks them):

| Folder | Files |
|---|---|
| `~/thor_perf_test/` | `README.md`, `requirements.txt`, `run_thor_monitor.py`, `test_limits.json`, `sha256sums` |
| `src/` | The 13 program files: `__init__.py`, `banner.py`, `gui_help.py`, `gui_install.py`, `gui_thor_monitor.py`, `helpsys.py`, `install_steps.py`, `limits.py`, `mdparse.py`, `tegra.py`, `theme.py`, `thor_chart.py`, `thorlink.py` |
| `simulation/` | The 12 files whose names start with `test_` and end in `.py` |
| `help/` | `00_welcome.md`, `30_troubleshooting.md`, `90_whats_new.md`, `contents.json` |
| `images/` | The 17 `icon_*.png`, the 2 `axondrive_banner_*.png`, `thor_monitor_logo.png` |
| `thor_setup/` | `thor_fan`, `thor_fan_setup.sh`, `thor_gpu_setup.sh`, `thor_stress_setup.sh` |
| `documentation/` | `Thor_Stress_Test_Monitor_User_Guide.md`, `Thor_Stress_Test_Monitor_User_Guide.pdf` |
| `documentation/images/` | `chart_simulated.png`, `header.png`, `toolbar.png` |
| `install/linux/` | `install.sh`, `uninstall_pc.sh`, `uninstall_thor.sh`, `verify_thor_uninstalled.sh` |
| `install/` | `run_thor_install.py` |
| `install/mac/` | `install.command`, `install_mac.md` |
| `install/windows/` | `install.bat`, `install_windows.md` |

When the files were downloaded one by one into `~/Downloads`:

```
cd ~/Downloads && R=~/thor_perf_test
cp README.md requirements.txt run_thor_monitor.py test_limits.json sha256sums $R/
cp __init__.py banner.py gui_help.py gui_install.py gui_thor_monitor.py helpsys.py install_steps.py limits.py mdparse.py tegra.py theme.py thor_chart.py thorlink.py $R/src/
cp test_*.py $R/simulation/
cp 00_welcome.md 30_troubleshooting.md 90_whats_new.md contents.json $R/help/
cp icon_*.png axondrive_banner_*.png thor_monitor_logo.png $R/images/
cp thor_fan thor_fan_setup.sh thor_gpu_setup.sh thor_stress_setup.sh $R/thor_setup/
cp Thor_Stress_Test_Monitor_User_Guide.md Thor_Stress_Test_Monitor_User_Guide.pdf $R/documentation/
cp chart_simulated.png header.png toolbar.png $R/documentation/images/
cp install.sh uninstall_pc.sh uninstall_thor.sh verify_thor_uninstalled.sh $R/install/linux/
cp run_thor_install.py $R/install/
cp install.command install_mac.md $R/install/mac/
cp install.bat install_windows.md $R/install/windows/
```

`test_limits.json` belongs in the tool's folder itself, not in `simulation/`; the `cp test_*.py` line only takes the `.py` files. When the tool came as one folder (a zip that was unpacked, or a git clone), copy the whole folder instead: `cp -r <that folder> ~/thor_perf_test`.

**3. Make the scripts executable.** A file that is downloaded or copied from another system loses its permission to run. Give it back to the four files that are started as programs:

```
cd ~/thor_perf_test
chmod +x install/linux/*.sh install/mac/install.command install/run_thor_install.py run_thor_monitor.py thor_setup/thor_fan thor_setup/*.sh
ls -l install/linux/install.sh
```

The last line shows the result. The permissions must begin with `-rwx`, as in `-rwxr-xr-x`. Without this step, `./install/linux/install.sh` answers "Permission denied"; `bash install/linux/install.sh` works either way.

| File | Why it must be executable |
|---|---|
| `install/linux/install.sh` | The installer, started as `./install/linux/install.sh`. |
| `install/run_thor_install.py` | The installer's launcher, when it is started by itself. |
| `run_thor_monitor.py` | The tool, when it is started as `./run_thor_monitor.py`. |
| `thor_setup/thor_fan` | The fan helper that is copied to the Thor. |

**4. Check that every file arrived whole.**

```
cd ~/thor_perf_test
sha256sum -c sha256sums 2>&1 | grep -v ': OK$'
```

No output means all 71 files match. A file that is named is missing, in the wrong folder, or an older copy: copy it again. The installer makes the same check as its fourth step.

**5. Run the installer.**

```
cd ~/thor_perf_test
./install/linux/install.sh
```

It copies the tool into `~/thor_perf_test_v<version>` and installs it there; its first lines say which folder. Afterward the tool is started from its desktop icon, or from that folder with `venv/bin/python run_thor_monitor.py`. The folder `~/thor_perf_test` with the downloaded files is no longer needed.

## Installing the Tool

The installer sets the tool up on an Ubuntu PC that reaches the Thor over the network, or on the Thor itself. Python 3 is the one thing it needs; when Python is missing, it offers to install it or says where to get it. The same installer runs on a Mac and on a Windows PC; see Installing on macOS and Windows. Each system has its own folder: `install/linux`, `install/mac` and `install/windows`; the checklist itself is the same on all of them.

After the steps of Linux Installation, from the tool's folder, in a terminal:

```
./install/linux/install.sh
```

`bash install/linux/install.sh` does the same and does not need the script to be executable.

| Command | What it does |
|---|---|
| `bash install/linux/install.sh` | Opens the installer's window. |
| `bash install/linux/install.sh --check` | Reports the state of every step and changes nothing. |
| `bash install/linux/install.sh --no-gui` | Shows the same checklist in the terminal, with no window. |
| `bash install/linux/install.sh --mode local` | Skips the first question: `local` for the Thor itself, `remote` for a PC. |
| `bash install/linux/install.sh --thor apptronik@10.42.0.55` | Gives the Thor's address and account. |
| `bash install/linux/install.sh --thor-setup` | Only the Thor's steps, for a further Thor (see Setting Up a Thor). |
| `bash install/linux/install.sh --pc-only` | Only this computer's steps, with no Thor at hand. |

**The first question** is how you will work with the Thor:

- **From this computer, over the network (ssh).** The tool is installed on the PC. Type the Thor's IP address and the account on the Thor.
- **On the Thor itself.** The tool is installed on the Thor and runs its commands there, without ssh. The Thor's address in Settings is then the word `local`.

**The checklist.** Each step is checked first and done only when it is missing, so the installer can be run again at any time. A step shows a large mark:

| Mark | Meaning |
|---|---|
| Green check mark | Done. |
| Red X | Failed. The line under it says why. Click the step: **How to resolve it** shows what to do by hand. |
| Orange warning sign | Done, with a remark. The installation still succeeds. |
| Dash | Waiting for an earlier step that failed. |
| Three dots | Planned for a later version of the installer. |

The steps:

| Step | What it checks, and does when missing |
|---|---|
| Python, Tk, venv | Python 3.8 or newer with Tk and the venv module. Missing parts are installed with `apt` after you agree. |
| The tool's files | Every file against `sha256sums`. A file that differs is named. An edited `test_limits.json` is a remark. |
| Internet | Only needed to download Pillow. Without it, Ubuntu's own Pillow package is used. |
| Network interface | A PC only: an interface with an address. |
| The Thor answers | A PC only: the Thor answers at its address. If it does not, see **When the Thor Does Not Answer** below. |
| ssh | A PC only: ssh is installed, and logs in to the Thor without a password. The installer makes an ssh key if there is none and copies it to the Thor; you type the Thor's password once. |
| Jetson Linux | The Thor runs NVIDIA Jetson Linux (a Tegra kernel, Ubuntu). |
| tegrastats | `tegrastats` is on the Thor and the tool understands its lines: tj, the input power, the CPU load, and where the GPU load comes from. |
| stress-ng | Installed on the Thor after you agree, by `thor_setup/thor_stress_setup.sh`. |
| CUDA and gpu-burn | Installed and built on the Thor after you agree, by `thor_setup/thor_gpu_setup.sh`. A remark when you answer **Not now**: GPU stress and Full stress cannot run until it is done. |
| Fan helper | Installed on the Thor after you agree, by `thor_setup/thor_fan_setup.sh`. A remark when it stays missing or old. |
| venv, packages, self-test | The tool's own Python environment in the folder `venv`, with Tk and Pillow, and the tool loads in it. |
| Settings | The Thor's address is saved in the tool's settings. |
| Desktop icon | An icon on the desktop and an entry in the application menu. On Ubuntu, right-click the desktop icon and choose **Allow Launching** if it shows as a text file. |

**Questions and passwords.** The installer asks before it changes a network address, installs a package or needs a password. The question appears in the installer's window with the choices as buttons. A password, for `sudo` on the PC or for the Thor's account, is typed in the terminal the installer was started from, never in the window.

**When the Thor does not answer.** The installer goes through these in order:

1. **It tries the addresses a Thor usually has.** First the address it was given (10.42.0.55 as delivered, or the one in the tool's settings), then 192.168.55.1, where a Thor answers on a USB-C cable to its USB-C port. When one of them answers, it asks whether that is the Thor and uses it.
2. **It says so and what to check.** Is the Thor powered and started up; is the Ethernet cable in at both ends with the link lights on; is it in the right port of this computer. It gives NVIDIA's instructions for setting up a Thor and its network, and a button that opens them in the browser:
   - `https://docs.nvidia.com/jetson/agx-thor-devkit/user-guide/latest/quick_start.html`
   - `https://www.jetson-ai-lab.com/tutorials/getting-started-with-jetson/`

   **I checked the cable and the Thor: try again** repeats the try.
3. **It asks for the Thor's address.** **Enter the Thor's address** shows a field to type it in (on the Thor, `hostname -I` shows it). `account@address` sets the account too. When the Thor answers there, that address is used and saved.
4. **When that address is outside this computer's ranges, it offers to bring the two together,** and shows this computer's interfaces and addresses:
   - **This computer: add an address in the Thor's range.** The interface you choose gets an address beside the Thor's.
   - **This computer: share a cable link.** For a cable straight from the PC to the Thor. The PC becomes 10.42.0.1 on the interface you choose and gives the Thor an address by itself. The installer finds that address and uses it.
   - **The Thor: give it an address in this computer's range.** The installer finds a free address and shows the command to type on the Thor, at its own keyboard and screen.

**Caution, shown with that offer and again with each change:** changing a network interface of this computer can break other programs and connections that use it (another instrument, the office network, a VPN). Inform your organization's IT department before you agree, or ask them for assistance.

It asks which interface is cabled to the Thor and shows the exact change before it makes it. Choose with care: an interface in use for something else loses that use while the new connection is up. The PC's other interfaces are not touched. On a Mac, on Windows and in Ubuntu under Windows (WSL), the installer does not change this computer's Ethernet; it says how to do it by hand.

**The end.** The window shows **INSTALL SUCCEEDED** on green or **INSTALL FAILED** on red, with the complete checklist and, for a failed step, how to resolve it and whom to ask. The buttons:

- **README (Release Notes)** shows the README.
- **Documentation** opens this guide.
- **Online Help** shows the tool's help.
- **Start the Monitor** starts the tool (after a success).
- **Back to the checklist** goes back to the steps (after a failure). **Run again** there repeats the installation; only what is still missing is done.
- **Close** closes the installer.

The checklist of each run is saved in the folder `install_logs`, in the tool's folder, as `thor_install_<date>_<time>.txt`. A check-only run saves its checklist too; that file is the only thing it writes. The folder is made by the first run.

## Installing on macOS and Windows

The same installer runs on a Mac and on a Windows PC that reach the Thor over the network. The checklist, the marks, the questions and the end are as in Installing the Tool. Each system has its own start file:

| System | Start file | From a terminal, in the tool's folder |
|---|---|---|
| Ubuntu | `install/linux/install.sh` | `bash install/linux/install.sh` |
| macOS | `install/mac/install.command` (double-click it in Finder) | `bash install/mac/install.command` |
| Windows | `install\windows\install.bat` (double-click it in Explorer) | `install\windows\install.bat` |

All three take the same options: `--check`, `--no-gui`, `--thor-setup`, `--pc-only` and `--thor apptronik@10.42.0.55`.

**The Thor's side is the same from every system.** The Thor's steps go through ssh, and what is installed on the Thor is installed by the scripts in `thor_setup`, copied to the Thor and run there (see Setting Up a Thor). **Set up this Thor ...** in the tool works the same on all three. A Mac or a Windows PC is never "the Thor itself", so that choice is not offered there.

**What differs on this computer's side:**

| | macOS | Windows |
|---|---|---|
| Python | Python 3.8 or newer with Tk. The start file looks for python.org's, Homebrew's and Apple's. Get it from `https://www.python.org/downloads/macos/`, or `brew install python python-tk`. | Python 3.8 or newer with Tk. The start file tries the `py` launcher and `python`. Get it from `https://www.python.org/downloads/windows/`: keep "tcl/tk and IDLE" ticked and tick "Add python.exe to PATH". Or `winget install Python.Python.3.12`. |
| What is missing | The installer does not install system packages here. A step that lacks something says how to get it. | The same. |
| ssh | Part of macOS. | Windows' own: the optional feature "OpenSSH Client" (Settings, System, Optional features). |
| The ssh key | Copied with `ssh-copy-id`. | Appended to the Thor's `authorized_keys` over ssh. |
| Passwords | Typed in the Terminal window the installer was started from. | Typed in the console window the installer was started from. |
| This computer's network address | Not changed by the installer. It says how to set it in System Settings, or gives the Thor an address in the Mac's range. | Not changed by the installer. It says how to set it in Settings, or gives the Thor an address in the PC's range. |
| Pillow | Downloaded into the venv; this needs the Internet once. | The same. |
| The icon | The application "Thor Stress Test Monitor" on the Desktop, with the Thor logo. A double-click opens the tool; it can be dragged to the Dock or to Applications. The file "Thor Stress Test Monitor.command" beside it starts the tool too, in Terminal. If macOS does not open the application, right-click it and choose Open once. | The shortcut "Thor Stress Test Monitor" on the Desktop. It starts the tool without a console window. |

**If the start file is refused.** macOS may say the file is from an unidentified developer: right-click it and choose Open, or use the Terminal command. "Permission denied" means the file lost its permission to run: `chmod +x install/mac/install.command`. Windows may show "Windows protected your PC": choose More info, then Run anyway, or start the file from a Command Prompt.

**Uninstalling from these systems.** `uninstall_thor.sh` and `verify_thor_uninstalled.sh` work from a Mac as they are (`bash install/linux/uninstall_thor.sh`). On Windows, copy them to the Thor and run them there, or run them from Git Bash or WSL. `uninstall_pc.sh` is for Ubuntu; on a Mac or a Windows PC delete the Desktop icon, the folder `venv` and the file `thor_monitor_settings.json`.

**Ubuntu under Windows (WSL).** The Linux installer can be run in WSL 2, with these limits. They follow from how WSL works; this has not been tried on a real WSL yet.

| | In WSL |
|---|---|
| The installer's and the tool's windows | Need WSLg (Windows 11, or a current WSL from the Microsoft Store). Without it, `--no-gui` runs the checklist in the terminal, but the tool itself has no window. |
| Reaching the Thor | Works when Windows itself reaches the Thor: WSL goes out through Windows. The Thor's address is the one Windows sees. |
| This computer's Ethernet | Belongs to Windows. The installer cannot set it from WSL; it says how to do it in Windows' Settings. Sharing a cable link from Windows gives the Thor an address in 192.168.137.x, not 10.42.0.x. |
| The desktop icon | Is written inside WSL and may not show on the Windows desktop. Start the tool from the WSL terminal: `cd ~/thor_perf_test_v<version> && venv/bin/python run_thor_monitor.py`. |
| Packages | `sudo apt` works as on Ubuntu; passwords are typed in the WSL terminal. |

On Windows, `install\windows\install.bat` is the installer made for it; WSL is the choice when the PC already works in Ubuntu.

**Not yet run on real hardware.** As of version 0.1.33 the macOS and Windows forms have been checked against stand-ins for those systems only. The first run on a real Mac and on a real Windows PC is still to come; report what the checklist shows.

## Setting Up a Thor

The tool is made to test many Thors. A Thor may be prepared together with the tool's installation, or it may arrive months later and be cabled to a PC where the tool has long been installed. So the installation has two halves that can run together or apart:

| Half | What it covers | When it runs |
|---|---|---|
| This computer | Python, Tk, the tool's files, the venv and Pillow, the settings, the desktop icon | Once for each PC. |
| The Thor (**Thor setup**) | The network link and ssh, the checks of Jetson Linux and tegrastats, stress-ng, the CUDA compiler and gpu-burn, the fan helper | Once for each Thor. |

The installer of Installing the Tool runs both halves. The Thor setup alone is run for every further Thor.

**The tool notices a Thor that is not set up.** Each time it connects, the tool asks the Thor what it has. When something is missing, a green **Set up this Thor ...** button appears beside the link status, and the status line names what is missing:

| What the tool sees | What it means |
|---|---|
| `no answer from the Thor` | The Thor is off, still starting, not on the network, or it is a new Thor that does not know this computer's ssh key yet. |
| `stress-ng is not installed` | ARM stress, Memory stress and Full stress cannot run. |
| `gpu-burn is not built` | GPU stress and Full stress cannot run. |
| `the fan helper is not installed`, `the fan helper is an old one` | The fan cannot be set, or would not hold its speed. |
| `tegrastats is missing` | Nothing can be recorded: this is not a Thor with Jetson Linux. |

**Set up this Thor ...** opens the Thor setup in a window of its own, for the Thor whose address is in Settings. It is the installer's checklist with only the Thor's steps. Each step is checked first and done only when missing, after your yes; a Thor that is already set up is only checked. It ends with **THOR SETUP SUCCEEDED** or **THOR SETUP FAILED**. When its window closes, the tool asks the Thor again and the button goes away once nothing is missing. **Settings** has the same as **Thor setup ...**, for any time. The setup is not started while a test runs.

From a terminal, the same:

```
bash install/linux/install.sh --thor-setup                              # the Thor in the tool's settings
bash install/linux/install.sh --thor-setup --thor apptronik@10.42.0.56  # another Thor
bash install/linux/install.sh --thor-setup --check                      # only report what this Thor lacks
bash install/linux/install.sh --pc-only                                 # this computer's half alone, with no Thor at hand
```

**What is installed on a Thor is in the folder `thor_setup`.** Each piece is a script that the Thor setup copies to the Thor and runs there. Each can also be run by hand on a Thor, and each only does what is missing. With `--check` a script only reports.

| File in `thor_setup` | What it does on the Thor |
|---|---|
| `thor_stress_setup.sh` | Installs `stress-ng` with `apt`. |
| `thor_gpu_setup.sh` | Installs the build tools and the CUDA compiler (`nvidia-cuda-dev`) with `apt`, fetches gpu-burn from GitHub into `~/gpu-burn` and builds it for the Thor's GPU. It makes the one change CUDA 13 needs in gpu-burn's source and keeps the original beside it. The build's output is kept in `/tmp/gpu_burn_build.log`. |
| `thor_fan_setup.sh` | Installs `thor_fan` as `/usr/local/sbin/thor_fan` and the sudo rule that lets the Thor's account run that one helper, and nothing else, as root without a password. |
| `thor_fan` | The fan helper itself (see The Thor's Fan). |

Each script asks for the Thor's password once, in the terminal. The Thor needs the Internet for stress-ng and for CUDA and gpu-burn; the CUDA packages are a large download. By hand, for one script, from the tool's folder on the PC:

```
scp thor_setup/thor_gpu_setup.sh apptronik@10.42.0.55:/tmp/
ssh -t apptronik@10.42.0.55 bash /tmp/thor_gpu_setup.sh
```

**Another Thor at the same address.** When Thors are swapped on one cable, each gets the same address. ssh remembers the Thor it last met at that address and refuses the next one, and the tool shows `no answer from the Thor`. The Thor setup recognizes this, says that a different Thor answers at the address, and after your yes forgets the old Thor's ssh identity on this computer (`ssh-keygen -R` with the address). The new Thor then gets this computer's ssh key like any other; you type its password once. Answer no when no other Thor was connected.

**What the Thor setup does not do.** It does not flash a Thor or install Jetson Linux: a Thor must have been through NVIDIA's own first setup (see When the Thor Does Not Answer in Installing the Tool for the link). It does not change the Thor's power mode.

A record of each run is saved in `install_logs`, as `thor_setup_<date>_<time>.txt`.

## Uninstalling

Three scripts in `install/linux` take the tool's installation off again, for example to test the installer from the beginning on a Thor and a PC. Each has `--help`, and each can first be run with `--check` (the check script always only reads).

| Script | What it does |
|---|---|
| `uninstall_thor.sh` | Removes from a Thor what the Thor setup put on it. |
| `verify_thor_uninstalled.sh` | Checks that nothing of the tool is left on a Thor. It only reads. |
| `uninstall_pc.sh` | Removes from the PC what the installer made on it. |

**Uninstalling a Thor.** From the tool's folder on the PC:

```
bash install/linux/uninstall_thor.sh --check     # say what would be removed, change nothing
bash install/linux/uninstall_thor.sh             # remove it
```

It logs in to the Thor in the tool's settings (or the one given, as `apptronik@10.42.0.56`). Copied to a Thor and run there, it does the same without ssh.

**It asks about each part before anything is removed**, because other programs on the Thor may use some of them. Press Enter to take the answer in capitals:

| Question | Enter means | Why it is asked |
|---|---|---|
| The fan helper and its sudo rule? `[Y/n]` | Remove | Only this tool uses them. |
| gpu-burn in `~/gpu-burn`? `[Y/n]` | Remove | It was built by this tool's setup. Answer `n` if other GPU tests on the Thor use it. |
| stress-ng, the package? `[Y/n]` | Remove | Answer `n` if other programs or people on the Thor use it. |

**CUDA is never removed.** It came with the Thor's system and other programs use it; the script has no option for it. The build tools (`build-essential`, `make`, `git`) are never removed either. The script then shows what will be removed and what stays, asks you to type `yes`, and asks for the Thor's password once. At its end it prints the line to check the Thor with, matching what you chose.

To choose without the questions, give `--yes` with any of `--keep-fan`, `--keep-gpu-burn` and `--keep-stress-ng`. `--yes` alone removes the tool's own three parts.

| Removed, when chosen | How |
|---|---|
| The fan helper | A fan held by hand is first given back to the Thor (`nvfancontrol` is started). Then `/usr/local/sbin/thor_fan` and `/etc/sudoers.d/thor_fan` are deleted. |
| gpu-burn | The folder `~/gpu-burn`, and `~/gpu-burn.old.*` left by a rebuild. |
| stress-ng | `sudo apt-get remove stress-ng`. |
| What the setup left in `/tmp` | `thor_fan`, `thor_*_setup.sh`, `gpu_burn_build.log`. |
| This PC's ssh key on the Thor, only with `--ssh-key` | Done last. The Thor then asks for its password again. Be sure you know that password. |

It never touches Jetson Linux, CUDA, tegrastats, the fan's own configuration, the power mode, the build tools or anything else in the account's home folder.

**It will not interrupt a test.** When `stress-ng`, `gpu_burn` or `tegrastats` is running on the Thor, a test is in progress: the script lists what it found and removes nothing. `--force` overrides this and ends the test. In a folder marked `SAFE_TEST_COPY` the script only reports.

**Checking that a Thor is uninstalled.**

```
bash install/linux/verify_thor_uninstalled.sh
```

This script only reads. It changes nothing on the Thor or the PC, starts no load, does not touch the fan and does not run tegrastats, so it can be run at any time, also during a test. It shows three lists:

- **Must be gone:** the fan helper, its sudo rule, a fan held by hand, `~/gpu-burn`, stress-ng, running stress loads, what the setup left in `/tmp`.
- **Must still be there:** Jetson Linux, tegrastats, and the fan under the Thor's own control.
- **Reported only:** whether the CUDA compiler and the build tools are there.

It ends with **THOR IS UNINSTALLED** (exit code 0) or **THOR IS NOT UNINSTALLED** and the count of what remains (exit code 1). Give it the options the uninstall printed at its end: `--keep-fan`, `--keep-gpu-burn` or `--keep-stress-ng` for a part that was kept on purpose (it is then reported, not judged, and the verdict names it), and `--ssh-key` when this PC's key was removed, so that is judged too. CUDA is only reported. With `--ssh-key` the Thor must ask for its password; the script then asks for it once to look at the rest.

**Uninstalling the PC.**

```
bash install/linux/uninstall_pc.sh --check
bash install/linux/uninstall_pc.sh
```

| Removed | Kept |
|---|---|
| The desktop icon and the application-menu entry, when they point at this folder | An icon that starts the tool from another folder |
| `venv/` | The tool's own files |
| `thor_monitor_settings.json` | `test_limits.json` |
| `install_logs/`, the `__pycache__` folders | `perf_data/`, `test_results/`, `status_logs/` (removed too with `--data`) |
| With `--ssh`: the remembered ssh identity of the Thor | This computer's ssh key, the network connections, the packages installed with `apt` |

It needs no password. It refuses while a Monitor is running from the folder, and in a folder marked `SAFE_TEST_COPY` it only reports. After it, a terminal that had the removed venv activated still shows `(venv)`: type `deactivate`.

**The order for testing the installer again:** `uninstall_thor.sh`, then `verify_thor_uninstalled.sh` until it says THOR IS UNINSTALLED, then `uninstall_pc.sh`, then `bash install/linux/install.sh`.

## Trying a New Version While a Test Runs

A long test must not be disturbed by trying a new version of the tool or its installer. Do not copy new files into the folder a test is running from. Try them in a copy that is marked as a safe test copy:

```
rsync -a --exclude perf_data --exclude test_results --exclude status_logs ~/repos/thor_perf_test/ ~/repos/thor_install_test/
touch ~/repos/thor_install_test/SAFE_TEST_COPY
```

Copy the new files into that copy. While the file `SAFE_TEST_COPY` is in a folder:

- **The installer there only checks.** It reports every step and changes nothing, whether or not **Check only** was asked for. On the Thor it only reads: the system's version, one line of `tegrastats`, and whether stress-ng, gpu-burn and the fan helper are there.
- **The Monitor there only runs against the simulated Thor.** Its title says so. It sends nothing to the real Thor, so it cannot start or stop a load there or change the fan.
- The checks in `simulation/` never reach the Thor in any folder.

Why the mark matters: a second Monitor pointed at the real Thor could end the running test. **Stop test** there, or a test of its own ending, stops every load on the Thor by name, and closing it hands a fan held by hand back to the Thor.

When the test is over, copy the new files into the real folder and install there. To use the copy for real, delete the file: `rm ~/repos/thor_install_test/SAFE_TEST_COPY`.

## Before the First Run

The installer (see Installing the Tool) checks and sets up everything in this section. By hand, the tool needs:

On the PC:

- Python 3 with Tk, and the Pillow package: `pip install pillow` in the tool's venv.
- Password-free ssh to the Thor, set up once: `ssh-copy-id apptronik@10.42.0.55`.

On the Thor:

- `stress-ng` for the ARM and Memory stress tests.
- The CUDA compiler and `gpu-burn` built in `~/gpu-burn` for the GPU stress test.
- The fan helper, to set the fan from the tool.

All three are installed by the Thor setup; see **Setting Up a Thor**. The tool offers it by itself for a Thor that lacks any of them.

The tool asks the Thor what it has when a recording starts and shows the answer beside the settings: the core count, the power mode, the first trip point, and whether each stress tool is ready.

## Starting the Tool

After an installation, start the tool from its desktop icon. From a terminal:

```
cd ~/repos/thor_perf_test
python3 run_thor_monitor.py
```

| Command | What it does |
|---|---|
| `python3 run_thor_monitor.py` | Uses the Thor at the IP address in **Settings** (10.42.0.55 until it is changed). |
| `python3 run_thor_monitor.py --host 10.42.0.60` | Uses the Thor at another address, and saves it in Settings. `user@address` sets the ssh user too. |
| `python3 run_thor_monitor.py --sim` | Runs against a simulated Thor. The numbers are made up; use it to learn the tool. |
| `python3 run_thor_monitor.py --load file.csv` | Opens a saved result at start, as **Load CSV** does. Nothing is recorded and no Thor is needed. |

## The Window

From top to bottom:

- **The header.** The logo with the version on it, the title, and the running figure. Under the title are the newest tj, input power and peak tj.
- **The status row.** The tool's name and version, the link to the Thor, the state (IDLE, RECORDING, the test running and its time left, FILE LOADED), and the red **STOP TEST** button.
- **The toolbar.** One row of buttons with their names under them. A note at the right says what the last button did.
- **The settings of a run.** The Thor in use (set in **Settings**), the test time in minutes for each stress button (ARM, GPU, Memory, All), the sample interval in seconds, and the tj limit at which the loads are stopped.
- **The values line.** The newest sample in words, or the sample under the mouse.
- **The signal list.** Every signal with a tick box, its value now and its peak, in groups: Temperature, Power, Load and Fan. Untick a signal to take its line off the plot. Each group's heading has its own tick box: untick it to take that group's whole band off the plot, which gives its height to the bands that remain. The group is still recorded and saved. Click a group's name to fold or unfold its rows; folding hides the rows, not the lines on the plot. The list has its own scrollbar, and the mouse wheel scrolls it. Before a recording starts it lists every signal the tool knows; once samples arrive it lists what this Thor reports.
- **Time remaining.** Under the signal list, in a frame of its own: the time left of the running test in large figures, a bar that fills as the test runs, and the test's name. After a test it reads `--:--` and **Stress test ended**, whichever kind of test it was; before the first test, `--:--` and **no test running**.
- **The plot.** Temperature, power, load and fan speed on a common time axis.
- **Tests.** One line per test in the record, with a scrollbar. **Expand tests** shows ten lines instead of three; **Contract tests** goes back.
- **Status Log.** Every note with its time. See **The Status Log**.

![The toolbar's buttons (an illustration built from the tool's icons)](images/toolbar.png)

## The Buttons

| Button | What it does |
|---|---|
| Start baseline | Starts recording the Thor's statistics. While recording, the button reads **Stop recording**. Stopping the recording also stops a running test. |
| ARM stress | Loads every CPU core with `stress-ng` for the test time. Starts the recording if it is not running. |
| GPU stress | Loads the GPU with `gpu-burn` for the test time. |
| Memory stress | Loads the memory: four `stress-ng` workers write and check half of the free memory, over and over, for the test time. |
| Full stress | Runs the ARM, GPU and Memory loads together. Its icon carries a small "run" triangle. If gpu-burn is not built, it runs the other two and says so. |
| Stop test | Ends the loads on the Thor now. The recording continues for the cool-down. **STOP TEST** in the status row does the same. |
| Pause plot | Freezes the plot. The recording continues. The button then reads **Run plot**. |
| Newest | Returns to the newest data with the plot running. |
| Zoom in, Zoom out | Halves or doubles the time shown. The mouse wheel over the plot does the same. |
| Fit plot | Shows the whole record. |
| Clear plot | Empties the record. If it is not saved, the note asks for a second press. |
| Save results | Writes the CSV and its summary into `perf_data`. |
| Load CSV | Opens a saved result. Not available while recording. |
| Settings | Opens the settings: theme and temperature unit. |
| Help | Opens this help. The F1 key does the same. |

The four stress buttons are greyed while a test runs. The two stop buttons are greyed when none runs.

## Running a Test

1. Check that the line under the toolbar names the right Thor. Its IP address is set in **Settings**.
2. Press **Start baseline**. The link shows the Thor's name and the plot starts within a few seconds.
3. Let the Thor idle for about five minutes. The idle temperature of the test's result is the average of the minute before the test.
4. Check **Test time (min)**. There is a box for each stress button: ARM, GPU, Memory and All. They start at the defaults from **Settings** (10 minutes for ARM, 5 for the others on a new install). Change a box to use another time for this run only.
5. Press **ARM stress**, **GPU stress**, **Memory stress** or **Full stress**. The stretch under test is shaded on the plot and the state shows the time left.
6. When the time is up the loads end by themselves. The result panel comes up with PASS, FAIL or ABORTED, and the test's report is written into `test_results`.
7. Read the result, then press **Close** or Esc. No other test starts while the panel is up.
8. Leave the recording running for a five-minute cool-down.
9. Press **Save results**, then **Stop recording**.

A test does not wait for its time when a limit is reached: the moment tj reaches the pass limit (or the NVMe drive, the board sensor or the input power reaches a limit that is set for it), the loads are stopped and the test has failed.

Several tests can go into one record: start the next one after the cool-down. Each gets its own line in the results table.

## Reading the Plot

- **Average input power.** The line at the top of the plot gives the input power (VIN) averaged over the last 10 seconds, at the newest sample or at the time under the mouse. While a test runs below 100 % load it also names that load, for example `Average input power, last 10 s: 38.6 W   CPU load 50 %`. The same average is on the values line and beside the logo. Use it as the power of a load below 100 %: such a load switches on and off ten times a second, far faster than the samples arrive, so single samples fall on its high or its low part.

- **Temperature.** One line per thermal zone. `tj` is the hottest junction on the chip and is the thick gray line. The dashed line is the pass limit of tj from `test_limits.json` (80 °C as delivered, which is this Thor's first trip point). **NVMe drive** and **board sensor** are outside the chip: the drive's own sensor and the board's `tmp451` sensor (its own reading, and its remote reading). They show whether the drive and the board heat-soak while the chip looks fine. The peak, the margin and the stop limit apply to `tj` only; the drive and the board sensor are judged only when a limit is given for them (see Test Limits).

  What each temperature in the signal list is:

  | Signal | What it measures | Follows |
  |---|---|---|
  | `tj` (hottest junction) | The highest of all the temperature sensors inside the chip at that moment. | Whatever is hottest: the ARM cores, the GPU or another part of the chip. It covers both, and it is the one the limits judge. |
  | `cpu` | The sensors at the ARM processor cores. | The ARM cores only. It does not include the GPU. |
  | `gpu` | The sensors at the GPU. | The GPU. The Thor reports it only while the GPU is powered, so it can be missing from the list on an idle Thor or in a test that does not use the GPU. |
  | `soc012`, `soc345` | Two groups of sensors in other regions of the chip. | The chip as a whole, not one kind of core. |
  | NVMe drive, board sensor | Outside the chip (see above). | Heat soak of the drive and the board. |

  For a GPU stress test, read `gpu` when it is listed, and `tj` otherwise: in a test that loads only the GPU, the GPU's sensors are usually the hottest, so `tj` then follows the GPU. `cpu` is not a stand-in for the GPU.
- **Power.** The total input power (VIN), the CPU rail and the GPU rail. The dashed line at 120 W is the power mode (`power_mode_w` in the limits file); it appears once the power is high enough to matter.
- **Load.** The average load of the CPU cores, the load of the GPU, and the fan's drive (its PWM setting as a percentage of full).
- **Fan.** The fan's speed in RPM. This band and the fan's drive appear only when the Thor reports them. The memory in use is on the values line above the plot, in GB.
- **Shaded stretches** are the tests, named at their lower left.
- **The dot** marks the highest tj in view.
- **The mouse** over the plot draws a line at a time. The legends, the signal list and the values line then show the values at that time.
- **The scrollbar** under the plot moves through the record when it is zoomed in.

![The plot with an ARM test and an ARM + GPU test (simulated data, not measurements of the Thor)](images/chart_simulated.png)

## The Status Log

The log at the bottom keeps every note the tool makes, each with its time. Its buttons work as in AxonDrive:

| Button | What it does |
|---|---|
| Hide log / Show log | Hides the log's text so the plot gets the height. The row of buttons stays. Lines are still collected while it is hidden. |
| Copy all | Copies the whole log to the clipboard. |
| Save ... | Writes the log to `status_logs/thor_monitor_status_<date>_<time>.txt` beside the tool. The file's name appears at the right of the buttons. |
| Clear | Empties the log. |
| Expand log / Contract log | Shows eighteen lines instead of five, and back. |

Text in the log can be selected with the mouse. Ctrl+C copies the selection and Ctrl+A selects everything.

## The Results Table

The **Tests** list under the plot has these columns:

| Column | Meaning |
|---|---|
| Test | The loads that ran: ARM stress, GPU stress, Memory stress, or a combination such as ARM + GPU + Memory stress |
| Started | The PC's clock when the test's first sample arrived |
| Minutes | How long the load ran |
| Idle | The average tj over the minute before the test |
| Peak | The highest tj during the test |
| Hottest | The zone that was hottest at the peak |
| Final min | The average tj over the test's last minute |
| Margin | The pass limit of tj minus the peak. Negative when the test failed on tj. |
| Input W avg / peak | The input power during the test |
| Cool-down | The time after the test until tj was within the cool-down band (5 °C) of the idle value |
| Result | The test's verdict: PASS, FAIL with the limit that was reached, or ABORTED with the reason. "still rising at the end" is added to a PASS when the last minute was 0.5 °C or more above the minute before it, which means the test was too short to settle. A saved file keeps each verdict. |

## Long Tests

A test can run up to 30 days (43200 minutes). For a 24-hour test type 1440 in the test-time box.

| Test | Minutes | Sample every (s), at least |
|---|---|---|
| 24 hours | 1440 | 1 (5 keeps the plot quick) |
| 7 days | 10080 | 4 |
| 30 days | 43200 | 13 |

- **Sample interval.** At one sample a second a 24-hour test is 86,400 samples, and the plot slows down. Set **Sample every (s)** to 5 or 10 before **Start baseline**; the interval cannot be changed while recording.
- **No more than 200,000 samples in one test.** When a stress button starts the recording itself, the tool lengthens the sample interval as far as the test needs and says so in the status log. When a recording is already running at too short an interval, the test is not started and the note says what interval to set.
- **Keep the PC awake.** The loads run on the Thor through the PC's ssh link. If the PC suspends, or the cable is pulled, the link drops, the loads end and the test is ABORTED. Turn off automatic suspend for the length of the test.
- **The data is kept while the test runs.** Every 10 minutes (every hour in a test of more than 6 hours) the test's data so far is written into `test_results` as `thor_test_<date>_<time>_<loads>_RUNNING_data.csv`, over the last copy. When the test ends, its report and data file replace it. After a crash or a power cut of the PC, **Load CSV** opens the RUNNING file.
- **The countdown** shows hours, minutes and seconds.
- A test is still stopped, and fails, the moment a limit is reached, however long it was asked to run.

## The Test Result and Report

Every test ends with a verdict:

| Verdict | When |
|---|---|
| **PASS** (green) | The test ran its full time and no limit was reached. |
| **FAIL** (red) | A pass / fail limit was reached. The test was stopped at that moment. |
| **ABORTED** (orange) | The test did not run as asked: stopped by the operator, the recording stopped, the link to the Thor lost, a load that did not start or ended early, tj at the stop limit while that is set below the pass limit, or the window closed. |

The result panel comes up over the window when the last load of the test has ended. It shows the verdict in large letters, the reason for a FAIL or ABORTED, when the test started and how long it ran, and a table with one row per performance metric:

| Column | Content |
|---|---|
| Metric | What was measured: the peak of tj, of the NVMe drive, of the board sensor and of the input power; then, for information, the peak of each thermal zone and power rail, the average loads, the fan and the memory in use |
| Measured | The value over the test, in the display unit |
| Limit | The limit from `test_limits.json`, "not set" for a metric with an empty limit, blank for a figure given for information |
| Result | PASS or FAIL for a metric with a limit, "not judged" for one without. The last row says whether the test ran its full time. |

The buttons of the panel:

- **Show Report** shows the report file's text.
- **Plot** draws the test's data: the minute before the test and the test, every signal, with the pass limit of tj and every other limit that is set drawn in. The mouse reads values off the lines as on the main plot.
- **Re-Run Test** closes the panel and starts the same test again, with the test time its box holds now. On the report and the plot the same place holds **Result**, which goes back to the verdict.
- **Close**, Esc or Enter closes the panel. **Last test result**, beside **Expand tests**, brings it back.

The recording goes on behind the panel, so the cool-down is still recorded. The panel is drawn inside the window, as in AxonDrive.

Two files are written into the `test_results` folder beside the tool when the test ends, named `thor_test_<date>_<time>_<loads>_<PASS|FAIL|ABORTED>`:

- `..._report.txt`: the verdict and its reason, the test, the Thor, the start time, the time run and asked, the limits file, the table of metrics against their limits, and the events of the test. Temperatures are in °C.
- `..._data.csv`: the samples from one minute before the test to its end, in the same form as a saved result. **Load CSV** opens it.

The report is written at the end of the load, so it does not have the cool-down. **Save results** still saves the whole record with every test and its cool-down.

## Saved Files

**Save results** writes two files into the `perf_data` folder beside the tool:

- `thor_thermal_<date>_<time>_<tests>.csv`, the samples. `<tests>` names the tests in the record, or `baseline` when there are none.
- The same name ending `_summary.txt`, a text report of each test and the events.

The CSV has one row per sample:

| Column | Content |
|---|---|
| `time` | The PC's clock when the sample arrived |
| `t_s` | Seconds since the record's first sample |
| `tj_c`, `cpu_c`, `gpu_c`, `soc012_c`, `soc345_c` | Temperatures in °C, one column per thermal zone |
| `nvme_c`, `board_c`, `board2_c` | The NVMe drive and the board sensor (its own and its remote reading), in °C. Present only when the Thor reports them. |
| `vin_w`, `cpu_rail_w`, `gpu_rail_w` | Input power and the two rails, in W |
| `cpu_load_pct`, `gpu_load_pct` | Loads in percent |
| `fan_pct`, `fan_rpm` | The fan's drive in percent and its speed in RPM. Present only when the Thor reports them. |
| `cpu_mhz`, `ram_mb` | The fastest core's clock and the memory in use |
| `test` | The loads running at that sample, joined by `+`: `arm`, `gpu`, `mem`, `arm+gpu+mem`, or empty |
| `event` | Starts, ends and stops |
| `schema` | The number of the file's layout, in the first row only. Files of 0.1.41 and later have it; the current layout is 2. |

**Older files stay loadable.** **Load CSV** reads the columns by their names and the layout by its `schema` number. A file without that column is layout 1, which is every file saved before 0.1.41. When a later version renames or changes a column, it raises the number and keeps a table of what each older layout called it, so older files load as before. A column a file does not have is simply left empty in the plot, and a file from a newer version than the tool loads with the columns the tool knows; the status log says so.

Temperatures in the files are always in °C, whatever unit the window shows.

Closing the window with samples that were never saved keeps them in a file ending `_autosave.csv`.

## Settings

Press **Settings** in the toolbar. Press it again, or **Close settings** at the top right of the page, to go back to the plot. The page scrolls under its heading: use the scrollbar at its right edge or the mouse wheel to reach the fan setting and the limits table in a small window. **Close settings** stays in view.

The page saves itself when it is closed, by **Close settings**, by the toolbar button or when the tool closes: the fan speed, whether the tests hold the fan, the default test times, the Thor's address, the unit and the theme, including a value that was typed or ticked and not applied. The line beside **Close settings** says when it was saved, or in red what could not be saved. The settings are kept in `thor_monitor_settings.json` in the project folder.

- **Theme.** Dark or Light. The choice is saved at once and applied when the tool starts. **Restart now** restarts the tool; it is refused while recording.
- **Temperature unit.** Celsius or Fahrenheit. It is applied at once to the plot, the signal list, the values line, the results table and the stop limit. Saved files stay in °C.
- **Thor IP address.** The address the tool reaches the Thor at over ssh. The default is 10.42.0.55. Type the new address and press **Apply** or Enter; it is saved for the next start. An empty box goes back to the default. It cannot be changed while recording.
- **ssh user.** The account on the Thor, `apptronik` by default.
- **Default test times (min).** The time each stress button starts with: ARM stress, GPU stress, Memory stress and Full stress: 10 minutes for ARM and 5 for the others on a new install. The GPU and memory times start short on purpose; lengthen them once short runs look sound. Press **Apply** or Enter after a change. The new times are saved and copied into the boxes under the toolbar. Each can be 0.5 to 43200 minutes (30 days; a 24-hour test is 1440); an empty box goes back to the built-in default.

- **Thor fan.** Pick a fan speed with the arrows of the box (30 to 100 % in steps of 10) or type one, and press **Set fan** to hold the fan there. Press **Automatic** to give it back to the Thor. The box to the right of **Automatic** says who controls the fan now. See The Thor's Fan.
- **Stress load (%).** Two sliders, **CPU utilization (ARM stress)** and **GPU utilization (GPU stress)**, each from 10 to 100 % in steps of 5. The next ARM, GPU or Full stress that is started uses them; a test that is running keeps what it started with. At 100 % the load runs the whole time, as before. Below 100 % the load itself is unchanged: every one of the Thor's cores still computes FFTs, and the GPU still runs gpu-burn. A small runner on the Thor suspends and resumes the whole load like a PWM signal with a period of 100 ms: at 30 % the load runs for 30 ms and is suspended for 70 ms, over and over. The memory load always runs the whole time. The status log and the test's start event record the percentages, for example `Full stress started (5 min, CPU 50 %, GPU 30 %)`.
- **Pass / fail limits.** A read-only table of the limits in force, with the full path of the file they come from. See Test Limits.

## Test Limits

Every pass / fail limit is stored in one JSON file, `test_limits.json`, in the project folder beside `run_thor_monitor.py`. The **Settings** page shows the limits in a read-only table and gives the file's full path. Nothing in the tool writes the file.

**WARNING: changing the limits can damage the Thor.** A higher temperature limit lets a test run the Thor hotter before it fails or before the loads are stopped. Change a value only with the Thor's ratings in hand, and have the change reviewed.

| Limit | Key in the file | As delivered | What it does |
|---|---|---|---|
| PASS limit of tj | `tj_pass_max_c` | 80 °C | A test passes when its peak tj stays below this. 80 °C is this Thor's first trip point. It is the dashed line on the temperature plot. |
| Stop limit of tj (default) | `tj_stop_c` | 100 °C | The loads are stopped when tj reaches this. It is the starting value of the **Stop the loads at tj** box. |
| Stop limit of tj (highest allowed) | `tj_stop_max_c` | 114 °C | The highest value the stop box accepts. |
| PASS limit of the NVMe drive | `nvme_pass_max_c` | not judged | A test fails when the drive's peak reaches this. |
| PASS limit of the board sensor | `board_pass_max_c` | not judged | A test fails when the board sensor's peak reaches this. |
| PASS limit of the input power | `vin_pass_max_w` | not judged | A test fails when the input power's peak reaches this. |
| Settled within | `settle_drift_c` | 0.5 °C | A test is "still rising at the end" when its last minute is this much above the minute before. |
| Cool-down band | `cooldown_band_c` | 5 °C | The cool-down time runs until tj is within this of its idle value. |
| Lowest manual fan speed | `fan_manual_min_pct` | 30 % | The lowest fan speed Settings accepts when the fan is set by hand. |
| Power mode line | `power_mode_w` | 120 W | The dashed line on the power plot. For reference; not a pass / fail limit. |

How the file is used:

- It is read once, when the tool starts. Edit it in a text editor, save, and restart the tool.
- Temperatures in the file are always in °C. The table shows them in the unit chosen in Settings.
- `null` means "not judged". Only the three optional limits (drive, board sensor, input power) may be `null`.
- A value changed from the delivered one is marked **(changed)** in the table.
- A value that is missing, not a number, or outside the range the tool accepts is not used: the built-in value stays in force, and the problem is shown in red under the table and in the status log. The accepted ranges are listed in the file under `_bounds`.
- Two bounds are in the code and no edit of the file can pass them: the loads are always stopped by 114 °C (the Thor shuts itself down at 114.5 °C), and the pass limit of tj cannot be set above 110 °C.
- If the pass limit of tj is set above the first trip point the Thor reports, the status log says so when the recording starts.
- The saved summary names the limits file and the limits each result was judged against.
- `sha256sum -c sha256sums` reports `test_limits.json` as FAILED once the file has been edited. That is a quick way to see whether a PC runs the delivered limits.

## The Thor's Fan

The Thor controls its own fan through a service called `nvfancontrol`. On this Thor the fan's drive was seen to stay near 30 % while tj rose to 78 °C, so Settings can hold the fan at a speed chosen by hand.

- **Set fan** stops `nvfancontrol` on the Thor and holds the fan's drive at the percentage in the box, from the lowest manual fan speed in `test_limits.json` (30 % as delivered) to 100 %.
- **Automatic** ends the hold and starts `nvfancontrol` again, so the Thor controls the fan.
- **During each test, hold the fan at this speed, and return it to Automatic when the test ends.** With this ticked, every stress button sets the fan to the speed in the box when the test starts, and the tool gives the fan back to the Thor when the test ends, whatever the verdict. Unticked, tests leave the fan as it is. **Set fan** ticks the box and **Automatic** clears it, so the two buttons choose how the tests run as well; the box can also be ticked or cleared by hand. The choice is kept between sessions.
- A test's report and result panel say how the fan was run: the Thor's own control, held at N % for the test, or held by hand from Settings. A PASS with the fan held at 100 % is not a PASS under the Thor's own fan control, so compare like with like.
- If the Thor refuses the fan setting at the start of a test (the helper is not installed, for example), the test runs on with the fan as it was and the report says the speed was not set.
- The box to the right of **Automatic** shows what the Thor itself reports: **AUTOMATIC: the Thor controls it** in green, **MANUAL: held at N %** in orange, or a red line when the fan is not held or the Thor could not be asked. It is read each time the Settings page opens and after every change.
- The hold is a small loop on the Thor, run as a service of its own (`thor-fan-hold`), that checks the drive twice a second. It is needed because the Thor's kernel also owns the fan (as a cooling device tied to the trip points) and puts the drive back to its own level a few seconds after a write.
- The hold only ever raises the drive. When the kernel asks for more than was set by hand, because the chip is past a trip point, the kernel's higher value stands.
- When the tool closes, a fan held by hand is given back to the Thor automatically: the hold ends and `nvfancontrol` is started again. The terminal says so. The same happens at **Restart now**.
- If the tool is killed or the link is lost before it can do that, the fan stays as set until the Thor restarts. Start the tool again and press **Automatic**, or run the command under Troubleshooting.
- While recording, each change is written into the record as an event, and the Fan group of the plot shows the drive and the speed.
- A fan held too low under load lets the Thor overheat. The stop limit of tj still stops the loads, and the Thor's own protection is unchanged.

The fan can only be set after a small helper has been installed on the Thor, once. It lets the `apptronik` account run that one helper as root without a password, and nothing else. On the PC:

```
cd ~/repos/thor_perf_test
scp thor_setup/thor_fan_setup.sh thor_setup/thor_fan apptronik@10.42.0.55:/tmp/
ssh -t apptronik@10.42.0.55 bash /tmp/thor_fan_setup.sh
```

The Thor setup does the same (see Setting Up a Thor). The first command copies the helper and its setup script; the second asks for the Thor's password once and installs it. Run both again whenever a new version of the tool brings a changed `thor_setup/thor_fan` (0.1.18 and 0.1.20 did). The tool checks the helper's version at every **Set fan** and says in red when the Thor still has an older one. To check it from the PC: `ssh apptronik@10.42.0.55 sudo -n /usr/local/sbin/thor_fan status` answers with a line such as `fan=auto pwm=82 rpm=1789`.

Why the Thor's own control holds the fan low: the fan table in `/etc/nvfancontrol.conf` on this Thor is written against the margin to 115 °C. As read on December 4, 2026, it keeps the drive at 77 of 255 (30 %) while the margin is 45 °C or more, that is up to about 70 °C, and reaches full drive only at a margin of 15 °C, about 100 °C. A fan that stays near 30 % through most of a test is that table at work, not a fault.

## Safety

The tool never leaves the Thor under load unattended:

- Each load is started with its time limit, so it ends on the Thor by itself even if the PC or the cable fails.
- A running test is stopped, and fails, when tj reaches the pass limit or another limit that is set is reached.
- The loads are stopped when tj reaches the **Stop the loads at tj** limit (100 °C by default, between 50 °C and the highest the limits file allows, 114 °C at most).
- The loads are stopped when the recording stops, because the limit cannot be watched without it.
- The loads are stopped when the window is closed.
- If the statistics stop arriving during a test, the tool says so in red and tells the Thor to stop the loads.
- A GPU test is not started while the Thor is in the MAXN power mode. NVIDIA describes MAXN as experimental and advises against long heavy workloads in it. Set the 120 W mode on the Thor first: `sudo nvpmodel -m 1`.

The Thor's own protection is separate from this tool: it throttles and shuts down at its trip points by itself.

## The Simulated Thor

`--sim` replaces the Thor with a small model: about 35 °C idle, about 54 °C with the ARM cores loaded, hotter with the GPU, a little warmer with the memory load, and a fan that follows the temperature. Every button works, including save and load. The numbers are invented and say nothing about the real Thor. The window's title shows SIMULATED THOR.

## Known Limitations

- The macOS installer was run on a real Mac with the Thor (0.1.42) and the Windows installer on a real Windows PC without one (0.1.44, this PC's steps). Not yet run on real hardware: the Thor's steps from Windows, the Mac's application icon made by the installer, and Ubuntu under Windows (WSL).
- A load below 100 % (Settings, Stress load) has been measured with a stand-in load, not yet on the Thor. The CPU load follows the setting closely. The GPU's real load may come out higher than the setting, because the work gpu-burn has already handed to the GPU keeps running while gpu-burn is suspended; read the GPU load and the GPU rail on the plot for what was reached.
- One Thor at a time.
- The GPU stress test needs gpu-burn on the Thor; until it is built the button reports that and does nothing.
- The plot keeps every sample in memory. At one sample a second, a day is about 86,000 samples, which is more than it has been tried with.
- The times on the plot are the PC's clock at arrival, not the Thor's clock.
- The fan, the NVMe drive and the board sensor are read from the Thor's hardware-monitor files. Whatever this Thor does not have is simply absent from the plot and the file.
- As delivered, the tool does not judge the NVMe drive, the board sensor or the input power: their limits in `test_limits.json` are empty. Compare them with the drive's and the board's own ratings, or enter limits from those ratings.
- The GPU load is read from `nvidia-smi` on the Thor, because the Thor's `tegrastats` prints the GPU's clock but no load percentage. If `nvidia-smi` gives no number, the GPU load line stays empty; the GPU rail power then shows whether the GPU is working.
- The memory load heats the memory and the chip, but `tegrastats` has no temperature sensor on the memory itself.
