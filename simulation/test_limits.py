"""The pass / fail limits: test_limits.json as delivered, and what the loader does with a file that was edited badly."""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src import limits as LM          # noqa: E402
from src import tegra as TG           # noqa: E402


def write(tmp_path, limits, **more):
    d = dict(more)
    d["limits"] = limits
    (tmp_path / LM.FILE).write_text(json.dumps(d), encoding="utf-8")
    return LM.load(str(tmp_path))


def good():
    return {"tj_pass_max_c": 80, "tj_stop_c": 100, "tj_stop_max_c": 114, "nvme_pass_max_c": None, "board_pass_max_c": None,
            "vin_pass_max_w": None, "settle_drift_c": 0.5, "cooldown_band_c": 5, "fan_manual_min_pct": 30, "power_mode_w": 120}


def test_delivered_file_matches_the_built_in_limits():
    """The file in the project is complete, clean, and says what the code would use without it; it carries the warning."""
    lim = LM.load()
    assert lim.from_file and lim.problems == [], lim.problems
    assert lim.source == os.path.join(ROOT, "test_limits.json") and os.path.isabs(lim.source)
    assert lim.values == LM.DEFAULTS
    assert not any(changed for *_, changed in lim.rows()) and [r[0] for r in lim.rows()] == [s[0] for s in LM.SPEC]
    raw = json.load(open(lim.source, encoding="utf-8"))
    assert "DAMAGE THE THOR" in raw["_warning"].upper() and set(raw["limits"]) == set(LM.DEFAULTS)
    assert lim["tj_pass_max_c"] == 80.0 and lim.stop_default_c() == 100.0 and lim.stop_max_c() == 114.0


def test_missing_or_broken_file_uses_the_built_in_limits(tmp_path):
    lim = LM.load(str(tmp_path))
    assert not lim.from_file and lim.values == LM.DEFAULTS and "was not found" in lim.problems[0]
    (tmp_path / LM.FILE).write_text("{ not json", encoding="utf-8")
    lim = LM.load(str(tmp_path))
    assert not lim.from_file and lim.values == LM.DEFAULTS and "not valid JSON" in lim.problems[0]
    (tmp_path / LM.FILE).write_text("[1, 2]", encoding="utf-8")
    assert 'no "limits" section' in LM.load(str(tmp_path)).problems[0]


def test_edited_values_are_used_and_marked(tmp_path):
    g = good()
    g.update(tj_pass_max_c=75, nvme_pass_max_c=70, vin_pass_max_w={"value": 150, "note": "bench supply"})
    lim = write(tmp_path, g, _warning="x")
    assert lim.problems == [] and lim["tj_pass_max_c"] == 75.0 and lim["nvme_pass_max_c"] == 70.0 and lim["vin_pass_max_w"] == 150.0
    changed = {r[0] for r in lim.rows() if r[-1]}
    assert changed == {"tj_pass_max_c", "nvme_pass_max_c", "vin_pass_max_w"}


def test_bad_values_fall_back_and_are_reported(tmp_path):
    g = good()
    g.update(tj_pass_max_c=150, tj_stop_c="hot", settle_drift_c=None, cooldown_band_c=True, extra_limit=3)
    del g["power_mode_w"]
    lim = write(tmp_path, g)
    assert lim["tj_pass_max_c"] == 80.0 and lim["tj_stop_c"] == 100.0 and lim["settle_drift_c"] == 0.5 and lim["cooldown_band_c"] == 5.0
    assert lim["power_mode_w"] == 120.0
    said = " | ".join(lim.problems)
    for part in ("tj_pass_max_c = 150 is outside 40 to 110", "tj_stop_c is not a number", "settle_drift_c cannot be empty",
                 "cooldown_band_c is not a number", "power_mode_w is missing", "extra_limit is not a limit"):
        assert part in said, (part, said)


def test_no_file_can_raise_the_stop_above_the_bound_in_the_code(tmp_path):
    g = good()
    g.update(tj_stop_c=130, tj_stop_max_c=200)
    lim = write(tmp_path, g)
    assert lim.stop_max_c() == LM.HARD_STOP_MAX_C == 114.0 and lim.stop_default_c() == 100.0 and len(lim.problems) == 2
    g = good()
    g.update(tj_stop_c=105, tj_stop_max_c=90)                 # a default above the highest allowed: brought down, and said
    lim = write(tmp_path, g)
    assert lim.stop_default_c() == 90.0 and any("above tj_stop_max_c" in p for p in lim.problems)
    g = good()
    g.update(tj_pass_max_c=105)                               # a pass limit not below the stop: allowed, but said
    assert any("not below tj_stop_c" in p for p in write(tmp_path, g).problems)


def record(peak_tj=60.0, nvme=45.0, vin=90.0):
    rec = TG.Record()
    for i in range(240):
        test = "arm" if 60 <= i < 180 else ""
        tj = peak_tj if test else 35.0
        rec.add({"tj_c": tj, "cpu_c": tj - 1, "nvme_c": nvme if test else 30.0, "vin_w": vin if test else 20.0}, 1000.0 + i, test)
    return rec


def test_results_follow_the_limits():
    rec = record()
    s, = TG.summarize(rec, 80.0, dict(LM.DEFAULTS))
    assert s["passed"] and s["fails"] == [] and s["over"] == []
    s, = TG.summarize(rec, 55.0, dict(LM.DEFAULTS))                        # the pass limit of tj under the peak
    assert not s["passed"] and s["over"] == [("tj", 60.0, 55.0, "C")] and "tj 60.0 C reached the 55 C limit" in s["fails"][0]
    lim = dict(LM.DEFAULTS, nvme_pass_max_c=40.0, vin_pass_max_w=85.0)     # the optional limits, once given
    s, = TG.summarize(rec, 80.0, lim)
    assert not s["passed"] and [o[0] for o in s["over"]] == ["NVMe drive", "input power"], s["over"]
    text = TG.report(rec, 80.0, "t", lim, "/x/test_limits.json")
    assert "FAIL: NVMe drive 45.0 C reached the 40 C limit; input power 90.0 W reached the 85 W limit" in text, text
    assert "limits file: /x/test_limits.json" in text and "PASS" not in text.split("Test 1")[1].split("\n")[0]
