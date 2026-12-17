"""The link to the Thor: the answers at connect, the simulated Thor, and the real ssh plumbing run against a stand-in ssh on this PC
(a script that runs the command here, with stand-in tegrastats / stress-ng / pkill), so no Thor is needed."""
import os
import stat
import subprocess
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from src import tegra as TG
from src import thorlink as TL


def test_parse_check():
    info = TL.parse_check("host=testthora25\nnproc=14\nstress_ng=1\nzone0=tj-thermal\ntrips=114500 80000 86000 91000 100000 \nmode=NV Power Mode: 120W\n")
    assert info == {"host": "testthora25", "nproc": 14, "stress_ng": True, "gpu_burn": False, "mode": "120W", "trip_c": 80.0, "tegrastats": False, "fan_helper": 0}
    info = TL.parse_check("host=x\nnproc=\ntrips=\nmode=\n")
    assert info["nproc"] is None and info["trip_c"] is None and not info["stress_ng"]


def test_what_a_thor_still_lacks():
    """0.1.30: the tool tests many Thors, so every connect also reports what this Thor has: tegrastats, stress-ng, gpu-burn and
    the fan helper's version. setup_gaps() turns that into what the Thor setup would still do; empty for a Thor that is ready."""
    assert "echo tegrastats=1" in TL.CMD_CHECK and "fan_helper=" in TL.CMD_CHECK and "sudo -n /usr/local/sbin/thor_fan status" in TL.CMD_CHECK
    ready = TL.parse_check("host=a\nnproc=14\nstress_ng=1\ngpu_burn=1\ntegrastats=1\nfan_helper=%dx\n" % TL.FAN_HELPER_VERSION)
    assert ready["tegrastats"] is True and ready["fan_helper"] == TL.FAN_HELPER_VERSION and TL.setup_gaps(ready) == []
    new = TL.parse_check("host=b\nnproc=14\ntegrastats=1\n")                       # Jetson Linux as flashed: nothing of the tool on it
    assert new["fan_helper"] == 0 and TL.setup_gaps(new) == ["stress-ng is not installed", "gpu-burn is not built", "the fan helper is not installed"]
    old = TL.parse_check("host=c\nstress_ng=1\ngpu_burn=1\ntegrastats=1\nfan_helper=2x\n")
    assert old["fan_helper"] == 2 and TL.setup_gaps(old) == ["the fan helper is an old one"]
    odd = TL.parse_check("host=d\nstress_ng=1\ngpu_burn=1\ntegrastats=1\nfan_helper=x\n")   # there, but it gave no version (or sudo asks for a password)
    assert odd["fan_helper"] == -1 and TL.setup_gaps(odd) == ["the fan helper is an old one"]
    assert TL.setup_gaps(TL.parse_check("host=e\nstress_ng=1\ngpu_burn=1\nfan_helper=3x\n")) == ["tegrastats is missing"]
    assert TL.setup_gaps(None) == ["no answer"]                                     # a new Thor does not even let this computer in yet


def test_reason():
    assert TL._reason(255, "Warning: Permanently added '10.42.0.55' (ED25519) to the list of known hosts.\nssh: connect to host 10.42.0.55 port 22: No route to host\n") \
        == "ssh: connect to host 10.42.0.55 port 22: No route to host"
    assert TL._reason(255, "") == "ssh could not reach the Thor" and TL._reason(3, "") == "exit code 3"


def _get(q, kind, timeout=8.0):
    end = time.time() + timeout
    seen = []
    while time.time() < end:
        try:
            m = q.get(timeout=0.2)
        except Exception:
            continue
        if m[0] == kind:
            return m
        seen.append(m[0])
    raise AssertionError("no %r message in %g s (saw %s)" % (kind, timeout, seen))


