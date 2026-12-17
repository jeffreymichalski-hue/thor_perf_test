# What's New

## 0.1.45

- **The load of the ARM and the GPU stress can be set from 10 to 100 %.** Settings has two sliders, **CPU utilization (ARM stress)** and **GPU utilization (GPU stress)**. Below 100 % the load is unchanged (all cores compute FFTs; the GPU runs gpu-burn) and is suspended and resumed like a PWM signal with a period of 100 ms. Full stress uses both; the memory load always runs the whole time.
- **The average input power is shown at the top of the plot:** the input power over the last 10 seconds, also on the values line and beside the logo. It is the number to read for a load below 100 %.
- Stopping a test also ends a load that is suspended at that moment.

## 0.1.44

- **The Mac installer sets the icon's permissions.** On the first real Mac the icons opened the tool only after their permissions were set by hand. The installer now makes the application and its starter readable and executable and clears macOS's marks from them.
- The file "Thor Stress Test Monitor.command" is kept on the Desktop beside the application, pointed at the installed version, as a second way to start the tool.

## 0.1.43

- **On a Mac the icon is an application with the Thor logo.** The installer puts "Thor Stress Test Monitor" on the Desktop as a small application that carries the tool's logo and opens the tool without a Terminal window. Before, it was a file ending `.command` with macOS's plain picture, which was hard to find. (0.1.44 keeps the old file beside it.)
- The Mac installer has been run on a real Mac (0.1.42): 19 of 19 steps.

## 0.1.42

- **gpu-burn builds on the Thor again.** The current gpu-burn source names its GPU kernel file `compare.fatbin`; the Thor setup looked only for the older `compare.ptx` and reported a good build as failed. Both names are accepted now.
- `uninstall_pc.sh` finds a Monitor running from the folder with Python; the shell's own reading of the process list found none on one PC.

## 0.1.41

- **Earlier recordings can always be taken along.** After a successful installation the installer offers to copy the recordings (`perf_data`), test results (`test_results`) and status logs (`status_logs`) of the other installed versions, and of the folder it was started from, into the new version's folders. They are copied, not moved, and nothing is overwritten: a file of the same name with other contents is copied beside it with the folder it came from in its name.
- **Recordings carry the number of their layout.** A saved CSV has a last column `schema`. **Load CSV** uses it to read files of older layouts, so recordings stay loadable when the format changes. Files saved before 0.1.41 have no such column and load as layout 1.
- Removing an older version no longer keeps its folder because of files that were already copied into the new version.

## 0.1.40

- **Versions are installed side by side.** Installing a new version no longer needs the old one removed first, and nothing of the old one is touched while the new one is installed. If the installation fails, the version in use keeps working.
- **The desktop icon moves to the new version only once the new version loads.**
- **At the end the installer lists the installed versions** and, after a success, asks whether the older ones are to be removed. What they recorded is moved into the new version's folder first; a version with a Monitor running from it is left alone.
- The settings of the newest installed version are taken along into a new one.

## 0.1.39

- **When the Thor does not answer, the installer now leads through it.** It tries the addresses a Thor usually has (the given one, then 192.168.55.1 on a USB-C cable). If none answers, it says to check the Ethernet connection and gives NVIDIA's instructions for setting up a Thor's network, with a button that opens them. Then it asks for the Thor's address in a field.
- **A caution before this computer's Ethernet is changed.** When the Thor's address is outside this computer's ranges, the offer to set up Ethernet in the Thor's range says that this can break other programs and connections, and that the organization's IT department should be informed or asked for assistance. The same caution is on each change itself.
- In Ubuntu under Windows (WSL) the installer does not try to change the Ethernet, which belongs to Windows; it says how. See Installing on macOS and Windows in the user guide.

## 0.1.38

- **The tool is installed in a folder of its version.** By default the installer copies the tool into `~/thor_perf_test_v0.1.38` (the version in the name) and installs it there; the folder it was started from is left as it is. `--here` installs in the folder the files are in, as before; `--dest FOLDER` names another folder. A check, the Thor setup and a safe test copy stay where they are.
- **`requirements.txt`.** Every Python package the tool needs is named there, and the installer loads the file into the tool's own venv with pip (Pillow, and pytest for the checks), also when the computer already has Pillow of its own.

