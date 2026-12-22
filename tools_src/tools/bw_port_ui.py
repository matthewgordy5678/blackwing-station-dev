"""Parts of the porting windows, on top of bw_ui.py: every one of them says the same three things the same way - what goes in, where it goes,
what came out.

    Slot(parent, "Body model", var, hint="...", pick=("file", "folder"), types=[("Models", "*.xmodel_bin")], need=True)
    Route(parent, ["BO3", "WaW"], var_from, ["BO7"], var_to)     two stations with a light blade between them
    Steps(parent, [("in", "1  Pick a file"), ...]).at("in")      where you are
    Out(parent, empty="what will stand here")                    the report: say(text, kind); also takes insert / see / delete like a tk.Text
    Verdict(parent).show("good" | "bad" | "warn" | "run" | "", head, line)
    Page(parent, title, line)                                    a whole page: head, room that scrolls (.f), foot with .verdict and .hero(...), .job(...)
    words(...), field(...)                                       text that wraps; a small label over one field
    Head(parent, title, line).status("BO7 closed", "good")       a page head with a light at its right end
    plain(error)                                                 an error in words for the coloured line
    run(widget, work, done)                                      work(say) in a thread, its lines and its end come back in the window"""
import os
import queue
import threading
import tkinter as tk
import traceback
from tkinter import filedialog, ttk

import bw_ui as U

COL = {"good": U.GOOD, "bad": U.BAD, "warn": U.WARN, "run": U.HOLO, "dim": U.DIM, "": U.FG, "info": U.FG, "head": U.GOLD}


