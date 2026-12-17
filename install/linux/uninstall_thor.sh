#!/bin/bash
# ================================================================================================
# uninstall_thor.sh - take off a Jetson Thor what the Thor Stress Test Monitor's Thor setup put on it,
#                     so the Thor is as it was before (for example to test the installer on it again).
# ------------------------------------------------------------------------------------------------
# From the tool's folder on the PC (it logs in to the Thor with ssh and does the work there):
#
#     bash install/linux/uninstall_thor.sh --check                    say what would be removed, change nothing
#     bash install/linux/uninstall_thor.sh                            remove it (the Thor in the tool's settings)
#     bash install/linux/uninstall_thor.sh apptronik@10.42.0.56       another Thor
#
# On the Thor itself (copy this one file there): the same commands; the script sees that it is on a Thor.
#
# IT ASKS ABOUT EACH PART before anything is removed, because other programs on the Thor may use some of them:
#     the fan helper? [Y/n]   gpu-burn? [Y/n]   stress-ng? [Y/n]
# then shows the list and asks for "yes".
# NEVER REMOVED: CUDA (it came with the Thor's system, and other programs use it) and the build tools
# (build-essential, make, git).
#
# What it removes on the Thor (each only when chosen):
#     the fan helper          /usr/local/sbin/thor_fan and its sudo rule /etc/sudoers.d/thor_fan; a fan held by
#                             hand is first given back to the Thor (nvfancontrol is started again)
#     gpu-burn                the folder ~/gpu-burn (and ~/gpu-burn.old.* left by a rebuild)
#     stress-ng               the package (sudo apt-get remove)
#     what the setup left in /tmp     thor_fan, thor_*_setup.sh, gpu_burn_build.log
# To choose without the questions (with --yes):   --keep-fan   --keep-gpu-burn   --keep-stress-ng
# Only when asked for:
#     --ssh-key               also this PC's ssh key on the Thor, so the Thor asks for its password again
#                             (only from the PC; done last). Be sure you know the Thor's password.
# What it never touches: Jetson Linux, tegrastats, the fan's own configuration, the power mode, the build tools
# (build-essential, git), anything else in the account's home folder.
#
# Other options:   --yes     ask nothing: the tool's own parts are removed (see the --keep options)
#                  --force   remove even though a load or a recording is running on the Thor (this ends a test!)
#
# SAFETY: it refuses to run while stress-ng, gpu_burn or tegrastats is running on the Thor, because that is a
# test in progress. In a folder marked SAFE_TEST_COPY it only reports (as --check).
# Afterwards:  bash install/linux/verify_thor_uninstalled.sh
# ================================================================================================
S="${THOR_STANDIN_ROOT:-}"                        # (only for the checks in simulation/: a stand-in for the Thor's file system)
DEST="$S/usr/local/sbin/thor_fan"; RULE="$S/etc/sudoers.d/thor_fan"; RUN="$S/run"; TMPD="$S/tmp"
UNIT=thor-fan-hold
G=$'\033[1;32m'; R=$'\033[1;31m'; Y=$'\033[1;33m'; B=$'\033[1m'; N=$'\033[0m'
CHECK=""; YES=""; FORCE=""; CUDA=""; SSHKEY=""; ONTHOR=""; TARGET=""; KEEP_FAN=""; KEEP_GPU=""; KEEP_STRESS=""
for a in "$@"; do
    case "$a" in
        --check) CHECK=1 ;; --yes) YES=1 ;; --force) FORCE=1 ;; --ssh-key) SSHKEY=1 ;; --on-thor) ONTHOR=1 ;;
        --keep-fan) KEEP_FAN=1 ;; --keep-gpu-burn) KEEP_GPU=1 ;; --keep-stress-ng) KEEP_STRESS=1 ;;
        -h|--help) awk 'NR>2 && /^# ====/{exit} NR>2{sub(/^# ?/,""); print}' "${BASH_SOURCE[0]}"; exit 0 ;;
        --cuda) echo "--cuda is no longer an option: CUDA came with the Thor's system and this script never removes it."; exit 2 ;;
        -*) echo "unknown option: $a   (see --help)"; exit 2 ;;
        *) TARGET="$a" ;;
    esac
done
say()  { printf '\n%s== %s%s\n' "$B" "$*" "$N"; }
fail() { printf '\n%sFAILED: %s%s\n' "$R" "$*" "$N"; exit 1; }

