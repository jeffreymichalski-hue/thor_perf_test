"""The uninstall scripts and the check that a Thor is uninstalled (install/linux), run here against a stand-in for the Thor's
file system and commands (THOR_STANDIN_ROOT, and small stand-ins for sudo, systemctl, pgrep, apt-get, dpkg), and against a
stand-in tool folder and home for the PC. Nothing here reaches a Thor or changes this computer."""
import json
import os
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LINUX = os.path.join(ROOT, "install", "linux")
UN_THOR, UN_PC, VERIFY = (os.path.join(LINUX, n) for n in ("uninstall_thor.sh", "uninstall_pc.sh", "verify_thor_uninstalled.sh"))


def thor(tmp_path, installed=True, running=(), held=False, cuda=True):
    """A stand-in Thor: its file system under tmp_path/fs, its commands in tmp_path/bin, its home in tmp_path/home."""
    fs, bindir, home, state = tmp_path / "fs", tmp_path / "bin", tmp_path / "home", tmp_path / "state"
    for d in (fs / "usr/local/sbin", fs / "etc/sudoers.d", fs / "run", fs / "tmp", bindir, home, state):
        d.mkdir(parents=True, exist_ok=True)
    (fs / "etc/nv_tegra_release").write_text("# R39 (release), REVISION: 2.2\n")
    (state / "nvfancontrol").write_text("inactive" if held else "active")
    (state / "thor-fan-hold").write_text("active" if held else "inactive")
    (state / "running").write_text("\n".join(running))
    tools = {
        "sudo": 'case "$1" in -v) exit 0;; -n) shift;; esac\n[ "$1" = "-l" ] && { [ -e "%s/etc/sudoers.d/thor_fan" ] && echo "(root) NOPASSWD: /usr/local/sbin/thor_fan"; exit 0; }\nexec "$@"' % fs,
        "systemctl": ('q=""; [ "$2" = "--quiet" ] && q=1\ncase "$1" in\n is-active) u="${3:-$2}"; [ "$(cat "%s/$u" 2>/dev/null)" = active ];;\n'
                      ' start) echo active > "%s/$2";;\n stop) echo inactive > "%s/$2";;\nesac' % (state, state, state)),
        "pgrep": 'grep -qx "$2" "%s/running"' % state,
        "apt-get": 'echo "apt-get $*" >> "%s/apt"; case "$*" in *remove*stress-ng*) rm -f "%s/stress-ng";; *remove*nvidia-cuda-dev*) rm -f "%s/nvcc";; esac; exit 0' % (state, bindir, bindir),
        "dpkg": '[ "$2" = nvidia-cuda-dev ] && [ -e "%s/no_cuda_dev" ] && exit 1; exit 0' % state, "id": "echo 1000", "hostname": "echo standin-thor", "tegrastats": "exit 0", "uname": 'echo "6.8.12-1029-tegra"',
    }
    if installed:
        tools["stress-ng"] = "exit 0"
        (fs / "usr/local/sbin/thor_fan").write_text('#!/bin/sh\n[ "$1" = auto ] && { echo inactive > "%s/thor-fan-hold"; echo active > "%s/nvfancontrol"; echo "fan=auto"; }\n' % (state, state))
        (fs / "usr/local/sbin/thor_fan").chmod(0o755)
        (fs / "etc/sudoers.d/thor_fan").write_text("apptronik ALL=(root) NOPASSWD: /usr/local/sbin/thor_fan\n")
        (home / "gpu-burn").mkdir(); (home / "gpu-burn" / "gpu_burn").write_text("x")
        (home / "gpu-burn.old.1").mkdir()
        for n in ("thor_fan", "thor_gpu_setup.sh", "gpu_burn_build.log"):
            (fs / "tmp" / n).write_text("x")
        if held:
            (fs / "run/thor_fan.pid").write_text("123")
    if cuda:
        tools["nvcc"] = "exit 0"
    for name, body in tools.items():
        p = bindir / name
        p.write_text("#!/bin/sh\n" + body + "\n"); p.chmod(0o755)
    (home / "keep_me.txt").write_text("other work on this Thor")
    env = dict(os.environ, HOME=str(home), THOR_STANDIN_ROOT=str(fs), PATH="%s:/usr/bin:/bin" % bindir)
    return fs, bindir, home, state, env


def run(script, *args, env=None, stdin=""):
    return subprocess.run(["bash", script, "--on-thor"] + list(args), capture_output=True, text=True, env=env, input=stdin, timeout=60)


