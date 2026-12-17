"""Run the installer's window with no display, against a stand-in for Tk (test_tk_standin.py) and a stand-in for the PC, the
network and the Thor (test_install_world.py): the first page, a whole installation, a step's question answered in the window,
the INSTALL SUCCEEDED and INSTALL FAILED panels and their buttons.

The run replaces tkinter, so it needs a process of its own: test_install.py starts this file as a script;
by hand, python3 simulation/test_install_gui_run.py"""
import os
import sys
import tempfile
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))


def main():
    os.environ["THOR_MONITOR_THEME"] = "dark"
    import test_tk_standin as tk_standin
    tk_standin.install()
    from src import gui_install as GI               # noqa: E402
    from src import install_steps as IS             # noqa: E402
    from src import theme as T                      # noqa: E402
    from test_install_world import World, answers, make_root

    def texts(w):
        return [w.opts.get("text", "")] + [t for k in w.kids for t in texts(k)]

    def button(w, text):
        if w.opts.get("text") == text and w.opts.get("command") is not None:
            return w
        for k in w.kids:
            r = button(k, text)
            if r is not None:
                return r

    tmp = tempfile.mkdtemp(prefix="thor_install_")
    root, home = make_root(tmp, {"README.md": "# Thor Stress Test Monitor\nRelease notes here.\n",
                                 "documentation/Thor_Stress_Test_Monitor_User_Guide.md": "# User Guide\nText of the guide.\n",
                                 "documentation/Thor_Stress_Test_Monitor_User_Guide.pdf": "pdf"})
    real_ctx = IS.Ctx
    IS.Ctx = lambda *a, **k: real_ctx(*a, **dict(k, home=home, python="/usr/bin/python3"))      # the icon and the ssh key go to the stand-in home

    # ---- the first page: the mode is asked before anything else; the Thor's address is only for the network mode
    w = World(authorized=False, gpu_burn=False)
    app = GI.InstallWindow(root, runner=w, ask=answers(w, {"gpu-burn is not built": "no"}), threaded=False)       # CUDA and gpu-burn: "Not now"
    assert app.shown == "setup" and app.var_mode.get() == "remote" and app.var_ip.get() == "10.42.0.55" and app.var_user.get() == "apptronik"
    said = texts(app.setup_pane)
    assert "How will you work with the Thor?" in said and "Start the installation" in said
    assert any(t.startswith("From this computer, over the network (ssh)") for t in said) and any(t.startswith("On the Thor itself") for t in said)
    assert IS.NVIDIA_QUICK_START in app.lbl_addr.opts["text"] and app.ent_ip.called("state")[-1][1] == (["!disabled"],)
    app.var_mode.set("local"); app.rb_local.opts["command"]()
    assert app.ent_ip.called("state")[-1][1] == (["disabled"],) and "without ssh" in app.lbl_addr.opts["text"]
    app.var_mode.set("remote"); app.rb_remote.opts["command"]()
    app.var_ip.set("10.42.0.55; reboot")                                    # not an address: refused on the first page, nothing is run
    assert app.start() is False and "is not an address" in app.lbl_setup.opts["text"] and app.inst is None and w.calls == []
    app.var_ip.set("10.42.0.55")

    # ---- a whole installation: every step gets its mark; the one question-less remark (gpu-burn) is orange; the end is green
    assert app.btn_start.opts["command"]() is True
    inst = app.inst
    assert app.shown == "list" and inst.succeeded() and len(app.rows) == 21 and "the Thor at apptronik@10.42.0.55" in app.lbl_head.opts["text"]
    mark, title, detail = app.rows["ssh_login"]
    assert mark.opts["text"] == "✔" and mark.opts["fg"] == GI.MARK_COLORS["pass"] and mark.opts["font"][1] == 20          # large, green
    assert title.opts["text"] == "9.  ssh logs in to the Thor without a password" and "logs in with this computer's key" in detail.opts["text"]
    mark, title, detail = app.rows["gpu_burn"]
    assert mark.opts["text"] == "⚠" and mark.opts["fg"] == GI.MARK_COLORS["warn"] and detail.opts["foreground"] == T.WARN
    assert app.rows["updates"][0].opts["text"] == "…" and "later version" in app.rows["updates"][2].opts["text"]
    assert [c[1] for c in w.calls if c[0] == "interactive"] == ["ssh-copy-id -o StrictHostKeyChecking=accept-new apptronik@10.42.0.55"]
    assert app.lbl_state.opts["text"].startswith("INSTALL SUCCEEDED: 19 of 19 steps done, 1 with a remark") and app.lbl_state.opts["foreground"] == T.OK
    assert "checklist saved in " in app.lbl_say.opts["text"] and os.path.exists(app.last_log)
    # the panel: INSTALL SUCCEEDED on the PASS color, the complete checklist, what to do about the remark, the four buttons
    p = app.result_panel
    assert p is not None and p.opts["bg"] == GI.RESULT_COLORS[True] == "#6FC58B" and p.called("place") and app.result_view == "result"
    said = texts(p)
    assert "INSTALL SUCCEEDED" in said and len(app.result_rows) == 21 and app.result_rows[8] == ("✔", "ssh logs in to the Thor without a password", "pass")
    for b in ("README (Release Notes)", "Documentation", "Online Help", "Close", "Start the Monitor"):
        assert button(p, b) is not None, b
    assert button(p, "Back to the checklist") is None
    assert "CUDA and gpu-burn are on the Thor" in app.result_text.buf and "a remark; the install stands" in app.result_text.buf and "make COMPUTE=110" in app.result_text.buf
    assert "Help and support: Jeff Michalski" in app.result_text.buf
    button(p, "README (Release Notes)").opts["command"]()                    # the release notes, in the panel
    assert app.result_view == "readme" and "Release notes here." in app.result_text.buf and button(app.result_panel, "Result") is not None
    button(app.result_panel, "Documentation").opts["command"]()             # the guide's PDF, in the desktop's own viewer
    assert w.opened == [os.path.join(root, "documentation", "Thor_Stress_Test_Monitor_User_Guide.pdf")] and "opened " in app.lbl_result_note.opts["text"]
    w.open = lambda target: False                                           # ... and its text in the panel where nothing opens a PDF
    assert app._open_guide() is False and "Text of the guide." in app.result_text.buf
    button(app.result_panel, "Online Help").opts["command"]()               # the tool's help, in the panel
    assert app.result_view == "help" and app.help_pane is not None
    button(app.result_panel, "Result").opts["command"]()
    assert app.result_view == "result" and "INSTALL SUCCEEDED" in texts(app.result_panel)
    app.binds = getattr(app, "binds", {})
    app._hide_result(); assert app.result_panel is None
    # a step that is clicked shows how it is resolved by hand
    app.rows["gpu_burn"][1].binds["<Button-1>"](None)
    assert app.selected == "gpu_burn" and "13. CUDA and gpu-burn are on the Thor (GPU and Full stress)   [done, with a remark]" in app.txt_how.buf
    assert "make COMPUTE=110" in app.txt_how.buf and "Help and support" in app.txt_how.buf
    app.btn_result.opts["command"](); assert app.result_panel is not None; app._hide_result()

    # ---- run again: everything is in place now, nothing is asked or done a second time
    n = len([c for c in w.calls if c[0] == "interactive"])
    assert app.btn_again.opts["command"]() is True and app.inst.succeeded() and len([c for c in w.calls if c[0] == "interactive"]) == n
    app._hide_result()

    # ---- a failed installation: red X, the reason and how to resolve it; INSTALL FAILED on the FAIL color; no "Start the Monitor"
    w2 = World(thor_on=False, venv=False)
    app2 = GI.InstallWindow(root, runner=w2, ask=answers(w2, default="no"), threaded=False)
    assert app2.start() is True and not app2.inst.succeeded()
    mark, title, detail = app2.rows["thor_net"]
    assert mark.opts["text"] == "✘" and mark.opts["fg"] == GI.MARK_COLORS["fail"] and detail.opts["foreground"] == T.BAD
    assert app2.rows["ssh_login"][0].opts["text"] == "–" and "waits for step 7" in app2.rows["ssh_login"][2].opts["text"]
    assert app2.selected == "thor_net" and "[FAILED]" in app2.txt_how.buf and IS.NVIDIA_QUICK_START in app2.txt_how.buf      # the first failure shows itself
    p = app2.result_panel
    assert p.opts["bg"] == GI.RESULT_COLORS[False] == "#E85555" and "INSTALL FAILED" in texts(p) and app2.lbl_state.opts["foreground"] == T.BAD
    assert button(p, "Start the Monitor") is None and button(p, "Back to the checklist") is not None and button(p, "Close") is not None
    assert "✘ 7. The Thor answers on the network" in app2.result_text.buf and "Is the Thor powered" in app2.result_text.buf
    assert "✘ 15. The tool's own Python environment (venv)" not in app2.result_text.buf       # (the venv is made without asking: it passed)
    button(p, "Back to the checklist").opts["command"](); assert app2.result_panel is None and app2.shown == "list"

    # ---- check only: nothing is changed, and the panel says so
    w3 = World(authorized=False)
    app3 = GI.InstallWindow(root, runner=w3, ask=answers(w3), threaded=False, check_only=True)
    app3.start()
    assert not app3.inst.succeeded() and w3.asked == [] and "check only: nothing was changed" in app3.lbl_result_note.opts["text"]
    assert not [c for c in w3.calls if c[0] == "interactive"]

    # ---- a step's question is asked in the window (not in a window of its own) and the step waits for the answer
    w4 = World(authorized=False)
    app4 = GI.InstallWindow(root, runner=w4, threaded=False)
    got = []
    t = threading.Thread(target=lambda: got.append(app4._ask_from_thread("Copy this computer's ssh key to the Thor?", [("yes", "Yes, do it"), ("no", "No")])))
    t.start()
    for _ in range(200):
        app4._drain()
        if app4.question is not None:
            break
        threading.Event().wait(0.01)
    assert app4.question is not None and app4.lbl_ask.opts["text"] == "Copy this computer's ssh key to the Thor?" and app4.ask_pane.called("pack")
    assert [k.opts["text"] for k in app4.ask_buttons.kids] == ["Yes, do it", "No"] and "waiting for your answer" in app4.lbl_state.opts["text"]
    assert not t.is_alive() is False                                        # the step is waiting
    app4.ask_buttons.kids[0].opts["command"]()
    t.join(5)
    assert got == ["yes"] and app4.question is None and app4.ask_pane.called("pack_forget")
    t = threading.Thread(target=lambda: got.append(app4._ask_from_thread("Change the address?", [("yes", "Yes"), ("no", "No")])))
    t.start()
    for _ in range(200):
        app4._drain()
        if app4.question is not None:
            break
        threading.Event().wait(0.01)
    app4._on_close()                                                        # closing the window answers a waiting question with its "no"
    t.join(5)
    assert got == ["yes", "no"] and app4.closing

    # ---- a safe test copy (the file SAFE_TEST_COPY in the folder): check only whatever is ticked, and the Monitor only simulated
    open(os.path.join(root, IS.SAFE_MARK), "w").close()
    w6 = World(authorized=False)
    app6 = GI.InstallWindow(root, runner=w6, ask=answers(w6), threaded=False)
    assert app6.safe_copy and app6.var_check.get() is True and app6.chk_check.called("state")[-1][1] == (["disabled"],)
    assert any("SAFE TEST COPY: the file SAFE_TEST_COPY is in this folder" in t for t in texts(app6.setup_pane))
    app6.var_check.set(False)                                               # even unticked: the folder decides
    assert app6.start() and app6.inst.ctx.check_only and w6.asked == [] and not [c for c in w6.calls if c[0] == "interactive"]
    assert "SAFE TEST COPY" in app6.lbl_result_note.opts["text"] and not app6.inst.succeeded()
    p = app6.result_panel
    assert button(p, "Start the Monitor") is not None and button(p, "Back to the checklist") is not None
    started = []
    real_popen = GI.subprocess.Popen
    GI.subprocess.Popen = lambda argv, **k: started.append(argv)
    button(p, "Start the Monitor").opts["command"]()
    GI.subprocess.Popen = real_popen
    assert len(started) == 1 and started[0][-2:] == [os.path.join(root, "run_thor_monitor.py"), "--sim"] and app6.closing
    os.remove(os.path.join(root, IS.SAFE_MARK))

    # ---- on the Thor itself
    w5 = World()
    app5 = GI.InstallWindow(root, runner=w5, ask=answers(w5), threaded=False, mode="local")
    assert app5.start() and app5.inst.succeeded() and len(app5.rows) == 17 and "on the Thor itself" in app5.lbl_head.opts["text"]
    assert "nic" not in app5.rows and "ssh_login" not in app5.rows

    # ---- the Thor setup (0.1.30), as the tool starts it for a Thor that is not set up: only the Thor's steps, no question about
    #      how the tool is installed, its own words on the panel, and no "Start the Monitor" (the tool is already running)
    w7 = World(stress_ng=False, gpu_burn=False, cuda=False, fan_helper=0)
    app7 = GI.InstallWindow(root, runner=w7, ask=answers(w7), threaded=False, mode="remote", thor_ip="10.42.0.55", thor_user="apptronik", scope="thor")
    said = texts(app7.setup_pane)
    assert app7.scope == "thor" and "Set up a Thor for testing" in said and "Set up this Thor" in said and "How will you work with the Thor?" not in said
    assert not app7.rb_local.called("pack") and not app7.rb_remote.called("pack") and app7.var_ip.get() == "10.42.0.55"
    assert app7.btn_start.opts["command"]() is True and app7.inst.succeeded() and "Thor setup steps" in app7.lbl_head.opts["text"]
    assert list(app7.rows) == ["nic", "thor_net", "ssh_client", "ssh_login", "thor_os", "tegrastats", "stress_ng", "gpu_burn", "fan_helper", "settings"]
    assert app7.rows["gpu_burn"][0].opts["text"] == "✔" and app7.lbl_state.opts["text"].startswith("THOR SETUP SUCCEEDED: 10 of 10 steps done")
    assert [c[1] for c in w7.calls if c[0] == "interactive"] == ["ssh -t apptronik@10.42.0.55 'bash /tmp/thor_%s_setup.sh'" % n for n in ("stress", "gpu", "fan")]
    p = app7.result_panel
    assert p.opts["bg"] == GI.RESULT_COLORS[True] and "THOR SETUP SUCCEEDED" in texts(p) and button(p, "Start the Monitor") is None
    assert button(p, "Close") is not None and button(p, "Online Help") is not None and os.path.basename(app7.last_log).startswith("thor_setup_")
    w8 = World(thor_on=False)                                               # no Thor on the cable: THOR SETUP FAILED, and how to resolve it
    app8 = GI.InstallWindow(root, runner=w8, ask=answers(w8, default="no"), threaded=False, mode="remote", thor_ip="10.42.0.55", thor_user="apptronik", scope="thor")
    assert app8.start() is True and not app8.inst.succeeded() and "THOR SETUP FAILED" in texts(app8.result_panel)
    assert app8.result_panel.opts["bg"] == GI.RESULT_COLORS[False] and "Is the Thor powered" in app8.result_text.buf
    # 0.1.39: a question that asks for a line of text (the Thor's address): a field with the address, "Use this address" and "Cancel"
    ev, holder = threading.Event(), [None]
    app7._show_question("Enter the Thor's Ethernet address", [(IS.ENTRY, "10.42.0.55")], ev, holder)
    assert app7.var_entry.get() == "10.42.0.55" and button(app7.ask_buttons, "Cancel") is not None
    app7.var_entry.set("  192.168.1.77 ")
    button(app7.ask_buttons, "Use this address").opts["command"]()
    assert ev.is_set() and holder[0] == "192.168.1.77" and app7.question is None
    ev2, holder2 = threading.Event(), [None]
    app7._show_question("Enter the Thor's Ethernet address", [(IS.ENTRY, "10.42.0.55")], ev2, holder2)
    button(app7.ask_buttons, "Cancel").opts["command"]()
    assert holder2[0] == IS.ENTRY and IS.Ctx(root, runner=World(), ask=lambda q, o: holder2[0]).enter("x") == ""
    print("installer window stand-in run: all checks passed")


if __name__ == "__main__":
    main()
