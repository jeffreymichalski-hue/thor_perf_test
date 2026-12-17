"""The Thor Stress Test Monitor window: the Thor's temperatures, power and load plotted live on this PC while a stress test runs.

Built like AxonDrive's Monitor page so it can be merged into it later: the banner (logo, title, running figure), the row under it
with the name, version and the big red stop button, one toolbar of icon buttons with their captions, the signal list on the left and
the chart on the right, and a note at the right of the toolbar after every save.

Rules carried over from AxonDrive (the Tk build on AL-0427): only this file's timer touches the display; the link's threads hand
their results over through a queue; no window is opened and the idle queue is never drained while a recording or a test is running.
"""
import argparse
import math
import os
import sys
import time
import tkinter as tk
from datetime import datetime
from tkinter import ttk

from . import SAFE_MARK, __version__, safe_test_copy
from . import limits as LM
from . import tegra as TG
from . import theme as T
from .thor_chart import ThermalChart, color_of, fmt_t
import subprocess

from .thorlink import (DUTY_KINDS, DUTY_MAX, DUTY_MIN, DUTY_PERIOD_MS, FAN_HELPER_VERSION, SimLink, ThorLink, clamp_duty, is_local, parse_fan_state,
                       setup_gaps)

try:
    from PIL import Image, ImageTk
    from . import banner as BN
except ImportError:                                  # no Pillow: no banner picture, everything else works
    Image = ImageTk = BN = None

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "perf_data")
STATUS_DIR = os.path.join(ROOT, "status_logs")
MAX_MINUTES = 43200.0                                   # the longest test time a box accepts: 30 days (it was 4 hours up to 0.1.24)
MAX_TEST_SAMPLES = 200000                               # a test that would record more than this is not started: a longer sample interval first
CHECKPOINT_S = 600.0                                    # a running test's data is written to test_results this often, against a crash
CHECKPOINT_LONG_S = 3600.0                              # ... and this often in a test asked to run more than 6 hours
RESULTS_DIR = os.path.join(ROOT, "test_results")        # one report and one data file per test, written when the test ends
RESULT_COLORS = {"PASS": "#6FC58B", "FAIL": "#E85555", "ABORTED": "#F2A03D"}       # the result panel, as AxonDrive's and AESCANS'
TEST_KEYS = (("arm", "ARM"), ("gpu", "GPU"), ("mem", "Memory"), ("all", "Full"))      # the four stress buttons
ALL_KINDS = ("arm", "gpu", "mem")                                 # what Full stress runs together
DEFAULT_MINUTES = {"arm": 10.0, "gpu": 5.0, "mem": 5.0, "all": 5.0}   # the test times of a new install (Settings changes them): new loads start short
DEFAULTS_REV = 2                                                  # 2: GPU and All start at 5 min (0.1.5 shipped 30)
POWER_AVG_S = 10                                                  # the running average of the input power above the plot, seconds
DEFAULT_IP = "10.42.0.55"                     # the Thor on the PC's shared Ethernet link
DEFAULT_USER = "apptronik"
DEFAULT_HOST = "%s@%s" % (DEFAULT_USER, DEFAULT_IP)
TICK_MS = 250
MIN_WINDOW_S = 20.0


def split_host(text, user=DEFAULT_USER):
    """An ssh address as (user, address): "user@address", or the address alone with the user given."""
    text = (text or "").strip()
    if "@" in text:
        u, _, a = text.partition("@")
        return (u.strip() or user), a.strip()
    return user, text


def valid_address(text):
    """An IP address or a host name: something ssh can be given (no spaces, no option-like or shell characters)."""
    import re
    return bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.:_-]*", text or ""))


def data_dir():
    os.makedirs(DATA_DIR, exist_ok=True)
    return DATA_DIR


def result_name(rec, when=None, suffix=""):
    """thor_thermal_<date>_<time>_<tests>.csv: the tests in the record name the file (baseline when there is none)."""
    tests = []
    for t, _, _ in rec.periods():
        if t not in tests:
            tests.append(t)
    tag = "_".join(t.replace("+", "_") for t in tests) or "baseline"
    return "thor_thermal_%s_%s%s.csv" % ((when or datetime.now()).strftime("%Y%m%d_%H%M%S"), tag, suffix)


