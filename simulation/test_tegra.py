"""The tegrastats reader, the record and its CSV file (no Tk, no Thor)."""
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from src import tegra as TG

# lines as the Thor (Jetson Linux r39.2.2) printed them on Dec 2 2026: idle with the GPU asleep, and all 14 cores loaded
IDLE = ("12-02-2026 23:26:00 RAM 4407/125747MB (lfb 6x4MB) SWAP 0/2048MB (cached 0MB) CPU [0%@972,2%@972,0%@972,0%@972,0%@972,0%@972,4%@972,"
        "0%@972,0%@972,0%@972,0%@972,0%@972,0%@972,0%@972] EMC_FREQ 0%@2750 GR3D_FREQ @[314,314,314] NVENC0_FREQ @314 NVENC1_FREQ @314 "
        "NVDEC0_FREQ @314 NVDEC1_FREQ @314 NVJPG0_FREQ @314 VIC off OFA_FREQ @314 PVA0_FREQ off APE 300 cpu@34.093C/36.312C tj@35.656C/37C "
        "soc012@34.031C/35.906C gpu@35.656C/37C soc345@35.281C/36.406C VDD_GPU 2367mW/992mW/3947mW VDD_CPU_SOC_MSS 5131mW/6077mW/7894mW "
        "VIN_SYS_5V0 5342mW/5873mW/6865mW VIN 19766mW/18670mW/34822mW oc1_event_cnt 0 oc2_event_cnt 0 oc3_event_cnt 0")
LOADED = ("12-02-2026 23:34:17 RAM 4475/125747MB (lfb 6x4MB) SWAP 0/2048MB (cached 0MB) CPU [100%@2601,100%@2601,100%@2601,100%@2601,100%@2601,"
          "100%@2601,100%@2601,100%@2601,100%@2601,100%@2601,100%@2601,100%@2601,100%@2601,100%@2601] EMC_FREQ 0%@665 GR3D_FREQ @[0,0,0] "
          "NVENC0_FREQ @0 NVENC1_FREQ @0 NVDEC0_FREQ @0 NVDEC1_FREQ @0 NVJPG0_FREQ @0 VIC off OFA_FREQ @0 PVA0_FREQ off APE 300 "
          "cpu@53.718C/53.843C tj@53.718C/53.843C soc012@52.312C/52.468C gpu@46.625C/46.625C soc345@46.812C/47.375C VDD_GPU 0mW/907mW/3947mW "
          "VDD_CPU_SOC_MSS 31972mW/13953mW/33945mW VIN_SYS_5V0 5140mW/5670mW/6865mW VIN 44986mW/26847mW/51688mW oc1_event_cnt 0")
CUT_OFF = "C/36.312C tj@35.093C/37C soc012@33.812C/35.906C gpu@35.781C/37C soc345@35.093C/36.406C VDD_GPU 0mW/983mW/3947mW"


def test_running_mean_of_a_signal():
    """0.1.45: the average over the last seconds, shown above the plot as the average power."""
    rec = TG.Record()
    assert not TG.ok(rec.running_mean("vin_w", 10))
    for i in range(30):
        rec.add({"vin_w": 20.0 if i % 2 else 60.0, "tj_c": 40.0}, 1000.0 + i)
    assert abs(rec.running_mean("vin_w", 10) - 40.0) < 1e-9                 # the last 10 samples: half high, half low
    assert abs(rec.running_mean("vin_w", 1) - 20.0) < 1e-9
    assert abs(rec.running_mean("vin_w", 10, at=4.0) - 44.0) < 1e-9         # t 0..4: 60 20 60 20 60
    assert abs(rec.running_mean("vin_w", 10, at=0.0) - 60.0) < 1e-9 and not TG.ok(rec.running_mean("nothing", 10))


def test_parse_idle_line():
    v = TG.parse_line(IDLE)
    assert v["tj_c"] == 35.656 and v["cpu_c"] == 34.093 and v["gpu_c"] == 35.656 and v["soc012_c"] == 34.031 and v["soc345_c"] == 35.281
    assert v["vin_w"] == 19.766 and v["cpu_rail_w"] == 5.131 and v["gpu_rail_w"] == 2.367      # the first figure of now/average/peak
    assert abs(v["cpu_load_pct"] - 6 / 14.0) < 1e-9 and v["cpu_mhz"] == 972 and "gpu_load_pct" not in v      # the Thor: no GPU percentage
    assert v["ram_mb"] == 4407 and v["_thor_time"] == "12-02-2026 23:26:00"


