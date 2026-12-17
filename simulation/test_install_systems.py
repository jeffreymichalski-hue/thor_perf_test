"""The installer on macOS and on Windows (0.1.33): the same steps as on Ubuntu, with the system's own commands for this
computer's side, and the same Thor setup (ssh and the scripts in thor_setup) for the Thor's side. Run against the stand-in
world (test_install_world.py) told which system it is; nothing here needs a Mac, a Windows PC or a Thor."""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src import install_steps as IS                        # noqa: E402
from test_install_world import World, answers, make_root   # noqa: E402

NEW = dict(authorized=False, have_key=False, stress_ng=False, gpu_burn=False, cuda=False, fan_helper=0, venv=False, pillow=False)


def install(tmp_path, system, scope="all", script=None, default="yes", mode="remote", **kw):
    root, home = make_root(tmp_path)
    w = World(system=system, **kw)
    ctx = IS.Ctx(root, mode, "10.42.0.55", "apptronik", runner=w, ask=answers(w, script, default), home=home, python="/usr/bin/python3")
    inst = IS.Installer(ctx, scope=scope)
    inst.run()
    return inst, w, ctx


def progs(w):
    return {c[0] for c in w.calls if c[0] != "interactive"}


def test_a_new_mac_and_a_new_thor(tmp_path):
    inst, w, ctx = install(tmp_path, "mac", **NEW)
    assert inst.succeeded() and inst.verdict() == "INSTALL SUCCEEDED", inst.report()
    assert [s.key for s in inst.steps] == [s.key for s in IS.Installer(IS.Ctx(ctx.root, runner=World()), scope="all").steps]       # the same checklist as on Ubuntu
    did = [c[1] for c in w.calls if c[0] == "interactive"]
    assert did == ["ssh-copy-id -o StrictHostKeyChecking=accept-new apptronik@10.42.0.55",                 # the Thor's side: exactly as from Ubuntu
                   "ssh -t apptronik@10.42.0.55 'bash /tmp/thor_stress_setup.sh'", "ssh -t apptronik@10.42.0.55 'bash /tmp/thor_gpu_setup.sh'",
                   "ssh -t apptronik@10.42.0.55 'bash /tmp/thor_fan_setup.sh'"], did
    assert [tuple(os.path.basename(f) for f in c[3:-1]) for c in w.calls if c[:1] == ("scp",)] == [("thor_stress_setup.sh",), ("thor_gpu_setup.sh",), ("thor_fan_setup.sh", "thor_fan")]
    assert not progs(w) & {"ip", "nmcli", "bash", "gio", "update-desktop-database", "powershell"} and {"ifconfig", "route", "ping", "ssh", "scp"} <= progs(w)
    assert all(c[1:4] == ("-c", "1", "-t") for c in w.calls if c[0] == "ping")                             # macOS's ping: -t is the seconds
    assert "enp3s0 192.168.1.20/24" in inst.state["nic"][1] and "10.9.9.9" not in inst.state["nic"][1] and "127.0.0.1" not in inst.state["nic"][1]
    # 0.1.43: the icon is an application with the Thor logo (to 0.1.42 a .command file with no picture, which was hard to find)
    icon = os.path.join(ctx.home, "Desktop", "Thor Stress Test Monitor.app")
    launch = os.path.join(icon, "Contents", "MacOS", "launch")
    text, plist = open(launch).read(), open(os.path.join(icon, "Contents", "Info.plist")).read()
    assert os.access(launch, os.X_OK) and text.startswith("#!/bin/bash\n") and "cd %s || exit 1" % ctx.root in text
    assert "exec %s run_thor_monitor.py" % os.path.join(ctx.root, "venv", "bin", "python") in text and inst.state["icon"][0] == "pass" and inst.state["icon"][1].startswith(icon)
    assert "<key>CFBundleExecutable</key><string>launch</string>" in plist and "<key>CFBundleIconFile</key><string>thor_monitor</string>" in plist and IS.__version__ in plist
    import plistlib
    assert plistlib.loads(plist.encode())["CFBundleName"] == "Thor Stress Test Monitor"
    pic = [c for c in w.calls if c[0] == ctx.venv_python and c[1] == "-c" and "format='ICNS'" in c[2]]
    assert len(pic) == 1 and "thor_monitor_logo.png" in pic[0][2] and os.path.join(icon, "Contents", "Resources", "thor_monitor.icns") in pic[0][2]
    # the picture itself: the script makes a real .icns from the tool's logo
    import subprocess, sys
    out = str(tmp_path / "logo.icns")
    subprocess.run([sys.executable, "-c", IS.MAC_ICNS % (os.path.join(ROOT, "images", "thor_monitor_logo.png"), out)], check=True)
    assert open(out, "rb").read(4) == b"icns" and os.path.getsize(out) > 10000
    # 0.1.44: the permissions are set on both (on the first real Mac the icons opened only after that), and the .command file is
    # kept beside the application as a second way to start the tool, pointed at this version
    old = os.path.join(ctx.home, "Desktop", "Thor Stress Test Monitor.command")
    assert os.access(old, os.X_OK) and open(old).read() == text
    did = [c for c in w.calls if c[0] in ("chmod", "xattr")]
    assert ("chmod", "-R", "u+rwX,go+rX", icon) in did and ("chmod", "755", launch, old) in did and ("xattr", "-cr", icon) in did and ("xattr", "-c", old) in did
    open(old, "w").write("#!/bin/bash\ncd /an/older/version\nexec python run_thor_monitor.py\n"); import shutil; shutil.rmtree(icon)
    IS.Installer(ctx).run()
    assert os.path.isdir(icon) and open(old).read() == text
    assert not os.path.exists(os.path.join(ctx.home, ".local"))                                           # no Linux desktop entry on a Mac
    assert IS.load_settings(ctx)["thor_ip"] == "10.42.0.55"
    n = len(w.calls); w.asked.clear()                                                                      # again: only checked
    inst2 = IS.Installer(ctx); inst2.run()
    assert inst2.succeeded() and w.asked == [] and not [c for c in w.calls[n:] if c[0] == "interactive"]


