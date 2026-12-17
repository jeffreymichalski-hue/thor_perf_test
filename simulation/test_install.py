"""The installer's steps against a stand-in for the PC, the network and the Thor (test_install_world.py): what is checked, what is
done only when missing, what is asked first, and what the checklist says when a step cannot be done."""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)

from src import install_steps as IS                        # noqa: E402
from test_install_world import World, answers, make_root   # noqa: E402


def install(tmp_path, world=None, mode="remote", script=None, default="yes", check_only=False, thor_ip="10.42.0.55", files=None):
    world = world or World()
    root, home = make_root(tmp_path, files)
    seen = []
    ctx = IS.Ctx(root, mode, thor_ip, "apptronik", runner=world, ask=answers(world, script, default), say=seen.append, check_only=check_only,
                 home=home, python="/usr/bin/python3")
    inst = IS.Installer(ctx)
    inst.run()
    return inst, world, ctx


def states(inst):
    return {k: v[0] for k, v in inst.state.items()}


def test_everything_in_place_is_only_checked(tmp_path):
    """A PC and a Thor that are already set up: nothing is asked and nothing is changed except the tool's own files (settings, icon)."""
    inst, w, ctx = install(tmp_path)
    assert inst.succeeded() and inst.verdict() == "INSTALL SUCCEEDED", inst.report()
    st = states(inst)
    assert st["updates"] == st["contact"] == "planned" and all(v == "pass" for k, v in st.items() if k not in ("updates", "contact")), st
    assert w.asked == [] and not [c for c in w.calls if c[0] == "interactive"] and not [c for c in w.calls if c[:3] == ("nmcli", "connection", "add")]
    assert [s.key for s in inst.steps] == ["python", "tk", "venvmod", "files", "internet", "nic", "thor_net", "ssh_client", "ssh_login", "thor_os",
                                           "tegrastats", "stress_ng", "gpu_burn", "fan_helper", "venv", "packages", "selftest", "settings", "icon",
                                           "updates", "contact"]
    assert json.load(open(ctx.path("thor_monitor_settings.json"))) == {"thor_ip": "10.42.0.55", "thor_user": "apptronik"}
    assert "understood: cpu, gpu, soc012, soc345, tj; input power; CPU load; GPU load from nvidia-smi" == inst.state["tegrastats"][1]
    assert "NVIDIA Jetson AGX Thor Developer Kit, Ubuntu 24.04.5 LTS, kernel 6.8.12-1029-tegra, # R39 (release)" == inst.state["thor_os"][1]
    assert inst.summary() == "19 of 19 steps done"
    # the icon: in the application menu and on the desktop, starting the tool from its venv in its own folder
    for p in (os.path.join(ctx.home, ".local", "share", "applications", IS.DESKTOP_ID), os.path.join(ctx.home, "Desktop", IS.DESKTOP_ID)):
        text = open(p).read()
        assert "Name=Thor Stress Test Monitor" in text and "Exec=%s %s" % (ctx.venv_python, ctx.path("run_thor_monitor.py")) in text
        assert "Path=%s\n" % ctx.root in text and "Icon=%s" % ctx.path("images", "thor_monitor_logo.png") in text and os.access(p, os.X_OK)
    assert ("gio", "set", os.path.join(ctx.home, "Desktop", IS.DESKTOP_ID), "metadata::trusted", "true") in w.calls
    log = inst.save_log()
    assert log and "INSTALL SUCCEEDED: 19 of 19 steps done" in open(log).read() and os.path.dirname(log) == ctx.path("install_logs")
    inst2 = IS.Installer(ctx); inst2.run()                                    # run again: the same answer, and still nothing asked
    assert inst2.succeeded() and w.asked == []


def test_a_new_pc_and_thor_are_set_up_step_by_step(tmp_path):
    """Nothing in place: every missing thing is asked for first, then done, in order. What is installed on the Thor is done by
    its script from thor_setup, copied to the Thor and run there (0.1.30): stress-ng, CUDA and gpu-burn, the fan helper."""
    w = World(python_tk=False, venvmod=False, ssh_program=False, authorized=False, have_key=False, stress_ng=False, gpu_burn=False, fan_helper=0,
              venv=False, pillow=False, online=False)
    inst, w, ctx = install(tmp_path, w)
    st = states(inst)
    assert inst.succeeded(), inst.report()
    assert st["gpu_burn"] == "pass" and st["internet"] == "warn" and st["fan_helper"] == "pass" and st["stress_ng"] == "pass" and st["packages"] == "pass"
    did = [c[1] for c in w.calls if c[0] == "interactive"]
    assert did[0] == "sudo apt-get install -y python3-tk" and did[1] == "sudo apt-get install -y python3-venv" and did[2] == "sudo apt-get install -y openssh-client"
    assert did[3] == "ssh-copy-id -o StrictHostKeyChecking=accept-new apptronik@10.42.0.55"
    assert did[4] == "ssh -t apptronik@10.42.0.55 'bash /tmp/thor_stress_setup.sh'"
    assert did[5] == "ssh -t apptronik@10.42.0.55 'bash /tmp/thor_gpu_setup.sh'"
    assert did[6] == "ssh -t apptronik@10.42.0.55 'bash /tmp/thor_fan_setup.sh'"
    assert did[7] == "sudo apt-get install -y python3-pil python3-pil.imagetk" and len(did) == 8          # no Internet: Ubuntu's Pillow
    scp = [c for c in w.calls if c[:1] == ("scp",)]                           # each script goes to the Thor; the fan's with the helper beside it
    assert [tuple(os.path.basename(f) for f in c[3:-1]) for c in scp] == [("thor_stress_setup.sh",), ("thor_gpu_setup.sh",), ("thor_fan_setup.sh", "thor_fan")]
    assert all(c[-1] == "apptronik@10.42.0.55:/tmp/" for c in scp)
    assert os.path.exists(os.path.join(ctx.home, ".ssh", "id_ed25519.pub"))
    assert ("/usr/bin/python3", "-m", "venv", "--system-site-packages", ctx.path("venv")) in w.calls
    asked = [q for q, _ in w.asked]
    assert len(asked) == 9 and "no ssh key yet" in asked[3] and "password of the account \"apptronik\" ON THE THOR" in asked[4], asked
    assert "Install the CUDA compiler and build gpu-burn there now?" in asked[6] and "No load is started" in asked[6]
    assert "nothing else, as root without a password" in asked[7] and "no Internet to download it" in asked[8]
    assert "thor_setup/thor_gpu_setup.sh" in inst.how(inst.by_key("gpu_burn")) and inst.summary() == "19 of 19 steps done, 1 with a remark"
    # CUDA and gpu-burn declined ("Not now"): a remark, the install stands, and the row says what cannot run
    w2 = World(gpu_burn=False, cuda=False)
    inst2, w2, ctx2 = install(tmp_path / "c", w2, script={"gpu-burn is not built": "no"})
    assert inst2.succeeded() and inst2.state["gpu_burn"][0] == "warn" and "and the CUDA compiler is not installed" in inst2.state["gpu_burn"][1]
    assert "not done: you answered no" in inst2.state["gpu_burn"][1] and not [c for c in w2.calls if c[0] == "interactive"]
    # with Internet, Pillow is downloaded into the venv and nothing is asked for it
    inst, w, ctx = install(tmp_path / "b", World(pillow=False))
    assert inst.succeeded() and w.asked == [] and (ctx.venv_python, "-m", "pip", "install", "--disable-pip-version-check", "pillow") in w.calls


