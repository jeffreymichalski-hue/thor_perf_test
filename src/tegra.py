"""The Thor's statistics: reading a tegrastats line, the record of a test session, and its CSV file. No Tk, no network.

A sample is a flat dict whose keys are the CSV's columns:
    time            the PC's clock when the line arrived (ISO, to the millisecond)
    t_s             seconds since the record's first sample
    tj_c, cpu_c, gpu_c, soc012_c, soc345_c, ...   every temperature tegrastats reports, deg C (a column per thermal zone)
    vin_w, cpu_rail_w, gpu_rail_w                 input power and the two rails, W
    cpu_load_pct, gpu_load_pct                    average load of the CPU cores, load of the GPU, %
    cpu_mhz, ram_mb                               the fastest core's clock, memory in use
    nvme_c, board_c, board2_c                     the NVMe drive's and the board sensor's temperatures, deg C, when the Thor reports them
    fan_rpm, fan_pct                              the fan's speed and its drive (PWM, % of full), when the Thor reports them
    test            the stress test running when the sample was taken: "" or the loads joined by "+": "arm", "gpu", "mem",
                    "arm+gpu+mem", ...
    event           what happened at this sample ("ARM stress started", ...), empty otherwise
"""
import csv
import math
import os
import re
from datetime import datetime

NAN = float("nan")
TEMP_ORDER = ("tj_c", "cpu_c", "gpu_c", "soc012_c", "soc345_c")
BOARD_TEMPS = ("nvme_c", "board_c", "board2_c")     # outside the chip: the NVMe drive, the board's tmp451 sensor (its own and its remote reading)
POWER = ("vin_w", "cpu_rail_w", "gpu_rail_w")
LOAD = ("cpu_load_pct", "gpu_load_pct")
FAN = ("fan_pct", "fan_rpm")                    # recorded when the Thor reports them: the drive goes with the loads (%), the speed has its own band
OTHER = ("cpu_mhz", "ram_mb")
LABELS = {"tj_c": "tj (hottest junction)", "cpu_c": "cpu", "gpu_c": "gpu", "soc012_c": "soc012", "soc345_c": "soc345",
          "nvme_c": "NVMe drive", "board_c": "board sensor", "board2_c": "board sensor (remote)",
          "vin_w": "Total input (VIN)", "cpu_rail_w": "CPU rail", "gpu_rail_w": "GPU rail",
          "cpu_load_pct": "CPU load (average)", "gpu_load_pct": "GPU load", "fan_pct": "Fan drive (PWM)", "fan_rpm": "Fan speed"}
GROUPS = (("Temperature", "\u00b0C"), ("Power", "W"), ("Load", "%"), ("Fan", "RPM"))
LOAD_NAMES = (("arm", "ARM"), ("gpu", "GPU"), ("mem", "Memory"))     # the loads a test is made of, in the order they are named


def test_name(test):
    """A test's label in words: "arm" -> "ARM stress", "arm+gpu+mem" -> "ARM + GPU + Memory stress"."""
    parts = [p for p in str(test or "").split("+") if p]
    if not parts:
        return ""
    names = dict(LOAD_NAMES)
    return " + ".join(names.get(p, p) for p in parts) + " stress"


def test_label(kinds):
    """The loads running, as the samples record them: joined by "+" in the fixed order."""
    return "+".join(k for k, _ in LOAD_NAMES if k in kinds)

_RE_TIME = re.compile(r"^(\d\d-\d\d-\d{4} \d\d:\d\d:\d\d) ")
_RE_CPU = re.compile(r"CPU \[([^\]]*)\]")
_RE_CORE = re.compile(r"(\d+)%@(\d+)")
_RE_GPU = re.compile(r"GR3D_FREQ (\d+)%")
_RE_TEMP = re.compile(r"(\w+)@(-?\d+(?:\.\d+)?)C")
_RE_POWER = re.compile(r"(?:^| )(\w+) (\d+)mW")
_RE_RAM = re.compile(r"RAM (\d+)/(\d+)MB")
_RAILS = {"VIN": "vin_w", "VDD_CPU_SOC_MSS": "cpu_rail_w", "VDD_GPU": "gpu_rail_w"}