def test_a_new_windows_pc_and_a_new_thor(tmp_path):
    inst, w, ctx = install(tmp_path, "windows", **NEW)
    assert inst.succeeded() and inst.verdict() == "INSTALL SUCCEEDED", inst.report()
    did = [c[1] for c in w.calls if c[0] == "interactive"]
    pub = os.path.join(ctx.home, ".ssh", "id_ed25519.pub")
    assert did[0] == ('type "%s" | ssh -o StrictHostKeyChecking=accept-new apptronik@10.42.0.55 "mkdir -p ~/.ssh && chmod 700 ~/.ssh && '
                      'cat >> ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys"' % pub), did[0]                # no ssh-copy-id on Windows
    assert did[1:] == ['ssh -t apptronik@10.42.0.55 "bash /tmp/thor_%s_setup.sh"' % n for n in ("stress", "gpu", "fan")]    # cmd's quotes, the same scripts
    assert os.path.exists(pub) and "'" not in "".join(did)
    assert not progs(w) & {"ip", "nmcli", "bash", "gio", "ifconfig", "ssh-copy-id"} and {"powershell", "ping", "ssh", "scp"} <= progs(w)
    assert all(c[1:3] == ("-n", "1") and c[3] == "-w" for c in w.calls if c[0] == "ping")
    py = os.path.join(ctx.root, "venv", "Scripts", "python.exe")
    assert ctx.venv_python == py and any(c[0] == py and c[1:4] == ("-m", "pip", "install") for c in w.calls)
    assert any(c[0] == "/usr/bin/python3" and c[1:3] == ("-m", "venv") for c in w.calls)
    make = [c[-1] for c in w.calls if c[0] == "powershell" and "$s.Save()" in c[-1]]
    assert len(make) == 1 and "pythonw.exe'" in make[0] and "run_thor_monitor.py" in make[0] and "WorkingDirectory = '%s'" % ctx.root in make[0]
    assert "GetFolderPath('Desktop')" in make[0] and "thor_monitor.ico" in make[0] and w.icon_dir == ctx.root
    assert any(c[0] == py and "thor_monitor.ico" in c[2] and "thor_monitor_logo.png" in c[2] for c in w.calls if len(c) > 2 and c[1] == "-c")
    assert inst.state["icon"][0] == "pass" and inst.state["icon"][1].endswith("Thor Stress Test Monitor.lnk")
    assert "enx00e04c 10.42.0.1/24" in inst.state["nic"][1] and "127.0.0.1" not in inst.state["nic"][1]
    w.icon_dir = "D:\\old\\thor_perf_test"                                                                  # a shortcut left by another folder: made again
    inst2 = IS.Installer(ctx); inst2.run()
    assert inst2.succeeded() and w.icon_dir == ctx.root
    # a ping that Windows reports with exit code 0 but that is no answer ("Destination host unreachable")
    inst3, w3, ctx3 = install(tmp_path / "off", "windows", thor_on=False, default="no")
    assert inst3.state["thor_net"][0] == "fail" and "does not answer" in inst3.state["thor_net"][1]


