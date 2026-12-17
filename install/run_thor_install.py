#!/usr/bin/env python3
"""Install the Thor Stress Test Monitor. The one launcher of the installer on every system: it is started by the script of the
system in the folder beside it (install/linux/install.sh, install/mac/install.command, install\\windows\\install.bat), or by hand:
    python3 install/run_thor_install.py [--no-gui] [--check] [--mode remote|local] [--thor user@address] [--thor-setup | --pc-only]
                                        [--here | --dest FOLDER]
--thor-setup sets up one Thor only (the tool starts it itself for a new Thor); --pc-only installs on this computer with no Thor.

WHERE THE TOOL IS INSTALLED (0.1.38). By default the tool's files are copied into a folder of their own in your home folder,
named with the version:   ~/thor_perf_test_v<version>   (for example ~/thor_perf_test_v0.1.38), and the tool is installed there:
its Python environment (venv) with everything in requirements.txt, its settings, its recordings, and the desktop icon's target.
The folder the installer was started from is left as it is. --dest FOLDER names another folder; --here installs in the folder
the files are in, as before 0.1.38. A check (--check), the Thor setup (--thor-setup) and a folder marked SAFE_TEST_COPY always
work in the folder they are in.

SEVERAL VERSIONS SIDE BY SIDE (0.1.40). A new version is installed beside the ones already there; nothing of them is touched
while it is installed, so a failed installation leaves the version in use working. The desktop icon is pointed at the new
version only once it loads. At the end the installer lists the versions installed and, after a success, asks whether the
older ones are to be removed; what they recorded is moved into the new version's folder first.
The steps are in src/install_steps.py and the window in src/gui_install.py."""
import ctypes
import os
import re
import shutil
import subprocess
import sys

if sys.version_info < (3, 8):
    sys.exit("The Thor Stress Test Monitor needs Python 3.8 or newer; this is Python %d.%d." % sys.version_info[:2])

try:
    # as the tool's own launcher: Xlib is not thread-safe unless told so before the display is opened, and Tk never asks
    if sys.platform.startswith("linux") and os.environ.get("DISPLAY"):
        ctypes.CDLL("libX11.so.6").XInitThreads()
except Exception:
    pass

if sys.platform.startswith("win"):
    try:                                          # the checklist's marks and colors in a Windows console
        os.system("")                             # (turns on the console's color codes)
        for stream in (sys.stdout, sys.stderr):
            if stream is not None:
                stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))       # the tool's folder: this file is in its install/ folder
sys.path.insert(0, ROOT)


def tool_version(root):
    try:
        return re.search(r'__version__\s*=\s*"([^"]+)"', open(os.path.join(root, "src", "__init__.py"), encoding="utf-8").read()).group(1)
    except (OSError, AttributeError):
        return "0"


def default_dest(root, home=None):
    """~/thor_perf_test_v<version>: each version in a folder of its own."""
    return os.path.join(home or os.path.expanduser("~"), "thor_perf_test_v%s" % tool_version(root))


def plan(args, root, home=None):
    """(the folder to install in, the arguments for the installer itself). The folder is `root` when the tool is installed where
    its files are: asked for with --here, for a check, for the Thor setup, in a safe test copy, or when root already is the folder."""
    args, dest, here = list(args), None, False
    out = []
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--here":
            here = True
        elif a == "--dest":
            dest = args[i + 1] if i + 1 < len(args) else None
            i += 1
        elif a.startswith("--dest="):
            dest = a[7:]
        else:
            out.append(a)
        i += 1
    stay = here or "--check" in out or "--thor-setup" in out or "--help" in out or "-h" in out or os.path.exists(os.path.join(root, "SAFE_TEST_COPY"))
    target = os.path.abspath(os.path.expanduser(dest)) if dest else default_dest(root, home)
    if stay or os.path.realpath(target) == os.path.realpath(root):
        return root, out
    return target, out