UNITS = {"C": "\u00b0C", "F": "\u00b0F"}


def to_unit(c, unit="C"):
    """A temperature held in deg C, in the display unit ("C" or "F")."""
    return c * 1.8 + 32.0 if unit == "F" else c


def from_unit(v, unit="C"):
    return (v - 32.0) / 1.8 if unit == "F" else v


def delta_unit(dc, unit="C"):
    """A temperature difference (a margin, a rise) in the display unit."""
    return dc * 1.8 if unit == "F" else dc


def label(name):
    return LABELS.get(name, name[:-2] if name.endswith("_c") else name)


def group_of(name):
    return ("Temperature" if name.endswith("_c") else "Power" if name.endswith("_w") else "Load" if name.endswith("_pct")
            else "Fan" if name.endswith("_rpm") else "")


_RE_TMP = re.compile(r"^TMP nvme=(-?\d*) board=(-?\d*) board2=(-?\d*)\s*$")


def parse_board_temps(line):
    """A line of the statistics stream with the temperatures outside the chip ("TMP nvme=41850 board=38000 board2=40500", in
    thousandths of a deg C as the Thor's hardware-monitor files give them) as {"nvme_c": .., "board_c": .., "board2_c": ..} with
    what it holds, or None when the line is not one. A reading outside -40..150 C is left out as a sensor fault."""
    m = _RE_TMP.match(line)
    if not m:
        return None
    out = {}
    for name, raw in zip(BOARD_TEMPS, m.groups()):
        if raw not in ("", "-"):
            c = int(raw) / 1000.0
            if -40.0 <= c <= 150.0:
                out[name] = c
    return out


_RE_GPUUTIL = re.compile(r"^GPU util=\s*(\S*)\s*$")


def parse_gpu_util(line):
    """A GPU line of the statistics stream ("GPU util=97", from nvidia-smi on the Thor) as {"gpu_load_pct": 97.0}, an empty dict
    when nvidia-smi gave no number ("[N/A]", or it is not installed), or None when the line is not a GPU line."""
    m = _RE_GPUUTIL.match(line)
    if not m:
        return None
    try:
        v = float(m.group(1))
    except ValueError:
        return {}
    return {"gpu_load_pct": v} if 0.0 <= v <= 100.0 else {}


_RE_FAN = re.compile(r"^FAN rpm=(\d*) pwm=(\d*)\s*$")


def parse_fan(line):
    """A fan line of the statistics stream ("FAN rpm=3210 pwm=128") as {"fan_rpm": .., "fan_pct": ..} with what it holds, an
    empty dict when the Thor reports neither, or None when the line is not a fan line. The drive is taken as 0..255."""
    m = _RE_FAN.match(line)
    if not m:
        return None
    out = {}
    if m.group(1):
        out["fan_rpm"] = float(m.group(1))
    if m.group(2):
        out["fan_pct"] = min(100.0, int(m.group(2)) / 255.0 * 100.0)
    return out


def parse_line(line):
    """One tegrastats line as {column: value} (no time, test or event), or None when the line is not a whole sample (a line cut
    off in transit, a message from ssh)."""
    cpu = _RE_CPU.search(line)
    if not cpu:
        return None
    cores = [(int(a), int(b)) for a, b in _RE_CORE.findall(cpu.group(1))]
    if not cores:
        return None
    out = {"cpu_load_pct": sum(c[0] for c in cores) / float(len(cores)), "cpu_mhz": float(max(c[1] for c in cores))}
    gpu = _RE_GPU.search(line)
    if gpu:                                  # the Thor's tegrastats gives no GPU percentage ("GR3D_FREQ @[1385,1385,1385]"): the
        out["gpu_load_pct"] = float(gpu.group(1))                # load then comes from the stream's "GPU util=" line (nvidia-smi)
    for name, v in _RE_TEMP.findall(line):
        out[name.lower() + "_c"] = float(v)
    for name, mw in _RE_POWER.findall(line):
        if name in _RAILS and _RAILS[name] not in out:           # the first figure of "now/average/peak"
            out[_RAILS[name]] = int(mw) / 1000.0
    ram = _RE_RAM.search(line)
    if ram:
        out["ram_mb"] = float(ram.group(1))
    m = _RE_TIME.match(line)
    if m:
        out["_thor_time"] = m.group(1)
    return out if any(k.endswith("_c") for k in out) else None


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return NAN