def test_check_only_changes_nothing(tmp_path):
    w = World(authorized=False, stress_ng=False, venv=False)
    inst, w, ctx = install(tmp_path, w, check_only=True)
    st = states(inst)
    assert not inst.succeeded() and inst.verdict() == "INSTALL FAILED"
    assert st["ssh_login"] == "fail" and st["thor_os"] == st["tegrastats"] == st["stress_ng"] == st["fan_helper"] == "skip" and st["venv"] == "fail"
    assert st["packages"] == st["selftest"] == st["icon"] == "skip" and st["settings"] == "fail"
    assert inst.state["thor_os"][1] == "waits for step 9 (ssh logs in to the Thor without a password)"
    assert w.asked == [] and not [c for c in w.calls if c[0] == "interactive"] and not os.path.exists(ctx.path("thor_monitor_settings.json"))
    assert not os.path.exists(os.path.join(ctx.home, "Desktop", IS.DESKTOP_ID)) and not os.path.exists(os.path.join(ctx.home, ".ssh"))
    assert "Permission denied (publickey,password)" in inst.state["ssh_login"][1]
    how = inst.how(inst.by_key("ssh_login"))
    assert "ssh-copy-id apptronik@10.42.0.55" in how and "USER" not in how and "ADDRESS" not in how
    rep = inst.report()
    assert " ✘  9. ssh logs in to the Thor without a password" in rep and "How to resolve it:" in rep and "Help and support: Jeff Michalski" in rep
    assert rep.rstrip().splitlines()[-2].startswith("INSTALL FAILED: ")


def test_a_safe_test_copy_only_ever_checks(tmp_path):
    """0.1.29: a copy of the tool's folder with the file SAFE_TEST_COPY in it is for trying a new version while a long test runs
    on the Thor from the real folder: the installer there checks and changes nothing, even when it was not asked to check only."""
    from src import SAFE_MARK, safe_test_copy
    root, home = make_root(tmp_path)
    assert SAFE_MARK == "SAFE_TEST_COPY" and not safe_test_copy(root)
    assert safe_test_copy() == os.path.exists(os.path.join(ROOT, SAFE_MARK))        # (these checks may themselves be run in a safe test copy)
    w = World(authorized=False, stress_ng=False, fan_helper=1, venv=False)
    open(os.path.join(root, SAFE_MARK), "w").close()
    assert safe_test_copy(root)
    ctx = IS.Ctx(root, "remote", "10.42.0.55", "apptronik", runner=w, ask=answers(w), home=home, python="/usr/bin/python3", check_only=False)
    assert ctx.safe_copy and ctx.check_only
    inst = IS.Installer(ctx); inst.run()
    assert w.asked == [] and not [c for c in w.calls if c[0] == "interactive"] and not [c for c in w.calls if c[:1] in (("scp",), ("ssh-keygen",))]
    assert not [c for c in w.calls if c[:2] == ("nmcli", "connection")] and not os.path.exists(os.path.join(root, "thor_monitor_settings.json"))
    assert not os.path.exists(os.path.join(home, "Desktop", IS.DESKTOP_ID)) and not os.path.exists(os.path.join(root, "venv"))
    assert "SAFE TEST COPY: check only, nothing is changed" in inst.log_lines[0] and not inst.succeeded()
    # everything it ran on the Thor only reads: no load is started or stopped, the fan is only asked for its status
    thor_cmds = [c[-1] for c in w.calls if c[:1] == ("ssh",)]
    assert thor_cmds and not any(x in cmd for cmd in thor_cmds for x in ("pkill", "stress-ng --cpu", "stress-ng --vm", "gpu_burn -", "thor_fan auto", "apt-get", "sudo install"))
    out = []
    assert IS.console_main(root, "remote", "10.42.0.55", "apptronik", runner=World(venv=False), out=out.append, ask=answers(w), check_only=False) == 1
    text = "\n".join(out)
    assert "SAFE TEST COPY: the file SAFE_TEST_COPY is in this folder" in text and ", check only)" in out[0]
    assert "install_logs" in os.listdir(root) and "venv" not in os.listdir(root) and "thor_monitor_settings.json" not in os.listdir(root)   # only its log
    os.remove(os.path.join(root, SAFE_MARK))                                  # the mark gone: the same folder installs for real
    ctx = IS.Ctx(root, "remote", "10.42.0.55", "apptronik", runner=World(venv=False), ask=answers(w), home=home, python="/usr/bin/python3")
    assert not ctx.safe_copy and not ctx.check_only and IS.Installer(ctx).run() is True


def test_saying_no_changes_nothing_and_says_how(tmp_path):
    w = World(authorized=False)
    inst, w, ctx = install(tmp_path, w, default="no")
    assert states(inst)["ssh_login"] == "fail" and "not done: you answered no" in inst.state["ssh_login"][1]
    assert not [c for c in w.calls if c[0] == "interactive"] and w.authorized is False and not inst.succeeded()


def test_thor_out_of_range_share_a_cable_link(tmp_path):
    """The Thor is not in the range of any interface: this computer shares a link on the interface the user picks, the Thor takes an
    address by itself, and that address becomes the tool's."""
    w = World(ifs={"enp3s0": ("192.168.1.20", 24, True)}, devices=[("enp3s0", "connected", "office"), ("enx00e04c", "disconnected", "--")])
    inst, w, ctx = install(tmp_path, w, script={"CHECK THE ETHERNET CONNECTION": "enter", "Which side shall change": "share", "Which wired interface": "enx00e04c"})
    assert inst.succeeded(), inst.report()
    q = dict((q.split("\n")[0][:40], (q, k)) for q, k in w.asked)
    # 0.1.39: first the alert (what to check, NVIDIA's instructions), then the address is asked for, then the offer with the caution
    alert, entry, side = w.asked[0], w.asked[1], w.asked[2]
    assert "The Thor does not answer at 10.42.0.55 (nor at 192.168.55.1)" in alert[0] and "CHECK THE ETHERNET CONNECTION" in alert[0]
    assert "link light on at both ends" in alert[0] and IS.NVIDIA_QUICK_START in alert[0] and IS.NVIDIA_REMOTE in alert[0] and "hostname -I" in alert[0]
    assert alert[1] == ["enter", "retry", "nvidia", "no"]
    assert "Enter the Thor's Ethernet address" in entry[0] and entry[1] == [IS.ENTRY]
    assert "The Thor's address 10.42.0.55 is not in the range of any network interface" in side[0] and "enp3s0             192.168.1.20/24   (this computer's Internet link)" in side[0]
    assert side[1] == ["pc", "share", "thor", "no"] and "Nothing is changed until you confirm" in side[0]
    for q in (side[0], w.asked[3][0], w.asked[4][0]):                          # the caution, at the offer and at each change itself
        assert "can break other programs and connections" in q and "Inform your organization's IT department" in q and "ask them for assistance" in q
    assert w.asked[3][1] == ["enp3s0", "enx00e04c", "no"] and "loses that use" in w.asked[3][0]
    assert "shared connection named \"thor-share\" on enx00e04c" in w.asked[4][0] and "A device answers at 10.42.0.87" in w.asked[5][0]
    add = next(c for c in w.calls if c[:3] == ("nmcli", "connection", "add"))
    assert add == ("nmcli", "connection", "add", "type", "ethernet", "ifname", "enx00e04c", "con-name", "thor-share", "ipv4.method", "shared", "ipv6.method", "ignore")
    assert ctx.thor_ip == "10.42.0.87" and json.load(open(ctx.path("thor_monitor_settings.json")))["thor_ip"] == "10.42.0.87"
    assert inst.state["thor_net"] == ("pass", "10.42.0.87 answers") and "apptronik@10.42.0.87" in inst.state["ssh_login"][1]


