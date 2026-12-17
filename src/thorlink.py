"""The link to the Thor: its statistics stream (tegrastats) and the stress loads, run over ssh from this PC. No Tk.

Nothing here touches the display. Every result goes into ThorLink.q, a queue the window drains on its own timer:
    ("line", text, pc_time)                       a tegrastats line
    ("stats_end", rc, reason, asked)              the stream ended; asked: stop_stats() was called
    ("load_end", kind, rc, reason, asked)         a load ended ("arm" or "gpu"); rc 0 = it ran its time; asked: stop_loads() was called
    ("info", {...})                               the Thor's answers to the questions asked at connect (check())
    ("log", text)                                 a line for the log

ssh must log in without a password (ssh-copy-id, done once): the commands run with BatchMode, so a password prompt is an error
reported in the log, never a hang. SimLink is the same thing without a Thor (run_thor_monitor.py --sim).
"""
import base64
import math
import queue
import random
import subprocess
import sys
import threading
import time
from datetime import datetime

SSH = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=6", "-o", "ServerAliveInterval=5", "-o", "ServerAliveCountMax=3"]
# tegrastats reads more with root; "sudo -n" never asks for a password, so unless sudo allows tegrastats without one the plain one runs
# stdbuf -oL: each line is sent as it is printed (into a pipe a C program otherwise holds its output back in 4 kB blocks)
# the fan and the temperatures outside the chip: tegrastats does not print them, so a loop beside it prints two lines from the
# hardware-monitor files, "FAN rpm=<n> pwm=<n>" and "TMP nvme=<n> board=<n> board2=<n>" (a value is empty when the Thor has no
# such file). The sensors are found by name (nvme, tmp451), not by number: the hwmonN numbers can change between boots.
# The loop ends when tegrastats does ($$ is the shell that becomes tegrastats).
CMD_FAN = ('fan() { r=""; p=""; for f in /sys/class/hwmon/hwmon*/rpm /sys/class/hwmon/hwmon*/fan1_input; do '
           '[ -r "$f" ] && { r=$(cat "$f" 2>/dev/null); break; }; done; for f in /sys/class/hwmon/hwmon*/pwm1; do '
           '[ -r "$f" ] && { p=$(cat "$f" 2>/dev/null); break; }; done; echo "FAN rpm=$r pwm=$p"; '
           'n=""; a=""; b=""; for d in /sys/class/hwmon/hwmon*; do case "$(cat "$d/name" 2>/dev/null)" in '
           'nvme) [ -z "$n" ] && n=$(cat "$d/temp1_input" 2>/dev/null);; '
           'tmp451) a=$(cat "$d/temp1_input" 2>/dev/null); b=$(cat "$d/temp2_input" 2>/dev/null);; esac; done; '
           'echo "TMP nvme=$n board=$a board2=$b"; '
           # the GPU's load: the Thor's tegrastats prints no percentage for it, nvidia-smi does
           'command -v nvidia-smi >/dev/null 2>&1 && echo "GPU util=$(nvidia-smi --query-gpu=utilization.gpu '
           '--format=csv,noheader,nounits 2>/dev/null | head -1)"; }; '
           '( while kill -0 $$ 2>/dev/null; do fan; sleep %s; done ) & ')
CMD_STATS = ('B=""; command -v stdbuf >/dev/null 2>&1 && B="stdbuf -oL"; '
             # sudo only where the Thor lets tegrastats (or everything) run without a password. "sudo -n -l tegrastats" does not tell: it
             # succeeds as soon as ANY rule is NOPASSWD (the fan helper's, since 0.1.13) and the real run then asks for a password (0.1.17)
             "if sudo -n -l 2>/dev/null | grep -Eq 'NOPASSWD:.*(tegrastats|ALL)'; then exec sudo -n $B tegrastats --interval %d; "
             "else exec $B tegrastats --interval %d; fi")
CMD_ARM = ('command -v stress-ng >/dev/null 2>&1 || { echo "stress-ng is not installed on the Thor (sudo apt install stress-ng)" >&2; exit 127; }; '
           'exec stress-ng --cpu "$(nproc)" --cpu-method fft --timeout %ds')
