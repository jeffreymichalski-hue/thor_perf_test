#!/bin/bash
# ================================================================================================
# verify_thor_uninstalled.sh - check that nothing of the Thor Stress Test Monitor is left on a Jetson Thor
#                              (after install/linux/uninstall_thor.sh, before the installer is tested on it).
# ------------------------------------------------------------------------------------------------
# From the tool's folder on the PC:
#
#     bash install/linux/verify_thor_uninstalled.sh                         the Thor in the tool's settings
#     bash install/linux/verify_thor_uninstalled.sh apptronik@10.42.0.56    another Thor
#
# On the Thor itself (copy this one file there): the same command; the script sees that it is on a Thor.
#
# IT ONLY READS. It changes nothing on the Thor and nothing on the PC, starts no load, does not touch the fan
# and does not run tegrastats, so it is safe to run at any time, also while a test is running.
#
# What it checks is gone:   the fan helper and its sudo rule, a fan held by hand, ~/gpu-burn, stress-ng,
#                           running stress loads, what the setup left in /tmp
# What it checks is still there:   Jetson Linux, tegrastats, the fan under the Thor's own control (nvfancontrol)
# To match what was chosen in uninstall_thor.sh (it prints the line to use):
#     --keep-fan  --keep-gpu-burn  --keep-stress-ng     that part was kept on purpose: it is reported, not judged
# Only when asked for:
#     --ssh-key    this PC's ssh key must be gone too: the Thor must ask for its password (only from the PC;
#                  the script then asks for that password once, to look at the rest)
#
# It ends with THOR IS UNINSTALLED (exit code 0) or THOR IS NOT UNINSTALLED and the list of what remains (1).
# ================================================================================================
S="${THOR_STANDIN_ROOT:-}"                        # (only for the checks in simulation/: a stand-in for the Thor's file system)
DEST="$S/usr/local/sbin/thor_fan"; RULE="$S/etc/sudoers.d/thor_fan"; RUN="$S/run"; TMPD="$S/tmp"
UNIT=thor-fan-hold
G=$'\033[1;32m'; R=$'\033[1;31m'; Y=$'\033[1;33m'; B=$'\033[1m'; N=$'\033[0m'
SSHKEY=""; ONTHOR=""; TARGET=""; KEYGONE=""; KEEP_FAN=""; KEEP_GPU=""; KEEP_STRESS=""; KEPT=""
for a in "$@"; do
    case "$a" in
        --cuda) echo "--cuda is no longer an option: CUDA came with the Thor's system and is never removed, so it is only reported."; exit 2 ;;
        --ssh-key) SSHKEY=1 ;; --on-thor) ONTHOR=1 ;; --key-gone) KEYGONE=1 ;;
        --keep-fan) KEEP_FAN=1 ;; --keep-gpu-burn) KEEP_GPU=1 ;; --keep-stress-ng) KEEP_STRESS=1 ;;
        -h|--help) awk 'NR>2 && /^# ====/{exit} NR>2{sub(/^# ?/,""); print}' "${BASH_SOURCE[0]}"; exit 0 ;;
        -*) echo "unknown option: $a   (see --help)"; exit 2 ;;
        *) TARGET="$a" ;;
    esac
done
BAD=0
gone()  { printf ' %s✔%s  %-46s %s\n' "$G" "$N" "$1" "${2:-gone}"; }
there() { [ -n "$3" ] && { printf ' %s–%s  %-46s kept on purpose: %s\n' "$Y" "$N" "$1" "$2"; KEPT="$KEPT, $1"; return; }; _there "$1" "$2"; }
_there() { printf ' %s✘%s  %-46s %sSTILL THERE: %s%s\n' "$R" "$N" "$1" "$R" "$2" "$N"; BAD=$((BAD + 1)); }
good()  { printf ' %s✔%s  %-46s %s\n' "$G" "$N" "$1" "$2"; }
wrong() { printf ' %s✘%s  %-46s %s%s%s\n' "$R" "$N" "$1" "$R" "$2" "$N"; BAD=$((BAD + 1)); }
note()  { printf ' %s–%s  %-46s %s\n' "$Y" "$N" "$1" "$2"; }
find_nvcc() { command -v nvcc 2>/dev/null || ls -d "$S"/usr/local/cuda*/bin/nvcc 2>/dev/null | sort -V | tail -1; }