## 0.1.37

- The checks in `simulation/` no longer touch the real desktop icon. Before, a run of the checks rewrote the icon on the Desktop and in the application menu so that it pointed into a temporary folder, and the icon stopped starting the tool. Run the installer once to put the icon right.

## 0.1.36

- **The Thor uninstall never removes CUDA.** CUDA came with the Thor's system and other programs use it. The CUDA question and the `--cuda` option are gone from `uninstall_thor.sh` and `verify_thor_uninstalled.sh`; CUDA is only reported.
- The uninstall now always asks about gpu-burn. On a Thor without an older build folder the question was skipped and gpu-burn removed without it.
- The Thor setup puts the package `nvidia-cuda-dev` back when CUDA's packages have lost it (0.1.34's CUDA option removed only that package, which left CUDA to be deleted at the next `apt autoremove`). The check script reports that state too.

## 0.1.35

- **Time remaining** reads **Stress test ended** after every kind of test. It used to name the load ("GPU stress ended").
- The user guide's Reading the Plot now says what each temperature is: which one follows the GPU, which the ARM cores, and which covers both.

## 0.1.34

- **The Thor uninstall asks about each part** before anything is removed, because other programs on a Thor may use some of them: the fan helper, gpu-burn, stress-ng (Enter removes), and the CUDA compiler (Enter keeps). The build tools (`build-essential`, `make`, `git`) are never removed. `--keep-fan`, `--keep-gpu-burn`, `--keep-stress-ng` and `--cuda` choose without the questions.
- `verify_thor_uninstalled.sh` takes the same `--keep-...` options: a part kept on purpose is reported, not judged.

## 0.1.33

- **Installers for macOS and Windows**: `install/mac/install.command` and `install\windows\install.bat`. They run the same checklist as the Ubuntu installer, and the same Thor setup: the Thor's steps go through ssh and the scripts in `thor_setup`, so a Thor is set up identically from every system. See Installing on macOS and Windows in the user guide.
- On a Mac and on Windows the installer installs no system packages and changes no network address on the computer; a step that lacks something says how to get it. The icon is a `.command` file on a Mac's Desktop and a shortcut on a Windows Desktop.
- These two forms are checked against stand-ins only. They have not been run on a real Mac or a real Windows PC yet.

## 0.1.32

- `uninstall_pc.sh` now finds a Monitor running from its folder by reading `/proc` itself; on AL-0427 the earlier way did not find it, so the script would not have refused. `uninstall_thor.sh` reads its "yes" from where it was started.

## 0.1.31

- **Uninstall scripts**, in `install/linux`: `uninstall_thor.sh` takes off a Thor what the Thor setup installed, `uninstall_pc.sh` takes the installation off the PC, and `verify_thor_uninstalled.sh` checks, read only, that a Thor is uninstalled. See Uninstalling in the user guide.
- The Thor uninstall refuses while a test is in progress on the Thor, and the PC uninstall refuses while a Monitor runs from the folder. In a safe test copy both only report.
- The checks in `simulation/` now pass when they are run inside a safe test copy.

## 0.1.30

- **Thor setup, for every Thor.** The tool tests many Thors, and a Thor may arrive long after the tool was installed. The installation now has two halves: this computer, and the Thor. The Thor's half runs alone as the **Thor setup** (`install.sh --thor-setup`); `--pc-only` runs this computer's half alone.
- **The tool notices a Thor that is not set up.** At every connect it asks the Thor for tegrastats, stress-ng, gpu-burn and the fan helper. When the Thor does not answer or lacks something, **Set up this Thor ...** appears beside the link status and the status line names what is missing. **Settings** has **Thor setup ...** at any time. The tool asks the Thor again when the setup's window closes.
- **CUDA and gpu-burn are installed and built by the setup**, after a yes. Before, a missing gpu-burn was only a remark.
- **Everything installed on a Thor is a script in `thor_setup`**, copied to the Thor and run there: `thor_stress_setup.sh`, `thor_gpu_setup.sh`, `thor_fan_setup.sh`, beside the helper `thor_fan`. Each can be run by hand on a Thor.
- **Another Thor at the same address** is recognized: the setup offers to forget the earlier Thor's ssh identity, then gives the new Thor this computer's key.
- A check-only run of the installer now saves its checklist in `install_logs` too.

