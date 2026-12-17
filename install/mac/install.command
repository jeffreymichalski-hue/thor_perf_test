#!/bin/bash
# ================================================================================================
# install.command - install the Thor Stress Test Monitor on a Mac that reaches the Thor over the network.
# ------------------------------------------------------------------------------------------------
# Double-click this file in Finder (see below if macOS refuses), or from the tool's folder in Terminal:
#
#     bash install/mac/install.command                 the installer's window: a checklist, each step checked
#                                                      first and done only when it is missing
#     bash install/mac/install.command --check         report the state of every step, change nothing
#     bash install/mac/install.command --no-gui        the same checklist in this Terminal, with no window
#     bash install/mac/install.command --thor-setup    only the Thor's steps: for every further Thor
#     bash install/mac/install.command --pc-only       only this Mac's steps, with no Thor at hand
#     bash install/mac/install.command --thor apptronik@10.42.0.55
#
# WHERE: by default the tool is copied into a folder of its version in your home folder, ~/thor_perf_test_v<version>,
# and installed there (its venv with everything in requirements.txt, its settings, the icon's target). The folder this
# file is in is left as it is.   --here: install in this folder instead.   --dest FOLDER: another folder.
#
# The same installer as on Ubuntu (install/run_thor_install.py, src/install_steps.py, src/gui_install.py).
# What is installed ON THE THOR is the same from every system: the scripts in thor_setup, copied to the
# Thor with ssh and run there.
#
# Python 3.8 or newer WITH Tk is the one thing this script needs. It looks for one (python.org's, then
# Homebrew's, then Apple's) and says where to get it when there is none.
#
# If a double-click says the file "cannot be opened because it is from an unidentified developer", or
# nothing happens: right-click the file and choose Open, or use the Terminal command above. If it says
# "permission denied":   chmod +x install/mac/install.command
# ================================================================================================
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"                 # the tool's folder
cd "$ROOT" || exit 1
G=$'\033[1;32m'; R=$'\033[1;31m'; N=$'\033[0m'
pause() { [ -t 0 ] && { echo; read -r -p "Press Enter to close this window " _; }; }
if [ ! -f "$ROOT/install/run_thor_install.py" ] || [ ! -d "$ROOT/src" ]; then
    echo "This script belongs in the tool's folder as install/mac/install.command; $ROOT is not the tool's folder."; pause; exit 1
fi

good() {            # a Python that is 3.8 or newer and has Tk
    [ -x "$1" ] && "$1" -c 'import sys, tkinter; sys.exit(0 if sys.version_info >= (3, 8) else 1)' >/dev/null 2>&1
}
PY=""; SEEN=""
CANDIDATES="$THOR_PYTHON
/Library/Frameworks/Python.framework/Versions/Current/bin/python3
/usr/local/bin/python3
/opt/homebrew/bin/python3
$(command -v python3 2>/dev/null)"
# Apple's own /usr/bin/python3 only when its command line tools are installed (otherwise it opens a dialog instead of running)
xcode-select -p >/dev/null 2>&1 && CANDIDATES="$CANDIDATES
/usr/bin/python3"
OLDIFS="$IFS"; IFS='
'
for c in $CANDIDATES; do
    [ -n "$c" ] || continue
    [ "$c" = "/usr/bin/python3" ] && ! xcode-select -p >/dev/null 2>&1 && continue
    [ -x "$c" ] && SEEN="$SEEN    $c   ($("$c" --version 2>&1 | head -1))
"
    if good "$c"; then PY="$c"; break; fi
done
IFS="$OLDIFS"

if [ -z "$PY" ]; then
    echo "${R}✘${N} No Python 3.8 or newer with Tk was found on this Mac."
    [ -n "$SEEN" ] && { echo "  Found, but too old or without Tk:"; printf '%s' "$SEEN"; }
    echo
    echo "  Install Python from   https://www.python.org/downloads/macos/   (the macOS installer; it brings Tk)."
    echo "  With Homebrew instead:   brew install python python-tk"
    echo "  Then run this installer again."
    echo
    if [ -t 0 ]; then
        read -r -p "  Open the download page now? [Y/n] " a
        case "$a" in n|N|no|No) ;; *) open "https://www.python.org/downloads/macos/" ;; esac
    fi
    pause; exit 1
fi
echo "${G}✔${N} $("$PY" --version 2>&1)   ($PY)"

"$PY" "$ROOT/install/run_thor_install.py" "$@"
rc=$?
[ $rc -ne 0 ] && pause
exit $rc