def test_parse_loaded_line():
    v = TG.parse_line(LOADED)
    assert v["cpu_load_pct"] == 100 and v["cpu_mhz"] == 2601 and v["tj_c"] == 53.718 and v["vin_w"] == 44.986 and v["gpu_rail_w"] == 0.0


def test_parse_other_forms():
    assert TG.parse_line(CUT_OFF) is None                                  # a line cut off in transit
    assert TG.parse_line("ssh: connect to host 10.42.0.55 port 22: No route to host") is None
    assert TG.parse_line("") is None
    v = TG.parse_line(LOADED.replace("GR3D_FREQ @[0,0,0]", "GR3D_FREQ 99%@[1100,1100,1100]"))
    assert v["gpu_load_pct"] == 99.0
    v = TG.parse_line(LOADED.replace("GR3D_FREQ @[0,0,0]", "GR3D_FREQ 87%"))
    assert v["gpu_load_pct"] == 87.0
    v = TG.parse_line(IDLE[20:].replace("soc345@", "board@"))               # no time stamp, another zone name
    assert "_thor_time" not in v and v["board_c"] == 35.281 and "soc345_c" not in v


def test_fan_lines_and_test_names():
    assert TG.parse_fan("FAN rpm=3210 pwm=128") == {"fan_rpm": 3210.0, "fan_pct": 128 / 255.0 * 100}
    assert TG.parse_fan("FAN rpm= pwm=200") == {"fan_pct": 200 / 255.0 * 100} and TG.parse_fan("FAN rpm=2500 pwm=") == {"fan_rpm": 2500.0}
    assert TG.parse_fan("FAN rpm= pwm=") == {} and TG.parse_fan(IDLE) is None and TG.parse_line("FAN rpm=3210 pwm=128") is None
    assert TG.test_name("arm") == "ARM stress" and TG.test_name("mem") == "Memory stress" and TG.test_name("") == ""
    assert TG.test_name("arm+gpu") == "ARM + GPU stress" and TG.test_name("arm+gpu+mem") == "ARM + GPU + Memory stress"
    assert TG.test_label({"mem", "arm"}) == "arm+mem" and TG.test_label(set()) == "" and TG.test_label(("gpu", "arm", "mem")) == "arm+gpu+mem"
    assert TG.group_of("fan_rpm") == "Fan" and TG.group_of("fan_pct") == "Load" and TG.label("fan_rpm") == "Fan speed"


def test_board_temperature_lines():
    assert TG.parse_board_temps("TMP nvme=41850 board=38000 board2=40500") == {"nvme_c": 41.85, "board_c": 38.0, "board2_c": 40.5}
    assert TG.parse_board_temps("TMP nvme=41850 board= board2=") == {"nvme_c": 41.85}          # a Thor without the board sensor
    assert TG.parse_board_temps("TMP nvme= board= board2=") == {}
    assert TG.parse_board_temps("TMP nvme=-128000 board=38000 board2=999000") == {"board_c": 38.0}   # faulty readings are left out
    assert TG.parse_board_temps("FAN rpm=1789 pwm=82") is None and TG.parse_board_temps(IDLE) is None
    assert TG.parse_fan("TMP nvme=41850 board=38000 board2=40500") is None and TG.parse_line("TMP nvme=1 board=2 board2=3") is None
    assert TG.parse_fan("FAN rpm=1789 pwm=82") == {"fan_rpm": 1789.0, "fan_pct": 82 / 255.0 * 100}   # as this Thor reported on Dec 4 2026
    rec = TG.Record()
    v = TG.parse_line(LOADED)
    rec.add(dict(v, nvme_c=71.0, board_c=40.0, board2_c=42.0), 1.0, test="arm")       # a drive hotter than the chip
    rec.add(dict(v, nvme_c=72.0, board_c=41.0, board2_c=43.0), 2.0, test="arm")
    assert rec.temps() == ["tj_c", "cpu_c", "gpu_c", "soc012_c", "soc345_c", "nvme_c", "board_c", "board2_c"]
    s, = TG.summarize(rec)
    assert s["hottest"] == "cpu" and s["nvme_peak"] == 72.0 and s["board_peak"] == 43.0 and s["peak"] == 53.718   # the result follows tj
    text = TG.report(rec)
    assert "NVMe drive, peak       72.0 C" in text and "Board sensor, peak     43.0 C" in text
    assert TG.label("nvme_c") == "NVMe drive" and TG.group_of("board2_c") == "Temperature"