def test_simulated_thor_heats_and_cools():
    sim = TL.SimLink()
    idle = TG.parse_line(sim.step(1.0))
    assert 34 < idle["tj_c"] < 38 and idle["cpu_load_pct"] < 5 and idle["vin_w"] < 25
    sim.start_load("arm", 300)
    for _ in range(299):
        line = sim.step(1.0)
    hot = TG.parse_line(line)
    assert sim.loads_running() == {"arm"} and 52 < hot["tj_c"] < 57 and hot["cpu_load_pct"] > 95 and 40 < hot["vin_w"] < 50
    sim.step(1.0)                                                         # the 300 s are up
    assert sim.loads_running() == set() and sim.q.get_nowait()[:3] == ("load_end", "arm", 0)
    for _ in range(300):
        line = sim.step(1.0)
    assert TG.parse_line(line)["tj_c"] < 37
    sim.start_load("arm", 600); sim.start_load("gpu", 600)
    for _ in range(400):
        line = sim.step(1.0)
    both = TG.parse_line(line)
    assert "gpu_load_pct" not in both                                     # as the Thor: the load is on the "GPU util=" line
    both.update(TG.parse_gpu_util(sim.gpu_line()))
    assert both["gpu_load_pct"] > 95 and both["vin_w"] > 110 and both["tj_c"] > 70
    sim.stop_loads(); sim.step(1.0)
    assert sim.loads_running() == set() and {sim.q.get_nowait()[4], sim.q.get_nowait()[4]} == {True}
    fan_hot = TG.parse_fan(sim.fan_line())
    assert fan_hot["fan_rpm"] > 4500 and 80 < fan_hot["fan_pct"] <= 100                # the fan follows the temperature
    for _ in range(400):
        sim.step(1.0)
    sim.start_load("mem", 120)
    for _ in range(100):
        line = sim.step(1.0)
    m = TG.parse_line(line)
    assert sim.loads_running() == {"mem"} and m["ram_mb"] > 60000 and 38 < m["tj_c"] < 45 and TG.parse_gpu_util(sim.gpu_line()) == {"gpu_load_pct": 0.0}
    assert TG.parse_fan(sim.fan_line())["fan_rpm"] < fan_hot["fan_rpm"]
    b = TG.parse_board_temps(sim.temps_line())
    assert set(b) == {"nvme_c", "board_c", "board2_c"} and 30 < b["nvme_c"] < 60 and b["board2_c"] > b["board_c"]


def test_simulated_thor_thread():
    sim = TL.SimLink(speed=50)
    sim.check()
    assert _get(sim.q, "info")[1]["host"] == "simthor"
    sim.start_stats(1000)
    lines = [_get(sim.q, "line")[1] for _ in range(14)]
    assert sum(1 for l in lines if TG.parse_line(l)) >= 3 and sum(1 for l in lines if TG.parse_fan(l)) >= 3 and sim.stats_running
    assert sum(1 for l in lines if TG.parse_board_temps(l)) >= 3 and sum(1 for l in lines if TG.parse_gpu_util(l)) >= 3
    sim.stop_stats()
    assert _get(sim.q, "stats_end")[3] is True and not sim.stats_running

def test_a_load_at_a_duty_cycle_command():
    """0.1.45: the ARM and the GPU load below 100 %: the same load, started by the duty-cycle runner on the Thor."""
    assert TL.load_command("arm", 60) == TL.CMD_ARM % 60 and TL.load_command("arm", 60, 100) == TL.CMD_ARM % 60
    assert TL.load_command("mem", 60, 50) == TL.CMD_MEM % 60                    # the memory load is never run at a duty cycle
    assert [TL.clamp_duty(v) for v in (5, 10, 54.6, 100, 250, "x", None)] == [10, 10, 55, 100, 100, 100, 100]
    arm, gpu = TL.load_command("arm", 60, 50), TL.load_command("gpu", 90, 30)
    assert arm.endswith('thor_duty_cycle 50 100 stress-ng --cpu "$(nproc)" --cpu-method fft --timeout 60s')    # every core, FFT: unchanged
    assert gpu.endswith("thor_duty_cycle 30 100 ./gpu_burn -tc 90") and TL.DUTY_PERIOD_MS == 100
    assert "stress-ng is not installed" in arm and "gpu-burn is not built" in gpu and "python3 is not on the Thor" in arm
    assert 'exec python3 -c "$(echo ' in arm and "'" not in arm.split("exec python3")[1]                 # nothing ssh's quoting could break
    import base64
    assert base64.b64decode(arm.split("$(echo ")[1].split(" |")[0]).decode() == TL.DUTY_RUNNER
    # the stop: the runner first, then the loads by name, and a suspended load is woken so that it can end
    assert TL.CMD_STOP.startswith("pkill -f '[t]hor_duty_cycle'; pkill stress-ng; pkill -x gpu_burn; pkill -CONT stress-ng; pkill -CONT -x gpu_burn")