def test_thor_out_of_range_change_this_computer(tmp_path):
    w = World(ifs={"enp3s0": ("192.168.1.20", 24, True)}, devices=[("enp3s0", "connected", "office"), ("enx00e04c", "disconnected", "--")],
              thor_ip="192.168.5.55", thor_dhcp=False)
    inst, w, ctx = install(tmp_path, w, script={"CHECK THE ETHERNET CONNECTION": "enter", "Which side shall change": "pc", "Which wired interface": "enx00e04c"}, thor_ip="192.168.5.55")
    assert inst.succeeded(), inst.report()
    assert "Give this computer the address 192.168.5.1/24 on enx00e04c" in w.asked[4][0] and "other interfaces are not touched" in w.asked[4][0]
    assert "Inform your organization's IT department" in w.asked[4][0]
    add = next(c for c in w.calls if c[:3] == ("nmcli", "connection", "add"))
    assert add[-6:] == ("ipv4.method", "manual", "ipv4.addresses", "192.168.5.1/24", "ipv6.method", "ignore") and add[8] == "thor-link"
    assert w.ifs["enp3s0"] == ("192.168.1.20", 24, True)                      # the Internet link is as it was
    # ... and declining the exact change leaves everything as it was
    w = World(ifs={"enp3s0": ("192.168.1.20", 24, True)}, devices=[("enx00e04c", "disconnected", "--")], thor_ip="192.168.5.55")
    inst, w, ctx = install(tmp_path / "b", w, script={"CHECK THE ETHERNET CONNECTION": "enter", "Which side shall change": "pc", "Which wired interface": "enx00e04c", "Give this computer": "no"}, thor_ip="192.168.5.55")
    assert not inst.succeeded() and not [c for c in w.calls if c[:3] == ("nmcli", "connection", "add")] and states(inst)["ssh_login"] == "skip"


def test_thor_out_of_range_change_the_thor(tmp_path):
    """The Thor's side: the installer cannot reach it yet, so it works out a free address in this computer's range and shows the
    command to type on the Thor; the tool then uses that address."""
    w = World(ifs={"enp3s0": ("192.168.1.20", 24, True), "enp5s0": ("172.16.7.10", 24, False)}, thor_ip="172.16.7.55", thor_on=False)
    script = {"CHECK THE ETHERNET CONNECTION": "enter", "Which side shall change": "thor", "Which interface of this computer is the Thor cabled to": "enp5s0"}
    root, home = make_root(tmp_path)
    def ask(question, options):
        w.asked.append((question, [k for k, _ in options]))
        if "typed ON THE THOR" in question:
            w.thor_on = True                                                  # (the user types it there; the Thor comes up at the new address)
            return "yes"
        if options[0][0] == IS.ENTRY:
            return "172.16.99.9"                                              # (an address outside every range of this computer)
        return next((k for p, k in script.items() if p in question), "yes")
    ctx = IS.Ctx(root, "remote", "10.42.0.55", "apptronik", runner=w, ask=ask, home=home, python="/usr/bin/python3")
    inst = IS.Installer(ctx); inst.run()
    assert inst.succeeded(), inst.report()
    told = next(q for q, _ in w.asked if "typed ON THE THOR" in q)
    assert "This computer is 172.16.7.10/24 on enp5s0. The address 172.16.7.55 is free" in told
    assert "ipv4.method manual ipv4.addresses 172.16.7.55/24" in told and "sudo nmcli connection modify" in told
    assert ctx.thor_ip == "172.16.7.55" and not [c for c in w.calls if c[:3] == ("nmcli", "connection", "add")]
    # NVIDIA's guide: opened, and the step stays failed with the link in its words
    w = World(ifs={"enp3s0": ("192.168.1.20", 24, True)})
    inst, w, ctx = install(tmp_path / "b", w, script={"CHECK THE ETHERNET CONNECTION": "nvidia"})
    assert w.opened == [IS.NVIDIA_QUICK_START, IS.NVIDIA_REMOTE] and states(inst)["thor_net"] == "fail"                # both pages, once
    assert IS.NVIDIA_QUICK_START in inst.how(inst.by_key("thor_net")) and IS.NVIDIA_REMOTE in inst.how(inst.by_key("thor_net"))
    # in range but silent: the alert, and when the same address is entered again, the Thor itself is the matter (nothing to change here)
    w = World(thor_on=False)
    inst, w, ctx = install(tmp_path / "c", w)                                                                          # "Stop here"
    assert "is in this computer's range but does not answer" in inst.state["thor_net"][1] and len(w.asked) == 1 and w.asked[0][1][-1] == "no"
    w = World(thor_on=False)
    inst, w, ctx = install(tmp_path / "d", w, script={"CHECK THE ETHERNET CONNECTION": "enter"})
    assert "is in this computer's range, so the addresses fit, but nothing answers there" in inst.state["thor_net"][1] and len(w.asked) == 2
    assert not [c for c in w.calls if c[:1] == ("nmcli",) and "add" in c]
    # the Thor sits at the address a Thor has on a USB-C cable: found by itself, used after a yes
    w = World(ifs={"usb0": ("192.168.55.100", 24, False), "enp3s0": ("192.168.1.20", 24, True)}, thor_ip="192.168.55.1")
    inst, w, ctx = install(tmp_path / "e", w)
    assert inst.succeeded() and ctx.thor_ip == "192.168.55.1" and "a device answers at 192.168.55.1, an address a Thor usually has" in w.asked[0][0], inst.report()
    # the address is entered by hand, with the account in front: both are taken
    w = World(ifs={"enp3s0": ("192.168.1.20", 24, True)}, thor_ip="192.168.1.77")
    inst, w, ctx = install(tmp_path / "f", w, script={"CHECK THE ETHERNET CONNECTION": "enter", "Enter the Thor's Ethernet address": "nvidia@192.168.1.77"})
    assert inst.succeeded() and ctx.thor_ip == "192.168.1.77" and ctx.thor_user == "nvidia", inst.report()
    assert json.load(open(ctx.path("thor_monitor_settings.json")))["thor_ip"] == "192.168.1.77"
    w = World(ifs={"enp3s0": ("192.168.1.20", 24, True)})                                                              # something that is no address
    inst, w, ctx = install(tmp_path / "g", w, script={"CHECK THE ETHERNET CONNECTION": "enter", "Enter the Thor's Ethernet address": "my thor!"})
    assert "is not an address" in inst.state["thor_net"][1]


def test_no_network_interface_at_all(tmp_path):
    inst, w, ctx = install(tmp_path, World(ifs={}))
    st = states(inst)
    assert st["nic"] == "fail" and st["thor_net"] == "skip" and st["ssh_login"] == "skip" and st["venv"] == "pass" and st["icon"] == "pass"
    assert "Plug an Ethernet cable" in inst.how(inst.by_key("nic")) and inst.summary().endswith("1 failed, 7 waiting for them")


def test_on_the_thor_itself(tmp_path):
    """Local mode: no network and no ssh steps, the Thor's commands run here, and the tool's address for the Thor is "local"."""
    w = World(stress_ng=False, fan_helper=1)
    inst, w, ctx = install(tmp_path, w, mode="local")
    assert inst.succeeded(), inst.report()
    assert [s.key for s in inst.steps] == ["python", "tk", "venvmod", "files", "internet", "thor_os", "tegrastats", "stress_ng", "gpu_burn", "fan_helper",
                                           "venv", "packages", "selftest", "settings", "icon", "updates", "contact"]
    assert not [c for c in w.calls if c[:1] in (("ssh",), ("scp",), ("ping",), ("nmcli",))]
    did = [c[1] for c in w.calls if c[0] == "interactive"]
    assert did == ["bash %s" % ctx.path("thor_setup", "thor_stress_setup.sh"), "bash %s" % ctx.path("thor_setup", "thor_fan_setup.sh")]     # straight from the folder
    assert json.load(open(ctx.path("thor_monitor_settings.json")))["thor_ip"] == "local" and inst.state["settings"][1] == "on the Thor itself (local)"
    assert "version 1 is installed, this tool brings 3" in w.asked[1][0] or "Install the fan helper on this Thor" in w.asked[1][0]


