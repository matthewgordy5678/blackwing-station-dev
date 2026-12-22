"""Blackwing ASSET BROWSER - double-click (desktop shortcut "Blackwing Asset Browser"). No commands needed.

Search every asset we know: BO7 character bodies, props, AI / zombie types, vehicles, FX, sounds, operator voice
slots, materials, weapons, map entities the geo probe saw in game, and OUR images + audio.
  - type in the search box (every word must match the name, label or a tag)
  - pick a kind and / or a tag, tick "Proven in game only" to see only things we have evidence for
  - images show as a thumbnail grid (Thumbnails tab)
  - click a row: details on the right; COPY NAME puts the name on the clipboard; USED BY lists every line of our
    mod that uses the name; OPEN FOLDER shows the file
  - REBUILD INDEX re-reads all the dumps (about 2 seconds)

The data side is asset_index.py (the shared API the other tools use). Read only: it never changes the mod,
never starts or touches a game, never downloads anything.
"""
if __name__ == "__main__":  # the shared Blackwing look (tools/bw_ui.py); off with --classic or BW_UI=0
    try:
        import bw_paths
        __file__ = bw_paths.real_file(__file__)     # in an EXE: the project's folder, not the temporary one
        import bw_ui
        bw_ui.install()
    except Exception:  # noqa: BLE001 - the tool also works without it
        pass
import os
import queue
import subprocess
import sys
import threading
import traceback

import tkinter as tk
from tkinter import messagebox, ttk

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import asset_index as AI  # noqa: E402

try:
    from PIL import Image, ImageTk  # optional: nicer thumbnails
except Exception:  # pragma: no cover
    Image = ImageTk = None

APP = "Blackwing Asset Browser"
BG, CARD, FG, DIM = "#14161c", "#1f232d", "#f2f4f8", "#9aa3b5"
GREEN, RED, AMB, BLUE = "#2ecc71", "#e74c3c", "#f0b429", "#4aa3ff"
BTN, FIELD = "#3a4056", "#0d0f14"
FONT = "Segoe UI"
MAX_ROWS = 3000
MAX_THUMBS = 240
THUMB = 72
ALL_KINDS = "All kinds"
ALL_TAGS = "(any tag)"


def F(size, bold=False):
    return (FONT, size, "bold" if bold else "normal")