BURN = """import os, sys, time
out, secs = sys.argv[1], float(sys.argv[2])
kids = []
for i in range(2):
    pid = os.fork()
    if pid == 0:
        end = time.time() + secs
        while time.time() < end:
            sum(range(2000))
            t = os.times()
            open("%s.%d" % (out, os.getpid()), "w").write("%f" % (t.user + t.system))
        os._exit(0)
    kids.append(pid)
for k in kids:
    os.waitpid(k, 0)
"""


def _cpu_used(tmp_path):
    return [float(p.read_text() or 0) for p in tmp_path.glob("cpu.*")]


def test_the_duty_cycle_runner_suspends_and_resumes_the_load(tmp_path):
    """The runner itself, with a stand-in load of two busy processes: at 20 % they get about a fifth of the time, and a stop from
    outside ends them, also when it arrives while they are suspended."""
    burn = tmp_path / "burn.py"; burn.write_text(BURN)
    cmd = 'exec python3 -c "$(echo %s | base64 -d)" %s %%d 100 %s %s %s %%s' % (TL._DUTY_B64, TL.DUTY_MARK, sys.executable, burn, tmp_path / "cpu")
    t = time.time()
    assert subprocess.call(["bash", "-c", cmd % (20, 4)], timeout=30) == 0     # the load ran its time: the runner ends with its exit code
    wall = time.time() - t
    used = _cpu_used(tmp_path)
    assert len(used) == 2 and 3.5 < wall < 8 and all(0.03 * wall < u < 0.45 * wall for u in used), (wall, used)     # near 20 %, far from 100 %
    for f in tmp_path.glob("cpu.*"):
        f.unlink()
    p = subprocess.Popen(["bash", "-c", cmd % (10, 60)])
    end = time.time() + 10
    while len(list(tmp_path.glob("cpu.*"))) < 2 and time.time() < end:
        time.sleep(0.05)
    pids = [int(f.name.split(".")[1]) for f in tmp_path.glob("cpu.*")]
    assert len(pids) == 2
    time.sleep(0.6)
    p.terminate()                                                            # as the stop does (pkill -f '[t]hor_duty_cycle')
    assert p.wait(10) == 143
    end = time.time() + 5
    alive = lambda q: os.path.exists("/proc/%d" % q) and open("/proc/%d/stat" % q).read().rsplit(")", 1)[1].split()[0] != "Z"
    while any(alive(q) for q in pids) and time.time() < end:
        time.sleep(0.05)
    assert not any(alive(q) for q in pids)                                   # nothing is left behind, running or suspended


def test_simulated_thor_at_a_duty_cycle():
    sim = TL.SimLink()
    full = TL.SimLink()
    sim.start_load("arm", 600, 50); full.start_load("arm", 600)
    a = b = None
    for _ in range(300):
        a, b = TG.parse_line(sim.step(1.0)), TG.parse_line(full.step(1.0))
    assert 45 <= a["cpu_load_pct"] <= 51 and b["cpu_load_pct"] >= 96
    assert a["cpu_rail_w"] < 0.7 * b["cpu_rail_w"] and a["tj_c"] < b["tj_c"] - 5 and a["vin_w"] < b["vin_w"] - 8
    sim.stop_loads(); sim.step(1.0)
    sim.start_load("gpu", 600, 30); sim.step(1.0)
    assert TG.parse_gpu_util(sim.gpu_line())["gpu_load_pct"] <= 30 and TG.parse_gpu_util(sim.gpu_line())["gpu_load_pct"] >= 29
    sim.stop_loads(); sim.step(1.0)
    sim.start_load("mem", 600, 30)                                              # not a duty-cycle load: it runs whole
    assert sim._duty["mem"] == 1.0