def test_not_a_thor_and_tegrastats_not_understood(tmp_path):
    inst, w, ctx = install(tmp_path, World(kernel="6.8.0-48-generic", release=""))
    st = states(inst)
    assert st["thor_os"] == "fail" and inst.state["thor_os"][1].startswith("not a Jetson: ") and st["tegrastats"] == st["stress_ng"] == "skip"
    assert IS.NVIDIA_QUICK_START in inst.how(inst.by_key("thor_os"))
    inst, w, ctx = install(tmp_path / "b", World(tegrastats=None))
    assert inst.state["tegrastats"] == ("fail", "tegrastats is not installed on the Thor") and "nvidia-l4t-tools" in inst.how(inst.by_key("tegrastats"))
    inst, w, ctx = install(tmp_path / "c", World(tegrastats="RAM 100/200MB CPU: 14 cores busy; temps: 50,51,52"))
    assert inst.state["tegrastats"][0] == "fail" and "its output is not understood: RAM 100/200MB CPU: 14 cores busy" in inst.state["tegrastats"][1]
    line = "12-04-2026 16:41:19 RAM 1/2MB CPU [10%@2601] cpu@50C gpu@50C"                                     # a line with no tj and no input power
    inst, w, ctx = install(tmp_path / "d", World(tegrastats=line))
    assert inst.state["tegrastats"][0] == "fail" and "have no tj / input power" in inst.state["tegrastats"][1]
    inst, w, ctx = install(tmp_path / "e", World(nvidia_smi=False))                                           # no GPU load anywhere: a remark
    assert inst.state["tegrastats"][0] == "warn" and "NO GPU load" in inst.state["tegrastats"][1] and inst.succeeded()
    inst, w, ctx = install(tmp_path / "f", World(fan_helper=-1), default="no")                               # the fan helper never fails the install
    assert inst.state["fan_helper"][0] == "warn" and "sudo asks for a password" in inst.state["fan_helper"][1] and inst.succeeded()


def test_files_are_verified(tmp_path):
    inst, w, ctx = install(tmp_path)
    assert inst.state["files"] == ("pass", "8 files verified, version %s" % IS.__version__)
    open(ctx.path("run_thor_monitor.py"), "w").write("changed")
    os.remove(ctx.path("README.md"))
    inst = IS.Installer(ctx); inst.run()
    assert inst.state["files"][0] == "fail" and "2 of 8 differ: README.md (missing), run_thor_monitor.py" == inst.state["files"][1]
    assert inst.state["selftest"][0] == "skip" and not inst.succeeded()
    inst, w, ctx = install(tmp_path / "b")
    open(ctx.path("test_limits.json"), "w").write('{"limits": {}}')           # the limits file is the user's to edit: said, not failed
    inst = IS.Installer(ctx); inst.run()
    assert inst.state["files"][0] == "warn" and "test_limits.json was edited" in inst.state["files"][1] and inst.succeeded()


def test_no_terminal_to_answer_in(tmp_path):
    """Started by a double click with no terminal program to open: the step says which command to run by hand."""
    inst, w, ctx = install(tmp_path, World(authorized=False, terminal=False))
    assert states(inst)["ssh_login"] == "fail" and "Open a terminal and run:\n    ssh-copy-id" in inst.state["ssh_login"][1]


def test_a_step_that_breaks_does_not_take_the_installer_down(tmp_path):
    class Broken(World):
        def internet(self):
            raise RuntimeError("boom")
    inst, w, ctx = install(tmp_path, Broken())
    assert inst.state["internet"][0] == "warn" and "the installer itself failed here: RuntimeError: boom" in inst.state["internet"][1] and inst.succeeded()


def test_console_form(tmp_path):
    root, home = make_root(tmp_path)
    w, out = World(authorized=False, gpu_burn=False), []
    rc = IS.console_main(root, "remote", "10.42.0.55", "apptronik", runner=w, out=out.append, ask=answers(w, {"gpu-burn is not built": "no"}))
    text = "\n".join(out)
    assert rc == 0 and "INSTALL SUCCEEDED" in text and " ✔  9. ssh logs in to the Thor without a password" in text
    assert " ⚠ 13. CUDA and gpu-burn are on the Thor (GPU and Full stress)" in text and "How to resolve it:" in text and " … 20. Check online" in text
    assert "The checklist was saved in " in text and "Start the tool from its desktop icon" in text
    w, out = World(thor_on=False), []
    rc = IS.console_main(root, "remote", runner=w, out=out.append, ask=answers(w), check_only=True)
    text = "\n".join(out)
    assert rc == 1 and "INSTALL FAILED" in text and "Help and support: Jeff Michalski" in text and "check only" in text and " – " in text
    w, out, asked = World(), [], []
    def ask(q, opts):                                                         # no mode given: it is the first question
        asked.append((q, [k for k, _ in opts]))
        return "local" if "How will you work" in q else "yes"
    assert IS.console_main(root, runner=w, out=out.append, ask=ask) == 0 and asked[0] == ("How will you work with the Thor?", ["remote", "local"])
    assert "on the Thor itself" in out[0]


def test_install_sh_and_the_launcher():
    sh = os.path.join(ROOT, "install", "linux", "install.sh")                 # one folder per system: install/linux, install/mac, install/windows
    assert os.path.isdir(os.path.join(ROOT, "install", "mac")) and os.path.isdir(os.path.join(ROOT, "install", "windows"))
    assert not os.path.exists(os.path.join(ROOT, "install.sh")) and not os.path.exists(os.path.join(ROOT, "run_thor_install.py"))
    assert subprocess.run(["bash", "-n", sh]).returncode == 0
    text = open(sh).read()
    assert "python3-venv python3-tk" in text and "https://www.python.org/downloads/" in text and 'exec python3 "$ROOT/install/run_thor_install.py" "$@"' in text and 'ROOT="$(cd "$HERE/../.." && pwd)"' in text
    # started from another folder: the launcher and the script find the tool's folder themselves
    p = subprocess.run([sys.executable, os.path.join(ROOT, "install", "run_thor_install.py"), "--help"], capture_output=True, text=True, timeout=60, cwd="/")
    assert p.returncode == 0 and "--check" in p.stdout and "--no-gui" in p.stdout
    p = subprocess.run(["bash", sh, "--no-gui", "--check", "--mode", "local"], capture_output=True, text=True, timeout=120, cwd="/")
    assert "Thor Stress Test Monitor %s - installation" % IS.__version__ in p.stdout and "The tool's files are complete" in p.stdout, p.stdout + p.stderr
    assert "INSTALL " in p.stdout and "The checklist was saved in " in p.stdout                     # check only: its log is all it writes
    import shutil
    shutil.rmtree(os.path.join(ROOT, "install_logs"), ignore_errors=True)                           # (not left in the tool's folder by its own checks)
    # the real folder: its own check passes for the files as delivered (the step the installer runs on every computer)
    ctx = IS.Ctx(ROOT, "remote", runner=World())
    state, detail = IS.Files().check(ctx)
    assert state in ("pass", "warn") and "files verified" in detail, detail              # (warn: test_limits.json edited on this PC)


def test_installer_window_against_tk_stand_in():
    p = subprocess.run([sys.executable, os.path.join(HERE, "test_install_gui_run.py")], capture_output=True, text=True, timeout=120)
    assert p.returncode == 0, p.stdout + p.stderr
    assert "all checks passed" in p.stdout