CMD_GPU = ('cd "$HOME/gpu-burn" 2>/dev/null && test -x ./gpu_burn || { echo "gpu-burn is not built on the Thor '
           '(expected ~/gpu-burn/gpu_burn; it needs the CUDA toolkit)" >&2; exit 127; }; exec ./gpu_burn -tc %d')
# the memory load: four workers writing and checking half of the free memory, over and over
CMD_MEM = ('command -v stress-ng >/dev/null 2>&1 || { echo "stress-ng is not installed on the Thor (sudo apt install stress-ng)" >&2; exit 127; }; '
           'exec stress-ng --vm 4 --vm-bytes 50%% --timeout %ds')
# ---------------------------------------------------------------------- a load at less than 100 %: the duty cycle (0.1.45)
# The load itself is not changed: every core still computes FFTs (stress-ng --cpu on all of them), the GPU still runs gpu-burn.
# A small runner on the Thor starts the load and then suspends and resumes ALL of its processes together (SIGSTOP / SIGCONT), like
# a PWM signal: in each period of DUTY_PERIOD_MS the load runs for the percentage asked and is suspended for the rest.
DUTY_PERIOD_MS = 100
DUTY_MIN, DUTY_MAX = 10, 100
DUTY_KINDS = ("arm", "gpu")              # the loads that can be run at a duty cycle (the memory load is not)
DUTY_MARK = "thor_duty_cycle"            # in the runner's command line: how the stop finds it
DUTY_RUNNER = r'''
import os, signal, subprocess, sys, time
duty, period = float(sys.argv[2]) / 100.0, float(sys.argv[3]) / 1000.0
p = subprocess.Popen(sys.argv[4:], start_new_session=True)     # the load, in a session of its own: everything it starts is found by it
sid = p.pid
def members():
    out = {sid}
    for d in os.listdir("/proc"):
        if d.isdigit():
            try:
                with open("/proc/%s/stat" % d) as f:
                    text = f.read()
                if int(text[text.rindex(")") + 2:].split()[3]) == sid:
                    out.add(int(d))
            except (OSError, ValueError, IndexError):
                pass
    return out
def send(sig, pids):
    for q in pids:
        try:
            os.kill(q, sig)
        except OSError:
            pass
def end(*a):                                                   # stopped from outside: the load is ended, never left suspended
    m = members()
    send(signal.SIGTERM, m)
    send(signal.SIGCONT, m)
    try:
        p.wait(5)
    except Exception:
        send(signal.SIGKILL, members())
    sys.exit(143)
for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
    signal.signal(s, end)
def sleep_to(t):
    d = t - time.monotonic()
    if d > 0:
        time.sleep(d)
pids, scanned, t = members(), time.monotonic(), time.monotonic()
born = t
while p.poll() is None:
    send(signal.SIGCONT, pids)                                 # the run part of the period ...
    sleep_to(t + duty * period)
    if duty < 1.0:
        send(signal.SIGSTOP, pids)                             # ... and the suspended part
    t += period
    now = time.monotonic()
    if now - scanned > (0.5 if now - born > 3.0 else 0.0):     # the processes of the load, looked up again: every period while
                                                               # the load starts its workers, then twice a second
        pids, scanned = members(), now
        if duty < 1.0:
            send(signal.SIGSTOP, pids)
    if now > t + period:                                       # far behind (the Thor was busy): start the rhythm again
        t = now
    sleep_to(t)
send(signal.SIGCONT, members())
sys.exit(p.returncode if p.returncode >= 0 else 128 - p.returncode)
'''
_DUTY_B64 = base64.b64encode(DUTY_RUNNER.encode()).decode()


def clamp_duty(percent):
    """A duty cycle as the runner takes it: a whole percentage from DUTY_MIN to 100 (anything unreadable is 100)."""
    try:
        return int(min(DUTY_MAX, max(DUTY_MIN, round(float(percent)))))
    except (TypeError, ValueError):
        return DUTY_MAX


def load_command(kind, seconds, duty=100):
    """The command that runs a load on the Thor for a time. duty below 100 (the ARM and the GPU load): the same load, started by
    the duty-cycle runner, which suspends and resumes it in a period of DUTY_PERIOD_MS."""
    cmd = CMD_LOAD[kind] % max(5, int(seconds))
    duty = clamp_duty(duty)
    if duty >= 100 or kind not in DUTY_KINDS:
        return cmd
    before, load = cmd.rsplit("exec ", 1)
    return ('command -v python3 >/dev/null 2>&1 || { echo "python3 is not on the Thor: a load below 100 % needs it (sudo apt install python3)" >&2; exit 127; }; '
            + before + 'exec python3 -c "$(echo %s | base64 -d)" %s %d %d %s' % (_DUTY_B64, DUTY_MARK, duty, DUTY_PERIOD_MS, load))