# ------------------------------------------------------------------------------------------------ on the Thor
find_nvcc() { command -v nvcc 2>/dev/null || ls -d "$S"/usr/local/cuda*/bin/nvcc 2>/dev/null | sort -V | tail -1; }
has_fan()    { [ -e "$DEST" ] || [ -e "$RULE" ] || [ -e "$RUN/thor_fan.pid" ] || systemctl is-active --quiet "$UNIT" 2>/dev/null || sudo -n -l 2>/dev/null | grep -q "thor_fan"; }
has_gpu()    { local d; for d in "$HOME"/gpu-burn "$HOME"/gpu-burn.old.*; do [ -e "$d" ] && return 0; done; return 1; }    # (0.1.36: ls failed when there was no .old folder, and the question was skipped)
has_stress() { command -v stress-ng >/dev/null 2>&1; }
has_tmp()    { local f; for f in "$TMPD"/thor_fan "$TMPD"/thor_*_setup.sh "$TMPD"/gpu_burn_build.log; do [ -e "$f" ] && return 0; done; return 1; }
has_cuda()   { [ -n "$(find_nvcc)" ]; }
found() {                                         # one line for each thing of the chosen parts that is there to remove
    if [ -n "$DO_FAN" ]; then
        [ -e "$DEST" ] && echo "the fan helper                $DEST"
        { [ -e "$RULE" ] || sudo -n -l 2>/dev/null | grep -q "thor_fan"; } && echo "the fan helper's sudo rule    $RULE"
        { systemctl is-active --quiet "$UNIT" 2>/dev/null || [ -e "$RUN/thor_fan.pid" ]; } && echo "a fan held by hand            (it is given back to the Thor)"
    fi
    if [ -n "$DO_GPU" ]; then for d in "$HOME"/gpu-burn "$HOME"/gpu-burn.old.*; do [ -e "$d" ] && echo "gpu-burn                      $d"; done; fi
    [ -n "$DO_STRESS" ] && has_stress && echo "stress-ng                     $(command -v stress-ng)   (the package)"
    for f in "$TMPD"/thor_fan "$TMPD"/thor_*_setup.sh "$TMPD"/gpu_burn_build.log; do [ -e "$f" ] && echo "left by the setup             $f"; done
    true
}
kept() {                                          # what is there and stays, with the reason
    [ -z "$DO_FAN" ] && has_fan && echo "the fan helper                kept, as chosen"
    [ -z "$DO_GPU" ] && has_gpu && echo "gpu-burn (~/gpu-burn)         kept, as chosen"
    [ -z "$DO_STRESS" ] && has_stress && echo "stress-ng                     kept, as chosen"
    has_cuda && echo "CUDA                          never removed: $(find_nvcc)   (it came with the Thor's system; other programs use it)"
    echo "the build tools               never removed (build-essential, make, git: other programs use them)"
}
busy() {                                          # what shows that a test is in progress on this Thor
    pgrep -x stress-ng >/dev/null 2>&1 && echo "stress-ng is running (a stress test)"
    pgrep -x gpu_burn  >/dev/null 2>&1 && echo "gpu_burn is running (a GPU stress test)"
    pgrep -x tegrastats >/dev/null 2>&1 && echo "tegrastats is running (a Monitor is recording from this Thor)"
    true
}
choose() {        # choose VARIABLE default(y|n) question : ask whether a part is removed; Enter takes the default
    local var="$1" def="$2" answer hint="[Y/n]"
    [ "$def" = n ] && hint="[y/N]"
    printf '  %s %s ' "$3" "$hint"
    read -r answer || answer=""
    case "${answer:-$def}" in y|Y|yes|Yes|YES) eval "$var=1" ;; *) eval "$var=" ;; esac
}
thor_side() {
    [ "$(id -u)" = 0 ] && fail "run this as the Thor's ordinary account, not as root (it asks for sudo itself)"
    echo "Thor: $(hostname)   $(head -1 "$S/etc/nv_tegra_release" 2>/dev/null | cut -c1-60)"
    DO_FAN=1; DO_GPU=1; DO_STRESS=1                             # the tool's own parts; CUDA and the build tools are never removed
    [ -n "$KEEP_FAN" ] && DO_FAN=""; [ -n "$KEEP_GPU" ] && DO_GPU=""; [ -n "$KEEP_STRESS" ] && DO_STRESS=""
    run=$(busy)
    if ! has_fan && ! has_gpu && ! has_stress && ! has_tmp; then
        say "nothing of the Thor Stress Test Monitor is on this Thor"
        has_cuda && echo "(CUDA is there and stays: $(find_nvcc))"
        exit 0
    fi
    if [ -z "$YES" ] && [ -z "$CHECK" ] && { [ -z "$run" ] || [ -n "$FORCE" ]; }; then
        say "choose what is removed from this Thor (Enter takes the answer in capitals)"
        has_fan && [ -z "$KEEP_FAN" ] && choose DO_FAN y "The fan helper and its sudo rule (only this tool uses them)?"
        has_gpu && [ -z "$KEEP_GPU" ] && choose DO_GPU y "gpu-burn in ~/gpu-burn (built by this tool's setup)?"
        has_stress && [ -z "$KEEP_STRESS" ] && choose DO_STRESS y "stress-ng, the package (other programs or people on this Thor may use it)?"
        echo "  CUDA and the build tools (build-essential, make, git) are never removed."
    fi
    list=$(found)
    say "to remove from this Thor${CHECK:+ (check only: nothing is changed)}:"
    if [ -n "$list" ]; then echo "$list" | sed 's/^/    /'; else echo "    nothing"; fi
    echo; echo "Stays on this Thor:"; kept | sed 's/^/    /'
    [ -n "$CHECK" ] && echo "    (without --check the script asks about each part before it removes anything)"
    if [ -n "$run" ]; then
        printf '\n%sA TEST IS IN PROGRESS ON THIS THOR:%s\n' "$Y" "$N"; echo "$run" | sed 's/^/    /'
    fi
    [ -n "$CHECK" ] && { echo; echo "Check only: nothing was removed."; exit 0; }
    if [ -n "$run" ] && [ -z "$FORCE" ]; then
        fail "nothing was removed. Removing these would end or spoil the test. Run this again when the test is over (--force overrides)."
    fi
    [ -z "$list" ] && { echo; echo "Nothing was removed."; exit 0; }
    if [ -z "$YES" ]; then
        printf '\nRemove these from this Thor? Type yes and press Enter: '
        read -r answer
        [ "$answer" = "yes" ] || { echo "Nothing was removed."; exit 3; }
    fi
    sudo -v || fail "sudo did not accept the password; nothing was removed"

    if [ -n "$DO_FAN" ]; then
        say "the fan goes back to the Thor's own control"
        if [ -x "$DEST" ]; then sudo "$DEST" auto || echo "(the helper could not give the fan back; the service is started directly)"; fi
        sudo systemctl stop "$UNIT" 2>/dev/null
        sudo rm -f "$RUN/thor_fan.pid" "$RUN/thor_fan.pid.want"
        sudo systemctl start nvfancontrol 2>/dev/null || echo "(nvfancontrol could not be started; check:  systemctl status nvfancontrol)"
        say "the fan helper and its sudo rule"
        sudo rm -f "$DEST" "$RULE" || fail "the fan helper could not be removed"
    fi
    if [ -n "$DO_GPU" ]; then
        say "gpu-burn"
        rm -rf "$HOME"/gpu-burn "$HOME"/gpu-burn.old.* || fail "~/gpu-burn could not be removed"
    fi
    if [ -n "$DO_STRESS" ] && has_stress; then
        say "stress-ng"
        sudo systemctl stop packagekit 2>/dev/null
        sudo apt-get remove -y stress-ng || fail "stress-ng could not be removed (is apt busy with an update? try again in a minute)"
    fi
    say "what the setup left in /tmp"
    rm -f "$TMPD"/thor_fan "$TMPD"/thor_*_setup.sh "$TMPD"/gpu_burn_build.log 2>/dev/null
    sudo rm -f "$TMPD"/thor_fan "$TMPD"/thor_*_setup.sh "$TMPD"/gpu_burn_build.log

    left=$(found)
    if [ -n "$left" ]; then
        printf '\n%sSTILL THERE:%s\n' "$R" "$N"; echo "$left" | sed 's/^/    /'
        fail "not everything could be removed"
    fi
    printf '\n%s✔ Removed from this Thor, as chosen.%s\n' "$G" "$N"
    echo "Stays on this Thor:"; kept | sed 's/^/    /'
    VFLAGS="${KEEP_FAN:+ --keep-fan}${KEEP_GPU:+ --keep-gpu-burn}${KEEP_STRESS:+ --keep-stress-ng}"
    [ -z "$DO_FAN" ] && [ -z "$KEEP_FAN" ] && VFLAGS="$VFLAGS --keep-fan"
    [ -z "$DO_GPU" ] && [ -z "$KEEP_GPU" ] && VFLAGS="$VFLAGS --keep-gpu-burn"
    [ -z "$DO_STRESS" ] && [ -z "$KEEP_STRESS" ] && VFLAGS="$VFLAGS --keep-stress-ng"
    echo; echo "Check it:   bash install/linux/verify_thor_uninstalled.sh$VFLAGS"
    exit 0
}