def test_thor_setup_alone_for_a_new_thor(tmp_path):
    """0.1.30: the tool tests many Thors, and a Thor can arrive long after the tool was installed. The Thor setup is the Thor's
    half of the installer on its own: only the Thor's steps, nothing of this computer's installation touched."""
    root, home = make_root(tmp_path)
    w = World(authorized=False, stress_ng=False, gpu_burn=False, cuda=False, fan_helper=0)
    ctx = IS.Ctx(root, "remote", "10.42.0.55", "apptronik", runner=w, ask=answers(w), home=home, python="/usr/bin/python3")
    inst = IS.Installer(ctx, scope="thor")
    assert [s.key for s in inst.steps] == ["nic", "thor_net", "ssh_client", "ssh_login", "thor_os", "tegrastats", "stress_ng", "gpu_burn", "fan_helper", "settings"]
    assert all(s.group == "thor" for s in inst.steps[:-1])
    assert inst.run() is True and inst.verdict() == "THOR SETUP SUCCEEDED" and inst.summary() == "10 of 10 steps done", inst.report()
    assert [c[1] for c in w.calls if c[0] == "interactive"] == [
        "ssh-copy-id -o StrictHostKeyChecking=accept-new apptronik@10.42.0.55", "ssh -t apptronik@10.42.0.55 'bash /tmp/thor_stress_setup.sh'",
        "ssh -t apptronik@10.42.0.55 'bash /tmp/thor_gpu_setup.sh'", "ssh -t apptronik@10.42.0.55 'bash /tmp/thor_fan_setup.sh'"]
    # nothing of this computer's own installation: no venv, no packages, no icon
    assert not [c for c in w.calls if "venv" in " ".join(map(str, c)) or "pip" in c] and not os.path.exists(os.path.join(home, "Desktop", IS.DESKTOP_ID))
    assert "- Thor setup" in inst.report() and "THOR SETUP SUCCEEDED" in inst.report()
    log = inst.save_log()
    assert os.path.basename(log).startswith("thor_setup_") and os.path.dirname(log) == os.path.join(root, "install_logs")
    # the next Thor, already set up: only checked, nothing asked
    w.asked.clear(); n = len([c for c in w.calls if c[0] == "interactive"])
    inst = IS.Installer(ctx, scope="thor")
    assert inst.run() and w.asked == [] and len([c for c in w.calls if c[0] == "interactive"]) == n
    # the other half alone: this computer; the Thor is not contacted at all
    w3 = World()
    ctx3 = IS.Ctx(root, "remote", "10.42.0.55", "apptronik", runner=w3, ask=answers(w3), home=home, python="/usr/bin/python3")
    inst3 = IS.Installer(ctx3, scope="pc")
    assert [s.key for s in inst3.steps] == ["python", "tk", "venvmod", "files", "internet", "venv", "packages", "selftest", "settings", "icon"]
    assert inst3.run() is True and inst3.verdict() == "INSTALL SUCCEEDED" and not [c for c in w3.calls if c[:1] in (("ssh",), ("ping",), ("scp",))]
    # every step is in one of the two halves, and a first installation is both
    assert {s.group for s in IS.ALL_STEPS} == {"pc", "thor"} and len(IS.Installer(ctx, scope="all").steps) == 21
    # the console form of the Thor setup
    out = []
    assert IS.console_main(root, "remote", "10.42.0.55", "apptronik", runner=w, out=out.append, ask=answers(w), scope="thor") == 0
    assert "Thor setup" in out[0] and "THOR SETUP SUCCEEDED" in "\n".join(out)


def test_another_thor_at_the_same_address(tmp_path):
    """Thors are swapped on one cable and one address: ssh remembers the last Thor and refuses the next. The setup says so and,
    after a yes, forgets the old Thor's ssh identity; then the new Thor gets this computer's key like any other."""
    w = World(hostkey_changed=True, authorized=False)
    inst, w, ctx = install(tmp_path, w)
    assert inst.succeeded(), inst.report()
    assert ("ssh-keygen", "-R", "10.42.0.55") in w.calls
    assert any("different Thor" in a[0] for a in w.asked), w.asked
    assert [c[1] for c in w.calls if c[0] == "interactive"] == ["ssh-copy-id -o StrictHostKeyChecking=accept-new apptronik@10.42.0.55"]
    w = World(hostkey_changed=True)                                           # declined: nothing is forgotten, and the row says what it is
    inst, w, ctx = install(tmp_path / "b", w, default="no")
    assert not inst.succeeded() and ("ssh-keygen", "-R", "10.42.0.55") not in w.calls
    assert "different Thor" in inst.state["ssh_login"][1]


def test_the_thor_s_setup_scripts():
    """thor_setup holds everything that is installed ON a Thor, each as a script that can also be run by hand there:
    the fan helper and its setup, stress-ng, CUDA and gpu-burn. Each has a --check that changes nothing."""
    d = os.path.join(ROOT, "thor_setup")
    assert sorted(os.listdir(d)) == ["thor_fan", "thor_fan_setup.sh", "thor_gpu_setup.sh", "thor_stress_setup.sh"]
    for name in ("thor_fan_setup.sh", "thor_gpu_setup.sh", "thor_stress_setup.sh"):
        text = open(os.path.join(d, name)).read()
        assert subprocess.run(["bash", "-n", os.path.join(d, name)]).returncode == 0 and "--check" in text, name
    gpu = open(os.path.join(d, "thor_gpu_setup.sh")).read()
    assert "nvidia-cuda-dev" in gpu and "https://github.com/wilicc/gpu-burn" in gpu and "CUctxCreateParams" in gpu
    fan = open(os.path.join(d, "thor_fan_setup.sh")).read()
    assert "NOPASSWD" in fan and "visudo -cf" in fan and "/usr/local/sbin/thor_fan" in fan


def test_gpu_setup_script_builds_against_a_stand_in(tmp_path):
    """thor_gpu_setup.sh, run here against a stand-in compiler, apt and source tree: it finds the compute level the Thor needs and
    makes the one change CUDA 13 needs in gpu-burn's source, once; run again, it only checks."""
    home, bindir = tmp_path / "home", tmp_path / "bin"
    (home / "gpu-burn" / ".git").mkdir(parents=True); bindir.mkdir()
    src = home / "gpu-burn" / "gpu_burn-drv.cpp"
    src.write_text("#include <cuda.h>\ntemplate <class T> class GPU_Test {\n  public:\n    GPU_Test(int dev) {\n"
                   "        checkError(cuCtxCreate(&d_ctx, 0, d_dev));\n    }\n};\n")
    tools = {"sudo": 'echo "sudo $*"; exit 0', "git": "exit 0", "nvcc": 'echo "Cuda compilation tools, release 13.0, V13.0.48"',
             "apt-get": '[ "$1" = "-s" ] && [ -e "$HOME/orphaned" ] && echo "Remv cuda-nvcc-13-2 [13.2.51-1]"; exit 0',
             "make": ('case "$*" in *clean*) rm -f gpu_burn compare.ptx compare.fatbin; exit 0;; esac\n'
                      'case "$*" in *COMPUTE=110*) ;; *) echo "nvcc fatal: compute level not defined"; exit 1;; esac\n'
                      'if grep -q "cuCtxCreate(&d_ctx, 0, " gpu_burn-drv.cpp; then echo "error: too few arguments to function cuCtxCreate"; exit 1; fi\n'
                      "touch compare.fatbin; printf '#!/bin/sh\\n' > gpu_burn; chmod +x gpu_burn; echo built")}        # (the current gpu-burn: compare.fatbin; the older one, below: compare.ptx)
    for name, body in tools.items():
        p = bindir / name
        p.write_text("#!/bin/sh\n" + body + "\n"); p.chmod(0o755)
    env = dict(os.environ, HOME=str(home), PATH="%s:%s" % (bindir, os.environ["PATH"]))
    script = os.path.join(ROOT, "thor_setup", "thor_gpu_setup.sh")
    p = subprocess.run(["bash", script, "--check"], capture_output=True, text=True, env=env)
    assert p.returncode != 0 and "gpu_burn=missing" in p.stdout and "nvcc=%s" % (bindir / "nvcc") in p.stdout and not (home / "gpu-burn" / "gpu_burn").exists()
    p = subprocess.run(["bash", script], capture_output=True, text=True, env=env, timeout=60)
    assert p.returncode == 0 and "gpu-burn is built" in p.stdout and "make COMPUTE=110" in p.stdout and "CUDA 13" in p.stdout, p.stdout + p.stderr
    assert "nvidia-cuda-dev" not in p.stdout                              # CUDA is there and held: nothing of CUDA is installed or touched
    text = src.read_text()
    assert "static CUctxCreateParams thor_ctx_params = {0};" in text and "cuCtxCreate(&d_ctx, &thor_ctx_params, 0, d_dev)" in text
    assert (home / "gpu-burn" / "gpu_burn-drv.cpp.orig").read_text().count("cuCtxCreate(&d_ctx, 0, d_dev)") == 1
    p = subprocess.run(["bash", script], capture_output=True, text=True, env=env)
    assert p.returncode == 0 and "already built" in p.stdout and "make" not in p.stdout
    assert subprocess.run(["bash", script, "--check"], capture_output=True, text=True, env=env).returncode == 0


