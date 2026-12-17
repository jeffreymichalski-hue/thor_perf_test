# Thor Stress Test Monitor

Live plots of the Jetson Thor's temperatures, power and load on this PC while a stress test runs on the Thor.
A stand-alone tool built the way AxonDrive is (same theme, banner, icon buttons), to be merged into it later.

## Linux Installation

By hand, before the installer runs: make the folder, copy the files, make the scripts executable. The same on an Ubuntu PC and on
the Thor itself. The folder here is `~/thor_perf_test`; any folder works.

1. Make the folder and its subfolders:

        mkdir -p ~/thor_perf_test/{src,simulation,help,images,thor_setup,documentation/images,install/linux,install/mac,install/windows}

2. Copy the files into the folders (72 files in 12 folders). When they were downloaded one by one into `~/Downloads`:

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

   `test_limits.json` belongs in the tool's folder itself, not in `simulation/`. When the tool came as one folder (an unpacked
   zip, a git clone): `cp -r <that folder> ~/thor_perf_test`.

3. Make the scripts executable (a downloaded file loses its permission to run):

        cd ~/thor_perf_test
        chmod +x install/linux/*.sh install/mac/install.command install/run_thor_install.py run_thor_monitor.py thor_setup/thor_fan thor_setup/*.sh
        ls -l install/linux/install.sh

   The last line must show permissions that begin with `-rwx`. Without this step `./install/linux/install.sh` answers
   "Permission denied"; `bash install/linux/install.sh` works either way.

4. Check that every file arrived whole (no output means all 71 match):

        cd ~/thor_perf_test
        sha256sum -c sha256sums 2>&1 | grep -v ': OK$'

5. Run the installer:

        cd ~/thor_perf_test
        ./install/linux/install.sh

## The Installer

    bash install/linux/install.sh            # Ubuntu: a PC that reaches the Thor over the network, or the Thor itself
    bash install/linux/install.sh --here     # install in this folder instead of ~/thor_perf_test_v<version>
    bash install/mac/install.command         # macOS (or double-click it in Finder)
    install\windows\install.bat              # Windows (or double-click it in Explorer)
    bash install/linux/install.sh --check    # report the state of every step, change nothing
    bash install/linux/install.sh --no-gui   # the checklist in the terminal
    bash install/linux/install.sh --thor-setup   # only the Thor's steps: for every further Thor
    bash install/linux/install.sh --pc-only      # only this computer's steps, with no Thor at hand

The installer's window asks first whether the tool will reach the Thor over the network (ssh) or run on the Thor itself, then works
through a checklist: Python / Tk / venv, the files against sha256sums, the network and the Thor's address, ssh without a password,
Jetson Linux and tegrastats on the Thor, stress-ng, CUDA and gpu-burn, the fan helper, the venv with Pillow, the settings, a desktop icon.
Each step is checked first and done only when missing; it asks before changing an address, installing a package or needing a
password. It ends with INSTALL SUCCEEDED or INSTALL FAILED and how to resolve what failed. Python 3 is the only thing it needs.
Each run's checklist is saved in `install_logs/` (a check-only run's too).

## Where it is installed

By default the installer copies the tool into `~/thor_perf_test_v<version>` (for 0.1.38: `~/thor_perf_test_v0.1.38`) and installs
it there: the venv with everything in `requirements.txt` loaded by pip, the settings, the recordings, and the desktop icon's
target. The folder the installer was started from is left as it is. `--here` installs in place; `--dest FOLDER` names the folder.
A check (`--check`), the Thor setup (`--thor-setup`) and a folder marked `SAFE_TEST_COPY` never copy anything.

Versions are installed side by side: a new version does not remove or touch the one in use, so a failed installation leaves you
working. The desktop icon is pointed at the new version only once it loads. At the end the installer lists the installed
versions. After a success it always offers to copy the earlier recordings, test results and status logs into the new version
(copied, never overwritten), and then asks whether to remove the older versions; their recordings are moved over first.
Saved CSVs carry a `schema` number so recordings of older layouts keep loading.

## macOS and Windows

The same installer and checklist; the start file finds a Python 3.8+ that has Tk (python.org's is the simplest) or says where to
get one. The Thor's side is identical from every system: ssh, and the scripts in `thor_setup` run on the Thor. On this computer's
side the installer installs no system packages and changes no network address on a Mac or on Windows; it says how. The icon is
the application "Thor Stress Test Monitor" on a Mac's Desktop and a shortcut on a Windows Desktop. See `install/mac/install_mac.md`,
`install/windows/install_windows.md` and the user guide, Installing on macOS and Windows.
**Checked against stand-ins only: not yet run on a real Mac or a real Windows PC.**

## Setting up a Thor

The tool tests many Thors, and a Thor may arrive long after the tool was installed. The installation therefore has two halves:
this computer (Python, venv, files, icon; once per PC) and the Thor (once per Thor). The installer runs both; the **Thor setup**
runs the Thor's half alone.

- At every connect the tool asks the Thor what it has: tegrastats, stress-ng, gpu-burn, the fan helper and its version. When the
  Thor does not answer or lacks something, **Set up this Thor ...** appears beside the link status; **Settings** has **Thor setup ...**
  at any time. It opens the Thor setup in its own window (`install/run_thor_install.py --thor-setup`) and the tool asks the Thor
  again when that window closes. It is not started while a test runs.
- Everything installed ON a Thor is a script in `thor_setup/`, copied to the Thor and run there; each can also be run by hand on a
  Thor, only does what is missing, and has `--check`:

        thor_stress_setup.sh   stress-ng (apt)
        thor_gpu_setup.sh      build tools and the CUDA compiler (apt), gpu-burn from GitHub, built for the Thor's GPU (CUDA 13 change included)
        thor_fan_setup.sh      thor_fan to /usr/local/sbin and its sudo rule
        thor_fan               the fan helper itself

- Another Thor at the same address: ssh refuses it because it remembers the last one. The Thor setup says so and, after a yes,
  forgets the old Thor's ssh identity (`ssh-keygen -R <address>`), then gives the new Thor this computer's key.
- It ends with THOR SETUP SUCCEEDED or THOR SETUP FAILED. It does not flash a Thor or install Jetson Linux.

## Uninstalling

    bash install/linux/uninstall_thor.sh --check       # what would be removed from the Thor; change nothing
    bash install/linux/uninstall_thor.sh               # remove what the Thor setup installed (asks for "yes" and the Thor's password)
    bash install/linux/verify_thor_uninstalled.sh      # READ ONLY: THOR IS UNINSTALLED / THOR IS NOT UNINSTALLED
    bash install/linux/uninstall_pc.sh --check         # what would be removed from this computer
    bash install/linux/uninstall_pc.sh                 # remove the icon, venv/, the settings, install_logs/

- `uninstall_thor.sh` asks about each part first, because other programs on the Thor may use some: the fan helper [Y/n], `~/gpu-burn`
  [Y/n], stress-ng [Y/n]. CUDA (it came with the Thor's system) and the build tools are never removed. Without the
  questions: `--yes` with `--keep-fan`, `--keep-gpu-burn`, `--keep-stress-ng`. `--ssh-key` also removes this PC's ssh key from
  the Thor. It refuses while stress-ng, gpu_burn or tegrastats runs on the Thor (a test in progress); `--force` overrides.
- `verify_thor_uninstalled.sh` only reads and is safe during a test. Give it the options the uninstall prints at its end
  (`--keep-...` for parts kept on purpose, `--ssh-key` when the key was removed).
- `uninstall_pc.sh` keeps the tool's files and the recorded data (`--data` removes the data too; `--ssh` forgets the Thor's ssh
  identity). It refuses while a Monitor runs from the folder.
- In a folder marked `SAFE_TEST_COPY` both uninstall scripts only report. Each script has `--help`.

## Trying a new version while a test runs

Never copy new files into the folder a long test is running from. Use a copy marked as a safe test copy:

    rsync -a --exclude perf_data --exclude test_results --exclude status_logs ~/repos/thor_perf_test/ ~/repos/thor_install_test/
    touch ~/repos/thor_install_test/SAFE_TEST_COPY

While the file `SAFE_TEST_COPY` is in a folder, the installer there only checks (it changes nothing) and the Monitor there only
runs against the simulated Thor, so neither can disturb the test. Delete the file to use the folder for real.

## Run

    cd ~/repos/thor_perf_test
    pip install pillow            # once, in this folder's venv
    python3 run_thor_monitor.py              # the Thor at the IP address in Settings (10.42.0.55 by default)
    python3 run_thor_monitor.py --sim        # no Thor: a simulated one, made-up numbers

The ARM and the GPU stress can run below 100 %: Settings, Stress load, a slider each from 10 to 100 %. The load is then suspended
and resumed in a 100 ms period (all cores still compute FFTs while it runs). The top of the plot shows the input power averaged
over the last 10 s, which is the number to read for such a load.
    python3 run_thor_monitor.py --load perf_data/<file>.csv

The PC must log in to the Thor without a password (done once: `ssh-copy-id apptronik@10.42.0.55`).

## Buttons

| Button | What it does |
|---|---|
| Start baseline / Stop recording | Starts or stops recording the Thor's statistics (tegrastats over ssh). Stopping also stops a running test. |
| ARM stress | `stress-ng` on every CPU core for the test time. Starts the recording if it is not running. |
| GPU stress | `gpu-burn` for the test time. Needs `~/gpu-burn/gpu_burn` built on the Thor (the Thor setup does it). |
| Memory stress | `stress-ng --vm 4 --vm-bytes 50%` for the test time. |
| Full stress | The three together. |
| Stop test / STOP TEST | Ends the loads on the Thor now. The recording goes on for the cool-down. |
| Pause plot / Run plot | Freezes the chart; the recording goes on. |
| Newest | Back to the newest data, plot running. |
| Zoom in / Zoom out | Halves or doubles the time shown (the mouse wheel does the same). The scrollbar pans. |
| Fit plot | The whole record. |
| Clear plot | Empties the record. Asks by a second press when it is not saved. |
| Save results | Writes `perf_data/thor_thermal_<date>_<time>_<tests>.csv` and a `_summary.txt` beside it. |
| Load CSV | Opens a saved result (not while recording). |
| Settings | Dark or light theme (applied at the next start), Celsius or Fahrenheit (applied at once), the Thor's IP address (default 10.42.0.55) and ssh user, the default test time of each stress button, the Thor's fan (a speed set by hand, or automatic), and a read-only table of the pass / fail limits. |
| Help | The help, inside the window. F1 does the same. |

The loads end by themselves on the Thor when the test time is up, whatever happens to the PC or the link. They are also
stopped when tj reaches the "Stop the loads at tj" box (100 C by default), when the recording stops, and when the window closes.
Closing with unsaved samples keeps them as `..._autosave.csv`.

The **Time remaining** frame under the signal list counts the running test down in large figures. The **Tests** list scrolls
and expands. The **Status Log** has Hide / Show, Copy all, Save (into `status_logs/`), Clear and Expand / Contract, as in AxonDrive.

## The test result

A test is stopped, and fails, the moment a pass / fail limit is reached. Every test ends with a result panel (PASS, FAIL or ABORTED,
each metric against its limit, Show Report, Plot) and writes `thor_test_<date>_<time>_<loads>_<verdict>_report.txt` and `..._data.csv`
into `test_results/`.

## The pass / fail limits

The limits are in `test_limits.json`, in this folder. Settings shows them in a read-only table with the file's full path. The file is
read when the tool starts; edit it and restart to change a limit. **Changing the limits can damage the Thor**: a higher temperature
limit lets a test run the Thor hotter before it fails or before the loads are stopped. A bad value is refused, reported in red, and
the built-in value is used. No edit can move the stop limit above 114 C. An edited file shows as FAILED in `sha256sum -c sha256sums`.

## The CSV

One row per sample: `time, t_s, tj_c, cpu_c, gpu_c, soc012_c, soc345_c, nvme_c, board_c, board2_c, vin_w, cpu_rail_w, gpu_rail_w, cpu_load_pct,
gpu_load_pct, fan_pct, fan_rpm, cpu_mhz, ram_mb, test, event` (the NVMe, board and fan columns only when the Thor reports them). `test` is the loads running at that sample joined by `+` (`arm`, `gpu`, `mem`, `arm+gpu+mem`
or empty); `event` notes starts, ends and stops.

## Help and documentation

- In the tool: the **Help** button or F1. Its sources are the markdown files listed in `help/contents.json`.
- The user guide: `documentation/Thor_Stress_Test_Monitor_User_Guide.md` and its PDF. The guide is also a book of the help, so it has one copy.

## The logo

`images/thor_monitor_logo.png`. The version badge on it is drawn by the tool from `src/__init__.py`, as major.minor.

## Files

    install/linux/install.sh   the installer for Ubuntu (starts install/run_thor_install.py)
    install/linux/uninstall_thor.sh, uninstall_pc.sh    take the Thor's and this computer's installation off again
    install/linux/verify_thor_uninstalled.sh            checks, read only, that a Thor is uninstalled
    requirements.txt               the Python packages the installer loads into the venv
    install/run_thor_install.py    the installer's launcher, the same on every system
    install/mac/install.command    the installer's start file for macOS (install_mac.md: notes)
    install/windows/install.bat    the installer's start file for Windows (install_windows.md: notes)
    src/install_steps.py       the installer's steps, and its console form
    src/gui_install.py         the installer's window
    run_thor_monitor.py        the launcher
    src/gui_thor_monitor.py    the window
    src/thor_chart.py          the chart
    src/thorlink.py            ssh to the Thor: statistics and loads; the simulated Thor
    src/tegra.py               the tegrastats reader, the record, the CSV, the summary
    src/limits.py              reads test_limits.json and checks it
    test_limits.json           the pass / fail limits (read-only in the tool; see the warning inside)
    thor_setup/                what is installed on each Thor, as scripts run there: thor_fan (the fan helper), thor_fan_setup.sh,
                               thor_stress_setup.sh, thor_gpu_setup.sh (the user guide, Setting Up a Thor)
    src/banner.py, theme.py    AxonDrive's banner layout and theme
    src/gui_help.py, helpsys.py, mdparse.py    the help pane, its index, the markdown reader (from AxonDrive)
    help/, documentation/      the help topics and the user guide
    simulation/                the checks: python3 -m pytest simulation/