def ok(v):
    return isinstance(v, (int, float)) and not math.isnan(v)


class Record:
    """A session's samples, oldest first, and where they came from."""

    def __init__(self):
        self.samples = []
        self.t0 = None                 # the PC's clock (time.time()) at the first sample
        self.source = ""               # the Thor's name for a live record, the file's name for a loaded one
        self.loaded = False
        self.saved_n = 0               # how many samples the last save wrote
        self._temps = []
        self._fan = []                 # the fan columns seen

    def __len__(self):
        return len(self.samples)

    @property
    def unsaved(self):
        return (not self.loaded) and len(self.samples) > self.saved_n

    def clear(self):
        self.samples, self.t0, self.loaded, self.saved_n, self._temps, self._fan = [], None, False, 0, [], []

    def temps(self):
        """The temperature columns seen: tj and the chip's zones first, then any other zone, then the NVMe drive and the board."""
        return ([n for n in TEMP_ORDER if n in self._temps] + sorted(n for n in self._temps if n not in TEMP_ORDER + BOARD_TEMPS)
                + [n for n in BOARD_TEMPS if n in self._temps])

    def names(self):
        return self.temps() + list(POWER) + list(LOAD) + [n for n in FAN if n in self._fan]

    def columns(self):
        return ["time", "t_s"] + self.names() + list(OTHER) + ["test", "event"]

    def _see(self, s):
        for k in s:
            if k.endswith("_c") and k not in self._temps:
                self._temps.append(k)
            elif k in FAN and k not in self._fan and ok(s[k]):
                self._fan.append(k)

    def add(self, values, now, test="", event=""):
        """Append a parsed line taken at the PC time now (time.time()); returns the sample."""
        if self.t0 is None:
            self.t0 = now
        s = {k: v for k, v in values.items() if not k.startswith("_")}
        s["time"] = datetime.fromtimestamp(now).isoformat(sep=" ", timespec="milliseconds")
        s["t_s"] = now - self.t0
        s["test"], s["event"] = test, event
        self._see(s)
        self.samples.append(s)
        return s

    def mark(self, text):
        """Note an event on the newest sample (events that arrive between samples join with '; ')."""
        if self.samples:
            s = self.samples[-1]
            s["event"] = (s["event"] + "; " + text) if s.get("event") else text

    def last(self):
        return self.samples[-1] if self.samples else None

    def part(self, t_from, t_to=None):
        """A record of its own holding the samples from the time t_from (s) on, up to t_to: a test's data, for its files and plot."""
        r = Record()
        r.samples = [s for s in self.samples if s["t_s"] >= t_from and (t_to is None or s["t_s"] <= t_to)]
        r.t0, r.source = self.t0, self.source
        for s in r.samples:
            r._see(s)
        return r

    def span(self):
        return (self.samples[-1]["t_s"] - self.samples[0]["t_s"]) if len(self.samples) > 1 else 0.0

    def peak(self, name):
        vals = [s[name] for s in self.samples if ok(s.get(name))]
        return max(vals) if vals else NAN

    def running_mean(self, name, seconds=10.0, at=None):
        """The average of a signal over the last `seconds` up to the time `at` (s; None: the newest sample): the running average
        shown above the plot. A load at a duty cycle switches many times a second, far faster than the samples arrive, so single
        samples jump between its high and its low; the average over some seconds is the number to read. NAN with no samples there."""
        if not self.samples:
            return NAN
        at = self.samples[-1]["t_s"] if at is None else at
        vals = []
        for s in reversed(self.samples):
            if s["t_s"] > at:
                continue
            if s["t_s"] <= at - seconds:
                break
            if ok(s.get(name)):
                vals.append(s[name])
        return sum(vals) / len(vals) if vals else NAN

    def periods(self):
        """The stretches under test: [(test, first index, last index)]."""
        out, start, cur = [], None, ""
        for i, s in enumerate(self.samples):
            t = s.get("test") or ""
            if t != cur:
                if cur:
                    out.append((cur, start, i - 1))
                start, cur = i, t
        if cur:
            out.append((cur, start, len(self.samples) - 1))
        return out

    def events(self):
        return [(s["t_s"], s["event"]) for s in self.samples if s.get("event")]

    # ------------------------------------------------------------------ the CSV file
    def save_csv(self, path):
        cols = self.columns()
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(cols + [SCHEMA_COL])                       # the file says which layout it has (0.1.41), in its last column
            first = True
            for s in self.samples:
                row = []
                for c in cols:
                    v = s.get(c, "")
                    if isinstance(v, float):
                        v = "" if math.isnan(v) else ("%.3f" % v)
                    row.append(v)
                row.append(CSV_SCHEMA if first else "")           # (once, in the first row: it is the same for the whole file)
                first = False
                w.writerow(row)
        self.saved_n = len(self.samples)
        return len(self.samples)

    @classmethod
    def load_csv(cls, path):
        """A record read back from a file this tool saved, of this version or an older one. Raises ValueError when the file is
        not one. The columns are found by their names, never by their place, so a file with fewer columns (an older version, or a
        Thor that reported less) or with more (a newer version) loads; a column missing from the file is simply empty. A file
        written with an older layout is brought up to today's names first (csv_upgrade). rec.schema is the layout the file had;
        rec.schema_note says so when that is not today's."""
        rec = cls()
        with open(path, newline="") as f:
            rd = csv.DictReader(f)
            raw = [c for c in (rd.fieldnames or []) if c]
            schema, names = None, None
            for row in rd:
                if schema is None:                                # the first row tells the layout; files before 0.1.41 have no such column
                    v = _num(row.get(SCHEMA_COL))
                    schema = int(v) if ok(v) and v >= 1 else 1
                    names = csv_upgrade(raw, schema)              # {the file's column: today's name}
                    cols = [n for n in names.values()]
                    if "t_s" not in cols or not any(c.endswith("_c") for c in cols):
                        raise ValueError("not a Thor thermal test file (no t_s and temperature columns)")
                row = {names[c]: row.get(c) for c in raw if c in names}
                t = _num(row.get("t_s"))
                if math.isnan(t):
                    continue
                s = {"time": row.get("time") or "", "t_s": t, "test": (row.get("test") or "").strip(), "event": (row.get("event") or "").strip()}
                for c in row:
                    if c not in s:
                        s[c] = _num(row.get(c))
                rec._see(s)
                rec.samples.append(s)
            if schema is None and ("t_s" not in raw or not any(c.endswith("_c") for c in raw)):
                raise ValueError("not a Thor thermal test file (no t_s and temperature columns)")
        if not rec.samples:
            raise ValueError("the file has no samples")
        rec.loaded, rec.source, rec.saved_n = True, os.path.basename(path), len(rec.samples)
        rec.schema = schema or 1
        rec.schema_note = ""
        if rec.schema < CSV_SCHEMA:
            rec.schema_note = "a file of an older version (layout %d; today's is %d): loaded" % (rec.schema, CSV_SCHEMA)
        elif rec.schema > CSV_SCHEMA:
            rec.schema_note = ("a file of a NEWER version of the tool (layout %d; this version knows %d): the columns this version knows "
                               "are loaded, anything else is shown as it is" % (rec.schema, CSV_SCHEMA))
        return rec


