"""The pass / fail limits of the Thor Stress Test Monitor, read from test_limits.json beside the tool. No Tk.

The file is the one place the limits live: the Settings page shows them in a read-only table, the results use them, and nothing in
the tool writes the file. It is read when the tool starts. A limit that is missing, not a number or outside the range the tool
accepts falls back to its built-in value, and the problem is reported (Settings shows it in red).

Two bounds are in the code, not in the file, so no edit of the file can pass them: the loads are always stopped by 114 C (the
Thor shuts itself down at 114.5 C), and the pass limit of tj cannot be set above 110 C.
"""
import json
import os

FILE = "test_limits.json"
HARD_STOP_MAX_C = 114.0            # the highest temperature at which the loads are stopped, whatever the file says

# key: (built-in value, lowest accepted, highest accepted, unit, what it is). None as a value: the limit is not judged.
SPEC = (
    ("tj_pass_max_c", 80.0, 40.0, 110.0, "C", "PASS limit of tj", "A test passes when its peak tj stays below this. 80 C is this Thor's first trip point."),
    ("tj_stop_c", 100.0, 50.0, HARD_STOP_MAX_C, "C", "Stop limit of tj (default)", "The loads are stopped when tj reaches this. It is the starting value of the box under the toolbar."),
    ("tj_stop_max_c", HARD_STOP_MAX_C, 50.0, HARD_STOP_MAX_C, "C", "Stop limit of tj (highest allowed)", "The highest value the stop-limit box accepts. The Thor shuts down by itself at 114.5 C."),
    ("nvme_pass_max_c", None, 30.0, 110.0, "C", "PASS limit of the NVMe drive", "A test fails when the drive's peak reaches this. Not judged while empty (null)."),
    ("board_pass_max_c", None, 30.0, 125.0, "C", "PASS limit of the board sensor", "A test fails when the board sensor's peak reaches this. Not judged while empty (null)."),
    ("vin_pass_max_w", None, 20.0, 250.0, "W", "PASS limit of the input power", "A test fails when the input power's peak reaches this. Not judged while empty (null)."),
    ("settle_drift_c", 0.5, 0.05, 10.0, "dC", "Settled within", "A test is 'still rising at the end' when its last minute is this much above the minute before."),
    ("cooldown_band_c", 5.0, 0.5, 30.0, "dC", "Cool-down band", "The cool-down time runs until tj is within this of its idle value."),
    ("fan_manual_min_pct", 30.0, 20.0, 100.0, "%", "Lowest manual fan speed", "The lowest fan speed Settings accepts when the fan is set by hand. 30 % is what this Thor idles at."),
    ("power_mode_w", 120.0, 20.0, 250.0, "W", "Power mode line", "The dashed line on the power plot. Shown for reference; not a pass / fail limit."),
)
DEFAULTS = {s[0]: s[1] for s in SPEC}


def path(root=None):
    root = root or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(root, FILE)


class Limits:
    def __init__(self, values=None, source="", problems=None, from_file=False):
        self.values = dict(DEFAULTS)
        self.values.update(values or {})
        self.source = source                  # the file's full path
        self.problems = list(problems or [])  # what was wrong with the file, in words
        self.from_file = from_file            # False: the file could not be used at all, the built-in values are in force

    def __getitem__(self, key):
        return self.values[key]

    def stop_max_c(self):
        """The highest stop limit the box accepts: the file's, never above the bound in the code."""
        return min(HARD_STOP_MAX_C, self.values["tj_stop_max_c"])

    def stop_default_c(self):
        return min(self.stop_max_c(), self.values["tj_stop_c"])

    def rows(self):
        """The table of the Settings page: [(key, name, value or None, unit, meaning, changed from the built-in value)]."""
        return [(k, name, self.values[k], unit, meaning, self.values[k] != default) for k, default, lo, hi, unit, name, meaning in SPEC]


def load(root=None):
    """The limits from test_limits.json; the built-in values for whatever the file does not give properly."""
    p = path(root)
    try:
        with open(p, encoding="utf-8") as f:
            data = json.load(f)
    except OSError:
        return Limits(source=p, problems=["%s was not found: the built-in limits are in force" % FILE])
    except ValueError as e:
        return Limits(source=p, problems=["%s is not valid JSON (%s): the built-in limits are in force" % (FILE, e)])
    given = data.get("limits") if isinstance(data, dict) else None
    if not isinstance(given, dict):
        return Limits(source=p, problems=['%s has no "limits" section: the built-in limits are in force' % FILE])
    values, problems = {}, []
    for key, default, lo, hi, unit, name, meaning in SPEC:
        if key not in given:
            problems.append("%s is missing: %s is used" % (key, "not judged" if default is None else "%g" % default))
            continue
        v = given[key]
        if isinstance(v, dict):                                   # {"value": 80, "note": "..."} is accepted too
            v = v.get("value")
        if v is None:
            if default is None:
                values[key] = None
            else:
                problems.append("%s cannot be empty: %g is used" % (key, default))
            continue
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            problems.append("%s is not a number (%r): %s is used" % (key, v, "not judged" if default is None else "%g" % default))
            continue
        if not lo <= v <= hi:
            problems.append("%s = %g is outside %g to %g: %s is used" % (key, v, lo, hi, "not judged" if default is None else "%g" % default))
            continue
        values[key] = float(v)
    for k in sorted(set(given) - {s[0] for s in SPEC}):
        problems.append("%s is not a limit this version knows: it is ignored" % k)
    lim = Limits(values, p, problems, from_file=True)
    if lim["tj_stop_c"] > lim["tj_stop_max_c"]:
        lim.problems.append("tj_stop_c %g is above tj_stop_max_c %g: %g is used" % (lim["tj_stop_c"], lim["tj_stop_max_c"], lim["tj_stop_max_c"]))
        lim.values["tj_stop_c"] = lim["tj_stop_max_c"]
    if lim["tj_pass_max_c"] >= lim["tj_stop_c"]:                  # allowed, but then no test can fail on tj: the loads stop first
        lim.problems.append("tj_pass_max_c %g is not below tj_stop_c %g: the loads would be stopped before a test could fail on tj"
                            % (lim["tj_pass_max_c"], lim["tj_stop_c"]))
    return lim