def test_fan_columns_only_when_reported(tmp_path):
    rec = TG.Record()
    v = TG.parse_line(IDLE)
    rec.add(dict(v), 1.0)
    assert "fan_rpm" not in rec.names() and "fan_rpm" not in rec.columns()           # a Thor that reports no fan: no empty columns
    rec.add(dict(v, fan_rpm=3000.0, fan_pct=50.0), 2.0, test="mem")
    rec.add(dict(v, fan_rpm=3400.0, fan_pct=60.0), 3.0, test="mem")
    assert rec.names()[-2:] == ["fan_pct", "fan_rpm"] and rec.peak("fan_rpm") == 3400.0
    p = str(tmp_path / "fan.csv")
    rec.save_csv(p)
    back = TG.Record.load_csv(p)
    assert back.names() == rec.names() and back.peak("fan_rpm") == 3400.0 and back.periods() == [("mem", 1, 2)]
    s, = TG.summarize(back)
    assert s["name"] == "Memory stress" and s["fan_peak"] == 3400.0 and s["ram_peak"] == 4407.0
    assert "Fan speed, peak        3400 RPM" in TG.report(back) and "Memory in use, peak    4407 MB" in TG.report(back)


def _record():
    rec = TG.Record()
    rec.source = "apptronik@10.42.0.55"
    base = TG.parse_line(IDLE)
    hot = TG.parse_line(LOADED)
    t = 1000.0
    for i in range(300):
        loaded = 100 <= i < 220
        v = dict(hot if loaded else base)
        v["gpu_load_pct"] = 0.0                                  # as the stream's "GPU util=" line gives it on the Thor
        if loaded:
            v["tj_c"] = 36 + 18 * (1 - math.exp(-(i - 100) / 20.0))
        rec.add(v, t + i, test="arm" if loaded else "", event="ARM stress started (2 min)" if i == 100 else "")
    rec.mark("ARM stress finished")
    return rec


THOR_GPU = ("12-04-2026 16:41:19 RAM 114763/125747MB (lfb 1x4MB) SWAP 1040/2048MB (cached 1039MB) CPU [100%@2601,100%@2601] EMC_FREQ 91%@4266 "
            "GR3D_FREQ @[1385,1385,1385] NVENC0_FREQ @314 VIC off APE 300 cpu@77.875C/78C tj@77.875C/78C soc012@73.812C/74.562C gpu@74.781C/74.781C "
            "soc345@73.968C/73.968C VDD_GPU 40573mW/39523mW/40573mW VDD_CPU_SOC_MSS 45713mW/45713mW/45713mW VIN_SYS_5V0 21302mW/21302mW/21302mW "
            "VIN 117566mW/73997mW/118948mW oc1_event_cnt 0")


def test_gpu_load_comes_from_nvidia_smi_on_the_thor():
    """A line taken from the Thor under GPU load (Dec 4 2026): tegrastats names the GPU's clock but no percentage, so the sample
    has no GPU load of its own; the stream's "GPU util=" line supplies it."""
    v = TG.parse_line(THOR_GPU)
    assert "gpu_load_pct" not in v and v["tj_c"] == 77.875 and v["gpu_rail_w"] == 40.573 and v["vin_w"] == 117.566 and v["cpu_load_pct"] == 100
    assert TG.parse_gpu_util("GPU util=97") == {"gpu_load_pct": 97.0} and TG.parse_gpu_util("GPU util= 100 ") == {"gpu_load_pct": 100.0}
    assert TG.parse_gpu_util("GPU util=0") == {"gpu_load_pct": 0.0}
    assert TG.parse_gpu_util("GPU util=[N/A]") == {} and TG.parse_gpu_util("GPU util=") == {} and TG.parse_gpu_util("GPU util=250") == {}
    assert TG.parse_gpu_util("FAN rpm=1 pwm=2") is None and TG.parse_gpu_util(THOR_GPU) is None
    assert TG.parse_fan("GPU util=97") is None and TG.parse_board_temps("GPU util=97") is None and TG.parse_line("GPU util=97") is None