def test_the_three_scripts_are_there():
    assert sorted(os.listdir(LINUX)) == ["install.sh", "uninstall_pc.sh", "uninstall_thor.sh", "verify_thor_uninstalled.sh"]
    for s in (UN_THOR, UN_PC, VERIFY):
        assert subprocess.run(["bash", "-n", s]).returncode == 0 and os.access(s, os.X_OK), s
        p = subprocess.run(["bash", s, "--help"], capture_output=True, text=True)
        assert p.returncode == 0 and os.path.basename(s) in p.stdout and "====" not in p.stdout.splitlines()[0]
    text = open(VERIFY).read()
    assert "IT ONLY READS" in text                                    # the check never changes a Thor: nothing in it removes, stops, starts or installs
    code = "\n".join(l for l in text.splitlines() if not l.lstrip().startswith("#"))
    for word in ("rm -", "systemctl stop", "systemctl start nvfancontrol 2", "apt-get", "pkill", "kill ", "sudo -v", "scp ", " tee "):
        assert word not in code, word
    assert "sudo -n -l" in code and "tegrastats --" not in code
    for s in (UN_THOR, UN_PC, VERIFY):                                # a question is answered where the script was started, never from another terminal
        assert "/dev/tty" not in open(s).read() and "pgrep -f" not in open(s).read(), s


def test_a_thor_is_uninstalled_and_verified(tmp_path):
    """The whole round on a stand-in Thor: verified as installed, checked, uninstalled, verified as uninstalled."""
    fs, bindir, home, state, env = thor(tmp_path, held=True)
    p = run(VERIFY, env=env)
    assert p.returncode == 1 and "THOR IS NOT UNINSTALLED" in p.stdout and "7 item(s) marked" in p.stdout, p.stdout
    for piece in ("the fan helper ", "the fan helper's sudo rule", "a fan held by hand", "gpu-burn", "stress-ng", "what the setup left in /tmp"):
        assert any(piece in l and "STILL THERE" in l for l in p.stdout.splitlines()), piece
    assert "nvfancontrol is not active" in p.stdout and "CUDA (part of the Thor's system)" in p.stdout and "there: %s" % (bindir / "nvcc") in p.stdout
    before = sorted(str(x) for x in tmp_path.rglob("*"))
    p = run(UN_THOR, "--check", env=env)                               # check only: the list, and nothing changed
    assert p.returncode == 0 and "check only: nothing is changed" in p.stdout and "Check only: nothing was removed." in p.stdout
    assert "a fan held by hand" in p.stdout and "gpu-burn.old.1" in p.stdout and "choose what is removed" not in p.stdout
    assert "CUDA                          never removed" in p.stdout and "the build tools               never removed" in p.stdout
    assert sorted(str(x) for x in tmp_path.rglob("*")) == before and not (state / "apt").exists()
    p = run(UN_THOR, env=env, stdin="\n\n\nno\n")                     # every part chosen, but anything except "yes" at the end: nothing is removed
    assert p.returncode == 3 and "Nothing was removed." in p.stdout and (fs / "usr/local/sbin/thor_fan").exists()
    # 0.1.34: it asks about each part, because other programs on a Thor may use some of them. Enter takes the answer in
    # capitals. 0.1.36: CUDA is not among them. It came with the Thor's system, other programs use it, and it is never removed.
    for q in ("The fan helper and its sudo rule (only this tool uses them)? [Y/n]", "gpu-burn in ~/gpu-burn (built by this tool's setup)? [Y/n]",
              "stress-ng, the package (other programs or people on this Thor may use it)? [Y/n]",
              "CUDA and the build tools (build-essential, make, git) are never removed."):
        assert q in p.stdout, q
    assert "CUDA compiler" not in p.stdout and "[y/N]" not in p.stdout
    p = run(UN_THOR, env=env, stdin="y\ny\nn\nyes\n")                 # stress-ng is kept: someone else uses it
    assert p.returncode == 0 and "Removed from this Thor, as chosen." in p.stdout, p.stdout + p.stderr
    assert (bindir / "stress-ng").exists() and (bindir / "nvcc").exists() and not (state / "apt").exists()
    assert not (fs / "usr/local/sbin/thor_fan").exists() and not (fs / "etc/sudoers.d/thor_fan").exists() and not (fs / "run/thor_fan.pid").exists()
    assert not (home / "gpu-burn").exists() and not (home / "gpu-burn.old.1").exists() and sorted(os.listdir(fs / "tmp")) == []
    assert (state / "nvfancontrol").read_text().strip() == "active"                                               # the fan is the Thor's again
    assert "stress-ng                     kept, as chosen" in p.stdout and "Check it:   bash install/linux/verify_thor_uninstalled.sh --keep-stress-ng\n" in p.stdout
    assert (home / "keep_me.txt").exists() and (bindir / "tegrastats").exists()                                   # nothing else was touched
    p = run(VERIFY, env=env)                                           # judged without the choice: stress-ng is still there
    assert p.returncode == 1 and "1 item(s) marked" in p.stdout
    p = run(VERIFY, "--keep-stress-ng", env=env)                       # judged with it
    assert p.returncode == 0 and "THOR IS UNINSTALLED" in p.stdout and "except what was kept on purpose: stress-ng" in p.stdout and "kept on purpose: " in p.stdout
    p = run(UN_THOR, env=env, stdin="\nyes\n")                         # now stress-ng too (the only part left to ask about)
    assert p.returncode == 0 and (state / "apt").read_text().strip() == "apt-get remove -y stress-ng" and not (bindir / "stress-ng").exists()
    assert "Check it:   bash install/linux/verify_thor_uninstalled.sh\n" in p.stdout and (bindir / "nvcc").exists()
    p = run(VERIFY, env=env)
    assert p.returncode == 0 and "nothing of the Thor Stress Test Monitor is left on it" in p.stdout and "STILL THERE" not in p.stdout and "nvfancontrol is active" in p.stdout, p.stdout
    p = run(UN_THOR, env=env)                                          # again: nothing to do, nothing asked
    assert p.returncode == 0 and "nothing of the Thor Stress Test Monitor is on this Thor" in p.stdout and "(CUDA is there and stays: " in p.stdout
    for script in (UN_THOR, VERIFY):                                   # the old option says why it is gone, and nothing happens
        p = run(script, "--cuda", env=env)
        assert p.returncode == 2 and "--cuda is no longer an option" in p.stdout and (bindir / "nvcc").exists()
    assert (state / "apt").read_text().strip() == "apt-get remove -y stress-ng"                                   # CUDA was never touched
    # a Thor whose CUDA lost its holding package (what 0.1.34's CUDA option did): the check says so and how to put it back
    (state / "no_cuda_dev").write_text("")
    p = run(VERIFY, env=env)
    assert p.returncode == 0 and "the package nvidia-cuda-dev" in p.stdout and "sudo apt install -y nvidia-cuda-dev" in p.stdout