FAKE_SSH = """#!/bin/sh
# stand-in ssh: the last argument is the command; it runs here, with the stand-in tools first on PATH
for a in "$@"; do last="$a"; done
[ -n "$FAKE_DOWN" ] && { echo "ssh: connect to host thor port 22: No route to host" >&2; exit 255; }
PATH="$FAKE_BIN:$PATH" HOME="$FAKE_HOME" exec sh -c "$last"
"""
FAKE_TOOLS = {
    "sudo": "#!/bin/sh\nexit 1\n",                                         # no passwordless sudo: the plain tegrastats runs
    "tegrastats": ("#!/bin/sh\nwhile true; do echo 'RAM 4411/125747MB CPU [3%@972,1%@972] GR3D_FREQ @[0,0,0] cpu@35.5C tj@36.25C gpu@36C "
                   "VDD_GPU 0mW/0mW VDD_CPU_SOC_MSS 5000mW/5000mW VIN 20000mW/20000mW'; sleep 0.1; done\n"),
    "stress-ng": "#!/bin/sh\necho $$ > \"$FAKE_HOME/stress.pid\"\necho \"$@\" >> \"$FAKE_HOME/stress.args\"\nexec sleep 30\n",
    "nproc": "#!/bin/sh\necho 14\n",
    "nvidia-smi": "#!/bin/sh\necho \"$@\" > \"$FAKE_HOME/smi.args\"\necho 93\n",
    "pkill": "#!/bin/sh\n[ -f \"$FAKE_HOME/stress.pid\" ] && kill $(cat \"$FAKE_HOME/stress.pid\") 2>/dev/null\necho pkill \"$@\" >> \"$FAKE_HOME/pkill.log\"\nexit 0\n",
}


