"""The chart of the Thor Stress Test Monitor: temperature, power and load against time, one band each on a common time axis, drawn on
a Tk Canvas in AxonDrive's plot colors. The stretches under test are shaded, the pass limit of tj and the power mode are dashed lines,
the peak is marked, and the mouse reads the values at a time off every line.
"""
import bisect
import math
import tkinter as tk

from . import tegra as TG
from . import theme as T

P = T.PALETTE
COLORS = {"tj_c": P[7], "cpu_c": P[0], "gpu_c": P[2], "soc012_c": P[1], "soc345_c": P[3],
          "vin_w": T.TEXT, "cpu_rail_w": P[0], "gpu_rail_w": P[2], "cpu_load_pct": P[0], "gpu_load_pct": P[2],
          "nvme_c": P[4], "board_c": P[6], "board2_c": P[5], "fan_pct": P[5], "fan_rpm": P[5]}
EXTRA = (P[4], P[5], P[6])                       # thermal zones beyond the usual five
WEIGHTS = {"Temperature": 3.0, "Power": 2.0, "Load": 1.3, "Fan": 1.1}
LEFT, RIGHT, BOTTOM = 46, 10, 18
X_STEPS = (5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200, 14400)


def color_of(name, extra_index=0):
    return COLORS.get(name) or EXTRA[extra_index % len(EXTRA)]


def nice_ticks(lo, hi, n=5):
    """About n round values covering lo..hi."""
    span = max(hi - lo, 1e-9)
    raw = span / max(1, n)
    mag = 10 ** math.floor(math.log10(raw))
    step = next(m * mag for m in (1, 2, 5, 10) if m * mag >= raw)
    first = math.ceil(lo / step - 1e-9) * step
    out, v = [], first
    while v <= hi + 1e-9:
        out.append(round(v, 6))
        v += step
    return out