# the stop: the duty-cycle runner first (it ends its load), then the loads by name, and a suspended one is woken so that it can end
CMD_STOP = ("pkill -f '[t]hor_duty_cycle'; pkill stress-ng; pkill -x gpu_burn; pkill -CONT stress-ng; pkill -CONT -x gpu_burn; true")
CMD_CHECK = ('echo host=$(hostname); echo nproc=$(nproc); command -v stress-ng >/dev/null 2>&1 && echo stress_ng=1; '
             'test -x "$HOME/gpu-burn/gpu_burn" && echo gpu_burn=1; echo zone0=$(cat /sys/class/thermal/thermal_zone0/type 2>/dev/null); '
             'echo trips=$(cat /sys/class/thermal/thermal_zone0/trip_point_*_temp 2>/dev/null | tr "\\n" " "); '
             'echo mode=$( (sudo -n nvpmodel -q 2>/dev/null || nvpmodel -q 2>/dev/null) | head -1); '
             # what a Thor needs before it can be tested (0.1.30): the tool offers the Thor setup when one of these is missing
             'command -v tegrastats >/dev/null 2>&1 && echo tegrastats=1; '
             'test -x /usr/local/sbin/thor_fan && echo fan_helper=$(sudo -n /usr/local/sbin/thor_fan status 2>/dev/null | grep -o "helper=[0-9]*" | cut -d= -f2)x; true')
# the fan by hand: a helper on the Thor, run through sudo (thor_setup/thor_fan; the help says how to install it)
FAN_HELPER = "/usr/local/sbin/thor_fan"
CMD_FAN_SET = ('test -x %s || { echo "the fan helper is not installed on the Thor (Help, Troubleshooting: The Fan Cannot Be Set)" >&2; exit 127; }; '
               'sudo -n %s %%s' % (FAN_HELPER, FAN_HELPER))
LOCAL = "local"                         # the Thor's address when the tool runs on the Thor itself (Settings, or the installer)


def is_local(host):
    """True for the address "local" (with or without a user in front): the tool is on the Thor, nothing goes through ssh."""
    return (host or "").strip().rpartition("@")[2].strip().lower() == LOCAL


FAN_HELPER_VERSION = 3                  # what thor_setup/thor_fan of this version reports as helper=


def parse_fan_state(text):
    """The fan helper's answer ("fan=manual pwm=128 rpm=2600 hold=128 helper=3") as {"mode": "auto" / "manual", "hold_pct": the
    percentage held or None, "pwm_pct": the drive now or None, "helper": its version (1 for the first helper, which said none)}."""
    out = {"mode": None, "hold_pct": None, "pwm_pct": None, "helper": 1}
    for part in (text or "").split():
        k, _, v = part.partition("=")
        if k == "fan" and v in ("auto", "manual"):
            out["mode"] = v
        elif k in ("hold", "pwm", "helper") and v.isdigit():
            if k == "helper":
                out["helper"] = int(v)
            else:
                out[k + "_pct"] = round(int(v) * 100.0 / 255.0)
    if "hold=" in (text or "") and out["helper"] < 2:
        out["helper"] = 2
    return out


KINDS = ("arm", "gpu", "mem")
CMD_LOAD = {"arm": CMD_ARM, "gpu": CMD_GPU, "mem": CMD_MEM}


