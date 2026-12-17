#!/bin/bash
# ================================================================================================
# uninstall_pc.sh - take off this computer (the laptop or PC) what the Thor Stress Test Monitor's installer
#                   made on it, so the installer can be tested here again from the beginning.
# ------------------------------------------------------------------------------------------------
# From the tool's folder:
#
#     bash install/linux/uninstall_pc.sh --check      say what would be removed, change nothing
#     bash install/linux/uninstall_pc.sh              remove it
#
# What it removes:
#     the desktop icon and the application-menu entry      only when they point at THIS folder
#     venv/                                                the tool's own Python environment
#     thor_monitor_settings.json                           the tool's settings (the Thor's address, the theme ...)
#     install_logs/                                        the installer's checklists
#     __pycache__ and .pytest_cache folders
# Only when asked for:
#     --data        also the recorded data: perf_data/, test_results/, status_logs/   (kept otherwise)
#     --ssh         also forget the Thor's ssh identity on this computer (ssh-keygen -R <the Thor's address>)
# What it never touches: the tool's own files (to remove the tool: delete its folder), this computer's ssh key,
# the network connections, the packages installed with apt (python3-tk, python3-venv, python3-pil), the Thor
# (that is install/linux/uninstall_thor.sh).
#
# Other options:   --yes     do not ask "remove these?"
#                  --force   remove even though a Monitor is running from this folder
#
# SAFETY: it refuses to run while a Monitor is running from this folder (a test may be in progress). In a
# folder marked SAFE_TEST_COPY it only reports (as --check). It needs no password.
# ================================================================================================
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="${THOR_PC_ROOT:-$(cd "$HERE/../.." && pwd)}"         # the tool's folder
G=$'\033[1;32m'; R=$'\033[1;31m'; Y=$'\033[1;33m'; B=$'\033[1m'; N=$'\033[0m'
DESKTOP_ID="thor-stress-test-monitor.desktop"
CHECK=""; YES=""; FORCE=""; DATA=""; SSH=""
for a in "$@"; do
    case "$a" in
        --check) CHECK=1 ;; --yes) YES=1 ;; --force) FORCE=1 ;; --data) DATA=1 ;; --ssh) SSH=1 ;;
        -h|--help) awk 'NR>2 && /^# ====/{exit} NR>2{sub(/^# ?/,""); print}' "${BASH_SOURCE[0]}"; exit 0 ;;
        *) echo "unknown option: $a   (see --help)"; exit 2 ;;
    esac
done
fail() { printf '\n%sFAILED: %s%s\n' "$R" "$*" "$N"; exit 1; }
[ -f "$ROOT/run_thor_monitor.py" ] && [ -d "$ROOT/src" ] || fail "$ROOT is not the tool's folder (this script belongs in install/linux of it)"
uname -r | grep -qi tegra && echo "${Y}This is a Thor. This script removes the tool's installation in $ROOT; for what the Thor setup installed, use uninstall_thor.sh.${N}"
if [ -e "$ROOT/SAFE_TEST_COPY" ] && [ -z "$CHECK" ]; then
    echo "${Y}SAFE TEST COPY: the file SAFE_TEST_COPY is in $ROOT. Only reporting; nothing is removed.${N}"; CHECK=1
fi

ours() { [ -f "$1" ] && grep -qxF "Path=$ROOT" "$1"; }      # a desktop entry that starts the tool from THIS folder
ICONS=(); OTHER=()
for p in "$HOME/.local/share/applications/$DESKTOP_ID" "$HOME/Desktop/$DESKTOP_ID"; do
    if ours "$p"; then ICONS+=("$p"); elif [ -f "$p" ]; then OTHER+=("$p"); fi
done
DIRS=(); for d in venv install_logs .pytest_cache; do [ -e "$ROOT/$d" ] && DIRS+=("$ROOT/$d"); done
while IFS= read -r d; do [ -n "$d" ] && DIRS+=("$d"); done < <(find "$ROOT" -name __pycache__ -type d -not -path "$ROOT/venv/*" 2>/dev/null)
FILES=(); [ -e "$ROOT/thor_monitor_settings.json" ] && FILES+=("$ROOT/thor_monitor_settings.json")
DATADIRS=(); for d in perf_data test_results status_logs; do [ -e "$ROOT/$d" ] && DATADIRS+=("$ROOT/$d"); done
THOR_IP=""
if [ -f "$ROOT/thor_monitor_settings.json" ] && command -v python3 >/dev/null 2>&1; then
    THOR_IP=$(python3 -c 'import json,sys; ip=json.load(open(sys.argv[1])).get("thor_ip",""); print(ip if ip != "local" else "")' "$ROOT/thor_monitor_settings.json" 2>/dev/null)
fi
THOR_IP="${THOR_IP:-10.42.0.55}"
echo "$THOR_IP" | grep -Eq '^[A-Za-z0-9._:-]+$' || THOR_IP="10.42.0.55"