# ---------------------------------------------------------------------- the layout (schema) of the CSV files (0.1.41)
# Every recording is a plain CSV with one header row. So that recordings made by one version stay loadable in every later one:
#   * columns are found by NAME. A missing column is empty, an unknown one is kept as it is; the order does not matter.
#   * the file carries its layout number in its last column, "schema" (the number in the first data row). Files written
#     before 0.1.41 have no such column: they are layout 1.
#   * when a later version renames or re-scales a column, the layout number goes up by one and the change is written into
#     CSV_CHANGES below, as {the old layout: {old column name: new column name}}. load_csv then brings an old file up to
#     today's names step by step. A column that is dropped is mapped to None. Nothing is ever taken out of CSV_CHANGES.
# Layout 1: 0.1.0 to 0.1.40 (no "schema" column).   Layout 2: 0.1.41, the same columns plus "schema".
SCHEMA_COL = "schema"
CSV_SCHEMA = 2
CSV_CHANGES = {1: {}}                 # layout 1 -> 2: no column was renamed


def csv_upgrade(columns, schema):
    """{column of the file: today's name} for a file written with layout `schema` (None: the column is dropped)."""
    names = {c: c for c in columns if c != SCHEMA_COL}
    for step in range(max(1, int(schema)), CSV_SCHEMA):           # each change since the file was written, in order
        change = CSV_CHANGES.get(step, {})
        names = {c: change.get(n, n) for c, n in names.items() if n is not None}
    return {c: n for c, n in names.items() if n}


