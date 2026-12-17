"""A stand-in for everything the installer runs: this computer's network, the Thor behind ssh, apt, the venv. The installer's
steps are run against it (test_install.py, test_install_gui_run.py), so every branch can be tried with no Thor and no changes
to the computer the checks run on. The file holds no tests of its own; its name starts with test_ so it is kept in simulation/."""
import json
import os

THOR_LINE = ("12-04-2026 16:41:19 RAM 114763/125747MB (lfb 1x4MB) SWAP 1040/2048MB (cached 1039MB) CPU [100%@2601,100%@2601] EMC_FREQ 91%@4266 "
             "GR3D_FREQ @[1385,1385,1385] NVENC0_FREQ @314 VIC off APE 300 cpu@77.875C/78C tj@77.875C/78C soc012@73.812C/74.562C gpu@74.781C/74.781C "
             "soc345@73.968C/73.968C VDD_GPU 40573mW/39523mW/40573mW VDD_CPU_SOC_MSS 45713mW/45713mW/45713mW VIN_SYS_5V0 21302mW/21302mW/21302mW "
             "VIN 117566mW/73997mW/118948mW oc1_event_cnt 0")


class World:
    """The state of the two machines. The defaults are a PC and a Thor on which everything is already in place."""
    fast = True                                   # (the installer does not sleep between its tries)

    def __init__(self, **kw):
        self.python_tk = True
        self.venvmod = True
        self.online = True
        self.ssh_program = True
        self.ifs = {"enp3s0": ("192.168.1.20", 24, True), "enx00e04c": ("10.42.0.1", 24, False)}       # name -> (ip, prefix, default route)
        self.devices = [("enp3s0", "connected", "office"), ("enx00e04c", "connected", "thor-share"), ("enp129s0", "unavailable", "--")]
        self.thor_ip = "10.42.0.55"                # where the Thor really is
        self.thor_on = True
        self.thor_dhcp = True                      # its wired port takes an address by itself
        self.lease_ip = "10.42.0.87"               # the address a shared link gives it
        self.authorized = True                     # this computer's key is on the Thor
        self.have_key = True
        self.kernel, self.os_name, self.release = "6.8.12-1029-tegra", "Ubuntu 24.04.5 LTS", "# R39 (release), REVISION: 2.2, GCID: 1"
        self.tegrastats = THOR_LINE                # None: not installed
        self.nvidia_smi = True
        self.stress_ng = True
        self.gpu_burn = True
        self.cuda = True                           # the CUDA compiler (nvcc) is on the Thor
        self.hostkey_changed = False               # another Thor is at the address ssh remembers
        self.fan_helper = 3                        # 0: absent; -1: there, but sudo asks for a password
        self.venv = True
        self.pillow = True
        self.selftest = "ok 0.1.26 0 80.0"
        self.terminal = True                       # a place to answer a password prompt
        self.home = None                           # a home folder of its own (made below): a stand-in never writes into the real one
        self.system = "linux"                      # "mac" or "windows": the same two machines seen from that system
        self.icon_dir = None                       # Windows: the folder the Desktop shortcut starts the tool in
        self.calls, self.asked, self.opened = [], [], []
        self.__dict__.update(kw)
        if not self.home:
            import tempfile
            self.home = tempfile.mkdtemp(prefix="thor_standin_home_")

    # ---- the Runner the installer is given
    def which(self, name):
        if name == "ssh":
            return "/usr/bin/ssh" if self.ssh_program else None
        return "/usr/bin/" + name

    def internet(self):
        return self.online

    def can_ask_here(self):
        return self.terminal

    def open(self, target):
        self.opened.append(target)
        return True

    def alive(self, ip):
        if ip in [v[0] for v in self.ifs.values()]:
            return True
        import ipaddress
        reach = any(ipaddress.ip_address(ip) in ipaddress.ip_network("%s/%s" % (v[0], v[1]), strict=False) for v in self.ifs.values())
        return self.thor_on and ip == self.thor_ip and reach

    def interactive(self, command, why):
        from src.install_steps import StepError
        self.calls.append(("interactive", command))
        if not self.terminal:
            raise StepError("this needs a command you answer yourself. Open a terminal and run:\n    %s\nthen press Run again." % command)
        if "ssh-copy-id" in command or "authorized_keys" in command:
            self.authorized = True
        elif "python3-tk" in command:
            self.python_tk = True
        elif "python3-venv" in command:
            self.venvmod = True
        elif "openssh-client" in command:
            self.ssh_program = True
        elif "python3-pil" in command:
            self.pillow = True
        elif "thor_stress_setup.sh" in command:
            self.stress_ng = True
        elif "thor_gpu_setup.sh" in command:
            self.cuda = self.gpu_burn = True
        elif "thor_fan_setup.sh" in command:
            self.fan_helper = 3
        return 0

    def run(self, argv, timeout=20, input=None):
        self.calls.append(tuple(argv))
        a = list(argv)
        if a[:1] == ["ping"]:
            if self.system == "windows":           # its exit code says little: an answer is known by its TTL
                return 0, ("Reply from %s: bytes=32 time<1ms TTL=64\n" % a[-1]) if self.alive(a[-1]) else "Reply from 10.0.0.1: Destination host unreachable.\n", ""
            return (0 if self.alive(a[-1]) else 1), "", ""
        if a[:1] == ["ifconfig"]:
            text = "lo0: flags=8049<UP,LOOPBACK,RUNNING,MULTICAST> mtu 16384\n\tinet 127.0.0.1 netmask 0xff000000\n"
            for n, v in self.ifs.items():
                mask = (0xffffffff << (32 - v[1])) & 0xffffffff
                text += "%s: flags=8863<UP,BROADCAST,RUNNING> mtu 1500\n\tether aa:bb:cc:00:11:22\n\tinet %s netmask 0x%08x broadcast 0.0.0.255\n" % (n, v[0], mask)
            return 0, text + "utun0: flags=8051<UP> mtu 1380\n\tinet 10.9.9.9 --> 10.9.9.9 netmask 0xffffffff\n", ""
        if a[:2] == ["route", "-n"]:
            return 0, "".join("   route to: default\n  interface: %s\n" % n for n, v in self.ifs.items() if v[2]), ""
        if a[:1] == ["powershell"]:
            code = a[-1]
            if "Get-NetIPAddress" in code:
                rows = [{"InterfaceAlias": "Loopback Pseudo-Interface 1", "IPAddress": "127.0.0.1", "PrefixLength": 8}] + [
                    {"InterfaceAlias": n, "IPAddress": v[0], "PrefixLength": v[1]} for n, v in self.ifs.items()]
                return 0, json.dumps(rows) + "\nDEFAULT=" + "|".join(n for n, v in self.ifs.items() if v[2]) + "\n", ""
            if "CreateShortcut" in code:
                at = "AT=C:\\Users\\tester\\Desktop\\Thor Stress Test Monitor.lnk\n"
                if "$s.Save()" in code:
                    import re
                    self.icon_dir = re.search(r"WorkingDirectory = '([^']*)'", code).group(1)
                    return 0, at, ""
                return 0, ("DIR=%s\n%s" % (self.icon_dir, at)) if self.icon_dir else "", ""
            return 1, "", "unknown"
        if a[:4] == ["ip", "-j", "-4", "addr"]:
            return 0, json.dumps([{"ifname": "lo", "addr_info": [{"family": "inet", "local": "127.0.0.1", "prefixlen": 8}]}] + [
                {"ifname": n, "addr_info": [{"family": "inet", "local": v[0], "prefixlen": v[1]}]} for n, v in self.ifs.items()]), ""
        if a[:3] == ["ip", "-4", "route"]:
            return 0, "".join("default via 192.168.1.1 dev %s proto dhcp\n" % n for n, v in self.ifs.items() if v[2]), ""
        if a[:3] == ["ip", "-4", "neigh"]:
            return 0, ("%s lladdr 48:b0:2d:00:00:01 REACHABLE\n" % self.thor_ip) if self.alive(self.thor_ip) and a[-1] in self.ifs else "", ""
        if a[:1] == ["nmcli"]:
            return self._nmcli(a)
        if a[:1] == ["ssh"]:
            target, cmd = a[-2], a[-1]
            ip = target.rpartition("@")[2]
            if not self.alive(ip) or ip != self.thor_ip:
                return 255, "", "ssh: connect to host %s port 22: No route to host" % ip
            if self.hostkey_changed:
                return 255, "", ("@@@@@@@@@@@@@@@@@@@@@@@@@@@\n@    WARNING: REMOTE HOST IDENTIFICATION HAS CHANGED!     @\n"
                                 "Offending ECDSA key in /home/x/.ssh/known_hosts:7\nHost key verification failed.")
            if not self.authorized:
                return 255, "", "%s: Permission denied (publickey,password)." % target
            return self._thor(cmd)
        if a[:2] == ["ssh-keygen", "-R"]:
            self.hostkey_changed = False
            return 0, "", "# Host %s found: line 7\n" % a[2]
        if a[:1] == ["ssh-keygen"]:
            path = a[a.index("-f") + 1]
            os.makedirs(os.path.dirname(path), exist_ok=True)
            open(path, "w").write("key"); open(path + ".pub", "w").write("ssh-ed25519 AAAA test")
            self.have_key = True
            return 0, "", ""
        if a[:1] == ["scp"]:
            return (0, "", "") if self.authorized and self.alive(self.thor_ip) else (1, "", "scp: Connection closed")
        if a[:1] in (["gio"], ["update-desktop-database"]):
            return 0, "", ""
        if a[:2] == ["bash", "-c"]:
            if "run_thor" in a[2] or "src.gui_thor_monitor" in a[2]:
                return (0, self.selftest + "\n", "") if self.venv and self.pillow and self.selftest.startswith("ok") else (1, "", "Traceback\nImportError: " + self.selftest)
            return self._thor(a[2])                                           # local mode: the Thor's commands run here
        if len(a) >= 3 and a[1] == "-c":
            code, venv = a[2], os.sep + "venv" + os.sep in a[0]
            if venv and not self.venv:
                return 127, "", "%s: not found" % a[0]
            if "src.gui_thor_monitor" in code:                               # the self-test where there is no bash (macOS, Windows)
                return (0, self.selftest + "\n", "") if self.venv and self.pillow and self.selftest.startswith("ok") else (1, "", "Traceback\nImportError: " + self.selftest)
            if "ensurepip" in code:
                return (0, "", "") if self.venvmod else (1, "", "ModuleNotFoundError: No module named 'ensurepip'")
            if "PIL" in code:
                return (0, "11.3.0\n", "") if self.pillow else (1, "", "Traceback\nModuleNotFoundError: No module named 'PIL'")
            if "tkinter" in code:
                return (0, "8.6\n", "") if self.python_tk else (1, "", "ModuleNotFoundError: No module named 'tkinter'")
            if "sys.prefix" in code:
                return 0, "/x/venv\n", ""
        if len(a) >= 3 and a[1:3] == ["-m", "venv"]:
            self.venv = True
            return 0, "", ""
        if len(a) >= 4 and a[1:4] == ["-m", "pip", "install"]:
            if self.online:
                self.pillow = True
                return 0, "", ""
            return 1, "", "ERROR: Could not find a version that satisfies the requirement pillow"
        return 127, "", "%s: not found" % a[0]

    def _nmcli(self, a):
        if "device" in a and "status" in a:
            return 0, "".join("%s:ethernet:%s:%s\n" % d for d in self.devices) + "wlp2s0:wifi:connected:home\nlo:loopback:connected (externally):lo\n", ""
        if a[1:3] == ["connection", "add"]:
            dev, name = a[a.index("ifname") + 1], a[a.index("con-name") + 1]
            self.pending = (name, dev, a)
            return 0, "Connection '%s' successfully added.\n" % name, ""
        if a[1:3] == ["connection", "up"]:
            name, dev, args = self.pending
            if "shared" in args:
                self.ifs[dev] = ("10.42.0.1", 24, False)
                if self.thor_dhcp and self.thor_on:
                    self.thor_ip = self.lease_ip
            else:
                ip, _, prefix = args[args.index("ipv4.addresses") + 1].partition("/")
                self.ifs[dev] = (ip, int(prefix), False)
            return 0, "Connection successfully activated\n", ""
        return 0, "", ""                                                      # delete

    def _thor(self, cmd):
        if "uname -r" in cmd:
            return 0, "kernel=%s\nrelease=%s\nos=%s\nmodel=NVIDIA Jetson AGX Thor Developer Kit\n" % (self.kernel, self.release, self.os_name), ""
        if "tegrastats" in cmd:
            if self.tegrastats is None:
                return 0, "MISSING\n", ""
            return 0, ("SMI\n" if self.nvidia_smi else "") + self.tegrastats + "\n", ""
        if "stress-ng --version" in cmd:
            return (0, "stress-ng, version 0.17.06\n", "") if self.stress_ng else (1, "", "")
        if "gpu-burn/gpu_burn" in cmd:
            return 0, ("BUILT\n" if self.gpu_burn else "") + ("/usr/local/cuda-13.0/bin/nvcc\n" if self.cuda else ""), ""
        if "thor_fan" in cmd:
            if self.fan_helper == 0:
                return 0, "ABSENT\n", ""
            if self.fan_helper < 0:
                return 1, "", "sudo: a password is required"
            return 0, "fan=auto pwm=77 rpm=1750%s\n" % ("" if self.fan_helper == 1 else " helper=%d" % self.fan_helper), ""
        if cmd.strip() == "echo ok":
            return 0, "ok\n", ""
        return 0, "", ""