def _fake_thor(tmp_path, monkeypatch):
    bindir, home = tmp_path / "bin", tmp_path / "home"
    bindir.mkdir(); home.mkdir()
    for name, body in dict(FAKE_TOOLS, ssh=FAKE_SSH).items():
        p = bindir / name
        p.write_text(body)
        p.chmod(p.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("FAKE_BIN", str(bindir)); monkeypatch.setenv("FAKE_HOME", str(home))
    monkeypatch.setattr(TL, "SSH", [str(bindir / "ssh")] + TL.SSH[1:])
    return home


def test_fan_by_hand_over_stand_in_ssh(tmp_path, monkeypatch):
    """Settings' fan: the helper on the Thor is run through sudo; a Thor without it, or whose sudo asks for a password, says so."""
    home = _fake_thor(tmp_path, monkeypatch)
    helper = tmp_path / "thor_fan"
    monkeypatch.setattr(TL, "CMD_FAN_SET", TL.CMD_FAN_SET.replace(TL.FAN_HELPER, str(helper)))
    link = TL.ThorLink("apptronik@thor")
    link.set_fan(80)
    m = _get(link.q, "fan_set")
    assert m[1] == 80 and m[2] is False and "not installed" in m[3], m
    helper.write_text("#!/bin/sh\necho ran \"$@\"\n"); helper.chmod(0o755)
    link.set_fan(80)                                                          # the stand-in sudo refuses: as one that wants a password
    m = _get(link.q, "fan_set")
    assert m[2] is False, m
    (tmp_path / "bin" / "sudo").write_text("#!/bin/sh\n[ \"$1\" = -n ] && shift\nexec \"$@\"\n")
    link.set_fan(80)
    assert _get(link.q, "fan_set")[1:] == (80, True, "ran 80")
    link.set_fan(None)
    assert _get(link.q, "fan_set")[1:] == (None, True, "ran auto")
    assert link.fan_auto_now() == (True, "ran auto")
    link.fan_status(); assert _get(link.q, "fan_state")[1:] == (True, "ran status")                          # the close: the answer is waited for, not queued
    (tmp_path / "bin" / "sudo").write_text("#!/bin/sh\necho 'sudo: a password is required' >&2\nexit 1\n")
    link.set_fan(55.4)
    m = _get(link.q, "fan_set")
    assert m[2] is False and "asks for a password" in m[3], m
    ok, why = link.fan_auto_now(); assert ok is False and "password" in why
    link.close()


def test_statistics_use_sudo_only_where_tegrastats_needs_no_password(tmp_path, monkeypatch):
    """0.1.17: with the fan helper's sudo rule on the Thor, "sudo -n -l tegrastats" succeeded and the statistics then died with
    "sudo: a password is required". sudo is used only when the listed rules let tegrastats itself run without a password."""
    home = _fake_thor(tmp_path, monkeypatch)
    sudo = tmp_path / "bin" / "sudo"
    body = ('#!/bin/sh\n[ "$1" = -n ] && shift\n'
            'if [ "$1" = -l ]; then [ -n "$2" ] && exit 0; printf "%%s\\n" "User apptronik may run the following commands on thor:" %s; exit 0; fi\n'
            'echo "sudo: a password is required" >&2; exit 1\n')
    rules_fan = '"    (ALL : ALL) ALL" "    (root) NOPASSWD: /usr/local/sbin/thor_fan"'
    sudo.write_text(body % rules_fan)                                         # the Thor as it is after the fan helper's install
    link = TL.ThorLink("apptronik@thor")
    link.start_stats(200)
    seen = [_get(link.q, "line") for _ in range(4)]                           # the plain tegrastats runs: samples arrive
    assert any(TG.parse_line(x[1]) for x in seen) and link.stats_running
    link.stop_stats(); assert _get(link.q, "stats_end")[3] is True
    for rules in ('"    (root) NOPASSWD: /usr/bin/tegrastats"', '"    (ALL) NOPASSWD: ALL"'):       # ... and sudo where it may
        sudo.write_text('#!/bin/sh\n[ "$1" = -n ] && shift\nif [ "$1" = -l ]; then printf "%%s\\n" %s; exit 0; fi\n'
                        'echo used > "$FAKE_HOME/sudo.used"\nexec "$@"\n' % rules)
        link.start_stats(200)
        assert any(TG.parse_line(_get(link.q, "line")[1]) for _ in range(4)) and (home / "sudo.used").exists()
        (home / "sudo.used").unlink()
        link.stop_stats(); assert _get(link.q, "stats_end")[3] is True
    link.close()


def test_fan_helper_script(tmp_path):
    """thor_setup/thor_fan, the helper installed on the Thor: run here against a stand-in for the Thor's hardware-monitor files."""
    import subprocess
    script = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "thor_setup", "thor_fan")
    hw = tmp_path / "hwmon"
    for name, files in (("hwmon0", {"name": "nvme"}), ("hwmon1", {"name": "pwmfan", "pwm1": "82"}), ("hwmon3", {"name": "pwm_tach", "rpm": "1789"})):
        (hw / name).mkdir(parents=True)
        for f, v in files.items():
            (hw / name / f).write_text(v + "\n")
    bindir = tmp_path / "bin"; bindir.mkdir()
    state = tmp_path / "svc"; state.write_text("active")
    (bindir / "systemctl").write_text('#!/bin/sh\ncase "$1" in stop) echo stopped > "%s";; start) echo active > "%s";; '
                                      'is-active) grep -q active "%s";; esac\n' % (state, state, state))
    (bindir / "systemctl").chmod(0o755)
    rundir = tmp_path / "run"; rundir.mkdir()
    env = dict(os.environ, THOR_FAN_HWMON=str(hw), THOR_FAN_RUN=str(rundir), THOR_FAN_NO_SYSTEMD="1", PATH="%s:%s" % (bindir, os.environ["PATH"]))
    run = lambda *a: subprocess.run(["sh", script] + list(a), capture_output=True, text=True, env=env, timeout=20)
    pwmf = hw / "hwmon1" / "pwm1"
    pwm = lambda: pwmf.read_text().strip()
    pid = lambda: int((rundir / "thor_fan.pid").read_text())
    def alive(p):                                                             # (a zombie nobody has reaped yet is not alive)
        try:
            return open("/proc/%d/stat" % p).read().rsplit(")", 1)[1].split()[0] != "Z"
        except OSError:
            return False
    def gone(p, seconds=2.0):
        t = time.time() + seconds
        while alive(p) and time.time() < t:
            time.sleep(0.05)
        return not alive(p)
    def wait_for(want, seconds=3.0):
        t = time.time() + seconds
        while time.time() < t and pwm() != want:
            time.sleep(0.05)
        return pwm()
    try:
        assert run("status").stdout.strip() == "fan=auto pwm=82 rpm=1789 helper=3"
        assert TL.FAN_HELPER_VERSION == 3 and TL.parse_fan_state(run("status").stdout) == {"mode": "auto", "hold_pct": None, "pwm_pct": 32, "helper": 3}
        p = run("80")
        assert p.returncode == 0 and p.stdout.strip() == "fan=manual pwm=204 rpm=1789 hold=204 helper=3", (p.stdout, p.stderr)
        assert pwm() == "204" and state.read_text().strip() == "stopped" and alive(pid())
        assert TL.parse_fan_state(p.stdout) == {"mode": "manual", "hold_pct": 80, "pwm_pct": 80, "helper": 3}
        assert TL.parse_fan_state("fan=manual pwm=128 rpm=1789")["helper"] == 1 and TL.parse_fan_state("fan=manual pwm=128 rpm= hold=128")["helper"] == 2
        assert TL.parse_fan_state("ran 80") == {"mode": None, "hold_pct": None, "pwm_pct": None, "helper": 1}
        # the Thor's kernel puts the drive back to its own level a few seconds after a write (testthora25, Dec 4 2026): the hold restores it
        pwmf.write_text("77\n")
        assert wait_for("204") == "204"
        # ... but the hold only ever raises: when the kernel asks for more than was set by hand, the kernel's value stands
        pwmf.write_text("255\n"); time.sleep(1.3); assert pwm() == "255"
        first = pid()
        p = run("50")                                                         # a new setting: written at once, one holder only
        assert p.returncode == 0 and "pwm=128" in p.stdout and "hold=128" in p.stdout and pwm() == "128" and gone(first) and alive(pid())
        pwmf.write_text("77\n"); assert wait_for("128") == "128"
        for bad in ("19", "0", "101", "fast", "-5", "8;reboot", ""):
            p = run(bad)
            assert p.returncode == 2 and pwm() == "128" and alive(pid()), (bad, p.stdout, p.stderr)       # a refused value changes nothing
        last = pid()
        p = run("auto")                                                       # the hold ends, the Thor's service has the fan again
        assert p.returncode == 0 and p.stdout.strip().startswith("fan=auto") and "hold" not in p.stdout and state.read_text().strip() == "active"
        assert gone(last) and not (rundir / "thor_fan.pid").exists()
        pwmf.write_text("77\n"); time.sleep(1.2); assert pwm() == "77"         # nothing holds it now
        (hw / "hwmon1" / "name").write_text("other\n")
        assert run("50").returncode == 3
    finally:
        (hw / "hwmon1" / "name").write_text("pwmfan\n")
        run("auto")                                                           # never leave a holder behind