def _mean(vals):
    vals = [v for v in vals if ok(v)]
    return sum(vals) / len(vals) if vals else NAN


def summarize(rec, trip_c=80.0, limits=None):
    """A figure set per stretch under test: what the report and the table under the chart show. trip_c: the pass limit of tj.
    limits: the other limits (src/limits.py): settle_drift_c, cooldown_band_c, and the optional pass limits nvme_pass_max_c,
    board_pass_max_c and vin_pass_max_w (None: not judged). "fails" lists in words every limit a test went over."""
    L = limits or {}
    band = L.get("cooldown_band_c") or 5.0
    drift_lim = L.get("settle_drift_c") or 0.5
    out = []
    S = rec.samples
    for test, a, b in rec.periods():
        seg = S[a:b + 1]
        t_a, t_b = S[a]["t_s"], S[b]["t_s"]
        win = lambda lo, hi, key: [s.get(key, NAN) for s in S if lo <= s["t_s"] < hi]
        hot = max(seg, key=lambda s: s.get("tj_c", NAN) if ok(s.get("tj_c")) else -1e9)
        peak = hot.get("tj_c", NAN)
        zones = [n for n in rec.temps() if n != "tj_c" and n not in BOARD_TEMPS and ok(hot.get(n))]      # the chip's zones
        base = _mean(win(max(0.0, t_a - 60), t_a, "tj_c"))
        if not ok(base):
            base = S[a].get("tj_c", NAN)
        steady, earlier = _mean(win(t_b - 60, t_b + 0.001, "tj_c")), _mean(win(t_b - 120, t_b - 60, "tj_c"))
        cool = next((s["t_s"] - t_b for s in S[b + 1:] if ok(s.get("tj_c")) and s["tj_c"] <= base + band), None)
        vin = [s.get("vin_w", NAN) for s in seg if ok(s.get("vin_w"))]
        nvme_peak = max([s["nvme_c"] for s in seg if ok(s.get("nvme_c"))] or [NAN])
        board_peak = max([s[n] for s in seg for n in ("board_c", "board2_c") if ok(s.get(n))] or [NAN])
        fails, over = [], []                     # in words (deg C, for the report), and as (name, value, limit, unit) for the window
        if not (ok(peak) and peak < trip_c):
            fails.append("tj %.1f C reached the %g C limit" % (peak, trip_c) if ok(peak) else "no tj reading")
            over.append(("tj", peak, trip_c, "C"))
        for name, value, key, unit in (("NVMe drive", nvme_peak, "nvme_pass_max_c", "C"), ("board sensor", board_peak, "board_pass_max_c", "C"),
                                       ("input power", max(vin) if vin else NAN, "vin_pass_max_w", "W")):
            lim = L.get(key)
            if lim is not None and ok(value) and value >= lim:
                fails.append("%s %.1f %s reached the %g %s limit" % (name, value, unit, lim, unit))
                over.append((name, value, lim, unit))
        drift = (steady - earlier) if ok(steady) and ok(earlier) else NAN
        out.append({
            "test": test, "name": test_name(test), "start": S[a].get("time", ""), "t_start": t_a, "t_end": t_b,
            "minutes": (t_b - t_a) / 60.0, "base": base, "peak": peak, "t_peak": hot["t_s"],
            "hottest": label(max(zones, key=lambda n: hot[n])) if zones else "", "steady": steady,
            "drift": drift, "settled": (abs(drift) < drift_lim) if ok(drift) else None, "rising": ok(drift) and drift >= drift_lim,
            "rise": peak - base, "margin": trip_c - peak, "cool_s": cool,
            "vin_avg": _mean(vin), "vin_peak": max(vin) if vin else NAN,
            "cpu_w": _mean(s.get("cpu_rail_w", NAN) for s in seg), "gpu_w": _mean(s.get("gpu_rail_w", NAN) for s in seg),
            "cpu_load": _mean(s.get("cpu_load_pct", NAN) for s in seg), "gpu_load": _mean(s.get("gpu_load_pct", NAN) for s in seg),
            "fan_peak": max([s["fan_rpm"] for s in seg if ok(s.get("fan_rpm"))] or [NAN]),
            "nvme_peak": nvme_peak, "board_peak": board_peak, "fails": fails, "over": over,
            "ram_peak": max([s["ram_mb"] for s in seg if ok(s.get("ram_mb"))] or [NAN]),
            "passed": not fails})
    return out