def test_record_and_summary():
    rec = _record()
    assert len(rec) == 300 and rec.span() == 299.0 and rec.unsaved
    assert rec.temps() == ["tj_c", "cpu_c", "gpu_c", "soc012_c", "soc345_c"]
    assert rec.names()[5:] == ["vin_w", "cpu_rail_w", "gpu_rail_w", "cpu_load_pct", "gpu_load_pct"]
    assert rec.periods() == [("arm", 100, 219)]
    assert rec.events() == [(100.0, "ARM stress started (2 min)"), (299.0, "ARM stress finished")]
    s, = TG.summarize(rec, 80.0)
    assert s["name"] == "ARM stress" and abs(s["minutes"] - 119 / 60.0) < 1e-9 and s["passed"]
    assert abs(s["base"] - 35.656) < 1e-6 and 53.9 < s["peak"] < 54.0 and abs(s["margin"] - (80 - s["peak"])) < 1e-9
    assert s["hottest"] == "cpu" and 5 < s["drift"] < 7 and s["cool_s"] == 1.0 and abs(s["vin_avg"] - 44.986) < 1e-6
    assert not TG.summarize(rec, 50.0)[0]["passed"]                        # (drift: a 2 min test is still rising in its first minute)
    text = TG.report(rec, 80.0)
    assert "Test 1: ARM stress" in text and "[PASS]" in text and "Events" in text and "ARM stress finished" in text
    assert "baseline only" in TG.report(TG.Record(), 80.0)


def test_csv_round_trip(tmp_path):
    rec = _record()
    p = str(tmp_path / "sub" / "thor_thermal_x.csv")
    assert rec.save_csv(p) == 300 and not rec.unsaved
    head = open(p).readline().strip().split(",")
    assert head == ["time", "t_s", "tj_c", "cpu_c", "gpu_c", "soc012_c", "soc345_c", "vin_w", "cpu_rail_w", "gpu_rail_w", "cpu_load_pct",
                    "gpu_load_pct", "cpu_mhz", "ram_mb", "test", "event", "schema"]       # 0.1.41: the file's layout number, last
    rows = open(p).read().splitlines()
    assert rows[1].endswith(",%d" % TG.CSV_SCHEMA) and rows[2].endswith(",") and TG.CSV_SCHEMA == 2      # once, in the first row
    back = TG.Record.load_csv(p)
    assert back.loaded and not back.unsaved and back.source == "thor_thermal_x.csv" and len(back) == 300
    assert back.schema == TG.CSV_SCHEMA and back.schema_note == "" and "schema" not in back.samples[0] and "schema" not in back.columns()
    assert back.periods() == rec.periods() and back.events() == rec.events() and back.names() == rec.names()
    for a, b in zip(rec.samples, back.samples):
        for k in rec.names() + ["t_s"]:
            assert abs(a[k] - b[k]) < 0.001, (k, a[k], b[k])
    a, b = TG.summarize(rec)[0], TG.summarize(back)[0]
    assert abs(a["peak"] - b["peak"]) < 0.001 and a["hottest"] == b["hottest"]