def test_the_choices_without_the_questions(tmp_path):
    """--yes asks nothing: the tool's own parts go, the CUDA compiler and the build tools stay. The --keep options choose otherwise."""
    fs, bindir, home, state, env = thor(tmp_path / "a")
    p = run(UN_THOR, "--yes", env=env)
    assert p.returncode == 0 and "choose what is removed" not in p.stdout and not (home / "gpu-burn").exists() and not (bindir / "stress-ng").exists()
    assert (bindir / "nvcc").exists() and "CUDA                          never removed" in p.stdout and "never removed (build-essential, make, git" in p.stdout
    fs, bindir, home, state, env = thor(tmp_path / "b", held=True)
    p = run(UN_THOR, "--yes", "--keep-gpu-burn", "--keep-fan", env=env)
    assert p.returncode == 0 and (home / "gpu-burn" / "gpu_burn").exists() and (fs / "usr/local/sbin/thor_fan").exists() and (fs / "etc/sudoers.d/thor_fan").exists()
    assert (state / "thor-fan-hold").read_text().strip() == "active" and not (bindir / "stress-ng").exists()      # a kept fan helper keeps holding the fan
    assert "verify_thor_uninstalled.sh --keep-fan --keep-gpu-burn\n" in p.stdout
    assert run(VERIFY, env=env).returncode == 1
    p = run(VERIFY, "--keep-fan", "--keep-gpu-burn", env=env)
    assert p.returncode == 0 and "except what was kept on purpose: the fan helper, the fan helper's sudo rule, a fan held by hand, gpu-burn" in p.stdout
    assert "the fan helper was kept and may be holding the fan" in p.stdout
    fs, bindir, home, state, env = thor(tmp_path / "d")                # everything declined: nothing to remove but the setup's files in /tmp
    p = run(UN_THOR, env=env, stdin="n\nn\nn\nyes\n")
    assert p.returncode == 0 and (bindir / "stress-ng").exists() and (home / "gpu-burn").exists() and (fs / "usr/local/sbin/thor_fan").exists() and not (state / "apt").exists()


