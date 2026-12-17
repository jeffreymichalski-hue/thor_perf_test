"""Run the window's code with no display: every toolbar button, a whole ARM test, the over-temperature stop, save, clear, load,
Settings, Help and close, against a stand-in for Tk (test_tk_standin.py) and a simulated Thor.

The run replaces tkinter, so it needs a process of its own: under pytest the one test here starts this file as a script;
by hand, python3 simulation/test_gui_stub_run.py"""
import json
import os
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))


def test_window_against_tk_stand_in():
    p = subprocess.run([sys.executable, os.path.abspath(__file__)], capture_output=True, text=True, timeout=120)
    assert p.returncode == 0, p.stdout + p.stderr
    assert "all checks passed" in p.stdout


def main():
    # the run must not depend on this PC's own settings: the theme is read when src.theme is first imported, from the real
    # thor_monitor_settings.json (0.1.4 failed here on a PC set to the light theme), so it is fixed before that import
    os.environ["THOR_MONITOR_THEME"] = "dark"
    import test_tk_standin as tk_standin

    PICK = {"path": ""}
    tk_standin.install(open_file=lambda: PICK["path"])

    from src import gui_thor_monitor as G           # noqa: E402
    from src import tegra as TG                     # noqa: E402
    from src import theme as T                      # noqa: E402

    tmp = tempfile.mkdtemp(prefix="thor_gui_")
    G.DATA_DIR = os.path.join(tmp, "perf_data")
    G.STATUS_DIR = os.path.join(tmp, "status_logs")
    G.RESULTS_DIR = os.path.join(tmp, "test_results")
    assert os.path.basename(G.DATA_DIR) == "perf_data" and os.path.basename(G.RESULTS_DIR) == "test_results"
    T.settings_path = lambda: os.path.join(tmp, "settings.json")


    def pump(app, seconds, dt=1.0):
        """Advance the simulated Thor without waiting: feed its lines to the window as the link's thread would."""
        link = app.link
        t = getattr(app, "_fake_now", time.time())
        for _ in range(int(seconds / dt)):
            t += dt
            link.q.put(("line", link.fan_line(), t))                    # the fan's and the board's readings, then the sample they join
            link.q.put(("line", link.temps_line(), t))
            link.q.put(("line", link.gpu_line(), t))                    # the GPU's load, as nvidia-smi gives it on the Thor
            link.q.put(("line", link.step(dt), t))
            app._drain()                                                    # as the window's timer does, four times a second
        app._fake_now = t
        app._summary_at = 0.0
        app.dirty = app.dirty or app.plot_running
        app._tick()


    def status(app):
        return app.lbl_status.opts.get("text", "")


    app = G.ThorMonitor(simulate=True)
    app._tick()                                                             # an empty window draws
    # the signal list before the first sample: every signal the tool knows, the fan and the board's temperatures included
    assert {"fan_rpm", "fan_pct", "nvme_c", "board_c", "board2_c", "tj_c", "vin_w"} <= set(app.rows), sorted(app.rows)
    def group_heads():                                                      # the headings: the name label inside each group's bar
        return [k.opts.get("text", "") for w in app.sig_frame.kids for k in w.kids if k.binds.get("<Button-1>")]
    heads = group_heads()
    assert [h.split(" (")[0] for h in heads] == ["\u25bc Temperature", "\u25bc Power", "\u25bc Load", "\u25bc Fan"] and heads[0].endswith("8"), heads
    assert app.sig_canvas.opts.get("yscrollcommand") is not None and app.sig_canvas.items[0][0] == "window"     # it scrolls
    # a heading folds its group: the rows go, the lines stay plotted, the choice is saved; the same heading unfolds it
    app._toggle_group("Temperature"); app._fill_signals()
    assert "tj_c" not in app.rows and "vin_w" in app.rows and app.vars["tj_c"].get() is True
    assert any(h.startswith("\u25b6 Temperature") for h in group_heads())
    assert T.load_settings()["collapsed_groups"] == ["Temperature"] and "tj_c" in app.shown() + ["tj_c"]
    app._toggle_group("Fan"); app._fill_signals(); assert "fan_rpm" not in app.rows and app.collapsed == {"Temperature", "Fan"}
    app._toggle_group("Temperature"); app._toggle_group("Fan"); app._fill_signals()
    assert "tj_c" in app.rows and "fan_rpm" in app.rows and app.collapsed == set()
    assert "Start baseline" in app.chart.texts()[0], app.chart.texts()
    assert app.ibuttons["stop"][0].opts["state"] == "disabled" and app.ibuttons["arm"][0].opts["state"] == "normal"

    # the baseline: the button starts the recording; the simulated link is then driven by hand (its thread is stopped)
    app._toggle_record()
    assert app.recording and app.link is not None
    app.link._run_stats = False
    time.sleep(0.25)
    while not app.link.q.empty():
        m = app.link.q.get()
        if m[0] == "info":
            app._on_info(m[1])
    app.link._run_stats = True                                              # "running", driven by pump()
    app.recording = True
    pump(app, 120)
    assert len(app.rec) == 120 and app.rec.periods() == [], len(app.rec)
    assert app.info["host"] == "simthor" and "connected" in app.lbl_link.opts["text"]
    assert app.ibuttons["rec"][1].opts["text"] == "Stop recording"
    assert app.ibuttons["load"][0].opts["state"] == "disabled"              # no loading while recording
    assert any("Pass limit 80" in t for t in app.chart.texts())
    assert any(t.startswith("tj (hottest junction) 3") for t in app.chart.texts()), app.chart.texts()
    assert app.table.rows == {}

    # the ARM stress test: 2 minutes, then the cool-down
    assert (app.var_min["arm"].get(), app.var_min["gpu"].get(), app.var_min["all"].get()) == ("10", "5", "5") and app.var_min["mem"].get() == "5"     # a new install's times
    app.var_min["arm"].set("2")
    app._start_test("arm")
    assert app.link.loads_running() == {"arm"} and "ARM stress started" in status(app), status(app)
    app._set_buttons()
    assert app.ibuttons["arm"][0].opts["state"] == "disabled" and app.ibuttons["stop"][0].opts["state"] == "normal"
    app._start_test("gpu")                                                  # refused while a test runs
    assert "stop it first" in status(app) and app.link.loads_running() == {"arm"}
    pump(app, 60)
    assert app.rec.last()["test"] == "arm" and app.rec.last()["cpu_load_pct"] > 90
    assert "ARM STRESS" in app.lbl_state.opts["text"] and "left" in app.lbl_state.opts["text"]
    # the large countdown under the signal list: the time left, the test's name, the bar moving
    assert app.lbl_count.opts["text"] in ("1:59", "2:00") and app.lbl_count.opts["fg"] == T.WARN, app.lbl_count.opts["text"]
    assert app.lbl_count_sub.opts["text"] == "ARM stress" and 0 <= app.bar_count.opts["value"] <= 20
    app.test_ends["arm"] -= 60; app._state()                               # a minute on
    assert app.lbl_count.opts["text"] in ("0:59", "1:00") and 480 <= app.bar_count.opts["value"] <= 520, app.bar_count.opts
    app.test_ends["arm"] += 60
    assert list(app.table.rows.values())[0][-1] == "running"
    pump(app, 70)
    assert app.link.loads_running() == set()
    # the test ended by itself inside its limits: PASS, a report and the test's data in test_results, and the result panel
    assert status(app).startswith("ARM stress: PASS   report: "), status(app)
    run = app.last_run
    assert app.run is None and run["outcome"] == "PASS" and run["reason"] == "" and 115 <= run["ran_s"] <= 121, (run["outcome"], run["ran_s"])
    files = sorted(os.listdir(G.RESULTS_DIR))
    assert len(files) == 2 and files[0].startswith("thor_test_") and files[0].endswith("_arm_PASS_data.csv") and files[1].endswith("_arm_PASS_report.txt"), files
    text = open(run["report_path"]).read()
    assert "Result:       PASS" in text and "Test:         ARM stress" in text and "tj peak (hottest junction)" in text and "below 80 C" in text, text
    assert "input power peak" in text and "not judged" in text and "test ran its full time" in text and "Limits file:  " + G.LM.path() in text
    assert "1 of 1 judged metrics passed" in text and "ARM stress started (2 min)" in text and files[0] in text
    part = TG.Record.load_csv(run["data_path"])                             # the minute before the test, and the test
    assert 175 <= len(part) <= 185 and [p[0] for p in part.periods()] == ["arm"], len(part)
    assert app.result_up and app.result_view == "result" and app.result_panel.opts["bg"] == G.RESULT_COLORS["PASS"]
    assert app.result_panel.called("place") and app.result_panel.binds.get("<Escape>")
    def panel_text():
        def walk(w):
            return [w.opts.get("text", "")] + [t for k in w.kids for t in walk(k)]
        return [t for t in walk(app.result_panel) if t]
    said = panel_text()
    assert "PASS" in said and "ARM stress  -  Result" in said and "Show Report" in said and "Plot" in said and "Close" in said, said
    assert "Re-Run Test" in said and said.count("Result") == 1                    # on the verdict: Re-Run Test where Result was
    rows = {r[0]: r for r in app.result_rows}
    assert rows["tj peak (hottest junction)"][2:] == ("below 80 \u00b0C", "PASS") and rows["input power peak"][2:] == ("not set", "not judged"), rows
    assert rows["test ran its full time"][3] == "PASS" and rows["CPU load average"][3] == ""
    app._start_test("gpu")                                                  # modal: no test starts while the result is up
    assert "close the test result first" in status(app) and app.link.loads_running() == set()
    app._show_result("report")
    assert app.result_view == "report" and run["report"] in app.result_text.buf and "ARM stress  -  Test Report" in panel_text()
    assert "Result" in panel_text() and "Re-Run Test" not in panel_text()    # on the report and the plot: back to the verdict
    app._show_result("plot")                                                # the plot of the test's data, with its limits
    assert app.result_view == "plot" and app.result_chart is not None
    app._draw_result_plot()
    texts = app.result_chart.texts()
    assert any("Pass limit 80" in t for t in texts) and any(t.startswith("PASS   20") for t in texts) and "ARM stress" in texts, texts
    app.result_panel.binds["<Escape>"](None)                                # Esc closes it
    assert not app.result_up and app.result_chart is None
    app._show_result("result"); assert app.result_up; app._hide_result()    # (it can be shown again)
    app._state()
    assert app.lbl_count.opts["text"] == "--:--" and app.lbl_count_sub.opts["text"] == "Stress test ended" and app.bar_count.opts["value"] == 0
    pump(app, 120)
    (test, a, b), = app.rec.periods()
    assert test == "arm" and 115 <= b - a <= 121, (a, b)
    row = list(app.table.rows.values())[0]
    assert row[0] == "ARM stress" and row[-1].startswith("PASS"), row
    peak = float(row[4])
    assert 45 < peak < 60, peak
    # the result follows the pass limit of tj (test_limits.json): with the limit under this test's peak the row says FAIL and why
    assert app.trip_c == 80.0 and app.limits["tj_pass_max_c"] == 80.0 and app.limits.problems == [], app.limits.problems
    app.trip_c = 40.0; app._fill_table()
    row = list(app.table.rows.values())[0]
    assert row[-1] == "FAIL: tj %.1f reached the 40 \u00b0C limit" % peak and row[7].startswith("-"), row
    app.trip_c = 80.0; app._fill_table()
    assert list(app.table.rows.values())[0][-1].startswith("PASS")
    assert any("ARM stress" == t for t in app.chart.texts())                # the shaded stretch is labelled
    assert any(t.startswith("Peak ") for t in app.chart.texts())
    ev = [e for _, e in app.rec.events()]
    assert any("ARM stress started" in e for e in ev) and any("ARM stress finished" in e for e in ev), ev

    # the view: zoom, pause, pan, newest, fit
    t0, t1 = app.view()
    assert t0 == app.rec.samples[0]["t_s"] and abs(t1 - app.rec.samples[-1]["t_s"]) < 1e-6
    app._zoom(0.5); a0, a1 = app.view()
    assert abs((a1 - a0) - (t1 - t0) / 2) < 1e-6 and abs(a1 - t1) < 1e-6    # the newest stays at the right edge
    app._toggle_plot()
    assert not app.plot_running and app.ibuttons["run"][1].opts["text"] == "Run plot"
    pump(app, 30)                                                           # recorded, not shown
    assert len(app.rec) == 400 and abs(app.view()[1] - a1) < 1e-6
    app._xscroll("moveto", "0.0")
    assert abs(app.view()[0] - app.rec.samples[0]["t_s"]) < 1.0
    app._xscroll("scroll", "1", "units"); assert app.view()[0] > app.rec.samples[0]["t_s"]
    app._tick(); assert any("PAUSED" in t for t in app.chart.texts())
    lo, hi = app.xscroll.range; assert 0.0 <= lo < hi <= 1.0
    app._go_live()
    assert app.plot_running and abs(app.view()[1] - app.rec.samples[-1]["t_s"]) < 1e-6
    app._zoom(2.0); app._zoom(2.0); assert app.window_s is None
    app._zoom(0.5); app._fit(); assert app.window_s is None and app.end_offset == 0.0
    app.chart.cursor_x = 600; app.dirty = True; app._tick()                 # the mouse reads a time off the chart
    assert app.lbl_values.opts["text"].startswith("at "), app.lbl_values.opts["text"]
    app.chart.cursor_x = None

    # hiding a signal takes its line off the chart
    app.vars["soc345_c"].set(False); app.dirty = True; app._tick()
    assert not any(t.startswith("soc345") for t in app.chart.texts()) and any(t.startswith("soc012") for t in app.chart.texts())
    app.vars["soc345_c"].set(True)

    # a group's tick box takes its band off the plot (the others get the height); the signals are still recorded and saved
    def bands():
        return [t.split(" (")[0] for t in app.chart.texts() if t.split(" (")[0] in ("Temperature", "Power", "Load", "Fan")]
    def band_top(name):
        return next(a[1] for kind, a, k in app.chart.items if kind == "text" and str(k.get("text", "")).startswith(name + " ("))
    app.dirty = True; app._tick()
    assert bands() == ["Temperature", "Power", "Load", "Fan"]
    power_y = band_top("Power")
    app.group_on["Load"].set(False); app._group_plot_changed("Load")
    app.group_on["Fan"].set(False); app._group_plot_changed("Fan")
    app._tick()
    assert bands() == ["Temperature", "Power"] and band_top("Power") > power_y + 40, (bands(), band_top("Power"), power_y)   # taller bands
    assert "cpu_load_pct" not in app.shown() and "fan_rpm" not in app.shown() and "tj_c" in app.shown()
    assert T.load_settings()["hidden_groups"] == ["Fan", "Load"] and "not plotted" in " ".join(group_heads())
    assert "cpu_load_pct" in app.rows and app.vars["cpu_load_pct"].get() is True          # its rows stay, with their ticks
    n0 = len(app.rec); pump(app, 3)
    assert len(app.rec) == n0 + 3 and TG.ok(app.rec.last()["cpu_load_pct"]) and TG.ok(app.rec.last()["fan_rpm"])
    app.group_on["Temperature"].set(False); app._group_plot_changed("Temperature"); app.group_on["Power"].set(False); app._group_plot_changed("Power")
    app._tick(); assert any("tick signals" in t for t in app.chart.texts())               # every group off: the plot says so
    for g in ("Temperature", "Power", "Load", "Fan"):
        app.group_on[g].set(True); app._group_plot_changed(g)
    app._tick(); assert bands() == ["Temperature", "Power", "Load", "Fan"] and T.load_settings()["hidden_groups"] == []

    # the over-temperature stop: GPU + ARM with a low limit
    app.var_min["all"].set("10"); app.var_stop_c.set("60")
    app._start_test("all")
    assert app.link.loads_running() == {"arm", "gpu", "mem"}                # Full stress: the three loads together
    pump(app, 200)
    assert app.tripped and app.link.loads_running() == set(), app.rec.last()["tj_c"]
    assert any("reached the 60 C limit" in e for _, e in app.rec.events())
    assert app.rec.peak("tj_c") < 62.5, app.rec.peak("tj_c")
    assert [p[0] for p in app.rec.periods()] == ["arm", "arm+gpu+mem"]
    assert app.rec.peak("gpu_load_pct") > 90 and app.rec.peak("vin_w") > 100
    app.var_stop_c.set("100")
    # ... stopped at the stop limit, under the pass limit: neither passed nor failed, ABORTED
    run = app.last_run
    assert run["outcome"] == "ABORTED" and "60 \u00b0C stop limit" in run["reason"] and run["name"] == "ARM + GPU + Memory stress", run["reason"]
    assert app.result_up and app.result_panel.opts["bg"] == G.RESULT_COLORS["ABORTED"] and "ABORTED" in panel_text()
    assert dict((r[0], r[3]) for r in app.result_rows)["test ran its full time"] == "STOPPED EARLY"
    assert os.path.basename(run["report_path"]).endswith("_arm-gpu-mem_ABORTED_report.txt") and "STOPPED EARLY" in run["report"]
    app._hide_result(); pump(app, 240)                                      # (cooled down again)

    # a temperature crossing its pass / fail limit stops the test there, and the test has FAILED
    app.trip_c = 70.0
    app._start_test("all"); pump(app, 200)
    run = app.last_run
    assert app.tripped and app.link.loads_running() == set() and app.run is None
    assert run["outcome"] == "FAIL" and run["reason"].startswith("tj 7") and "reached the 70 \u00b0C limit" in run["reason"], run["reason"]
    assert 70.0 <= max(s["tj_c"] for s in run["data"].samples) < 72.5 and run["ran_s"] < 200
    assert app.result_up and app.result_panel.opts["bg"] == G.RESULT_COLORS["FAIL"] and "FAIL" in panel_text() and run["reason"] in panel_text()
    rows = {r[0]: r for r in app.result_rows}
    assert rows["tj peak (hottest junction)"][2:] == ("below 70 \u00b0C", "FAIL") and rows["GPU rail peak"][3] == "", rows
    text = open(run["report_path"]).read()
    assert "Result:       FAIL" in text and "Reason:       tj 7" in text and "below 70 C  FAIL" in text and "0 of 1 judged metrics passed" in text, text
    assert "test stopped, FAIL: tj 7" in text and os.path.basename(run["report_path"]).endswith("_arm-gpu-mem_FAIL_report.txt")
    assert any("test stopped, FAIL" in e for _, e in app.rec.events()) and status(app).startswith("ARM + GPU + Memory stress: FAIL")
    app._fill_table()
    assert list(app.table.rows.values())[-1][-1].startswith("FAIL: tj 7"), list(app.table.rows.values())[-1]
    assert list(app.table.rows.values())[-2][-1].startswith("ABORTED: tj"), list(app.table.rows.values())[-2]
    app._show_result("plot"); app._draw_result_plot()
    assert any("Pass limit 70" in t for t in app.result_chart.texts()) and any(t.startswith("FAIL   20") for t in app.result_chart.texts())
    app._hide_result(); app.trip_c = 80.0; pump(app, 240)

    # the operator's stop
    app._start_test("gpu"); pump(app, 20); assert app.link.loads_running() == {"gpu"}
    app._stop_test(); pump(app, 5)
    assert app.link.loads_running() == set() and any("stopped by the operator" in e for _, e in app.rec.events())
    assert app.last_run["outcome"] == "ABORTED" and app.last_run["reason"] == "stopped by the operator" and app.result_up
    app._hide_result()
    app._stop_test(); assert status(app) == "no test is running"

    # the memory load by itself: memory in use climbs, the fan's speed is recorded and follows the temperature
    idle_ram, idle_fan = app.rec.samples[5]["ram_mb"], app.rec.samples[5]["fan_rpm"]
    assert 2300 <= idle_fan < 2500 and 40 < app.rec.samples[5]["fan_pct"] < 48, (idle_fan, app.rec.samples[5]["fan_pct"])
    app.var_min["mem"].set("1"); app._start_test("mem"); pump(app, 30)
    assert app.link.loads_running() == {"mem"} and "Memory stress started" in status(app), status(app)
    assert app.rec.last()["test"] == "mem" and app.rec.last()["ram_mb"] > idle_ram + 50000
    assert "MEMORY STRESS" in app.lbl_state.opts["text"] and app.lbl_count_sub.opts["text"] == "Memory stress"
    pump(app, 40); assert app.link.loads_running() == set() and status(app).startswith("Memory stress: PASS")
    app._hide_result()
    assert app.rec.peak("fan_rpm") > 3500 and app.rec.names()[-2:] == ["fan_pct", "fan_rpm"], app.rec.names()
    assert "fan " in app.lbl_values.opts["text"] and "memory " in app.lbl_values.opts["text"], app.lbl_values.opts["text"]
    assert "Fan (RPM)" in app.chart.texts() and any(t.startswith("Fan speed ") for t in app.chart.texts()), app.chart.texts()
    assert app.rows["fan_rpm"][1].opts["text"] == "%.0f" % app.rec.peak("fan_rpm")
    # the NVMe drive and the board sensor: recorded and plotted with the chip's zones, but never "the hottest zone" of a test
    assert app.rec.temps() == ["tj_c", "cpu_c", "gpu_c", "soc012_c", "soc345_c", "nvme_c", "board_c", "board2_c"], app.rec.temps()
    assert 34 < app.rec.last()["nvme_c"] < 50 and 30 < app.rec.last()["board_c"] < 55 and app.rec.peak("nvme_c") < app.rec.peak("tj_c")
    assert any(t.startswith("NVMe drive ") for t in app.chart.texts()) and any(t.startswith("board sensor ") for t in app.chart.texts())
    assert "nvme_c" in app.rows and all(s["hottest"] in ("cpu", "gpu", "soc012", "soc345") for s in TG.summarize(app.rec))

    # save: the CSV and its summary in perf_data/, the note at the right of the buttons
    n = len(app.rec)
    app._save()
    files = sorted(os.listdir(G.DATA_DIR))
    assert len(files) == 2 and files[0].endswith("_arm_arm_gpu_mem_gpu_mem.csv") and files[1].endswith("_summary.txt"), files
    assert status(app).startswith("saved thor_thermal_") and "(%d samples)" % n in status(app), status(app)
    assert not app.rec.unsaved
    csv_path = os.path.join(G.DATA_DIR, files[0])
    summary = open(os.path.join(G.DATA_DIR, files[1])).read()
    assert "Test 1: ARM stress" in summary and "PASS" in summary and "Events" in summary, summary

    # clear asks twice when there is unsaved data; load is refused while recording
    pump(app, 5)
    assert app.rec.unsaved
    app._clear(); assert "press Clear plot again" in status(app) and len(app.rec) == n + 5
    app._load(); assert "stop the recording" in status(app)
    app._clear(); assert len(app.rec) == 0 and "plot cleared" in status(app)
    pump(app, 10); assert len(app.rec) == 10 and app.rec.samples[0]["t_s"] == 0.0

    # stop recording, then load the saved file back
    app._toggle_record()
    assert not app.recording and app.ibuttons["rec"][1].opts["text"] == "Start baseline"
    app._on_stats_end(0, "", True)
    PICK["path"] = csv_path
    app._load(); assert "press Load CSV again" in status(app)              # 10 unsaved samples
    app._load()
    assert app.rec.loaded and len(app.rec) == n and status(app).startswith("loaded thor_thermal_"), status(app)
    app._summary_at = 0.0; app._tick()
    assert any(t.startswith("FILE thor_thermal_") for t in app.chart.texts())
    assert len(app.table.rows) == 5 and app.lbl_state.opts["text"] == "FILE LOADED", app.table.rows
    assert [r[0] for r in app.table.rows.values()] == ["ARM stress", "ARM + GPU + Memory stress", "ARM + GPU + Memory stress", "GPU stress", "Memory stress"]
    got = [r[-1].split(":")[0] for r in app.table.rows.values()]            # a saved file keeps each test's verdict
    assert got == ["PASS (still rising at the end)", "ABORTED", "FAIL", "ABORTED", "PASS (still rising at the end)"], got
    assert "fan_rpm" in app.rec.names() and app.rec.peak("fan_rpm") > 3500                                   # the fan is in the saved file
    PICK["path"] = os.path.join(G.DATA_DIR, files[1])                       # not a result file: refused with a note, the record stays
    app._load(); assert "could not load" in status(app) and len(app.rec) == n
    PICK["path"] = ""
    app._load()                                                             # the dialog cancelled: nothing changes
    assert len(app.rec) == n

    # a test started with a file shown records live again
    app._start_test("arm")
    assert app.recording and not app.rec.loaded and len(app.rec) == 0
    app.link._run_stats = True
    pump(app, 10)
    assert app.rec.samples[0]["event"].startswith("ARM stress started") and app.rec.last()["test"] == "arm"

    # the link lost during a test: said in red, the loads told to stop
    app._on_stats_end(255, "ssh: connect to host 10.42.0.55 port 22: No route to host", False)
    assert not app.recording and "No route to host" in status(app)
    pump(app, 2); assert app.link.loads_running() == set()
    run = app.last_run                                                      # ... and the test is ABORTED, with its report
    assert run["outcome"] == "ABORTED" and "statistics stopped" in run["reason"] and "No route to host" in run["reason"] and app.result_up
    assert os.path.exists(run["report_path"]) and "Result:       ABORTED" in run["report"]
    assert app.btn_last_result.called("state")[-1][1] == (["!disabled"],)
    app._hide_result()

    # the tests list: a line per test, its own scrollbar, Expand / Contract; unchanged rows are not rebuilt (a scrolled list stays put)
    assert app.lbl_tests.opts["text"].startswith("1 test in the record") and app.table.opts["height"] == 3
    assert app.table.opts.get("yscrollcommand") is not None
    app._toggle_tests_size(); assert app.table.opts["height"] == 10 and "Contract tests" in app.btn_tests_size.opts["text"]
    app._toggle_tests_size(); assert app.table.opts["height"] == 3 and "Expand tests" in app.btn_tests_size.opts["text"]
    before = dict(app.table.rows); n_ins = len(app.table.called("see"))
    app._fill_table(); assert app.table.rows == before
    # the status log, as AxonDrive's: hide / show, expand / contract, copy, save (a note at the right of the buttons), clear
    assert len(app.log_lines) > 5 and app.log_lines[0][8:].startswith("  Thor Stress Test Monitor") and app.txt_log.buf.count("\n") == len(app.log_lines)
    app._toggle_log_collapse()
    assert app.log_collapsed and app.btn_log_collapse.opts["text"] == "Show log" and app.txt_log.called("pack_forget")
    n_lines = len(app.log_lines); app.log("a line while hidden"); assert len(app.log_lines) == n_lines + 1
    app._toggle_log_collapse(); assert not app.log_collapsed and app.btn_log_collapse.opts["text"] == "Hide log"
    app._toggle_log_size(); assert app.txt_log.opts["height"] == 18 and "Contract log" in app.btn_log_size.opts["text"]
    app._toggle_log_size(); assert app.txt_log.opts["height"] == 5 and "Expand log" in app.btn_log_size.opts["text"]
    app._copy_log(); assert app.called("clipboard_append")[-1][1][0].endswith("a line while hidden\n") and "copied" in app.lbl_log_note.opts["text"]
    saved = app._save_log()
    assert os.path.dirname(saved) == G.STATUS_DIR and os.path.basename(saved).startswith("thor_monitor_status_")
    assert open(saved).read().splitlines() == app.log_lines and os.path.basename(saved) in app.lbl_log_note.opts["text"]
    class Key:                                                             # the log box is read-only but lets Ctrl+C through
        def __init__(self, keysym, state=0): self.keysym, self.state = keysym, state
    assert app._log_key(Key("x")) == "break" and app._log_key(Key("c", 0x4)) is None and app._log_key(Key("Down")) is None
    app._clear_log(); assert app.log_lines == [] and app.txt_log.buf == ""
    app.log("after the clear"); assert len(app.log_lines) == 1

    # the temperature unit (Settings): shown in Fahrenheit everywhere, held and saved in Celsius
    app._show_page("settings")
    assert app.page_mode == "settings" and app.ibuttons["settings"][1].opts["text"] == "Close settings"
    assert app.settings_pane.called("pack") and app.body.called("pack_forget")
    # the page scrolls: a canvas with a vertical scrollbar holds it, it opens at its top, the wheel scrolls it from any widget on it
    assert app.set_canvas.opts.get("yscrollcommand") is not None and app.set_canvas.items[0][0] == "window" and app.set_sb.opts["orient"] == "vertical"
    assert app.settings_pane.called("pack")[-1][2] == {"fill": "both", "expand": True} and app.set_canvas.called("yview_moveto")[-1][1] == (0,)
    # the Settings page saves itself when it is closed: what was typed or ticked and not applied is kept, and it says so
    assert app.lbl_saved.opts["text"] == "Settings are saved when this page is closed." and not hasattr(app, "btn_save_settings")
    keep = (app.var_fan.get(), app.var_fan_tests.get(), app.var_min["arm"].get())
    app.var_fan.set("70"); app.var_fan_tests.set(True); app.var_min["arm"].set("3")      # typed / ticked, nothing applied yet
    app.btn_close_settings.opts["command"]()
    st = T.load_settings()
    assert app.page_mode == "monitor" and st["fan_pct"] == 70.0 and st["fan_in_tests"] is True
    assert app.lbl_saved.opts["text"].startswith("saved ") and app.lbl_saved.opts["foreground"] == T.OK
    assert "settings saved in " + T.settings_path() in status(app) and "tests hold the fan at 70 %" in status(app)
    assert app.var_min["arm"].get() == "3"                                   # a one-run test time under the toolbar is left alone
    app._show_page("settings")
    app.var_fan.set("5"); app._show_page("settings")                        # the toolbar button closes the page too; a bad value is said in red
    assert app.page_mode == "monitor" and "NOT all saved" in app.lbl_saved.opts["text"] and T.load_settings()["fan_pct"] == 70.0
    assert "settings: not saved: the fan speed" in status(app)
    app._show_page("settings")
    app.var_def["gpu"].set("7"); app.var_fan.set("40"); app.var_fan_tests.set(False)
    app._show_page("help")                                                  # going to the help from Settings saves as well
    assert T.load_settings()["default_minutes"]["gpu"] == 7.0 and T.load_settings()["fan_in_tests"] is False and T.load_settings()["fan_pct"] == 40.0
    app._show_page("settings")
    app.var_def["gpu"].set("5"); app._times_changed(); app.var_fan.set(keep[0]); app.var_fan_tests.set(keep[1]); app.var_min["arm"].set(keep[2])
    app._show_page("monitor"); app._show_page("settings")
    # Close settings: at the top right, above the scrolling part, so it is in view wherever the page is scrolled
    btn = app.btn_close_settings
    assert btn.opts["text"] == "Close settings" and btn.called("pack")[-1][2] == {"side": "right"} and btn.master.master is app.settings_pane
    assert btn.master is not app.settings_inner and btn.master.called("pack")[-1][2]["side"] == "top"
    assert [k.opts.get("text") for k in app.settings_inner.kids].count("Close settings") == 0
    btn.opts["command"](); assert app.page_mode == "monitor"; app._show_page("settings"); assert app.page_mode == "settings"
    assert app.settings_inner.master is app.set_canvas and app.tbl_limits.binds.get("<Button-4>") and app.ent_fan.binds.get("<Button-5>")
    app.tbl_limits.binds["<Button-5>"](None); assert app.set_canvas.called("yview_scroll")[-1][1] == (3, "units")
    last_c = app.rec.last()["tj_c"]
    # the pass / fail limits: a read-only table of test_limits.json, the file's full path, and the warning
    lim_rows = app.tbl_limits.rows
    assert list(lim_rows) == [s[0] for s in G.LM.SPEC] and app.tbl_limits.opts["selectmode"] == "none", list(lim_rows)
    assert lim_rows["tj_pass_max_c"][:2] == ("PASS limit of tj", "80 \u00b0C") and lim_rows["tj_stop_c"][1] == "100 \u00b0C", lim_rows
    assert lim_rows["nvme_pass_max_c"][1] == "not judged" and lim_rows["power_mode_w"][1] == "120 W" and lim_rows["settle_drift_c"][1] == "0.5 \u00b0C"
    def pane_text(w):
        return [w.opts.get("text", "")] + [t for k in w.kids for t in pane_text(k)]
    said = "\n".join(str(t) for t in pane_text(app.settings_pane))
    assert G.LM.path() in said and os.path.isabs(G.LM.path()) and G.LM.path().endswith("test_limits.json"), said
    assert "WARNING: changing the limits can damage the Thor" in said and "Read-only" in said and "Problems found" not in said
    assert not any(isinstance(k, tk_standin.W) and k.opts.get("textvariable") is not None and "limit" in str(k.opts.get("text", "")).lower() for k in app.settings_pane.kids)
    app.var_unit.set("F"); app._unit_changed()
    assert app.tbl_limits.rows["tj_pass_max_c"][1] == "176 \u00b0F" and app.tbl_limits.rows["settle_drift_c"][1] == "0.9 \u00b0F", app.tbl_limits.rows
    assert app.tbl_limits.rows["power_mode_w"][1] == "120 W"
    assert app.unit == "F" and app.var_stop_c.get() == "212" and abs(app.stop_c() - 100.0) < 1e-9
    assert app.lbl_stop_unit.opts["text"].endswith("(\u00b0F)") and app.table.heads["peak"] == "Peak \u00b0F"
    app._fill_signals()                                                     # the signal list's heading follows the unit
    heads = group_heads()
    assert any("Temperature (\u00b0F)" in h for h in heads) and not any("\u00b0C" in h for h in heads) and any("Power (W)" in h for h in heads), heads
    app._show_page("settings")                                              # the same button again: back to the plot
    assert app.page_mode == "monitor" and app.ibuttons["settings"][1].opts["text"] == "Settings"
    app._summary_at = 0.0; app.dirty = True; app._tick()
    texts = app.chart.texts()
    assert "Temperature (\u00b0F)" in texts and "Pass limit 176 \u00b0F" in texts, texts
    assert ("tj %.1f \u00b0F" % (last_c * 1.8 + 32)) in app.lbl_values.opts["text"], app.lbl_values.opts["text"]
    assert app.rows["tj_c"][0].opts["text"] == "%.1f" % (last_c * 1.8 + 32)
    assert abs(app.rec.last()["tj_c"] - last_c) < 1e-9                      # the record itself is untouched
    app.var_stop_c.set("150"); assert abs(app.stop_c() - (150 - 32) / 1.8) < 1e-9
    app.var_unit.set("C"); app._unit_changed()
    assert app.unit == "C" and app.var_stop_c.get() == "65.6" and app.table.heads["peak"] == "Peak \u00b0C"
    app.var_stop_c.set("100")
    # the Thor's fan (Settings): held by hand within the limits file's range, or given back to the Thor
    assert app.var_fan.get() == "100" and app.fan_mode == "auto" and "under the Thor's own control" in app.lbl_fan_set.opts["text"]     # as the Thor answered
    assert "Closing this tool also gives the fan back" in app.lbl_fan_set.opts["text"]
    # the fan-speed box has up / down arrows in steps of 10 %, from the lowest manual speed to 100
    sp = app.ent_fan.opts
    assert (sp["from_"], sp["to"], sp["increment"]) == (30.0, 100.0, 10.0) and sp["textvariable"] is app.var_fan and app.ent_fan.binds.get("<Return>")
    for typed, stepped in (("47", "50"), ("95", "100"), ("12", "30"), ("x", "30"), ("100", "100")):
        app.var_fan.set(typed); sp["command"](); assert app.var_fan.get() == stepped, (typed, app.var_fan.get())
    # the box to the right of Automatic says who controls the fan; opening Settings asked the Thor
    pump(app, 1)
    box = app.lbl_fan_state
    assert box.opts["relief"] == "sunken" and box.opts["text"] == "AUTOMATIC: the Thor controls it" and box.opts["fg"] == T.OK, box.opts
    assert app.fan_mode == "auto" and app.fan_helper == G.FAN_HELPER_VERSION
    kids = [k for k in box.master.kids]
    assert kids.index(box) == len(kids) - 1 and kids[-2].opts.get("text") == "Automatic"          # to the right of the Automatic button
    app.fan_mode = None; app._fan_state_box()
    for bad in ("fast", "", "101", "10"):
        app.var_fan.set(bad); assert app._fan_set() is False and app.lbl_fan_set.opts["foreground"] == T.BAD, bad
    assert "30 to 100" in app.lbl_fan_set.opts["text"] and app.link.fan_manual is None
    app.var_fan.set("80"); assert app._fan_set() is True
    pump(app, 3)
    assert app.fan_mode == 80.0 and app.link.fan_manual == 80.0 and "held at 80 %" in app.lbl_fan_set.opts["text"], app.lbl_fan_set.opts
    assert box.opts["text"] == "MANUAL: held at 80 %" and box.opts["fg"] == T.WARN
    fan = TG.parse_fan(app.link.fan_line())
    assert abs(fan["fan_rpm"] - 5371 * 0.8) < 2 and abs(fan["fan_pct"] - 80) < 1, fan
    assert T.load_settings()["fan_pct"] == 80.0
    assert any("Thor fan: 80 %" in l for l in app.log_lines)
    assert app._fan_auto() is True
    pump(app, 3)
    assert app.fan_mode == "auto" and app.link.fan_manual is None and "under the Thor's own control" in app.lbl_fan_set.opts["text"]
    assert box.opts["text"] == "AUTOMATIC: the Thor controls it" and box.opts["fg"] == T.OK
    # what the Thor reports decides the box: a fan left held by an earlier session, a fan nothing holds, a Thor that cannot say
    app._on_fan_state(True, "fan=manual pwm=128 rpm=2600 hold=128 helper=3")
    assert app.fan_mode == 50.0 and box.opts["text"] == "MANUAL: held at 50 %"
    app._on_fan_state(True, "fan=manual pwm=77 rpm=1750")
    assert app.fan_mode is None and "not held" in box.opts["text"] and box.opts["fg"] == T.BAD and app.fan_helper == 1
    app._on_fan_state(False, "the fan helper is not installed on the Thor (Help, Troubleshooting: The Fan Cannot Be Set)")
    assert box.opts["text"].startswith("not known: the fan helper is not installed") and box.opts["fg"] == T.BAD
    # an old helper on the Thor (it sets the fan once and the kernel takes it back): said in red, with what to do
    app._on_fan_set(50.0, True, "fan=manual pwm=128 rpm=1789")
    assert "old one" in app.lbl_fan_set.opts["text"] and "Install thor_setup/thor_fan" in app.lbl_fan_set.opts["text"] and "old helper" in box.opts["text"]
    assert any("fan helper on the Thor is version 1, not 3" in l for l in app.log_lines)
    app._on_fan_set(None, True, "fan=auto pwm=77 rpm=1750 helper=3"); assert box.opts["text"] == "AUTOMATIC: the Thor controls it"
    assert TG.parse_fan(app.link.fan_line())["fan_rpm"] < 5371 * 0.75 and any("Thor fan: automatic" in l for l in app.log_lines)
    app.recording = True; app._on_fan_set(90.0, True, "fan=manual"); app.recording = False     # while recording it is an event of the record
    assert app.pending_events[-1] == "fan set to 90 %"; app.pending_events.pop(); app.fan_mode = "auto"
    app._on_fan_set(60.0, False, "the fan helper is not installed on the Thor")       # the Thor refused: said in red, nothing changes
    assert app.fan_mode == "auto" and "was not set to 60 %" in app.lbl_fan_set.opts["text"] and app.lbl_fan_set.opts["foreground"] == T.BAD
    assert box.opts["text"].startswith("not set: the fan helper is not installed"); app._fan_state_box()
    # the theme: saved at once, applied at the next start; Restart now is refused while recording
    assert app.btn_restart.opts["state"] == "disabled"
    app.var_theme.set("light"); app._theme_changed()
    assert T.load_settings()["theme"] == "light" and app.btn_restart.opts["state"] == "normal" and "restart" in status(app)
    app.recording = True; app._restart(); assert "stop the recording" in status(app) and not app.closing
    app.recording = False
    app.var_theme.set("dark"); app._theme_changed(); assert app.btn_restart.opts["state"] == "disabled"

    # the default test times (Settings): one per stress button, applied to the boxes under the toolbar and saved
    app.var_def["arm"].set("15"); app.var_def["gpu"].set("20"); app.var_def["all"].set("45")
    assert app._times_changed() is True and "ARM 15, GPU 20, Memory 5, Full 45" in status(app)
    assert (app.var_min["arm"].get(), app.var_min["gpu"].get(), app.var_min["all"].get()) == ("15", "20", "45")
    assert T.load_settings()["default_minutes"] == {"arm": 15.0, "gpu": 20.0, "mem": 5.0, "all": 45.0}
    assert (app.test_seconds("arm"), app.test_seconds("gpu"), app.test_seconds("all")) == (900, 1200, 2700)
    app.var_min["gpu"].set("1"); assert app.test_seconds("gpu") == 60 and app.defaults_min["gpu"] == 20.0   # one run only
    app.var_def["gpu"].set("abc"); assert app._times_changed() is False
    assert "Not applied" in app.lbl_times.opts["text"] and app.var_def["gpu"].get() == "20" and app.defaults_min["gpu"] == 20.0
    app.var_def["arm"].set("99999"); app.var_def["all"].set(""); assert app._times_changed()
    assert app.defaults_min == {"arm": 43200.0, "gpu": 20.0, "mem": 5.0, "all": 5.0}                                     # clamped (30 days); empty: the built-in default
    # 0.1.25: a 24-hour test: 1440 minutes is accepted, the countdown shows hours, the test's data is kept while it runs
    app.var_def["all"].set("1440"); assert app._times_changed() and app.defaults_min["all"] == 1440.0 and app.var_min["all"].get() == "1440"
    assert app.test_seconds("all") == 86400 and G.MAX_MINUTES == 43200.0
    app._hide_result(); pump(app, 200); app._start_test("all"); pump(app, 3)
    assert app.run["asked_s"] == 86400.0 and any("long test (24.0 h): about 86400 samples" in l for l in app.log_lines)
    app._tick()
    big = app.lbl_count.opts["text"]
    assert big in ("24:00:00", "23:59:59", "23:59:58") and app.lbl_count.opts["font"][1] == 28 and big in app.lbl_state.opts["text"], big
    assert not [f for f in os.listdir(G.RESULTS_DIR) if "RUNNING" in f]
    assert app.run["checkpoint_every"] == 3600.0                             # hourly in a test of more than 6 hours, every 10 min in a shorter one
    app.run["checkpoint_at"] = time.time() - 1; app._tick()                 # the data so far, written over each time
    keep_files = [f for f in os.listdir(G.RESULTS_DIR) if "RUNNING" in f]
    assert len(keep_files) == 1 and keep_files[0].endswith("_arm-gpu-mem_RUNNING_data.csv") and app.run["checkpoint_at"] > time.time() + 3500
    kept = TG.Record.load_csv(os.path.join(G.RESULTS_DIR, keep_files[0]))
    assert len(kept) >= 3 and kept.samples[-1]["test"] == "arm+gpu+mem"
    app._stop_test(); pump(app, 4)                                          # the test's real files replace it
    assert not [f for f in os.listdir(G.RESULTS_DIR) if "RUNNING" in f] and os.path.exists(app.last_run["data_path"])
    assert "min run of 1440 min asked" in app.last_run["report"] and app.last_run["outcome"] == "ABORTED"
    app._hide_result(); app._tick(); assert app.lbl_count.opts["font"][1] == 40
    # a 30-day test: accepted, but not at one sample a second (2.6 million samples): a running recording is not loaded ...
    app.var_min["all"].set("43200"); assert app.test_seconds("all") == 30 * 86400
    assert app.recording and app.sample_s_now == 1.0
    app._start_test("all")
    assert app.run is None and app.link.loads_running() == set() and "not started: a 30.0-day test" in status(app) and "to 13 or more" in status(app)
    app.sample_s_now = 15.0                                                 # ... and at 15 s it runs (172,800 samples); the countdown has the room
    app._start_test("all"); pump(app, 2); app._tick()
    assert app.run is not None and app.lbl_count.opts["text"].startswith("7") and len(app.lbl_count.opts["text"]) == 9 and app.lbl_count.opts["font"][1] == 22
    app._stop_test(); pump(app, 4); app._hide_result(); app.sample_s_now = 1.0
    # ... and with no recording running yet, the interval is lengthened by the tool before the recording starts
    was_rec = app.recording; app.recording = False; app.var_interval.set("1")
    asked = app.test_seconds("all"); every = app._float(app.var_interval, 1, 0.2, 60)
    assert asked / every > G.MAX_TEST_SAMPLES and int(G.math.ceil(asked / float(G.MAX_TEST_SAMPLES))) == 13
    app.recording = was_rec; app.var_interval.set("1")
    app.var_def["all"].set("5"); assert app._times_changed(); pump(app, 200)
    app.var_def["arm"].set("10"); app.var_def["gpu"].set("5"); assert app._times_changed()
    # the MAXN power mode: no GPU load is started in it (NVIDIA advises against long heavy workloads there); ARM alone still runs
    mode = app.info["mode"]; app.info["mode"] = "MAXN"
    app._start_test("gpu"); assert app.link.loads_running() == set() and "MAXN" in status(app)
    app._start_test("all"); assert app.link.loads_running() == set() and "MAXN" in status(app)
    app.info["mode"] = mode

    # the Thor's address lives in Settings; with the simulated Thor it is not used
    assert app.var_ip.get() == "10.42.0.55" and app.var_user.get() == "apptronik" and app.var_host.get() == "simulated Thor"
    assert app._thor_changed() is False and "simulated" in app.lbl_thor_set.opts["text"]

    # the help: a pane of this window (no new window), the contents, a topic, search, and back
    app._show_page("help")
    hp = app.help_pane
    assert app.page_mode == "help" and hp is not None and app.ibuttons["help"][1].opts["text"] == "Close help"
    ids = list(hp.tree.rows)
    assert ids[0] == "00-welcome" and "thor-stress-test-monitor-user-guide/running-a-test" in ids and len(ids) > 20, ids
    assert hp.text.buf.startswith("Welcome\n") and "Chapters" in hp.text.buf and "The Short Version" in hp.text.buf    # a book's page lists its chapters
    assert hp.show("00-welcome/the-short-version") and "Start baseline" in hp.text.buf
    assert hp.show("thor-stress-test-monitor-user-guide/the-buttons") and "Fit plot" in hp.text.buf and "Load CSV" in hp.text.buf
    assert hp.show("thor-stress-test-monitor-user-guide/reading-the-plot") and "[picture]" in hp.text.buf
    hp.var_q.set("gpu-burn"); hp._search()
    assert "30-troubleshooting/gpu-stress-cannot-run" in hp.tree.rows and "topic" in hp.lbl_hits.opts["text"], hp.tree.rows
    hp.tree.selection_set("30-troubleshooting/gpu-stress-cannot-run"); hp._on_select()
    assert "thor_gpu_setup.sh" in hp.text.buf
    hp.var_q.set(""); hp._search(); assert len(hp.tree.rows) == len(ids)
    assert hp.show_title("Safety") and not hp.show("no-such-topic")
    pump(app, 3)                                                            # the recording carries on under the help
    app._show_page("help", toggle=False); assert app.page_mode == "help"    # F1 with the help open leaves it open
    app._show_page("help"); assert app.page_mode == "monitor" and app.body.called("pack")

    # closing with unsaved samples keeps them, and saves the settings
    app.vars["gpu_c"].set(False)
    # a load that does not run to its end (gpu-burn not starting, stress-ng killed): the test is ABORTED and whatever still runs is stopped
    app._hide_result(); app._start_test("all"); pump(app, 5)
    assert app.recording and app.link.loads_running() == {"arm", "gpu", "mem"}
    app._on_load_end("gpu", 1, "gpu_burn: CUDA error", False)
    assert app.run is not None and app.run["verdict"] == "ABORTED" and not app.result_up              # the other loads are still ending
    pump(app, 3)
    run = app.last_run
    assert app.run is None and app.link.loads_running() == set() and run["outcome"] == "ABORTED" and app.result_up
    assert run["reason"] == "GPU stress did not run to its end: gpu_burn: CUDA error", run["reason"]
    app._hide_result()
    # Settings: "During each test, hold the fan ..." sets the fan by hand at the start of a test and returns it to automatic at its end
    assert app.var_fan_tests.get() is False and app.last_run["fan_text"] == "the Thor's own control" and "Fan:          the Thor's own control" in app.last_run["report"]
    app._hide_result(); app.var_fan.set("60"); app.var_fan_tests.set(True); app.chk_fan_tests.opts["command"]()
    assert T.load_settings()["fan_in_tests"] is True and T.load_settings()["fan_pct"] == 60.0 and "hold the fan at 60 %" in status(app)
    app._start_test("arm"); pump(app, 4)
    assert app.run["fan_pct"] == 60.0 and app.link.fan_manual == 60.0 and app.fan_mode == 60.0 and app.lbl_fan_state.opts["text"] == "MANUAL: held at 60 %"
    assert abs(app.rec.last()["fan_pct"] - 60) < 1
    app._stop_test(); pump(app, 4)
    run = app.last_run
    assert app.link.fan_manual is None and app.fan_mode == "auto" and app.lbl_fan_state.opts["text"] == "AUTOMATIC: the Thor controls it"
    assert run["fan_text"] == "held at 60 % for the test, then returned to automatic" and ("Fan:          " + run["fan_text"]) in run["report"]
    assert any("fan set to 60 %" in e for _, e in app.rec.events()) and any("fan set to automatic" in e for _, e in app.rec.events())
    assert any("Fan: held at 60 %" in t for t in panel_text())
    app._hide_result(); app._start_test("arm"); pump(app, 2)                # a Thor that refuses: the test runs on, the report says so
    app._on_fan_set(60.0, False, "the fan helper is not installed on the Thor")
    assert app.link.loads_running() == {"arm"}
    app.link.fan_manual = None; app._stop_test(); pump(app, 4)
    assert "60 % was asked for the test but NOT set (the fan helper is not installed" in app.last_run["report"]
    app.var_fan_tests.set(False); app.chk_fan_tests.opts["command"](); assert "leave the fan as it is" in status(app)
    # 0.1.23: Set fan chooses the manual speed for the tests too (the box is ticked), Automatic the Thor's own control (it is cleared)
    app._hide_result(); app.var_fan.set("50"); assert app._fan_set(); pump(app, 2)
    assert app.var_fan_tests.get() is True and T.load_settings()["fan_in_tests"] is True and app.fan_mode == 50.0
    app._start_test("arm"); pump(app, 3); app._stop_test(); pump(app, 3)    # the case of Dec 4: Set fan, then a test: the test ends in Automatic
    assert app.fan_mode == "auto" and app.link.fan_manual is None and "held at 50 % for the test" in app.last_run["fan_text"]
    assert any("the fan is held at 50 % for this test" in l for l in app.log_lines)
    app._hide_result(); app._start_test("arm"); pump(app, 3)                # ... and the next test holds it again
    assert app.link.fan_manual == 50.0
    app._stop_test(); pump(app, 3); app._hide_result()
    assert app._fan_auto(); pump(app, 2)
    assert app.var_fan_tests.get() is False and T.load_settings()["fan_in_tests"] is False
    app._start_test("arm"); pump(app, 3); assert app.link.fan_manual is None; app._stop_test(); pump(app, 3)
    # 0.1.23: a test is one stretch of the record though its loads end seconds apart (gpu-burn ends well after stress-ng on the Thor)
    app._hide_result(); pump(app, 5); n_tests = len(app.rec.periods())
    app._start_test("all"); pump(app, 4)
    app.link._until.pop("arm"); app._on_load_end("arm", 0, "", False); pump(app, 4)
    assert app.link.loads_running() == {"gpu", "mem"} and app.run is not None and app.rec.last()["test"] == "arm+gpu+mem", app.rec.last()["test"]
    app._stop_test(); pump(app, 4)
    assert len(app.rec.periods()) == n_tests + 1 and app.rec.periods()[-1][0] == "arm+gpu+mem", app.rec.periods()[-3:]
    text = TG.report(app.rec, app.trip_c, "t", app.limits.values, app.limits.source)       # the summary gives each test's own verdict
    heads = [l for l in text.splitlines() if l.startswith("Test ")]
    # (the verdict is the test's own: ABORTED by the stop here, or FAIL when the simulated Thor, still warm from the tests before,
    #  reached the limit first, or PASS when its short time was up just before the stop; the check once said ABORTED only)
    said = app.last_run["outcome"]                                          # (in this scripted run the Thor's clock is stepped by hand, so now and
    assert said in ("ABORTED", "FAIL", "PASS") and "ARM + GPU + Memory stress" in heads[-1]     # then the verdict's event falls outside the test's
    assert ("[%s" % said) in heads[-1] or "[PASS]" in heads[-1], (said, heads[-1])              # stretch and the summary judges the figures itself)
    # 0.1.23: a Thor that did not answer (still starting up) is asked again by itself
    asked = []
    real_check = app.link.check; app.link.check = lambda: asked.append(1)
    info = app.info; app._on_info(None)
    assert "asking again" in app.lbl_link.opts["text"] and app._recheck_at is not None
    app._tick(); assert asked == []                                         # not before its time
    app._recheck_at = time.time() - 1; app._tick(); assert asked == [1] and app._recheck_at is None
    app.link.check = real_check; app._on_info(info); assert app._recheck_at is None and "connected" in app.lbl_link.opts["text"]
    app._hide_result(); app._start_test("all"); pump(app, 3); app._stop_test(); pump(app, 3)       # (the last test is a Full stress again)
    # Re-Run Test on the result panel: the panel closes and the same test starts again
    def find(w, text):
        if w.opts.get("text") == text and w.opts.get("command") is not None:       # a button, not the table's heading
            return w
        for kid in w.kids:
            r = find(kid, text)
            if r is not None:
                return r
    app._show_result("result")
    assert app.last_run["which"] == "all" and find(app.result_panel, "Re-Run Test") is not None and find(app.result_panel, "Result") is None
    find(app.result_panel, "Re-Run Test").opts["command"]()
    assert not app.result_up and app.link.loads_running() == {"arm", "gpu", "mem"} and app.run is not None and app.run["which"] == "all"
    pump(app, 3); app._stop_test(); pump(app, 3)
    assert app.last_run["outcome"] in ("ABORTED", "FAIL") and app.last_run["which"] == "all" and app.result_up       # (FAIL: a still-warm simulated Thor)
    app._show_result("report"); assert find(app.result_panel, "Result") is not None and find(app.result_panel, "Re-Run Test") is None
    n_reports = len([f for f in os.listdir(G.RESULTS_DIR) if f.endswith("_report.txt")])
    app._hide_result(); app._start_test("arm"); pump(app, 4)                # ... and a test running at the close is ABORTED, with its report
    assert app.run is not None and app.link.loads_running() == {"arm"}
    app.var_fan.set("70"); assert app._fan_set(); pump(app, 2)              # ... and a fan held by hand is given back to the Thor
    assert app.fan_mode == 70.0 and app.link.fan_manual == 70.0
    sim = app.link
    app._on_close()
    assert sim.fan_manual is None and app.fan_restored is True
    assert app.run is None and app.last_run["outcome"] == "ABORTED" and app.last_run["reason"] == "the window was closed" and not app.result_up
    assert len([f for f in os.listdir(G.RESULTS_DIR) if f.endswith("_report.txt")]) == n_reports + 1
    left = sorted(os.listdir(G.DATA_DIR))
    assert any(f.endswith("_autosave.csv") for f in left), left
    import json
    st = json.load(open(T.settings_path()))
    assert st["hidden"] == ["gpu_c"] and st["stop_c"] == 100 and "host" not in st and st["temp_unit"] == "C" and st["theme"] == "dark", st
    assert st["default_minutes"] == {"arm": 10.0, "gpu": 5.0, "mem": 5.0, "all": 5.0} and st["defaults_rev"] == 2 and "test_minutes" not in st, st

    # a real (not simulated) window: the default address, a change in Settings, what is refused, what is saved
    json.dump({"host": "mich@192.168.7.9", "test_minutes": 7}, open(T.settings_path(), "w"))    # a settings file of an earlier version
    app = G.ThorMonitor(simulate=False)
    assert app.defaults_min == {"arm": 7.0, "gpu": 5.0, "mem": 5.0, "all": 5.0} and app.var_min["arm"].get() == "7"     # the old single box: the ARM default
    assert (app.var_user.get(), app.var_ip.get(), app.var_host.get()) == ("mich", "192.168.7.9", "mich@192.168.7.9")
    json.dump({"default_minutes": {"arm": 12, "gpu": 30, "all": 30}}, open(T.settings_path(), "w"))         # what 0.1.5 saved: 30 min GPU / All
    app = G.ThorMonitor(simulate=False)
    assert app.defaults_min == {"arm": 12.0, "gpu": 5.0, "mem": 5.0, "all": 5.0}, app.defaults_min                      # back to the short defaults, ARM kept
    json.dump({"default_minutes": {"arm": 10, "gpu": 30, "all": 30}, "defaults_rev": 2}, open(T.settings_path(), "w"))
    app = G.ThorMonitor(simulate=False)
    assert app.defaults_min["gpu"] == 30.0                                                                    # 30 chosen on purpose later: kept
    os.remove(T.settings_path())
    app = G.ThorMonitor(simulate=False)
    assert G.DEFAULT_IP == "10.42.0.55" and app.var_ip.get() == "10.42.0.55" and app.var_host.get() == "apptronik@10.42.0.55"
    assert "10.42.0.55" in app.lbl_thor_set.opts["text"] and app.ent_ip.opts["state"] == "normal"
    app.var_ip.set(" 10.42.0.77 "); assert app._thor_changed() is True
    assert app.var_host.get() == "apptronik@10.42.0.77" and "now apptronik@10.42.0.77" in status(app)
    st = json.load(open(T.settings_path()))
    assert st["thor_ip"] == "10.42.0.77" and st["thor_user"] == "apptronik" and "host" not in st, st
    app._ensure_link(); assert app.link.host == "apptronik@10.42.0.77" and not app.link.simulated
    for bad in ("10.42.0.55; rm -rf x", "-oProxyCommand=x", "a b"):
        app.var_ip.set(bad); assert app._thor_changed() is False
        assert app.var_host.get() == "apptronik@10.42.0.77" and "Not applied" in app.lbl_thor_set.opts["text"]
    app.var_ip.set(""); assert app._thor_changed() and app.var_ip.get() == "10.42.0.55"   # an empty box: the default again
    app._ensure_link(); assert app.link.host == "apptronik@10.42.0.55"
    app.recording = True; app._set_buttons()
    assert app.ent_ip.opts["state"] == "disabled"
    app.var_ip.set("10.9.9.9"); assert app._thor_changed() is False
    assert app.var_ip.get() == "10.42.0.55" and "Stop the recording" in app.lbl_thor_set.opts["text"]
    app.recording = False
    assert G.split_host("root@thor.local") == ("root", "thor.local") and G.split_host("10.1.2.3") == ("apptronik", "10.1.2.3")
    app = G.ThorMonitor(simulate=False, host="tester@10.42.0.60")                   # --host: used and remembered
    assert app.var_host.get() == "tester@10.42.0.60" and json.load(open(T.settings_path()))["thor_ip"] == "10.42.0.60"
    # 0.1.30: the tool tests many Thors. A Thor that answers but is not set up (or does not answer: a new Thor has no ssh key of
    # this computer yet) gets "Set up this Thor" beside the link status; it starts the installer's Thor steps in their own process
    class Proc:
        rc = None
        def poll(self):
            return self.rc
    started, checks = [], []
    real_popen = G.subprocess.Popen
    G.subprocess.Popen = lambda argv, **k: started.append((argv, k, Proc())) or started[-1][2]
    app._ensure_link().check = lambda: checks.append(1)                             # (no ssh from this run)
    ready = {"host": "thor-a", "nproc": 14, "stress_ng": True, "gpu_burn": True, "mode": "120W", "trip_c": 80.0, "tegrastats": True, "fan_helper": G.FAN_HELPER_VERSION}
    app._on_info(dict(ready))
    assert app.setup_gaps == [] and not app.thor_setup_shown and not app.btn_thor_setup.called("pack")
    app._on_info(dict(ready, host="thor-b", stress_ng=False, gpu_burn=False, fan_helper=0))          # the next Thor on the cable: nothing on it yet
    assert app.setup_gaps == ["stress-ng is not installed", "gpu-burn is not built", "the fan helper is not installed"]
    assert app.thor_setup_shown and app.btn_thor_setup.called("pack") and app.btn_thor_setup.opts["text"] == "Set up this Thor ..."
    assert "this Thor is not set up for every test: stress-ng is not installed; gpu-burn is not built; the fan helper is not installed" in status(app)
    app._on_info(dict(ready)); assert not app.thor_setup_shown and app.btn_thor_setup.called("pack_forget")
    app._on_info(None)                                                              # no answer at all: offered too
    assert app.setup_gaps == ["no answer"] and app.thor_setup_shown and "no answer from the Thor" in app.lbl_link.opts["text"]
    app.run = {"which": "arm"}; assert app._thor_setup() is False and "a test is running" in status(app) and started == []
    app.run = None
    assert app.btn_thor_setup.opts["command"]() is True
    argv, kw, proc = started[0]
    assert argv == [sys.executable, os.path.join(G.ROOT, "install", "run_thor_install.py"), "--thor-setup", "--mode", "remote", "--thor", "tester@10.42.0.60"]
    assert kw == {"cwd": G.ROOT} and "Thor setup started for tester@10.42.0.60" in status(app)
    assert app._thor_setup() is False and "already open" in status(app) and len(started) == 1       # one setup window at a time
    app._tick(); assert checks == [] and app.thor_setup_proc is proc                # still open: nothing happens
    proc.rc = 0
    app._tick(); assert app.thor_setup_proc is None and checks == [1]               # closed: the Thor is asked again what it has
    assert any("the Thor setup was closed" in l for l in app.log_lines)
    def button_of(w, text):
        return w if (w.opts.get("text") == text and w.opts.get("command") is not None) else next((r for r in (button_of(k, text) for k in w.kids) if r), None)
    assert button_of(app.settings_inner, "Thor setup ...") is not None              # the same from Settings, for a Thor that reports no gap
    app.var_host.set("local"); assert app._thor_setup() is True and started[1][0][-3:] == ["--thor-setup", "--mode", "local"]
    G.subprocess.Popen = real_popen
    sim = G.ThorMonitor(simulate=True)                                              # the simulated Thor is never "not set up"
    sim._on_info(None); assert sim.setup_gaps == [] and not sim.thor_setup_shown
    # a limits file that was edited: its values are used, a value out of range is refused and said, the stop box obeys the file
    edited = os.path.join(tmp, "test_limits.json")
    json.dump({"limits": {"tj_pass_max_c": 70, "tj_stop_c": 85, "tj_stop_max_c": 90, "nvme_pass_max_c": 400, "board_pass_max_c": None,
                          "vin_pass_max_w": 150, "settle_drift_c": 0.5, "cooldown_band_c": 5, "fan_manual_min_pct": 50, "power_mode_w": 120}}, open(edited, "w"))
    real_path = G.LM.path
    G.LM.path = lambda root=None: edited
    os.remove(T.settings_path())
    app = G.ThorMonitor(simulate=True)
    assert app.trip_c == 70.0 and app.var_stop_c.get() == "85" and app.limits.stop_max_c() == 90.0
    app.var_stop_c.set("113"); assert app.stop_c() == 90.0                          # never above the file's highest allowed
    assert app.tbl_limits.rows["tj_pass_max_c"][1] == "70 \u00b0C  (changed)" and app.tbl_limits.rows["vin_pass_max_w"][1] == "150 W  (changed)"
    assert app.tbl_limits.rows["nvme_pass_max_c"][1] == "not judged"
    assert "nvme_pass_max_c = 400 is outside" in app.lbl_limit_problems.opts["text"], app.lbl_limit_problems.opts
    assert any("limits file: nvme_pass_max_c" in l for l in app.log_lines) and any(edited in l for l in app.log_lines), app.log_lines
    app._tick(); assert any("Pass limit 70" in t for t in app.chart.texts()) or "Start baseline" in app.chart.texts()[0]
    assert app.var_fan.get() == "100"; app.var_fan.set("40"); assert app._fan_set() is False and "50 to 100" in app.lbl_fan_set.opts["text"]
    open(edited, "w").write("{ not json")                                           # a broken file: the built-in limits, and it is said
    app = G.ThorMonitor(simulate=True)
    assert app.trip_c == 80.0 and "not valid JSON" in app.lbl_limit_problems.opts["text"]
    G.LM.path = real_path
    # 0.1.29: a safe test copy (the file SAFE_TEST_COPY in the tool's folder) never reaches the real Thor: the tool runs simulated
    made = []
    real_cls, real_safe = G.ThorMonitor, G.safe_test_copy
    G.ThorMonitor = lambda **k: made.append((k, real_cls(**k))) or made[-1][1]
    G.safe_test_copy = lambda root=None: True
    G.main(["--host", "apptronik@10.42.0.55"])
    kw, safe_app = made[-1]
    assert kw["simulate"] is True and kw["host"] is None and safe_app.simulate and isinstance(safe_app._ensure_link(), G.SimLink)
    assert any("SAFE TEST COPY" in c[1][0] for c in safe_app.called("title") if c[1]) and any("SAFE TEST COPY" in l for l in safe_app.log_lines)
    G.safe_test_copy = lambda root=None: False
    G.main(["--sim"]); assert made[-1][0]["simulate"] is True and not any("SAFE TEST COPY" in l for l in made[-1][1].log_lines)
    G.ThorMonitor, G.safe_test_copy = real_cls, real_safe
    # 0.1.45: the load of the ARM and the GPU stress (Settings, two sliders, 10 to 100 %), and the 10 s average power above the plot
    app = G.ThorMonitor(simulate=True)
    app._tick(); app._toggle_record()
    app.link._run_stats = False
    time.sleep(0.25)
    while not app.link.q.empty():
        m = app.link.q.get()
        if m[0] == "info":
            app._on_info(m[1])
    app.link._run_stats = True; app.recording = True
    pump(app, 30)
    assert app.duty("arm") == 100 and app.duty("gpu") == 100 and app.duty("mem") == 100
    assert set(app.scl_duty) == {"arm", "gpu"} and all(sc.opts["from_"] == 10 and sc.opts["to"] == 100 for sc in app.scl_duty.values())
    assert "CPU 100 %,  GPU 100 %" in app.lbl_duty.opts["text"] and "100 ms" in app.lbl_duty.opts["text"]
    head = app.power_headline()
    assert head.startswith("Average input power, last 10 s: ") and head.endswith(" W") and head in app.chart.texts(), (head, app.chart.texts()[:6])
    want = sum(s["vin_w"] for s in app.rec.samples[-10:]) / 10.0
    assert abs(app.rec.running_mean("vin_w", 10) - want) < 1e-9 and ("%.1f W" % want) in head
    assert "(10 s average %.1f W)" % want in app.lbl_values.opts["text"] and "avg %.1f W" % want in app.lbl_info.opts["text"]
    app.var_duty["arm"].set(50); app._duty_changed("arm")                   # the slider moved
    app.var_duty["gpu"].set(30); app._duty_changed("gpu")
    assert app.settings["cpu_duty_pct"] == 50 and app.settings["gpu_duty_pct"] == 30 and "CPU 50 %,  GPU 30 %" in app.lbl_duty.opts["text"]
    asked = []
    real_start = app.link.start_load
    app.link.start_load = lambda kind, seconds, duty=100: (asked.append((kind, duty)), real_start(kind, seconds, duty))[1]
    app.var_min["all"].set("2"); app._start_test("all"); pump(app, 60)
    assert sorted(asked) == [("arm", 50), ("gpu", 30), ("mem", 100)], asked       # the memory load always runs the whole time
    assert app.run["duty"] == {"arm": 50, "gpu": 30}
    assert any("load below 100 %: CPU 50 %, GPU 30 %" in l and "100 ms period" in l for l in app.log_lines), app.log_lines[-6:]
    assert any("started (2 min, CPU 50 %, GPU 30 %)" in (s.get("event") or "") for s in app.rec.samples)
    last = app.rec.last()
    assert 30 < last["cpu_load_pct"] < 75 and 25 <= last["gpu_load_pct"] <= 31, (last["cpu_load_pct"], last["gpu_load_pct"])    # (the memory load keeps 4 cores busy)
    assert app.power_headline().endswith("W   CPU load 50 %   GPU load 30 %")
    app._stop_test(); pump(app, 5); app._hide_result()
    app.var_duty["arm"].set(100); app._duty_changed("arm"); app.var_duty["gpu"].set(100); app._duty_changed("gpu")
    asked.clear(); app.var_min["arm"].set("1"); app._start_test("arm"); pump(app, 20)
    assert asked == [("arm", 100)] and app.rec.last()["cpu_load_pct"] > 90 and "load" not in app.power_headline()
    assert not any("started (1 min," in (s.get("event") or "") for s in app.rec.samples)
    app._stop_test(); pump(app, 5); app._hide_result()
    app.var_duty["arm"].set(40); app._show_page("settings"); app._show_page("monitor")       # the page saves the sliders when it closes
    assert json.load(open(T.settings_path()))["cpu_duty_pct"] == 40
    app2 = G.ThorMonitor(simulate=True)
    assert app2.duty("arm") == 40 and app2.duty("gpu") == 100                # read back at the next start
    T.save_settings(dict(T.load_settings(), cpu_duty_pct=7, gpu_duty_pct="x"))
    app3 = G.ThorMonitor(simulate=True)
    assert app3.duty("arm") == 10 and app3.duty("gpu") == 100                # out of range or unreadable: the nearest that is allowed
    T.save_settings(dict(T.load_settings(), cpu_duty_pct=100, gpu_duty_pct=100))
    print("gui stand-in run: all checks passed (%d files in %s)" % (len(left), G.DATA_DIR))


if __name__ == "__main__":
    main()