def test_gpu_setup_puts_cuda_s_holding_package_back(tmp_path):
    """0.1.36: CUDA comes with the Thor's system. If its packages have lost the package that holds them (0.1.34's uninstall option
    removed it), apt would delete CUDA at the next autoremove; the setup sees that and puts the small holding package back."""
    home, bindir = tmp_path / "home", tmp_path / "bin"
    (home / "gpu-burn" / ".git").mkdir(parents=True); bindir.mkdir()
    (home / "gpu-burn" / "gpu_burn-drv.cpp").write_text("x\n"); (home / "orphaned").write_text("")
    tools = {"sudo": 'echo "sudo $*"; exit 0', "git": "exit 0", "nvcc": 'echo "release 13.0"',
             "apt-get": '[ "$1" = "-s" ] && [ -e "$HOME/orphaned" ] && echo "Remv cuda-nvcc-13-2 [13.2.51-1]"; exit 0',
             "make": "case \"$*\" in *clean*) exit 0;; esac; touch compare.ptx; printf '#!/bin/sh\\n' > gpu_burn; chmod +x gpu_burn"}
    for name, body in tools.items():
        p = bindir / name
        p.write_text("#!/bin/sh\n" + body + "\n"); p.chmod(0o755)
    env = dict(os.environ, HOME=str(home), PATH="%s:%s" % (bindir, os.environ["PATH"]))
    p = subprocess.run(["bash", os.path.join(ROOT, "thor_setup", "thor_gpu_setup.sh")], capture_output=True, text=True, env=env, timeout=60)
    assert p.returncode == 0 and "putting the package nvidia-cuda-dev back so apt keeps them" in p.stdout, p.stdout + p.stderr
    assert "sudo apt-get install -y nvidia-cuda-dev" in p.stdout and "gpu-burn is built" in p.stdout


def test_the_checks_never_write_into_the_real_home(tmp_path, monkeypatch):
    """0.1.37: on AL-0427 a run of these checks had rewritten the real desktop icon to start the tool from a temporary pytest folder:
    an installer built without a home folder used the real one. A stand-in world now brings its own home, and that is where an
    installer run against it puts the icon and the ssh folder."""
    real = tmp_path / "real_home"
    (real / "Desktop").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(real))
    root, home = make_root(tmp_path)
    w, out = World(), []
    assert w.home and os.path.isdir(w.home) and not w.home.startswith(str(real))
    assert IS.console_main(root, "remote", "10.42.0.55", "apptronik", runner=w, out=out.append, ask=answers(w)) == 0       # no home given
    assert os.listdir(real / "Desktop") == [] and sorted(os.listdir(real)) == ["Desktop"]                                  # the real home: untouched
    assert os.path.exists(os.path.join(w.home, ".local", "share", "applications", IS.DESKTOP_ID))                          # the stand-in's: the icon
    assert IS.Ctx(root, runner=w).home == w.home and IS.Ctx(root, runner=w, home=home).home == home
    assert IS.Ctx(root, runner=IS.Runner()).home == str(real)                                                              # a real run uses the real home


