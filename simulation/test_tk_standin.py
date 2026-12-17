"""A stand-in for Tk, after AxonDrive's simulation/test_gui_stubs.py: widgets that accept any call and remember it, so the window's
code runs with no display. It finds wrong names, wrong arguments and broken logic; it does not check how anything looks.
install() replaces tkinter for the whole process, so use it in a process of its own (test_gui_stub_run.py does).
The file holds no tests of its own; its name starts with test_ so it is kept with the checks in simulation/."""
import sys
import types


class Var:
    def __init__(self, master=None, value=None, name=None):
        self._v = "" if value is None else value

    def get(self):
        return self._v

    def set(self, v):
        self._v = v


class W:
    _count = 0

    def __init__(self, master=None, *a, **k):
        W._count += 1
        self.master, self.opts, self.calls, self.binds, self.kids = master, dict(k), [], {}, []
        if isinstance(master, W):
            master.kids.append(self)

    def configure(self, *a, **k):
        self.opts.update(k)
    config = configure

    def cget(self, key):
        return self.opts.get(key, "")

    def __setitem__(self, key, value):
        self.opts[key] = value

    def __getitem__(self, key):
        return self.opts.get(key, "")

    def bind(self, seq, fn=None, add=None):
        self.binds[seq] = fn

    def after(self, ms, fn=None, *a):
        self.calls.append(("after", ms))
        return "after#"

    def winfo_width(self): return self.opts.get("_w", 1400)
    def winfo_height(self): return self.opts.get("_h", 600)
    def winfo_screenwidth(self): return 1920
    def winfo_screenheight(self): return 1080
    def winfo_exists(self): return True
    def winfo_children(self): return list(self.kids)

    def destroy(self):
        if isinstance(self.master, W) and self in self.master.kids:
            self.master.kids.remove(self)
        for k in list(self.kids):
            k.destroy()

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        def rec(*a, **k):
            self.calls.append((name, a, k))
        return rec

    def called(self, name):
        return [c for c in self.calls if c[0] == name]


class Root(W):
    """The window class the application derives from: it must not invent attributes, or a missing one would go unseen."""
    METHODS = {"title", "geometry", "minsize", "protocol", "iconphoto", "option_add", "mainloop", "withdraw", "bind", "pack", "after", "destroy",
               "clipboard_clear", "clipboard_append"}

    def __getattr__(self, name):
        if name.startswith("__") or not (name in self.METHODS or name.startswith("winfo_")):
            raise AttributeError(name)
        return W.__getattr__(self, name)


class Canvas(W):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.items = []

    def delete(self, what):
        self.items = []

    def _add(self, kind, a, k):
        self.items.append((kind, a, k))
        return len(self.items)

    def create_line(self, *a, **k): return self._add("line", a, k)
    def create_text(self, *a, **k): return self._add("text", a, k)
    def create_rectangle(self, *a, **k): return self._add("rect", a, k)
    def create_oval(self, *a, **k): return self._add("oval", a, k)

    def create_window(self, *a, **k): return self._add("window", a, k)

    def bbox(self, item):
        if item == "all":
            return (0, 0, 280, 20 * len(self.items))
        kind, a, k = self.items[item - 1]
        return (a[0], a[1] - 6, a[0] + 6 * len(str(k.get("text", ""))), a[1] + 6)

    def texts(self):
        return [k.get("text", "") for kind, a, k in self.items if kind == "text"]


class Text(W):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.buf = ""

    def insert(self, index, s, *tags):
        self.buf += s

    def delete(self, a, b=None):
        self.buf = ""

    def image_create(self, index, image=None):
        self.buf += "[picture]"

    def yview(self, *a): return (0.0, 1.0)


class Tree(W):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.rows = {}

    def get_children(self, item=""):
        return list(self.rows)

    def delete(self, *iids):
        for i in iids:
            self.rows.pop(i, None)

    def insert(self, parent, index, values=(), iid=None, text="", **k):
        iid = iid or "I%03d" % (len(self.rows) + 1)
        self.rows[iid] = tuple(values) if values else text
        return iid

    def selection(self):
        return getattr(self, "_sel", ())

    def selection_set(self, iid):
        self._sel = (iid,)

    def heading(self, cid, text=None, **k):
        self.__dict__.setdefault("heads", {})[cid] = text


class Scrollbar(W):
    def set(self, lo, hi):
        self.range = (float(lo), float(hi))


class Style:
    def __init__(self, root=None): pass
    def theme_use(self, *a): pass
    def configure(self, *a, **k): pass
    def map(self, *a, **k): pass


class TclError(Exception):
    pass


class PhotoImage:
    def __init__(self, *a, file=None, **k):
        import os
        if file is not None and not os.path.exists(file):
            raise TclError('couldn\'t open "%s"' % file)
        self.file = file

    def width(self):
        return 512

    def height(self):
        return 512

    def subsample(self, x, y=None):
        return self


def install(open_file=None):
    """Replace tkinter (and PIL.ImageTk). open_file: what the file dialog answers."""
    tk = types.ModuleType("tkinter")
    for name, cls in (("Tk", Root), ("Frame", W), ("Label", W), ("Checkbutton", W), ("Scale", W), ("Canvas", Canvas), ("Text", Text), ("PanedWindow", W), ("Toplevel", W),
                      ("StringVar", Var), ("BooleanVar", Var), ("DoubleVar", Var), ("IntVar", Var), ("PhotoImage", PhotoImage), ("TclError", TclError)):
        setattr(tk, name, cls)
    ttk = types.ModuleType("tkinter.ttk")
    for name in ("Frame", "Label", "Button", "Entry", "Checkbutton", "Radiobutton", "Combobox", "Spinbox", "Separator", "LabelFrame", "Notebook", "Progressbar"):
        setattr(ttk, name, W)
    ttk.Treeview, ttk.Scrollbar, ttk.Style = Tree, Scrollbar, Style
    fd = types.ModuleType("tkinter.filedialog")
    fd.askopenfilename = lambda **k: (open_file() if callable(open_file) else open_file) or ""
    tk.ttk, tk.filedialog = ttk, fd
    sys.modules.update({"tkinter": tk, "tkinter.ttk": ttk, "tkinter.filedialog": fd})
    try:
        from PIL import ImageTk
        ImageTk.PhotoImage = lambda im, **k: types.SimpleNamespace(size=im.size)
    except ImportError:
        pass
    return tk