def parse_check(text):
    """The answers of CMD_CHECK as a dict: host, nproc, stress_ng, gpu_burn, trip_c (the lowest trip point of the tj zone), mode,
    tegrastats, and fan_helper: the version of the fan helper on the Thor, 0 when it is not there, -1 when it is there but
    cannot be run without a password (or is the first version, which gave none)."""
    d = {}
    for line in text.splitlines():
        k, _, v = line.partition("=")
        d[k.strip()] = v.strip()
    out = {"host": d.get("host", ""), "stress_ng": d.get("stress_ng") == "1", "gpu_burn": d.get("gpu_burn") == "1",
           "mode": d.get("mode", "").replace("NV Power Mode:", "").strip(), "trip_c": None, "tegrastats": d.get("tegrastats") == "1"}
    fan = d.get("fan_helper")                                     # "3x": version 3; "x": there, no version said; absent: not installed
    out["fan_helper"] = 0 if fan is None else (int(fan[:-1]) if fan[:-1].isdigit() else -1)
    try:
        out["nproc"] = int(d.get("nproc", ""))
    except ValueError:
        out["nproc"] = None
    try:
        trips = [int(v) / 1000.0 for v in d.get("trips", "").split()]
        if trips:
            out["trip_c"] = min(trips)
    except ValueError:
        pass
    return out


def setup_gaps(info):
    """What a Thor still lacks before every test can run on it, from its answers to CMD_CHECK: a list of short phrases, empty
    for a Thor that is set up. The tool offers the Thor setup when the list is not empty (and when the Thor does not answer)."""
    if not info:
        return ["no answer"]
    gaps = []
    if not info.get("tegrastats", True):
        gaps.append("tegrastats is missing")
    if not info.get("stress_ng"):
        gaps.append("stress-ng is not installed")
    if not info.get("gpu_burn"):
        gaps.append("gpu-burn is not built")
    fan = info.get("fan_helper", FAN_HELPER_VERSION)
    if fan == 0:
        gaps.append("the fan helper is not installed")
    elif fan < FAN_HELPER_VERSION:
        gaps.append("the fan helper is an old one")
    return gaps


def _reason(rc, err):
    """One line saying why an ssh command ended, from its exit code and what it wrote to stderr."""
    err = [l.strip() for l in (err or "").splitlines() if l.strip() and not l.startswith("Warning: Permanently added")]
    if err:
        return err[-1]
    if rc == 255:
        return "ssh could not reach the Thor"
    return "exit code %s" % rc


# Windows: ssh is a console program; started from the tool's window it must not flash a console window up for every command
QUIET = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)} if sys.platform.startswith("win") else {}