class App:
    def __init__(self, root):
        self.root = root
        self.q = queue.Queue()
        self.results = []
        self.cur = None
        self.thumb_refs = []
        self.big_ref = None
        self.kind_map = {}
        self.after_id = None
        root.title(APP)
        root.configure(bg=BG)
        root.geometry("1360x820")
        root.minsize(980, 600)
        self._style()
        self._build()
        self.status("Loading the index ...")
        self._bg(self._load_job, self._loaded)
        root.after(100, self._pump)

    # ------------------------------------------------------------------ look
    def _style(self):
        s = ttk.Style(self.root)
        try:
            s.theme_use("clam")
        except tk.TclError:
            pass
        s.configure(".", background=BG, foreground=FG, fieldbackground=FIELD, font=F(10))
        s.configure("TFrame", background=BG)
        s.configure("Card.TFrame", background=CARD)
        s.configure("TLabel", background=BG, foreground=FG)
        s.configure("Dim.TLabel", background=BG, foreground=DIM)
        s.configure("TCheckbutton", background=BG, foreground=FG)
        s.map("TCheckbutton", background=[("active", BG)])
        s.configure("TButton", background=BTN, foreground=FG, borderwidth=0, padding=(10, 5))
        s.map("TButton", background=[("active", BLUE)])
        s.configure("TCombobox", fieldbackground=FIELD, background=BTN, foreground=FG, arrowcolor=FG)
        s.map("TCombobox", fieldbackground=[("readonly", FIELD)], foreground=[("readonly", FG)],
              selectbackground=[("readonly", FIELD)], selectforeground=[("readonly", FG)])
        self.root.option_add("*TCombobox*Listbox.background", FIELD)
        self.root.option_add("*TCombobox*Listbox.foreground", FG)
        s.configure("Treeview", background=FIELD, fieldbackground=FIELD, foreground=FG, rowheight=22, font=F(9))
        s.configure("Treeview.Heading", background=BTN, foreground=FG, font=F(9, True))
        s.map("Treeview", background=[("selected", BLUE)])
        s.configure("TNotebook", background=BG, borderwidth=0)
        s.configure("TNotebook.Tab", background=BTN, foreground=FG, padding=(12, 4))
        s.map("TNotebook.Tab", background=[("selected", BLUE)])

    def _build(self):
        top = ttk.Frame(self.root, padding=(10, 8))
        top.pack(fill="x")
        ttk.Label(top, text="Search", font=F(10, True)).pack(side="left")
        self.v_text = tk.StringVar()
        e = tk.Entry(top, textvariable=self.v_text, width=40, bg=FIELD, fg=FG, insertbackground=FG,
                     relief="flat", font=F(11))
        e.pack(side="left", padx=(6, 12), ipady=3)
        e.focus_set()
        self.v_text.trace_add("write", lambda *a: self._later())
        ttk.Label(top, text="Kind").pack(side="left")
        self.v_kind = tk.StringVar(value=ALL_KINDS)
        self.cb_kind = ttk.Combobox(top, textvariable=self.v_kind, state="readonly", width=34)
        self.cb_kind.pack(side="left", padx=(6, 12))
        self.cb_kind.bind("<<ComboboxSelected>>", lambda e: self._kind_changed())
        ttk.Label(top, text="Tag").pack(side="left")
        self.v_tag = tk.StringVar(value=ALL_TAGS)
        self.cb_tag = ttk.Combobox(top, textvariable=self.v_tag, width=26)
        self.cb_tag.pack(side="left", padx=(6, 12))
        self.cb_tag.bind("<<ComboboxSelected>>", lambda e: self.refresh())
        self.cb_tag.bind("<Return>", lambda e: self.refresh())
        self.v_proven = tk.BooleanVar(value=False)
        ttk.Checkbutton(top, text="Proven in game only", variable=self.v_proven,
                        command=self.refresh).pack(side="left", padx=(0, 12))
        ttk.Button(top, text="REBUILD INDEX", command=self.rebuild).pack(side="right")

        body = ttk.Frame(self.root, padding=(10, 0, 10, 4))
        body.pack(fill="both", expand=True)
        pw = tk.PanedWindow(body, orient="horizontal", bg=BG, sashwidth=6, borderwidth=0)
        pw.pack(fill="both", expand=True)

        left = ttk.Frame(pw)
        self.nb = ttk.Notebook(left)
        self.nb.pack(fill="both", expand=True)
        lf = ttk.Frame(self.nb)
        cols = ("kind", "name", "label", "size", "proven", "tags")
        self.tree = ttk.Treeview(lf, columns=cols, show="headings", selectmode="browse")
        for c, w in zip(cols, (80, 330, 170, 120, 60, 260)):
            self.tree.heading(c, text=c.upper())
            self.tree.column(c, width=w, anchor="w", stretch=(c in ("name", "tags")))
        self.tree.tag_configure("proven", foreground=GREEN)
        sb = ttk.Scrollbar(lf, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewSelect>>", self._row_picked)
        self.nb.add(lf, text="List")

        tf = ttk.Frame(self.nb)
        self.canvas = tk.Canvas(tf, bg=FIELD, highlightthickness=0)
        tsb = ttk.Scrollbar(tf, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=tsb.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        tsb.pack(side="right", fill="y")
        self.grid = tk.Frame(self.canvas, bg=FIELD)
        self.canvas.create_window((0, 0), window=self.grid, anchor="nw")
        self.grid.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self._draw_thumbs())
        self.canvas.bind_all("<MouseWheel>", self._wheel)
        self.nb.add(tf, text="Thumbnails")
        self.nb.bind("<<NotebookTabChanged>>", lambda e: self._draw_thumbs())
        pw.add(left, stretch="always", minsize=520)

        right = ttk.Frame(pw, style="Card.TFrame", padding=10)
        self.l_title = tk.Label(right, text="Pick an asset", bg=CARD, fg=FG, font=F(13, True), anchor="w",
                                justify="left", wraplength=420)
        self.l_title.pack(fill="x")
        self.l_big = tk.Label(right, bg=CARD)
        self.l_big.pack(anchor="w", pady=(6, 4))
        btns = tk.Frame(right, bg=CARD)
        btns.pack(fill="x", pady=(2, 6))
        ttk.Button(btns, text="COPY NAME", command=self.copy_name).pack(side="left")
        ttk.Button(btns, text="USED BY", command=self.used_by).pack(side="left", padx=6)
        ttk.Button(btns, text="OPEN FOLDER", command=self.open_folder).pack(side="left")
        self.txt = tk.Text(right, bg=FIELD, fg=FG, insertbackground=FG, relief="flat", font=("Consolas", 9),
                           wrap="word", width=56)
        self.txt.pack(fill="both", expand=True)
        self.txt.tag_configure("h", foreground=AMB, font=("Consolas", 9, "bold"))
        self.txt.tag_configure("ok", foreground=GREEN)
        self.txt.tag_configure("dim", foreground=DIM)
        pw.add(right, minsize=380)

        self.l_status = ttk.Label(self.root, text="", style="Dim.TLabel", padding=(10, 2, 10, 6))
        self.l_status.pack(fill="x")

    # ------------------------------------------------------------------ worker plumbing
    def _bg(self, job, done):
        def run():
            try:
                self.q.put((done, job(), None))
            except Exception:
                self.q.put((done, None, traceback.format_exc()))
        threading.Thread(target=run, daemon=True).start()

    def _pump(self):
        try:
            while True:
                done, res, err = self.q.get_nowait()
                if err:
                    self.status("Error - see the message")
                    messagebox.showerror(APP, err[-1500:])
                else:
                    done(res)
        except queue.Empty:
            pass
        self.root.after(100, self._pump)

    def status(self, s):
        self.l_status.configure(text=s)

    # ------------------------------------------------------------------ index
    def _load_job(self):
        AI.load()
        return AI.kinds()

    def _loaded(self, kinds):
        self.kind_map = {ALL_KINDS: None}
        vals = [ALL_KINDS]
        for k, n in kinds.items():
            lab = "%s  -  %s  (%d)" % (k, AI.kind_label(k), n)
            self.kind_map[lab] = k
            vals.append(lab)
        self.cb_kind.configure(values=vals)
        if self.v_kind.get() not in self.kind_map:
            self.v_kind.set(ALL_KINDS)
        self._kind_changed()
        s = AI.summary()
        self.status("Index built %s: %d assets (%d proven in game). %s" % (
            s.get("built", "?"), s.get("total", 0), sum(s.get("proven", {}).values()), AI.index_path()))

    def rebuild(self):
        self.status("Rebuilding the index ...")
        self._bg(lambda: (AI.rebuild(), AI.kinds())[1], self._loaded)

    # ------------------------------------------------------------------ search
    def _kind(self):
        return self.kind_map.get(self.v_kind.get())

    def _kind_changed(self):
        tags = [t for t, _ in AI.tags(self._kind(), top=300)]
        self.cb_tag.configure(values=[ALL_TAGS] + tags)
        if self.v_tag.get() not in tags:
            self.v_tag.set(ALL_TAGS)
        self.refresh()

    def _later(self):
        if self.after_id:
            self.root.after_cancel(self.after_id)
        self.after_id = self.root.after(250, self.refresh)

    def refresh(self):
        self.after_id = None
        tag = self.v_tag.get().strip()
        tags = [tag] if tag and tag != ALL_TAGS else None
        self.results = AI.search(self._kind(), self.v_text.get(), tags=tags,
                                 proven=True if self.v_proven.get() else None)
        self.tree.delete(*self.tree.get_children())
        for i, e in enumerate(self.results[:MAX_ROWS]):
            size = e.get("size") or e.get("dims") or ""
            if size:
                size = " x ".join(("%g" % v) for v in size)
            self.tree.insert("", "end", iid=str(i), tags=("proven",) if e["proven"] else (),
                             values=(e["kind"], e["name"], e.get("label", ""), size,
                                     "yes" if e["proven"] else "", ", ".join(e["tags"][:8])))
        n = len(self.results)
        nth = sum(1 for e in self.results if e.get("thumb"))
        self.status("%d matches%s%s" % (n, " (showing the first %d)" % MAX_ROWS if n > MAX_ROWS else "",
                                        ", %d with thumbnails" % nth if nth else ""))
        if self._kind() == "image" and self.nb.index("current") == 0:
            self.nb.select(1)
        self._draw_thumbs()

    # ------------------------------------------------------------------ thumbnails
    def _load_img(self, path, size):
        try:
            if Image is not None:
                im = Image.open(path)
                im.thumbnail((size, size))
                return ImageTk.PhotoImage(im)
            ph = tk.PhotoImage(file=path)
            f = max(1, max(ph.width(), ph.height()) // size)
            return ph.subsample(f, f)
        except Exception:
            return None

    def _draw_thumbs(self):
        if self.nb.index("current") != 1:
            return
        for w in self.grid.winfo_children():
            w.destroy()
        self.thumb_refs = []
        items = [(i, e) for i, e in enumerate(self.results) if e.get("thumb")][:MAX_THUMBS]
        if not items:
            tk.Label(self.grid, text="No thumbnails here: thumbnails exist for our images (kind 'image').",
                     bg=FIELD, fg=DIM, font=F(10)).grid(padx=12, pady=12)
            return
        cols = max(1, (self.canvas.winfo_width() or 800) // (THUMB + 40))
        for n, (i, e) in enumerate(items):
            ph = self._load_img(e["thumb"], THUMB)
            cell = tk.Frame(self.grid, bg=FIELD, padx=4, pady=4)
            cell.grid(row=n // cols, column=n % cols, sticky="n")
            lb = tk.Label(cell, image=ph, bg="#2a2f3c", width=THUMB + 8, height=THUMB + 8) if ph else \
                tk.Label(cell, text="?", bg="#2a2f3c", fg=DIM, width=10, height=5)
            lb.pack()
            nm = e["name"] if len(e["name"]) <= 16 else e["name"][:15] + ".."
            t = tk.Label(cell, text=nm, bg=FIELD, fg=GREEN if e["proven"] else FG, font=F(8))
            t.pack()
            for w in (cell, lb, t):
                w.bind("<Button-1>", lambda ev, i=i: self._show(i))
            if ph:
                self.thumb_refs.append(ph)
        if len([e for e in self.results if e.get("thumb")]) > MAX_THUMBS:
            tk.Label(self.grid, text="... first %d shown; type more to narrow it down" % MAX_THUMBS, bg=FIELD,
                     fg=DIM).grid(row=len(items) // cols + 1, column=0, columnspan=cols, sticky="w", padx=8)
        self.canvas.yview_moveto(0)

    def _wheel(self, ev):
        if self.nb.index("current") == 1:
            self.canvas.yview_scroll(int(-ev.delta / 120), "units")

    # ------------------------------------------------------------------ details
    def _row_picked(self, _ev=None):
        sel = self.tree.selection()
        if sel:
            self._show(int(sel[0]))

    def _show(self, i):
        if i >= len(self.results):
            return
        e = self.cur = self.results[i]
        self.l_title.configure(text="%s\n%s" % (e["name"], AI.kind_label(e["kind"])))
        ph = self._load_img(e["thumb"], 256) if e.get("thumb") else None
        self.big_ref = ph
        self.l_big.configure(image=ph if ph else "")
        t = self.txt
        t.delete("1.0", "end")
        t.insert("end", "PROVEN IN GAME: " if e["proven"] else "NOT PROVEN IN GAME (in the game files / our data only)\n",
                 "ok" if e["proven"] else "dim")
        if e["proven"]:
            t.insert("end", e.get("proof", "") + "\n", "ok")
        rows = [("kind", e["kind"]), ("label", e.get("label")), ("source", ", ".join(e["source"])),
                ("tags", ", ".join(e["tags"])), ("size", e.get("size")), ("lo / hi", (e.get("lo"), e.get("hi"))
                                                                          if e.get("lo") else None),
                ("pixels", e.get("dims")), ("bytes", e.get("bytes")), ("maps", ", ".join(e.get("maps", []))),
                ("file", e.get("path"))]
        for k, v in rows:
            if v:
                t.insert("end", "\n%-8s " % k, "h")
                t.insert("end", str(v))
        for k, v in (e.get("extra") or {}).items():
            if v not in (None, "", [], {}):
                t.insert("end", "\n%-8s " % k, "h")
                t.insert("end", ", ".join(map(str, v)) if isinstance(v, list) else str(v))
        others = [o for o in AI.get_all(e["name"]) if o["kind"] != e["kind"]]
        if others:
            t.insert("end", "\nalso    ", "h")
            t.insert("end", ", ".join(o["kind"] for o in others))
        t.insert("end", "\n\nPress USED BY to list the lines of our mod that use this name.", "dim")

    def copy_name(self):
        if not self.cur:
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(self.cur["name"])
        self.status("Copied: " + self.cur["name"])

    def used_by(self):
        if not self.cur:
            return
        name = self.cur["name"].rsplit("/", 1)[-1]
        self.status("Searching our mod for %s ..." % name)
        self._bg(lambda: (name, AI.used_by(name)), self._used_done)

    def _used_done(self, res):
        name, hits = res
        t = self.txt
        t.insert("end", "\n\nUSED BY (%d line%s)\n" % (len(hits), "" if len(hits) == 1 else "s"), "h")
        if not hits:
            t.insert("end", "Not used anywhere in our mod (kronos\\mods except Forge, Assets\\Lua).\n", "dim")
        k = AI._kronos()
        for p, ln, line in hits:
            rel = os.path.relpath(p, k) if p.lower().startswith(k.lower()) else p
            t.insert("end", "%s:%d\n" % (rel, ln), "ok")
            t.insert("end", "    %s\n" % line)
        t.see("end")
        self.status("%s: used on %d line(s)" % (name, len(hits)))

    def open_folder(self):
        p = self.cur and self.cur.get("path")
        if not p or not os.path.exists(p):
            self.status("This asset has no file on disk (it lives inside the game).")
            return
        subprocess.Popen(["explorer", "/select,", os.path.normpath(p)])


def main():
    root = tk.Tk()
    try:
        root.tk.call("tk", "scaling", 1.25)
    except tk.TclError:
        pass
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