# ---------------------------------------------------------------------- one test: its limits, its figures, its report
_JUDGED = (("NVMe drive", ("nvme_c",), "nvme_pass_max_c", "C"), ("board sensor", ("board_c", "board2_c"), "board_pass_max_c", "C"),
           ("input power", ("vin_w",), "vin_pass_max_w", "W"))


def sample_over(sample, trip_c=80.0, limits=None):
    """The limits one sample has reached: [(name, value, limit, unit)], empty when it is inside them all. This is what stops a
    running test: tj at the pass limit, and the NVMe drive, the board sensor and the input power at theirs when they are set."""
    L = limits or {}
    out = []
    tj = sample.get("tj_c")
    if ok(tj) and tj >= trip_c:
        out.append(("tj", tj, trip_c, "C"))
    for name, cols, key, unit in _JUDGED:
        lim = L.get(key)
        vals = [sample[c] for c in cols if ok(sample.get(c))]
        if lim is not None and vals and max(vals) >= lim:
            out.append((name, max(vals), lim, unit))
    return out


_RE_VERDICT = re.compile(r": (PASS|FAIL|ABORTED)(?: \((.*?)\))?(?:; |$)")


def verdict_in_events(rec, t_start, t_end):
    """The verdict the tool wrote into the record when a test ended ("ARM stress: FAIL (tj ...)"), as (outcome, reason), or None
    for a test with none (a record of an earlier version, a test still running). A saved file keeps its verdicts this way."""
    for t, e in rec.events():
        if t_end - 2.0 <= t <= t_end + 30.0:
            m = _RE_VERDICT.search(e)
            if m:
                return m.group(1), m.group(2) or ""
    return None


def over_words(over):
    name, value, limit, unit = over
    return "%s %.1f %s reached the %g %s limit" % (name, value, unit, limit, unit)