def test_link_on_the_thor_itself(tmp_path, monkeypatch):
    """0.1.26: the address "local" (the tool installed on the Thor): the same commands, run here with bash, and no ssh at all."""
    assert TL.is_local("local") and TL.is_local("apptronik@local") and TL.is_local(" Local ") and not TL.is_local("apptronik@10.42.0.55")
    assert not TL.is_local("localhost") and not TL.is_local("")
    home = _fake_thor(tmp_path, monkeypatch)
    (tmp_path / "bin" / "ssh").write_text("#!/bin/sh\necho used > \"$FAKE_HOME/ssh.used\"\nexit 255\n")       # ssh must not be touched
    monkeypatch.setenv("PATH", "%s:%s" % (tmp_path / "bin", os.environ["PATH"]))
    monkeypatch.setenv("HOME", str(home))
    link = TL.ThorLink("apptronik@local")
    assert link.local and link._argv("echo hi") == ["bash", "-c", "echo hi"]
    link.check()
    info = _get(link.q, "info")[1]
    assert info["nproc"] == 14 and info["stress_ng"]
    link.start_stats(200)
    seen = [_get(link.q, "line") for _ in range(8)]
    assert any(TG.parse_line(x[1]) for x in seen) and link.stats_running
    link.start_load("arm", 30)
    time.sleep(0.5)
    assert link.loads_running() == {"arm"}
    link.stop_loads(wait=True)
    assert _get(link.q, "load_end")[1] == "arm"
    link.stop_stats(); assert _get(link.q, "stats_end")[3] is True
    link.close()
    assert not (home / "ssh.used").exists()
    assert not TL.ThorLink("apptronik@10.42.0.55").local