def launcher():
    """install/run_thor_install.py, loaded as a module (it is a launcher, not part of a package)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("thor_launcher", os.path.join(ROOT, "install", "run_thor_install.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_the_tool_is_installed_in_a_folder_of_its_version(tmp_path):
    """0.1.38: by default the installer copies the tool into ~/thor_perf_test_v<version> and installs it there; the folder it was
    started from is left as it is. --here installs where the files are; --dest names the folder. A check, the Thor setup and a safe
    test copy never copy anything."""
    L = launcher()
    root, home = make_root(tmp_path, {"src/__init__.py": '__version__ = "9.8.7"\n', "install/run_thor_install.py": "# launcher\n", "requirements.txt": "pillow\n"})
    want = os.path.join(home, "thor_perf_test_v9.8.7")
    assert L.tool_version(root) == "9.8.7" and L.default_dest(root, home) == want and L.tool_version(ROOT) == IS.__version__
    assert L.plan([], root, home) == (want, []) and L.plan(["--no-gui", "--pc-only"], root, home) == (want, ["--no-gui", "--pc-only"])
    assert L.plan(["--here", "--no-gui"], root, home) == (root, ["--no-gui"])
    assert L.plan(["--dest", str(tmp_path / "x"), "--mode", "remote"], root, home) == (str(tmp_path / "x"), ["--mode", "remote"])
    assert L.plan(["--dest=%s" % (tmp_path / "y")], root, home) == (str(tmp_path / "y"), [])
    for stay in (["--check"], ["--thor-setup"], ["--check", "--dest", str(tmp_path / "x")], ["--help"], ["-h"]):
        assert L.plan(stay, root, home)[0] == root, stay
    # the copy: every file of the list and the list, with their permissions; the source is left alone
    os.chmod(os.path.join(root, "thor_setup", "thor_fan"), 0o755)
    open(os.path.join(root, "thor_monitor_settings.json"), "w").write('{"thor_ip": "10.42.0.77"}')
    os.makedirs(os.path.join(root, "perf_data")); open(os.path.join(root, "perf_data", "run.csv"), "w").write("data")
    os.makedirs(os.path.join(root, "venv")); open(os.path.join(root, "venv", "pyvenv.cfg"), "w").write("x")
    before = sorted(os.path.join(d, f) for d, _, fs in os.walk(root) for f in fs)
    n = L.copy_tool(root, want)
    names = [l.split(None, 1)[1].strip() for l in open(os.path.join(root, "sha256sums"))]
    assert n == len(names) + 1 == 12 and all(os.path.isfile(os.path.join(want, x)) for x in names + ["sha256sums"])
    assert os.access(os.path.join(want, "thor_setup", "thor_fan"), os.X_OK)
    assert L.plan([], want, home) == (want, [])                                 # started from the installed folder itself: in place
    assert not os.path.exists(os.path.join(want, "perf_data")) and not os.path.exists(os.path.join(want, "venv"))          # recordings and the venv are not carried over
    assert json.load(open(os.path.join(want, "thor_monitor_settings.json")))["thor_ip"] == "10.42.0.77"                 # the Thor's address goes along
    assert sorted(os.path.join(d, f) for d, _, fs in os.walk(root) for f in fs) == before
    ctx = IS.Ctx(want, "remote", runner=World(), home=home)
    assert IS.Files().check(ctx) == ("pass", "11 files verified, version %s" % IS.__version__)                                           # the copy is whole
    # installing the same version again: limits edited there and the settings there are kept
    open(os.path.join(want, "test_limits.json"), "w").write('{"tj_pass_max_c": 75}\n')
    open(os.path.join(want, "thor_monitor_settings.json"), "w").write('{"thor_ip": "10.42.0.99"}')
    assert L.copy_tool(root, want) == 11
    assert "75" in open(os.path.join(want, "test_limits.json")).read() and "10.42.0.99" in open(os.path.join(want, "thor_monitor_settings.json")).read()
    # a safe test copy stays where it is
    open(os.path.join(root, "SAFE_TEST_COPY"), "w").write("")
    assert L.plan([], root, home) == (root, [])
    text = open(os.path.join(ROOT, "install", "run_thor_install.py")).read()
    assert "~/thor_perf_test_v<version>" in text and '"--here"] + args' in text


def test_requirements_are_loaded_into_the_venv(tmp_path):
    """0.1.38: everything the tool needs is named in requirements.txt and loaded into its venv with pip, also when this computer
    already has Pillow of its own. That it was done is kept in the venv, so it is done once, and again when the file changes."""
    real = open(os.path.join(ROOT, "requirements.txt")).read()
    assert "pillow" in real and "pytest" in real
    root, home = make_root(tmp_path, {"requirements.txt": real})
    w = World()                                                                 # a venv and this computer's own Pillow are there already
    ctx = IS.Ctx(root, "remote", "10.42.0.55", "apptronik", runner=w, ask=answers(w), home=home, python="/usr/bin/python3")
    inst = IS.Installer(ctx)
    assert inst.run() and inst.succeeded(), inst.report()
    pip = [c for c in w.calls if c[1:4] == ("-m", "pip", "install")]
    assert pip == [(ctx.venv_python, "-m", "pip", "install", "--disable-pip-version-check", "-r", ctx.path("requirements.txt"))]
    assert "requirements.txt is loaded into the venv" in inst.state["packages"][1] and w.asked == []
    assert open(ctx.path("venv", "requirements.loaded")).read().split()[1] == "pip"
    inst = IS.Installer(ctx); inst.run()                                        # again: checked only
    assert inst.succeeded() and len([c for c in w.calls if c[1:4] == ("-m", "pip", "install")]) == 1
    open(ctx.path("requirements.txt"), "a").write("numpy\n")                    # the list changed: loaded again
    st, detail = IS.Packages().check(ctx)
    assert st == "fail" and "requirements.txt is not loaded into the venv yet" in detail
    # check only, on an installation made before 0.1.38: said, nothing loaded
    root2, home2 = make_root(tmp_path / "b", {"requirements.txt": real})
    w2 = World()
    ctx2 = IS.Ctx(root2, "remote", "10.42.0.55", "apptronik", runner=w2, ask=answers(w2), home=home2, python="/usr/bin/python3", check_only=True)
    inst2 = IS.Installer(ctx2); inst2.run()
    assert inst2.state["packages"][0] == "fail" and not [c for c in w2.calls if c[1:4] == ("-m", "pip", "install")]
    # no Internet, but this computer has Tk and Pillow: the tool is installed with those, and the row says so
    root3, home3 = make_root(tmp_path / "c", {"requirements.txt": real})
    w3 = World(online=False)
    ctx3 = IS.Ctx(root3, "remote", "10.42.0.55", "apptronik", runner=w3, ask=answers(w3), home=home3, python="/usr/bin/python3")
    inst3 = IS.Installer(ctx3); inst3.run()
    assert inst3.succeeded() and "from this computer's own packages" in inst3.state["packages"][1] and not [c for c in w3.calls if c[0] == "interactive"]
    assert "pip install -r requirements.txt" in inst3.how(inst3.by_key("packages"))


def test_ubuntu_under_windows_does_not_change_the_ethernet(tmp_path):
    """0.1.39: in WSL the network interfaces belong to Windows. The installer does not offer to change them (there is no
    NetworkManager to do it), and says how it is done in Windows."""
    w = World(ifs={"eth0": ("172.24.16.5", 20, True)}, thor_ip="192.168.137.50", thor_on=False)
    w.wsl = True
    inst, w, ctx = install(tmp_path, w, script={"CHECK THE ETHERNET CONNECTION": "enter", "Enter the Thor's Ethernet address": "192.168.137.50"})
    side = next(o for q, o in w.asked if "Which side shall change" in q)
    assert ctx.wsl and side == ["thor", "no"] and "Settings, Network & internet" in inst.how(inst.by_key("thor_net"))
    assert not [c for c in w.calls if c[:1] == ("nmcli",) and "add" in c]
    assert IS.Runner().wsl is False and IS.Ctx(ROOT, runner=World()).wsl is False          # (this computer is not one)


def version_folder(home, ver, recordings=(), settings=None):
    """A version of the tool installed in the stand-in home, as the installer leaves one."""
    p = os.path.join(home, "thor_perf_test_v%s" % ver)
    os.makedirs(os.path.join(p, "src")); os.makedirs(os.path.join(p, "venv"))
    open(os.path.join(p, "src", "__init__.py"), "w").write('__version__ = "%s"\n' % ver)
    open(os.path.join(p, "run_thor_monitor.py"), "w").write("print('tool')\n")
    for rel in recordings:
        os.makedirs(os.path.dirname(os.path.join(p, rel)), exist_ok=True)
        open(os.path.join(p, rel), "w").write("data of %s\n" % ver)
    if settings:
        open(os.path.join(p, "thor_monitor_settings.json"), "w").write(json.dumps(settings))
    return p


def test_earlier_recordings_are_offered_for_copying(tmp_path, monkeypatch):
    """0.1.41: after a successful install the recordings, test results and status logs of the other versions, and of the folder the
    installer was started from, are always offered for copying into the new version. Copied, never moved or overwritten."""
    root, home = make_root(tmp_path)
    old = version_folder(home, "0.1.9", ["perf_data/run_a.csv", "test_results/report_a.txt", "status_logs/log_a.txt"])
    src = str(tmp_path / "repos" / "thor_perf_test")                       # the folder the files were copied from (no version in its name)
    os.makedirs(os.path.join(src, "perf_data", "sub"))
    open(os.path.join(src, "perf_data", "run_a.csv"), "w").write("another run of the same name\n")
    open(os.path.join(src, "perf_data", "sub", "run_s.csv"), "w").write("s\n")
    monkeypatch.setenv("THOR_INSTALL_SOURCE", src)
    w = World()
    ctx = IS.Ctx(root, "remote", "10.42.0.55", "apptronik", runner=w, ask=answers(w, {"Copy them into this version's folders": "copy"}), home=home, python="/usr/bin/python3")
    assert ctx.source == src
    inst = IS.Installer(ctx); inst.run()
    q = next(q for q, _ in w.asked if "Copy them into this version's folders" in q)
    assert src in q and "the folder this version was installed from" in q and "2 file(s)" in q and "3 file(s)" in q
    assert open(ctx.path("perf_data", "run_a.csv")).read() == "data of 0.1.9\n" and os.path.exists(ctx.path("test_results", "report_a.txt")) and os.path.exists(ctx.path("status_logs", "log_a.txt"))
    assert open(ctx.path("perf_data", "run_a_from_thor_perf_test.csv")).read() == "another run of the same name\n"        # same name, other contents: kept beside it
    assert os.path.exists(ctx.path("perf_data", "sub", "run_s.csv"))
    assert all(os.path.exists(os.path.join(old, r)) for r in ("perf_data/run_a.csv", "test_results/report_a.txt", "status_logs/log_a.txt"))   # the originals stay
    assert open(os.path.join(src, "perf_data", "run_a.csv")).read() == "another run of the same name\n"
    note = "\n".join(inst.notes)
    assert "3 file(s) copied from %s" % old in note and "2 file(s) copied from %s" % src in note and "copied into" in inst.report()
    # again: nothing is copied twice
    assert IS.copy_recordings(old, ctx.root) == (0, 3) and IS.copy_recordings(src, ctx.root) == (0, 2)
    assert sorted(os.listdir(ctx.path("perf_data"))) == ["run_a.csv", "run_a_from_thor_perf_test.csv", "sub"]
    # copied first, then removed: the copies are no clash, the old folder goes and nothing is lost
    w = World()
    ctx = IS.Ctx(root, "remote", "10.42.0.55", "apptronik", runner=w, ask=answers(w, {"Copy them into": "copy", "Older versions are still installed": "remove"}), home=home, python="/usr/bin/python3")
    inst = IS.Installer(ctx); inst.run()
    assert not os.path.exists(old) and os.path.exists(os.path.join(src, "perf_data", "run_a.csv")) and open(ctx.path("perf_data", "run_a.csv")).read() == "data of 0.1.9\n"
    # a failed install asks nothing
    w = World(selftest="No module named src.gui_thor_monitor")
    version_folder(home, "0.1.8", ["perf_data/run_z.csv"])
    ctx = IS.Ctx(root, "remote", "10.42.0.55", "apptronik", runner=w, ask=answers(w, default="no"), home=home, python="/usr/bin/python3")
    inst = IS.Installer(ctx); inst.run()
    assert not inst.succeeded() and not any("Copy them into" in q for q, _ in w.asked) and not os.path.exists(ctx.path("perf_data", "run_z.csv"))


def test_versions_are_installed_side_by_side(tmp_path):
    """0.1.40: a new version is installed beside the ones in use and nothing of them is touched meanwhile. Only after the new one
    is installed and loads are the older ones offered for removal; what they recorded is moved into the new version's folder first."""
    root, home = make_root(tmp_path)
    old1 = version_folder(home, "0.1.9", ["perf_data/run_a.csv", "test_results/report_a.txt"])
    old2 = version_folder(home, "0.1.10", ["status_logs/log_b.txt"])
    newer = version_folder(home, "99.0.0")
    os.makedirs(os.path.join(home, "thor_perf_test_vnotes")); open(os.path.join(home, "thor_perf_test_vnotes", "todo.txt"), "w").write("mine")    # not the tool
    vs = IS.installed_versions(home)
    assert [v["version"] for v in vs] == ["99.0.0", "0.1.10", "0.1.9"] and [v["recordings"] for v in vs] == [0, 1, 2]       # 0.1.10 is newer than 0.1.9
    assert IS.version_key("0.1.10") > IS.version_key("0.1.9") and all(v["running"] == [] for v in vs)
    # kept: the default answer. Nothing is touched, and the end says what is installed
    w = World()
    ctx = IS.Ctx(root, "remote", "10.42.0.55", "apptronik", runner=w, ask=answers(w), home=home, python="/usr/bin/python3")
    inst = IS.Installer(ctx); inst.run()
    asked = next(q for q, _ in w.asked if "Older versions are still installed beside it" in q)
    assert inst.succeeded() and "0.1.10" in asked and "0.1.9" in asked and "99.0.0" not in asked and "2 recorded file(s)" in asked
    assert "nothing recorded is deleted" in asked and os.path.exists(old1) and os.path.exists(old2)
    assert any("Older versions kept beside this one" in n for n in inst.notes) and "Older versions kept" in inst.report()
    copy_q = next(q for q, _ in w.asked if "Copy them into this version's folders" in q)              # 0.1.41: always offered, before the removal
    assert "0.1.9   2 file(s)" in copy_q and "0.1.10   1 file(s)" in copy_q and "99.0.0" not in copy_q and "nothing is overwritten" in copy_q
    assert [q for q, _ in w.asked].index(copy_q) < [q for q, _ in w.asked].index(asked)
    assert any("Earlier recordings were not copied. They are still in:" in n for n in inst.notes) and not os.path.exists(ctx.path("perf_data"))
    # removed after a yes: the recordings come along, the newer version and the folder that is not the tool stay
    w = World()
    ctx = IS.Ctx(root, "remote", "10.42.0.55", "apptronik", runner=w, ask=answers(w, {"Older versions are still installed": "remove"}), home=home, python="/usr/bin/python3")
    inst = IS.Installer(ctx); inst.run()
    assert inst.succeeded() and not os.path.exists(old1) and not os.path.exists(old2) and os.path.exists(newer)
    assert open(ctx.path("perf_data", "run_a.csv")).read() == "data of 0.1.9\n" and os.path.exists(ctx.path("test_results", "report_a.txt")) and os.path.exists(ctx.path("status_logs", "log_b.txt"))
    assert os.path.exists(os.path.join(home, "thor_perf_test_vnotes", "todo.txt"))
    note = "\n".join(inst.notes)
    assert "removed, 2 recorded file(s) moved into" in note and "0.1.10     removed, 1 recorded file(s)" in note
    # a recording of the same name is already here: that old folder is kept, nothing is overwritten
    old3 = version_folder(home, "0.1.11", ["perf_data/run_a.csv", "perf_data/run_c.csv"])
    inst = IS.Installer(ctx); inst.run()
    assert os.path.exists(os.path.join(old3, "perf_data", "run_a.csv")) and os.path.exists(ctx.path("perf_data", "run_c.csv"))
    assert open(ctx.path("perf_data", "run_a.csv")).read() == "data of 0.1.9\n" and "kept: some of its recordings have the same names" in "\n".join(inst.notes)
    # a Monitor running from an older version: that version is left alone
    old4 = version_folder(home, "0.1.12")
    open(os.path.join(old4, "run_thor_monitor.py"), "w").write("import time\ntime.sleep(30)\n")
    proc = subprocess.Popen([sys.executable, "run_thor_monitor.py"], cwd=old4)
    try:
        import time
        for _ in range(50):
            if IS.monitors_running_in(old4):
                break
            time.sleep(0.1)
        assert IS.monitors_running_in(old4) == [proc.pid] and IS.monitors_running_in(old3) == []
        inst = IS.Installer(ctx); inst.run()
        assert os.path.exists(old4) and "kept: a Monitor is running from it" in "\n".join(inst.notes)
        assert "A MONITOR IS RUNNING FROM IT" in next(q for q, _ in w.asked[::-1] if "Older versions are still installed" in q)
    finally:
        proc.kill(); proc.wait()


