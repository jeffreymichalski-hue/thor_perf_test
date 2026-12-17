"""The help pane of the Thor Stress Test Monitor: the contents and a search box on the left, the topic on the right.

It is a pane of the main window, not a window of its own: Help swaps it in where the chart is, so no window is opened while a
recording or a test runs (the rule AxonDrive follows on AL-0427), and the toolbar with Stop test stays in reach.
"""
import os
import tkinter as tk
from tkinter import ttk

from . import helpsys
from . import mdparse
from . import theme as T

try:
    from PIL import Image, ImageTk
except ImportError:
    Image = ImageTk = None


class HelpPane(ttk.Frame):
    def __init__(self, parent, close_cmd=None):
        super().__init__(parent)
        self.help = helpsys.Help()
        self.current = None
        self._images = []                       # the pictures shown, kept alive
        self._build(close_cmd)
        self._fill_tree()
        if self.help.topics:
            self.show(self.help.topics[0].id)

    def _build(self, close_cmd):
        split = tk.PanedWindow(self, orient="horizontal", sashwidth=8, sashrelief="raised", bd=0)
        split.pack(fill="both", expand=True)
        left = ttk.Frame(split, width=300)
        split.add(left, minsize=220, width=300, stretch="never")
        srow = ttk.Frame(left)
        srow.pack(fill="x", padx=4, pady=(2, 4))
        ttk.Label(srow, text="Search").pack(side="left")
        self.var_q = tk.StringVar()
        ent = ttk.Entry(srow, textvariable=self.var_q)
        ent.pack(side="left", padx=4, fill="x", expand=True)
        ent.bind("<Return>", lambda e: self._search())
        ent.bind("<KeyRelease>", lambda e: self._search())
        ent.bind("<Escape>", lambda e: (self.var_q.set(""), self._search()))
        self.lbl_hits = ttk.Label(left, text="", foreground=T.MUTED, font=("TkDefaultFont", 8))
        self.lbl_hits.pack(anchor="w", padx=4)
        self.tree = ttk.Treeview(left, show="tree", selectmode="browse")
        sb = ttk.Scrollbar(left, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True, padx=(4, 0))
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._on_select())
        right = ttk.Frame(split)
        split.add(right, minsize=400, stretch="always")
        head = ttk.Frame(right)
        head.pack(fill="x")
        self.lbl_where = ttk.Label(head, text="", foreground=T.MUTED)
        self.lbl_where.pack(side="left", padx=6)
        if close_cmd is not None:
            ttk.Button(head, text="Close help", width=11, command=close_cmd).pack(side="right")
        self.text = tk.Text(right, wrap="word", state="disabled", bd=0, highlightthickness=1, padx=14, pady=10, cursor="arrow")
        tsb = ttk.Scrollbar(right, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=tsb.set)
        tsb.pack(side="right", fill="y")
        self.text.pack(side="left", fill="both", expand=True)
        t = self.text
        base, mono = "TkDefaultFont", "TkFixedFont"
        t.tag_configure("h1", font=(base, 17, "bold"), spacing1=4, spacing3=8, foreground=T.TEXT)
        t.tag_configure("h2", font=(base, 14, "bold"), spacing1=12, spacing3=6, foreground=T.ACCENT)
        t.tag_configure("h3", font=(base, 11, "bold"), spacing1=10, spacing3=4, foreground=T.ACCENT)
        t.tag_configure("p", font=(base, 10), spacing3=6)
        t.tag_configure("b", font=(base, 10, "bold"))
        t.tag_configure("i", font=(base, 10, "italic"))
        t.tag_configure("code", font=(mono, 9), background=T.FIELD)
        t.tag_configure("codeblock", font=(mono, 9), background=T.FIELD, lmargin1=14, lmargin2=14, rmargin=10, spacing1=1, spacing3=1, wrap="char")
        t.tag_configure("quote", font=(base, 10, "italic"), lmargin1=24, lmargin2=24, foreground=T.MUTED, spacing3=6)
        t.tag_configure("row", font=(base, 10), lmargin1=14, lmargin2=40, spacing3=3)
        t.tag_configure("muted", foreground=T.MUTED, font=(base, 8))
        for d in range(4):
            t.tag_configure("li%d" % d, font=(base, 10), lmargin1=16 + 24 * d, lmargin2=34 + 24 * d, spacing3=2)

    # ------------------------------------------------------------------ the contents
    def _fill_tree(self, hits=None):
        for iid in self.tree.get_children(""):
            self.tree.delete(iid)
        if hits is not None:
            for t, score in hits:
                book = self.help.get(t.parent) if t.parent else None
                self.tree.insert("", "end", iid=t.id, text=("%s  (%s)" % (t.title, book.title)) if book else t.title)
            return
        for t in self.help.topics:
            self.tree.insert(t.parent or "", "end", iid=t.id, text=t.title, open=True)

    def _search(self):
        q = self.var_q.get().strip()
        if not q:
            self.lbl_hits.configure(text="")
            self._fill_tree()
            return
        hits = self.help.search(q)
        self.lbl_hits.configure(text="%d topic%s with \"%s\"" % (len(hits), "" if len(hits) == 1 else "s", q))
        self._fill_tree(hits)

    def _on_select(self):
        sel = self.tree.selection() or ()
        if sel and sel[0] != self.current:
            self.show(sel[0], select=False)

    # ------------------------------------------------------------------ a topic
    def show(self, tid, select=True):
        topic = self.help.get(tid)
        if topic is None:
            return False
        self.current = tid
        book = self.help.get(topic.parent) if topic.parent else topic
        self.lbl_where.configure(text=book.title if book is topic else "%s  >  %s" % (book.title, topic.title))
        if select:
            try:
                self.tree.selection_set(tid)
                self.tree.see(tid)
            except tk.TclError:
                pass
        t = self.text
        t.configure(state="normal")
        t.delete("1.0", "end")
        self._images = []
        t.insert("end", topic.title + "\n", "h1" if topic.level == 0 else "h2")
        for b in topic.blocks:
            self._block(b, topic)
        if topic.level == 0:                                      # a book's page ends with its chapters
            kids = [k for k in self.help.topics if k.parent == topic.id]
            if kids:
                t.insert("end", "\nChapters\n", "h3")
                for k in kids:
                    t.insert("end", "• %s\n" % k.title, "li0")
        t.configure(state="disabled")
        t.yview_moveto(0.0)
        return True

    def show_title(self, title):
        topic = self.help.find(title)
        return self.show(topic.id) if topic else False

    def _spans(self, spans, base):
        for text, styles in spans:
            tags = [base]
            if "code" in styles:
                tags.append("code")
            elif "b" in styles:
                tags.append("b")
            elif "i" in styles:
                tags.append("i")
            self.text.insert("end", text, tuple(tags))

    def _block(self, b, topic):
        t, kind = self.text, b[0]
        if kind == "h":
            t.insert("end", mdparse.plain(b[2]) + "\n", "h3")
        elif kind == "p":
            self._spans(b[1], "p")
            t.insert("end", "\n", "p")
        elif kind == "li":
            _, ordered, number, depth, spans = b
            tag = "li%d" % min(3, depth)
            t.insert("end", ("%d. " % number) if ordered else "• ", tag)
            self._spans(spans, tag)
            t.insert("end", "\n", tag)
        elif kind == "code":
            t.insert("end", b[1].rstrip("\n") + "\n", "codeblock")
            t.insert("end", "\n", "muted")
        elif kind == "quote":
            self._spans(b[1], "quote")
            t.insert("end", "\n", "quote")
        elif kind == "table":                                     # a row per line: the first cell bold, the others after it
            header, rows = b[1], b[2]
            t.insert("end", "   ".join(mdparse.plain(c) for c in header) + "\n", ("row", "muted"))
            for row in rows:
                for i, cell in enumerate(row):
                    if i == 0:
                        t.insert("end", mdparse.plain(cell), ("row", "b"))
                    else:
                        t.insert("end", "   " if i == 1 else "   |   ", "row")
                        self._spans(cell, "row")
                t.insert("end", "\n", "row")
            t.insert("end", "\n", "muted")
        elif kind == "img":
            self._image(b[1], b[2], topic)
        elif kind == "hr":
            t.insert("end", "─" * 40 + "\n", "muted")

    def _image(self, alt, src, topic):
        path = os.path.normpath(os.path.join(os.path.dirname(topic.source), src))
        shown = False
        if Image is not None and os.path.exists(path):
            try:
                im = Image.open(path)
                room = max(400, min(1100, (self.text.winfo_width() or 900) - 60))
                if im.width > room:
                    im = im.resize((room, max(1, round(im.height * room / float(im.width)))), Image.LANCZOS)
                ph = ImageTk.PhotoImage(im)
                self._images.append(ph)
                self.text.image_create("end", image=ph)
                self.text.insert("end", "\n", "p")
                shown = True
            except Exception:
                shown = False
        if alt or not shown:
            self.text.insert("end", (alt or os.path.basename(src)) + ("" if shown else "  (picture not shown: %s)" % os.path.basename(src)) + "\n", "muted")
