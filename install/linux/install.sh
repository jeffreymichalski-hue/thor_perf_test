#!/bin/bash
# ================================================================================================
# install.sh - install the Thor Stress Test Monitor on Ubuntu (a PC that reaches the Thor over the
#              network, or the Thor itself).
# ------------------------------------------------------------------------------------------------
# From the tool's folder (or from anywhere: the script finds the tool's folder two levels above it):
#
#     bash install/linux/install.sh              the installer's window: a checklist, each step checked
#                                                first and done only when it is missing
#     bash install/linux/install.sh --check      report the state of every step, change nothing
#     bash install/linux/install.sh --no-gui     the same checklist in this terminal, with no window
#     bash install/linux/install.sh --mode local --thor apptronik@10.42.0.55      (see --help)
#
# WHERE: by default the tool is copied into a folder of its version in your home folder, ~/thor_perf_test_v<version>,
# and installed there (its venv with everything in requirements.txt, its settings, the icon's target). The folder this
# script is in is left as it is.   --here: install in this folder instead.   --dest FOLDER: another folder.
#
# The installers of the other systems are beside this one: install/mac, install/windows.
#
# Python 3 is the one thing this script needs; when it is missing, the script offers to install it
# (sudo apt) or says where to get it. Everything else is done by the installer itself, in Python:
# install/run_thor_install.py, src/install_steps.py (the steps), src/gui_install.py (the window).
# It can be run again at any time: a step that is already done is only checked.
# ================================================================================================
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"                 # the tool's folder
ME="bash install/linux/install.sh"
cd "$ROOT" || exit 1
[ -f "$ROOT/install/run_thor_install.py" ] && [ -d "$ROOT/src" ] || {
    echo "This script belongs in the tool's folder as install/linux/install.sh; $ROOT is not the tool's folder."; exit 1; }
G=$'\033[1;32m'; R=$'\033[1;31m'; N=$'\033[0m'

say_python() {
    echo
    echo "  The Thor Stress Test Monitor needs Python 3.8 or newer, with its venv and Tk parts."
    echo "  On Ubuntu:              sudo apt update && sudo apt install -y python3 python3-venv python3-tk"
    echo "  From the Internet:      https://www.python.org/downloads/"
    echo
}

if ! command -v python3 >/dev/null 2>&1; then
    echo "${R}✘${N} Python 3 is not installed on this computer."
    say_python
    if command -v apt-get >/dev/null 2>&1; then
        read -r -p "  Install it now with apt (asks for your password)? [Y/n] " a
        case "$a" in
            n|N|no|No) echo "  Not installed. Run $ME again when Python 3 is there."; exit 1 ;;
        esac
        sudo apt-get update && sudo apt-get install -y python3 python3-venv python3-tk || {
            echo "${R}✘${N} apt could not install Python 3. Resolve what apt says above and run $ME again."; exit 1; }
    else
        exit 1
    fi
fi

if ! python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)'; then
    echo "${R}✘${N} $(python3 --version 2>&1) is too old."
    say_python
    exit 1
fi
echo "${G}✔${N} $(python3 --version 2>&1)   ($(command -v python3))"

exec python3 "$ROOT/install/run_thor_install.py" "$@"