def run_metrics(samples, trip_c=80.0, limits=None):
    """A test's figures against the limits, one row per performance metric: [{"name", "value", "unit", "limit", "result"}].
    result: "PASS" or "FAIL" for a metric with a limit, "not judged" for one whose limit is empty, "" for a figure given for
    information. unit "C": a temperature (the window shows it in its own unit). A metric the Thor did not report is left out,
    except tj: a test with no tj reading fails."""
    L = limits or {}
    peak = lambda cols: max([s[c] for s in samples for c in cols if ok(s.get(c))] or [NAN])
    mean = lambda col: _mean(s.get(col, NAN) for s in samples)
    rows = []
    add = lambda name, value, unit, limit=None, result="": rows.append({"name": name, "value": value, "unit": unit, "limit": limit, "result": result})
    tj = peak(("tj_c",))
    add("tj peak (hottest junction)", tj, "C", trip_c, "PASS" if ok(tj) and tj < trip_c else "FAIL")
    for name, cols, key, unit in _JUDGED:
        v, lim = peak(cols), L.get(key)
        if ok(v):
            add("%s peak" % name, v, unit, lim, "not judged" if lim is None else ("PASS" if v < lim else "FAIL"))
    for name, col, unit in (("cpu zone peak", "cpu_c", "C"), ("gpu zone peak", "gpu_c", "C"), ("soc012 zone peak", "soc012_c", "C"),
                            ("soc345 zone peak", "soc345_c", "C"), ("CPU rail peak", "cpu_rail_w", "W"), ("GPU rail peak", "gpu_rail_w", "W")):
        v = peak((col,))
        if ok(v):
            add(name, v, unit)
    for name, col, unit, f in (("input power average", "vin_w", "W", mean), ("CPU load average", "cpu_load_pct", "%", mean),
                               ("GPU load average", "gpu_load_pct", "%", mean), ("fan speed peak", "fan_rpm", "RPM", lambda c: peak((c,))),
                               ("fan drive peak", "fan_pct", "%", lambda c: peak((c,)))):
        v = f(col)
        if ok(v):
            add(name, v, unit)
    ram = peak(("ram_mb",))
    if ok(ram):
        add("memory in use peak", ram / 1024.0, "GB")
    return rows


def run_report(run):
    """The text report of one test (test_results/..._report.txt). run: outcome, reason, name, host, thor, mode, started, asked_s,
    ran_s, metrics (run_metrics), limits_file, data_file, events [(time text, event)], version. Temperatures are in deg C."""
    title = "Thor Stress Test Monitor %s - Test Report" % run.get("version", "")
    asked, ran = run.get("asked_s", 0.0) / 60.0, run.get("ran_s", 0.0) / 60.0
    L = [title, "=" * len(title), "",
         "Result:       %s" % run["outcome"]]
    if run.get("reason"):
        L.append("Reason:       %s" % run["reason"])
    L += ["Test:         %s" % run.get("name", ""),
          "Thor:         %s" % "   ".join(x for x in (run.get("host", ""), run.get("thor", ""), ("power mode %s" % run["mode"]) if run.get("mode") else "") if x),
          "Started:      %s" % run.get("started", ""),
          "Test time:    %.1f min run of %g min asked" % (ran, round(asked, 2)),
          "Fan:          %s" % (run.get("fan_text") or "the Thor's own control"),
          "Limits file:  %s" % run.get("limits_file", ""),
          "Data file:    %s" % run.get("data_file", ""), ""]
    val = lambda r: "-" if not ok(r["value"]) else ("%.1f %s" % (r["value"], r["unit"]))
    lim = lambda r: "" if r["result"] == "" else ("not set" if r["limit"] is None else "below %g %s" % (r["limit"], r["unit"]))
    table = [("Metric", "Measured", "Limit", "Result")] + [(r["name"], val(r), lim(r), r["result"] or "-") for r in run.get("metrics", [])]
    full = ran >= asked - 3.0 / 60.0
    table.append(("test ran its full time", "%.1f min" % ran, "%g min" % round(asked, 2), "PASS" if full else "STOPPED EARLY"))
    w = [max(len(row[i]) for row in table) for i in range(4)]
    for n, row in enumerate(table):
        L.append("  ".join(c.ljust(w[i]) for i, c in enumerate(row)).rstrip())
        if n == 0:
            L.append("  ".join("-" * x for x in w))
    judged = [r for r in run.get("metrics", []) if r["result"] in ("PASS", "FAIL")]
    L += ["", "%d of %d judged metrics passed. A metric marked \"not judged\" has no limit in the limits file; \"-\" is for information."
          % (sum(1 for r in judged if r["result"] == "PASS"), len(judged))]
    L += ["", "Events"]
    L += ["  %s  %s" % (t, e) for t, e in run.get("events", [])] or ["  (none)"]
    return "\n".join(L) + "\n"