running_py() {                                    # the same, read by Python (0.1.42: the shell's reading found nothing on one PC)
    python3 - "$ROOT" <<'PYEOF'
import os, sys
root = os.path.realpath(sys.argv[1])
for pid in sorted((p for p in os.listdir("/proc") if p.isdigit()), key=int):
    try:
        cmd = open("/proc/%s/cmdline" % pid, "rb").read().replace(b"\0", b" ").decode("utf-8", "replace").strip()
        if "run_thor_monitor.py" not in cmd and "run_thor_install.py" not in cmd:
            continue
        cwd = os.path.realpath(os.readlink("/proc/%s/cwd" % pid))
    except OSError:
        continue
    if cwd == root or (root + "/") in cmd or (sys.argv[1] + "/") in cmd:
        print("pid %s: %s" % (pid, cmd[:110]))
PYEOF
}

running() {                                       # Monitors (or installers) running from this folder; read from /proc itself
    local me d cmd cwd
    if command -v python3 >/dev/null 2>&1; then running_py; return 0; fi
    me=$(readlink -f "$ROOT")
    for d in /proc/[0-9]*; do
        cmd=$(tr '\0' ' ' 2>/dev/null < "$d/cmdline") || continue
        case "$cmd" in *run_thor_monitor.py*|*run_thor_install.py*) ;; *) continue ;; esac
        cwd=$(readlink -f "$d/cwd" 2>/dev/null)
        case "$cmd" in *"$ROOT/"*|*"$me/"*) cwd="$me" ;; esac      # started with the folder's path instead of from inside it
        [ "$cwd" = "$me" ] && echo "pid ${d#/proc/}: ${cmd:0:110}"
    done
    true
}

echo "${B}The Thor Stress Test Monitor's installation in $ROOT${CHECK:+   (check only: nothing is changed)}${N}"
n=$(( ${#ICONS[@]} + ${#DIRS[@]} + ${#FILES[@]} ))
[ -n "$DATA" ] && n=$(( n + ${#DATADIRS[@]} ))
echo; echo "To remove:"
for p in "${ICONS[@]}"; do echo "    icon        $p"; done
for p in "${DIRS[@]}"; do echo "    folder      $p"; done
for p in "${FILES[@]}"; do echo "    file        $p"; done
if [ -n "$DATA" ]; then for p in "${DATADIRS[@]}"; do echo "    data        $p   ($(find "$p" -type f 2>/dev/null | wc -l) files)"; done; fi
[ -n "$SSH" ] && echo "    ssh         the remembered identity of the Thor at $THOR_IP (this computer's own key is kept)"
[ "$n" -eq 0 ] && [ -z "$SSH" ] && echo "    nothing: the installer's parts are not here"
echo; echo "Kept:"
for p in "${OTHER[@]}"; do echo "    icon        $p   (it starts the tool from another folder)"; done
if [ -z "$DATA" ]; then for p in "${DATADIRS[@]}"; do echo "    data        $p   (--data removes it too)"; done; fi
echo "    the tool's files, this computer's ssh key, the network connections, the apt packages"
run=$(running)
if [ -n "$run" ]; then printf '\n%sRUNNING FROM THIS FOLDER:%s\n' "$Y" "$N"; echo "$run" | sed 's/^/    /'; fi
[ -n "$CHECK" ] && { echo; echo "Check only: nothing was removed."; exit 0; }
[ "$n" -eq 0 ] && [ -z "$SSH" ] && exit 0
if [ -n "$run" ] && [ -z "$FORCE" ]; then
    fail "nothing was removed: the tool is running from this folder (a test may be in progress). Close it first (--force overrides)."
fi
if [ -z "$YES" ]; then
    printf '\nRemove these from this computer? Type yes and press Enter: '
    read -r answer
    [ "$answer" = "yes" ] || { echo "Nothing was removed."; exit 3; }
fi
for p in "${ICONS[@]}" "${FILES[@]}"; do rm -f "$p" || fail "$p could not be removed"; done
for p in "${DIRS[@]}"; do rm -rf "$p" || fail "$p could not be removed"; done
if [ -n "$DATA" ]; then for p in "${DATADIRS[@]}"; do rm -rf "$p" || fail "$p could not be removed"; done; fi
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$HOME/.local/share/applications" 2>/dev/null
if [ -n "$SSH" ]; then ssh-keygen -R "$THOR_IP" >/dev/null 2>&1 && echo "forgot the Thor's ssh identity ($THOR_IP)"; fi
printf '\n%s✔ The installation is off this computer.%s   Install again:  bash install/linux/install.sh\n' "$G" "$N"
case "${VIRTUAL_ENV:-}" in "$ROOT/venv") echo "(this terminal still has the removed venv activated: type  deactivate)";; esac
exit 0
