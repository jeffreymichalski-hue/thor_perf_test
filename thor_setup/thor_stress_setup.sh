#!/bin/bash
# thor_stress_setup.sh - put stress-ng on a Jetson Thor (the ARM and Memory stress tests).
# Part of the Thor Stress Test Monitor. It runs ON THE THOR; the monitor's Thor setup copies it there and starts it in a
# terminal, because it asks for the Thor's password (sudo). By hand, on the Thor:
#     bash thor_stress_setup.sh            install stress-ng when it is missing
#     bash thor_stress_setup.sh --check    say whether it is there, change nothing
# It can be run again: what is already there is only checked. It starts no load.
say()  { printf '\n\033[1m== %s\033[0m\n' "$*"; }
fail() { printf '\n\033[1;31mFAILED: %s\033[0m\n' "$*"; exit 1; }

have() { command -v stress-ng >/dev/null 2>&1; }

if [ "$1" = "--check" ]; then
    have && echo "stress_ng=$(stress-ng --version 2>/dev/null | head -1)" || echo "stress_ng=missing"
    have; exit $?
fi
if have; then
    say "stress-ng is already installed: $(stress-ng --version 2>/dev/null | head -1)"
    exit 0
fi
say "installing stress-ng (apt)"
sudo systemctl stop packagekit 2>/dev/null          # it can hold apt's lock right after the Thor has started
sudo apt-get update || fail "apt-get update did not work. Has the Thor the Internet? (ping -c 2 ports.ubuntu.com)"
sudo apt-get install -y stress-ng || fail "stress-ng could not be installed"
have || fail "stress-ng is not there after the installation"
say "stress-ng is installed: $(stress-ng --version 2>/dev/null | head -1)"
exit 0