class Slot(tk.Canvas):
    """a place for one file or folder: a light (empty, found, not there), the name large, the folder small, a button; click = type a path"""

    def __init__(self, parent, label, var, hint="", pick=("file",), types=(), need=False, on_change=None, save=None, start=None, bg=U.BG):
        super().__init__(parent, height=66, bg=bg, highlightthickness=0, bd=0)
        self.look, self.label, self.var, self.hint, self.types, self.need = U.look_of(self), label, var, hint, list(types), need
        self.on_change, self.save, self.start, self.hot, self.edit = on_change, save, start, False, None
        self.row = tk.Frame(self, bg=U.CARD)
        words = {"file": "Choose a file ...", "folder": "Choose a folder ...", "save": "Save as ..."}
        for p in pick:
            U.Button(self.row, text=words[p] if len(pick) == 1 else {"file": "File ...", "folder": "Folder ..."}[p], kind="neutral",
                     command=lambda p=p: self.browse(p)).pack(side="left", padx=(6, 0))
        self.clear_b = U.Button(self.row, text="Clear", kind="ghost", command=lambda: self.set(""))
        self.bind("<Configure>", lambda e: self._bw_draw())
        self.bind("<Button-1>", lambda e: self.type_it())
        self.bind("<Enter>", lambda e: self._hot(True))
        self.bind("<Leave>", lambda e: self._hot(False))
        self.tr = var.trace_add("write", lambda *a: self.winfo_exists() and self._bw_draw())

    def destroy(self):
        try:
            self.var.trace_remove("write", self.tr)
        except (tk.TclError, ValueError):
            pass
        super().destroy()

    def _hot(self, on):
        self.hot = on
        self._bw_draw()

    def set(self, path):
        self.var.set(path)
        if self.on_change:
            self.on_change()

    def browse(self, what):
        now = self.var.get().strip()
        d = now if os.path.isdir(now) else os.path.dirname(now) if now else (self.start or "")
        kw = {"parent": self, "title": self.label, "initialdir": d if d and os.path.isdir(d) else None}
        if what == "folder":
            p = filedialog.askdirectory(mustexist=True, **kw)
        elif what == "save":
            p = filedialog.asksaveasfilename(filetypes=self.types or [("All files", "*.*")], defaultextension=self.save or "", **kw)
        else:
            p = filedialog.askopenfilename(filetypes=self.types + [("All files", "*.*")], **kw)
        if p:
            self.set(os.path.normpath(p))

    def type_it(self):
        if self.edit is not None:
            return
        self.edit = e = ttk.Entry(self)
        e.insert(0, self.var.get())
        e.select_range(0, "end")
        self.create_window(44, 40, window=e, anchor="w", width=max(120, self.winfo_width() - self.row.winfo_reqwidth() - 74), tags="edit")
        e.focus_force()

        def end(keep):
            if self.edit is None:
                return
            text, self.edit = e.get().strip().strip('"'), None
            e.destroy()
            self.delete("edit")
            if keep and text != self.var.get():
                self.set(text)
            self._bw_draw()
        e.bind("<Return>", lambda _e: end(True))
        e.bind("<FocusOut>", lambda _e: end(True))
        e.bind("<Escape>", lambda _e: end(False))

    def state(self):
        p = self.var.get().strip()
        if not p:
            return ("warn", "needed") if self.need else ("dim", "")
        if self.save is not None:
            return ("good", "ready") if os.path.isdir(os.path.dirname(p) or ".") else ("bad", "that folder is not there")
        return ("good", "found") if os.path.exists(p) else ("bad", "not there")

    def _bw_draw(self):
        w, h, L = self.winfo_width(), 66, self.look
        if w < 60:
            return
        self.delete("face")
        kind, word = self.state()
        self.create_image(0, 0, anchor="nw", image=L.box(w, h, 14, "#0d1828" if self.hot else U.CARD, U.HOLO if self.hot else U.CARD_LINE), tags="face")
        self.create_image(24, h // 2, image=L.ball(11, COL[kind] if kind != "dim" else U.FAINT), tags="face")
        p = self.var.get().strip()
        self.clear_b.pack_forget()
        if p:
            self.clear_b.pack(side="left", padx=(6, 0))
        self.row.update_idletasks()
        self.create_window(w - 14, h // 2, window=self.row, anchor="e", tags="face")
        room = w - self.row.winfo_reqwidth() - 74
        f, s = L.font(11, semi=True), L.font(9)
        self.create_text(44, 16, anchor="w", text=self.label + ("   " + word if word and not p else ""), fill=U.GOLD_SOFT, font=s, tags="face")
        self.create_text(44, 34, anchor="w", text=U.fit(os.path.basename(p.rstrip("/\\")) or p if p else self.hint or "Nothing chosen", f, room),
                         fill="#ffffff" if p else U.DIM, font=f, tags="face")
        if p:
            self.create_text(44, 52, anchor="w", text=U.fit((word + "   " if kind == "bad" else "") + os.path.dirname(p), s, room),
                             fill=U.BAD if kind == "bad" else U.DIM, font=s, tags="face")
        self.tag_lower("face")
        self.configure(cursor="xterm")


class Route(tk.Canvas):
    """from one game to another; an arrow of light runs from left to right. names = {code: "Black Ops III"} for the large words"""

    def __init__(self, parent, left, var_left, right, var_right, names=None, on_change=None, height=112, bg=U.BG):
        super().__init__(parent, height=height, bg=bg, highlightthickness=0, bd=0)
        self.look, self.names, self.hh, self.on_change = U.look_of(self), names or {}, height, on_change
        self.v = (var_left, var_right)
        self.box = []
        for vals, var in ((left, var_left), (right, var_right)):
            c = ttk.Combobox(self, values=list(vals), textvariable=var, state="readonly", width=22)
            c.bind("<<ComboboxSelected>>", lambda e: self.on_change and self.on_change())
            self.box.append(c)
        self.tr = [v.trace_add("write", lambda *a: self.winfo_exists() and self._bw_draw()) for v in self.v]
        self.bind("<Configure>", lambda e: self._bw_draw())

    def destroy(self):
        for v, t in zip(self.v, self.tr):
            try:
                v.trace_remove("write", t)
            except (tk.TclError, ValueError):
                pass
        super().destroy()

    def _bw_draw(self):
        w, h, L = self.winfo_width(), self.hh, self.look
        if w < 300:
            return
        self.delete("all")
        pw = min(420, (w - 150) // 2)
        for i, x in enumerate((0, w - pw)):
            code = self.v[i].get()
            self.create_image(x, 0, anchor="nw", image=L.box(pw, h, 16, U.CARD, U.GOLD_SOFT if i else U.CARD_LINE))
            self.create_text(x + 20, 20, anchor="w", text=U.spaced("To" if i else "From"), fill=U.GOLD_SOFT if i else U.HOLO, font=L.font(9, semi=True))
            f = L.font(16, semi=True)
            self.create_text(x + 20, 46, anchor="w", text=U.fit(self.names.get(code, code) or "-", f, pw - 40), fill="#ffffff", font=f)
            self.create_window(x + 20, h - 24, anchor="w", window=self.box[i], width=pw - 40)
        mid = w - 2 * pw
        U.saber(self, pw + 20, h // 2, mid - 54)
        self.create_line(w - pw - 34, h // 2 - 9, w - pw - 20, h // 2, w - pw - 34, h // 2 + 9, fill=U.HOLO, width=3, joinstyle="miter")


class Steps(tk.Canvas):
    """the steps of a window next to each other; at(key) = you are here, done(key) = green"""

    def __init__(self, parent, steps, bg=U.BG):
        super().__init__(parent, height=40, bg=bg, highlightthickness=0, bd=0)
        self.look, self.steps, self.now, self.ok = U.look_of(self), list(steps), steps[0][0] if steps else None, set()
        self.bind("<Configure>", lambda e: self._bw_draw())

    def at(self, key):
        self.now = key
        self._bw_draw()

    def done(self, key, yes=True):
        (self.ok.add if yes else self.ok.discard)(key)
        self._bw_draw()

    def _bw_draw(self):
        self.delete("all")
        w, L, x = self.winfo_width(), self.look, 0
        if w < 60 or not self.steps:
            return
        pw = min(300, (w - 8 * (len(self.steps) - 1)) // len(self.steps))
        for k, words in self.steps:
            here, ok = k == self.now, k in self.ok
            self.create_image(x, 2, anchor="nw", image=L.box(pw, 34, 10, U.NAV if here else U.CARD, U.HOLO if here else U.CARD_LINE))
            self.create_image(x + 18, 19, image=L.ball(9, U.GOOD if ok else U.HOLO if here else U.FAINT))
            f = L.font(10, semi=here)
            self.create_text(x + 32, 19, anchor="w", text=U.fit(words, f, pw - 42), fill=U.GOLD if here else U.FG if ok else U.DIM, font=f)
            x += pw + 8


class Verdict(tk.Canvas):
    """one line that says how it ended; empty = takes no room"""

    def __init__(self, parent, bg=U.BG):
        super().__init__(parent, height=1, bg=bg, highlightthickness=0, bd=0)
        self.look, self.said = U.look_of(self), ("", "", "")
        self.bind("<Configure>", lambda e: self._bw_draw())

    def show(self, kind, head="", line=""):
        self.said = (kind, head, line)
        self.configure(height=62 if kind else 1)
        self._bw_draw()

    def _bw_draw(self):
        self.delete("all")
        (kind, head, line), w, L = self.said, self.winfo_width(), self.look
        if not kind or w < 60:
            return
        col = COL.get(kind, U.FG)
        self.create_image(0, 0, anchor="nw", image=L.box(w, 60, 14, U.mix(U.BG, col, .12), col))
        self.create_image(26, 30, image=L.ball(13, col))
        f, s = L.font(13, semi=True), L.font(9)
        self.create_text(48, 21 if line else 30, anchor="w", text=U.fit(head, f, w - 70), fill="#ffffff", font=f)
        if line:
            self.create_text(48, 43, anchor="w", text=U.fit(line, s, w - 70), fill=U.DIM, font=s)


class Out(tk.Frame):
    """the report. Before the first line it says what will stand here instead of being a black hole"""

    def __init__(self, parent, title="Report", empty="Nothing yet.", height=10, mono=True, bg=U.BG):
        super().__init__(parent, bg=bg)
        self.look, self.empty = U.look_of(self), empty
        top = tk.Frame(self, bg=bg)
        top.pack(fill="x")
        tk.Label(top, text=U.spaced(title), bg=bg, fg=U.HOLO, font=self.look.font(10, semi=True)).pack(side="left", pady=(0, 4))
        U.Button(top, text="Copy", kind="ghost", command=self.copy).pack(side="right")
        U.Button(top, text="Clear", kind="ghost", command=self.clear).pack(side="right", padx=4)
        box = tk.Frame(self, bg=U.FIELD, highlightthickness=1, highlightbackground=U.FIELD_LINE)
        box.pack(fill="both", expand=True)
        self.text = tk.Text(box, height=height, bg=U.FIELD, fg=U.FG, bd=0, highlightthickness=0, padx=14, pady=10, wrap="word", insertbackground=U.HOLO,
                            selectbackground=U.SEL, font=("Consolas", 10) if mono else self.look.font(10), state="disabled")
        sb = ttk.Scrollbar(box, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.text.pack(side="left", fill="both", expand=True)
        for k, c in COL.items():
            self.text.tag_configure(k or "plain", foreground=c)
        self.text.tag_configure("empty", foreground=U.DIM, font=self.look.font(10))
        self.clean = False
        self.clear()

    def _write(self, f):
        self.text.configure(state="normal")
        if self.clean:
            self.text.delete("1.0", "end")
            self.clean = False
        f(self.text)
        self.text.configure(state="disabled")

    @staticmethod
    def kind(line):
        """colour of a line that was written without one"""
        s = line.strip().lower()
        if s.startswith(("fail", "error", "bad", "refused", "missing", "traceback", "blocked")):
            return "bad"
        if s.startswith(("pass", "ok", "good", "done", "ready")):
            return "good"
        return "warn" if s.startswith(("warn", "note", "unverified", "partial")) else ""

    def say(self, text, kind=None):
        def f(t):
            for ln in str(text).rstrip("\n").split("\n"):
                t.insert("end", ln + "\n", (self.kind(ln) if kind is None else kind) or "plain")
            t.see("end")
        self._write(f)

    def clear(self):
        self._write(lambda t: (t.delete("1.0", "end"), t.insert("end", self.empty, "empty")))
        self.clean = True

    def copy(self):
        self.clipboard_clear()
        self.clipboard_append("" if self.clean else self.text.get("1.0", "end-1c"))

    # the old windows wrote into a tk.Text: the same calls still work
    def insert(self, where, text, *tags):
        self._write(lambda t: t.insert(where, text, tags or ((self.kind(text) or "plain"),)))

    def delete(self, a, b=None):
        if a in ("1.0", 1.0) and b in ("end", tk.END):
            self.clear()
        else:
            self._write(lambda t: t.delete(a, b))

    def see(self, where):
        self.text.see(where)

    def get(self, a, b=None):
        return "" if self.clean else self.text.get(a, b)


def run(widget, work, done):
    """work(say) runs beside the window; say(line, kind) and done(result, error) are called in the window. One at a time per widget:
    returns False when something still runs"""
    if getattr(widget, "_bw_job", False):
        return False
    widget._bw_job, q = True, queue.Queue()

    def beside():
        try:
            q.put(("end", work(lambda s, k=None: q.put(("say", s, k))), None))
        except BaseException as e:  # noqa: BLE001 - told in the window
            q.put(("end", None, e))

    def look():
        if not widget.winfo_exists():
            return
        while True:
            try:
                m = q.get_nowait()
            except queue.Empty:
                break
            if m[0] == "say":
                out = getattr(widget, "out", None)
                if out is not None:
                    out.say(m[1], m[2])
            else:
                widget._bw_job = False
                done(m[1], m[2])
                return
        widget.after(80, look)
    threading.Thread(target=beside, daemon=True).start()
    widget.after(80, look)
    return True


def words(parent, text="", fg=U.DIM, size=9, semi=False, **kw):
    """text that wraps at the width it gets"""
    t = tk.Label(parent, text=text, bg=parent.cget("bg"), fg=fg, justify="left", anchor="w", font=U.look_of(parent).font(size, semi=semi), **kw)
    t.bind("<Configure>", lambda e: t.configure(wraplength=max(120, e.width - 6)))
    return t


def field(parent, label, make, col, row=0, span=1):
    """a small label over one field, in a grid of equal columns"""
    f = tk.Frame(parent, bg=parent.cget("bg"))
    f.grid(row=row, column=col, columnspan=span, sticky="we", padx=(0 if col == 0 else 12, 0), pady=(0, 6))
    parent.grid_columnconfigure(col, weight=1, uniform="f")
    tk.Label(f, text=label, bg=f.cget("bg"), fg=U.GOLD_SOFT, font=U.look_of(parent).font(9)).pack(anchor="w", pady=(0, 3))
    make(f).pack(fill="x")
    return f


class Page(tk.Frame):
    """head on top, foot (the outcome and the gold button) at the bottom; what is between them (.f) fills the room and scrolls when there is
    too little."""
    jobs = 0                                           # running ones on all pages: they share the light at the bottom
    out = None                                         # the page's report box; the window sets it before the first job
    plain = (OSError, ValueError, RuntimeError)        # errors whose own words are enough; any other one is shown with its traceback
    # a window adds its own: Page.plain += (MyError,)

    def __init__(self, parent, title, sub):
        super().__init__(parent, bg=U.BG)
        U.PageHead(self, title, sub).pack(fill="x")
        self.foot = tk.Frame(self, bg=U.BG)
        self.foot.pack(side="bottom", fill="x", padx=26, pady=(8, 12))
        self.verdict = Verdict(self.foot)
        self.verdict.pack(fill="x", pady=(0, 4))
        self.cv = tk.Canvas(self, bg=U.BG, highlightthickness=0, bd=0, width=10, height=10, yscrollincrement=24)
        self.cv.pack(fill="both", expand=True)
        self.sb = ttk.Scrollbar(self.cv, orient="vertical", command=self.cv.yview)
        self.cv.configure(yscrollcommand=self.sb.set)
        self.f = tk.Frame(self.cv, bg=U.BG)
        self.win = self.cv.create_window(26, 6, window=self.f, anchor="nw")
        self.cv.bind("<Configure>", self.fit)
        self.f.bind("<Configure>", self.fit)
        self.bind_all("<MouseWheel>", self.wheel, add="+")
        self.rolled, self.began = 0, "1.0"             # wheel steps not used yet; the line where the report of the last job begins
        self.busy, self.side, self.known = [], [], set()   # busy = the buttons that rest while a job of this page runs
        for c in ("TCombobox", "TSpinbox"):            # the wheel scrolls the page, it must not change a choice on the way
            self.unbind_class(c, "<MouseWheel>")

    def fit(self, _e=None):
        for k in self.f.winfo_children():              # a part that got smaller is only told to the part itself
            if k not in self.known:
                self.known.add(k)
                k.bind("<Configure>", self.fit, add="+")
        w, h, need = self.cv.winfo_width(), self.cv.winfo_height(), self.f.winfo_reqheight() + 6
        self.cv.itemconfigure(self.win, width=max(100, w - 52), height=max(h, need) - 6)
        self.cv.configure(scrollregion=(0, 0, w, max(h, need)))
        if need > h + 2:
            self.sb.place(relx=1, x=-14, y=0, width=10, relheight=1)
        else:
            self.sb.place_forget()

    def wheel(self, e):
        try:
            w = self.winfo_containing(e.x_root, e.y_root) if self.winfo_ismapped() else None
        except KeyError:                               # the open list of a combobox is not a tkinter widget
            return
        while w is not None and w is not self:
            if w.winfo_class() in ("Text", "Treeview", "Listbox") and tuple(w.yview()) != (0.0, 1.0):
                return
            w = w.master
        if w is self and self.f.winfo_reqheight() > self.cv.winfo_height():
            self.rolled -= 2 * e.delta / 120           # a touch pad sends many small steps
            n = int(self.rolled)
            self.rolled -= n
            self.cv.yview_scroll(n, "units")

    def rest(self, on):
        for b in self.busy:
            b.set(on=not on) if isinstance(b, U.Hero) else b.configure(state="disabled" if on else "normal")

    def hero(self, text, sub, command, *beside):
        """the gold button; beside = (words, kind, command) of the smaller ones right of it"""
        for t, kind, c in beside:
            self.side.append(U.Button(self.foot, text=t, kind=kind, command=c))
            self.side[-1].pack(side="right", fill="y", padx=(8, 0))
        h = U.Hero(self.foot, text, sub, command, height=66)
        h.pack(side="left", fill="x", expand=True)
        self.busy.append(h)
        return h

    def job(self, what, work, done, after=None):
        """work(say) beside the window, done(result) in it; an error is told on the page. after() runs at the end either way"""
        con = self._root()._bw_shell.console

        def end(r, e):
            Page.jobs -= 1
            if not Page.jobs:
                con.progress(None)
            self.rest(False)
            if after:
                after()
            if e is not None:
                self.out.say("ERROR: %s" % (e if isinstance(e, self.plain) else "".join(traceback.format_exception(type(e), e, e.__traceback__))), "bad")
                self.verdict.show("bad", what + " did not work", str(e) or type(e).__name__)
                con.say(what + " did not work", "bad")
            else:
                con.say(what + ": done", "good")
                done(r)
        if not run(self, work, end):
            self.verdict.show("warn", "Please wait", "The last job on this page is still running.")
            return False
        Page.jobs += 1
        self.began = "1.0" if self.out.clean else self.out.text.index("end-1c")
        self.rest(True)
        self.verdict.show("run", what + " ...", "You can look at the other pages meanwhile.")
        con.say(what + " ...", "info")
        con.progress(-1)
        self.see(self.out)
        return True

    def newest(self):
        """the report from the first line of the last job on"""
        self.out.text.yview(self.began)

    def see(self, w):
        self.update_idletasks()
        self.cv.yview_moveto((w.winfo_rooty() - self.f.winfo_rooty()) / max(1, self.f.winfo_height()))


class Head(U.PageHead):
    """the page head with the BO7 light at its right end"""
    stat = ("", "dim")

    def status(self, text, kind="dim"):
        if (text, kind) != self.stat:
            self.stat = (text, kind)
            self._bw_draw()

    def _bw_draw(self):
        super()._bw_draw()
        w, (text, kind) = self.winfo_width(), self.stat
        if text and w > 500 and not U.in_page(self):       # the window around a page has its own light
            i = self.create_text(w - 26, 28, text=text, anchor="e", fill="#b4c8dc", font=self.look.font(9))
            self.create_image(self.bbox(i)[0] - 11, 29, image=self.look.ball(9, COL.get(kind, U.FAINT)))


def plain(exc):
    """an error of the backend for the coloured line; the report keeps its own words"""
    if isinstance(exc, FileExistsError):
        return "Already there, nothing is overwritten: " + str(exc)
    if isinstance(exc, FileNotFoundError) and exc.filename:
        return "Not found: " + str(exc.filename)
    return str(exc)