def test_a_failed_installation_leaves_the_version_in_use_working(tmp_path):
    """The new version does not load (its self-test fails): the older versions are not offered for removal, nothing of them is
    touched, and the desktop icon keeps starting the version it started before."""
    root, home = make_root(tmp_path)
    old = version_folder(home, "0.1.9", ["perf_data/run_a.csv"])
    icon = os.path.join(home, "Desktop", IS.DESKTOP_ID)
    open(icon, "w").write("[Desktop Entry]\nExec=%s/venv/bin/python %s/run_thor_monitor.py\nPath=%s\n" % (old, old, old))
    w = World(selftest="No module named src.gui_thor_monitor")
    ctx = IS.Ctx(root, "remote", "10.42.0.55", "apptronik", runner=w, ask=answers(w, {"Older versions are still installed": "remove"}), home=home, python="/usr/bin/python3")
    inst = IS.Installer(ctx); inst.run()
    assert not inst.succeeded() and inst.state["selftest"][0] == "fail" and inst.state["icon"][0] == "skip"
    assert "Path=%s\n" % old in open(icon).read() and os.path.exists(os.path.join(old, "perf_data", "run_a.csv"))            # the icon and the old version: as they were
    assert not [q for q, _ in w.asked if "Older versions" in q]
    assert "did not succeed, so nothing else was touched" in inst.notes[0] and old in inst.notes[0]
    # check only: nothing about other versions is asked or done
    w = World()
    ctx = IS.Ctx(root, "remote", "10.42.0.55", "apptronik", runner=w, ask=answers(w, {"Older versions": "remove"}), home=home, python="/usr/bin/python3", check_only=True)
    inst = IS.Installer(ctx); inst.run()
    assert inst.notes == [] and os.path.exists(old)
    # the Thor setup alone never looks at versions
    w = World()
    ctx = IS.Ctx(root, "remote", "10.42.0.55", "apptronik", runner=w, ask=answers(w, {"Older versions": "remove"}), home=home, python="/usr/bin/python3")
    inst = IS.Installer(ctx, scope="thor"); inst.run()
    assert inst.succeeded() and inst.notes == [] and os.path.exists(old)
    # the settings of the newest installed version go along into a new one, when the folder the files come from has none
    L = launcher()
    version_folder(home, "0.1.10", settings={"thor_ip": "10.42.0.60"}); open(os.path.join(old, "thor_monitor_settings.json"), "w").write('{"thor_ip": "10.42.0.9"}')
    dest = os.path.join(home, "thor_perf_test_v0.2.0")
    os.remove(os.path.join(root, "thor_monitor_settings.json"))               # (the folder the files come from has none)
    L.copy_tool(root, dest)
    assert json.load(open(os.path.join(dest, "thor_monitor_settings.json")))["thor_ip"] == "10.42.0.60"