class ThorMonitor(tk.Tk):
    def __init__(self, simulate=False, host=None, sim_speed=1.0):
        super().__init__()
        T.apply(self)
        T.button_styles(self)
        self.simulate = simulate
        self.title("Thor Stress Test Monitor %s%s" % (__version__, "  -  SIMULATED THOR" if simulate else ""))
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        gw, gh = max(1000, min(1700, sw - 120)), max(700, min(1050, sh - 120))
        self.geometry("%dx%d+%d+%d" % (gw, gh, 60, 40))
        self.minsize(1000, 700)
        self.settings = T.load_settings()
        self.sim_speed = sim_speed
        self.link = None
        self.rec = TG.Record()
        self.info = None                         # the Thor's answers at connect (thorlink.parse_check)
        self.limits = LM.load()                  # the pass / fail limits, from test_limits.json (read once, here)
        self.trip_c = float(self.limits["tj_pass_max_c"])     # the pass limit of tj: a test's peak must stay below it
        self.thor_trip_c = None                  # the first trip point the Thor itself reports, for comparison
        self.recording = False                   # the statistics stream is asked for
        self.t_last_line = 0.0
        self.pending_events = []                 # events waiting for the next sample
        self.test_ends = {}                      # kind -> PC time its load is due to end
        self.tripped = False                     # the over-temperature stop has fired for the loads running
        self.fan = {}                            # the newest fan and board readings (fan_rpm, fan_pct, nvme_c, board_c, ...); they join the next sample
        self.plot_running = True
        self.window_s = None                     # the X window (s); None: the whole record ("Fit")
        self.end_offset = 0.0                    # how far the right edge is behind the newest sample (s)
        self.frozen_newest = None                # the newest time shown while the plot is paused
        self.dirty = True
        self.vars = {}                           # signal -> BooleanVar: ticked = plotted
        self.rows = {}                           # signal -> (now label, peak label)
        self._names_key = None
        self._confirm = (None, 0.0)
        self._summary_at = 0.0
        self._icons = {}
        self.log_lines = []                      # the status log's lines (the box shows them; Save and Copy all use them)
        self.test_total = {}                     # kind -> the test time asked for (s), for the countdown's bar
        self.closing = False
        self.unit = "F" if str(self.settings.get("temp_unit", "C")).upper().startswith("F") else "C"
        self.page_mode = "monitor"               # what the page shows: "monitor", "help" or "settings"
        self.help_pane = None                    # built the first time Help is pressed
        self._build()
        self._set_buttons()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.log("Thor Stress Test Monitor %s%s. Results are saved in %s" % (__version__, " (simulated Thor)" if simulate else "", DATA_DIR))
        self.log("each test's report and data are written into %s" % RESULTS_DIR)
        self.log("pass / fail limits from %s: tj passes under %g C, the loads stop at %g C" % (self.limits.source, self.trip_c, self.stop_c()))
        for p in self.limits.problems:                            # a limits file that could not be used as written is said at once
            self.note("limits file: %s" % p, T.BAD)
        if host and not simulate:                                 # --host on the command line: for this run and remembered
            u, a = split_host(host, self.var_user.get())
            self.var_user.set(u)
            self.var_ip.set(a)
            self._thor_changed(quiet=True)
        self.after(TICK_MS, self._tick)

    # ------------------------------------------------------------------ building
    def _asset(self, name):
        return os.path.join(ROOT, "images", name)

    def _icon(self, name):
        if name not in self._icons:
            try:
                self._icons[name] = tk.PhotoImage(file=self._asset("icon_%s.png" % name))
            except tk.TclError:
                self._icons[name] = None
        return self._icons[name]

    def _ibutton(self, parent, key, icon, text, cmd, style="TButton"):
        """An icon button with its caption underneath, as AxonDrive's (the icon and caption of a toggle change: _set_ibutton)."""
        f = ttk.Frame(parent)
        img = self._icon(icon)
        b = ttk.Button(f, image=img, text=("" if img else text), command=cmd, style=style, width=3 if img else 9)
        b.pack()
        lbl = ttk.Label(f, text=text, font=("TkDefaultFont", 7))
        lbl.pack()
        self.ibuttons[key] = (b, lbl, img)
        return f

    def _set_ibutton(self, key, icon, text, style=None):
        b, lbl, _ = self.ibuttons[key]
        if getattr(b, "_shown", None) == (icon, text, style):
            return
        img = self._icon(icon)
        b.configure(image=img, text=("" if img else text))
        lbl.configure(text=text)
        if style:
            b.configure(style=style)
        b._shown = (icon, text, style)
        self.ibuttons[key] = (b, lbl, img)

    def _build(self):
        self.ibuttons = {}
        # the banner: logo, title, running figure, scaled to the window's width; the readouts sit on it under the title
        self.banner_img = None
        self._banner_w = 0
        self.lbl_banner = tk.Label(self, bg=T.BANNER_BG, bd=0)
        self.lbl_banner.pack(fill="x", side="top")
        self.banner_info = tk.Frame(self.lbl_banner, bg=T.BANNER_BG, bd=0, highlightthickness=0)
        self.lbl_info = tk.Label(self.banner_info, text="", bg=T.BANNER_BG, fg=T.MUTED, font=("TkFixedFont", 9), bd=0, padx=0, pady=0)
        self.lbl_info.pack(side="left")
        self.bind("<Configure>", self._on_configure)
        self._apply_banner(max(1000, self.winfo_width()))
        # the row under the banner: name, version, link status, and the stop button where AxonDrive has its E-STOP
        top = ttk.Frame(self, padding=6)
        top.pack(fill="x")
        ttk.Label(top, text="Thor Monitor", style="Big.TLabel").pack(side="left")
        ttk.Label(top, text="v%s" % __version__, foreground=T.MUTED, font=("TkDefaultFont", 9)).pack(side="left", padx=(4, 0), pady=(3, 0))
        self.lbl_link = ttk.Label(top, text="not connected", foreground=T.MUTED)
        self.lbl_link.pack(side="left", padx=14)
        # the Thor setup: shown when the Thor does not answer or is not set up for every test (a new Thor on this computer)
        self.btn_thor_setup = ttk.Button(top, text="Set up this Thor ...", style="Green.TButton", width=20, command=self._thor_setup)
        self.thor_setup_shown = False
        self.thor_setup_proc = None              # the Thor setup's own process while it runs
        self.setup_gaps = []                     # what the Thor that answered still lacks
        self.btn_stop_big = ttk.Button(top, text="STOP TEST", style="Estop.TButton", command=self._stop_test, width=11)
        self.btn_stop_big.pack(side="right")
        self.lbl_state = ttk.Label(top, text="IDLE", font=("TkDefaultFont", 11, "bold"), foreground=T.MUTED)
        self.lbl_state.pack(side="right", padx=10)
        page = ttk.Frame(self, padding=(8, 2, 8, 6))
        page.pack(fill="both", expand=True)
        # the toolbar
        row = ttk.Frame(page)
        row.pack(anchor="w", fill="x")
        self._ibutton(row, "rec", "record", "Start baseline", self._toggle_record, "Green.TButton").pack(side="left", padx=3)
        self._ibutton(row, "arm", "stress_arm", "ARM stress", lambda: self._start_test("arm")).pack(side="left", padx=(10, 3))
        self._ibutton(row, "gpu", "stress_gpu", "GPU stress", lambda: self._start_test("gpu")).pack(side="left", padx=3)
        self._ibutton(row, "mem", "stress_mem", "Memory stress", lambda: self._start_test("mem")).pack(side="left", padx=3)
        self._ibutton(row, "all", "stress_all", "Full stress", lambda: self._start_test("all")).pack(side="left", padx=3)
        self._ibutton(row, "stop", "stop", "Stop test", self._stop_test, "Red.TButton").pack(side="left", padx=3)
        self._ibutton(row, "run", "pause", "Pause plot", self._toggle_plot).pack(side="left", padx=(14, 3))
        self._ibutton(row, "newest", "newest", "Newest", self._go_live).pack(side="left", padx=3)
        self._ibutton(row, "zoom_in", "zoom_in", "Zoom in", lambda: self._zoom(0.5)).pack(side="left", padx=3)
        self._ibutton(row, "zoom_out", "zoom_out", "Zoom out", lambda: self._zoom(2.0)).pack(side="left", padx=3)
        self._ibutton(row, "fit", "auto_zoom", "Fit plot", self._fit, "Green.TButton").pack(side="left", padx=3)
        self._ibutton(row, "clear", "clear", "Clear plot", self._clear).pack(side="left", padx=(14, 3))
        self._ibutton(row, "save", "save", "Save results", self._save, "Green.TButton").pack(side="left", padx=3)
        self._ibutton(row, "load", "load_track", "Load CSV", self._load).pack(side="left", padx=3)
        self._ibutton(row, "settings", "cfg", "Settings", lambda: self._show_page("settings")).pack(side="left", padx=(14, 3))
        self._ibutton(row, "help", "help", "Help", lambda: self._show_page("help")).pack(side="left", padx=3)
        self.bind("<F1>", lambda e: self._show_page("help", toggle=False))
        self.lbl_status = ttk.Label(row, text="", foreground=T.MUTED)        # the note at the right of the buttons (saved ..., cleared ...)
        self.lbl_status.pack(side="left", padx=12)
        # the settings of a run
        self.page = page
        srow = ttk.Frame(page)
        self.srow = srow
        srow.pack(anchor="w", fill="x", pady=(6, 0))
        s = self.settings
        old_user, old_ip = split_host(str(s.get("host", "")))     # the setting of 0.1.2 and earlier: "user@address"
        self.var_ip = tk.StringVar(value=str(s.get("thor_ip") or old_ip or DEFAULT_IP))
        self.var_user = tk.StringVar(value=str(s.get("thor_user") or old_user or DEFAULT_USER))
        self.var_host = tk.StringVar(value="%s@%s" % (self.var_user.get(), self.var_ip.get()))     # what ssh is given; set in Settings
        saved = s.get("default_minutes") if isinstance(s.get("default_minutes"), dict) else {}
        if "arm" not in saved and "test_minutes" in s:            # the single box of 0.1.4 and earlier becomes the ARM default
            saved = dict(saved, arm=s["test_minutes"])
        if s.get("defaults_rev", 1) < DEFAULTS_REV and saved.get("gpu") == 30 and saved.get("all") == 30:
            saved = {"arm": saved.get("arm", DEFAULT_MINUTES["arm"])}     # the 30 min GPU / All defaults 0.1.5 wrote: back to the short ones
        self.defaults_min = {}
        for k, _ in TEST_KEYS:
            try:
                self.defaults_min[k] = min(MAX_MINUTES, max(0.5, float(saved.get(k, DEFAULT_MINUTES[k]))))
            except (TypeError, ValueError):
                self.defaults_min[k] = DEFAULT_MINUTES[k]
        self.run = None                          # the test running now: what was asked, when, and its verdict once something decides it
        self.last_run = None                     # the test that ended last: its figures, its report, its data (the result panel shows it)
        self.result_panel = None                 # the PASS / FAIL / ABORTED panel while it is up
        self.result_chart = None
        self.bind("<Escape>", lambda e: self._hide_result(), add="+")
        self.var_fan_tests = tk.BooleanVar(value=bool(s.get("fan_in_tests", False)))    # Settings: the fan by hand for the length of each test
        self.sample_s_now = 1.0                  # the sample interval of the recording that is running
        self._recheck_at = None                  # when to ask a Thor that did not answer again
        self.fan_helper = None                   # the version of the helper on the Thor, once it has answered
        self.fan_mode = None                     # how the fan was last set from here: None (not touched), "auto" or a percentage
        self.var_fan = tk.StringVar(value="%g" % self._fan_clamp(s.get("fan_pct", 100)))           # Settings: the fan speed to set by hand
        # Settings: how much of the time the ARM and the GPU load run (the duty cycle, 10 to 100 %; 100: the whole time, as before)
        self.var_duty = {"arm": tk.IntVar(value=clamp_duty(s.get("cpu_duty_pct", 100))), "gpu": tk.IntVar(value=clamp_duty(s.get("gpu_duty_pct", 100)))}
        self.var_def = {k: tk.StringVar(value="%g" % v) for k, v in self.defaults_min.items()}     # Settings: the defaults
        self.var_min = {k: tk.StringVar(value="%g" % v) for k, v in self.defaults_min.items()}     # this run: start at the defaults
        self.var_interval = tk.StringVar(value=str(s.get("sample_s", 1)))
        try:
            stop0 = float(s.get("stop_c", self.limits.stop_default_c()))
        except (TypeError, ValueError):
            stop0 = self.limits.stop_default_c()
        stop0 = min(self.limits.stop_max_c(), max(50.0, stop0))    # never above the limits file's highest allowed
        self.var_stop_c = tk.StringVar(value="%g" % round(TG.to_unit(stop0, self.unit), 1))   # shown in the display unit
        ttk.Label(srow, text="Thor").pack(side="left")
        ttk.Label(srow, textvariable=self.var_host, foreground=T.ACCENT).pack(side="left", padx=(4, 12))     # changed in Settings
        ttk.Label(srow, text="Test time (min)").pack(side="left")
        for k, name in TEST_KEYS:                                  # a box per stress button; they start at the Settings defaults
            ttk.Label(srow, text=name, foreground=T.MUTED).pack(side="left", padx=(6, 2))
            ttk.Entry(srow, textvariable=self.var_min[k], width=4, justify="center").pack(side="left")
        ttk.Label(srow, text="").pack(side="left", padx=5)
        ttk.Label(srow, text="Sample every (s)").pack(side="left")
        self.ent_interval = ttk.Entry(srow, textvariable=self.var_interval, width=5, justify="center")
        self.ent_interval.pack(side="left", padx=(4, 12))
        self.lbl_stop_unit = ttk.Label(srow, text="Stop the loads at tj (%s)" % TG.UNITS[self.unit])
        self.lbl_stop_unit.pack(side="left")
        ttk.Entry(srow, textvariable=self.var_stop_c, width=5, justify="center").pack(side="left", padx=(4, 12))
        self.lbl_thor = ttk.Label(srow, text="", foreground=T.MUTED)
        self.lbl_thor.pack(side="left", padx=4)
        if self.simulate:
            self.var_host.set("simulated Thor")
        self.lbl_values = ttk.Label(page, text="", font=("TkFixedFont", 9), justify="left")
        self.lbl_values.pack(anchor="w", pady=(6, 2))
        # the body: the signal list | the chart
        body = ttk.Frame(page)
        self.body = body                                          # packed last (_pack_monitor): the log and the tests keep their height
        self.split = tk.PanedWindow(body, orient="horizontal", sashwidth=8, sashrelief="raised", bd=0)
        self.split.pack(fill="both", expand=True)
        self.left = ttk.Frame(self.split, width=290)
        self.split.add(self.left, minsize=200, width=290, stretch="never")
        ttk.Label(self.left, text="Signals", font=("TkDefaultFont", 9, "bold")).pack(anchor="w", padx=4, pady=(2, 0))
        ttk.Label(self.left, text="ticked: plotted; a heading's name folds its group     now    peak", foreground=T.MUTED, font=("TkDefaultFont", 8)).pack(anchor="w", padx=4)
        # the signal list scrolls: a canvas holding the frame of groups, with its scrollbar. Each group's heading folds it.
        box = ttk.Frame(self.left)
        box.pack(fill="both", expand=True, padx=(4, 0), pady=(4, 0))
        self.sig_canvas = tk.Canvas(box, height=120, bg=T.BG, highlightthickness=0, bd=0)
        self.sig_sb = ttk.Scrollbar(box, orient="vertical", command=self.sig_canvas.yview)
        self.sig_canvas.configure(yscrollcommand=self.sig_sb.set)
        self.sig_sb.pack(side="right", fill="y")
        self.sig_canvas.pack(side="left", fill="both", expand=True)
        self.sig_frame = ttk.Frame(self.sig_canvas)
        self._sig_win = self.sig_canvas.create_window(0, 0, window=self.sig_frame, anchor="nw")
        self.sig_frame.bind("<Configure>", lambda e: self.sig_canvas.configure(scrollregion=self.sig_canvas.bbox("all")))
        self.sig_canvas.bind("<Configure>", lambda e: self.sig_canvas.itemconfigure(self._sig_win, width=e.width))
        self._wheel(self.sig_canvas)
        self._wheel(self.sig_frame)
        self.collapsed = set(g for g in self.settings.get("collapsed_groups", []) if isinstance(g, str))     # the groups folded
        off = set(self.settings.get("hidden_groups", []))
        self.group_on = {g: tk.BooleanVar(value=g not in off) for g, _ in TG.GROUPS}     # a group's tick: its band is on the plot
        # the time remaining of the test, large, in a frame of its own under the signal list
        cd = ttk.LabelFrame(self.left, text="Time remaining", padding=(10, 4))
        cd.pack(fill="x", padx=4, pady=(12, 4))
        self.lbl_count = tk.Label(cd, text="--:--", font=("TkFixedFont", 40, "bold"), bg=T.BG, fg=T.MUTED, bd=0)
        self.lbl_count.pack(anchor="center")
        self.bar_count = ttk.Progressbar(cd, orient="horizontal", mode="determinate", maximum=1000)
        self.bar_count.pack(fill="x", pady=(2, 4))
        self.lbl_count_sub = ttk.Label(cd, text="no test running", foreground=T.MUTED)
        self.lbl_count_sub.pack(anchor="center")
        mid = ttk.Frame(self.split)
        self.chart = ThermalChart(mid, width=900, height=440)
        self.chart.on_change = self._mark_dirty
        self.chart.pack(fill="both", expand=True)
        for ev, f in (("<Button-4>", 0.5), ("<Button-5>", 2.0)):
            self.chart.bind(ev, lambda e, f=f: self._zoom(f))
        self.chart.bind("<MouseWheel>", lambda e: self._zoom(0.5 if e.delta > 0 else 2.0))
        self.xscroll = ttk.Scrollbar(mid, orient="horizontal", command=self._xscroll)
        self.xscroll.pack(fill="x")
        self.split.add(mid, minsize=400, stretch="always")
        # the results of the tests in the record
        cols = (("test", "Test", 150), ("start", "Started", 90), ("min", "Minutes", 62), ("base", "Idle %s", 62), ("peak", "Peak %s", 62),
                ("hot", "Hottest", 70), ("final", "Final min %s", 86), ("margin", "Margin %s", 72), ("vin", "Input W avg / peak", 130),
                ("cool", "Cool-down", 80), ("result", "Result", 150))
        self.table_cols = cols
        # the tests of the record: a list with its own scrollbar; Expand gives it more rows
        tf = ttk.LabelFrame(page, text="Tests", padding=4)
        self.tests_frame = tf
        tbar = ttk.Frame(tf)
        tbar.pack(fill="x")
        self.tests_expanded = False
        self.btn_tests_size = ttk.Button(tbar, text="\u25b2 Expand tests", width=16, command=self._toggle_tests_size)
        self.btn_tests_size.pack(side="left")
        self.btn_last_result = ttk.Button(tbar, text="Last test result", width=16, command=lambda: self._show_result("result"))
        self.btn_last_result.pack(side="left", padx=(8, 0))        # the result panel of the test that ended last, again
        self.btn_last_result.state(["disabled"])
        self.lbl_tests = ttk.Label(tbar, text="no test in the record", foreground=T.MUTED)
        self.lbl_tests.pack(side="left", padx=10)
        self.table = ttk.Treeview(tf, columns=[c[0] for c in cols], show="headings", height=self.TESTS_ROWS[0])
        for cid, head, width in cols:
            self.table.column(cid, width=width, anchor="w" if cid in ("test", "result") else "center", stretch=cid in ("test", "result"))
        self._table_headings()
        tsb = ttk.Scrollbar(tf, orient="vertical", command=self.table.yview)
        self.table.configure(yscrollcommand=tsb.set)
        tsb.pack(side="right", fill="y", pady=(4, 0))
        self.table.pack(side="left", fill="x", expand=True, pady=(4, 0))
        self._table_rows = None
        # the status log, as AxonDrive's: Hide / Show, Copy all, Save, Clear, Expand / Contract; a hidden log is one slim row
        lf = ttk.LabelFrame(page, text="Status Log", padding=4)
        self.lf = lf
        bar = ttk.Frame(lf)
        bar.pack(fill="x")
        self.btn_log_collapse = ttk.Button(bar, text="Hide log", width=11, command=self._toggle_log_collapse)
        self.btn_log_collapse.pack(side="left", padx=(0, 2))
        self.log_tools = ttk.Frame(bar)
        self.log_tools.pack(side="left")
        ttk.Button(self.log_tools, text="Copy all", command=self._copy_log).pack(side="left", padx=(10, 0))
        ttk.Button(self.log_tools, text="Save ...", command=self._save_log).pack(side="left", padx=4)
        ttk.Button(self.log_tools, text="Clear", command=self._clear_log).pack(side="left", padx=4)
        self.btn_log_size = ttk.Button(self.log_tools, text="\u25b2 Expand log", width=14, command=self._toggle_log_size)
        self.btn_log_size.pack(side="left", padx=2)
        self.lbl_log_note = ttk.Label(bar, text="select with the mouse, Ctrl+C copies; Ctrl+A selects all", foreground=T.MUTED)
        self.lbl_log_note.pack(side="left", padx=10)                 # after a save: the file's name (the note at the right of the buttons)
        self.log_collapsed = False
        self.log_expanded = False
        self.txt_log = tk.Text(lf, height=self.LOG_ROWS[0], wrap="none", font=("TkFixedFont", 9), bg=T.FIELD, bd=0, highlightthickness=1, undo=False)
        self.log_sb = ttk.Scrollbar(lf, orient="vertical", command=self.txt_log.yview)
        self.txt_log.configure(yscrollcommand=self.log_sb.set)
        self.log_sb.pack(side="right", fill="y")
        self.txt_log.pack(side="left", fill="both", expand=True)
        # read-only without 'disabled' (which breaks Ctrl+C on Linux, as AxonDrive found): every edit key is swallowed
        self.txt_log.bind("<Key>", self._log_key)
        self.txt_log.bind("<Control-a>", lambda e: (self.txt_log.tag_add("sel", "1.0", "end-1c"), "break")[1])
        for line in self.log_lines:                                # lines logged before the box existed
            self.txt_log.insert("end", line + "\n")
        self._pack_monitor()
        self._build_settings(page)
        try:
            if Image is not None and BN.logo_path():
                self._win_icon = ImageTk.PhotoImage(Image.open(BN.logo_path()).convert("RGBA").resize((128, 128)))
                self.iconphoto(True, self._win_icon)
        except Exception:
            pass

    TESTS_ROWS = (3, 10)                          # the tests list's rows: normal, expanded
    LOG_ROWS = (5, 18)                            # the status log's lines: normal, expanded

    def _pack_monitor(self):
        """The monitor page's parts under the values line: the log and the tests are packed from the bottom first, so they keep
        their height in a short window and the chart takes what is left."""
        self.lf.pack(side="bottom", fill="x", pady=(6, 0))
        self.tests_frame.pack(side="bottom", fill="x", pady=(6, 0))
        self.body.pack(side="top", fill="both", expand=True)

    def _toggle_tests_size(self):
        self.tests_expanded = not self.tests_expanded
        self.table.configure(height=self.TESTS_ROWS[1 if self.tests_expanded else 0])
        self.btn_tests_size.configure(text="\u25bc Contract tests" if self.tests_expanded else "\u25b2 Expand tests")
        self.dirty = True

    # ------------------------------------------------------------------ the status log's buttons
    def _toggle_log_collapse(self):
        """Hide: the log's text goes and the chart gets the height; the bar stays so the log can be shown again. Lines keep
        accumulating while it is hidden."""
        self.log_collapsed = not self.log_collapsed
        if self.log_collapsed:
            self.txt_log.pack_forget()
            self.log_sb.pack_forget()
            self.log_tools.pack_forget()
            self.lbl_log_note.pack_forget()
            self.btn_log_collapse.configure(text="Show log")
        else:
            self.log_tools.pack(side="left")
            self.lbl_log_note.pack(side="left", padx=10)
            self.log_sb.pack(side="right", fill="y")
            self.txt_log.pack(side="left", fill="both", expand=True)
            self.txt_log.see("end")
            self.btn_log_collapse.configure(text="Hide log")
        self.dirty = True

    def _toggle_log_size(self):
        self.log_expanded = not self.log_expanded
        self.txt_log.configure(height=self.LOG_ROWS[1 if self.log_expanded else 0])
        self.btn_log_size.configure(text="\u25bc Contract log" if self.log_expanded else "\u25b2 Expand log")
        self.txt_log.see("end")
        self.dirty = True

    def _log_key(self, e):
        """The log is read-only: copy, select all and the navigation keys pass, every other key is swallowed."""
        if (e.state & 0x4 and e.keysym.lower() in ("c", "a")) or e.keysym in ("Left", "Right", "Up", "Down", "Prior", "Next", "Home", "End"):
            return None
        return "break"

    def _copy_log(self):
        try:
            self.clipboard_clear()
            self.clipboard_append("\n".join(self.log_lines) + "\n")
            self.lbl_log_note.configure(text="%d lines copied to the clipboard" % len(self.log_lines), foreground=T.OK)
        except tk.TclError as e:
            self.lbl_log_note.configure(text="could not copy: %s" % e, foreground=T.BAD)

    def _save_log(self):
        """Save the status log straight to status_logs/thor_monitor_status_<date>_<time>.txt (no dialog; every save is a new file)."""
        path = os.path.join(STATUS_DIR, "thor_monitor_status_%s.txt" % datetime.now().strftime("%Y%m%d_%H%M%S"))
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w") as f:
                f.write("\n".join(self.log_lines) + "\n")
        except OSError as e:
            self.lbl_log_note.configure(text="could not save the log: %s" % e, foreground=T.BAD)
            return None
        self.lbl_log_note.configure(text="saved status_logs/%s (%d lines)" % (os.path.basename(path), len(self.log_lines)), foreground=T.OK)
        return path

    def _clear_log(self):
        self.log_lines = []
        self.txt_log.delete("1.0", "end")
        self.lbl_log_note.configure(text="log cleared", foreground=T.MUTED)

    def _table_headings(self):
        for cid, head, width in self.table_cols:
            self.table.heading(cid, text=(head % TG.UNITS[self.unit]) if "%s" in head else head)

    # ------------------------------------------------------------------ the Settings and Help pages (panes of this window)
    def _build_settings(self, page):
        """The Settings page: the theme (at the next start, as in AxonDrive) and the temperature unit (at once)."""
        # the page scrolls: it is taller than a small window (the limits table, the fan, the notes)
        outer = ttk.Frame(page)
        self.settings_pane = outer
        # the heading and Close settings stay put above the scrolling part, Close at the top right where it is always in view
        head = ttk.Frame(outer, padding=(20, 8, 20, 2))
        head.pack(side="top", fill="x")
        ttk.Label(head, text="Settings", font=("TkDefaultFont", 14, "bold")).pack(side="left")
        self.btn_close_settings = ttk.Button(head, text="Close settings", width=14, command=lambda: self._show_page("monitor"))
        self.btn_close_settings.pack(side="right")
        self.lbl_saved = ttk.Label(head, text="Settings are saved when this page is closed.", foreground=T.MUTED)
        self.lbl_saved.pack(side="right", padx=(0, 12))
        self.set_canvas = tk.Canvas(outer, bg=T.BG, highlightthickness=0, bd=0)
        self.set_sb = ttk.Scrollbar(outer, orient="vertical", command=self.set_canvas.yview)
        self.set_canvas.configure(yscrollcommand=self.set_sb.set)
        self.set_sb.pack(side="right", fill="y")
        self.set_canvas.pack(side="left", fill="both", expand=True)
        f = ttk.Frame(self.set_canvas, padding=(20, 2, 20, 8))
        self.settings_inner = f
        self._set_win = self.set_canvas.create_window(0, 0, window=f, anchor="nw")
        f.bind("<Configure>", lambda e: self.set_canvas.configure(scrollregion=self.set_canvas.bbox("all")))
        self.set_canvas.bind("<Configure>", lambda e: self.set_canvas.itemconfigure(self._set_win, width=e.width))
        ttk.Label(f, text="Theme", font=("TkDefaultFont", 10, "bold")).grid(row=1, column=0, sticky="w", padx=(0, 24), pady=3)
        self.var_theme = tk.StringVar(value=T.NAME)
        ttk.Radiobutton(f, text="Dark", value="dark", variable=self.var_theme, command=self._theme_changed).grid(row=1, column=1, sticky="w", padx=(0, 16))
        ttk.Radiobutton(f, text="Light", value="light", variable=self.var_theme, command=self._theme_changed).grid(row=1, column=2, sticky="w", padx=(0, 16))
        self.btn_restart = ttk.Button(f, text="Restart now", width=12, command=self._restart, state="disabled")
        self.btn_restart.grid(row=1, column=3, sticky="w")
        self.lbl_theme = ttk.Label(f, text="The theme is applied when the tool starts.", foreground=T.MUTED)
        self.lbl_theme.grid(row=2, column=1, columnspan=3, sticky="w", pady=(0, 6))
        ttk.Label(f, text="Temperature unit", font=("TkDefaultFont", 10, "bold")).grid(row=3, column=0, sticky="w", padx=(0, 24), pady=3)
        self.var_unit = tk.StringVar(value=self.unit)
        ttk.Radiobutton(f, text="Celsius (\u00b0C)", value="C", variable=self.var_unit, command=self._unit_changed).grid(row=3, column=1, sticky="w", padx=(0, 16))
        ttk.Radiobutton(f, text="Fahrenheit (\u00b0F)", value="F", variable=self.var_unit, command=self._unit_changed).grid(row=3, column=2, sticky="w", padx=(0, 16))
        ttk.Label(f, text="Applied at once to the plot, the readouts, the results table and the stop limit.\nSaved CSV files and their summaries always hold \u00b0C.",
                  foreground=T.MUTED, justify="left").grid(row=4, column=1, columnspan=3, sticky="w", pady=(0, 8))
        ttk.Label(f, text="Thor IP address", font=("TkDefaultFont", 10, "bold")).grid(row=5, column=0, sticky="w", padx=(0, 24), pady=3)
        self.ent_ip = ttk.Entry(f, textvariable=self.var_ip, width=18)
        self.ent_ip.grid(row=5, column=1, columnspan=2, sticky="w")
        self.btn_thor_apply = ttk.Button(f, text="Apply", width=12, command=self._thor_changed)
        self.btn_thor_apply.grid(row=5, column=3, sticky="w")
        ttk.Button(f, text="Thor setup ...", width=14, command=self._thor_setup).grid(row=6, column=3, sticky="w")      # for a new Thor, at any time
        ttk.Label(f, text="ssh user", font=("TkDefaultFont", 10, "bold")).grid(row=6, column=0, sticky="w", padx=(0, 24), pady=3)
        self.ent_user = ttk.Entry(f, textvariable=self.var_user, width=18)
        self.ent_user.grid(row=6, column=1, columnspan=2, sticky="w")
        for e in (self.ent_ip, self.ent_user):
            e.bind("<Return>", lambda ev: self._thor_changed())
        self.lbl_thor_set = ttk.Label(f, text="", foreground=T.MUTED, justify="left")
        self.lbl_thor_set.grid(row=7, column=1, columnspan=3, sticky="w", pady=(0, 8))
        self._thor_hint()
        ttk.Label(f, text="Default test times (min)", font=("TkDefaultFont", 10, "bold")).grid(row=8, column=0, sticky="w", padx=(0, 24), pady=3)
        trow = ttk.Frame(f)
        trow.grid(row=8, column=1, columnspan=2, sticky="w")
        self.ent_def = {}
        for k, name in TEST_KEYS:
            ttk.Label(trow, text="%s stress" % name).pack(side="left", padx=(0, 4))
            e = ttk.Entry(trow, textvariable=self.var_def[k], width=5, justify="center")
            e.pack(side="left", padx=(0, 14))
            e.bind("<Return>", lambda ev: self._times_changed())
            self.ent_def[k] = e
        ttk.Button(f, text="Apply", width=12, command=self._times_changed).grid(row=8, column=3, sticky="w")
        self.lbl_times = ttk.Label(f, text="", foreground=T.MUTED, justify="left")
        self.lbl_times.grid(row=9, column=1, columnspan=3, sticky="w", pady=(0, 8))
        self._times_hint()
        # the Thor's fan: left to the Thor, or held by hand
        ttk.Label(f, text="Thor fan", font=("TkDefaultFont", 10, "bold")).grid(row=10, column=0, sticky="w", padx=(0, 24), pady=3)
        frow = ttk.Frame(f)
        frow.grid(row=10, column=1, columnspan=3, sticky="w")
        ttk.Label(frow, text="Fan speed (%)").pack(side="left", padx=(0, 4))
        lo = float(self.limits["fan_manual_min_pct"])                # an edit box with up / down arrows: 10 % a step, the lowest to 100
        self.ent_fan = ttk.Spinbox(frow, textvariable=self.var_fan, width=5, justify="center", from_=lo, to=100.0, increment=10.0,
                                   format="%.0f", command=self._fan_step)
        self.ent_fan.pack(side="left", padx=(0, 14))
        self.ent_fan.bind("<Return>", lambda ev: self._fan_set())
        ttk.Button(frow, text="Set fan", width=12, command=self._fan_set).pack(side="left", padx=(0, 8))
        ttk.Button(frow, text="Automatic", width=12, command=self._fan_auto).pack(side="left")
        # who controls the fan now: a box of its own to the right of Automatic, as the Thor itself reports it
        self.lbl_fan_state = tk.Label(frow, text="", width=34, anchor="w", padx=8, pady=3, relief="sunken", bd=1, bg=T.FIELD, fg=T.MUTED,
                                      font=("TkDefaultFont", 10, "bold"))
        self.lbl_fan_state.pack(side="left", padx=(12, 0))
        self._fan_state_box()
        fbox = ttk.Frame(f)
        fbox.grid(row=11, column=1, columnspan=3, sticky="w", pady=(2, 8))
        self.chk_fan_tests = ttk.Checkbutton(fbox, variable=self.var_fan_tests, command=self._fan_tests_changed,
                                             text="During each test, hold the fan at this speed, and return it to Automatic when the test ends")
        self.chk_fan_tests.pack(side="top", anchor="w", pady=(0, 2))
        self.lbl_fan_set = ttk.Label(fbox, text="", foreground=T.MUTED, justify="left")
        self.lbl_fan_set.pack(side="top", anchor="w")
        self._fan_hint()
        # the load of the ARM and the GPU stress: a slider each, 10 to 100 % (0.1.45)
        ttk.Label(f, text="Stress load (%)", font=("TkDefaultFont", 10, "bold")).grid(row=12, column=0, sticky="nw", padx=(0, 24), pady=3)
        dbox = ttk.Frame(f)
        dbox.grid(row=12, column=1, columnspan=3, sticky="w")
        self.scl_duty = {}
        for i, (k, name) in enumerate((("arm", "CPU utilization (ARM stress)"), ("gpu", "GPU utilization (GPU stress)"))):
            ttk.Label(dbox, text=name).grid(row=i, column=0, sticky="w", padx=(0, 10))
            sc = tk.Scale(dbox, from_=DUTY_MIN, to=DUTY_MAX, resolution=5, orient="horizontal", length=360, variable=self.var_duty[k],
                          showvalue=True, bg=T.BG, fg=T.TEXT, troughcolor=T.FIELD, highlightthickness=0, bd=0,
                          command=lambda v, kind=k: self._duty_changed(kind))
            sc.grid(row=i, column=1, sticky="w")
            ttk.Label(dbox, text="%").grid(row=i, column=2, sticky="sw", padx=(4, 0), pady=(0, 4))
            self.scl_duty[k] = sc
        self.lbl_duty = ttk.Label(f, text="", foreground=T.MUTED, justify="left")
        self.lbl_duty.grid(row=13, column=1, columnspan=3, sticky="w", pady=(0, 8))
        self._duty_hint()
        # the pass / fail limits: a read-only table of what test_limits.json holds, where the file is, and the warning
        ttk.Label(f, text="Pass / fail limits", font=("TkDefaultFont", 10, "bold")).grid(row=14, column=0, sticky="nw", padx=(0, 24), pady=3)
        self.tbl_limits = ttk.Treeview(f, columns=("limit", "value", "meaning"), show="headings", height=len(LM.SPEC), selectmode="none")
        for cid, head, width, stretch in (("limit", "Limit", 240, False), ("value", "Value", 130, False), ("meaning", "What it does", 620, True)):
            self.tbl_limits.heading(cid, text=head)
            self.tbl_limits.column(cid, width=width, anchor="w", stretch=stretch)
        self.tbl_limits.grid(row=14, column=1, columnspan=3, sticky="ew", pady=3)
        self._fill_limits()
        ttk.Label(f, justify="left", foreground=T.MUTED, text=(
            "Read-only. The limits are stored in the JSON file\n    %s\nand are read when the tool starts. To change a limit, edit that file "
            "and restart the tool." % self.limits.source)).grid(row=15, column=1, columnspan=3, sticky="w")
        ttk.Label(f, justify="left", foreground=T.BAD, font=("TkDefaultFont", 10, "bold"), text=(
            "WARNING: changing the limits can damage the Thor. A higher temperature limit lets a test run the Thor hotter\n"
            "before it fails or before the loads are stopped. Change a value only with the Thor's ratings in hand.")).grid(row=16, column=1, columnspan=3, sticky="w", pady=(4, 0))
        self.lbl_limit_problems = ttk.Label(f, justify="left", foreground=T.BAD, text=(
            ("Problems found in the limits file:\n  " + "\n  ".join(self.limits.problems)) if self.limits.problems else ""))
        self.lbl_limit_problems.grid(row=17, column=1, columnspan=3, sticky="w", pady=(2, 6))
        f.columnconfigure(3, weight=1)
        self._settings_wheel(self.set_canvas)                      # the mouse wheel scrolls the page from anywhere on it

    def _settings_wheel(self, w):
        w.bind("<Button-4>", lambda e: self.set_canvas.yview_scroll(-3, "units"), add="+")
        w.bind("<Button-5>", lambda e: self.set_canvas.yview_scroll(3, "units"), add="+")
        w.bind("<MouseWheel>", lambda e: self.set_canvas.yview_scroll(-3 if e.delta > 0 else 3, "units"), add="+")
        for k in w.winfo_children():
            self._settings_wheel(k)

    def limit_text(self, value, unit):
        """A limit as the table shows it: temperatures in the display unit, "not judged" for an empty one."""
        if value is None:
            return "not judged"
        if unit == "C":
            return "%g %s" % (round(TG.to_unit(value, self.unit), 1), TG.UNITS[self.unit])
        if unit == "dC":
            return "%g %s" % (round(TG.delta_unit(value, self.unit), 2), TG.UNITS[self.unit])
        return "%g %s" % (value, unit)

    def _fill_limits(self):
        for iid in self.tbl_limits.get_children():
            self.tbl_limits.delete(iid)
        for key, name, value, unit, meaning, changed in self.limits.rows():
            self.tbl_limits.insert("", "end", iid=key, values=(name, self.limit_text(value, unit) + ("  (changed)" if changed else ""), meaning))

    def _show_page(self, mode, toggle=True):
        """Swap what the page shows under the toolbar: the monitor, the help or the settings. The same button again goes back."""
        if toggle and mode == self.page_mode:
            mode = "monitor"
        if mode == self.page_mode:
            return
        if self.page_mode == "settings":                          # leaving Settings (Close settings, the toolbar): everything on it is saved
            self._save_settings()
        if mode == "help" and self.help_pane is None:
            from .gui_help import HelpPane
            self.help_pane = HelpPane(self.page, close_cmd=lambda: self._show_page("monitor"))
        for w in (self.srow, self.lbl_values, self.body, self.tests_frame, self.lf, self.settings_pane, self.help_pane):
            if w is not None:
                w.pack_forget()
        if mode == "help":
            self.help_pane.pack(fill="both", expand=True, pady=(6, 0))
        elif mode == "settings":
            self.settings_pane.pack(fill="both", expand=True)
            if self.var_host.get().strip():                       # who controls the fan now: asked each time the page opens
                self._ensure_link().fan_status()
            self.set_canvas.yview_moveto(0)                         # the page opens at its top
        else:
            self.srow.pack(anchor="w", fill="x", pady=(6, 0))
            self.lbl_values.pack(anchor="w", pady=(6, 2))
            self._pack_monitor()
        self.page_mode = mode
        self._set_ibutton("help", "help", "Close help" if mode == "help" else "Help")
        self._set_ibutton("settings", "cfg", "Close settings" if mode == "settings" else "Settings")
        self.dirty = True

    def _theme_changed(self):
        name = self.var_theme.get()
        self.settings["theme"] = name
        T.save_settings(self.settings)
        pending = name != T.NAME
        self.btn_restart.configure(state="normal" if pending else "disabled")
        self.lbl_theme.configure(text=("The %s theme is saved: it is applied when the tool starts (Restart now)." % name) if pending
                                 else "The theme is applied when the tool starts.")
        self.note("theme set to %s%s" % (name, ": restart the tool to apply it" if pending else ""))

    # ------------------------------------------------------------------ the Thor's fan (Settings)
    def _fan_clamp(self, v):
        try:
            v = float(v)
        except (TypeError, ValueError):
            v = 100.0
        return min(100.0, max(float(self.limits["fan_manual_min_pct"]), v))

    def _fan_hint(self, text=None, color=None):
        lo = self.limits["fan_manual_min_pct"]
        now = ("held at %g %% by this tool" % self.fan_mode) if isinstance(self.fan_mode, float) else (
            "under the Thor's own control" if self.fan_mode == "auto" else "not changed by this tool")
        self.lbl_fan_set.configure(foreground=color or T.MUTED, text=text or (
            "The fan is %s.\nSet fan holds it at %g to 100 %% now and ticks the box above, so every test runs at that speed and ends in Automatic.\n"
            "Automatic gives the fan back to the Thor now and clears the box. Closing this tool also gives the fan back." % (now, lo)))

    def duty(self, kind):
        """How much of the time a load runs, in percent: the slider of the ARM and of the GPU load in Settings; always 100 for the
        memory load."""
        return clamp_duty(self.var_duty[kind].get()) if kind in DUTY_KINDS else 100

    def _duty_hint(self):
        parts = ["%s %d %%" % (n, self.duty(k)) for k, n in (("arm", "CPU"), ("gpu", "GPU"))]
        self.lbl_duty.configure(text=(
            "Now: %s. Used by the next ARM, GPU or Full stress that is started; a test that is running keeps what it started with.\n"
            "At 100 %% the load runs the whole time. Below 100 %% the load itself is unchanged (every core computes FFTs; the GPU runs gpu-burn),\n"
            "and it is suspended and resumed like a PWM signal: in each %d ms it runs for that percentage and is suspended for the rest.\n"
            "Read the power as the 10 s average shown above the plot: single samples fall on the high or the low part of the period."
            % (",  ".join(parts), DUTY_PERIOD_MS)))

    def _duty_changed(self, kind):
        self.settings["cpu_duty_pct"], self.settings["gpu_duty_pct"] = self.duty("arm"), self.duty("gpu")
        self._duty_hint()

    def _save_settings(self):
        """Everything on the Settings page applied and written to the settings file at once (the fan speed and whether the tests
        hold the fan, the default test times, the Thor's address, the unit, the theme). Done whenever the page is closed and when
        the tool closes, so a value that was typed or ticked and not applied is kept too."""
        problems = []
        raw = str(self.var_fan.get()).strip()
        try:
            v = float(raw)
            if not float(self.limits["fan_manual_min_pct"]) <= v <= 100.0:
                raise ValueError
            self.settings["fan_pct"] = float(round(v))
            self.var_fan.set("%g" % self.settings["fan_pct"])
        except ValueError:
            problems.append("the fan speed \"%s\" (must be %g to 100 %%)" % (raw, self.limits["fan_manual_min_pct"]))
        self.settings["fan_in_tests"] = bool(self.var_fan_tests.get())
        self.settings["cpu_duty_pct"], self.settings["gpu_duty_pct"] = self.duty("arm"), self.duty("gpu")
        self.settings["temp_unit"] = self.unit
        self.settings["theme"] = self.var_theme.get()
        typed = {k: str(self.var_def[k].get()).strip() for k, _ in TEST_KEYS}
        if any(typed[k] != "%g" % self.defaults_min[k] for k in typed):       # only when a time was changed: applying them also
            if not self._times_changed():                                     # resets the boxes under the toolbar
                problems.append("the default test times")
        if not self.simulate and not (self.recording or self.loads()):
            if not self._thor_changed(quiet=True):
                problems.append("the Thor's address")
        wrote = T.save_settings(self.settings)
        if not wrote:
            problems.append("the settings file %s could not be written" % T.settings_path())
        if problems:
            self.lbl_saved.configure(text="NOT all saved: " + "; ".join(problems), foreground=T.BAD)
            self.note("settings: not saved: %s" % "; ".join(problems), T.BAD)
            return False
        fan = ("tests hold the fan at %g %%" % self.settings["fan_pct"]) if self.settings["fan_in_tests"] else "tests leave the fan to the Thor"
        self.lbl_saved.configure(text="saved %s" % datetime.now().strftime("%H:%M:%S"), foreground=T.OK)
        self.note("settings saved in %s (%s)" % (T.settings_path(), fan), T.OK)
        return True

    def _fan_tests_changed(self):
        self.settings["fan_in_tests"] = bool(self.var_fan_tests.get())
        self.settings["fan_pct"] = self._fan_clamp(self.var_fan.get())
        T.save_settings(self.settings)
        self.note(("each test will hold the fan at %g %% and return it to automatic when it ends" % self.settings["fan_pct"])
                  if self.settings["fan_in_tests"] else "tests leave the fan as it is")

    def fan_text(self, run):
        """How the fan was run for a test, for its report and result panel."""
        if run.get("fan_pct") is not None:
            if run.get("fan_failed"):
                return "%g %% was asked for the test but NOT set (%s)" % (run["fan_pct"], run["fan_failed"])
            return "held at %g %% for the test, then returned to automatic" % run["fan_pct"]
        if isinstance(run.get("fan_before"), float):
            return "held at %g %% (set by hand in Settings)" % run["fan_before"]
        return "the Thor's own control"

    def _fan_step(self):
        """The arrows of the fan-speed box: whole steps of 10 % (30, 40 ... 100), whatever was typed before."""
        lo = float(self.limits["fan_manual_min_pct"])
        try:
            v = float(str(self.var_fan.get()).strip())
        except ValueError:
            v = lo
        self.var_fan.set("%g" % min(100.0, max(lo, round(v / 10.0) * 10.0)))

    def _fan_state_box(self, text=None, kind=None):
        """The box beside Automatic. kind: "manual" (orange), "auto" (green), "bad" (red) or None (not known yet)."""
        if text is None:
            if isinstance(self.fan_mode, float):
                text, kind = "MANUAL: held at %g %%" % self.fan_mode, "manual"
            elif self.fan_mode == "auto":
                text, kind = "AUTOMATIC: the Thor controls it", "auto"
            else:
                text, kind = "not read from the Thor yet", None
        fg = {"manual": T.WARN, "auto": T.OK, "bad": T.BAD}.get(kind, T.MUTED)
        self.lbl_fan_state.configure(text=text, fg=fg)

    def _on_fan_state(self, ok, text):
        """The Thor's answer to "who controls the fan" (asked when Settings opens and when the Thor connects)."""
        if not ok:
            self.fan_mode = None
            self._fan_state_box("not known: %s" % text[:60], "bad")
            return
        st = parse_fan_state(text)
        self.fan_helper = st["helper"]
        if st["mode"] == "auto":
            self.fan_mode = "auto"
        elif st["hold_pct"] is not None:
            self.fan_mode = float(st["hold_pct"])
        else:                                                     # the service is stopped and nothing holds the fan: the kernel has it
            self.fan_mode = None
            self._fan_state_box("MANUAL, not held: the Thor's kernel sets it", "bad")
            self._fan_hint()
            return
        self._fan_state_box()
        self._fan_hint()

    def _fan_set(self):
        """Settings: hold the Thor's fan at the percentage in the box."""
        raw = str(self.var_fan.get()).strip()
        lo = float(self.limits["fan_manual_min_pct"])
        try:
            v = float(raw)
        except ValueError:
            self._fan_hint("Not set: \"%s\" is not a percentage." % raw, T.BAD)
            return False
        if not lo <= v <= 100.0:
            self._fan_hint("Not set: the fan speed must be %g to 100 %% (the lowest is in %s)." % (lo, LM.FILE), T.BAD)
            return False
        v = float(round(v))
        self.var_fan.set("%g" % v)
        self.settings["fan_pct"] = v
        T.save_settings(self.settings)
        if not self.var_fan_tests.get():                          # Set fan chooses the manual speed for the tests as well (0.1.23)
            self.var_fan_tests.set(True)
        self.settings["fan_in_tests"] = True
        T.save_settings(self.settings)
        self._fan_hint("Asking the Thor for %g %% ..." % v)
        self._fan_state_box("asking the Thor ...")
        self._ensure_link().set_fan(v)
        return True

    def _fan_auto(self):
        """Settings: give the fan back to the Thor's own control."""
        if self.var_fan_tests.get():                              # Automatic chooses the Thor's own control for the tests as well
            self.var_fan_tests.set(False)
        self.settings["fan_in_tests"] = False
        T.save_settings(self.settings)
        self._fan_hint("Asking the Thor to control its own fan ...")
        self._fan_state_box("asking the Thor ...")
        self._ensure_link().set_fan(None)
        return True

    def _on_fan_set(self, percent, ok, text):
        what = "automatic" if percent is None else "%g %%" % percent
        if ok:
            st = parse_fan_state(text)
            self.fan_helper = st["helper"]
            self.fan_mode = "auto" if percent is None else float(percent)
            self._fan_hint()
            self._fan_state_box()
            self.note("Thor fan: %s (%s)" % (what, text), T.OK)
            if self.recording:
                self.pending_events.append("fan set to %s" % what)
            if percent is not None and st["helper"] < FAN_HELPER_VERSION:        # an earlier helper: the Thor's kernel takes the fan back
                msg = ("The helper on the Thor is an old one (version %d, this tool brings %d): the fan will fall back within seconds.\n"
                       "Install thor_setup/thor_fan on the Thor again (Help: The Thor's Fan)." % (st["helper"], FAN_HELPER_VERSION))
                self._fan_hint(msg, T.BAD)
                self._fan_state_box("MANUAL, not held: old helper on the Thor", "bad")
                self.note("the fan helper on the Thor is version %d, not %d: install thor_setup/thor_fan on the Thor again"
                          % (st["helper"], FAN_HELPER_VERSION), T.BAD)
        else:
            if self.run is not None and percent is not None and self.run.get("fan_pct") is not None:
                self.run["fan_failed"] = text                     # the test runs on, with the fan as it was; its report says so
            self._fan_hint("The fan was not set to %s: %s" % (what, text), T.BAD)
            self._fan_state_box("not set: %s" % text[:60], "bad")
            self.note("Thor fan not set to %s: %s" % (what, text), T.BAD)

    def _times_hint(self, text=None, color=None):
        d = self.defaults_min
        self.lbl_times.configure(foreground=color or T.MUTED, text=text or (
            "The test time each stress button starts with: ARM %g, GPU %g, Memory %g, Full %g min (0.5 to 43200, which is 30 days; 1440 is 24 hours).\n"
            "Press Apply or Enter after a change. The boxes under the toolbar can still be changed for one run."
            % (d["arm"], d["gpu"], d["mem"], d["all"])))

    def _times_changed(self):
        """Settings: the default test time of each stress button, applied to the boxes under the toolbar and saved."""
        new = {}
        for k, name in TEST_KEYS:
            raw = str(self.var_def[k].get()).strip()
            try:
                v = float(raw) if raw else DEFAULT_MINUTES[k]     # an empty box: the built-in default again
            except ValueError:
                self.var_def[k].set("%g" % self.defaults_min[k])
                self._times_hint("Not applied: \"%s\" is not a number of minutes (%s stress)." % (raw, name), T.BAD)
                return False
            new[k] = min(MAX_MINUTES, max(0.5, v))
        self.defaults_min = new
        for k in new:
            self.var_def[k].set("%g" % new[k])
            self.var_min[k].set("%g" % new[k])
        self.settings["default_minutes"] = dict(new)
        self.settings["defaults_rev"] = DEFAULTS_REV
        self.settings.pop("test_minutes", None)
        T.save_settings(self.settings)
        self._times_hint()
        self.note("default test times: ARM %g, GPU %g, Memory %g, Full %g min" % (new["arm"], new["gpu"], new["mem"], new["all"]))
        return True

    def _thor_hint(self, text=None, color=None):
        if self.simulate:
            text, color = "Not used with the simulated Thor (--sim).", None
        self.lbl_thor_set.configure(foreground=color or T.MUTED, text=text or (
            "The Thor is reached as %s. The default address is %s. On the Thor itself, the address is: local\nPress Apply or Enter after a change; not while recording."
            % ("%s@%s" % (self.settings.get("thor_user", DEFAULT_USER), self.settings.get("thor_ip", DEFAULT_IP)), DEFAULT_IP)))

    def _thor_changed(self, quiet=False):
        """Settings: the Thor's IP address (and ssh user) applied and saved. An empty box goes back to the default."""
        if self.simulate:
            return False
        if self.recording or self.loads():
            cur_user, cur_ip = split_host(self.var_host.get())
            self.var_ip.set(cur_ip)
            self.var_user.set(cur_user)
            self._thor_hint("Stop the recording before changing the Thor's address.", T.WARN)
            return False
        ip = self.var_ip.get().strip() or DEFAULT_IP
        user = self.var_user.get().strip() or DEFAULT_USER
        if not valid_address(ip) or not valid_address(user):
            self._thor_hint("Not applied: \"%s\" is not an address ssh can use (an IP address such as %s, or a host name)."
                            % (ip if not valid_address(ip) else user, DEFAULT_IP), T.BAD)
            return False
        self.var_ip.set(ip)
        self.var_user.set(user)
        new = "%s@%s" % (user, ip)
        changed = new != self.var_host.get()
        self.var_host.set(new)
        self.settings.update({"thor_ip": ip, "thor_user": user})
        self.settings.pop("host", None)
        T.save_settings(self.settings)
        if changed:                                               # another Thor: what the last one answered no longer applies
            self.info = None
            self.lbl_link.configure(text="not connected", foreground=T.MUTED)
            self.lbl_thor.configure(text="")
        self._thor_hint()
        if not quiet:
            self.note(("the Thor is now %s" % new) if changed else ("the Thor is %s (unchanged)" % new))
        return True

    def _unit_changed(self):
        new = self.var_unit.get()
        if new == self.unit:
            return
        limit_c = self.stop_c()                                   # read in the old unit, shown again in the new one
        self.unit = new
        self.var_stop_c.set("%g" % round(TG.to_unit(limit_c, new), 1))
        self.lbl_stop_unit.configure(text="Stop the loads at tj (%s)" % TG.UNITS[new])
        self.settings["temp_unit"] = new
        T.save_settings(self.settings)
        self._table_headings()
        self._fill_limits()
        self._summary_at = 0.0
        self.dirty = True
        self.note("temperatures are shown in %s" % ("Fahrenheit" if new == "F" else "Celsius"))

    def _restart(self):
        if self.recording or self.loads():
            self.note("stop the recording before restarting", T.WARN, log=False)
            return
        self._on_close(restart=True)

    def temp(self, c, digits=1):
        """A temperature held in deg C as text in the display unit, with the unit: "53.7 \u00b0C"."""
        return "%.*f %s" % (digits, TG.to_unit(c, self.unit), TG.UNITS[self.unit])

    def _apply_banner(self, w):
        if BN is None:
            self.lbl_banner.configure(text="  Thor Stress Test Monitor", fg=T.ACCENT, font=("TkDefaultFont", 18, "bold"), anchor="w", height=2)
            self.banner_info.place(x=10, rely=1.0, y=-2, anchor="sw")
            return
        self._banner_w = w
        h = BN.compact_height(w)
        try:
            self.banner_img = ImageTk.PhotoImage(BN.render_sized(w, h))
            self.lbl_banner.configure(image=self.banner_img)
            self.banner_info.place(x=BN.info_x(h), rely=1.0, y=-2, anchor="sw")
        except Exception as e:
            print("thor monitor: the banner could not be drawn (%s: %s)" % (type(e).__name__, e), file=sys.stderr)

    def _on_configure(self, event):
        if event.widget is not self:
            return
        w = max(200, self.winfo_width())
        if BN is not None and w != self._banner_w:
            self._apply_banner(w)
        self.dirty = True

    def _mark_dirty(self):
        self.dirty = True

    # ------------------------------------------------------------------ the log and the notes
    def log(self, text):
        line = "%s  %s" % (datetime.now().strftime("%H:%M:%S"), text)
        self.log_lines.append(line)
        del self.log_lines[:-5000]                                # the newest 5000 lines are kept
        box = getattr(self, "txt_log", None)
        if box is None:
            return
        try:
            box.insert("end", line + "\n")
            box.see("end")
        except tk.TclError:
            pass

    def note(self, text, color=None, log=True):
        """The text at the right of the toolbar: what the last button did. Also a line of the log."""
        self.lbl_status.configure(text=text, foreground=color or T.MUTED)
        if log and text:
            self.log(text)

    def _again(self, key, question):
        """A destructive button asks by its note, not by a dialog: the second press within 8 s goes ahead."""
        k, t = self._confirm
        if k == key and time.time() - t < 8.0:
            self._confirm = (None, 0.0)
            return True
        self._confirm = (key, time.time())
        self.note(question, T.WARN, log=False)
        return False

    # ------------------------------------------------------------------ numbers from the entry boxes
    def _float(self, var, default, lo, hi):
        try:
            v = float(str(var.get()).strip())
        except ValueError:
            v = default
        v = min(hi, max(lo, v))
        var.set("%g" % v)
        return v

    def test_seconds(self, which="arm"):
        """The time of the next test started with a stress button ("arm", "gpu", "mem" or "all"), from its box, in seconds."""
        return int(round(self._float(self.var_min[which], self.defaults_min[which], 0.5, MAX_MINUTES) * 60))

    def stop_c(self):
        """The over-temperature stop limit in deg C (the box shows it in the display unit); kept between 50 C and the highest the
        limits file allows (114 C at most)."""
        u, top = self.unit, self.limits.stop_max_c()
        return TG.from_unit(self._float(self.var_stop_c, TG.to_unit(self.limits.stop_default_c(), u), TG.to_unit(50, u), TG.to_unit(top, u)), u)

    # ------------------------------------------------------------------ the link
    def _ensure_link(self):
        host = self.var_host.get().strip()
        if self.link is not None and (self.simulate or self.link.host == host):
            return self.link
        if self.link is not None:
            self.link.close()
        self.link = SimLink(speed=self.sim_speed) if self.simulate else ThorLink(host)
        self.info = None
        return self.link

    def loads(self):
        return self.link.loads_running() if self.link is not None else set()

    def test_label(self):
        """The test running now, as the samples record it: "" or the loads joined by "+" ("arm", "gpu+mem", "arm+gpu+mem")."""
        if self.run is not None and self.loads():                 # one test is one stretch of the record, from its first load to its
            return self.run["label"]                              # last: loads that end seconds apart do not split it (0.1.23)
        return TG.test_label(self.loads())

    # ------------------------------------------------------------------ recording
    def _toggle_record(self):
        if self.recording:
            self._stop_record()
        else:
            self._start_record()

    def _start_record(self):
        if self.recording:
            return True
        host = self.var_host.get().strip()
        if not host:
            self.note("give the Thor's IP address first (Settings)", T.BAD)
            return False
        if self.rec.loaded:                                       # a file is shown: it is on disk, the live record replaces it
            self.log("the loaded file %s is put away for the live record" % self.rec.source)
            self.rec.clear()
            self._view_reset()
        link = self._ensure_link()
        if self.info is None:                                     # ask the Thor what it has (cores, trip point, stress tools)
            self.lbl_link.configure(text="connecting to %s ..." % host, foreground=T.MUTED)
            link.check()
        self.rec.source = host
        self.fan = {}
        self.recording = True
        self.t_last_line = time.time()
        self.sample_s_now = self._float(self.var_interval, 1, 0.2, 60)       # the interval this recording runs at (fixed until it stops)
        link.start_stats(int(self.sample_s_now * 1000))
        self.note("recording the Thor's statistics from %s ..." % host)
        self._set_buttons()
        return True

    def _stop_record(self):
        if self.loads():                                          # no recording, no over-temperature stop: the loads go too
            self.log("the recording is stopping: the loads are stopped with it")
            self._verdict("ABORTED", "the recording was stopped")
            self._stop_test()
        self.recording = False
        if self.link is not None:
            self.link.stop_stats()
        self.note("recording stopped: %d samples in the record%s" % (len(self.rec), " (not saved yet)" if self.rec.unsaved else ""))
        self._set_buttons()

    # ------------------------------------------------------------------ the tests
    def _event(self, text):
        if self.rec.samples and not self.rec.loaded:
            self.rec.mark(text)
        else:
            self.pending_events.append(text)

    def _start_test(self, which):
        if self.result_up:                                        # the result of the last test is read and closed first
            self.note("close the test result first (Close, or Esc)", T.WARN)
            return
        kinds = ALL_KINDS if which == "all" else (which,)
        busy = self.loads()
        if busy:
            self.note("a test is running (%s): stop it first" % TG.test_name(self.test_label()), T.WARN)
            return
        # a very long test at a short sample interval would record millions of samples (memory, the plot, the files): the interval
        # is lengthened before the recording starts, and a recording already running at too short an interval is not loaded
        asked = self.test_seconds(which)
        every = self.sample_s_now if self.recording else self._float(self.var_interval, 1, 0.2, 60)
        if asked / every > MAX_TEST_SAMPLES:
            need = int(math.ceil(asked / float(MAX_TEST_SAMPLES)))
            if self.recording:
                self.note("not started: a %.1f-day test at one sample every %g s is %d samples. Stop the recording, set \"Sample every (s)\" "
                          "to %d or more, and start the test again" % (asked / 86400.0, every, asked / every, need), T.BAD)
                return
            self.var_interval.set("%d" % need)
            self.log("sample interval set to %d s for this %.1f-day test (%d samples; it was %g s)" % (need, asked / 86400.0, asked / need, every))
        if not self._start_record():
            return
        info = self.info or {}
        if "gpu" in kinds and self._maxn():                       # NVIDIA: no long heavy workloads in the experimental MAXN mode
            self.note("GPU stress is not started in the MAXN power mode: set the Thor to 120 W first (sudo nvpmodel -m 1)", T.BAD)
            return
        if "gpu" in kinds and self.info is not None and not info.get("gpu_burn"):
            self.note("GPU stress cannot run: gpu-burn is not built on this Thor. Press \"Set up this Thor\" (it installs CUDA and builds it)", T.BAD)
            if which == "gpu":
                return
            kinds = tuple(k for k in kinds if k != "gpu")         # Full stress without it: the loads that can run
        if ("arm" in kinds or "mem" in kinds) and self.info is not None and not info.get("stress_ng"):
            self.note("%s cannot run: stress-ng is not installed on this Thor. Press \"Set up this Thor\" (it installs it)" % TG.test_name(TG.test_label(kinds)), T.BAD)
            return
        secs = self.test_seconds(which)
        limit = self.stop_c()
        self.tripped = False
        duty = {k: self.duty(k) for k in kinds if k in DUTY_KINDS}      # Settings, Stress load: how much of the time each load runs
        for k in kinds:
            self.link.start_load(k, secs, duty.get(k, 100))
            self.test_ends[k] = time.time() + secs
            self.test_total[k] = secs
        name = TG.test_name(TG.test_label(kinds))
        part = ", ".join("%s %d %%" % ("CPU" if k == "arm" else "GPU", d) for k, d in duty.items() if d < 100)
        if part:
            self.log("load below 100 %%: %s. The load is suspended and resumed in a %d ms period (Settings, Stress load); "
                     "read the power as the 10 s average above the plot" % (part, DUTY_PERIOD_MS))
        self.run = {"which": which, "kinds": tuple(kinds), "label": TG.test_label(kinds), "name": name, "asked_s": float(secs),
                    "t_wall": time.time(), "started": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "stamp": datetime.now().strftime("%Y%m%d_%H%M%S"),
                    "t_start": (self.rec.samples[-1]["t_s"] if self.rec.samples else 0.0), "verdict": None, "reason": "", "ended": set()}
        self.run["duty"] = dict(duty)
        self.run["fan_before"] = self.fan_mode
        self.run["checkpoint_every"] = CHECKPOINT_LONG_S if secs > 6 * 3600 else CHECKPOINT_S
        self.run["checkpoint_at"] = time.time() + self.run["checkpoint_every"]
        if secs >= 2 * 3600:                                      # a long test: what to expect, and what would cut it short
            self.log("long test (%.1f h): about %d samples at one every %g s%s. Keep this PC awake and the cable in: the loads end if the link drops. "
                     "The test's data is written to test_results every %d min while it runs."
                     % (secs / 3600.0, secs / self.sample_s_now, self.sample_s_now,
                        "; \"Sample every 5\" or more keeps the plot quick" if secs / self.sample_s_now > 40000 else "", self.run["checkpoint_every"] / 60))
        if self.var_fan_tests.get():                              # Settings: the fan by hand for the length of the test
            self.run["fan_pct"] = self._fan_clamp(self.var_fan.get())
            self.link.set_fan(self.run["fan_pct"])
            self.log("the fan is held at %g %% for this test and returns to automatic when it ends (Settings, Thor fan)" % self.run["fan_pct"])
        self._event("%s started (%g min%s)" % (name, secs / 60.0, (", " + part) if part else ""))
        self.note("%s started for %g min; it is stopped and fails if tj reaches %s" % (name, secs / 60.0, self.temp(min(limit, self.trip_c), 0)), T.OK)
        self._set_buttons()

    def _stop_test(self):
        if self.link is None or not self.loads():
            self.note("no test is running", log=False)
            return
        name = TG.test_name(self.test_label()) or "test"
        self._verdict("ABORTED", "stopped by the operator")
        self.link.stop_loads()
        self._event("%s stopped by the operator" % name)
        self.note("%s: stop sent to the Thor" % name, T.WARN)

    # ------------------------------------------------------------------ what the link reports
    def _drain(self):
        if self.link is None:
            return False
        got = False
        for _ in range(2000):
            try:
                msg = self.link.q.get_nowait()
            except Exception:
                break
            kind = msg[0]
            if kind == "line":
                got = self._on_line(msg[1], msg[2]) or got
            elif kind == "stats_end":
                self._on_stats_end(*msg[1:])
            elif kind == "fan_set":
                self._on_fan_set(*msg[1:])
            elif kind == "fan_state":
                self._on_fan_state(*msg[1:])
            elif kind == "load_end":
                self._on_load_end(*msg[1:])
            elif kind == "info":
                self._on_info(msg[1])
            elif kind == "log":
                self.log(msg[1])
        return got

    def _on_line(self, text, when):
        fan = TG.parse_fan(text)
        if fan is None:
            fan = TG.parse_board_temps(text)
        if fan is None:
            fan = TG.parse_gpu_util(text)
        if fan is not None:                                       # a fan or board-temperature line: kept for the next sample
            self.fan.update(fan)
            return False
        vals = TG.parse_line(text)
        if vals is None or not self.recording:
            return False
        for k, v in self.fan.items():                             # tegrastats' own figure wins where it gives one (the GPU's load)
            vals.setdefault(k, v)
        first = not self.rec.samples
        s = self.rec.add(vals, when, test=self.test_label(), event="; ".join(self.pending_events))
        self.pending_events = []
        self.t_last_line = time.time()
        if first:
            self.note("recording: the first sample arrived from %s" % self.rec.source, T.OK)
        tj = s.get("tj_c")
        over = TG.sample_over(s, self.trip_c, self.limits.values) if (self.loads() and not self.tripped) else []
        if over:                                                  # a pass / fail limit was reached: the test stops there and has failed
            self.tripped = True
            self._verdict("FAIL", "; ".join(self.over_text(o) for o in over))
            self.link.stop_loads()
            self.rec.mark("test stopped, FAIL: " + "; ".join(TG.over_words(o) for o in over))
            self.note("FAIL: %s: the test was stopped" % "; ".join(self.over_text(o) for o in over), T.BAD)
        elif TG.ok(tj) and self.loads() and not self.tripped and tj >= self.stop_c():      # the stop limit, where it is set below the pass limit
            self.tripped = True
            self._verdict("ABORTED", "tj %s reached the %s stop limit" % (self.temp(tj), self.temp(self.stop_c(), 0)))
            self.link.stop_loads()
            self.rec.mark("loads stopped: tj %.1f C reached the %g C limit" % (tj, self.stop_c()))
            self.note("tj %s reached the %s limit: the loads were stopped" % (self.temp(tj), self.temp(self.stop_c(), 0)), T.BAD)
        return True

    def _on_stats_end(self, rc, reason, asked):
        was = self.recording
        self.recording = False
        if not asked and was:
            self.note("the Thor's statistics stopped: %s" % reason, T.BAD)
            self._verdict("ABORTED", "the Thor's statistics stopped: %s" % reason)
            if self.loads():
                self.log("the loads are being stopped; without the link each ends by itself when its time is up")
                self.link.stop_loads()
        self._set_buttons()

    def _on_load_end(self, kind, rc, reason, asked):
        name = TG.test_name(kind)
        self.test_ends.pop(kind, None)
        if asked:
            self._event("%s ended (stopped)" % name)
            self.log("%s ended on the Thor (stopped)" % name)
        elif rc == 0:
            self._event("%s finished" % name)
            self.note("%s finished its time; the record goes on for the cool-down" % name, T.OK)
        else:
            self._event("%s failed: %s" % (name, reason))
            self.note("%s did not run to its end: %s" % (name, reason), T.BAD)
        run = self.run
        if run is not None and kind in run["kinds"]:
            run["ended"].add(kind)
            if not asked and rc != 0:                             # a load that did not run: the test is not the test that was asked for
                self._verdict("ABORTED", "%s did not run to its end: %s" % (name, reason))
                if self.loads():
                    self.link.stop_loads()
            elif asked:
                self._verdict("ABORTED", "the loads were stopped")
            if run["ended"] >= set(run["kinds"]):
                self._finish_run()
        self._set_buttons()

    # ------------------------------------------------------------------ a test's verdict, its report, its result panel
    def _verdict(self, outcome, reason):
        """Decide the running test's outcome; the first decision stands (a test that failed and was then stopped has failed)."""
        if self.run is not None and self.run["verdict"] is None:
            self.run["verdict"], self.run["reason"] = outcome, reason

    @property
    def result_up(self):
        return self.result_panel is not None

    def _finish_run(self):
        """Every load of the test has ended: judge it, write its report and data into test_results, show the result."""
        run, self.run = self.run, None
        seg_all = [s for s in self.rec.samples if s["t_s"] >= run["t_start"]] if not self.rec.loaded else []
        seg = [s for s in seg_all if s.get("test")] or seg_all
        metrics = TG.run_metrics(seg, self.trip_c, self.limits.values)
        run["fan_text"] = self.fan_text(run)
        if run.get("fan_pct") is not None and not run.get("fan_failed") and not self.closing and self.link is not None:
            self.link.set_fan(None)                               # the test is over: the Thor has its fan again (at a close, _on_close does it)
        outcome, reason = run["verdict"] or "PASS", run["reason"]
        failed = [m for m in metrics if m["result"] == "FAIL"]
        if outcome == "PASS" and failed:                          # (a limit crossed on the very last sample)
            outcome, reason = "FAIL", "; ".join("%s over its limit" % m["name"] for m in failed)
        if not seg:
            outcome, reason = "ABORTED", reason or "no samples were recorded during the test"
        ran_s = (seg[-1]["t_s"] - seg[0]["t_s"]) if len(seg) > 1 else 0.0
        info = self.info or {}
        stem = "thor_test_%s_%s_%s" % (run["stamp"], run["label"].replace("+", "-"), outcome)
        n = 2
        while os.path.exists(os.path.join(RESULTS_DIR, stem + "_report.txt")):       # never over an earlier test's report
            stem = "thor_test_%s_%s_%s_%d" % (run["stamp"], run["label"].replace("+", "-"), outcome, n)
            n += 1
        data = self.rec.part(run["t_start"] - 60.0) if seg else TG.Record()        # the minute before the test, and the test
        run.update({"outcome": outcome, "reason": reason, "metrics": metrics, "ran_s": ran_s, "host": self.rec.source, "thor": info.get("host", ""),
                    "mode": info.get("mode", ""), "limits_file": self.limits.source, "version": __version__, "data": data,
                    "data_file": stem + "_data.csv", "report_path": "", "data_path": "",
                    "events": [(s.get("time", "")[11:19], s["event"]) for s in seg_all if s.get("event")]})
        run["report"] = TG.run_report(run)
        try:
            os.makedirs(RESULTS_DIR, exist_ok=True)
            if data.samples:
                data.save_csv(os.path.join(RESULTS_DIR, run["data_file"]))
                run["data_path"] = os.path.join(RESULTS_DIR, run["data_file"])
            with open(os.path.join(RESULTS_DIR, stem + "_report.txt"), "w", encoding="utf-8") as f:
                f.write(run["report"])
            run["report_path"] = os.path.join(RESULTS_DIR, stem + "_report.txt")
            if run.get("checkpoint_path") and run["data_path"] and os.path.exists(run["checkpoint_path"]):
                os.remove(run["checkpoint_path"])                 # the data kept while it ran: the real file has replaced it
        except OSError as e:
            self.note("the test report could not be written into %s: %s" % (RESULTS_DIR, e), T.BAD)
        self.last_run = run
        self.btn_last_result.state(["!disabled"])
        self._event("%s: %s%s" % (run["name"], outcome, (" (%s)" % reason) if reason else ""))
        self.note("%s: %s%s%s" % (run["name"], outcome, (": %s" % reason) if reason else "",
                                  ("   report: %s" % run["report_path"]) if run["report_path"] else ""), {"PASS": T.OK, "FAIL": T.BAD}.get(outcome, T.WARN))
        self._summary_at = 0.0
        if not self.closing:
            self._show_result("result")

    def _checkpoint(self, run):
        """Write the running test's data so far into test_results (..._RUNNING_data.csv, written over each time and removed when
        the test ends and its real files are written): a 24-hour test does not lose its data to a crash or a power cut of the PC."""
        try:
            os.makedirs(RESULTS_DIR, exist_ok=True)
            path = os.path.join(RESULTS_DIR, "thor_test_%s_%s_RUNNING_data.csv" % (run["stamp"], run["label"].replace("+", "-")))
            n = self.rec.part(run["t_start"] - 60.0).save_csv(path)
            run["checkpoint_path"] = path
            self.log("test data so far kept in %s (%d samples)" % (path, n))
        except OSError as e:
            self.note("the running test's data could not be written into %s: %s" % (RESULTS_DIR, e), T.BAD)

    def _hide_result(self):
        if self.result_panel is not None:
            try:
                self.result_panel.destroy()
            except Exception:
                pass
            self.result_panel = None
            self.result_chart = None

    def _show_result(self, view="result"):
        """The PASS / FAIL / ABORTED panel of the test that ended last, as AxonDrive's and AESCANS' result screens: the outcome in
        large letters on its color, every metric against its limit, and Show Report / Plot / Close. view: "result", "report" or
        "plot" (the buttons switch between them). It is drawn inside the window, not as a window of its own (a new toplevel can
        hang this PC's Tk; AxonDrive 0.8.44), and it is modal by refusal: no test starts until it is closed."""
        run = self.last_run
        if run is None:
            return
        self._hide_result()
        bg = RESULT_COLORS.get(run["outcome"], RESULT_COLORS["ABORTED"])
        try:
            pw = min(1180, max(700, int(self.winfo_width()) - 24)); ph = min(720, max(460, int(self.winfo_height()) - 24))
        except Exception:
            pw, ph = 1100, 660
        w = tk.Frame(self, bg=bg, bd=2, relief="ridge")
        w.place(relx=0.5, rely=0.5, anchor="center", width=pw, height=ph)
        w.lift()
        self.result_panel, self.result_view, self.result_chart = w, view, None
        f = tk.Frame(w, bg=bg)
        f.pack(fill="both", expand=True)
        head = "%s  -  %s" % (run["name"], {"result": "Result", "report": "Test Report", "plot": "Plot of the Test Data"}[view])
        tk.Label(f, text=head, bg=bg, fg="#14181c", font=("Verdana", 15, "bold")).grid(row=0, column=0, columnspan=3, pady=(10, 2))
        if view == "result":
            tk.Label(f, text=run["outcome"], bg=bg, fg="white", font=("Verdana", 56, "bold")).grid(row=1, column=0, columnspan=3, pady=(0, 0))
            if run["reason"]:
                tk.Label(f, text=run["reason"], bg=bg, fg="white", font=("Verdana", 12, "bold"), wraplength=pw - 80).grid(row=2, column=0, columnspan=3)
            tk.Label(f, bg=bg, fg="#14181c", font=("Verdana", 11), text="Started %s      Test time: %.1f min run of %g min asked      Thor: %s\nFan: %s"
                     % (run["started"], run["ran_s"] / 60.0, round(run["asked_s"] / 60.0, 2), run["thor"] or run["host"], run.get("fan_text", ""))
                     ).grid(row=3, column=0, columnspan=3, pady=4)
            tb = tk.Frame(f, bg="white", relief="ridge", bd=2)
            tb.grid(row=4, column=0, columnspan=3, padx=50, pady=6, sticky="nsew")
            for c, h in enumerate(("Metric", "Measured", "Limit", "Result")):
                tk.Label(tb, text=h, bg="white", fg="#14181c", anchor="w", font=("Verdana", 10, "bold")).grid(row=0, column=c, sticky="w", padx=14, pady=(4, 2))
            self.result_rows = self.result_table(run)
            for i, (name, value, limit, result) in enumerate(self.result_rows, start=1):
                fg = {"PASS": "#1E8A3C", "FAIL": "#C22020", "STOPPED EARLY": "#C46A10"}.get(result, "#6b7780")
                tk.Label(tb, text=name, bg="white", fg="#14181c", anchor="w", font=("Verdana", 10)).grid(row=i, column=0, sticky="w", padx=14)
                tk.Label(tb, text=value, bg="white", fg="#14181c", anchor="w", font=("Verdana", 10)).grid(row=i, column=1, sticky="w", padx=14)
                tk.Label(tb, text=limit, bg="white", fg="#14181c", anchor="w", font=("Verdana", 10)).grid(row=i, column=2, sticky="w", padx=14)
                tk.Label(tb, text=result, bg="white", fg=fg, anchor="w", font=("Verdana", 10, "bold")).grid(row=i, column=3, sticky="w", padx=14)
            tb.columnconfigure(0, weight=1)
        elif view == "report":
            box = tk.Frame(f, bg=bg)
            box.grid(row=4, column=0, columnspan=3, padx=30, pady=6, sticky="nsew")
            txt = tk.Text(box, wrap="none", font=("TkFixedFont", 10), bg="white", fg="#14181c", relief="ridge", bd=2)
            sb = ttk.Scrollbar(box, orient="vertical", command=txt.yview)
            txt.configure(yscrollcommand=sb.set)
            sb.pack(side="right", fill="y")
            txt.pack(side="left", fill="both", expand=True)
            txt.insert("1.0", run["report"])
            txt.configure(state="disabled")
            self.result_text = txt
        else:
            self.result_chart = ThermalChart(f, width=pw - 60, height=ph - 170)
            self.result_chart.grid(row=4, column=0, columnspan=3, padx=30, pady=6, sticky="nsew")
            self.result_chart.on_change = self._draw_result_plot
            self.result_chart.bind("<Configure>", lambda e: self._draw_result_plot(), add="+")
            self.after(80, self._draw_result_plot)                # once the panel has its size (no update_idletasks on this PC)
        br = tk.Frame(f, bg=bg)
        br.grid(row=5, column=0, columnspan=3, pady=10, sticky="ew")
        if view == "result":                                       # on the verdict itself: the same test once more
            ttk.Button(br, text="Re-Run Test", width=14, command=self._rerun_test).pack(side="left", padx=(50, 10))
        else:                                                     # on the report or the plot: back to the verdict
            ttk.Button(br, text="Result", width=14, command=lambda: self._show_result("result")).pack(side="left", padx=(50, 10))
        for text, to in (("Show Report", "report"), ("Plot", "plot")):
            b = ttk.Button(br, text=text, width=14, command=lambda to=to: self._show_result(to))
            b.pack(side="left", padx=10)
            if to == view or (to == "plot" and not run["data"].samples):
                b.state(["disabled"])
        ttk.Button(br, text="Close", width=12, command=self._hide_result).pack(side="right", padx=50)
        tk.Label(f, bg=bg, fg="#14181c", font=("Verdana", 8), text="Thor Stress Test Monitor %s      report: %s" % (
            __version__, run["report_path"] or "(not written)")).grid(row=6, column=0, columnspan=3, pady=(0, 6), sticky="s")
        f.columnconfigure(1, weight=1)
        f.rowconfigure(4, weight=1)
        f.rowconfigure(5, minsize=52)
        for key in ("<Escape>", "<Return>", "<KP_Enter>"):
            w.bind(key, lambda e: self._hide_result())
        w.focus_set()

    def _rerun_test(self):
        """Re-Run Test on the result panel: close it and start the same test again, with the test time its box holds now."""
        run = self.last_run
        self._hide_result()
        if run is not None:
            self._start_test(run["which"])

    def result_table(self, run):
        """The rows of the result panel: every metric as measured, its limit and PASS / FAIL, in the display unit."""
        def val(v, unit):
            if not TG.ok(v):
                return "-"
            return "%.1f %s" % (TG.to_unit(v, self.unit), TG.UNITS[self.unit]) if unit == "C" else "%.1f %s" % (v, unit)
        rows = []
        for m in run["metrics"]:
            if m["result"] == "":
                limit = ""
            elif m["limit"] is None:
                limit = "not set"
            else:
                limit = "below " + (val(m["limit"], "C").replace(".0 ", " ") if m["unit"] == "C" else "%g %s" % (m["limit"], m["unit"]))
            rows.append((m["name"], val(m["value"], m["unit"]), limit, m["result"]))
        asked, ran = run["asked_s"] / 60.0, run["ran_s"] / 60.0
        rows.append(("test ran its full time", "%.1f min" % ran, "%g min" % round(asked, 2), "PASS" if ran >= asked - 0.05 else "STOPPED EARLY"))
        return rows

    def _draw_result_plot(self):
        ch, run = getattr(self, "result_chart", None), self.last_run
        if ch is None or run is None or not run["data"].samples:
            return
        d, L = run["data"], self.limits.values
        lines = {"Temperature": [(L[k], n) for k, n in (("nvme_pass_max_c", "NVMe limit"), ("board_pass_max_c", "Board limit")) if L.get(k) is not None],
                 "Power": [(L["vin_pass_max_w"], "Input power limit")] if L.get("vin_pass_max_w") is not None else []}
        ch.draw(d, d.names(), d.samples[0]["t_s"], max(d.samples[-1]["t_s"], d.samples[0]["t_s"] + 1.0), self.trip_c, float(L["power_mode_w"]),
                "%s   %s" % (run["outcome"], run["started"]), "", self.unit, limit_lines=lines)

    def _maxn(self):
        """True when the Thor reported the MAXN power mode at connect."""
        return "MAXN" in str((self.info or {}).get("mode", "")).upper()

    def _on_info(self, info):
        self.info = info
        self.setup_gaps = [] if self.simulate else setup_gaps(info)
        if info is None:
            self.lbl_link.configure(text="no answer from the Thor; asking again ...", foreground=T.BAD)
            self.lbl_thor.configure(text="")
            self._recheck_at = time.time() + 8.0                  # a Thor that is still starting up is found without a restart of the tool
            self._offer_setup(not self.simulate)                  # ... and a new Thor (no ssh key on it yet) is set up from here
            return
        self._recheck_at = None
        self._offer_setup(bool(self.setup_gaps))
        if info.get("trip_c"):
            self.thor_trip_c = float(info["trip_c"])
        self.lbl_link.configure(text="%s connected" % (info.get("host") or "Thor"), foreground=T.OK)
        parts = ["%s cores" % info["nproc"] if info.get("nproc") else "", ("power mode %s" % info["mode"]) if info.get("mode") else "",
                 ("first trip point %s" % self.temp(self.thor_trip_c, 0)) if self.thor_trip_c else "", "stress-ng %s" % ("ready" if info.get("stress_ng") else "MISSING"),
                 "gpu-burn %s" % ("ready" if info.get("gpu_burn") else "not built")]
        self.lbl_thor.configure(text="   ".join(p for p in parts if p))
        if self._maxn():
            self.note("the Thor is in the MAXN power mode: GPU stress is not started in it (120 W: sudo nvpmodel -m 1)", T.WARN)
            if "gpu" in self.loads():                             # a GPU test started before the Thor had answered
                self._verdict("ABORTED", "the Thor is in the MAXN power mode")
                self.link.stop_loads()
                self._event("GPU load stopped: the Thor is in the MAXN power mode")
        self.log("Thor %s: %s" % (info.get("host", ""), ", ".join(p for p in parts if p)))
        if self.setup_gaps:                                       # a Thor that is not set up for every test: said, and the setup offered
            self.note("this Thor is not set up for every test: %s. Press \"Set up this Thor\"" % "; ".join(self.setup_gaps), T.WARN)
        if self.thor_trip_c and self.trip_c > self.thor_trip_c + 1e-6:
            self.note("the pass limit of tj (%s, from %s) is above this Thor's first trip point (%s)"
                      % (self.temp(self.trip_c, 0), LM.FILE, self.temp(self.thor_trip_c, 0)), T.WARN)
        self.dirty = True

    # ------------------------------------------------------------------ the Thor setup (a new or unprovisioned Thor)
    def _offer_setup(self, show):
        """Show or hide "Set up this Thor" beside the link status."""
        if show and not self.thor_setup_shown:
            self.btn_thor_setup.pack(side="left", padx=(0, 10))
        elif not show and self.thor_setup_shown:
            self.btn_thor_setup.pack_forget()
        self.thor_setup_shown = bool(show)

    def _thor_setup(self):
        """Start the Thor setup for the Thor this tool is pointed at: the installer's Thor steps, in a window of its own process
        (the network link, ssh, the checks of Jetson Linux and tegrastats, stress-ng, CUDA and gpu-burn, the fan helper). It only
        does what that Thor still lacks. Not while a test runs on the Thor: the setup installs packages there."""
        if self.thor_setup_proc is not None and self.thor_setup_proc.poll() is None:
            self.note("the Thor setup is already open (its own window)", T.WARN)
            return False
        if self.loads() or self.run is not None:
            self.note("a test is running: set the Thor up after it", T.WARN)
            return False
        host = self.var_host.get().strip()
        argv = [sys.executable, os.path.join(ROOT, "install", "run_thor_install.py"), "--thor-setup"]
        argv += ["--mode", "local"] if is_local(host) else ["--mode", "remote", "--thor", host]
        try:
            self.thor_setup_proc = subprocess.Popen(argv, cwd=ROOT)
        except OSError as e:
            self.note("the Thor setup could not be started: %s" % e, T.BAD)
            return False
        self.note("Thor setup started for %s (its own window). This tool asks the Thor again when it closes" % ("this Thor" if is_local(host) else host))
        return True

    def _thor_setup_ended(self):
        """The Thor setup's window was closed: ask the Thor again what it has."""
        self.thor_setup_proc = None
        self.log("the Thor setup was closed: asking the Thor again")
        self.info = None
        if not self.simulate:
            self._ensure_link().check()

    # ------------------------------------------------------------------ the view: window, zoom, pan
    def _view_reset(self):
        self.window_s, self.end_offset, self.frozen_newest, self.plot_running = None, 0.0, None, True
        self.dirty = True

    def _newest(self):
        if not self.rec.samples:
            return 0.0
        return self.frozen_newest if (self.frozen_newest is not None and not self.plot_running) else self.rec.samples[-1]["t_s"]

    def view(self):
        """The times at the chart's left and right edges (s)."""
        if not self.rec.samples:
            return 0.0, 60.0
        first, newest = self.rec.samples[0]["t_s"], self._newest()
        if self.window_s is None:
            return first, max(newest, first + 60.0)
        end = max(first + self.window_s, newest - self.end_offset) if newest - first > self.window_s else first + self.window_s
        return end - self.window_s, end

    def _toggle_plot(self):
        self.plot_running = not self.plot_running
        self.frozen_newest = None if self.plot_running else (self.rec.samples[-1]["t_s"] if self.rec.samples else None)
        if self.plot_running:
            self.end_offset = 0.0
        self.note("plot paused: the recording goes on; Zoom and the scrollbar move through it" if not self.plot_running else "plot running", log=False)
        self._set_buttons()
        self.dirty = True

    def _go_live(self):
        self.end_offset = 0.0
        if not self.plot_running:
            self._toggle_plot()
        self.dirty = True

    def _zoom(self, factor):
        if len(self.rec.samples) < 2:
            return
        first, newest = self.rec.samples[0]["t_s"], self._newest()
        total = max(newest - first, 60.0)
        t0, t1 = self.view()
        new = max(MIN_WINDOW_S, (t1 - t0) * factor)
        if new >= total:
            self.window_s, self.end_offset = None, 0.0
        else:
            centre = (t0 + t1) / 2.0 if (self.end_offset > 0 or not self.plot_running) and self.window_s is not None else None
            self.window_s = new
            if centre is not None:                                # zooming about the middle of what is shown
                self.end_offset = min(max(0.0, newest - (centre + new / 2.0)), max(0.0, total - new))
        self.dirty = True

    def _fit(self):
        self.window_s, self.end_offset = None, 0.0
        self.dirty = True

    def _xscroll(self, *args):
        if self.window_s is None or len(self.rec.samples) < 2:
            return
        first, newest = self.rec.samples[0]["t_s"], self._newest()
        room = max(0.0, (newest - first) - self.window_s)
        try:
            if args[0] == "moveto":
                start = first + float(args[1]) * (newest - first)
                self.end_offset = newest - (start + self.window_s)
            elif args[0] == "scroll":
                step = self.window_s * (0.1 if args[2].startswith("unit") else 0.9)
                self.end_offset -= int(args[1]) * step
        except (IndexError, ValueError):
            return
        self.end_offset = min(room, max(0.0, self.end_offset))
        self.dirty = True

    def _sync_scrollbar(self):
        if self.window_s is None or len(self.rec.samples) < 2:
            self.xscroll.set(0.0, 1.0)
            return
        first, newest = self.rec.samples[0]["t_s"], self._newest()
        total = max(newest - first, 1e-6)
        t0, t1 = self.view()
        self.xscroll.set(max(0.0, (t0 - first) / total), min(1.0, (t1 - first) / total))

    # ------------------------------------------------------------------ clear, save, load
    def _clear(self):
        if self.rec.unsaved and not self._again("clear", "%d samples are not saved: press Clear plot again to discard them" % len(self.rec)):
            return
        n = len(self.rec)
        src = self.rec.source if not self.rec.loaded else self.var_host.get().strip()
        self.rec.clear()
        self.rec.source = src
        self.pending_events = []
        if self.run is not None:                                  # a test is running: its data starts again with the cleared record
            self.run["t_start"] = 0.0
        self._view_reset()
        self.note("plot cleared (%d samples)%s" % (n, "; the recording goes on" if self.recording else ""))
        self._set_buttons()

    def save_results(self, suffix=""):
        """Write the record's CSV and its summary into perf_data/: (csv path, samples) or (None, 0)."""
        if not self.rec.samples:
            return None, 0
        path = os.path.join(data_dir(), result_name(self.rec, suffix=suffix))
        n = self.rec.save_csv(path)
        with open(os.path.splitext(path)[0] + "_summary.txt", "w") as f:
            f.write(TG.report(self.rec, self.trip_c, "Thor thermal test, %s" % (self.rec.source or "Thor"), self.limits.values, self.limits.source))
        return path, n

    def _save(self):
        if not self.rec.samples:
            self.note("nothing to save yet: start a recording first", T.WARN, log=False)
            return
        try:
            path, n = self.save_results()
        except OSError as e:
            self.note("could not save the results: %s" % e, T.BAD)
            return
        self.note("saved %s (%d samples) and its summary in perf_data/" % (os.path.basename(path), n), T.OK)

    def _load(self):
        if self.recording:
            self.note("stop the recording before loading a saved file", T.WARN, log=False)
            return
        if self.rec.unsaved and not self._again("load", "%d samples are not saved: press Load CSV again to replace them" % len(self.rec)):
            return
        from tkinter import filedialog
        p = filedialog.askopenfilename(parent=self, title="Load a saved Thor thermal test", initialdir=data_dir(),
                                       filetypes=[("Thor thermal test CSV", "*.csv"), ("All files", "*")])
        if p:
            self.load_file(p)

    def load_file(self, path):
        try:
            rec = TG.Record.load_csv(path)                           # (older files load too: the columns go by name, and by the file's layout number)
            if getattr(rec, "schema_note", ""):
                self.log("%s: %s" % (os.path.basename(path), rec.schema_note))
        except (OSError, ValueError, KeyError) as e:
            self.note("could not load %s: %s" % (os.path.basename(path), e), T.BAD)
            return False
        self.rec = rec
        self._names_key = None
        self._view_reset()
        self.note("loaded %s: %d samples over %.1f min" % (rec.source, len(rec), rec.span() / 60.0), T.OK)
        self._set_buttons()
        return True

    # ------------------------------------------------------------------ keeping the window current
    def _set_buttons(self):
        loads = self.loads()
        if self.recording:
            self._set_ibutton("rec", "stop", "Stop recording", "Orange.TButton")
        else:
            self._set_ibutton("rec", "record", "Start baseline", "Green.TButton")
        for key in ("arm", "gpu", "mem", "all"):
            self.ibuttons[key][0].configure(state="disabled" if loads else "normal")
        for b in (self.ibuttons["stop"][0], self.btn_stop_big):
            b.configure(state="normal" if loads else "disabled")
        self.ibuttons["load"][0].configure(state="disabled" if self.recording else "normal")
        if self.plot_running:
            self._set_ibutton("run", "pause", "Pause plot")
        else:
            self._set_ibutton("run", "play", "Run plot", )
        state = "disabled" if (self.recording or self.simulate) else "normal"
        for w in (self.ent_ip, self.ent_user, self.btn_thor_apply):
            w.configure(state=state)
        self.ent_interval.configure(state="disabled" if self.recording else "normal")

    def _wheel(self, w):
        """The mouse wheel over a widget of the signal list scrolls the list."""
        w.bind("<Button-4>", lambda e: self.sig_canvas.yview_scroll(-2, "units"))
        w.bind("<Button-5>", lambda e: self.sig_canvas.yview_scroll(2, "units"))
        w.bind("<MouseWheel>", lambda e: self.sig_canvas.yview_scroll(-2 if e.delta > 0 else 2, "units"))

    def _toggle_group(self, g):
        """Fold or unfold a group of the signal list (its heading is the button). Folding hides the rows, not the lines on the plot."""
        (self.collapsed.discard if g in self.collapsed else self.collapsed.add)(g)
        self.settings["collapsed_groups"] = sorted(self.collapsed)
        T.save_settings(self.settings)
        self._names_key = None
        self.dirty = True

    def _group_plot_changed(self, g):
        """A group's tick box: unticked, its band leaves the plot and the other bands share the height; the signals keep being
        recorded and saved. The choice is remembered."""
        self.settings["hidden_groups"] = sorted(k for k, v in self.group_on.items() if not v.get())
        T.save_settings(self.settings)
        self._names_key = None
        self.dirty = True
        on = self.group_on[g].get()
        self.note("%s is %s the plot%s" % (g, "on" if on else "off", "" if on else "; it is still recorded and saved"), log=False)

    def signal_names(self):
        """The signals the list offers: those in the record; before the first sample, every signal the tool knows (the ones a
        Thor may not report, the fan and the board's temperatures, included)."""
        if self.rec.samples:
            return self.rec.names()
        return list(TG.TEMP_ORDER) + list(TG.BOARD_TEMPS) + list(TG.POWER) + list(TG.LOAD) + list(TG.FAN)

    def _fill_signals(self):
        names = self.signal_names()
        key = (tuple(names), self.unit, tuple(sorted(self.collapsed)), tuple(g for g, v in self.group_on.items() if not v.get()))
        if key == self._names_key:
            return
        self._names_key = key
        for w in self.sig_frame.winfo_children():
            w.destroy()
        self.rows = {}
        hidden = set(self.settings.get("hidden", []))
        extra = {n: k for k, n in enumerate(n for n in names if n.endswith("_c") and n not in TG.TEMP_ORDER)}
        r = 0
        for g, unit in TG.GROUPS:
            members = [n for n in names if TG.group_of(n) == g]
            if not members:
                continue
            folded = g in self.collapsed
            # the group's heading: a tick box that puts its band on the plot or takes it off, and the name, which folds the rows
            bar = tk.Frame(self.sig_frame, bg=T.PANEL2, bd=0)
            bar.grid(row=r, column=0, columnspan=4, sticky="ew", pady=(6, 1))
            gcb = tk.Checkbutton(bar, variable=self.group_on[g], command=lambda g=g: self._group_plot_changed(g), bg=T.PANEL2,
                                 activebackground=T.PANEL2, selectcolor=T.FIELD, fg=T.TEXT, activeforeground=T.TEXT, bd=0, highlightthickness=0, padx=0, pady=0)
            gcb.pack(side="left", padx=(2, 0))
            head = tk.Label(bar, text="%s %s (%s)   %d%s" % ("\u25b6" if folded else "\u25bc", g, TG.UNITS[self.unit] if g == "Temperature" else unit,
                                                             len(members), "" if self.group_on[g].get() else "   not plotted"),
                            bg=T.PANEL2, fg=T.TEXT if self.group_on[g].get() else T.MUTED, font=("TkDefaultFont", 8, "bold"), anchor="w", padx=2, pady=2, cursor="hand2")
            head.pack(side="left", fill="x", expand=True)
            head.bind("<Button-1>", lambda e, g=g: self._toggle_group(g))
            for w in (bar, gcb, head):
                self._wheel(w)
            r += 1
            for n in members:
                if n not in self.vars:
                    self.vars[n] = tk.BooleanVar(value=n not in hidden)
                if folded:
                    continue
                sw = tk.Label(self.sig_frame, text="", bg=color_of(n, extra.get(n, 0)), width=2, bd=0)
                sw.grid(row=r, column=0, sticky="w", padx=(0, 4), pady=1)
                cb = ttk.Checkbutton(self.sig_frame, text=TG.label(n), variable=self.vars[n], command=self._mark_dirty)
                cb.grid(row=r, column=1, sticky="w")
                now = ttk.Label(self.sig_frame, text="-", width=7, anchor="e", font=("TkFixedFont", 9))
                now.grid(row=r, column=2, sticky="e")
                peak = ttk.Label(self.sig_frame, text="-", width=7, anchor="e", font=("TkFixedFont", 9), foreground=T.MUTED)
                peak.grid(row=r, column=3, sticky="e")
                for w in (sw, cb, now, peak):
                    self._wheel(w)
                self.rows[n] = (now, peak)
                r += 1
        self.sig_frame.columnconfigure(1, weight=1)

    def shown(self):
        """The signals drawn: those ticked, in the groups whose own box is ticked."""
        names = self.rec.names() if self.rec.samples else []
        return [n for n in names if (n not in self.vars or self.vars[n].get()) and self.group_on[TG.group_of(n)].get()]

    def _readouts(self, at=None):
        """The numbers beside the list, on the values line and on the banner: of the sample under the mouse, else the newest."""
        f = lambda v, fmt="%.1f": (fmt % v) if TG.ok(v) else "-"
        s = None
        if at is not None:
            s = min(self.rec.samples, key=lambda x: abs(x["t_s"] - at)) if self.rec.samples else None
        s = s or self.rec.last()
        tu = lambda n, v: TG.to_unit(v, self.unit) if (n.endswith("_c") and TG.ok(v)) else v      # temperatures in the display unit
        for n, (now, peak) in self.rows.items():
            fmt = "%.0f" if n == "fan_rpm" else "%.1f"
            now.configure(text=f(tu(n, s.get(n)), fmt) if s else "-")
            peak.configure(text=f(tu(n, self.rec.peak(n)), fmt) if s else "-")
        if not s:
            self.lbl_values.configure(text="no samples yet: Start baseline records the Thor idle; a stress button records and loads it")
            self.lbl_info.configure(text="")
            return
        tj = s.get("tj_c")
        where = ("at %s" % fmt_t(s["t_s"], self.rec.span())) if at is not None else ("file %s" % self.rec.source if self.rec.loaded else "now")
        U, u = TG.UNITS[self.unit], self.unit
        peak_tj = self.rec.peak("tj_c")
        fan = ("   fan %s RPM" % f(s.get("fan_rpm"), "%.0f")) if TG.ok(s.get("fan_rpm")) else ""
        avg = self.rec.running_mean("vin_w", POWER_AVG_S, s["t_s"])      # the input power averaged over the last 10 s (0.1.45)
        line = "%s:  tj %s %s (%s %s under the %g %s pass limit)   input %s W (%g s average %s W)   CPU %s %%   GPU %s %%   memory %s GB%s   record %s, %d samples" % (
            where, f(tu("tj_c", tj)), U, f(TG.delta_unit(self.trip_c - tj, u)) if TG.ok(tj) else "-", U, round(TG.to_unit(self.trip_c, u), 1), U,
            f(s.get("vin_w")), POWER_AVG_S, f(avg), f(s.get("cpu_load_pct"), "%.0f"), f(s.get("gpu_load_pct"), "%.0f"),
            f(s.get("ram_mb", TG.NAN) / 1024.0 if TG.ok(s.get("ram_mb")) else TG.NAN), fan, fmt_t(self.rec.span(), self.rec.span()), len(self.rec))
        self.lbl_values.configure(text=line)
        self.lbl_info.configure(text="tj %s %s   input %s W   avg %s W   peak tj %s %s" % (f(tu("tj_c", tj)), u, f(s.get("vin_w")), f(avg), f(tu("tj_c", peak_tj)), u))

    def power_headline(self, at=None):
        """The line at the top of the plot: the input power averaged over the last 10 s, at the time under the mouse or now."""
        if not self.rec.samples:
            return ""
        avg = self.rec.running_mean("vin_w", POWER_AVG_S, at)
        if not TG.ok(avg):
            return ""
        duty = (self.run or {}).get("duty") or {}
        part = "".join("   %s load %d %%" % ("CPU" if k == "arm" else "GPU", d) for k, d in duty.items() if d < 100) if self.loads() else ""
        return "Average input power, last %g s: %.1f W%s" % (POWER_AVG_S, avg, part)

    def _state(self):
        loads = self.loads()
        if loads:
            left = max([self.test_ends.get(k, 0) - time.time() for k in loads] + [0])
            text, color = "%s  %s left" % ((TG.test_name(self.test_label()) or "TEST").upper(), fmt_t(left, left)), T.WARN
        elif self.recording:
            stale = time.time() - self.t_last_line
            text, color = ("RECORDING" if stale < 10 else "RECORDING: no data for %d s" % stale), (T.OK if stale < 10 else T.BAD)
        elif self.rec.loaded:
            text, color = "FILE LOADED", T.MUTED
        else:
            text, color = "IDLE", T.MUTED
        if (text, color) != getattr(self, "_state_shown", None):
            self._state_shown = (text, color)
            self.lbl_state.configure(text=text, foreground=color)
        # the large countdown under the signal list
        if loads:
            total = max([self.test_total.get(k, 0) for k in loads] + [1])
            big, sub, col, frac = fmt_t(left, left), TG.test_name(self.test_label()) or "test", T.WARN, 1.0 - min(1.0, left / float(total))
            self._count_last = sub
        else:
            last = getattr(self, "_count_last", None)
            # (0.1.35: one wording for every kind of test; it used to name the load, and "GPU stress ended" read as a GPU matter)
            big, sub, col, frac = "--:--", "Stress test ended" if last else "no test running", T.MUTED, 0.0
        shown = (big, sub, col, int(frac * 1000))
        if shown != getattr(self, "_count_shown", None):
            self._count_shown = shown
            self.lbl_count.configure(text=big, fg=col, font=("TkFixedFont", 40 if len(big) <= 5 else (28 if len(big) <= 8 else 22), "bold"))     # h:mm:ss needs the room
            self.lbl_count_sub.configure(text=sub)
            self.bar_count["value"] = int(frac * 1000)

    def over_text(self, over):
        """One limit a test went over, in words and in the display unit."""
        name, value, limit, unit = over
        if not TG.ok(value):
            return "no %s reading" % name
        if unit == "C":
            return "%s %.1f reached the %g %s limit" % (name, TG.to_unit(value, self.unit), round(TG.to_unit(limit, self.unit), 1), TG.UNITS[self.unit])
        return "%s %.1f reached the %g %s limit" % (name, value, limit, unit)

    def _fill_table(self):
        rows = TG.summarize(self.rec, self.trip_c, self.limits.values)
        f = lambda v, fmt="%.1f": (fmt % v) if TG.ok(v) else "-"
        out = []
        for s in rows:
            running = s["t_end"] >= (self.rec.samples[-1]["t_s"] - 1e-6) and bool(self.loads()) and not self.rec.loaded
            result = "running" if running else ("PASS" if s["passed"] else "FAIL: " + "; ".join(self.over_text(o) for o in s["over"]))
            if not running and s["passed"] and s["rising"]:
                result = "PASS (still rising at the end)"
            known = None if running else TG.verdict_in_events(self.rec, s["t_start"], s["t_end"])
            if known and known[0] != "PASS":                      # the test's own verdict: stopped at a limit, or aborted
                result = "%s: %s" % known if known[1] else known[0]
            tu = lambda v: TG.to_unit(v, self.unit) if TG.ok(v) else v
            margin = TG.delta_unit(s["margin"], self.unit) if TG.ok(s["margin"]) else s["margin"]
            out.append((s["name"], s["start"][11:19], f(s["minutes"]), f(tu(s["base"])), f(tu(s["peak"])), s["hottest"],
                        f(tu(s["steady"])), f(margin), "%s / %s" % (f(s["vin_avg"]), f(s["vin_peak"])),
                        ("%.0f s" % s["cool_s"]) if s["cool_s"] is not None else "-", result))
        if out == self._table_rows:                               # unchanged: a scrolled list stays where it is
            return
        grew = self._table_rows is not None and len(out) > len(self._table_rows)
        self._table_rows = out
        for iid in self.table.get_children():
            self.table.delete(iid)
        last = None
        for values in out:
            last = self.table.insert("", "end", values=values)
        if grew and last:
            self.table.see(last)                                  # a new test: its line is brought into view
        n = len(out)
        self.lbl_tests.configure(text="no test in the record" if not n else "%d test%s in the record%s" % (
            n, "" if n == 1 else "s", "; scroll or Expand to see them all" if n > self.TESTS_ROWS[1 if self.tests_expanded else 0] else ""))

    def _tick(self):
        if self.closing:
            return
        try:
            got = self._drain()
            if self.thor_setup_proc is not None and self.thor_setup_proc.poll() is not None:
                self._thor_setup_ended()
            run = self.run
            if run is not None and time.time() >= run.get("checkpoint_at", float("inf")):       # a running test's data, kept against a crash
                run["checkpoint_at"] = time.time() + run.get("checkpoint_every", CHECKPOINT_S)
                self._checkpoint(run)
            if self._recheck_at is not None and time.time() >= self._recheck_at and self.link is not None and self.info is None:
                self._recheck_at = None                           # (set again by the answer, if that is "no answer" once more)
                self.link.check()
            self._fill_signals()
            self._state()
            if (got and self.plot_running) or self.dirty:
                self.dirty = False
                t0, t1 = self.view()
                note = "FILE %s" % self.rec.source if self.rec.loaded else ("" if self.plot_running else "PAUSED - Run plot or Newest to resume")
                at = self.chart.draw(self.rec, self.shown(), t0, t1, self.trip_c, float(self.limits["power_mode_w"]), note,
                                     "Start baseline records the Thor; ARM / GPU / Memory / Full stress record and load it", self.unit,
                                     headline=self.power_headline(self.chart.cursor_time(self.rec, t0, t1)))
                self._readouts(at)
                self._sync_scrollbar()
            if time.time() - self._summary_at > 2.0:              # the results table and the buttons, every two seconds
                self._summary_at = time.time()
                self._fill_table()
                self._set_buttons()
        except Exception as e:                                    # a fault in one tick must not end the monitor
            import traceback
            traceback.print_exc()
            try:
                self.note("internal error: %s: %s (see the terminal)" % (type(e).__name__, e), T.BAD, log=False)
            except Exception:
                pass
        self.after(TICK_MS, self._tick)

    # ------------------------------------------------------------------ closing
    def _on_close(self, restart=False):
        if self.closing:
            return
        self.closing = True
        try:
            if self.run is not None:                              # a test is running: it is aborted, and still gets its report
                self._verdict("ABORTED", "the window was closed")
                self._finish_run()
        except Exception as e:
            print("thor monitor: closing: the test report: %s: %s" % (type(e).__name__, e), file=sys.stderr)
        try:
            hidden = [n for n, v in self.vars.items() if not v.get()]
            self.settings["fan_in_tests"] = bool(self.var_fan_tests.get())       # (the tool closed with the Settings page open)
            self.settings["cpu_duty_pct"], self.settings["gpu_duty_pct"] = self.duty("arm"), self.duty("gpu")
            try:
                self.settings["fan_pct"] = self._fan_clamp(float(str(self.var_fan.get()).strip()))
            except ValueError:
                pass
            self.settings.pop("test_minutes", None)               # replaced by default_minutes (0.1.5)
            self.settings.update({"default_minutes": dict(self.defaults_min), "defaults_rev": DEFAULTS_REV, "sample_s": self._float(self.var_interval, 1, 0.2, 60),
                                  "stop_c": self.stop_c(), "hidden": hidden, "collapsed_groups": sorted(self.collapsed),
                                  "hidden_groups": sorted(k for k, v in self.group_on.items() if not v.get())})
            self.settings.pop("host", None)                       # replaced by thor_ip and thor_user (0.1.3)
            T.save_settings(self.settings)
            if self.rec.unsaved:                                  # a record never saved is kept, marked as an automatic save
                path, n = self.save_results("_autosave")
                print("thor monitor: %d unsaved samples kept in %s" % (n, path))
        except Exception as e:
            print("thor monitor: closing: %s: %s" % (type(e).__name__, e), file=sys.stderr)
        try:
            self.withdraw()
            if self.link is not None:
                if self.loads():                                  # the Thor is never left under load by closing the window
                    print("thor monitor: stopping the loads on the Thor ...")
                    self.link.stop_loads(wait=True)
                if isinstance(self.fan_mode, float):              # the fan was held by hand from here: the Thor gets it back
                    print("thor monitor: giving the fan back to the Thor's own control ...")
                    ok, text = self.link.fan_auto_now()
                    print("thor monitor: the fan: %s" % (text if ok else "NOT given back (%s); on the Thor: sudo thor_fan auto" % text))
                    self.fan_restored = ok
                self.link.close()
        finally:
            self.destroy()
        if restart:                                               # Settings > Restart now: the same command line again
            os.execv(sys.executable, [sys.executable] + sys.argv)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Thor Stress Test Monitor: live thermal plots of the Jetson Thor during stress tests.")
    ap.add_argument("--sim", action="store_true", help="run against a simulated Thor (no hardware, made-up numbers)")
    ap.add_argument("--sim-speed", type=float, default=1.0, help="simulated seconds per second with --sim (default 1)")
    ap.add_argument("--host", default=None, help="the Thor's IP address, or user@address (default: the one in Settings, %s at first)" % DEFAULT_IP)
    ap.add_argument("--load", default=None, metavar="CSV", help="open a saved result at start")
    args = ap.parse_args(argv)
    safe = safe_test_copy(ROOT)
    if safe and not (args.sim or args.load):                      # a safe test copy never reaches the real Thor (a test may be running on it)
        print("thor monitor: this folder is a SAFE TEST COPY (the file %s is in it): running against the simulated Thor.\n"
              "              Nothing is sent to the real Thor. Delete that file to use this folder for real." % SAFE_MARK)
    app = ThorMonitor(simulate=args.sim or safe, host=None if safe else args.host, sim_speed=args.sim_speed)
    if safe:
        app.title("Thor Stress Test Monitor %s   [SAFE TEST COPY: simulated Thor only]" % __version__)
        app.log("SAFE TEST COPY: the file %s is in %s, so this tool only runs against the simulated Thor" % (SAFE_MARK, ROOT))
    if args.load:
        app.after(300, lambda: app.load_file(args.load))
    app.mainloop()


if __name__ == "__main__":
    main()