def test_a_test_in_progress_is_never_interrupted(tmp_path):
    """stress-ng, gpu_burn or tegrastats running on the Thor is a test in progress: the uninstall refuses, whatever was answered."""
    for running in (["stress-ng"], ["gpu_burn"], ["tegrastats"]):
        fs, bindir, home, state, env = thor(tmp_path / running[0], running=running)
        before = sorted(str(x) for x in (tmp_path / running[0]).rglob("*"))
        p = run(UN_THOR, "--yes", env=env)
        assert p.returncode == 1 and "A TEST IS IN PROGRESS ON THIS THOR" in p.stdout and "nothing was removed" in p.stdout, p.stdout
        assert sorted(str(x) for x in (tmp_path / running[0]).rglob("*")) == before and not (state / "apt").exists()
        p = run(VERIFY, env=env)                                       # the check may run during a test: it only reads
        assert p.returncode == 1 and sorted(str(x) for x in (tmp_path / running[0]).rglob("*")) == before
        assert ("a test is in progress" in p.stdout) == (running[0] != "tegrastats") and ("a Monitor is recording" in p.stdout) == (running[0] == "tegrastats")
    p = run(UN_THOR, "--yes", "--force", env=env)                      # --force is the only way past it
    assert p.returncode == 0 and not (home / "gpu-burn").exists()


def test_from_the_pc_a_safe_test_copy_only_reports():
    """From a PC the script goes to the Thor by ssh; in a folder marked SAFE_TEST_COPY it turns itself into --check first."""
    text = open(UN_THOR).read()
    assert 'if [ -e "$ROOT/SAFE_TEST_COPY" ] && [ -z "$CHECK" ]; then' in text and "Only reporting; nothing is removed." in text
    assert text.index("SAFE_TEST_COPY\" ] && [ -z") < text.index("scp -q") and 'bash -s -- $FLAGS --check' in text        # a check writes nothing on the Thor
    p = subprocess.run(["bash", UN_THOR, "not an address"], capture_output=True, text=True, env=dict(os.environ, PATH="/usr/bin:/bin"))
    assert p.returncode == 1 and "is not an account@address" in p.stdout


def pc(tmp_path):
    root, home = tmp_path / "thor_perf_test", tmp_path / "home"
    for d in ("src/__pycache__", "simulation/__pycache__", "venv/bin", "venv/lib/__pycache__", "install_logs", "perf_data", "test_results", "status_logs", ".pytest_cache"):
        (root / d).mkdir(parents=True)
    (root / "run_thor_monitor.py").write_text("x"); (root / "src/tegra.py").write_text("x"); (root / "perf_data/run.csv").write_text("x")
    (root / "thor_monitor_settings.json").write_text(json.dumps({"thor_ip": "10.42.0.77", "thor_user": "apptronik"}))
    (home / "Desktop").mkdir(parents=True); (home / ".local/share/applications").mkdir(parents=True); (home / ".ssh").mkdir()
    (home / ".ssh/id_ed25519").write_text("key")
    entry = "[Desktop Entry]\nName=Thor Stress Test Monitor\nPath=%s\n"
    (home / "Desktop/thor-stress-test-monitor.desktop").write_text(entry % root)
    (home / ".local/share/applications/thor-stress-test-monitor.desktop").write_text(entry % "/somewhere/else/thor_perf_test")
    env = dict(os.environ, HOME=str(home), THOR_PC_ROOT=str(root))
    env.pop("VIRTUAL_ENV", None)
    return root, home, env