## 0.1.29

- **A safe test copy.** A copy of the tool's folder with a file named `SAFE_TEST_COPY` in it cannot disturb a Thor under test: the installer there only checks, and the Monitor there only runs against the simulated Thor. See Trying a New Version While a Test Runs in the user guide.

## 0.1.28

- The README and the user guide have a **Linux Installation** section: making the folder, copying the files into it, and making the scripts executable (`chmod +x`), before the installer runs.

## 0.1.27

- The installers have a folder per system: `install/linux`, `install/mac`, `install/windows`. The Ubuntu installer is now started with `bash install/linux/install.sh` (0.1.26 had `install.sh` in the tool's folder; delete that file and `run_thor_install.py` there).

## 0.1.26

- **An installer for Ubuntu**: `bash install/linux/install.sh`. A checklist with large green check marks and red Xs sets the tool up on a PC or on the Thor itself: Python, the network and the Thor's address, ssh, the checks of the Thor, the venv, a desktop icon. It ends with INSTALL SUCCEEDED or INSTALL FAILED. See Installing the Tool in the user guide.
- The tool can run **on the Thor itself**: type `local` as the Thor's address in Settings (the installer does it), and nothing goes through ssh.

## 0.1.25

- A test can run up to 30 days (it was 4 hours): type 1440 for a 24-hour test, 43200 for 30 days. The countdown shows hours.
- While a test runs, its data so far is written into `test_results` every 10 minutes (hourly in a test of more than 6 hours), so a long test survives a crash of the PC.
- A test that would record more than 200,000 samples gets a longer sample interval, or is not started until one is set.
- See Long Tests in the user guide before a long run: sample interval, keeping the PC awake.

## 0.1.24

- The **Settings** page saves itself when it is closed, including the fan speed and whether the tests hold the fan (manual) or leave it to the Thor (automatic). The line beside **Close settings** confirms it.

## 0.1.23

- **Set fan** now also ticks "During each test, hold the fan ...", so a test run after it ends with the fan back in Automatic, and the next test holds the fan again. **Automatic** clears the box.
- A Full stress test is one row in the Tests list and one stretch on the plot. Before, it split into two or three when its loads ended seconds apart.
- The saved summary gives each test's own verdict (PASS, FAIL or ABORTED).
- A Thor that did not answer, because it was still starting up, is asked again every few seconds.

## 0.1.22

- **Settings**, Thor fan: tick **During each test, hold the fan at this speed, and return it to Automatic when the test ends**. Each test then sets the fan at its start and gives it back to the Thor at its end.
- Each test's report and result panel say how the fan was run.

## 0.1.21

- The **All stress** button is now **Full stress**, and its icon carries a small "run" triangle. The test-time boxes say **Full**. The test itself is unchanged: the ARM, GPU and Memory loads together.
- The result panel has **Re-Run Test**, which starts the same test again.

## 0.1.20

- The fan-speed box in **Settings** has up and down arrows: 30 to 100 % in steps of 10.
- A box to the right of **Automatic** says who controls the fan: AUTOMATIC or MANUAL with the speed held, as the Thor reports it.
- The hold on the Thor now runs as a service of its own (`thor-fan-hold`), and the tool says in red when the Thor still has an older helper. **Install the helper on the Thor again.**

## 0.1.19

- When the tool closes, a fan held by hand is given back to the Thor's own control automatically.
- The Settings page is more compact, so it fits a full-screen window without scrolling.

## 0.1.18

- Fixed: a fan speed set by hand fell back to 30 % after a few seconds. The Thor's kernel was putting the fan back; the helper on the Thor now holds the speed. **Install the helper on the Thor again** (the user guide, The Thor's Fan).
- The hold never lowers the fan below what the Thor itself asks for.
- **Close settings** is at the top right of the Settings page and stays in view while the page scrolls.

## 0.1.17

- Fixed: after the fan helper was installed on the Thor, the recording stopped at once with "sudo: a password is required". The tool now uses `sudo` for `tegrastats` only where the Thor lets `tegrastats` itself run without a password.