def test_files_of_older_and_newer_versions_load(tmp_path):
    """0.1.41: recordings stay loadable across versions. Columns are found by name; a file says its layout in its "schema" column;
    files from before that column are layout 1; a later rename is written into CSV_CHANGES and applied on loading."""
    # a file as 0.1.29 wrote it (the 24-hour test's): no schema column, no gpu_c, the board and fan columns in between
    old = tmp_path / "old.csv"
    old.write_text("time,t_s,tj_c,cpu_c,soc012_c,soc345_c,nvme_c,board_c,board2_c,vin_w,cpu_rail_w,gpu_rail_w,cpu_load_pct,gpu_load_pct,fan_pct,fan_rpm,cpu_mhz,ram_mb,test,event\n"
                   "2026-12-05 08:14:39.019,0.000,43.250,43.250,38.343,34.312,30.850,29.437,28.562,54.078,29.998,1.973,99.786,0.000,30.980,1755.000,2601.000,123078.000,arm+gpu+mem,ARM + GPU + Memory stress started (1440 min); fan set to 90 %\n"
                   "2026-12-05 08:14:40.021,1.002,43.031,43.031,39.343,34.812,31.850,29.500,29.375,55.466,33.156,1.973,99.929,0.000,90.196,2732.000,2601.000,123590.000,arm+gpu+mem,\n")
    rec = TG.Record.load_csv(str(old))
    assert rec.schema == 1 and "older version (layout 1; today's is 2)" in rec.schema_note and len(rec) == 2
    assert rec.samples[0]["tj_c"] == 43.25 and rec.samples[1]["fan_rpm"] == 2732.0 and "gpu_c" not in rec.temps() and rec.samples[0]["test"] == "arm+gpu+mem"
    assert "fan set to 90 %" in rec.samples[0]["event"] and TG.csv_upgrade(["t_s", "tj_c", "schema"], 1) == {"t_s": "t_s", "tj_c": "tj_c"}
    # saved again by this version: today's layout
    again = tmp_path / "again.csv"
    rec.save_csv(str(again))
    assert TG.Record.load_csv(str(again)).schema == TG.CSV_SCHEMA
    # the columns in another order, one missing, one this version does not know: by name, and the unknown one is kept
    mixed = tmp_path / "mixed.csv"
    mixed.write_text("event,tj_c,new_sensor_c,t_s,time,schema,some_future_value\n,50.5,41.0,0.0,2027-01-01 10:00:00.000,7,3.5\nlater,51.5,42.0,1.0,2027-01-01 10:00:01.000,,4.5\n")
    rec = TG.Record.load_csv(str(mixed))
    assert rec.schema == 7 and "NEWER version" in rec.schema_note and [s["tj_c"] for s in rec.samples] == [50.5, 51.5]
    assert "new_sensor_c" in rec.temps() and rec.samples[1]["some_future_value"] == 4.5 and rec.samples[1]["event"] == "later" and rec.samples[0]["test"] == ""
    # a rename in a later layout: the old file's column comes up under today's name, a dropped one is left out
    real = (TG.CSV_SCHEMA, dict(TG.CSV_CHANGES))
    try:
        TG.CSV_SCHEMA, TG.CSV_CHANGES = 4, {1: {}, 2: {"vin_w": "input_w"}, 3: {"input_w": "power_in_w", "cpu_mhz": None}}
        assert TG.csv_upgrade(["t_s", "vin_w", "cpu_mhz", "tj_c"], 1) == {"t_s": "t_s", "vin_w": "power_in_w", "tj_c": "tj_c"}
        assert TG.csv_upgrade(["t_s", "input_w", "cpu_mhz"], 3) == {"t_s": "t_s", "input_w": "power_in_w"}
        assert TG.csv_upgrade(["t_s", "power_in_w"], 4) == {"t_s": "t_s", "power_in_w": "power_in_w"}
        rec = TG.Record.load_csv(str(old))
        assert rec.samples[0]["power_in_w"] == 54.078 and "vin_w" not in rec.samples[0] and "cpu_mhz" not in rec.samples[0] and rec.schema == 1
    finally:
        TG.CSV_SCHEMA, TG.CSV_CHANGES = real
    src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "tegra.py")).read()
    assert "Nothing is ever taken out of CSV_CHANGES" in src


def test_load_refuses_other_files(tmp_path):
    import pytest
    p = tmp_path / "other.csv"
    p.write_text("a,b\n1,2\n")
    with pytest.raises(ValueError):
        TG.Record.load_csv(str(p))
    p.write_text("time,t_s,tj_c\n")
    with pytest.raises(ValueError):
        TG.Record.load_csv(str(p))


def _run_samples(peak=60.0, nvme=45.0):
    rec = TG.Record()
    rec.source = "apptronik@10.42.0.55"
    for i in range(200):
        on = 60 <= i < 180
        ev = "ARM stress started (2 min)" if i == 60 else ("ARM stress finished; ARM stress: FAIL (tj 60.0 C reached the 55 C limit; x)" if i == 181 else "")
        rec.add({"tj_c": peak if on else 35.0, "cpu_c": (peak - 1) if on else 34.0, "nvme_c": nvme if on else 30.0, "board_c": 33.0, "board2_c": 36.0,
                 "vin_w": 90.0 if on else 20.0, "cpu_rail_w": 44.0, "gpu_rail_w": 0.0, "cpu_load_pct": 100.0 if on else 1.0, "gpu_load_pct": 0.0,
                 "fan_rpm": 1800.0, "fan_pct": 30.0, "ram_mb": 20480.0}, 1000.0 + i, "arm" if on else "", ev)
    return rec


