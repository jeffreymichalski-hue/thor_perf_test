"""The installer of the Thor Stress Test Monitor: its steps, with no window in them (the window is gui_install.py, the console
form is at the bottom of this file).

As the AESCANS installer: every step is CHECKED first and only PERFORMED when the check fails, so the installer can be run again
after any failure and says what is done and what is missing. A step that changes a network address, installs something or needs a
password asks first; nothing is changed without a yes.

    step        = a check (state, detail) + an optional fix + the words that say how to resolve it by hand
    state       = "pass", "fail", "warn" (works, with a remark), "skip" (waits for an earlier step), "planned" (a later version)
    Installer   = the list of steps for the chosen mode, run in order; the verdict is INSTALL SUCCEEDED when no step failed

Two halves, because the tool tests many Thors and a Thor can arrive long after the tool was installed:
    the steps of THIS COMPUTER (group "pc"): Python, Tk, the files, the venv, the settings, the icon; done once per computer
    the steps of THE THOR     (group "thor"): the network, ssh, Jetson Linux, tegrastats, stress-ng, CUDA and gpu-burn, the fan
                                              helper; done once per Thor. This half alone is the THOR SETUP (scope "thor"): the
                                              tool starts it itself when the Thor it is pointed at is new or not set up.

Two modes, chosen first: "remote" (this computer reaches the Thor over the network with ssh) and "local" (the tool is installed
on the Thor itself; nothing goes through ssh and the Thor's address in the tool's settings is "local").

Everything the installer runs goes through a Runner, so the checks can be tried against a stand-in (simulation/test_install.py).
Three systems (0.1.33): Ubuntu ("linux"), macOS ("mac") and Windows ("windows"). The steps are the same on all three; where a
step needs the system's own commands (the network interfaces, ping, a terminal for a password, the desktop icon) it asks
ctx.system. Everything on the THOR is the same from every system: it goes through ssh and the scripts in thor_setup.
"""
import hashlib
import ipaddress
import json
import os
import re
import shlex
import shutil
import socket
import subprocess
import sys
import time

from . import SAFE_MARK, __version__, safe_test_copy
from . import tegra as TG

NVIDIA_QUICK_START = "https://docs.nvidia.com/jetson/agx-thor-devkit/user-guide/latest/quick_start.html"
SUPPORT = "Jeff Michalski, Apptronik   jeffreymichalski@apptronik.com   512-743-3271"
DEFAULT_IP, DEFAULT_USER = "10.42.0.55", "apptronik"
# where a Thor is usually found: on a cable link shared by this computer (NetworkManager gives it this address), and on a USB-C
# cable to the Thor's USB-C port, where Jetson Linux itself answers at 192.168.55.1 (NVIDIA's "USB device mode")
THOR_DEFAULT_IPS = (DEFAULT_IP, "192.168.55.1")
NVIDIA_REMOTE = "https://www.jetson-ai-lab.com/tutorials/getting-started-with-jetson/"       # NVIDIA: first connection, ssh, finding the address
ENTRY = "__text__"                    # ask(question, [(ENTRY, default)]) asks for a line of text instead of a choice
FAN_HELPER = "/usr/local/sbin/thor_fan"
FAN_HELPER_VERSION = 3
SSH = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=6", "-o", "StrictHostKeyChecking=accept-new"]
MARKS = {"pass": "✔", "fail": "✘", "warn": "⚠", "run": "●", "pending": "○", "skip": "–", "planned": "…"}
DESKTOP_ID = "thor-stress-test-monitor.desktop"


def this_system():
    """ "linux", "mac" or "windows": the system the installer runs on."""
    return "windows" if sys.platform.startswith("win") else ("mac" if sys.platform == "darwin" else "linux")


class StepError(Exception):
    """A fix that could not be done; its text says why and what to do."""


class Declined(StepError):
    """The user answered no to a change the fix needed."""