# ------------------------------------------------------------------------------------------------ from the PC
pc_side() {
    HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; ROOT="$(cd "$HERE/../.." && pwd)"
    if [ -z "$TARGET" ] && command -v python3 >/dev/null 2>&1 && [ -f "$ROOT/thor_monitor_settings.json" ]; then
        TARGET=$(python3 -c 'import json,sys; s=json.load(open(sys.argv[1])); ip=s.get("thor_ip",""); print("%s@%s" % (s.get("thor_user","apptronik"), ip) if ip and ip != "local" else "")' "$ROOT/thor_monitor_settings.json" 2>/dev/null)
    fi
    TARGET="${TARGET:-apptronik@10.42.0.55}"
    echo "$TARGET" | grep -Eq '^[A-Za-z0-9._-]+@[A-Za-z0-9._:-]+$' || fail "\"$TARGET\" is not an account@address"
    if [ -e "$ROOT/SAFE_TEST_COPY" ] && [ -z "$CHECK" ]; then
        echo "${Y}SAFE TEST COPY: the file SAFE_TEST_COPY is in $ROOT. Only reporting; nothing is removed.${N}"; CHECK=1
    fi
    FLAGS="--on-thor${YES:+ --yes}${FORCE:+ --force}${KEEP_FAN:+ --keep-fan}${KEEP_GPU:+ --keep-gpu-burn}${KEEP_STRESS:+ --keep-stress-ng}"
    say "the Thor at $TARGET"
    if [ -n "$CHECK" ]; then                      # nothing is written on the Thor, not even this script
        ssh -o ConnectTimeout=8 "$TARGET" "bash -s -- $FLAGS --check" < "${BASH_SOURCE[0]}"
        exit $?
    fi
    scp -q -o ConnectTimeout=8 "${BASH_SOURCE[0]}" "$TARGET:/tmp/uninstall_thor.sh" || fail "this script could not be copied to $TARGET (does ssh reach the Thor?)"
    ssh -t -o ConnectTimeout=8 "$TARGET" "bash /tmp/uninstall_thor.sh $FLAGS; rc=\$?; rm -f /tmp/uninstall_thor.sh; exit \$rc"
    rc=$?
    [ $rc -eq 0 ] || exit $rc
    if [ -n "$SSHKEY" ]; then
        say "this PC's ssh key is taken off the Thor (asked for with --ssh-key)"
        n=0
        for pub in "$HOME"/.ssh/id_*.pub; do
            [ -f "$pub" ] || continue
            blob=$(awk '{print $2}' "$pub"); [ -n "$blob" ] || continue
            ssh -o ConnectTimeout=8 "$TARGET" "f=\$HOME/.ssh/authorized_keys; [ -f \"\$f\" ] && { grep -vF '$blob' \"\$f\" > \"\$f.new\"; cat \"\$f.new\" > \"\$f\"; rm -f \"\$f.new\"; }; true" && n=$((n + 1))
        done
        if ssh -o BatchMode=yes -o ConnectTimeout=8 "$TARGET" true 2>/dev/null; then
            echo "${Y}the Thor still lets this PC in without a password (another key, or an ssh agent)${N}"
        else
            echo "${G}✔${N} the Thor asks for its password again"
        fi
    fi
    [ -n "$SSHKEY" ] && echo "(add --ssh-key to the check above)"
    exit 0
}

if [ -n "$ONTHOR" ] || uname -r | grep -qi tegra; then
    [ -n "$SSHKEY" ] && [ -z "$ONTHOR" ] && echo "(--ssh-key only works from the PC; on the Thor:  nano ~/.ssh/authorized_keys)"
    thor_side
else
    pc_side
fi