class ThorLink:
    simulated = False

    def __init__(self, host):
        self.host = host
        self.local = is_local(host)             # the tool runs on the Thor itself: the commands run here, without ssh (0.1.26)
        self.q = queue.Queue()
        self._stats = None                      # the ssh process of the statistics stream
        self._stats_asked = False
        self._loads = {}                        # kind -> ssh process
        self._loads_asked = set()
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ helpers
    def _argv(self, cmd):
        return ["bash", "-c", cmd] if self.local else SSH + [self.host, cmd]

    def _popen(self, cmd):
        return subprocess.Popen(self._argv(cmd), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, bufsize=1, errors="replace", **QUIET)

    def _run(self, cmd, timeout=10):
        """Run a short command on the Thor: (rc, stdout, reason)."""
        try:
            p = subprocess.run(self._argv(cmd), stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout, errors="replace", **QUIET)
            return p.returncode, p.stdout, _reason(p.returncode, p.stderr)
        except subprocess.TimeoutExpired:
            return 255, "", "no answer from the Thor in %d s" % timeout
        except OSError as e:
            return 255, "", "ssh could not be run on this PC (%s)" % e

    @staticmethod
    def _drain(pipe, sink):
        try:
            for line in pipe:
                sink.append(line)
                del sink[:-20]
        except (OSError, ValueError):
            pass

    # ------------------------------------------------------------------ the questions asked at connect
    def check(self):
        def work():
            rc, out, why = self._run(CMD_CHECK, 12)
            if rc != 0 or "host=" not in out:
                self.q.put(("log", "the Thor did not answer at %s: %s" % (self.host, why)))
                self.q.put(("info", None))
            else:
                self.q.put(("info", parse_check(out)))
        threading.Thread(target=work, daemon=True).start()

    # ------------------------------------------------------------------ the statistics stream
    @property
    def stats_running(self):
        p = self._stats
        return p is not None and p.poll() is None

    def start_stats(self, interval_ms=1000):
        if self.stats_running:
            return
        self._stats_asked = False
        interval_ms = max(100, int(interval_ms))
        try:
            p = self._popen((CMD_FAN % ("%g" % (interval_ms / 1000.0))) + (CMD_STATS % (interval_ms, interval_ms)))
        except OSError as e:
            self.q.put(("stats_end", 255, "ssh could not be run on this PC (%s)" % e, False))
            return
        self._stats = p
        err = []
        threading.Thread(target=self._drain, args=(p.stderr, err), daemon=True).start()

        def read():
            try:
                for line in p.stdout:
                    self.q.put(("line", line.rstrip("\n"), time.time()))
            except (OSError, ValueError):
                pass
            rc = p.wait()
            time.sleep(0.05)                                     # let the stderr reader finish
            self.q.put(("stats_end", rc, _reason(rc, "".join(err)), self._stats_asked))
        threading.Thread(target=read, daemon=True).start()

    def stop_stats(self):
        self._stats_asked = True
        p = self._stats
        if p is not None and p.poll() is None:
            try:
                p.terminate()                                    # the Thor's tegrastats ends when its output pipe closes
            except OSError:
                pass
            threading.Thread(target=p.wait, daemon=True).start()  # collected at once, so nothing waits on a process that has ended

    # ------------------------------------------------------------------ the stress loads
    def loads_running(self):
        with self._lock:
            return {k for k, p in self._loads.items() if p.poll() is None}

    def start_load(self, kind, seconds, duty=100):
        """Start the ARM ("arm": stress-ng on every core), the GPU ("gpu": gpu-burn) or the memory ("mem": stress-ng writing half
        of the free memory) load for a time. The Thor ends it by itself when the time is up, whatever happens to this PC or the link.
        duty (ARM and GPU): the percentage of each period of DUTY_PERIOD_MS the load runs; for the rest it is suspended."""
        if kind not in KINDS or kind in self.loads_running():
            return
        cmd = load_command(kind, seconds, duty)
        self._loads_asked.discard(kind)
        try:
            p = self._popen(cmd)
        except OSError as e:
            self.q.put(("load_end", kind, 255, "ssh could not be run on this PC (%s)" % e, False))
            return
        with self._lock:
            self._loads[kind] = p
        out, err = [], []
        threading.Thread(target=self._drain, args=(p.stderr, err), daemon=True).start()
        threading.Thread(target=self._drain, args=(p.stdout, out), daemon=True).start()

        def wait():
            rc = p.wait()
            time.sleep(0.05)
            self.q.put(("load_end", kind, rc, _reason(rc, "".join(err)), kind in self._loads_asked))
        threading.Thread(target=wait, daemon=True).start()

    def set_fan(self, percent=None):
        """Hold the Thor's fan at a percentage of full drive, or (None) give it back to the Thor's own fan service. The answer
        arrives on the queue: ("fan_set", percent or None, True / False, what the Thor said)."""
        arg = "auto" if percent is None else "%d" % int(round(percent))

        def work():
            rc, out, why = self._run(CMD_FAN_SET % arg, 15)
            if rc != 0 and "password" in why:                      # sudo -n: the Thor would ask for a password
                why = "the Thor's sudo asks for a password for the fan helper (Help, Troubleshooting: The Fan Cannot Be Set)"
            self.q.put(("fan_set", percent, rc == 0, out.strip() if rc == 0 else why))
        threading.Thread(target=work, daemon=True).start()

    def fan_status(self):
        """Ask the Thor who controls its fan. The answer arrives on the queue: ("fan_state", True / False, what the Thor said)."""
        def work():
            rc, out, why = self._run(CMD_FAN_SET % "status", 12)
            if rc != 0 and "password" in why:
                why = "the Thor's sudo asks for a password for the fan helper"
            self.q.put(("fan_state", rc == 0, out.strip() if rc == 0 else why))
        threading.Thread(target=work, daemon=True).start()

    def fan_auto_now(self):
        """Give the fan back to the Thor's own control and wait for the answer: (True / False, what the Thor said). Used at the
        close, where nothing reads the queue any more."""
        rc, out, why = self._run(CMD_FAN_SET % "auto", 15)
        return rc == 0, (out.strip() if rc == 0 else why)

    def stop_loads(self, wait=False):
        """End every load on the Thor now: by name on the Thor (it is not left to this PC's ssh processes), then those processes."""
        with self._lock:
            procs = dict(self._loads)
        self._loads_asked.update(KINDS)

        def work():
            rc, _, why = self._run(CMD_STOP, 8)
            if rc != 0:
                self.q.put(("log", "could not confirm the loads stopped on the Thor (%s); each ends by itself when its time is up" % why))
            for p in procs.values():
                if p.poll() is None:
                    try:
                        p.terminate()
                    except OSError:
                        pass
        t = threading.Thread(target=work, daemon=True)
        t.start()
        if wait:
            t.join(9)

    def close(self):
        self.stop_stats()
        for p in list(self._loads.values()):
            if p.poll() is None:
                try:
                    p.terminate()
                except OSError:
                    pass