## 0.1.16

- The **Settings** page has a vertical scrollbar, and the mouse wheel scrolls it.

## 0.1.15

- The folder **Save results** writes into is now `perf_data` (it was `thor_thermal_data`). Rename the existing folder to keep earlier results in one place: `mv thor_thermal_data perf_data`.

## 0.1.14

- A test is stopped the moment a pass / fail limit is reached, and has then failed. Before, a test ran on to the stop limit.
- Every test ends with a result panel: **PASS**, **FAIL** or **ABORTED** in large letters, and each metric against its limit. **Show Report** shows the report, **Plot** draws the test's data with the limits.
- Each test's report and data are written into the `test_results` folder.
- **Last test result**, beside **Expand tests**, brings the panel back. The Tests list and saved files keep each test's verdict.

## 0.1.13

- **Settings** has a **Thor fan** row: **Set fan** holds the fan at a speed chosen by hand, **Automatic** gives it back to the Thor. It needs a small helper installed on the Thor once; see The Thor's Fan in the user guide.
- `test_limits.json` has a new entry, `fan_manual_min_pct` (30): the lowest fan speed that can be set by hand.

## 0.1.12

- The GPU load is now read from `nvidia-smi` on the Thor. The Thor's `tegrastats` prints no GPU load percentage, so 0.1.11 and earlier showed 0 % while the GPU was fully loaded.

## 0.1.11

- The pass / fail limits are in one file, `test_limits.json`, in the project folder. **Settings** shows them in a read-only table with the file's full path and a warning: changing the limits can damage the Thor.
- A test's result is now PASS or FAIL against those limits. A FAIL names each limit that was reached. The NVMe drive, the board sensor and the input power can be given limits in the file; as delivered they are not judged.
- The dashed line on the temperature plot is the pass limit of tj from the file. The stop-limit box starts at, and is capped by, the file's values.
- A limits file with a bad value is reported in red in Settings and in the status log, and the built-in value is used instead.

## 0.1.10

- Each signal group's heading has a tick box. Unticked, the group's band leaves the plot and the other bands get its height. The group is still recorded and saved.

## 0.1.9

- The signal list scrolls, and each group (Temperature, Power, Load, Fan) folds and unfolds by a click on its heading.
- Before a recording starts the list shows every signal the tool knows, the fan and the board's temperatures included.

## 0.1.8

- Two temperatures from outside the chip are recorded, plotted and saved: the **NVMe drive** and the **board sensor** (`tmp451`).
- Each test's summary lists their peaks.

## 0.1.7

- **Memory stress**: a fourth load, also part of **All stress**. Its default time is 5 minutes.
- **Fan speed** is recorded, plotted in its own band and saved in the CSV, when the Thor reports it. The fan's drive is in the Load band.
- The values line shows the memory in use and the fan's speed.

## 0.1.6

- The GPU stress and All stress times start at 5 minutes (they were 30). ARM stress stays at 10.
- A GPU test is not started while the Thor is in the MAXN power mode.

## 0.1.5

- **Settings** has a default test time for each stress button: ARM, GPU and All.
- The line under the toolbar has a test-time box per button, starting at those defaults.

## 0.1.4

- **Time remaining**: a large countdown with a progress bar under the signal list.
- **Tests** list: its own scrollbar, and **Expand tests** for ten lines.
- **Status Log**: Hide / Show, Copy all, Save, Clear and Expand / Contract, as in AxonDrive. Saved logs go to `status_logs/`.
- The tests and the log keep their height in a short window; the plot takes what is left.
- Fixed: the signal list's heading read °C while Fahrenheit was shown.

## 0.1.3

- The Thor's IP address is set in **Settings** (default 10.42.0.55), with the ssh user. The line under the toolbar shows the Thor in use.

## 0.1.2

- **Help** button and F1: this help, inside the window.
- **Settings** button: dark or light theme, Celsius or Fahrenheit.
- The version is shown on the logo.
- User guide in `documentation/`, as markdown and PDF.

## 0.1.1

- Results are saved in the `thor_thermal_data` folder.

## 0.1.0

- First version: live plot, baseline recording, ARM / GPU / All stress, stop, pause, zoom, fit, clear, save and load.