def answers(world, script=None, default="yes"):
    """An ask() for the installer: script maps a piece of a question to the key to answer; anything else gets the default."""
    def ask(question, options):
        world.asked.append((question, [k for k, _ in options]))
        for piece, key in (script or {}).items():
            if piece in question:
                return key
        keys = [k for k, _ in options]
        if keys == ["__text__"]:                                   # a line of text is asked for: the address shown is kept
            return options[0][1] or "__text__"
        return default if default in keys else keys[-1]
    return ask


def make_root(tmp, files=None):
    """A folder that looks like the tool's: a few files, their sha256sums, the fan helper."""
    import hashlib
    root = os.path.join(str(tmp), "thor_perf_test")
    files = dict({"run_thor_monitor.py": "print('tool')\n", "test_limits.json": "{}\n", "thor_setup/thor_fan": "#!/bin/sh\n",
                  "thor_setup/thor_fan_setup.sh": "#!/bin/bash\n", "thor_setup/thor_stress_setup.sh": "#!/bin/bash\n", "thor_setup/thor_gpu_setup.sh": "#!/bin/bash\n",
                  "images/thor_monitor_logo.png": "png", "README.md": "# Thor Stress Test Monitor\n"}, **(files or {}))
    sums = []
    for name, text in sorted(files.items()):
        p = os.path.join(root, name)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, "w").write(text)
        sums.append("%s  %s" % (hashlib.sha256(text.encode()).hexdigest(), name))
    open(os.path.join(root, "sha256sums"), "w").write("\n".join(sums) + "\n")
    home = os.path.join(str(tmp), "home")
    os.makedirs(os.path.join(home, "Desktop"))
    return root, home