def report(rec, trip_c=80.0, title="Thor thermal test", limits=None, limits_file=""):
    """The text summary saved beside the CSV."""
    L = [title, "=" * len(title), "source: %s" % (rec.source or "?"),
         "%d samples over %.1f min" % (len(rec), rec.span() / 60.0) + (", from %s" % rec.samples[0].get("time", "") if rec.samples else ""),
         "pass limit of tj: %g C" % trip_c]
    lim = limits or {}
    extra = [("NVMe drive", "nvme_pass_max_c", "C"), ("board sensor", "board_pass_max_c", "C"), ("input power", "vin_pass_max_w", "W")]
    L.append("other pass limits: " + ", ".join("%s %s" % (n, ("%g %s" % (lim[k], u)) if lim.get(k) is not None else "not judged") for n, k, u in extra))
    if limits_file:
        L.append("limits file: %s" % limits_file)
    f = lambda v, fmt="%.1f": (fmt % v) if ok(v) else "-"
    periods = summarize(rec, trip_c, limits)
    if not periods:
        L.append("")
        L.append("No stress test in this record (baseline only): tj peak %s C, input power peak %s W" % (f(rec.peak("tj_c")), f(rec.peak("vin_w"))))
    for n, s in enumerate(periods, 1):
        settled = "-" if s["settled"] is None else ("settled" if s["settled"] else "still changing")
        said = verdict_in_events(rec, s["t_start"], s["t_end"])        # the verdict the tool gave when the test ended, where there is one
        verdict = ("%s: %s" % said if said[1] else said[0]) if said else ("PASS" if s["passed"] else "FAIL: " + "; ".join(s["fails"]))
        L += ["", "Test %d: %s, started %s, %.1f min   [%s]" % (n, s["name"], s["start"], s["minutes"], verdict),
              "  Load                   CPU %s%%   GPU %s%%" % (f(s["cpu_load"], "%.0f"), f(s["gpu_load"], "%.0f")),
              "  Idle before load       %s C" % f(s["base"]),
              "  Peak (tj)              %s C   hottest zone: %s" % (f(s["peak"]), s["hottest"] or "-"),
              "  Final minute           %s C   (%s C vs the minute before: %s)" % (f(s["steady"]), f(s["drift"], "%+.2f"), settled),
              "  Rise over idle         %s C" % f(s["rise"]),
              "  Margin to %g C limit   %s C" % (trip_c, f(s["margin"])),
              "  Input power (VIN)      %s W average, %s W peak" % (f(s["vin_avg"]), f(s["vin_peak"])),
              "  CPU rail / GPU rail    %s W / %s W average" % (f(s["cpu_w"]), f(s["gpu_w"])),
              "  NVMe drive, peak       %s C" % f(s["nvme_peak"]),
              "  Board sensor, peak     %s C" % f(s["board_peak"]),
              "  Fan speed, peak        %s RPM" % f(s["fan_peak"], "%.0f"),
              "  Memory in use, peak    %s MB" % f(s["ram_peak"], "%.0f"),
              "  Cool-down to idle+5 C  %s" % (("%.0f s" % s["cool_s"]) if s["cool_s"] is not None else "not reached in the record")]
    ev = rec.events()
    if ev:
        L += ["", "Events"] + ["  %7.1f s  %s" % (t, e) for t, e in ev]
    return "\n".join(L) + "\n"