def copy_tool(root, dest):
    """Copy the tool's files (those named in sha256sums, and the list itself) into dest. The settings and an edited test_limits.json
    that are already in dest are kept; the settings of the folder the files come from go along when dest has none. -> files copied."""
    names = [line.split(None, 1)[1].strip().lstrip("*") for line in open(os.path.join(root, "sha256sums"), encoding="utf-8") if line.strip()]
    n = 0
    for rel in names + ["sha256sums"]:
        src, dst = os.path.join(root, *rel.split("/")), os.path.join(dest, *rel.split("/"))
        if not os.path.isfile(src):
            continue                                  # (the installer's own check of the files names what is missing)
        if rel == "test_limits.json" and os.path.exists(dst):
            continue                                  # limits edited for this computer stay
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)                        # (copy2 keeps the permission to run)
        n += 1
    s_src, s_dst = os.path.join(root, "thor_monitor_settings.json"), os.path.join(dest, "thor_monitor_settings.json")
    if not os.path.isfile(s_src):                     # the folder the files come from has no settings: those of the newest version
        s_src = newest_settings(os.path.dirname(dest), dest) or s_src      # installed beside this one (the Thor's address, the theme)
    if os.path.isfile(s_src) and not os.path.exists(s_dst):
        shutil.copy2(s_src, s_dst)
    return n


def newest_settings(parent, dest):
    """The settings file of the newest version installed in `parent` (other than dest), or None."""
    best = None
    try:
        names = os.listdir(parent)
    except OSError:
        return None
    for name in names:
        p = os.path.join(parent, name, "thor_monitor_settings.json")
        if name.startswith("thor_perf_test_v") and os.path.isfile(p) and os.path.realpath(os.path.join(parent, name)) != os.path.realpath(dest):
            key = tuple(int(x) for x in re.findall(r"\d+", name[len("thor_perf_test_v"):])) or (0,)
            if best is None or key > best[0]:
                best = (key, p)
    return best[1] if best else None


def main():
    args = sys.argv[1:]
    dest, args = plan(args, ROOT)
    if dest != ROOT:
        try:
            n = copy_tool(ROOT, dest)
        except OSError as e:
            sys.exit("The tool's files could not be copied into %s: %s\nInstall where the files are instead:  add --here" % (dest, e))
        print("Thor Stress Test Monitor %s is installed in its own folder:\n    %s\n(%d files copied from %s; that folder is left as it is.)\n"
              % (tool_version(ROOT), dest, n, ROOT), flush=True)
        # (the installer there is told where the files came from: recordings in that folder are offered for copying at the end)
        return subprocess.call([sys.executable, os.path.join(dest, "install", "run_thor_install.py"), "--here"] + args,
                               env=dict(os.environ, THOR_INSTALL_SOURCE=ROOT))
    if "--check" in args and "--thor-setup" not in args and os.path.realpath(default_dest(ROOT)) != os.path.realpath(ROOT) \
            and not os.path.exists(os.path.join(ROOT, "venv")):
        print("Check only, of the files in %s.\nAn installation would copy them into %s and install the tool there (--here: in this folder).\n"
              % (ROOT, default_dest(ROOT)), flush=True)
    try:
        import tkinter  # noqa: F401   (no Tk on this Python yet: the checklist runs in the terminal and offers to install it)
        from src.gui_install import main as gui_main
    except Exception as e:
        if "--no-gui" not in args:
            print("No window can be opened yet (%s): the installer runs in this terminal.\n" % e)
            args.append("--no-gui")
        from src import install_steps as IS
        import argparse
        ap = argparse.ArgumentParser()
        ap.add_argument("--no-gui", action="store_true")
        ap.add_argument("--check", action="store_true")
        ap.add_argument("--mode", choices=("remote", "local"), default=None)
        ap.add_argument("--thor", default=None)
        ap.add_argument("--thor-setup", action="store_true")
        ap.add_argument("--pc-only", action="store_true")
        a = ap.parse_args(args)
        user, ip = None, a.thor
        if ip and "@" in ip:
            user, _, ip = ip.partition("@")
        return IS.console_main(ROOT, a.mode, ip, user, a.check, scope="thor" if a.thor_setup else ("pc" if a.pc_only else "all"))
    return gui_main(args)


if __name__ == "__main__":
    sys.exit(main())
