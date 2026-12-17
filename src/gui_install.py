"""The installer's window: the checklist of install_steps.py with large marks, its questions, and the INSTALL SUCCEEDED /
INSTALL FAILED panel at the end, in the look of the tool itself.

It runs on the computer's own Python before the tool's venv exists, so it uses Tk only (no Pillow). As in the tool, nothing is a
window of its own: the questions and the result are drawn inside the one window (a new toplevel can hang Tk on some PCs), and
update_idletasks is never called. The steps run in a thread of their own and talk to the window through a queue.
"""
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import ttk

from . import __version__
from . import install_steps as IS
from . import theme as T

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TICK_MS = 150
RESULT_COLORS = {True: "#6FC58B", False: "#E85555"}      # as the tool's PASS and FAIL panels
MARK_COLORS = {"pass": "#1E8A3C", "fail": "#C22020", "warn": "#C46A10", "run": None, "pending": None, "skip": None, "planned": None}
GUIDE_PDF = os.path.join("documentation", "Thor_Stress_Test_Monitor_User_Guide.pdf")
GUIDE_MD = os.path.join("documentation", "Thor_Stress_Test_Monitor_User_Guide.md")


class InstallWindow(tk.Tk):
    def __init__(self, root_dir=ROOT, runner=None, ask=None, threaded=True, mode=None, thor_ip=None, thor_user=None, check_only=False, scope="all"):
        super().__init__()
        T.apply(self)
        T.button_styles(self)
        self.root_dir = root_dir
        self.runner = runner or IS.Runner()
        self.ask_override, self.threaded = ask, threaded
        self.scope = scope if scope in IS.SCOPES else "all"         # "thor": the Thor setup (only the Thor's steps), started by the tool itself
        self.words = IS.WORDS[self.scope]
        self.title("Thor Stress Test Monitor %s - %s" % (__version__, "Thor Setup" if self.scope == "thor" else "Installation"))
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry("%dx%d+%d+%d" % (max(980, min(1180, sw - 120)), max(700, min(940, sh - 100)), 80, 40))
        self.minsize(960, 680)
        self.q = queue.Queue()
        self.inst = None
        self.worker = None
        self.rows = {}                           # step key -> (mark label, title label, detail label)
        self.selected = None
        self.result_panel = None
        self.question = None                     # (event, holder) while a question waits for its answer
        self.closing = False
        saved = IS.load_settings(IS.Ctx(root_dir))
        old_ip = saved.get("thor_ip") if saved.get("thor_ip") not in (None, "", "local") else IS.DEFAULT_IP
        self.var_mode = tk.StringVar(value=mode or ("local" if saved.get("thor_ip") == "local" else IS.guess_mode()))
        self.var_ip = tk.StringVar(value=thor_ip or old_ip)
        self.var_user = tk.StringVar(value=thor_user or saved.get("thor_user") or IS.DEFAULT_USER)
        self.safe_copy = IS.safe_test_copy(root_dir)             # a safe test copy only ever checks (a test may be running on the Thor)
        self.var_check = tk.BooleanVar(value=bool(check_only) or self.safe_copy)
        self._build()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.bind("<Escape>", lambda e: self._hide_result(), add="+")
        self.after(TICK_MS, self._tick)

    # ------------------------------------------------------------------ the window
    def _build(self):
        head = tk.Frame(self, bg=T.TITLE_BG)
        head.pack(side="top", fill="x")
        self.logo = None
        try:                                                      # Tk reads a PNG itself; shown at a third of its size
            self.logo = tk.PhotoImage(file=os.path.join(self.root_dir, "images", "thor_monitor_logo.png"))
            if self.logo.width() > 120:
                self.logo = self.logo.subsample(max(1, self.logo.width() // 72))
            tk.Label(head, image=self.logo, bg=T.TITLE_BG, bd=0).pack(side="left", padx=(14, 10), pady=8)
        except Exception:
            self.logo = None
        tk.Label(head, text="Thor Stress Test Monitor", bg=T.TITLE_BG, fg=T.ACCENT, font=("TkDefaultFont", 20)).pack(side="left", pady=8)
        tk.Label(head, text="%s   v%s" % ("Thor Setup" if self.scope == "thor" else "Installation", __version__), bg=T.TITLE_BG, fg=T.MUTED, font=("TkDefaultFont", 11)).pack(side="left", padx=16, pady=(14, 8))
        self.page = ttk.Frame(self, padding=(16, 10))
        self.page.pack(side="top", fill="both", expand=True)
        self._build_setup()
        self._build_list()
        self._show("setup")

    def _build_setup(self):
        f = ttk.Frame(self.page)
        self.setup_pane = f
        ttk.Label(f, text="Set up a Thor for testing" if self.scope == "thor" else "How will you work with the Thor?",
                  font=("TkDefaultFont", 14, "bold")).pack(anchor="w", pady=(8, 10))
        if self.scope == "thor":
            ttk.Label(f, justify="left", text=(
                "This prepares one Thor for the tool: the network link and ssh, the checks of its Jetson Linux and tegrastats, stress-ng,\n"
                "the CUDA compiler and gpu-burn, and the fan helper. Run it for every new Thor; this computer's own installation is not touched.\n"
                "A Thor that is already set up is only checked.")).pack(anchor="w", pady=(0, 10))
        self.rb_remote = ttk.Radiobutton(f, variable=self.var_mode, value="remote", command=self._mode_changed,
                                         text="From this computer, over the network (ssh). The tool is installed here and reaches the Thor through a cable or the network.")
        if self.scope != "thor":                                   # (the Thor setup works the way the tool is installed here)
            self.rb_remote.pack(anchor="w", pady=3)
        self.rb_local = ttk.Radiobutton(f, variable=self.var_mode, value="local", command=self._mode_changed,
                                        text="On the Thor itself. The tool is installed on the Thor and you work at its own screen and keyboard.")
        if self.scope != "thor" and IS.this_system() == "linux":      # (a Mac or a Windows PC is never the Thor itself)
            self.rb_local.pack(anchor="w", pady=3)
        box = ttk.Frame(f)
        box.pack(anchor="w", pady=(16, 4))
        ttk.Label(box, text="Thor IP address").grid(row=0, column=0, sticky="w", padx=(0, 8), pady=3)
        self.ent_ip = ttk.Entry(box, textvariable=self.var_ip, width=20)
        self.ent_ip.grid(row=0, column=1, sticky="w", pady=3)
        ttk.Label(box, text="Account on the Thor (ssh user)").grid(row=1, column=0, sticky="w", padx=(0, 8), pady=3)
        self.ent_user = ttk.Entry(box, textvariable=self.var_user, width=20)
        self.ent_user.grid(row=1, column=1, sticky="w", pady=3)
        self.lbl_addr = ttk.Label(f, foreground=T.MUTED, justify="left", text="")
        self.lbl_addr.pack(anchor="w", pady=(2, 12))
        self.chk_check = ttk.Checkbutton(f, variable=self.var_check, text="Check only: report the state of every step and change nothing")
        self.chk_check.pack(anchor="w", pady=(0, 14))
        if self.safe_copy:
            self.chk_check.state(["disabled"])
            ttk.Label(f, foreground=T.WARN, font=("TkDefaultFont", 10, "bold"), justify="left", text=(
                "SAFE TEST COPY: the file %s is in this folder. The installer only checks here and changes nothing,\n"
                "and the Monitor started from this folder only runs against the simulated Thor. Delete that file to install for real."
                % IS.SAFE_MARK)).pack(anchor="w", pady=(0, 14))
        ttk.Label(f, justify="left", foreground=T.MUTED, text=(
            "The installer checks each step first and only does what is missing, so it can be run again at any time.\n"
            "It asks before it changes a network address, installs a package or needs a password; nothing is changed without your yes.\n"
            "A step that needs a password (sudo, or the Thor's account) is answered in a terminal window, never in this window.")).pack(anchor="w", pady=(0, 16))
        self.btn_start = ttk.Button(f, text="Set up this Thor" if self.scope == "thor" else "Start the installation", style="Green.TButton", width=24, command=self.start)
        self.btn_start.pack(anchor="w")
        self.lbl_setup = ttk.Label(f, text="", foreground=T.BAD)
        self.lbl_setup.pack(anchor="w", pady=(8, 0))
        self._mode_changed()

    def _mode_changed(self):
        local = self.var_mode.get() == "local"
        for e in (self.ent_ip, self.ent_user):
            e.state(["disabled"] if local else ["!disabled"])
        self.lbl_addr.configure(text=("Not needed on the Thor itself: the tool runs its commands here, without ssh." if local else
                                      "The address the Thor has, or shall have. If the Thor does not answer there, the installer helps to set the addresses.\n"
                                      "A new Thor: NVIDIA's getting-started guide is at " + IS.NVIDIA_QUICK_START))

    def _build_list(self):
        f = ttk.Frame(self.page)
        self.list_pane = f
        top = ttk.Frame(f)
        top.pack(side="top", fill="x")
        self.lbl_head = ttk.Label(top, text="Thor setup steps" if self.scope == "thor" else "Installation steps", font=("TkDefaultFont", 14, "bold"))
        self.lbl_head.pack(side="left")
        self.lbl_state = ttk.Label(top, text="", foreground=T.MUTED)
        self.lbl_state.pack(side="left", padx=16)
        bot = ttk.Frame(f)
        bot.pack(side="bottom", fill="x", pady=(8, 0))
        self.btn_again = ttk.Button(bot, text="Run again", style="Green.TButton", width=14, command=self.start)
        self.btn_again.pack(side="left")
        self.btn_back = ttk.Button(bot, text="Back", width=10, command=lambda: self._show("setup"))
        self.btn_back.pack(side="left", padx=8)
        self.btn_result = ttk.Button(bot, text="Show the result", width=16, command=self._show_result)
        self.btn_result.pack(side="left")
        ttk.Button(bot, text="Close", width=10, command=self._on_close).pack(side="right")
        self.lbl_say = ttk.Label(bot, text="", foreground=T.MUTED)
        self.lbl_say.pack(side="left", padx=14)
        # the question a step asks: in the window, above the buttons, only while one waits
        self.ask_pane = tk.Frame(f, bg=T.FIELD, bd=2, relief="ridge")
        self.lbl_ask = tk.Label(self.ask_pane, text="", bg=T.FIELD, fg=T.TEXT, justify="left", anchor="w", font=("TkDefaultFont", 10), wraplength=1040)
        self.lbl_ask.pack(side="top", fill="x", padx=12, pady=(10, 6))
        self.ask_buttons = tk.Frame(self.ask_pane, bg=T.FIELD)
        self.ask_buttons.pack(side="top", fill="x", padx=12, pady=(0, 10))
        # how to resolve the step that is selected (a failed one is selected by itself)
        self.how_pane = ttk.LabelFrame(f, text="How to resolve it", padding=6)
        self.how_pane.pack(side="bottom", fill="x", pady=(8, 0))
        self.txt_how = tk.Text(self.how_pane, height=6, wrap="word", font=("TkFixedFont", 9), bg=T.FIELD, fg=T.TEXT, relief="flat", bd=0)
        self.txt_how.pack(fill="x")
        self._set_how("Click a step to see how it is resolved by hand.")
        # the checklist: it scrolls
        wrap = ttk.Frame(f)
        wrap.pack(side="top", fill="both", expand=True, pady=(8, 0))
        self.canvas = tk.Canvas(wrap, bg=T.BG, highlightthickness=0, bd=0)
        sb = ttk.Scrollbar(wrap, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.rows_frame = ttk.Frame(self.canvas)
        self._rows_win = self.canvas.create_window(0, 0, window=self.rows_frame, anchor="nw")
        self.rows_frame.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self._rows_win, width=e.width))
        for w in (self.canvas, self.rows_frame):
            self._wheel(w)

    def _wheel(self, w):
        w.bind("<Button-4>", lambda e: self.canvas.yview_scroll(-2, "units"), add="+")
        w.bind("<Button-5>", lambda e: self.canvas.yview_scroll(2, "units"), add="+")
        w.bind("<MouseWheel>", lambda e: self.canvas.yview_scroll(-2 if e.delta > 0 else 2, "units"), add="+")

    def _show(self, which):
        self.setup_pane.pack_forget()
        self.list_pane.pack_forget()
        (self.setup_pane if which == "setup" else self.list_pane).pack(fill="both", expand=True)
        self.shown = which

    def _set_how(self, text):
        self.txt_how.configure(state="normal")
        self.txt_how.delete("1.0", "end")
        self.txt_how.insert("1.0", text)
        self.txt_how.configure(state="disabled")

    # ------------------------------------------------------------------ the run
    def running(self):
        return self.worker is not None and self.worker.is_alive()

    def start(self):
        """Start the installation, or run it again: every step is checked afresh and only what is missing is done."""
        if self.running():
            return False
        mode = self.var_mode.get()
        ip, user = self.var_ip.get().strip() or IS.DEFAULT_IP, self.var_user.get().strip() or IS.DEFAULT_USER
        import re
        if mode == "remote" and not (re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.:_-]*", ip) and re.fullmatch(r"[A-Za-z_][A-Za-z0-9._-]*", user)):
            self.lbl_setup.configure(text="\"%s\" / \"%s\" is not an address and an account ssh can use." % (ip, user))
            self._show("setup")
            return False
        self.lbl_setup.configure(text="")
        self._hide_result()
        ctx = IS.Ctx(self.root_dir, mode, ip, user, runner=self.runner, ask=self.ask_override or self._ask_from_thread,
                     say=lambda text: self.q.put(("say", text)), check_only=bool(self.var_check.get()))
        self.inst = IS.Installer(ctx, lambda step, state, detail: self.q.put(("step", step.key, state, detail)), self.scope)
        self._fill_rows()
        self._show("list")
        self.lbl_head.configure(text="%s steps   (%s)" % ("Thor setup" if self.scope == "thor" else "Installation", "on the Thor itself" if mode == "local" else "the Thor at " + ctx.target))
        self.lbl_state.configure(text=("SAFE TEST COPY: check only, nothing is changed" if ctx.safe_copy else "check only: nothing is changed")
                                 if ctx.check_only else "running ...", foreground=T.WARN if ctx.safe_copy else T.MUTED)
        self.lbl_say.configure(text="")
        for b in (self.btn_again, self.btn_back, self.btn_result):
            b.state(["disabled"])
        if self.threaded:
            self.worker = threading.Thread(target=self._work, daemon=True)
            self.worker.start()
        else:
            self._work()
            self._drain()
        return True

    def _work(self):
        try:
            ok = self.inst.run()
            log = self.inst.save_log()                             # (a check-only run is logged too: the log is the one file it writes)
        except Exception as e:                                    # the installer's own failure is a failed install, said plainly
            ok, log = False, None
            self.q.put(("say", "the installer failed: %s: %s" % (type(e).__name__, e)))
        self.q.put(("done", ok, log))

    def _ask_from_thread(self, question, options):
        """Called in the steps' thread: put the question in the window and wait there for the answer."""
        ev, holder = threading.Event(), [options[-1][0]]
        self.q.put(("ask", question, options, ev, holder))
        ev.wait()
        return holder[0]

    def _tick(self):
        if self.closing:
            return
        try:
            self._drain()
        except Exception as e:
            print("thor installer: %s: %s" % (type(e).__name__, e), file=sys.stderr)
        self.after(TICK_MS, self._tick)

    def _drain(self):
        while True:
            try:
                msg = self.q.get_nowait()
            except queue.Empty:
                return
            kind = msg[0]
            if kind == "step":
                self._set_row(*msg[1:])
            elif kind == "say":
                self.lbl_say.configure(text=msg[1])
            elif kind == "ask":
                self._show_question(*msg[1:])
            elif kind == "done":
                self._done(msg[1], msg[2])

    # ------------------------------------------------------------------ the checklist
    def _fill_rows(self):
        for w in list(self.rows_frame.winfo_children()):
            w.destroy()
        self.rows = {}
        self.selected = None
        for n, step in enumerate(self.inst.steps, 1):
            row = ttk.Frame(self.rows_frame, padding=(4, 2))
            row.pack(side="top", fill="x")
            mark = tk.Label(row, text=IS.MARKS["pending"], width=2, bg=T.BG, fg=T.MUTED, font=("TkDefaultFont", 20, "bold"))
            mark.pack(side="left", padx=(2, 8))
            text = ttk.Frame(row)
            text.pack(side="left", fill="x", expand=True)
            title = ttk.Label(text, text="%d.  %s" % (n, step.title), font=("TkDefaultFont", 11, "bold"))
            title.pack(side="top", anchor="w")
            detail = ttk.Label(text, text="", foreground=T.MUTED, justify="left", wraplength=980)
            detail.pack(side="top", anchor="w")
            self.rows[step.key] = (mark, title, detail)
            for w in (row, mark, text, title, detail):
                w.bind("<Button-1>", lambda e, k=step.key: self._select(k), add="+")
                self._wheel(w)

    def _set_row(self, key, state, detail):
        if key not in self.rows:
            return
        mark, title, lbl = self.rows[key]
        color = MARK_COLORS.get(state) or (T.ACCENT if state == "run" else T.MUTED)
        mark.configure(text=IS.MARKS.get(state, "?"), fg=color)
        lbl.configure(text=detail, foreground=T.BAD if state == "fail" else (T.WARN if state == "warn" else T.MUTED))
        if state == "run":
            self.lbl_state.configure(text="step %d of %d ..." % (self.inst.number(self.inst.by_key(key)), len(self.inst.steps)))
        if state == "fail" and self.selected is None:             # the first step that fails shows how to resolve it by itself
            self._select(key)

    def _select(self, key):
        step = self.inst.by_key(key) if self.inst else None
        if step is None:
            return
        self.selected = key
        state, detail = self.inst.state.get(key, ("pending", ""))
        head = "%d. %s   [%s]\n" % (self.inst.number(step), step.title, {"pass": "done", "fail": "FAILED", "warn": "done, with a remark", "skip": "waiting",
                                                                         "planned": "planned", "run": "running", "pending": "not run yet"}[state])
        how = self.inst.how(step) if step.how else "Nothing to do by hand for this step."
        tail = ("\n\nHelp and support: " + IS.SUPPORT) if state in ("fail", "warn") else ""
        self._set_how(head + (detail + "\n\n" if detail else "\n") + how + tail)

    # ------------------------------------------------------------------ a step's question
    def _show_question(self, question, options, ev, holder):
        self.question = (ev, holder)
        self.lbl_ask.configure(text=question)
        for w in list(self.ask_buttons.winfo_children()):
            w.destroy()
        if options and options[0][0] == IS.ENTRY:                 # a line of text (the Thor's address), not a choice
            self.var_entry = tk.StringVar(value=options[0][1] or "")
            self.ent_answer = ttk.Entry(self.ask_buttons, textvariable=self.var_entry, width=34, font=("TkFixedFont", 11))
            self.ent_answer.pack(side="top", anchor="w", pady=(2, 6))
            ttk.Button(self.ask_buttons, text="Use this address", style="Green.TButton",
                       command=lambda: self._answer(self.var_entry.get().strip() or IS.ENTRY)).pack(side="left", pady=2)
            ttk.Button(self.ask_buttons, text="Cancel", command=lambda: self._answer(IS.ENTRY)).pack(side="left", padx=8, pady=2)
            options = []
        for key, label in options:
            style = "Green.TButton" if key not in ("no",) and (key, label) == options[0] else "TButton"
            ttk.Button(self.ask_buttons, text=label, style=style, command=lambda k=key: self._answer(k)).pack(side="top", anchor="w", pady=2)
        self.ask_pane.pack(side="bottom", fill="x", pady=(8, 0), before=self.how_pane)
        self.lbl_state.configure(text="waiting for your answer", foreground=T.WARN)

    def _answer(self, key):
        if self.question is None:
            return
        ev, holder = self.question
        self.question = None
        holder[0] = key
        self.ask_pane.pack_forget()
        self.lbl_state.configure(text="running ...", foreground=T.MUTED)
        ev.set()

    # ------------------------------------------------------------------ the end
    def _done(self, ok, log):
        self.last_ok, self.last_log = ok, log
        for b in (self.btn_again, self.btn_back, self.btn_result):
            b.state(["!disabled"])
        self.lbl_state.configure(text="%s: %s" % (self.inst.verdict(), self.inst.summary()), foreground=T.OK if ok else T.BAD)
        self.lbl_say.configure(text=("checklist saved in %s" % log) if log else "")
        self._show_result()

    def _hide_result(self):
        if self.result_panel is not None:
            try:
                self.result_panel.destroy()
            except Exception:
                pass
            self.result_panel = None

    def _show_result(self, view="result"):
        """INSTALL SUCCEEDED / INSTALL FAILED over the window, as the tool's PASS / FAIL panel: the verdict in large letters on its
        color, the complete checklist with its marks, what to do about a failed step, and README / Documentation / Online Help /
        Close. view: "result", "readme" or "help"."""
        if self.inst is None or self.running():
            return
        self._hide_result()
        ok = self.inst.succeeded()
        bg = RESULT_COLORS[ok]
        try:
            pw, ph = min(1140, max(900, int(self.winfo_width()) - 24)), min(900, max(640, int(self.winfo_height()) - 24))
        except Exception:
            pw, ph = 1100, 800
        w = tk.Frame(self, bg=bg, bd=2, relief="ridge")
        w.place(relx=0.5, rely=0.5, anchor="center", width=pw, height=ph)
        w.lift()
        self.result_panel, self.result_view = w, view
        f = tk.Frame(w, bg=bg)
        f.pack(fill="both", expand=True)
        tk.Label(f, text=self.inst.verdict(), bg=bg, fg="white", font=("Verdana", 40 if self.scope != "thor" else 34, "bold")).grid(row=0, column=0, pady=(10, 0))
        tk.Label(f, text="Thor Stress Test Monitor %s      %s" % (__version__, self.inst.summary()), bg=bg, fg="#14181c",
                 font=("Verdana", 11)).grid(row=1, column=0, pady=(0, 6))
        body = tk.Frame(f, bg="white", relief="ridge", bd=2)
        body.grid(row=2, column=0, padx=30, pady=4, sticky="nsew")
        if view == "result":
            self.result_rows = []
            half = (len(self.inst.steps) + 1) // 2
            for n, step in enumerate(self.inst.steps):
                state, detail = self.inst.state[step.key]
                col, row = (0 if n < half else 2), (n if n < half else n - half)
                tk.Label(body, text=IS.MARKS.get(state, "?"), bg="white", fg=MARK_COLORS.get(state) or "#6b7780",
                         font=("TkDefaultFont", 15, "bold"), width=2).grid(row=row, column=col, sticky="w", padx=(10, 2))
                tk.Label(body, text="%d. %s" % (n + 1, step.title), bg="white", fg="#14181c", anchor="w", justify="left",
                         font=("Verdana", 9, "bold" if state == "fail" else "normal")).grid(row=row, column=col + 1, sticky="w", padx=(0, 14))
                self.result_rows.append((IS.MARKS.get(state, "?"), step.title, state))
            body.columnconfigure(1, weight=1)
            body.columnconfigure(3, weight=1)
            todo = [s for s in self.inst.steps if self.inst.state[s.key][0] in ("fail", "warn")]
            if todo or self.inst.notes:
                txt = tk.Text(f, height=9, wrap="word", font=("TkFixedFont", 9), bg="white", fg="#14181c", relief="ridge", bd=2)
                txt.grid(row=3, column=0, padx=30, pady=(4, 2), sticky="ew")
                lines = []
                for s in todo:
                    state, detail = self.inst.state[s.key]
                    lines.append("%s %d. %s%s\n   %s\n   %s" % (IS.MARKS[state], self.inst.number(s), s.title, "" if state == "fail" else "   (a remark; the install stands)",
                                                               detail.replace("\n", "\n   "), self.inst.how(s).replace("\n", "\n   ")))
                if todo:
                    lines.append("Help and support: " + IS.SUPPORT)
                lines += self.inst.notes                              # the other versions installed, and what was done with them
                txt.insert("1.0", "\n\n".join(lines))
                txt.configure(state="disabled")
                self.result_text = txt
        elif view == "readme":
            self._text_into(body, self._read("README.md"))
        else:
            from .gui_help import HelpPane
            self.help_pane = HelpPane(body, close_cmd=lambda: self._show_result("result"))
            self.help_pane.pack(fill="both", expand=True)
        br = tk.Frame(f, bg=bg)
        br.grid(row=4, column=0, pady=8, sticky="ew")
        if view != "result":
            ttk.Button(br, text="Result", width=10, command=lambda: self._show_result("result")).pack(side="left", padx=(30, 6))
        b = ttk.Button(br, text="README (Release Notes)", width=24, command=lambda: self._show_result("readme"))
        b.pack(side="left", padx=(30 if view == "result" else 6, 6))
        if view == "readme":
            b.state(["disabled"])
        ttk.Button(br, text="Documentation", width=16, command=self._open_guide).pack(side="left", padx=6)
        b = ttk.Button(br, text="Online Help", width=14, command=lambda: self._show_result("help"))
        b.pack(side="left", padx=6)
        if view == "help":
            b.state(["disabled"])
        if (ok or self.inst.ctx.safe_copy) and self.scope != "thor":      # (in a safe test copy it starts against the simulated Thor;
            ttk.Button(br, text="Start the Monitor", style="Green.TButton", width=18, command=self._start_tool).pack(side="left", padx=6)
        if not ok:
            ttk.Button(br, text="Back to the checklist", width=20, command=self._hide_result).pack(side="left", padx=6)
        ttk.Button(br, text="Close", width=10, command=self._on_close).pack(side="right", padx=30)
        self.lbl_result_note = tk.Label(f, bg=bg, fg="#14181c", font=("Verdana", 8), text=(
            ("the checklist was saved in %s" % self.last_log) if getattr(self, "last_log", None) else
            ("SAFE TEST COPY: check only, nothing was changed; the Monitor here runs the simulated Thor" if self.inst.ctx.safe_copy else
             ("check only: nothing was changed" if self.inst.ctx.check_only else ""))))
        if getattr(self, "last_log", None) and self.inst.ctx.check_only:
            self.lbl_result_note.configure(text=("SAFE TEST COPY: check only, nothing was changed.   " if self.inst.ctx.safe_copy
                                                 else "check only: nothing was changed.   ") + "The checklist was saved in %s" % self.last_log)
        self.lbl_result_note.grid(row=5, column=0, pady=(0, 6))
        f.columnconfigure(0, weight=1)
        f.rowconfigure(2, weight=1)

    def _text_into(self, parent, text):
        txt = tk.Text(parent, wrap="word", font=("TkFixedFont", 10), bg="white", fg="#14181c", relief="flat", bd=0)
        sb = ttk.Scrollbar(parent, orient="vertical", command=txt.yview)
        txt.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        txt.pack(side="left", fill="both", expand=True)
        txt.insert("1.0", text)
        txt.configure(state="disabled")
        self.result_text = txt

    def _read(self, name):
        try:
            with open(os.path.join(self.root_dir, name), encoding="utf-8") as f:
                return f.read()
        except OSError as e:
            return "%s could not be read: %s" % (name, e)

    def _open_guide(self):
        """Documentation: the user guide's PDF in the desktop's own viewer; where nothing opens it, its text in the panel."""
        pdf = os.path.join(self.root_dir, GUIDE_PDF)
        if os.path.exists(pdf) and self.runner.open(pdf):
            self.lbl_result_note.configure(text="opened %s" % pdf)
            return True
        self._show_result("readme")
        for w in list(self.result_text.master.winfo_children()):
            w.destroy()
        self._text_into(self.result_text.master, self._read(GUIDE_MD))
        return False

    def _start_tool(self):
        """Start the Monitor from its venv, as the desktop icon does, and close the installer."""
        ctx = self.inst.ctx
        try:
            py = ctx.venv_python if os.path.exists(ctx.venv_python) else sys.executable
            extra = {"start_new_session": True}
            if ctx.system == "windows":                           # the windowed Python, cut loose from the installer's console window
                pyw = ctx.path("venv", "Scripts", "pythonw.exe")
                py = pyw if os.path.exists(pyw) else py
                extra = {"creationflags": getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)}
            subprocess.Popen([py, ctx.path("run_thor_monitor.py")] + (["--sim"] if ctx.safe_copy else []), cwd=ctx.root, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **extra)
        except OSError as e:
            self.lbl_result_note.configure(text="the tool could not be started: %s" % e)
            return False
        self._on_close()
        return True

    def _on_close(self):
        if self.question is not None:                             # a step waits for an answer: it gets the "no"
            self._answer(self.question[1][0])
        self.closing = True
        try:
            self.destroy()
        except Exception:
            pass


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="Install the Thor Stress Test Monitor: a checklist of steps, each checked first and done only when missing.")
    ap.add_argument("--no-gui", action="store_true", help="the checklist in the terminal, with no window")
    ap.add_argument("--check", action="store_true", help="report the state of every step and change nothing")
    ap.add_argument("--mode", choices=("remote", "local"), default=None, help="remote: reach the Thor over the network; local: install on the Thor itself")
    ap.add_argument("--thor", default=None, metavar="ADDRESS", help="the Thor's IP address, or user@address")
    ap.add_argument("--thor-setup", action="store_true", help="set up one Thor only (a new Thor on a computer that is already installed)")
    ap.add_argument("--pc-only", action="store_true", help="install on this computer only; the Thor is set up later, from the tool")
    args = ap.parse_args(argv)
    scope = "thor" if args.thor_setup else ("pc" if args.pc_only else "all")
    user, ip = None, args.thor
    if ip and "@" in ip:
        user, _, ip = ip.partition("@")
    no_display = sys.platform.startswith("linux") and not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
    if args.no_gui or no_display:                                  # (macOS and Windows always have a desktop to open the window on)
        return IS.console_main(ROOT, args.mode, ip, user, args.check, scope=scope)
    InstallWindow(ROOT, mode=args.mode, thor_ip=ip, thor_user=user, check_only=args.check, scope=scope).mainloop()
    return 0