def test_link_over_stand_in_ssh(tmp_path, monkeypatch):
    home = _fake_thor(tmp_path, monkeypatch)
    link = TL.ThorLink("apptronik@thor")
    link.check()
    info = _get(link.q, "info")[1]
    assert info["nproc"] == 14 and info["stress_ng"] and not info["gpu_burn"]
    link.start_stats(200)
    seen = [_get(link.q, "line") for _ in range(10)]                           # samples and fan lines share the stream
    m = next(x for x in seen if TG.parse_line(x[1]))
    v = TG.parse_line(m[1])
    assert v["tj_c"] == 36.25 and v["vin_w"] == 20.0 and abs(m[2] - time.time()) < 5 and link.stats_running
    fans = [TG.parse_fan(x[1]) for x in seen if TG.parse_fan(x[1]) is not None]
    assert fans, [x[1] for x in seen]                                         # "FAN rpm=.. pwm=.." (empty values on a PC with no fan files)
    assert any(TG.parse_board_temps(x[1]) is not None for x in seen), [x[1] for x in seen]     # "TMP nvme=.. board=.. board2=.."
    assert any(TG.parse_gpu_util(x[1]) == {"gpu_load_pct": 93.0} for x in seen), [x[1] for x in seen]      # "GPU util=93", from nvidia-smi
    assert "utilization.gpu" in (home / "smi.args").read_text()
    # the GPU load is not built on this "Thor": it ends at once with the reason; the ARM load runs
    link.start_load("gpu", 60)
    m = _get(link.q, "load_end")
    assert m[1] == "gpu" and m[2] == 127 and "gpu-burn is not built" in m[3] and m[4] is False
    link.start_load("arm", 60)
    end = time.time() + 5
    while not (home / "stress.args").exists() and time.time() < end:
        time.sleep(0.05)
    assert (home / "stress.args").read_text().strip() == "--cpu 14 --cpu-method fft --timeout 60s"
    assert link.loads_running() == {"arm"}
    link.stop_loads()
    m = _get(link.q, "load_end")
    assert m[1] == "arm" and m[4] is True and link.loads_running() == set()
    assert "pkill stress-ng" in (home / "pkill.log").read_text()
    # 0.1.45, at 50 %: the same load with the same arguments, started by the duty-cycle runner; the stop goes for the runner too
    link.start_load("arm", 60, 50)
    end = time.time() + 8
    while len((home / "stress.args").read_text().splitlines()) < 2 and time.time() < end:
        time.sleep(0.05)
    assert (home / "stress.args").read_text().splitlines()[1] == "--cpu 14 --cpu-method fft --timeout 60s"
    assert link.loads_running() == {"arm"}
    link.stop_loads()
    m = _get(link.q, "load_end")
    assert m[1] == "arm" and m[4] is True and "pkill -f [t]hor_duty_cycle" in (home / "pkill.log").read_text()
    (home / "stress.args").write_text((home / "stress.args").read_text().splitlines()[0] + "\n")
    link.start_load("mem", 45)                                                # the memory load: stress-ng's vm workers
    end = time.time() + 5
    while len((home / "stress.args").read_text().splitlines()) < 2 and time.time() < end:
        time.sleep(0.05)
    assert (home / "stress.args").read_text().splitlines()[1] == "--vm 4 --vm-bytes 50% --timeout 45s"
    assert link.loads_running() == {"mem"}
    link.stop_loads()
    m = _get(link.q, "load_end")
    assert m[1] == "mem" and m[4] is True
    link.stop_stats()
    assert _get(link.q, "stats_end")[3] is True and not link.stats_running   # the fan loop ended with it
    link.close()


def test_link_reports_an_unreachable_thor(tmp_path, monkeypatch):
    _fake_thor(tmp_path, monkeypatch)
    monkeypatch.setenv("FAKE_DOWN", "1")
    link = TL.ThorLink("apptronik@thor")
    link.check()
    assert "No route to host" in _get(link.q, "log")[1] and _get(link.q, "info")[1] is None
    link.start_stats(1000)
    m = _get(link.q, "stats_end")
    assert m[1] == 255 and "No route to host" in m[2] and m[3] is False
    link.start_load("arm", 60)
    m = _get(link.q, "load_end")
    assert m[2] == 255 and "No route to host" in m[3]