# ---------------------------------------------------------------------- what the installer runs things with
class Runner:
    """Runs commands on this computer. interactive() is for a command the user must answer (a password for sudo or for ssh)."""

    def __init__(self, system=None):
        self.system = system or this_system()
        self.wsl = False                                          # Linux inside Windows (WSL): the network interfaces belong to Windows
        if self.system == "linux":
            try:
                self.wsl = "microsoft" in open("/proc/version").read().lower()
            except OSError:
                pass

    def run(self, argv, timeout=20, input=None):
        """(rc, stdout, stderr); rc 127 when the program is not there, 124 when it did not end in time."""
        try:
            extra = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)} if self.system == "windows" else {}    # no console flashing up
            p = subprocess.run(argv, input=input, capture_output=True, text=True, timeout=timeout, errors="replace",
                               stdin=None if input is not None else subprocess.DEVNULL, **extra)
            return p.returncode, p.stdout, p.stderr
        except FileNotFoundError:
            return 127, "", "%s: not found" % argv[0]
        except subprocess.TimeoutExpired:
            return 124, "", "no answer in %d s" % timeout
        except OSError as e:
            return 126, "", str(e)

    def which(self, name):
        return shutil.which(name)

    def internet(self):
        for host in ("pypi.org", "1.1.1.1"):
            try:
                socket.create_connection((host, 443), 3).close()
                return True
            except OSError:
                pass
        return False

    def can_ask_here(self):
        """True when the installer was started from a terminal: a password prompt can be answered there."""
        try:
            return sys.stdin.isatty() and sys.stdout.isatty()
        except Exception:
            return False

    def interactive(self, command, why):
        """Run a shell command the user has to answer. In the terminal the installer was started from when there is one, else in
        a terminal window of its own. Returns the exit code, or None when it ran in a window of its own (the step is checked
        again afterwards either way). Raises StepError with the command when there is nowhere to run it."""
        if self.can_ask_here():
            print("\n" + "=" * 100 + "\n%s\n  $ %s\n" % (why, command), flush=True)
            rc = subprocess.call(command, shell=True) if self.system == "windows" else subprocess.call(["bash", "-c", command])
            print("=" * 100 + "\n", flush=True)
            return rc
        if self.system == "windows":                              # a console window of its own; it stays until a key is pressed
            try:
                said = "".join(c for c in why if c not in '&|<>^%"()')    # (echo would act on these)
                subprocess.call('cmd /s /c "echo %s & echo. & %s & echo. & pause"' % (said, command),     # /s: only the outer quotes are taken off
                                creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
                return None
            except OSError:
                raise StepError("this needs a command you answer yourself. Open a Command Prompt and run:\n    %s\nthen press Run again." % command)
        if self.system == "mac":                                  # a Terminal window; the step waits until the command there has ended
            import tempfile
            d = tempfile.mkdtemp(prefix="thor_setup_")
            script, done = os.path.join(d, "answer.command"), os.path.join(d, "done")
            with open(script, "w") as f:
                f.write("#!/bin/bash\nclear\necho %s\necho\n%s\necho $? > %s\necho\nread -p 'Press Enter to close this window ' _\n"
                        % (shlex.quote(why), command, shlex.quote(done)))
            os.chmod(script, 0o755)
            try:
                subprocess.call(["open", "-a", "Terminal", script])
            except OSError:
                raise StepError("this needs a command you answer yourself. Open Terminal and run:\n    %s\nthen press Run again." % command)
            for _ in range(3600):                                 # up to an hour: the CUDA download is a long one
                if os.path.exists(done):
                    break
                time.sleep(1)
            shutil.rmtree(d, ignore_errors=True)
            return None
        tail = "; echo; read -p 'Press Enter to close this window ' _"
        for term in (["gnome-terminal", "--wait", "--", "bash", "-c"], ["x-terminal-emulator", "-e", "bash", "-c"], ["xterm", "-e", "bash", "-c"]):
            if self.which(term[0]):
                try:
                    subprocess.call(term + ["echo %s; echo; %s%s" % (shlex.quote(why), command, tail)])
                    return None
                except OSError:
                    continue
        raise StepError("this needs a command you answer yourself. Open a terminal and run:\n    %s\nthen press Run again." % command)

    def open(self, target):
        """Open a file or a web address with the desktop's own program. True when something took it."""
        if self.system == "windows":
            try:
                os.startfile(target)                              # (only on Windows)
                return True
            except (OSError, AttributeError):
                return False
        if self.system == "mac":
            try:
                subprocess.Popen(["open", target], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
                return True
            except OSError:
                return False
        for prog in ("xdg-open", "gio"):
            if self.which(prog):
                try:
                    subprocess.Popen([prog, target] if prog == "xdg-open" else [prog, "open", target],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
                    return True
                except OSError:
                    pass
        return False


class Ctx:
    """What the steps work with: where the tool is, which mode, the Thor's address, and how to ask the user."""

    def __init__(self, root, mode="remote", thor_ip=DEFAULT_IP, thor_user=DEFAULT_USER, runner=None, ask=None, say=None, check_only=False,
                 home=None, python=None):
        self.root = os.path.abspath(root)
        self.mode = mode
        self.thor_ip, self.thor_user = thor_ip, thor_user
        self.runner = runner or Runner()
        self.ask = ask or (lambda question, options: options[-1][0])      # (question, [(key, label)]) -> key; default: the last (the "no")
        self.say = say or (lambda text: None)
        self.safe_copy = safe_test_copy(self.root)                # a safe test copy only ever checks: nothing is changed, whatever was asked
        self.check_only = bool(check_only) or self.safe_copy
        # (a stand-in runner brings its own home folder: nothing run against a stand-in may write into the real one. Before 0.1.37
        #  the checks in simulation/ rewrote the real desktop icon to point into a temporary folder.)
        self.home = home or getattr(self.runner, "home", None) or os.path.expanduser("~")
        self.python = python or sys.executable or "python3"
        self.source = os.environ.get("THOR_INSTALL_SOURCE") or None      # the folder the tool's files were copied from (the launcher says)
        self.system = getattr(self.runner, "system", "linux")     # "linux", "mac" or "windows"
        self.wsl = bool(getattr(self.runner, "wsl", False))       # Ubuntu inside Windows: this computer's Ethernet is set in Windows
        if self.system != "linux" and self.mode == "local":       # "on the Thor itself" is only ever Linux: a Mac or a Windows PC is not a Thor
            self.mode = "remote"

    # ---- places
    def path(self, *parts):
        return os.path.join(self.root, *parts)

    @property
    def venv_python(self):
        return self.path("venv", "Scripts", "python.exe") if self.system == "windows" else self.path("venv", "bin", "python")

    @property
    def venv_python_shown(self):
        """The venv's Python as it is typed from the tool's folder."""
        return "venv\\Scripts\\python" if self.system == "windows" else "venv/bin/python"

    def q(self, text):
        """Quote one argument for the shell that interactive() uses on this system (cmd on Windows, bash elsewhere)."""
        return '"%s"' % text.replace('"', '\\"') if self.system == "windows" else shlex.quote(text)

    @property
    def target(self):
        return "%s@%s" % (self.thor_user, self.thor_ip)

    @property
    def where(self):
        """The Thor in a sentence."""
        return "this Thor" if self.mode == "local" else "the Thor"

    # ---- running things
    def run(self, argv, timeout=20, input=None):
        return self.runner.run(argv, timeout, input)

    def thor(self, command, timeout=20):
        """Run a shell command on the Thor: here in local mode, over ssh otherwise. (rc, stdout, stderr)"""
        if self.mode == "local":
            return self.run(["bash", "-c", command], timeout)
        return self.run(SSH + [self.target, command], timeout)

    def interactive(self, command, why):
        """A command the user must answer (a password): the window says where to look, then it runs in a terminal."""
        self.say("Answer in the terminal window: %s" % why)
        rc = self.runner.interactive(command, why)
        self.say("")
        return rc

    def thor_interactive(self, command, why):
        """A command on the Thor the user must answer (sudo's password)."""
        if self.mode == "local":
            return self.interactive(command, why)
        return self.interactive("ssh -t %s %s" % (self.target, self.q(command)), why)

    def thor_script(self, name, why, also=()):
        """Run one of the Thor's setup scripts on the Thor. Everything that is installed ON a Thor is a script in the tool's
        thor_setup folder (thor_fan_setup.sh, thor_stress_setup.sh, thor_gpu_setup.sh): it is copied to the Thor, with the files
        it needs beside it (also), and run there in a terminal, where the Thor's password is typed and its output is seen. On
        the Thor itself it runs straight from the folder. The same script can be run by hand on the Thor."""
        if self.mode == "local":
            return self.interactive("bash %s" % shlex.quote(self.path("thor_setup", name)), why)
        files = [self.path("thor_setup", f) for f in (name,) + tuple(also)]
        missing = [f for f in files if not os.path.exists(f)]
        if missing:
            raise StepError("the tool's folder has no %s" % ", ".join(missing))
        rc, _, err = self.run(["scp", "-o", "BatchMode=yes"] + files + ["%s:/tmp/" % self.target], 40)
        if rc != 0:
            raise StepError("%s could not be copied to the Thor: %s" % (name, err.strip() or "exit %d" % rc))
        return self.interactive("ssh -t %s %s" % (self.target, self.q("bash /tmp/%s" % name)), why)

    def enter(self, question, default=""):
        """Ask for a line of text (an address). "" when nothing was entered."""
        a = self.ask(question, [(ENTRY, default)])
        return "" if a in (ENTRY, None) else str(a).strip()

    def confirm(self, question, yes="Yes, do it", no="No"):
        if self.ask(question, [("yes", yes), ("no", no)]) != "yes":
            raise Declined("not done: you answered no")


# ---------------------------------------------------------------------- small helpers the steps share
def interfaces(ctx):
    """This computer's network interfaces that have an IPv4 address: [{"name", "ip", "prefix", "net", "wired", "default"}]."""
    if ctx.system == "mac":
        return _interfaces_mac(ctx)
    if ctx.system == "windows":
        return _interfaces_windows(ctx)
    rc, out, _ = ctx.run(["ip", "-j", "-4", "addr", "show"])
    try:
        data = json.loads(out) if rc == 0 else []
    except ValueError:
        data = []
    rc, routes, _ = ctx.run(["ip", "-4", "route", "show", "default"])
    default = {w[w.index("dev") + 1] for w in (l.split() for l in routes.splitlines()) if "dev" in w} if rc == 0 else set()
    found = []
    for d in data:
        name = d.get("ifname", "")
        if name == "lo" or name.startswith(("docker", "veth", "br-", "virbr")):
            continue
        for a in d.get("addr_info", []):
            if a.get("family") == "inet":
                net = ipaddress.ip_network("%s/%s" % (a["local"], a["prefixlen"]), strict=False)
                found.append({"name": name, "ip": a["local"], "prefix": a["prefixlen"], "net": net,
                              "wired": name.startswith(("en", "eth")), "default": name in default})
    return found


def _one_if(name, ip, prefix, wired, default):
    net = ipaddress.ip_network("%s/%s" % (ip, prefix), strict=False)
    return {"name": name, "ip": ip, "prefix": int(prefix), "net": net, "wired": wired, "default": default}


def _interfaces_mac(ctx):
    """macOS: from ifconfig (the mask is hexadecimal there) and "route -n get default"."""
    rc, out, _ = ctx.run(["ifconfig"])
    rc2, routes, _ = ctx.run(["route", "-n", "get", "default"])
    default = {l.split(":", 1)[1].strip() for l in routes.splitlines() if l.strip().startswith("interface:")} if rc2 == 0 else set()
    found, name = [], None
    for line in out.splitlines() if rc == 0 else []:
        if line and not line[0].isspace():
            name = line.split(":")[0]
            continue
        w = line.split()
        if w[:1] != ["inet"] or len(w) < 4 or "netmask" not in w or not name:
            continue
        if name.startswith(("lo", "utun", "awdl", "llw", "gif", "stf", "anpi", "ap", "vmnet", "bridge")) or w[1].startswith(("127.", "169.254.")):
            continue
        mask = w[w.index("netmask") + 1]
        try:
            prefix = bin(int(mask, 16)).count("1") if mask.startswith("0x") else ipaddress.ip_network("0.0.0.0/" + mask).prefixlen
            found.append(_one_if(name, w[1], prefix, name.startswith("en"), name in default))
        except ValueError:
            pass
    return found


PS_IFS = ("Get-NetIPAddress -AddressFamily IPv4 | Select-Object InterfaceAlias,IPAddress,PrefixLength | ConvertTo-Json -Compress; "
          "'DEFAULT=' + ((Get-NetRoute -DestinationPrefix '0.0.0.0/0' -ErrorAction SilentlyContinue | Select-Object -ExpandProperty InterfaceAlias) -join '|')")


def _interfaces_windows(ctx):
    """Windows: from PowerShell as JSON, so the words do not depend on the language Windows is set to."""
    rc, out, _ = ctx.run(["powershell", "-NoProfile", "-Command", PS_IFS], 30)
    default, data = set(), []
    for line in out.splitlines() if rc == 0 else []:
        line = line.strip()
        if line.startswith("DEFAULT="):
            default = {x for x in line[8:].split("|") if x}
        elif line.startswith(("[", "{")):
            try:
                data = json.loads(line)
            except ValueError:
                data = []
    found = []
    for d in ([data] if isinstance(data, dict) else data):
        name, ip = str(d.get("InterfaceAlias", "")), str(d.get("IPAddress", ""))
        if not name or ip.startswith(("127.", "169.254.")) or name.lower().startswith(("loopback", "vethernet", "bluetooth")):
            continue
        try:
            wifi = any(x in name.lower() for x in ("wi-fi", "wifi", "wlan", "wireless"))
            found.append(_one_if(name, ip, d.get("PrefixLength", 24), not wifi, name in default))
        except ValueError:
            pass
    return found


def wired_devices(ctx):
    """Every wired interface NetworkManager knows, with or without an address: [(name, state, connection)]."""
    rc, out, _ = ctx.run(["nmcli", "-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device", "status"])
    devs = []
    for line in out.splitlines() if rc == 0 else []:
        p = line.split(":")
        if len(p) >= 4 and p[1] == "ethernet":
            devs.append((p[0], p[2], p[3]))
    return devs


def in_range(ip, ifs):
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return []
    return [i for i in ifs if addr in i["net"]]


def ping(ctx, ip, seconds=2):
    if ctx.system == "windows":                                   # its exit code is 0 for "host unreachable" too: a real answer has a TTL
        rc, out, _ = ctx.run(["ping", "-n", "1", "-w", str(seconds * 1000), ip], timeout=seconds + 4)
        return rc == 0 and "TTL=" in out.upper()
    if ctx.system == "mac":                                       # -t: seconds for the whole try (-W is milliseconds there)
        return ctx.run(["ping", "-c", "1", "-t", str(seconds), ip], timeout=seconds + 3)[0] == 0
    return ctx.run(["ping", "-c", "1", "-W", str(seconds), ip], timeout=seconds + 3)[0] == 0


def list_ifs(ifs):
    return "\n".join("    %-18s %s/%s%s" % (i["name"], i["ip"], i["prefix"], "   (this computer's Internet link)" if i["default"] else "")
                     for i in ifs) or "    (none has an address)"


def load_settings(ctx):
    try:
        with open(ctx.path("thor_monitor_settings.json")) as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def desktop_entry(ctx):
    return ("[Desktop Entry]\nType=Application\nVersion=1.0\nName=Thor Stress Test Monitor\n"
            "Comment=Live thermal plots and stress tests of the NVIDIA Jetson Thor\n"
            "Exec=%s %s\nPath=%s\nIcon=%s\nTerminal=false\nCategories=Development;Utility;\nStartupNotify=true\n"
            % (shlex.quote(ctx.venv_python), shlex.quote(ctx.path("run_thor_monitor.py")), ctx.root, ctx.path("images", "thor_monitor_logo.png")))


MAC_ICON = "Thor Stress Test Monitor.app"             # macOS: a small application on the Desktop with the tool's logo (0.1.43)
MAC_ICON_OLD = "Thor Stress Test Monitor.command"     # (to 0.1.42 the only icon: a file with no picture that opens in Terminal; kept as a second way)
MAC_PLIST = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleName</key><string>Thor Stress Test Monitor</string>
    <key>CFBundleDisplayName</key><string>Thor Stress Test Monitor</string>
    <key>CFBundleIdentifier</key><string>com.thor-stress-test-monitor.launcher</string>
    <key>CFBundleVersion</key><string>%s</string>
    <key>CFBundleShortVersionString</key><string>%s</string>
    <key>CFBundlePackageType</key><string>APPL</string>
    <key>CFBundleExecutable</key><string>launch</string>
    <key>CFBundleIconFile</key><string>thor_monitor</string>
</dict>
</plist>
"""
# the logo as an .icns, made with the venv's Pillow: the logo centered on a square, transparent canvas
MAC_ICNS = ("from PIL import Image; im = Image.open(%r).convert('RGBA'); n = 1024; "
            "k = n / max(im.size); im = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS); c = Image.new('RGBA', (n, n), (0, 0, 0, 0)); c.paste(im, ((n - im.width) // 2, (n - im.height) // 2)); c.save(%r, format='ICNS')")


def mac_app_parts(ctx):
    """The application's folder on the Desktop -> (its launcher, its Info.plist, its picture)."""
    app = desktop_places(ctx)[0]
    return (os.path.join(app, "Contents", "MacOS", "launch"), os.path.join(app, "Contents", "Info.plist"),
            os.path.join(app, "Contents", "Resources", "thor_monitor.icns"))
WIN_ICON = "Thor Stress Test Monitor.lnk"             # Windows: a shortcut on the Desktop


def mac_icon_text(ctx):
    return ("#!/bin/bash\n# Thor Stress Test Monitor: made by the installer; starts the tool from its folder.\n"
            "cd %s || exit 1\nexec %s run_thor_monitor.py\n" % (shlex.quote(ctx.root), shlex.quote(ctx.venv_python)))


def ps_quote(text):
    return "'%s'" % str(text).replace("'", "''")


def win_icon_read(ctx):
    """PowerShell that prints the shortcut's target folder (WorkingDirectory), or nothing when there is no shortcut."""
    return ("$p = Join-Path ([Environment]::GetFolderPath('Desktop')) %s; if (Test-Path $p) { 'DIR=' + (New-Object -ComObject WScript.Shell)"
            ".CreateShortcut($p).WorkingDirectory; 'AT=' + $p }" % ps_quote(WIN_ICON))


def win_icon_make(ctx):
    """PowerShell that makes the shortcut: the venv's windowed Python (no console window) with the tool's launcher, in the tool's folder."""
    pyw = ctx.path("venv", "Scripts", "pythonw.exe")
    return ("$p = Join-Path ([Environment]::GetFolderPath('Desktop')) %s; $s = (New-Object -ComObject WScript.Shell).CreateShortcut($p); "
            "$s.TargetPath = %s; $s.Arguments = %s; $s.WorkingDirectory = %s; $s.Description = 'Thor Stress Test Monitor'; "
            "if (Test-Path %s) { $s.IconLocation = %s }; $s.Save(); 'AT=' + $p"
            % (ps_quote(WIN_ICON), ps_quote(pyw), ps_quote('"%s"' % ctx.path("run_thor_monitor.py")), ps_quote(ctx.root),
               ps_quote(ctx.path("venv", "thor_monitor.ico")), ps_quote(ctx.path("venv", "thor_monitor.ico"))))


def desktop_places(ctx):
    if ctx.system == "mac":
        return [os.path.join(ctx.home, "Desktop", MAC_ICON)]
    places = [os.path.join(ctx.home, ".local", "share", "applications", DESKTOP_ID)]
    if os.path.isdir(os.path.join(ctx.home, "Desktop")):
        places.append(os.path.join(ctx.home, "Desktop", DESKTOP_ID))
    return places


# ---------------------------------------------------------------------- the steps
class Step:
    key = ""
    title = ""
    group = "pc"                    # "pc": this computer, once; "thor": the Thor, once per Thor (the Thor setup)
    modes = ("remote", "local")
    warn_only = False               # a failing check is a warning: the install still succeeds
    needs = ()                      # keys of steps that must have passed (or warned) first
    how = ""                        # how to resolve it by hand, shown under a red X (on Ubuntu, and where the system has no words of its own)
    how_mac = None                  # the same for macOS and for Windows, where it differs
    how_windows = None

    def how_on(self, system):
        return getattr(self, "how_" + system, None) or self.how

    def by_hand(self, ctx):
        """On a Mac and on Windows the installer installs no system packages: it says how, and the step stays failed."""
        if ctx.system != "linux":
            raise StepError(self.how_on(ctx.system))

    def check(self, ctx):           # -> (state, detail)
        raise NotImplementedError

    fix = None                      # def fix(self, ctx): do it, or raise StepError / Declined


class Python(Step):
    key, title = "python", "Python 3.8 or newer"
    how = "Install Python 3:   sudo apt update && sudo apt install -y python3 python3-venv python3-tk\nOr download it from https://www.python.org/downloads/"
    how_mac = "Install Python 3 from https://www.python.org/downloads/macos/ (it brings Tk), then run install/mac/install.command again."
    how_windows = ("Install Python 3 from https://www.python.org/downloads/windows/ (keep \"tcl/tk and IDLE\" ticked, and tick \"Add python.exe to PATH\"),\n"
                   "or in a Command Prompt:   winget install Python.Python.3.12      Then run install\\windows\\install.bat again.")

    def check(self, ctx):
        v = sys.version_info
        return ("pass" if v >= (3, 8) else "fail"), "Python %d.%d.%d (%s)" % (v[0], v[1], v[2], ctx.python)


class TkPresent(Step):
    key, title = "tk", "Tk for Python (the windows of the tool)"
    how = "Install it:   sudo apt install -y python3-tk"
    how_mac = ("This Python has no Tk. The Python from https://www.python.org/downloads/macos/ brings it; with Homebrew:   brew install python-tk\n"
               "Then run install/mac/install.command again (it looks for a Python that has Tk).")
    how_windows = ("This Python has no Tk. Run the Python installer from https://www.python.org/downloads/windows/ again, choose Modify,\n"
                   "and tick \"tcl/tk and IDLE\". Then run install\\windows\\install.bat again.")

    def check(self, ctx):
        rc, out, err = ctx.run([ctx.python, "-c", "import tkinter; print(tkinter.TkVersion)"])
        return ("pass", "Tk %s" % out.strip()) if rc == 0 else ("fail", "Python has no tkinter module")

    def fix(self, ctx):
        self.by_hand(ctx)
        ctx.confirm("Tk for Python is not installed on this computer.\nInstall the package python3-tk now? It asks for your password (sudo).")
        ctx.interactive("sudo apt-get install -y python3-tk", "Installing python3-tk (the windows of the tool)")


class VenvModule(Step):
    key, title = "venvmod", "Python can create a virtual environment (venv)"
    how = "Install it:   sudo apt install -y python3-venv"
    how_mac = "The venv module comes with the Python from https://www.python.org/downloads/macos/ ; install that one and run the installer again."
    how_windows = "The venv module comes with the Python from https://www.python.org/downloads/windows/ ; install that one and run the installer again."

    def check(self, ctx):
        rc, _, _ = ctx.run([ctx.python, "-c", "import venv, ensurepip"])
        return ("pass", "venv and ensurepip are there") if rc == 0 else ("fail", "the venv module (or ensurepip) is missing")

    def fix(self, ctx):
        self.by_hand(ctx)
        ctx.confirm("Python's venv module is not installed on this computer.\nInstall the package python3-venv now? It asks for your password (sudo).")
        ctx.interactive("sudo apt-get install -y python3-venv", "Installing python3-venv")


class Files(Step):
    key, title = "files", "The tool's files are complete and unchanged (sha256sums)"
    how = ("Copy the files named again from the delivery into the folders the list gives, then run the installer again.\n"
           "To see them all:   sha256sum -c sha256sums 2>&1 | grep -v ': OK$'")
    how_mac = ("Copy the files named again from the delivery into the folders the list gives, then run the installer again.\n"
               "To see them all:   shasum -a 256 -c sha256sums 2>&1 | grep -v ': OK$'")
    how_windows = "Copy the files named again from the delivery into the folders the list gives, then run the installer again."
    MAY_CHANGE = ("test_limits.json",)             # the user's to edit; a change is said, not failed

    def check(self, ctx):
        try:
            lines = open(ctx.path("sha256sums")).read().splitlines()
        except OSError:
            return "fail", "sha256sums is not in %s" % ctx.root
        bad, changed, n = [], [], 0
        for line in lines:
            want, _, name = line.partition("  ")
            if not name:
                continue
            n += 1
            try:
                with open(ctx.path(name), "rb") as f:
                    got = hashlib.sha256(f.read()).hexdigest()
            except OSError:
                bad.append(name + " (missing)")
                continue
            if got != want:
                (changed if name in self.MAY_CHANGE else bad).append(name)
        if bad:
            return "fail", "%d of %d differ: %s%s" % (len(bad), n, ", ".join(bad[:4]), " ..." if len(bad) > 4 else "")
        if changed:
            return "warn", "%d files verified; %s was edited on this computer (the limits in force are not the delivered ones)" % (n, ", ".join(changed))
        return "pass", "%d files verified, version %s" % (n, __version__)


class Internet(Step):
    key, title, warn_only = "internet", "Internet connection", True
    how = ("Not needed when Pillow is already installed. With no Internet, install the app's one package from Ubuntu instead:\n"
           "    sudo apt install -y python3-pil python3-pil.imagetk")
    how_mac = how_windows = "Not needed when Pillow is already installed. Otherwise the installer needs the Internet once, to download Pillow."

    def check(self, ctx):
        return ("pass", "reachable") if ctx.runner.internet() else ("fail", "no Internet from this computer (only needed to download Python packages)")


class LocalNetwork(Step):
    key, title, modes, group = "nic", "A network interface is up on this computer", ("remote",), "thor"
    how = ("Plug an Ethernet cable between this computer and the Thor (or both into the same switch), then run the installer again.\n"
           "To see the interfaces:   ip -4 addr      nmcli device status")
    how_mac = ("Plug an Ethernet cable (or adapter) between this Mac and the Thor, or both into the same switch, then run the installer again.\n"
               "To see the interfaces:   ifconfig | grep 'inet '      or System Settings, Network")
    how_windows = ("Plug an Ethernet cable (or adapter) between this PC and the Thor, or both into the same switch, then run the installer again.\n"
                   "To see the interfaces:   ipconfig      or Settings, Network & internet")

    def check(self, ctx):
        ifs = interfaces(ctx)
        if not ifs:
            return "fail", "no interface has an IPv4 address"
        return "pass", ", ".join("%s %s/%s" % (i["name"], i["ip"], i["prefix"]) for i in ifs)


class ThorOnNetwork(Step):
    key, title, modes, needs, group = "thor_net", "The Thor answers on the network", ("remote",), ("nic",), "thor"
    how = ("The Thor and this computer must be on the same network range.\n"
           "  - Is the Thor powered, and has it finished starting up (about a minute)?\n"
           "  - Is the cable in, and the link light on at both ends?\n"
           "  - NVIDIA's instructions for a new Thor and its network:\n"
           "        " + NVIDIA_QUICK_START + "\n        " + NVIDIA_REMOTE + "\n"
           "On the Thor (keyboard and screen), its address is shown by:   ip -4 addr      or   hostname -I")
    ALERT = ("The Thor does not answer at %s%s.\n\n"
             "CHECK THE ETHERNET CONNECTION:\n"
             "  - Is the Thor powered, and has it finished starting up (about a minute)?\n"
             "  - Is the Ethernet cable in at both ends, and is the link light on at both ends?\n"
             "  - Is the cable in the port of this computer that is meant for the Thor?\n\n"
             "NVIDIA's instructions for setting up a Thor and its network connection:\n"
             "    " + NVIDIA_QUICK_START + "\n    " + NVIDIA_REMOTE + "\n\n"
             "If the Thor has another address than %s, enter it. On the Thor (keyboard and screen) it is shown by:   hostname -I")
    IT_WARNING = ("CAUTION: changing a network interface of this computer can break other programs and connections that use it\n"
                  "(another instrument, the office network, a VPN). Inform your organization's IT department before you agree,\n"
                  "or ask them for assistance.")
    BY_HAND = ("\nTo put this computer in the Thor's range by hand (for a Thor with a fixed address ADDRESS): %s\n"
               "For a cable straight to a Thor that takes its address by itself: %s")
    how_mac = how + BY_HAND % (
        "System Settings, Network, the Ethernet adapter,\n  Details, TCP/IP, Configure IPv4: Manually, an address beside the Thor's (same first three numbers), mask 255.255.255.0.",
        "System Settings, General, Sharing, Internet Sharing\n  to that Ethernet adapter; the Thor's address is then shown by:   arp -a")
    how_windows = how + BY_HAND % (
        "Settings, Network & internet, Ethernet, IP assignment,\n  Edit, Manual, IPv4: an address beside the Thor's (same first three numbers), mask 255.255.255.0.",
        "Control Panel, Network Connections, the adapter with\n  the Internet, Properties, Sharing, share it with the Thor's adapter; the Thor's address is then shown by:   arp -a")

    def check(self, ctx):
        if ping(ctx, ctx.thor_ip):
            return "pass", "%s answers" % ctx.thor_ip
        ifs = interfaces(ctx)
        if in_range(ctx.thor_ip, ifs):
            return "fail", "%s is in this computer's range but does not answer (powered? started up? cable?)" % ctx.thor_ip
        return "fail", "%s does not answer and is not in the range of any interface of this computer" % ctx.thor_ip

    def fix(self, ctx):
        # 1. the addresses a Thor usually has (0.1.39)
        tried = [ctx.thor_ip]
        for ip in THOR_DEFAULT_IPS:
            if ip in tried:
                continue
            tried.append(ip)
            if ping(ctx, ip, 1):
                ctx.confirm("The Thor does not answer at %s, but a device answers at %s, an address a Thor usually has.\n"
                            "Use %s as the Thor's address?" % (ctx.thor_ip, ip, ip), yes="Yes, that is the Thor")
                ctx.thor_ip = ip
                return
        # 2. say so, with what to check and NVIDIA's instructions; then the address is entered by hand
        also = "" if len(tried) == 1 else " (nor at %s)" % ", ".join(tried[1:])
        for _ in range(6):
            choice = ctx.ask(self.ALERT % (ctx.thor_ip, also, ctx.thor_ip),
                             [("enter", "Enter the Thor's address"), ("retry", "I checked the cable and the Thor: try %s again" % ctx.thor_ip),
                              ("nvidia", "Open NVIDIA's instructions in the browser"), ("no", "Stop here")])
            if choice == "nvidia":
                if not getattr(self, "_opened", False):           # (once: the pages stay open in the browser)
                    ctx.runner.open(NVIDIA_QUICK_START)
                    ctx.runner.open(NVIDIA_REMOTE)
                    self._opened = True
                continue
            if choice == "retry":
                if ping(ctx, ctx.thor_ip):
                    return
                continue
            break
        if choice != "enter":
            raise Declined("nothing was changed")
        text = ctx.enter("Enter the Thor's Ethernet address (for example 192.168.1.50).\nOn the Thor it is shown by:   hostname -I", ctx.thor_ip)
        if not text:
            raise Declined("no address was entered")
        if "@" in text:                                           # account@address is taken apart
            user, _, text = text.partition("@")
            ctx.thor_user = user.strip() or ctx.thor_user
        text = text.strip()
        if not text or len(text) > 253 or any(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-:" for c in text):
            raise StepError("\"%s\" is not an address (four numbers with dots, as 192.168.1.50, or the Thor's name on the network)." % text)
        ctx.thor_ip = text
        if ping(ctx, ctx.thor_ip):
            return
        ifs = interfaces(ctx)
        if in_range(ctx.thor_ip, ifs):
            raise StepError("%s is in this computer's range, so the addresses fit, but nothing answers there. Is that the Thor's address "
                            "(on the Thor:  hostname -I), is the Thor on, and is the cable in?" % ctx.thor_ip)
        # 3. the Thor's address is outside every range of this computer: offer to bring them together, with the caution
        choice = ctx.ask(
            "The Thor's address %s is not in the range of any network interface of this computer:\n%s\n\n"
            "This computer's Ethernet can be set up in the Thor's range, or the Thor can be given an address in this computer's range.\n\n"
            "%s\n\nWhich side shall change? Nothing is changed until you confirm the exact change."
            % (ctx.thor_ip, list_ifs(ifs), self.IT_WARNING),
            ([("pc", "This computer: add an address in the Thor's range"),
              ("share", "This computer: share a cable link (the Thor gets an address by itself)")] if ctx.system == "linux" and not ctx.wsl else []) +      # (NetworkManager; by hand elsewhere: see How)
            [("thor", "The Thor: give it an address in this computer's range"),
             ("no", "Change nothing")])
        if choice == "no":
            raise Declined("nothing was changed")
        if choice == "thor":
            return self._change_thor(ctx, ifs)
        dev = self._pick_device(ctx)
        if choice == "share":
            return self._share(ctx, dev)
        return self._static(ctx, dev)

    def _pick_device(self, ctx):
        devs = wired_devices(ctx)
        if not devs:
            raise StepError("NetworkManager shows no wired interface on this computer (nmcli device status).")
        opts = [(d[0], "%s   (%s%s)" % (d[0], d[1], (", now: " + d[2]) if d[2] and d[2] != "--" else "")) for d in devs] + [("no", "None of them")]
        dev = ctx.ask("Which wired interface of this computer is cabled to the Thor?\n"
                      "Choose with care: an interface in use for something else (another instrument, the office network) loses that use.\n\n"
                      + self.IT_WARNING, opts)
        if dev == "no":
            raise Declined("no interface was chosen")
        return dev

    def _nm_up(self, ctx, name, dev, args):
        rc, _, err = ctx.run(["nmcli", "connection", "add", "type", "ethernet", "ifname", dev, "con-name", name] + args, 20)
        if rc != 0:
            raise StepError("NetworkManager refused the new connection: %s" % (err.strip() or "exit %d" % rc))
        rc, _, err = ctx.run(["nmcli", "connection", "up", name], 40)
        if rc != 0:
            raise StepError("the connection %s was made but did not come up: %s\nIs the cable in?" % (name, err.strip() or "exit %d" % rc))

    def _share(self, ctx, dev):
        ctx.confirm("Make a shared connection named \"thor-share\" on %s?\n"
                    "This computer becomes 10.42.0.1 on that cable and gives the Thor an address by itself (the Thor's wired port must be\n"
                    "on automatic, as delivered). Whatever %s is connected to now is replaced while this connection is up.\n\n%s" % (dev, dev, self.IT_WARNING))
        ctx.run(["nmcli", "connection", "delete", "thor-share"], 10)             # an earlier attempt: replaced
        self._nm_up(ctx, "thor-share", dev, ["ipv4.method", "shared", "ipv6.method", "ignore"])
        ctx.say("waiting for the Thor to take an address on %s ..." % dev)
        found = None
        for _ in range(15):
            time.sleep(0 if getattr(ctx.runner, "fast", False) else 2)
            if ping(ctx, ctx.thor_ip, 1):
                return
            for ip in self._neighbours(ctx, dev):
                if ping(ctx, ip, 1):
                    found = ip
                    break
            if found:
                break
        if not found:
            raise StepError("the link is shared on %s, but no device took an address in 30 s. Is the Thor on, cabled to %s, and its wired port on "
                            "automatic (DHCP)?" % (dev, dev))
        ctx.confirm("A device answers at %s on %s. Use %s as the Thor's address from now on (it was %s)?" % (found, dev, found, ctx.thor_ip),
                    yes="Yes, that is the Thor")
        ctx.thor_ip = found

    def _neighbours(self, ctx, dev):
        ips = []
        try:
            with open("/var/lib/NetworkManager/dnsmasq-%s.leases" % dev) as f:
                ips += [l.split()[2] for l in f if len(l.split()) >= 3]
        except OSError:
            pass
        rc, out, _ = ctx.run(["ip", "-4", "neigh", "show", "dev", dev])
        ips += [l.split()[0] for l in out.splitlines() if l.split() and "FAILED" not in l] if rc == 0 else []
        return list(dict.fromkeys(ips))

    def _static(self, ctx, dev):
        try:
            thor = ipaddress.ip_address(ctx.thor_ip)
        except ValueError:
            raise StepError("\"%s\" is a name, not an IP address: this computer cannot be given an address in its range." % ctx.thor_ip)
        net = ipaddress.ip_network("%s/24" % thor, strict=False)
        mine = next(h for h in net.hosts() if h != thor)
        ctx.confirm("Give this computer the address %s/24 on %s (a connection named \"thor-link\"), so it is in the range of the Thor at %s?\n"
                    "Whatever %s is connected to now is replaced while this connection is up. This computer's other interfaces are not touched.\n\n%s"
                    % (mine, dev, thor, dev, self.IT_WARNING))
        ctx.run(["nmcli", "connection", "delete", "thor-link"], 10)
        self._nm_up(ctx, "thor-link", dev, ["ipv4.method", "manual", "ipv4.addresses", "%s/24" % mine, "ipv6.method", "ignore"])

    def _change_thor(self, ctx, ifs):
        wired = [i for i in ifs if i["wired"]] or ifs
        if not wired:
            raise StepError("this computer has no interface with an address to match the Thor to.")
        pick = wired[0]["name"] if len(wired) == 1 else ctx.ask(
            "Which interface of this computer is the Thor cabled to?", [(i["name"], "%s   %s/%s" % (i["name"], i["ip"], i["prefix"])) for i in wired] + [("no", "None")])
        if pick == "no":
            raise Declined("no interface was chosen")
        i = next(x for x in wired if x["name"] == pick)
        mine = ipaddress.ip_address(i["ip"])
        net, new = i["net"], None
        first, last = int(net.network_address) + 1, int(net.broadcast_address) - 1
        tries = [int(net.network_address) + 55] + list(range(last, max(first, last - 40), -1))      # .55 where the range has one, then from the top down
        for n in tries:
            h = ipaddress.ip_address(n)
            if first <= n <= last and h != mine and not ping(ctx, str(h), 1):
                new = h
                break
        if new is None:
            raise StepError("no free address was found in %s" % i["net"])
        cmd = ("sudo nmcli connection modify \"$(nmcli -t -f NAME,TYPE connection show --active | grep ethernet | head -1 | cut -d: -f1)\" "
               "ipv4.method manual ipv4.addresses %s/%s && sudo nmcli device reapply \"$(nmcli -t -f DEVICE,TYPE device | grep ethernet | head -1 | cut -d: -f1)\""
               % (new, i["prefix"]))
        ans = ctx.ask("This computer is %s/%s on %s. The address %s is free in that range.\n\n"
                      "The installer cannot reach the Thor yet, so the change is typed ON THE THOR (its keyboard and screen), in a terminal:\n\n"
                      "    %s\n\nType it there, then answer here. The tool will use %s as the Thor's address." % (mine, i["prefix"], pick, new, cmd, new),
                      [("yes", "Done on the Thor: use %s" % new), ("no", "Not done")])
        if ans != "yes":
            raise Declined("the Thor's address was not changed")
        ctx.thor_ip = str(new)


class SshClient(Step):
    key, title, modes, group = "ssh_client", "ssh is installed on this computer", ("remote",), "thor"
    how = "Install it:   sudo apt install -y openssh-client"
    how_mac = "ssh is part of macOS. If it is missing, install Apple's command line tools:   xcode-select --install"
    how_windows = ("Add Windows' own ssh: Settings, System, Optional features, Add a feature, \"OpenSSH Client\".\n"
                   "Or in PowerShell as administrator:   Add-WindowsCapability -Online -Name OpenSSH.Client~~~~0.0.1.0\nThen open a new Command Prompt.")

    def check(self, ctx):
        p = ctx.runner.which("ssh")
        return ("pass", p) if p else ("fail", "the ssh program is not on this computer")

    def fix(self, ctx):
        self.by_hand(ctx)
        ctx.confirm("The ssh program is not installed on this computer.\nInstall the package openssh-client now? It asks for your password (sudo).")
        ctx.interactive("sudo apt-get install -y openssh-client", "Installing openssh-client")


class SshLogin(Step):
    key, title, modes, needs, group = "ssh_login", "ssh logs in to the Thor without a password", ("remote",), ("thor_net", "ssh_client"), "thor"
    how = ("Copy this computer's ssh key to the Thor, once (it asks for the Thor's password):\n"
           "    ssh-keygen -t ed25519        (only if ~/.ssh has no key yet; press Enter at each question)\n"
           "    ssh-copy-id USER@ADDRESS\n"
           "If the Thor refuses the connection, ssh is not running there. On the Thor:   sudo apt install -y openssh-server")
    how_windows = ("Copy this computer's ssh key to the Thor, once (it asks for the Thor's password), in a Command Prompt:\n"
                   "    ssh-keygen -t ed25519        (only if %USERPROFILE%\\.ssh has no key yet; press Enter at each question)\n"
                   "    type %USERPROFILE%\\.ssh\\id_ed25519.pub | ssh USER@ADDRESS \"mkdir -p ~/.ssh && cat >> ~/.ssh/authorized_keys\"\n"
                   "If the Thor refuses the connection, ssh is not running there. On the Thor:   sudo apt install -y openssh-server")
    PUT_KEY = "mkdir -p ~/.ssh && chmod 700 ~/.ssh && cat >> ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys"

    def check(self, ctx):
        rc, out, err = ctx.run(SSH + [ctx.target, "echo ok"], 12)
        if rc == 0 and "ok" in out:
            return "pass", "%s logs in with this computer's key" % ctx.target
        if "REMOTE HOST IDENTIFICATION HAS CHANGED" in err or "Host key verification failed" in err:
            return "fail", "%s: a different Thor answers at this address than the one this computer knew there" % ctx.target
        why = [l.strip() for l in err.splitlines() if l.strip() and "Permanently added" not in l]
        return "fail", "%s: %s" % (ctx.target, why[-1] if why else "exit %d" % rc)

    def fix(self, ctx):
        rc, _, err = ctx.run(SSH + [ctx.target, "echo ok"], 12)
        if "REMOTE HOST IDENTIFICATION HAS CHANGED" in err or "Host key verification failed" in err:
            # the usual case where many Thors are tested at one address: ssh remembers the last one and refuses the next
            ctx.confirm("A different Thor answers at %s than the one this computer knew at that address.\n"
                        "That is expected when another Thor was connected in its place. Forget the old Thor's ssh identity for %s and "
                        "accept this one?\nAnswer no if no other Thor was connected: something else may be answering at that address."
                        % (ctx.thor_ip, ctx.thor_ip), yes="Yes, it is another Thor")
            ctx.run(["ssh-keygen", "-R", ctx.thor_ip], 15)
            if ctx.run(SSH + [ctx.target, "echo ok"], 12)[0] == 0:
                return
        keys = [os.path.join(ctx.home, ".ssh", n) for n in ("id_ed25519", "id_rsa", "id_ecdsa")]
        if not any(os.path.exists(k + ".pub") for k in keys):
            ctx.confirm("This computer has no ssh key yet. Make one (%s, no passphrase)?\nIt identifies this computer to the Thor; nothing is sent anywhere." % keys[0])
            os.makedirs(os.path.dirname(keys[0]), mode=0o700, exist_ok=True)
            rc, _, err = ctx.run(["ssh-keygen", "-t", "ed25519", "-N", "", "-q", "-f", keys[0]], 20)
            if rc != 0:
                raise StepError("ssh-keygen could not make the key: %s" % (err.strip() or "exit %d" % rc))
        ctx.confirm("Copy this computer's ssh key to %s, so the tool can reach the Thor without a password?\n"
                    "It asks once for the password of the account \"%s\" ON THE THOR." % (ctx.target, ctx.thor_user))
        command = "ssh-copy-id -o StrictHostKeyChecking=accept-new %s" % ctx.target
        if ctx.system == "windows":                               # Windows has no ssh-copy-id: the public key is appended over ssh
            pub = next((k + ".pub" for k in keys if os.path.exists(k + ".pub")), keys[0] + ".pub")
            command = 'type "%s" | ssh -o StrictHostKeyChecking=accept-new %s "%s"' % (pub, ctx.target, self.PUT_KEY)
        ctx.interactive(command,
                               "Copying this computer's ssh key to %s: type the password of \"%s\" on the Thor" % (ctx.target, ctx.thor_user))


class ThorOs(Step):
    key, title, needs, group = "thor_os", "The Thor runs NVIDIA Jetson Linux (Tegra Ubuntu)", ("ssh_login",), "thor"
    how = ("The tool reads NVIDIA's tegrastats, which only Jetson Linux has. Install Jetson Linux on the Thor with NVIDIA's guide:\n    "
           + NVIDIA_QUICK_START + "\nIf this is a different computer than the Thor, correct the Thor's address and run the installer again.")

    def check(self, ctx):
        rc, out, err = ctx.thor("echo kernel=$(uname -r); echo release=$(head -1 /etc/nv_tegra_release 2>/dev/null); "
                                ". /etc/os-release 2>/dev/null; echo os=$PRETTY_NAME; echo model=$(tr -d '\\0' < /proc/device-tree/model 2>/dev/null)")
        if rc != 0:
            return "fail", "no answer: %s" % (err.strip().splitlines()[-1] if err.strip() else "exit %d" % rc)
        d = dict(l.partition("=")[::2] for l in out.splitlines())
        tegra = "tegra" in d.get("kernel", "") or bool(d.get("release"))
        what = ", ".join(x for x in (d.get("model", ""), d.get("os", ""), "kernel " + d.get("kernel", ""), d.get("release", "").split(",")[0]) if x.strip() and x != "kernel ")
        if not tegra:
            return "fail", "not a Jetson: %s" % what
        if "Ubuntu" not in d.get("os", ""):
            return "warn", "a Tegra kernel, but not Ubuntu: %s" % what
        return "pass", what


class Tegrastats(Step):
    key, title, needs, group = "tegrastats", "tegrastats is present and its output is understood", ("thor_os",), "thor"
    how = ("tegrastats comes with Jetson Linux (the package nvidia-l4t-tools). On the Thor:   sudo apt install -y nvidia-l4t-tools\n"
           "If it is there but its lines are not understood, this Jetson Linux prints a form the tool does not know yet:\n"
           "send the line shown to support, with the Jetson Linux version (head -1 /etc/nv_tegra_release).")

    def check(self, ctx):
        rc, out, err = ctx.thor("command -v tegrastats >/dev/null 2>&1 || { echo MISSING; exit 0; }; "
                                "command -v nvidia-smi >/dev/null 2>&1 && echo SMI; timeout 5 tegrastats --interval 1000 | head -1", 15)
        if "MISSING" in out:
            return "fail", "tegrastats is not installed on %s" % ctx.where
        line = next((l for l in out.splitlines() if TG.parse_line(l) is not None), None)
        if line is None:
            shown = (out.strip().splitlines() or err.strip().splitlines() or ["(nothing)"])[-1]
            return "fail", "its output is not understood: %s" % shown[:160]
        v = TG.parse_line(line)
        missing = [name for name, col in (("tj", "tj_c"), ("input power", "vin_w"), ("CPU load", "cpu_load_pct")) if not TG.ok(v.get(col, float("nan")))]
        if missing:
            return "fail", "its lines have no %s: %s" % (" / ".join(missing), line[:140])
        temps = sorted(k[:-2] for k in v if k.endswith("_c"))
        gpu = "GPU load in the line" if "gpu_load_pct" in v else ("GPU load from nvidia-smi" if "SMI" in out else None)
        detail = "understood: %s; input power; CPU load%s" % (", ".join(temps), ("; " + gpu) if gpu else "")
        if gpu is None:
            return "warn", detail + "; NO GPU load (no percentage in the line and no nvidia-smi)"
        return "pass", detail


class StressNg(Step):
    key, title, needs, group = "stress_ng", "stress-ng is installed on the Thor (ARM and Memory stress)", ("thor_os",), "thor"
    how = ("The Thor setup does it (it asks first): it copies thor_setup/thor_stress_setup.sh to the Thor and runs it there.\n"
           "By hand, on the Thor:   bash thor_stress_setup.sh     (it runs: sudo apt update && sudo apt install -y stress-ng)\n"
           "If apt says the lock is held:   sudo systemctl stop packagekit   and try again.")

    def check(self, ctx):
        rc, out, _ = ctx.thor("command -v stress-ng >/dev/null 2>&1 && stress-ng --version 2>/dev/null | head -1")
        return ("pass", out.strip() or "installed") if rc == 0 and out.strip() else ("fail", "not installed on %s" % ctx.where)

    def fix(self, ctx):
        ctx.confirm("stress-ng is not installed on %s. Install it now (sudo apt install stress-ng)?\nIt asks for the password of the Thor's account."
                    % ctx.where)
        ctx.thor_script("thor_stress_setup.sh", "Installing stress-ng on the Thor: type the Thor's password")


class GpuBurn(Step):
    key, title, warn_only, needs, group = "gpu_burn", "CUDA and gpu-burn are on the Thor (GPU and Full stress)", True, ("thor_os",), "thor"
    how = ("GPU stress and Full stress need gpu-burn, built on the Thor with the CUDA compiler. ARM and Memory stress work without it.\n"
           "The Thor setup does it (it asks first): it copies thor_setup/thor_gpu_setup.sh to the Thor and runs it there.\n"
           "By hand, on the Thor, with the Internet:   bash thor_gpu_setup.sh\n"
           "What that script does: sudo apt install build-essential git nvidia-cuda-dev; git clone https://github.com/wilicc/gpu-burn ~/gpu-burn;\n"
           "make COMPUTE=110 there, with the one change CUDA 13 needs in gpu_burn-drv.cpp. If the build fails, send /tmp/gpu_burn_build.log to support.")

    def check(self, ctx):
        rc, out, _ = ctx.thor('test -x "$HOME/gpu-burn/gpu_burn" && echo BUILT; (command -v nvcc || ls -d /usr/local/cuda*/bin/nvcc) 2>/dev/null | tail -1')
        if "BUILT" in out:
            return "pass", "~/gpu-burn/gpu_burn"
        nvcc = [l for l in out.splitlines() if "nvcc" in l]
        return "fail", "gpu-burn is not built%s: GPU stress and Full stress cannot run yet" % ("" if nvcc else ", and the CUDA compiler is not installed")

    def fix(self, ctx):
        ctx.confirm("gpu-burn is not built on %s, so GPU stress and Full stress cannot run.\n"
                    "Install the CUDA compiler and build gpu-burn there now? The Thor needs the Internet for it (apt and GitHub); the CUDA\n"
                    "packages are a large download and the whole takes some minutes. It asks for the Thor's password once. No load is started."
                    % ctx.where, yes="Yes, install and build", no="Not now")
        ctx.thor_script("thor_gpu_setup.sh", "Installing CUDA and building gpu-burn on the Thor: type the Thor's password; this takes some minutes")


class FanHelper(Step):
    key, title, warn_only, needs, group = "fan_helper", "The fan helper is installed on the Thor (Settings, Thor fan)", True, ("thor_os",), "thor"
    how = ("Only needed to set the Thor's fan by hand from the tool. The Thor setup does it (it asks first): it copies\n"
           "thor_setup/thor_fan_setup.sh and thor_setup/thor_fan to the Thor and runs the script there.\n"
           "By hand, from this folder (it asks for the Thor's password once):\n"
           "    scp thor_setup/thor_fan_setup.sh thor_setup/thor_fan USER@ADDRESS:/tmp/\n"
           "    ssh -t USER@ADDRESS bash /tmp/thor_fan_setup.sh")

    def check(self, ctx):
        rc, out, err = ctx.thor("test -x %s || { echo ABSENT; exit 0; }; sudo -n %s status" % (FAN_HELPER, FAN_HELPER))
        if "ABSENT" in out:
            return "fail", "not installed: the fan cannot be set from the tool (everything else works)"
        if rc != 0:
            return "fail", "installed, but sudo asks for a password for it (the sudo rule is missing)"
        ver = next((int(p[7:]) for p in out.split() if p.startswith("helper=") and p[7:].isdigit()), 1)
        if ver < FAN_HELPER_VERSION:
            return "fail", "version %d is installed, this tool brings %d: a fan speed set by hand would not hold" % (ver, FAN_HELPER_VERSION)
        return "pass", out.strip()

    def fix(self, ctx):
        ctx.confirm("Install the fan helper on %s?\nIt is one small script, /usr/local/sbin/thor_fan, and a sudo rule that lets the Thor's account run "
                    "that script, and nothing else, as root without a password. It asks for the Thor's password once." % ctx.where)
        ctx.thor_script("thor_fan_setup.sh", "Installing the fan helper on the Thor: type the Thor's password", also=("thor_fan",))


class Venv(Step):
    key, title, needs = "venv", "The tool's own Python environment (venv)", ("python", "venvmod")
    how = "From the tool's folder:   python3 -m venv --system-site-packages venv"
    how_windows = "From the tool's folder, in a Command Prompt:   py -3 -m venv --system-site-packages venv"

    def check(self, ctx):
        rc, out, _ = ctx.run([ctx.venv_python, "-c", "import sys; print(sys.prefix)"])
        return ("pass", ctx.path("venv")) if rc == 0 else ("fail", "there is no working venv in %s" % ctx.root)

    def fix(self, ctx):
        ctx.say("creating the Python environment in %s ..." % ctx.path("venv"))
        rc, _, err = ctx.run([ctx.python, "-m", "venv", "--system-site-packages", ctx.path("venv")], 180)
        if rc != 0:
            raise StepError("the environment could not be created: %s" % (err.strip().splitlines()[-1] if err.strip() else "exit %d" % rc))


class Packages(Step):
    key, title, needs = "packages", "The tool's Python packages are in the venv (Tk, Pillow)", ("venv", "tk")
    how = ("With Internet, from the tool's folder:   venv/bin/python -m pip install -r requirements.txt\n"
           "Without Internet:   sudo apt install -y python3-pil python3-pil.imagetk")
    how_mac = "With the Internet, from the tool's folder:   venv/bin/python -m pip install -r requirements.txt"
    how_windows = "With the Internet, from the tool's folder:   venv\\Scripts\\python -m pip install -r requirements.txt"
    TEST = "import tkinter; from PIL import Image, ImageTk; import PIL; print(PIL.__version__)"

    # 0.1.38: every package the tool needs is named in requirements.txt and loaded into the venv with pip. That it was done is
    # kept in the venv (requirements.loaded, with the file's hash), so a changed requirements.txt is loaded again.
    MARK = "requirements.loaded"

    def _req(self, ctx):
        """(path of requirements.txt or None, its hash)."""
        p = ctx.path("requirements.txt")
        try:
            return p, hashlib.sha256(open(p, "rb").read()).hexdigest()
        except OSError:
            return None, ""

    def _loaded(self, ctx):
        try:
            return open(ctx.path("venv", self.MARK)).read().split()
        except OSError:
            return []

    def _mark(self, ctx, how):
        req, digest = self._req(ctx)
        if req:
            try:
                os.makedirs(ctx.path("venv"), exist_ok=True)
                with open(ctx.path("venv", self.MARK), "w") as f:
                    f.write("%s %s\n" % (digest, how))
            except OSError:
                pass

    def check(self, ctx):
        rc, out, err = ctx.run([ctx.venv_python, "-c", self.TEST], 30)
        if rc != 0:
            return "fail", err.strip().splitlines()[-1] if err.strip() else "exit %d" % rc
        req, digest = self._req(ctx)
        if not req:
            return "pass", "Tk, Pillow %s" % out.strip()
        got = self._loaded(ctx)
        if got[:1] != [digest]:
            return "fail", "Tk and Pillow %s are there, but requirements.txt is not loaded into the venv yet" % out.strip()
        if got[1:2] == ["system"]:
            return "pass", "Tk, Pillow %s, from this computer's own packages (there was no Internet to load requirements.txt)" % out.strip()
        return "pass", "Tk, Pillow %s; requirements.txt is loaded into the venv" % out.strip()

    def fix(self, ctx):
        req, _ = self._req(ctx)
        if ctx.runner.internet():
            ctx.say("loading %s into the venv ..." % ("requirements.txt" if req else "Pillow"))
            rc, _, err = ctx.run([ctx.venv_python, "-m", "pip", "install", "--disable-pip-version-check"] + (["-r", req] if req else ["pillow"]), 600)
            if rc == 0 and ctx.run([ctx.venv_python, "-c", self.TEST], 30)[0] == 0:
                self._mark(ctx, "pip")
                return
        if req and ctx.run([ctx.venv_python, "-c", self.TEST], 30)[0] == 0:      # the tool has what it needs from this computer's packages
            ctx.say("requirements.txt could not be loaded (no Internet, or pip failed); the tool uses this computer's own Tk and Pillow")
            self._mark(ctx, "system")
            return
        if ctx.runner.internet():
            if ctx.system != "linux":
                raise StepError("Pillow could not be installed into the venv: %s" % ((err.strip().splitlines() or ["pip failed"])[-1][:200]))
        if ctx.system != "linux":
            raise StepError("Pillow (the tool's picture library) is not in the venv and there is no Internet to download it. Connect this "
                            "computer to the Internet and run the installer again.")
        ctx.confirm("Pillow (the tool's picture library) is not in the venv%s.\nInstall Ubuntu's packages python3-pil and python3-pil.imagetk instead? "
                    "It asks for your password (sudo)." % ("" if ctx.runner.internet() else " and there is no Internet to download it"))
        ctx.interactive("sudo apt-get install -y python3-pil python3-pil.imagetk", "Installing Pillow from Ubuntu's packages")
        self._mark(ctx, "system")


class SelfTest(Step):
    key, title, needs = "selftest", "The tool loads in its venv (self-test)", ("packages", "files")
    how = "Run it by hand to see the error:   venv/bin/python run_thor_monitor.py --sim"
    how_windows = "Run it by hand to see the error, from the tool's folder:   venv\\Scripts\\python run_thor_monitor.py --sim"
    TEST = ("import src.gui_thor_monitor as G, src.limits as L, src.banner, src.thorlink; lim = L.load(); "
            "print('ok', G.__version__, len(lim.problems), lim['tj_pass_max_c'])")

    def check(self, ctx):
        if ctx.system == "linux":
            rc, out, err = ctx.run(["bash", "-c", "cd %s && %s -c %s" % (shlex.quote(ctx.root), shlex.quote(ctx.venv_python), shlex.quote(self.TEST))], 60)
        else:                                                     # no bash to count on: the venv's Python goes to the tool's folder itself
            rc, out, err = ctx.run([ctx.venv_python, "-c", "import os, sys; os.chdir(%r); sys.path.insert(0, %r); %s" % (ctx.root, ctx.root, self.TEST)], 60)
        if rc != 0 or not out.startswith("ok"):
            return "fail", (err.strip().splitlines() or ["exit %d" % rc])[-1][:200]
        _, ver, problems, limit = out.split()[:4]
        if problems != "0":
            return "warn", "version %s loads; test_limits.json has %s problem(s): see Settings in the tool" % (ver, problems)
        return "pass", "version %s loads; tj passes under %s C" % (ver, limit)


class Settings(Step):
    key, title = "settings", "The Thor's address is saved in the tool's settings"
    how = "It can also be typed in the tool: Settings, Thor IP address (\"local\" when the tool runs on the Thor itself)."

    def want(self, ctx):
        return ("local", ctx.thor_user) if ctx.mode == "local" else (ctx.thor_ip, ctx.thor_user)

    def check(self, ctx):
        s = load_settings(ctx)
        ip, user = self.want(ctx)
        if s.get("thor_ip") == ip and (ctx.mode == "local" or s.get("thor_user") == user):
            return "pass", "on the Thor itself (local)" if ctx.mode == "local" else "%s@%s" % (user, ip)
        return "fail", "the settings hold %s" % (s.get("thor_ip") or "no address yet")

    def fix(self, ctx):
        s = load_settings(ctx)
        ip, user = self.want(ctx)
        s["thor_ip"] = ip
        if ctx.mode == "remote":
            s["thor_user"] = user
        try:
            with open(ctx.path("thor_monitor_settings.json"), "w") as f:
                json.dump(s, f, indent=2)
        except OSError as e:
            raise StepError("the settings file could not be written: %s" % e)


class DesktopIcon(Step):
    # (0.1.40: the icon is only pointed at a version that loads. Until then it keeps starting the version it started before, so a
    #  failed installation of a new version leaves the user working.)
    key, title, needs = "icon", "Desktop icon and application-menu entry", ("selftest",)
    how = ("The tool also starts from a terminal:   cd <the tool's folder> && venv/bin/python run_thor_monitor.py\n"
           "If the icon on the desktop shows as a text file, right-click it and choose \"Allow Launching\".")
    how_mac = ("The tool also starts from Terminal:   cd <the tool's folder> && venv/bin/python run_thor_monitor.py\n"
               "The icon is the application \"" + MAC_ICON[:-4] + "\" on the Desktop, with the Thor logo. If macOS does not open it:\n"
               "right-click it and choose Open, once; or double-click the file \"" + MAC_ICON_OLD + "\" beside it.")
    how_windows = ("The tool also starts from a Command Prompt:   cd <the tool's folder> & venv\\Scripts\\python run_thor_monitor.py\n"
                   "The icon is the shortcut \"Thor Stress Test Monitor\" on the Desktop.")

    def check(self, ctx):
        if ctx.system == "windows":
            rc, out, err = ctx.run(["powershell", "-NoProfile", "-Command", win_icon_read(ctx)], 30)
            d = dict(l.strip().partition("=")[::2] for l in out.splitlines() if "=" in l)
            if rc != 0 or "AT" not in d:
                return "fail", "not there yet: the shortcut \"%s\" on the Desktop" % WIN_ICON[:-4]
            if os.path.normcase(os.path.normpath(d.get("DIR", ""))) != os.path.normcase(os.path.normpath(ctx.root)):
                return "fail", "points at another folder: %s" % d.get("DIR", "")
            return "pass", d["AT"]
        if ctx.system == "mac":
            p = desktop_places(ctx)[0]
            launch, plist, icns = mac_app_parts(ctx)
            if not os.path.isfile(launch) or not os.path.isfile(plist):
                return "fail", "not there yet: %s" % p
            if open(launch).read() != mac_icon_text(ctx) or not os.access(launch, os.X_OK) or ("<string>%s</string>" % __version__) not in open(plist).read():
                return "fail", "points at another folder or an older version: %s" % p
            return "pass", p + ("" if os.path.isfile(icns) else "   (without the logo: the picture could not be made)")
        want = desktop_entry(ctx)
        missing = [p for p in desktop_places(ctx) if not os.path.exists(p)]
        if missing:
            return "fail", "not there yet: %s" % ", ".join(missing)
        stale = [p for p in desktop_places(ctx) if open(p).read() != want]
        if stale:
            return "fail", "points at another folder or an older version: %s" % ", ".join(stale)
        return "pass", ", ".join(desktop_places(ctx))

    def fix(self, ctx):
        if ctx.system == "windows":
            # the shortcut's picture: the tool's logo as an .ico, made with the venv's Pillow (kept in venv, not among the tool's files)
            ctx.run([ctx.venv_python, "-c", "from PIL import Image; Image.open(%r).save(%r, sizes=[(16, 16), (32, 32), (48, 48), (256, 256)])"
                     % (ctx.path("images", "thor_monitor_logo.png"), ctx.path("venv", "thor_monitor.ico"))], 30)
            rc, out, err = ctx.run(["powershell", "-NoProfile", "-Command", win_icon_make(ctx)], 30)
            if rc != 0:
                raise StepError("the shortcut could not be made: %s" % ((err.strip().splitlines() or ["exit %d" % rc])[-1][:200]))
            return
        if ctx.system == "mac":
            p = desktop_places(ctx)[0]
            launch, plist, icns = mac_app_parts(ctx)
            try:
                for f in (launch, plist, icns):
                    os.makedirs(os.path.dirname(f), exist_ok=True)
                with open(launch, "w") as f:
                    f.write(mac_icon_text(ctx))
                os.chmod(launch, 0o755)
                with open(plist, "w") as f:
                    f.write(MAC_PLIST % (__version__, __version__))
                # the file of 0.1.42 and before is kept beside the application and pointed at this version: it starts the tool
                # (in Terminal) on a Mac where macOS does not let the application open
                old = os.path.join(os.path.dirname(p), MAC_ICON_OLD)
                if not os.path.exists(old) or "run_thor_monitor.py" in open(old).read():
                    with open(old, "w") as f:
                        f.write(mac_icon_text(ctx))
                    os.chmod(old, 0o755)
            except OSError as e:
                raise StepError("the icon could not be written (%s): %s" % (p, e))
            # the picture; without it the application still starts the tool, with macOS's plain picture
            ctx.run([ctx.venv_python, "-c", MAC_ICNS % (ctx.path("images", "thor_monitor_logo.png"), icns)], 60)
            # 0.1.44, the permissions: everything in the application readable, its starter executable, and no mark of macOS's on
            # it that would keep a double-click from opening it (on the first real Mac the icon opened only after these were set)
            old = os.path.join(os.path.dirname(p), MAC_ICON_OLD)
            ctx.run(["chmod", "-R", "u+rwX,go+rX", p], 10)
            ctx.run(["chmod", "755", launch, old], 10)
            ctx.run(["xattr", "-cr", p], 10)
            ctx.run(["xattr", "-c", old], 10)
            ctx.run(["touch", p], 10)                                             # (Finder shows the new picture)
            return
        for p in desktop_places(ctx):
            try:
                os.makedirs(os.path.dirname(p), exist_ok=True)
                with open(p, "w") as f:
                    f.write(desktop_entry(ctx))
                os.chmod(p, 0o755)
            except OSError as e:
                raise StepError("the icon could not be written (%s): %s" % (p, e))
            if os.sep + "Desktop" + os.sep in p:                              # GNOME: mark the desktop copy as allowed to launch
                ctx.run(["gio", "set", p, "metadata::trusted", "true"], 10)
        ctx.run(["update-desktop-database", os.path.join(ctx.home, ".local", "share", "applications")], 15)


class Planned(Step):
    def check(self, ctx):
        return "planned", "in a later version of the installer"


class Updates(Planned):
    key, title = "updates", "Check online for a newer version"


class Contact(Planned):
    key, title = "contact", "Your contact (name, organization, title, e-mail, phone)"


ALL_STEPS = (Python, TkPresent, VenvModule, Files, Internet, LocalNetwork, ThorOnNetwork, SshClient, SshLogin, ThorOs, Tegrastats, StressNg, GpuBurn,
             FanHelper, Venv, Packages, SelfTest, Settings, DesktopIcon, Updates, Contact)


# ---------------------------------------------------------------------- the run
SCOPES = {"all": ("pc", "thor"), "thor": ("thor",), "pc": ("pc",)}
WORDS = {"all": ("INSTALL", "installation"), "pc": ("INSTALL", "installation"), "thor": ("THOR SETUP", "Thor setup")}


class Installer:
    """scope: "all" (a first installation: this computer and the Thor), "thor" (the Thor setup: only the Thor's steps, for a new or
    unprovisioned Thor on a computer that is already installed), "pc" (only this computer's steps, with no Thor at hand)."""

    def __init__(self, ctx, on_update=None, scope="all"):
        self.ctx = ctx
        self.scope = scope if scope in SCOPES else "all"
        self.steps = [s() for s in ALL_STEPS if ctx.mode in s.modes and s.group in SCOPES[self.scope] and not (self.scope != "all" and issubclass(s, Planned))]
        if self.scope == "thor":                                  # the address this Thor was found at is kept for the tool
            self.steps.append(Settings())
        self.state = {s.key: ("pending", "") for s in self.steps}
        self.on_update = on_update or (lambda step, state, detail: None)
        self.log_lines = []
        self.notes = []                                           # what was said at the end, beside the checklist (the other versions)

    def log(self, text):
        self.log_lines.append("%s  %s" % (time.strftime("%H:%M:%S"), text))

    def _set(self, step, state, detail=""):
        self.state[step.key] = (state, detail)
        if state != "run":
            self.log("%-7s %s%s" % (state.upper(), step.title, ("  (%s)" % detail) if detail else ""))
        self.on_update(step, state, detail)

    def number(self, step):
        return self.steps.index(step) + 1

    def by_key(self, key):
        return next((s for s in self.steps if s.key == key), None)

    def run_step(self, step):
        ctx = self.ctx
        blocked = [k for k in step.needs if k in self.state and self.state[k][0] in ("fail", "skip")]
        if blocked:
            first = self.by_key(blocked[0])
            self._set(step, "skip", "waits for step %d (%s)" % (self.number(first), first.title))
            return
        self._set(step, "run")
        try:
            state, detail = step.check(ctx)
            if state == "fail" and step.fix is not None and not ctx.check_only:
                try:
                    step.fix(ctx)
                    state, detail = step.check(ctx)
                    if state == "fail" and isinstance(step, (ThorOnNetwork, SshLogin)):       # a link just made can take a moment
                        time.sleep(0 if getattr(ctx.runner, "fast", False) else 3)
                        state, detail = step.check(ctx)
                except Declined as e:
                    detail = "%s; %s" % (detail, e)
                except StepError as e:
                    detail = str(e)
        except Exception as e:                                                # a step must never take the installer down
            state, detail = "fail", "the installer itself failed here: %s: %s" % (type(e).__name__, e)
        if state == "fail" and step.warn_only:
            state = "warn"
        self._set(step, state, detail)

    def run(self):
        self.log("Thor Stress Test Monitor %s %s, mode %s, %s, in %s%s" % (
            __version__, WORDS[self.scope][1], self.ctx.mode, "on the Thor itself" if self.ctx.mode == "local" else self.ctx.target, self.ctx.root,
            ("  (SAFE TEST COPY: check only, nothing is changed)" if self.ctx.safe_copy else "  (check only: nothing is changed)") if self.ctx.check_only else ""))
        for s in self.steps:
            self.state[s.key] = ("pending", "")
        for s in self.steps:
            self.run_step(s)
        self.log(self.verdict() + ": " + self.summary())
        self.notes = []
        if self.scope in ("all", "pc") and not self.ctx.check_only:
            try:
                self.other_versions()
            except Exception as e:                                # (never the installation's outcome)
                self.notes.append("The other installed versions could not be looked at: %s: %s" % (type(e).__name__, e))
        for n in self.notes:
            self.log(n.replace("\n", " | "))
        return self.succeeded()

    def other_versions(self):
        """At the end: say which versions are installed. After a success, offer to remove the older ones; after a failure nothing is
        offered and nothing is touched, so the version in use keeps working."""
        ctx = self.ctx
        here = os.path.realpath(ctx.root)
        others = [v for v in installed_versions(ctx.home) if os.path.realpath(v["path"]) != here]
        # where recordings made before may be: the other versions installed, and the folder this version's files were copied from
        had = [(v["path"], "version %s" % v["version"], v["recordings"]) for v in others if v["recordings"]]
        src = ctx.source
        if src and os.path.isdir(src) and os.path.realpath(src) != here and os.path.realpath(src) not in [os.path.realpath(p) for p, _, _ in had] \
                and recorded_in(src):
            had.append((src, "the folder this version was installed from", recorded_in(src)))
        if not others and not had:
            return
        mine = version_key(__version__)
        def line(v):
            return "    %-10s %s   %s%s" % (v["version"], v["path"], "%d recorded file(s)" % v["recordings"] if v["recordings"] else "nothing recorded",
                                           "   A MONITOR IS RUNNING FROM IT" if v["running"] else "")
        listing = "\n".join(line(v) for v in others)
        if not self.succeeded():
            if others:
                self.notes.append("This installation did not succeed, so nothing else was touched. The versions installed before are as they "
                                  "were and can be used:\n%s" % listing)
            return
        # 1. always offered: take the earlier recordings along, so nothing is lost and all of it can be opened from this version
        if had:
            choice = ctx.ask("Thor Stress Test Monitor %s is installed in %s and loads.\n\nRecordings, test results and status logs made before are in:\n%s\n\n"
                             "Copy them into this version's folders (perf_data, test_results, status_logs), so they can be opened from this\n"
                             "version? They are copied, not moved: the folders they are in stay as they are, and nothing is overwritten."
                             % (__version__, ctx.root, "\n".join("    %s   %d file(s)   (%s)" % (p, n, what) for p, what, n in had)),
                             [("copy", "Copy them into this version"), ("no", "Do not copy")])
            if choice == "copy":
                done = []
                for p, what, n in had:
                    try:
                        copied, already = copy_recordings(p, ctx.root)
                        done.append("    %d file(s) copied from %s%s" % (copied, p, (" (%d were here already)" % already) if already else ""))
                    except OSError as e:
                        done.append("    could not be copied from %s: %s" % (p, e))
                self.notes.append("Earlier recordings, test results and status logs, copied into %s:\n%s" % (ctx.root, "\n".join(done)))
            else:
                self.notes.append("Earlier recordings were not copied. They are still in:\n%s\nA recording there can be opened from this version "
                                  "with Load CSV." % "\n".join("    %s" % p for p, _, _ in had))
        if not others:
            return
        older = [v for v in others if version_key(v["version"]) < mine]
        if not older:
            self.notes.append("Other versions installed beside this one (none is older, none is removed):\n%s" % listing)
            return
        choice = ctx.ask("Thor Stress Test Monitor %s is installed in %s and loads.\n\nOlder versions are still installed beside it:\n%s\n\n"
                         "Remove the older versions? What they recorded (perf_data, test_results, status_logs) is moved into this version's\n"
                         "folder first; nothing recorded is deleted. A version with a Monitor running from it is left alone."
                         % (__version__, ctx.root, "\n".join(line(v) for v in older)),
                         [("remove", "Remove the older versions"), ("keep", "Keep them")])
        if choice != "remove":
            self.notes.append("Older versions kept beside this one:\n%s\nTo remove one later, run this installer again, or delete its folder "
                              "after copying its recordings." % "\n".join(line(v) for v in older))
            return
        done = []
        for v in older:
            if monitors_running_in(v["path"]):
                done.append("    %-10s kept: a Monitor is running from it (%s)" % (v["version"], v["path"]))
                continue
            try:
                moved, gone = remove_version(v["path"], ctx.root)
                done.append("    %-10s %s%s" % (v["version"], "removed" if gone else "kept: some of its recordings have the same names as files here (%s)" % v["path"],
                                               (", %d recorded file(s) moved into %s" % (moved, ctx.root)) if moved else ""))
            except OSError as e:
                done.append("    %-10s could not be removed: %s (%s)" % (v["version"], e, v["path"]))
        self.notes.append("Older versions:\n%s" % "\n".join(done))

    # ---- the outcome
    def count(self, *states):
        return sum(1 for st, _ in self.state.values() if st in states)

    def succeeded(self):
        return self.count("fail", "skip", "pending", "run") == 0

    def verdict(self):
        return "%s %s" % (WORDS[self.scope][0], "SUCCEEDED" if self.succeeded() else "FAILED")

    def summary(self):
        parts = ["%d of %d steps done" % (self.count("pass", "warn"), len(self.steps) - self.count("planned"))]
        if self.count("warn"):
            parts.append("%d with a remark" % self.count("warn"))
        if self.count("fail"):
            parts.append("%d failed" % self.count("fail"))
        if self.count("skip"):
            parts.append("%d waiting for them" % self.count("skip"))
        return ", ".join(parts)

    def how(self, step):
        """The words under a red X or a warning: how to resolve it, with this install's own user and address in them."""
        system = "windows" if self.ctx.wsl and step.key in ("nic", "thor_net") else self.ctx.system       # (WSL: the Ethernet is Windows')
        text = step.how_on(system).replace("USER@ADDRESS", self.ctx.target).replace("USER", self.ctx.thor_user).replace("ADDRESS", self.ctx.thor_ip)
        return text

    def report(self):
        """The whole checklist as text (the log file, and the console form)."""
        L = ["Thor Stress Test Monitor %s - %s" % (__version__, WORDS[self.scope][1]), ""]
        for s in self.steps:
            st, detail = self.state[s.key]
            L.append(" %s %2d. %s%s" % (MARKS.get(st, "?"), self.number(s), s.title, ("\n        %s" % detail.replace("\n", "\n        ")) if detail else ""))
            if st in ("fail", "warn") and s.how:
                L.append("        How to resolve it:\n          " + self.how(s).replace("\n", "\n          "))
        L += ["", self.verdict() + ": " + self.summary()]
        L += [""] + self.notes if self.notes else []
        if not self.succeeded() or self.count("warn"):
            L.append("Help and support: " + SUPPORT)
        return "\n".join(L) + "\n"

    def save_log(self):
        try:
            d = self.ctx.path("install_logs")
            os.makedirs(d, exist_ok=True)
            p = os.path.join(d, "thor_%s_%s.txt" % ("setup" if self.scope == "thor" else "install", time.strftime("%Y%m%d_%H%M%S")))
            with open(p, "w", encoding="utf-8") as f:
                f.write(self.report() + "\nLog\n" + "\n".join(self.log_lines) + "\n")
            return p
        except OSError:
            return None


# ---------------------------------------------------------------------- the versions installed side by side (0.1.40)
# Each version is installed in its own folder, ~/thor_perf_test_v<version>, so a new version is installed BESIDE the one in use:
# nothing of the old one is touched until the new one is installed and loads. Only then are the older ones offered for removal.
DATA_DIRS = ("perf_data", "test_results", "status_logs")
VERSION_DIR = "thor_perf_test_v"


def version_key(text):
    """ "0.1.9" < "0.1.10": the numbers of a version, to sort by."""
    return tuple(int(n) for n in re.findall(r"\d+", text or "")) or (0,)


def monitors_running_in(folder):
    """The process ids of a Monitor (or installer) running from that folder; [] where that cannot be seen (no /proc)."""
    found, me = [], os.path.realpath(folder)
    try:
        pids = [p for p in os.listdir("/proc") if p.isdigit()]
    except OSError:
        return found
    for pid in pids:
        try:
            cmd = open("/proc/%s/cmdline" % pid, "rb").read().replace(b"\0", b" ").decode("utf-8", "replace")
            if "run_thor_monitor.py" not in cmd and "run_thor_install.py" not in cmd:
                continue
            if int(pid) != os.getpid() and (os.path.realpath(os.readlink("/proc/%s/cwd" % pid)) == me or (me + os.sep) in cmd):
                found.append(int(pid))
        except (OSError, ValueError):
            continue
    return found


def installed_versions(home):
    """The versions installed in the home folder, newest first: [{"path", "version", "recordings", "running", "venv"}]."""
    out = []
    try:
        names = sorted(os.listdir(home))
    except OSError:
        return out
    for name in names:
        p = os.path.join(home, name)
        if not name.startswith(VERSION_DIR) or os.path.islink(p) or not os.path.isfile(os.path.join(p, "run_thor_monitor.py")):
            continue
        try:
            ver = re.search(r'__version__\s*=\s*"([^"]+)"', open(os.path.join(p, "src", "__init__.py"), encoding="utf-8").read()).group(1)
        except (OSError, AttributeError):
            continue                                              # not the tool: left alone
        n = sum(len(fs) for d in DATA_DIRS for _, _, fs in os.walk(os.path.join(p, d)))
        out.append({"path": p, "version": ver, "recordings": n, "running": monitors_running_in(p), "venv": os.path.isdir(os.path.join(p, "venv"))})
    return sorted(out, key=lambda v: version_key(v["version"]), reverse=True)


def same_file(a, b):
    try:
        if os.path.getsize(a) != os.path.getsize(b):
            return False
        with open(a, "rb") as fa, open(b, "rb") as fb:
            while True:
                x, y = fa.read(1 << 20), fb.read(1 << 20)
                if x != y:
                    return False
                if not x:
                    return True
    except OSError:
        return False


def recorded_in(folder):
    """How many files a folder of the tool holds in perf_data, test_results and status_logs."""
    return sum(len(fs) for d in DATA_DIRS for _, _, fs in os.walk(os.path.join(folder, d)))


def copy_recordings(src, into):
    """Copy what a folder of the tool recorded (perf_data, test_results, status_logs) into the folder `into`. The originals stay.
    A file that is already there is not copied again; one of the same name with other contents is copied beside it, with the
    folder it came from in its name, so nothing is lost and nothing is overwritten. -> (files copied, already there)."""
    copied = already = 0
    tag = os.path.basename(os.path.normpath(src))
    for d in DATA_DIRS:
        for base, _, files in os.walk(os.path.join(src, d)):
            for f in sorted(files):
                s = os.path.join(base, f)
                t = os.path.join(into, os.path.relpath(s, src))
                if os.path.exists(t):
                    if same_file(s, t):
                        already += 1
                        continue
                    stem, ext = os.path.splitext(t)
                    t = "%s_from_%s%s" % (stem, tag, ext)
                    if os.path.exists(t):
                        already += 1
                        continue
                os.makedirs(os.path.dirname(t), exist_ok=True)
                shutil.copy2(s, t)
                copied += 1
    return copied, already


def remove_version(old, into):
    """Remove an older version's folder. What it recorded (perf_data, test_results, status_logs) is first moved into the folder
    `into`; a file whose name is already there stays where it is, and then the old folder is kept. -> (files moved, folder removed)."""
    moved, clash = 0, False
    for d in DATA_DIRS:
        for base, _, files in os.walk(os.path.join(old, d)):
            for f in files:
                src = os.path.join(base, f)
                dst = os.path.join(into, os.path.relpath(src, old))
                if os.path.exists(dst):
                    if not same_file(src, dst):                   # (the same file, copied here before, is no clash)
                        clash = True
                    continue
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.move(src, dst)
                moved += 1
    if clash:
        return moved, False
    shutil.rmtree(old)
    return moved, True


def guess_mode(runner=None):
    """ "local" when this computer is itself a Jetson (the installer was started on the Thor), "remote" otherwise."""
    return "local" if os.path.exists("/etc/nv_tegra_release") else "remote"


# ---------------------------------------------------------------------- the console form (no window: --no-gui, or no Tk yet)
G, R, Y, M, B, N = "\033[1;32m", "\033[1;31m", "\033[1;33m", "\033[2m", "\033[1m", "\033[0m"
COLORS = {"pass": G, "fail": R, "warn": Y, "skip": M, "planned": M}


def console_ask(question, options):
    print("\n" + question)
    if options and options[0][0] == ENTRY:                         # a line of text, not a choice
        try:
            a = input("  [%s] (Enter alone keeps it; a single - cancels): " % options[0][1] if options[0][1] else "  (Enter alone cancels): ").strip()
        except EOFError:
            return ENTRY
        return ENTRY if a == "-" or (not a and not options[0][1]) else (a or options[0][1])
    for n, (_, label) in enumerate(options, 1):
        print("   %d) %s" % (n, label))
    while True:
        try:
            a = input("Your choice [1-%d]: " % len(options)).strip()
        except EOFError:
            return options[-1][0]
        if a.isdigit() and 1 <= int(a) <= len(options):
            return options[int(a) - 1][0]


def console_main(root, mode=None, thor_ip=None, thor_user=None, check_only=False, runner=None, out=print, ask=None, scope="all"):
    color = sys.stdout.isatty()
    paint = lambda st, text: (COLORS.get(st, "") + text + N) if color and st in COLORS else text
    saved = {}
    try:
        saved = json.load(open(os.path.join(root, "thor_monitor_settings.json")))
    except (OSError, ValueError):
        pass
    ask = ask or console_ask
    if mode is None and scope == "thor":                           # the Thor setup: as the tool is set up on this computer
        mode = "local" if saved.get("thor_ip") == "local" else "remote"
    if mode is None:
        mode = ask("How will you work with the Thor?", [("remote", "From this computer, over the network (ssh)"), ("local", "On the Thor itself")]
                   if guess_mode() == "remote" else [("local", "On the Thor itself (this computer is a Jetson)"), ("remote", "From this computer, over the network (ssh)")])
    old_ip = saved.get("thor_ip") if saved.get("thor_ip") not in (None, "", "local") else DEFAULT_IP
    ctx = Ctx(root, mode, thor_ip or old_ip, thor_user or saved.get("thor_user") or DEFAULT_USER, runner=runner, ask=ask,
              say=lambda t: out("      " + t), check_only=check_only)

    def update(step, state, detail):
        if state == "run":
            return
        out(" %s %2d. %s" % (paint(state, MARKS.get(state, "?")), inst.number(step), step.title))
        if detail:
            out(paint("skip", "        " + detail.replace("\n", "\n        ")))
        if state in ("fail", "warn") and step.how:
            out("        How to resolve it:\n          " + inst.how(step).replace("\n", "\n          "))

    inst = Installer(ctx, update, scope)
    check_only = ctx.check_only
    out("%sThor Stress Test Monitor %s - %s%s   (%s%s)\n" % (B if color else "", __version__, WORDS[inst.scope][1], N if color else "",
        "on the Thor itself" if mode == "local" else "the Thor at " + ctx.target, ", check only" if check_only else ""))
    if ctx.safe_copy:
        out("  SAFE TEST COPY: the file %s is in this folder, so the installer only checks and changes nothing.\n" % SAFE_MARK)
    ok = inst.run()
    out("\n" + paint("pass" if ok else "fail", "  " + inst.verdict() + "  ") + "  " + inst.summary())
    log = inst.save_log()                                         # (a check-only run is logged too: the log is the one file it writes)
    if log:
        out("The checklist was saved in %s" % log)
    if ok:
        out("Start the tool from its desktop icon, or:   cd %s %s %s run_thor_monitor.py" % (root, "&" if ctx.system == "windows" else "&&", ctx.venv_python_shown))
        out("Release notes: README.md     Documentation: documentation/Thor_Stress_Test_Monitor_User_Guide.pdf     Help: the Help button in the tool")
    else:
        out("Resolve the steps marked %s and run the %s again; it only does what is still missing." % (MARKS["fail"], WORDS[inst.scope][1]))
        out("Help and support: " + SUPPORT)
    return 0 if ok else 1