def test_the_pc_is_uninstalled(tmp_path):
    root, home, env = pc(tmp_path)
    go = lambda *a, stdin="": subprocess.run(["bash", UN_PC] + list(a), capture_output=True, text=True, env=env, input=stdin, timeout=60)
    before = sorted(str(x) for x in tmp_path.rglob("*"))
    p = go("--check")
    assert p.returncode == 0 and "Check only: nothing was removed." in p.stdout and sorted(str(x) for x in tmp_path.rglob("*")) == before
    assert "(it starts the tool from another folder)" in p.stdout and "(--data removes it too)" in p.stdout and "venv/lib/__pycache__" not in p.stdout
    assert go(stdin="\n").returncode == 3 and (root / "venv").exists()
    p = go(stdin="yes\n")
    assert p.returncode == 0 and "The installation is off this computer." in p.stdout, p.stdout + p.stderr
    assert sorted(os.listdir(root)) == ["perf_data", "run_thor_monitor.py", "simulation", "src", "status_logs", "test_results"]     # the data and the tool stay
    assert os.listdir(root / "src") == ["tegra.py"] and (root / "perf_data/run.csv").exists()
    assert not (home / "Desktop/thor-stress-test-monitor.desktop").exists()                       # this folder's icon is gone ...
    assert (home / ".local/share/applications/thor-stress-test-monitor.desktop").exists()         # ... another folder's is not this script's to remove
    assert (home / ".ssh/id_ed25519").exists()
    p = go()
    assert p.returncode == 0 and "nothing: the installer's parts are not here" in p.stdout
    p = go("--data", "--yes")
    assert p.returncode == 0 and sorted(os.listdir(root)) == ["run_thor_monitor.py", "simulation", "src"]
    # a safe test copy only reports, whatever is asked
    root, home, env = pc(tmp_path / "safe")
    (root / "SAFE_TEST_COPY").write_text("")
    p = subprocess.run(["bash", UN_PC, "--yes", "--data"], capture_output=True, text=True, env=env)
    assert p.returncode == 0 and "SAFE TEST COPY" in p.stdout and (root / "venv").exists() and (home / "Desktop/thor-stress-test-monitor.desktop").exists()
    # not the tool's folder: refused
    p = subprocess.run(["bash", UN_PC, "--yes"], capture_output=True, text=True, env=dict(env, THOR_PC_ROOT=str(tmp_path)))
    assert p.returncode == 1 and "is not the tool's folder" in p.stdout


def test_a_running_monitor_is_never_removed_under(tmp_path):
    """A Monitor running from the folder (a test may be in progress): the PC uninstall refuses."""
    root, home, env = pc(tmp_path)
    (root / "run_thor_monitor.py").write_text("import time\ntime.sleep(30)\n")
    proc = subprocess.Popen(["python3", "run_thor_monitor.py"], cwd=str(root))
    try:
        import time
        for _ in range(50):                                             # until the process shows its command line
            if b"run_thor_monitor.py" in open("/proc/%d/cmdline" % proc.pid, "rb").read():
                break
            time.sleep(0.1)
        p = subprocess.run(["bash", UN_PC, "--yes"], capture_output=True, text=True, env=env)
        seen = "pid %d  cmdline %r  cwd %r  root %r" % (proc.pid, open("/proc/%d/cmdline" % proc.pid, "rb").read(), os.readlink("/proc/%d/cwd" % proc.pid), str(root))
        assert p.returncode == 1 and "RUNNING FROM THIS FOLDER" in p.stdout and "nothing was removed" in p.stdout and (root / "venv").exists(), p.stdout + p.stderr + seen
        assert ("pid %d: " % proc.pid) in p.stdout
        p = subprocess.run(["bash", UN_PC, "--check"], capture_output=True, text=True, env=env)       # a check says so too, and still changes nothing
        assert p.returncode == 0 and "RUNNING FROM THIS FOLDER" in p.stdout and (root / "venv").exists()
    finally:
        proc.kill(); proc.wait()


def test_every_part_is_asked_about_on_a_thor_without_old_builds(tmp_path):
    """On the real Thor (0.1.35) the gpu-burn question was skipped, because there was no ~/gpu-burn.old.* folder beside ~/gpu-burn;
    gpu-burn was then removed without having been asked about."""
    import shutil
    fs, bindir, home, state, env = thor(tmp_path)
    shutil.rmtree(home / "gpu-burn.old.1")
    for n in os.listdir(fs / "tmp"):
        os.remove(fs / "tmp" / n)                                          # (and nothing left in /tmp either)
    p = run(UN_THOR, env=env, stdin="y\nn\ny\nyes\n")                   # fan yes, gpu-burn NO, stress-ng yes
    assert p.returncode == 0 and "gpu-burn in ~/gpu-burn (built by this tool's setup)? [Y/n]" in p.stdout, p.stdout + p.stderr
    assert (home / "gpu-burn" / "gpu_burn").exists() and not (bindir / "stress-ng").exists() and not (fs / "usr/local/sbin/thor_fan").exists()
    assert "gpu-burn (~/gpu-burn)         kept, as chosen" in p.stdout and "verify_thor_uninstalled.sh --keep-gpu-burn\n" in p.stdout