def fmt_t(t, span):
    t = int(round(t))
    sign = "-" if t < 0 else ""
    t = abs(t)
    if span >= 3600:
        return "%s%d:%02d:%02d" % (sign, t // 3600, t % 3600 // 60, t % 60)
    return "%s%d:%02d" % (sign, t // 60, t % 60)


def decimate(ts, vs, max_points):
    """Thin a long series for drawing, keeping each chunk's lowest and highest value so a short spike still shows."""
    n = len(ts)
    if n <= max_points:
        return list(zip(ts, vs))
    k = int(math.ceil(n / (max_points / 2.0)))
    out = []
    for i in range(0, n, k):
        ct, cv = ts[i:i + k], vs[i:i + k]
        lo = min(range(len(cv)), key=cv.__getitem__)
        hi = max(range(len(cv)), key=cv.__getitem__)
        for j in sorted({lo, hi}):
            out.append((ct[j], cv[j]))
    return out


class ThermalChart(tk.Canvas):
    def __init__(self, parent, width=900, height=520):
        super().__init__(parent, width=width, height=height, bg=T.PLOT_BG, highlightthickness=1, highlightbackground=T.EDGE)
        self.cursor_x = None
        self.on_change = None                    # called when the mouse moves, so the window redraws
        self.bind("<Motion>", self._motion)
        self.bind("<Leave>", self._leave)

    def _motion(self, e):
        self.cursor_x = e.x
        if self.on_change:
            self.on_change()

    def _leave(self, e):
        self.cursor_x = None
        if self.on_change:
            self.on_change()

    def cursor_time(self, rec, t0, t1):
        """The time (s) of the sample under the mouse for the view t0 to t1, or None: what draw() returns, known before drawing."""
        w = self.winfo_width() or int(self["width"])
        x0, x1 = LEFT, max(LEFT + 50, w - RIGHT)
        if self.cursor_x is None or not x0 <= self.cursor_x <= x1 or not rec.samples:
            return None
        t = t0 + (self.cursor_x - x0) / float(x1 - x0) * max(t1 - t0, 1e-6)
        ts = [s["t_s"] for s in rec.samples if t0 - 1e-9 <= s["t_s"] <= t1 + 1e-9]
        return min(ts, key=lambda v: abs(v - t)) if ts else None

    def draw(self, rec, shown, t0, t1, trip_c=80.0, budget_w=120.0, note="", empty_text="", unit="C", limit_lines=None, headline=""):
        """Draw the record's samples between the times t0 and t1 (s). shown: the signals ticked. note: a line at the top right
        (PAUSED, the file shown). unit: "C" or "F", how temperatures are shown (the record holds deg C). limit_lines: further
        limits to draw, {group: [(value as the record holds it, label)]} (a test's plot shows every limit that is set).
        Returns the time under the mouse, or None."""
        self.delete("all")
        w = self.winfo_width() or int(self["width"])
        h = self.winfo_height() or int(self["height"])
        S = rec.samples
        if not S:
            self.create_text(w / 2, h / 2, text=empty_text or "no data", fill=T.PLOT_TEXT, font=("TkDefaultFont", 11))
            return None
        span = max(t1 - t0, 1e-6)
        x0, x1 = LEFT, max(LEFT + 50, w - RIGHT)
        tx = lambda t: x0 + (t - t0) / span * (x1 - x0)
        T_all = [s["t_s"] for s in S]
        a = max(0, bisect.bisect_left(T_all, t0) - 1)
        b = min(len(S), bisect.bisect_right(T_all, t1) + 1)
        vis = S[a:b]
        ts = T_all[a:b]
        groups = [g for g, _ in TG.GROUPS if any(TG.group_of(n) == g for n in shown)]
        if not groups:
            self.create_text(w / 2, h / 2, text="tick signals or a group in the list to plot them", fill=T.PLOT_TEXT)
            return None
        # the time under the mouse and the sample nearest to it
        cur_t, cur_s = None, None
        if self.cursor_x is not None and x0 <= self.cursor_x <= x1 and vis:
            cur_t = t0 + (self.cursor_x - x0) / float(x1 - x0) * span
            i = min(len(ts) - 1, max(0, bisect.bisect_left(ts, cur_t)))
            if i > 0 and abs(ts[i - 1] - cur_t) < abs(ts[i] - cur_t):
                i -= 1
            cur_s = vis[i]
        total = sum(WEIGHTS[g] for g in groups)
        plot_h = h - BOTTOM
        head_h = 18.0 if headline else 0.0                         # a line of its own at the top of the plot for the headline
        y = head_h
        extra = {n: k for k, n in enumerate(n for n in rec.temps() if n not in COLORS)}
        periods = [(test, S[i]["t_s"], S[j]["t_s"]) for test, i, j in rec.periods()]
        for gi, g in enumerate(groups):
            bh = (plot_h - head_h) * WEIGHTS[g] / total
            top, bot = y + 20, y + bh - 6                          # the legend line sits above the plot area of the band
            gunit = TG.UNITS[unit] if g == "Temperature" else dict(TG.GROUPS)[g]
            cv = (lambda v: TG.to_unit(v, unit)) if g == "Temperature" else (lambda v: v)     # the record's value as shown
            trip = TG.to_unit(trip_c, unit)
            names = [n for n in shown if TG.group_of(n) == g]
            vals = [cv(s[n]) for n in names for s in vis if TG.ok(s.get(n))]
            if g == "Temperature":
                lo = math.floor((min(vals) if vals else TG.to_unit(30.0, unit)) - TG.delta_unit(3, unit))
                hi = max(trip, max(vals) if vals else trip) + TG.delta_unit(5, unit)
            elif g == "Power":
                m = max(vals) if vals else 20.0
                lo, hi = 0.0, (max(m, budget_w) * 1.12 if m >= 0.6 * budget_w else max(10.0, m * 1.15))
            elif g == "Fan":
                lo, hi = 0.0, max(1000.0, (max(vals) if vals else 1000.0) * 1.15)
            else:
                lo, hi = 0.0, 105.0
            ty = lambda v: bot - (min(hi, max(lo, v)) - lo) / (hi - lo) * (bot - top)
            for test, pa, pb in periods:                           # the stretches under test
                if pb < t0 or pa > t1:
                    continue
                xa, xb = max(x0, tx(pa)), min(x1, tx(pb))
                self.create_rectangle(xa, top, max(xa + 1, xb), bot, fill=T.PLOT_GRID, outline="")
                if gi == 0:
                    self.create_text(xa + 4, bot - 3, anchor="sw", text=TG.test_name(test), fill=T.PLOT_TEXT, font=("TkDefaultFont", 8))
            for v in nice_ticks(lo, hi, 5 if g in ("Temperature", "Power") else 2):
                yy = ty(v)
                self.create_line(x0, yy, x1, yy, fill=T.PLOT_GRID2)
                self.create_text(x0 - 4, yy, anchor="e", text="%g" % v, fill=T.PLOT_TEXT, font=("TkDefaultFont", 8))
            self.create_text(4, top - 12, anchor="w", text="%s (%s)" % (g, gunit), fill=T.PLOT_TEXT, font=("TkDefaultFont", 8, "bold"))
            if g == "Temperature":
                self.create_line(x0, ty(trip), x1, ty(trip), fill=T.WARN, dash=(5, 4))
                self.create_text(x1 - 4, ty(trip) - 2, anchor="se", text="Pass limit %g %s" % (round(trip, 1), gunit), fill=T.WARN, font=("TkDefaultFont", 8))
            for v, text in (limit_lines or {}).get(g, ()):         # the other limits that are set: the drive, the board, the power
                v = cv(v)
                if lo <= v <= hi:
                    self.create_line(x0, ty(v), x1, ty(v), fill=T.BAD, dash=(2, 4))
                    self.create_text(x0 + 6, ty(v) - 2, anchor="sw", text="%s %g %s" % (text, round(v, 1), gunit), fill=T.BAD, font=("TkDefaultFont", 8))
            if g == "Power" and hi >= budget_w:
                self.create_line(x0, ty(budget_w), x1, ty(budget_w), fill=T.PLOT_TEXT, dash=(5, 4))
                self.create_text(x1 - 4, ty(budget_w) - 2, anchor="se", text="Power mode %g W" % budget_w, fill=T.PLOT_TEXT, font=("TkDefaultFont", 8))
            lx = x0 + 96
            for n in names:
                col = color_of(n, extra.get(n, 0))
                pts = [(t, cv(s[n])) for t, s in zip(ts, vis) if TG.ok(s.get(n))]
                if len(pts) >= 2:
                    pts = decimate([p[0] for p in pts], [p[1] for p in pts], 2 * int(x1 - x0))
                    coords = []
                    for t, v in pts:
                        coords.extend((tx(t), ty(v)))
                    self.create_line(*coords, fill=col, width=3 if n == "tj_c" else 2 if n == "vin_w" else 1)
                ref = cur_s if cur_s is not None else (vis[-1] if vis else None)
                v = ref.get(n) if ref else None
                v = cv(v) if TG.ok(v) else v
                item = self.create_text(lx, top - 12, anchor="w", fill=col, font=("TkDefaultFont", 8),
                                        text="%s %s" % (TG.label(n), (("%.0f" if n == "fan_rpm" else "%.1f") % v) if TG.ok(v) else "-"))
                try:
                    lx = self.bbox(item)[2] + 14
                except (TypeError, IndexError, tk.TclError):
                    lx += 110
                if n == "tj_c" and len(pts) >= 2:                  # the peak in view
                    pt, pv = max(pts, key=lambda p: p[1])
                    self.create_oval(tx(pt) - 3, ty(pv) - 3, tx(pt) + 3, ty(pv) + 3, fill=T.TEXT, outline="")
                    self.create_text(min(x1 - 40, max(x0 + 40, tx(pt))), ty(pv) - 9, text="Peak %.1f %s" % (pv, gunit), fill=T.TEXT, font=("TkDefaultFont", 8))
            self.create_line(x0, bot, x1, bot, fill=T.PLOT_GRID2)
            y += bh
        step = next((s for s in X_STEPS if span / s <= 10), X_STEPS[-1])  # the time axis
        t = math.ceil(t0 / step) * step
        while t <= t1 + 1e-9:
            xg = tx(t)
            self.create_line(xg, plot_h - 6, xg, plot_h, fill=T.PLOT_TEXT)
            self.create_text(xg, plot_h + 2, anchor="n", text=fmt_t(t, max(span, t1)), fill=T.PLOT_TEXT, font=("TkDefaultFont", 8))
            t += step
        self.create_text(4, plot_h + 2, anchor="nw", text="h:mm:ss" if max(span, t1) >= 3600 else "m:ss", fill=T.PLOT_TEXT, font=("TkDefaultFont", 7))
        if headline:                                              # at the top of the plot: the average power (0.1.45)
            self.create_text(4, 2, anchor="nw", text=headline, fill=T.TEXT, font=("TkDefaultFont", 10, "bold"))
        if note:
            self.create_text(w - 8, 4, anchor="ne", text=note, fill=T.BAD, font=("TkDefaultFont", 9, "bold"))
        if cur_s is not None:
            xc = tx(cur_s["t_s"])
            self.create_line(xc, 0, xc, plot_h, fill=T.MUTED, dash=(2, 3))
            self.create_text(min(x1 - 30, xc + 4), plot_h - 8, anchor="w", text=fmt_t(cur_s["t_s"], max(span, t1)), fill=T.TEXT, font=("TkDefaultFont", 8, "bold"))
            return cur_s["t_s"]
        return None