def test_thor_setup_alone_is_the_same_from_every_system(tmp_path):
    """The Thor setup started by the tool for a new Thor: from a Mac and from Windows it runs the same scripts on the Thor."""
    for system, q in (("mac", "'"), ("windows", '"'), ("linux", "'")):
        inst, w, ctx = install(tmp_path / system, system, scope="thor", stress_ng=False, gpu_burn=False, cuda=False, fan_helper=0)
        assert inst.succeeded() and inst.verdict() == "THOR SETUP SUCCEEDED" and len(inst.steps) == 10, inst.report()
        assert [c[1] for c in w.calls if c[0] == "interactive"] == ["ssh -t apptronik@10.42.0.55 %sbash /tmp/thor_%s_setup.sh%s" % (q, n, q) for n in ("stress", "gpu", "fan")]
        w2 = World(system=system, hostkey_changed=True)                    # another Thor at the same address
        ctx2 = IS.Ctx(ctx.root, "remote", "10.42.0.55", "apptronik", runner=w2, ask=answers(w2), home=ctx.home, python="/usr/bin/python3")
        inst2 = IS.Installer(ctx2, scope="thor"); inst2.run()
        assert inst2.succeeded() and ("ssh-keygen", "-R", "10.42.0.55") in w2.calls


def test_what_is_missing_on_this_computer_is_said_not_installed(tmp_path):
    """On a Mac and on Windows the installer installs no system packages (no apt there): the row says how, in that system's words."""
    for system, tk_words, ssh_words in (("mac", "brew install python-tk", "xcode-select --install"), ("windows", "tcl/tk and IDLE", "OpenSSH Client")):
        inst, w, ctx = install(tmp_path / system, system, python_tk=False, ssh_program=False)
        assert not inst.succeeded() and inst.state["tk"][0] == "fail" and tk_words in inst.state["tk"][1] and tk_words in inst.how(inst.by_key("tk"))
        assert inst.state["ssh_client"][0] == "fail" and ssh_words in inst.how(inst.by_key("ssh_client"))
        assert not [c for c in w.calls if c[0] == "interactive"] and "apt" not in inst.how(inst.by_key("tk")) + inst.how(inst.by_key("ssh_client")) + inst.how(inst.by_key("packages"))
        assert w.asked == []                                               # nothing to agree to: nothing is installed
        inst, w, ctx = install(tmp_path / (system + "2"), system, venv=False, pillow=False, online=False)             # no Internet: Pillow cannot come, and no apt to fall back on
        assert inst.state["packages"][0] == "fail" and "no Internet to download it" in inst.state["packages"][1] and not [c for c in w.calls if c[0] == "interactive"]
    inst, w, ctx = install(tmp_path / "linux", "linux", python_tk=False)   # (Ubuntu still offers apt)
    assert inst.succeeded() and "sudo apt-get install -y python3-tk" in [c[1] for c in w.calls if c[0] == "interactive"]


def test_thor_out_of_range_from_a_mac_or_windows(tmp_path):
    """Changing this computer's address is NetworkManager's work on Ubuntu; elsewhere it is said how by hand. The Thor's side works everywhere."""
    for system, words in (("mac", "System Settings, Network"), ("windows", "Settings, Network & internet")):
        ifs = {"enp3s0": ("192.168.1.20", 24, True), "enp5s0": ("172.16.7.10", 24, False)}
        inst, w, ctx = install(tmp_path / system, system, ifs=dict(ifs), thor_ip="172.16.7.55", thor_on=False, script={"CHECK THE ETHERNET CONNECTION": "enter", "Which side shall change": "no"})
        offered = next(o for q, o in w.asked if "Which side shall change" in q)
        assert offered == ["thor", "no"] and inst.state["thor_net"][0] == "fail"                 # no change of this computer's Ethernet is offered here
        how = inst.how(inst.by_key("thor_net"))
        assert words in how and "mask 255.255.255.0" in how and "arp -a" in how and "10.42.0.55" in how
        assert "nmcli" not in progs(w) and "ip" not in progs(w)
        # the Thor is given an address in this computer's range, typed on the Thor: the same on every system
        root, home = make_root(tmp_path / (system + "t"))
        w = World(system=system, ifs=dict(ifs), thor_ip="172.16.7.55", thor_on=False)
        script = {"CHECK THE ETHERNET CONNECTION": "enter", "Which side shall change": "thor", "Which interface of this computer is the Thor cabled to": "enp5s0"}
        def ask(question, options, w=w):
            w.asked.append((question, [k for k, _ in options]))
            if options[0][0] == IS.ENTRY:
                return "172.16.99.9"
            if "typed ON THE THOR" in question:
                w.thor_on = True                                           # (the user types it there; the Thor comes up at the new address)
                return "yes"
            return next((k for piece, k in script.items() if piece in question), "yes")
        ctx = IS.Ctx(root, "remote", "10.42.0.55", "apptronik", runner=w, ask=ask, home=home, python="/usr/bin/python3")
        inst = IS.Installer(ctx); inst.run()
        typed = next(q for q, o in w.asked if "typed ON THE THOR" in q)
        assert "This computer is 172.16.7.10/24 on enp5s0. The address 172.16.7.55 is free" in typed and inst.succeeded() and ctx.thor_ip == "172.16.7.55", inst.report()


