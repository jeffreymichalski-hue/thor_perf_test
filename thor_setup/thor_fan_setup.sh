#!/bin/bash
# thor_fan_setup.sh - install the fan helper on a Jetson Thor, so the monitor can set the fan by hand (Settings, Thor fan).
# Part of the Thor Stress Test Monitor. It runs ON THE THOR; the monitor's Thor setup copies it there together with the helper
# (thor_fan, which must be in the same folder as this script) and starts it in a terminal, because it asks for the Thor's
# password (sudo). By hand, on the Thor:
#     bash thor_fan_setup.sh            install or update the helper and its sudo rule
#     bash thor_fan_setup.sh --check    say what is there, change nothing
# What it installs:  /usr/local/sbin/thor_fan           the helper (it sets the fan, or gives it back to the Thor)
#                    /etc/sudoers.d/thor_fan            lets this account run that one script as root without a password
# It can be run again. It does not change the fan.
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEST=/usr/local/sbin/thor_fan
RULE=/etc/sudoers.d/thor_fan
say()  { printf '\n\033[1m== %s\033[0m\n' "$*"; }
fail() { printf '\n\033[1;31mFAILED: %s\033[0m\n' "$*"; exit 1; }

version_of() { sed -n 's/^VERSION=\([0-9]*\).*/\1/p' "$1" 2>/dev/null | head -1; }

if [ "$1" = "--check" ]; then
    if [ -x "$DEST" ]; then echo "fan_helper=$(version_of "$DEST")"; else echo "fan_helper=missing"; fi
    sudo -n "$DEST" status >/dev/null 2>&1 && echo "sudo_rule=ok" || echo "sudo_rule=missing"
    [ -x "$DEST" ] && sudo -n "$DEST" status >/dev/null 2>&1
    exit $?
fi

[ -f "$HERE/thor_fan" ] || fail "the helper thor_fan is not beside this script in $HERE"
WHO="${SUDO_USER:-$(id -un)}"
[ "$WHO" = root ] && fail "run this as the account the monitor logs in with, not as root (it asks for sudo itself)"
NEW=$(version_of "$HERE/thor_fan"); OLD=$(version_of "$DEST")
say "installing the fan helper, version ${NEW:-?}${OLD:+ (version $OLD is there now)}"
sudo install -m 755 -o root -g root "$HERE/thor_fan" "$DEST" || fail "the helper could not be installed in $DEST"
echo "$WHO ALL=(root) NOPASSWD: $DEST" | sudo tee "$RULE" >/dev/null || fail "the sudo rule could not be written ($RULE)"
sudo chmod 440 "$RULE"
sudo visudo -cf "$RULE" >/dev/null 2>&1 || { sudo rm -f "$RULE"; fail "the sudo rule was not accepted and was taken out again"; }
sudo -n "$DEST" status || fail "the helper is installed, but it does not run without a password"
say "the fan helper is installed. The fan was not changed."
exit 0