def test_a_sample_over_its_limits_stops_the_test():
    """What stops a running test: tj at the pass limit, and the drive, the board sensor and the input power at theirs once set."""
    s = {"tj_c": 79.9, "nvme_c": 50.0, "board_c": 40.0, "board2_c": 61.0, "vin_w": 120.0}
    assert TG.sample_over(s, 80.0, {}) == [] and TG.sample_over(s, 80.0, {"nvme_pass_max_c": None, "vin_pass_max_w": None}) == []
    assert TG.sample_over(dict(s, tj_c=80.0), 80.0, {}) == [("tj", 80.0, 80.0, "C")]
    over = TG.sample_over(s, 80.0, {"nvme_pass_max_c": 50.0, "board_pass_max_c": 60.0, "vin_pass_max_w": 125.0})
    assert over == [("NVMe drive", 50.0, 50.0, "C"), ("board sensor", 61.0, 60.0, "C")], over       # the hotter of the board's two readings
    assert TG.over_words(over[1]) == "board sensor 61.0 C reached the 60 C limit"
    assert TG.sample_over({"vin_w": 130.0}, 80.0, {"vin_pass_max_w": 125.0}) == [("input power", 130.0, 125.0, "W")]      # no tj reading: not "over"


def test_run_metrics_and_report():
    rec = _run_samples()
    seg = [s for s in rec.samples if s["test"]]
    rows = {r["name"]: r for r in TG.run_metrics(seg, 80.0, {"nvme_pass_max_c": 40.0, "board_pass_max_c": None, "vin_pass_max_w": 100.0})}
    assert rows["tj peak (hottest junction)"]["result"] == "PASS" and rows["tj peak (hottest junction)"]["limit"] == 80.0
    assert rows["NVMe drive peak"]["result"] == "FAIL" and rows["board sensor peak"]["result"] == "not judged" and rows["board sensor peak"]["value"] == 36.0
    assert rows["input power peak"]["result"] == "PASS" and rows["input power peak"]["value"] == 90.0
    assert rows["CPU rail peak"]["result"] == "" and rows["memory in use peak"]["value"] == 20.0 and rows["fan speed peak"]["unit"] == "RPM"
    assert TG.run_metrics([], 80.0, {})[0]["result"] == "FAIL"                                        # no tj reading at all
    assert TG.run_metrics(seg, 55.0, {})[0]["result"] == "FAIL"
    text = TG.run_report({"outcome": "FAIL", "reason": "NVMe drive 45.0 C reached the 40 C limit", "name": "ARM stress", "host": rec.source,
                          "thor": "testthora25", "mode": "120W", "started": "2026-12-04 16:38:24", "asked_s": 300.0, "ran_s": 119.0,
                          "metrics": list(rows.values()), "limits_file": "/x/test_limits.json", "data_file": "d.csv", "version": "0.1.14",
                          "events": [("16:38:24", "ARM stress started (5 min)")]})
    for part in ("Thor Stress Test Monitor 0.1.14 - Test Report", "Result:       FAIL", "Reason:       NVMe drive 45.0 C reached the 40 C limit",
                 "Thor:         apptronik@10.42.0.55   testthora25   power mode 120W", "Test time:    2.0 min run of 5 min asked",
                 "Limits file:  /x/test_limits.json", "Data file:    d.csv", "Metric", "below 80 C", "below 40 C", "not set", "not judged",
                 "STOPPED EARLY", "2 of 3 judged metrics passed", "16:38:24  ARM stress started (5 min)"):
        assert part in text, (part, text)
    line = next(l for l in text.splitlines() if l.startswith("NVMe drive peak"))
    assert line.split()[-1] == "FAIL" and "45.0 C" in line


def test_a_test_s_data_and_its_verdict_in_the_record(tmp_path):
    rec = _run_samples()
    part = rec.part(0.0 + 60 - 30)                                           # from 30 s before the test
    assert len(part) == 170 and part.samples[0]["t_s"] == 30.0 and part.periods() == [("arm", 30, 149)] and part.source == rec.source
    assert part.temps() == rec.temps() and "fan_rpm" in part.names() and len(rec) == 200            # the record itself is untouched
    assert len(rec.part(60.0, 100.0)) == 41
    p = str(tmp_path / "d.csv")
    part.save_csv(p)
    assert len(TG.Record.load_csv(p)) == 170
    (test, a, b), = rec.periods()
    assert TG.verdict_in_events(rec, rec.samples[a]["t_s"], rec.samples[b]["t_s"]) == ("FAIL", "tj 60.0 C reached the 55 C limit; x")
    assert TG.verdict_in_events(_record(), 100.0, 219.0) is None                                      # a record with no verdict in it
    r2 = TG.Record(); r2.add({"tj_c": 40.0}, 1.0, "arm"); r2.add({"tj_c": 40.0}, 2.0, "", "ARM stress finished; ARM stress: PASS")
    assert TG.verdict_in_events(r2, 0.0, 0.0) == ("PASS", "")