def test_a_mac_or_a_windows_pc_is_never_the_thor_itself(tmp_path):
    for system in ("mac", "windows"):
        inst, w, ctx = install(tmp_path / system, system, mode="local")
        assert ctx.mode == "remote" and "nic" in [s.key for s in inst.steps] and inst.succeeded() and IS.load_settings(ctx)["thor_ip"] == "10.42.0.55"
    assert IS.this_system() == "linux" and IS.Runner().system == "linux" and IS.Runner("mac").system == "mac"
    assert IS.Ctx(ROOT, runner=World(system="windows")).venv_python_shown == "venv\\Scripts\\python" and IS.Ctx(ROOT, runner=World()).venv_python_shown == "venv/bin/python"
    out = []
    root, home = make_root(tmp_path / "c")
    w = World(system="windows")
    assert IS.console_main(root, "remote", "10.42.0.55", "apptronik", runner=w, out=out.append, ask=answers(w)) == 0
    assert any("cd %s & venv\\Scripts\\python run_thor_monitor.py" % root in l for l in out)


def test_the_mac_launcher(tmp_path):
    """install/mac/install.command: finds a Python that has Tk and starts the one installer with it; says where to get one otherwise."""
    script = os.path.join(ROOT, "install", "mac", "install.command")
    text = open(script).read()
    assert subprocess.run(["bash", "-n", script]).returncode == 0 and os.access(script, os.X_OK) and text.startswith("#!/bin/bash\n")
    assert "python.org/downloads/macos" in text and "brew install python python-tk" in text and "xcode-select -p" in text and "right-click the file and choose Open" in text
    for word in ("declare -A", "mapfile", "readarray", "${PY,,}", "&>>"):          # macOS still ships bash 3.2
        assert word not in text, word
    fake = tmp_path / "python3"
    fake.write_text('#!/bin/sh\ncase "$1" in -c) exit ${FAKE_TK:-0};; --version) echo "Python 3.12.3";; *) echo "RAN $*"; exit 7;; esac\n'); fake.chmod(0o755)
    env = dict(os.environ, THOR_PYTHON=str(fake), PATH="/usr/bin:/bin")
    p = subprocess.run(["bash", script, "--thor-setup", "--check"], capture_output=True, text=True, env=env, stdin=subprocess.DEVNULL)
    assert p.returncode == 7 and "Python 3.12.3   (%s)" % fake in p.stdout and "RAN %s --thor-setup --check" % os.path.join(ROOT, "install", "run_thor_install.py") in p.stdout
    p = subprocess.run(["bash", script], capture_output=True, text=True, env=dict(env, FAKE_TK="1"), stdin=subprocess.DEVNULL)
    assert p.returncode == 1 and "No Python 3.8 or newer with Tk was found on this Mac" in p.stdout and "too old or without Tk" in p.stdout and "RAN" not in p.stdout


def test_the_windows_launcher():
    """install/windows/install.bat cannot be run here; what a batch file must be is checked: CRLF lines, plain ASCII, and its parts."""
    raw = open(os.path.join(ROOT, "install", "windows", "install.bat"), "rb").read()
    text = raw.decode("ascii")                                             # (raises on anything a console code page could spoil)
    assert raw.count(b"\r\n") == raw.count(b"\n") > 60 and text.startswith("@echo off\r\n")
    for piece in ('for %%I in ("%~dp0..\\..") do set "ROOT=%%~fI"', 'call :try py -3', 'call :try python', '%PY% "%ROOT%\\install\\run_thor_install.py" %*',
                  "import tkinter", "python.org/downloads/windows", "tcl/tk and IDLE", "winget install Python.Python.3.12", "exit /b %RC%", "chcp 65001"):
        assert piece in text, piece
    labels = [l[1:].strip() for l in text.splitlines() if l.startswith(":")]
    for line in text.splitlines():                                         # every goto and call has its label
        for word in ("goto :", "call :"):
            if word in line and not line.startswith("rem"):
                assert line.split(word)[1].split()[0] in labels, line
    assert not [l for l in text.splitlines() if l.startswith("echo") and any(c in l for c in "&|<>") ]     # no character an echo would act on


def test_the_notes_beside_the_launchers():
    for name, words in (("mac/install_mac.md", "install.command"), ("windows/install_windows.md", "install.bat")):
        text = open(os.path.join(ROOT, "install", name)).read()
        assert words in text and "Not in this version" not in text and "thor_setup" in text
        assert ("not been run on a real" in text) == (name.startswith("windows"))          # the Mac installer ran on a real Mac (0.1.42); Windows not yet