thor_side() {
    echo "Thor: $(hostname)   $(head -1 "$S/etc/nv_tegra_release" 2>/dev/null | cut -c1-60)"
    echo
    echo "${B}Must be gone:${N}"
    if [ -e "$DEST" ]; then there "the fan helper" "$DEST" "$KEEP_FAN"; else gone "the fan helper"; fi
    if [ -e "$RULE" ] || sudo -n -l 2>/dev/null | grep -q "thor_fan"; then there "the fan helper's sudo rule" "$RULE" "$KEEP_FAN"; else gone "the fan helper's sudo rule"; fi
    if systemctl is-active --quiet "$UNIT" 2>/dev/null || [ -e "$RUN/thor_fan.pid" ]; then there "a fan held by hand" "the hold $UNIT is running" "$KEEP_FAN"; else gone "a fan held by hand" "none"; fi
    d=$(ls -d "$HOME"/gpu-burn "$HOME"/gpu-burn.old.* 2>/dev/null | tr '\n' ' ')
    if [ -n "$d" ]; then there "gpu-burn" "$d" "$KEEP_GPU"; else gone "gpu-burn (~/gpu-burn)"; fi
    if command -v stress-ng >/dev/null 2>&1; then there "stress-ng" "$(command -v stress-ng)" "$KEEP_STRESS"; else gone "stress-ng"; fi
    p=""; pgrep -x stress-ng >/dev/null 2>&1 && p="stress-ng "; pgrep -x gpu_burn >/dev/null 2>&1 && p="${p}gpu_burn "
    if [ -n "$p" ]; then there "stress loads" "running now: ${p% }  (a test is in progress)"; else gone "stress loads" "none running"; fi
    t=$(ls -d "$TMPD"/thor_fan "$TMPD"/thor_*_setup.sh "$TMPD"/gpu_burn_build.log "$TMPD"/uninstall_thor.sh 2>/dev/null | tr '\n' ' ')
    if [ -n "$t" ]; then there "what the setup left in /tmp" "$t"; else gone "what the setup left in /tmp"; fi
    n=$(find_nvcc)
    if [ -n "$KEYGONE" ]; then gone "this PC's ssh key (--ssh-key)" "gone: the Thor asked for its password"; fi

    echo
    echo "${B}Must still be there:${N}"
    if uname -r | grep -qi tegra || [ -f "$S/etc/nv_tegra_release" ]; then good "Jetson Linux" "$(uname -r)"; else wrong "Jetson Linux" "this is not a Jetson (kernel $(uname -r))"; fi
    if command -v tegrastats >/dev/null 2>&1; then good "tegrastats" "$(command -v tegrastats)"; else wrong "tegrastats" "missing (the package nvidia-l4t-tools)"; fi
    if systemctl is-active --quiet nvfancontrol 2>/dev/null; then good "the fan under the Thor's own control" "nvfancontrol is active"
    elif [ -n "$KEEP_FAN" ]; then note "the fan under the Thor's own control" "nvfancontrol is not active (the fan helper was kept and may be holding the fan)"
    else wrong "the fan under the Thor's own control" "nvfancontrol is not active:  sudo systemctl start nvfancontrol"; fi

    echo
    echo "${B}Reported only:${N}"
    if [ -n "$n" ]; then note "CUDA (part of the Thor's system)" "there: $n"; else note "CUDA (part of the Thor's system)" "its compiler is not there; the Thor setup will install it"; fi
    if [ -n "$n" ] && command -v dpkg >/dev/null 2>&1 && ! dpkg -s nvidia-cuda-dev >/dev/null 2>&1; then
        note "the package nvidia-cuda-dev" "NOT installed: apt may remove CUDA at the next autoremove. Put it back:  sudo apt install -y nvidia-cuda-dev"
    fi
    for pkg in build-essential git; do
        if dpkg -s "$pkg" >/dev/null 2>&1; then note "$pkg" "installed (left on purpose)"; else note "$pkg" "not installed"; fi
    done
    pgrep -x tegrastats >/dev/null 2>&1 && note "tegrastats is running" "a Monitor is recording from this Thor right now"

    echo
    if [ "$BAD" -eq 0 ]; then
        if [ -n "$KEPT" ]; then printf '%s✔ THOR IS UNINSTALLED%s   except what was kept on purpose: %s\n' "$G" "$N" "${KEPT#, }"
        else printf '%s✔ THOR IS UNINSTALLED%s   nothing of the Thor Stress Test Monitor is left on it\n' "$G" "$N"; fi
        exit 0
    fi
    printf '%s✘ THOR IS NOT UNINSTALLED%s   %d item(s) marked ✘ above.   To remove them:  bash install/linux/uninstall_thor.sh\n' "$R" "$N" "$BAD"; exit 1
}