class SimLink:
    """A stand-in Thor: tegrastats lines in the Thor's format from a small thermal model, loads that heat it. The numbers are
    made up (shaped like the first bench run: about 35 C idle, 54 C with the ARM cores loaded); they prove the tool, not the Thor."""
    simulated = True

    def __init__(self, host="simulated Thor", speed=1.0, seed=1):
        self.host = host
        self.q = queue.Queue()
        self.speed = float(speed)               # simulated seconds per real second
        self._rng = random.Random(seed)
        self._run_stats = False
        self._thread = None
        self._until = {}                        # kind -> simulated time its load ends
        self._duty = {}                         # kind -> the part of the time its load runs (1.0: all of it)
        self._asked = set()
        self.now = 0.0                          # simulated seconds
        self.T = {"cpu": 35.3, "soc012": 35.2, "gpu": 36.5, "soc345": 35.8}
        self.interval = 1.0
        self.fan_rpm = 2300.0
        self.fan_manual = None                   # the fan held by hand at this percentage; None: it follows the temperature
        self.board_c, self.nvme_c = 30.0, 34.0

    def check(self):
        self.q.put(("info", {"host": "simthor", "nproc": 14, "stress_ng": True, "gpu_burn": True, "trip_c": 80.0, "mode": "120W (simulated)",
                             "tegrastats": True, "fan_helper": FAN_HELPER_VERSION}))

    @property
    def stats_running(self):
        return self._run_stats

    def loads_running(self):
        return {k for k, t in self._until.items() if t > self.now}

    def step(self, dt):
        """Advance the model dt seconds and return the tegrastats line for that moment (the tests call this directly)."""
        self.now += dt
        for k in [k for k, t in self._until.items() if t <= self.now]:
            del self._until[k]
            self.q.put(("load_end", k, 0, "", k in self._asked))
        # (a load at a duty cycle heats and draws in proportion: 0.0 is no load, 1.0 the whole load)
        arm = self._duty.get("arm", 1.0) if "arm" in self._until else 0.0
        gpu = self._duty.get("gpu", 1.0) if "gpu" in self._until else 0.0
        mem = "mem" in self._until
        tgt = {"cpu": 34.5 + 20.0 * arm + 22.0 * gpu + 5.0 * mem, "soc012": 34.3 + 19.0 * arm + 20.0 * gpu + 6.0 * mem,
               "gpu": 35.8 + 11.5 * arm + 36.0 * gpu + 3.0 * mem, "soc345": 35.5 + 12.5 * arm + 30.0 * gpu + 4.0 * mem}
        tau = 55.0 if (arm or gpu or mem) else 45.0
        for k in self.T:
            self.T[k] += (tgt[k] - self.T[k]) * (1 - math.exp(-dt / tau)) + self._rng.uniform(-0.05, 0.05)
        tj = max(self.T.values())
        r = self._rng
        cores = ",".join("%d%%@%d" % ((r.randint(96, 100) * arm, 2601) if arm else (r.randint(97, 100), 2601) if (mem and i < 4)
                                      else (r.randint(0, 2), 972)) for i in range(14))
        cpu_mw = r.randint(31900, 33900) if arm else (r.randint(13000, 15000) if mem else r.randint(3900, 7500))
        if 0.0 < arm < 1.0:
            cpu_mw = int(5700 + (cpu_mw - 5700) * arm)
        ram = 4411 + (60000 if mem else 0)
        self.fan_rpm = min(5371.0, max(2300.0, 2300.0 + (tj - 35.0) * 64.0))      # the fan follows the temperature
        if self.fan_manual is not None:                                           # ... unless it is held by hand
            self.fan_rpm = 5371.0 * self.fan_manual / 100.0
        self.board_c += (30.0 + (tj - 35.0) * 0.45 - self.board_c) * (1 - math.exp(-dt / 240.0))     # the board and the drive
        self.nvme_c += (34.0 + (tj - 35.0) * 0.30 - self.nvme_c) * (1 - math.exp(-dt / 400.0))       # heat-soak slowly
        gpu_mw = int(r.randint(58000, 62000) * gpu) if gpu else 0
        gr3d = "GR3D_FREQ @[1385,1385,1385]" if gpu else "GR3D_FREQ @[314,314,314]"      # as the Thor: no percentage (see gpu_line)
        vin = cpu_mw + gpu_mw + 12500 + r.randint(-400, 400) + int(9000 * gpu) + (6000 if mem else 0)
        tp = lambda k, v: "%s@%.3fC" % (k, v)
        return ("%s RAM %d/125747MB (lfb 6x4MB) SWAP 0/2048MB (cached 0MB) CPU [%s] EMC_FREQ 0%%@665 %s VIC off PVA0_FREQ off APE 300 "
                "%s %s %s %s %s VDD_GPU %dmW/900mW/3947mW VDD_CPU_SOC_MSS %dmW/14000mW/33945mW VIN_SYS_5V0 5140mW/5669mW/6865mW "
                "VIN %dmW/26899mW/51688mW oc1_event_cnt 0 oc2_event_cnt 0 oc3_event_cnt 0"
                % (datetime.now().strftime("%m-%d-%Y %H:%M:%S"), ram, cores, gr3d, tp("cpu", self.T["cpu"]), tp("tj", tj), tp("soc012", self.T["soc012"]),
                   tp("gpu", self.T["gpu"]), tp("soc345", self.T["soc345"]), gpu_mw, cpu_mw, vin))

    def fan_line(self):
        return "FAN rpm=%d pwm=%d" % (self.fan_rpm, int(self.fan_rpm / 5371.0 * 255))

    def gpu_line(self):
        return "GPU util=%d" % (self._rng.randint(97, 100) * self._duty.get("gpu", 1.0) if "gpu" in self.loads_running() else 0)

    def temps_line(self):
        return "TMP nvme=%d board=%d board2=%d" % (self.nvme_c * 1000, self.board_c * 1000, (self.board_c + 2.5) * 1000)

    def start_stats(self, interval_ms=1000):
        if self._run_stats:
            return
        self._run_stats = True
        self.interval = max(0.1, interval_ms / 1000.0)

        def run():
            while self._run_stats:
                self.q.put(("line", self.step(self.interval), time.time()))
                self.q.put(("line", self.fan_line(), time.time()))
                self.q.put(("line", self.gpu_line(), time.time()))
                self.q.put(("line", self.temps_line(), time.time()))
                time.sleep(self.interval / self.speed)
            self.q.put(("stats_end", 0, "", True))
        self._thread = threading.Thread(target=run, daemon=True)
        self._thread.start()

    def stop_stats(self):
        self._run_stats = False

    def start_load(self, kind, seconds, duty=100):
        if kind in KINDS and kind not in self.loads_running():
            self._asked.discard(kind)
            self._duty[kind] = (clamp_duty(duty) / 100.0) if kind in DUTY_KINDS else 1.0
            self._until[kind] = self.now + max(5, int(seconds))

    def _fan_text(self):
        hold = "" if self.fan_manual is None else " hold=%d" % round(self.fan_manual * 255 / 100.0)
        return "fan=%s pwm=%d rpm=%d%s helper=%d" % ("auto" if self.fan_manual is None else "manual", int(self.fan_rpm / 5371.0 * 255),
                                                      self.fan_rpm, hold, FAN_HELPER_VERSION)

    def set_fan(self, percent=None):
        self.fan_manual = None if percent is None else float(percent)
        self.q.put(("fan_set", percent, True, self._fan_text()))

    def fan_status(self):
        self.q.put(("fan_state", True, self._fan_text()))

    def fan_auto_now(self):
        self.fan_manual = None
        return True, self._fan_text()

    def stop_loads(self, wait=False):
        for k in list(self._until):
            self._asked.add(k)
            self._until[k] = self.now                             # ends at the next step

    def close(self):
        self.stop_stats()