pc_side() {
    HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; ROOT="$(cd "$HERE/../.." && pwd)"
    if [ -z "$TARGET" ] && command -v python3 >/dev/null 2>&1 && [ -f "$ROOT/thor_monitor_settings.json" ]; then
        TARGET=$(python3 -c 'import json,sys; s=json.load(open(sys.argv[1])); ip=s.get("thor_ip",""); print("%s@%s" % (s.get("thor_user","apptronik"), ip) if ip and ip != "local" else "")' "$ROOT/thor_monitor_settings.json" 2>/dev/null)
    fi
    TARGET="${TARGET:-apptronik@10.42.0.55}"
    echo "$TARGET" | grep -Eq '^[A-Za-z0-9._-]+@[A-Za-z0-9._:-]+$' || { echo "\"$TARGET\" is not an account@address"; exit 2; }
    echo "Checking the Thor at $TARGET (read only) ..."
    FLAGS="--on-thor${KEEP_FAN:+ --keep-fan}${KEEP_GPU:+ --keep-gpu-burn}${KEEP_STRESS:+ --keep-stress-ng}"
    err=$(ssh -o BatchMode=yes -o ConnectTimeout=8 "$TARGET" true 2>&1); rc=$?
    if [ $rc -eq 0 ]; then
        ssh -o BatchMode=yes -o ConnectTimeout=8 "$TARGET" "bash -s -- $FLAGS" < "${BASH_SOURCE[0]}"; rc=$?
        if [ -n "$SSHKEY" ]; then
            printf ' %s✘%s  %-46s %sSTILL THERE: the Thor lets this PC in without a password%s\n' "$R" "$N" "this PC's ssh key (--ssh-key)" "$R" "$N"
            printf '%s✘ THOR IS NOT UNINSTALLED%s   this PC'"'"'s ssh key is still on it:  bash install/linux/uninstall_thor.sh --ssh-key\n' "$R" "$N"; exit 1
        fi
        exit $rc
    fi
    if echo "$err" | grep -qi "permission denied"; then
        if [ -z "$SSHKEY" ]; then
            echo "The Thor does not let this PC in without a password (this PC's ssh key is not on it)."
            echo "Type the Thor's password to look at the rest:"
        else
            echo "This PC's ssh key is gone from the Thor, as asked. Type the Thor's password to look at the rest:"
        fi
        ssh -o ConnectTimeout=8 "$TARGET" "bash -s -- $FLAGS --key-gone" < "${BASH_SOURCE[0]}"; exit $?
    fi
    printf '%s✘ The Thor could not be reached:%s %s\n' "$R" "$N" "$(echo "$err" | tail -1)"
    echo "Nothing was checked. Is the Thor on, and is $TARGET its address?  (ping -c 2 ${TARGET#*@})"
    echo "If ssh says the host identification has changed, another Thor is at this address:  ssh-keygen -R ${TARGET#*@}"
    exit 2
}

if [ -n "$ONTHOR" ] || uname -r | grep -qi tegra; then thor_side; else pc_side; fi
