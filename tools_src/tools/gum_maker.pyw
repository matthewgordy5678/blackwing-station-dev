"""Blackwing GobbleGum Maker - make and edit Blackwing Station GobbleGums for BO7 (Kronos) without commands or code.
Double-click (or: py -3 gum_maker.pyw). main pc helper GUM MAKER, 11-29.

What it edits:   data\\gums\\gums.json  (name, description, rarity, colour, activation, duration, effect, value)
Put it in the game:    tools\\gum_core.py - every check, the GSC compile proof (acts gscc, 0 GetZero), a backup to
                 <backups>\\<MMDD_HHMM>_gummaker\\, then zm_blackwing_gums.gsc (generated block) + the gum icons
                 mods\\blackwing_menu\\images\\bw_gum_<id>.png. It never starts or touches the game.
Target BO3:      (top bar) Put it in the game makes a Black Ops III pack instead: tools\\gum_bo3_export.py ->
                 D:\\zm_bo7_staging\\bo3_export\\gums\\ (T7 GSC, GDT + icons, zone lines, README). BO7 unchanged.
Test in BO7:     writes kronos\\blackwing_gums\\settings.json (gums on, chew key, a gum for the host at spawn).
Tkinter only (Python standard library); the icons need Pillow (found in py -3.12 by itself).
"""
if __name__ == "__main__":  # the shared Blackwing look (tools/bw_ui.py); off with --classic or BW_UI=0
    try:
        import bw_paths
        __file__ = bw_paths.real_file(__file__)     # in an EXE: the project's folder, not the temporary one
        import bw_ui
        bw_ui.install()
    except Exception:  # noqa: BLE001 - the tool also works without it
        pass
import copy
import os
import queue
import re
import sys
import threading
import tkinter as tk
from tkinter import colorchooser, messagebox, ttk

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gum_core as C  # noqa: E402

APP = "Blackwing GobbleGum Maker"
BG = "#1b1f27"
PANEL = "#242a35"
FG = "#e8edf5"
DIM = "#9aa5b8"
ACCENT = "#38bdf8"
GOOD = "#4ade80"
WARN = "#fbbf24"
BAD = "#f87171"
ACT_KEYS = list(C.ACTIVATIONS)
FX_KEYS = list(C.EFFECTS)
KEYS = ["0 - no key (console only)", "1 - D-pad up (+actionslot 1)", "2 - D-pad down (+actionslot 2)",
        "3 - D-pad left (+actionslot 3)", "4 - D-pad right (+actionslot 4)"]


def act_label(a):
    return C.ACTIVATIONS[a]["plain"] if a in C.ACTIVATIONS else str(a)


def act_from(s):
    for k, v in C.ACTIVATIONS.items():
        if v["plain"] == s:
            return k
    return s


def fx_label(e):
    if e not in C.EFFECTS:
        return str(e)
    x = C.EFFECTS[e]
    return "%s   [%s]" % (x["plain"], "acts once" if x["kind"] == "instant" else "runs a while")


def fx_from(s):
    for k in C.EFFECTS:
        if fx_label(k) == s:
            return k
    return s


class App:
    def __init__(self, root):
        self.root = root
        root.title(APP)
        root.geometry("1280x820")
        root.configure(bg=BG)
        try:
            root.iconbitmap(os.path.join(HERE, "perk_maker.ico"))
        except tk.TclError:
            pass
        self.q = queue.Queue()
        self.busy = False
        self.dirty = False
        self.cur = None
        self.loading = False
        self.img = None
        self.style()
        try:
            self.data = C.load()
        except (OSError, ValueError) as ex:
            messagebox.showerror(APP, "Could not read %s:\n%s" % (C.GUMS_JSON, ex))
            self.data = {"gums": []}
        self.build()
        self.fill_list()
        if self.data["gums"]:
            self.tree.selection_set(self.data["gums"][0]["id"])
        self.load_test()
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(150, self.pump)

    # ------------------------------------------------------------------ look
    def style(self):
        s = ttk.Style()
        try:
            s.theme_use("clam")
        except tk.TclError:
            pass
        s.configure(".", background=BG, foreground=FG, fieldbackground=PANEL, font=("Segoe UI", 10))
        s.configure("TFrame", background=BG)
        s.configure("Card.TFrame", background=PANEL)
        s.configure("TLabel", background=BG, foreground=FG)
        s.configure("Card.TLabel", background=PANEL, foreground=FG)
        s.configure("Dim.TLabel", background=PANEL, foreground=DIM, font=("Segoe UI", 9))
        s.configure("Head.TLabel", background=BG, foreground=ACCENT, font=("Segoe UI", 15, "bold"))
        s.configure("TButton", background="#334155", foreground=FG, padding=(10, 5))
        s.map("TButton", background=[("active", "#475569")])
        s.configure("Go.TButton", background="#166534", foreground=FG)
        s.map("Go.TButton", background=[("active", "#15803d")])
        s.configure("TCheckbutton", background=PANEL, foreground=FG)
        s.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=FG, rowheight=24)
        s.configure("Treeview.Heading", background="#334155", foreground=FG)
        s.map("Treeview", background=[("selected", "#1e40af")])
        s.configure("TCombobox", fieldbackground=PANEL, foreground=FG, background="#334155")
        s.configure("TNotebook", background=BG)
        s.configure("TNotebook.Tab", background="#334155", foreground=FG, padding=(12, 4))
        s.map("TNotebook.Tab", background=[("selected", PANEL)])

    def card(self, parent, title):
        f = ttk.Frame(parent, style="Card.TFrame", padding=10)
        ttk.Label(f, text=title, style="Card.TLabel", font=("Segoe UI", 11, "bold")).pack(anchor="w")
        return f

    # ------------------------------------------------------------------ layout
    def build(self):
        top = ttk.Frame(self.root, padding=(12, 10, 12, 4))
        top.pack(fill="x")
        ttk.Label(top, text="GobbleGum Maker", style="Head.TLabel").pack(side="left")
        ttk.Label(top, text="   our own gums for BO7 - pick a gum on the left, change it on the right, then Put it in the game",
                  foreground=DIM).pack(side="left")
        ttk.Button(top, text="Put it in the game", style="Go.TButton", command=self.write_mod).pack(side="right")
        # 12-01 Target: BO7 (as always) / BO3 = Put it in the game makes the BO3 pack in staging (tools\gum_bo3_export.py)
        self.target = tk.StringVar(value="BO7")
        ttk.Combobox(top, textvariable=self.target, values=("BO7", "BO3"), state="readonly", width=5).pack(side="right", padx=(2, 8))
        ttk.Label(top, text="Target:", foreground=DIM).pack(side="right")
        ttk.Button(top, text="Check all", command=self.check_all).pack(side="right", padx=6)
        ttk.Button(top, text="Save", command=self.save).pack(side="right")

        body = ttk.PanedWindow(self.root, orient="horizontal")
        body.pack(fill="both", expand=True, padx=12, pady=6)

        left = ttk.Frame(body)
        body.add(left, weight=2)
        cols = ("name", "rarity", "act", "effect", "ok")
        self.tree = ttk.Treeview(left, columns=cols, show="headings", selectmode="browse")
        for c, t, w in (("name", "Gum", 190), ("rarity", "Rarity", 90), ("act", "Activation", 75),
                        ("effect", "Effect", 120), ("ok", "Check", 70)):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor="w")
        self.tree.tag_configure("bad", foreground=BAD)
        self.tree.tag_configure("warn", foreground=WARN)
        self.tree.tag_configure("off", foreground=DIM)
        sb = ttk.Scrollbar(left, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="left", fill="y")
        self.tree.bind("<<TreeviewSelect>>", self.on_pick)
        lb = ttk.Frame(left)
        lb.pack(side="bottom", fill="x")

        right = ttk.Frame(body)
        body.add(right, weight=3)
        nb = ttk.Notebook(right)
        nb.pack(fill="both", expand=True)
        ed = ttk.Frame(nb, style="Card.TFrame", padding=10)
        nb.add(ed, text="Gum")
        tst = ttk.Frame(nb, style="Card.TFrame", padding=10)
        nb.add(tst, text="Test in BO7")
        nob = ttk.Frame(nb, style="Card.TFrame", padding=10)
        nb.add(nob, text="Not built yet")
        self.build_editor(ed)
        self.build_test(tst)
        self.build_notbuilt(nob)

        bot = ttk.Frame(self.root, padding=(12, 0, 12, 10))
        bot.pack(fill="x")
        self.log = tk.Text(bot, height=7, bg=PANEL, fg=FG, insertbackground=FG, relief="flat", font=("Consolas", 9))
        self.log.pack(fill="x")
        self.log.tag_configure("ok", foreground=GOOD)
        self.log.tag_configure("bad", foreground=BAD)
        self.log.tag_configure("warn", foreground=WARN)
        self.say("Gums: %d  |  data: %s  |  game file: %s" % (len(self.data["gums"]), C.GUMS_JSON, C.GSC))

    def build_editor(self, f):
        bar = ttk.Frame(f, style="Card.TFrame")
        bar.pack(fill="x")
        ttk.Button(bar, text="New gum", command=self.new_gum).pack(side="left")
        ttk.Button(bar, text="Copy this gum", command=self.dup_gum).pack(side="left", padx=6)
        ttk.Button(bar, text="Delete", command=self.del_gum).pack(side="left")
        self.icon_lab = tk.Label(bar, bg=PANEL)
        self.icon_lab.pack(side="right")

        g = ttk.Frame(f, style="Card.TFrame")
        g.pack(fill="x", pady=8)
        g.columnconfigure(1, weight=1)
        self.v = {k: tk.StringVar() for k in ("id", "name", "rarity", "colour", "activation", "duration", "effect", "value",
                                              "source", "note", "icon_asset")}
        self.v_en = tk.BooleanVar(value=True)
        r = 0

        def row(label, widget, hint=""):
            nonlocal r
            ttk.Label(g, text=label, style="Card.TLabel").grid(row=r, column=0, sticky="nw", pady=3, padx=(0, 8))
            widget.grid(row=r, column=1, sticky="we", pady=3)
            if hint:
                ttk.Label(g, text=hint, style="Dim.TLabel").grid(row=r, column=2, sticky="w", padx=6)
            r += 1

        row("Name", ttk.Entry(g, textvariable=self.v["name"]), "up to 32 letters")
        row("Id", ttk.Entry(g, textvariable=self.v["id"]), "lower case, used by the test command")
        self.desc = tk.Text(g, height=3, wrap="word", bg=PANEL, fg=FG, insertbackground=FG, relief="solid", bd=1,
                            font=("Segoe UI", 10))
        row("Description", self.desc, "what the player reads")
        self.desc.bind("<<Modified>>", self.on_desc)
        row("Rarity", ttk.Combobox(g, textvariable=self.v["rarity"], values=C.RARITIES, state="readonly"))
        cf = ttk.Frame(g, style="Card.TFrame")
        self.swatch = tk.Label(cf, width=4, bg="#000000", relief="solid", bd=1)
        self.swatch.pack(side="left")
        ttk.Entry(cf, textvariable=self.v["colour"], width=10).pack(side="left", padx=6)
        ttk.Button(cf, text="Pick...", command=self.pick_colour).pack(side="left")
        ttk.Button(cf, text="Usual colour", command=self.usual_colour).pack(side="left", padx=6)
        row("Colour", cf)
        row("Activation", ttk.Combobox(g, textvariable=self.v["activation"], values=[act_label(a) for a in ACT_KEYS],
                                       state="readonly"))
        self.dur_hint = ttk.Label(g, text="", style="Dim.TLabel")
        row("Duration", ttk.Spinbox(g, from_=0, to=600, textvariable=self.v["duration"], width=8))
        self.dur_hint.grid(row=r - 1, column=2, sticky="w", padx=6)
        row("Effect", ttk.Combobox(g, textvariable=self.v["effect"], values=[fx_label(e) for e in FX_KEYS], state="readonly"))
        vf = ttk.Frame(g, style="Card.TFrame")
        self.val_spin = ttk.Spinbox(vf, from_=0, to=10000, textvariable=self.v["value"], width=8)
        self.val_spin.pack(side="left")
        self.pu_box = ttk.Combobox(vf, values=["%d - %s" % (i, p) for i, p in enumerate(C.POWERUPS)], state="readonly", width=24)
        self.pu_box.bind("<<ComboboxSelected>>", lambda _e: self.v["value"].set(self.pu_box.get().split(" ")[0]))
        self.val_hint = ttk.Label(vf, text="", style="Dim.TLabel")
        self.val_hint.pack(side="left", padx=6)
        row("Value", vf)
        row("", ttk.Checkbutton(g, text="In the game (untick = kept here, not written)", variable=self.v_en))
        icf = ttk.Frame(g, style="Card.TFrame")
        ttk.Entry(icf, textvariable=self.v["icon_asset"], width=34).pack(side="left")
        ttk.Button(icf, text="Find a picture...", command=self.find_icon).pack(side="left", padx=6)
        ttk.Button(icf, text="Gum ball", command=lambda: self.v["icon_asset"].set("")).pack(side="left")
        row("Icon", icf, "empty = a gum ball is drawn")
        row("Source", ttk.Entry(g, textvariable=self.v["source"]))
        row("Note", ttk.Entry(g, textvariable=self.v["note"]))

        b2 = ttk.Frame(f, style="Card.TFrame")
        b2.pack(fill="x")
        ttk.Button(b2, text="Write the description from the fields", command=self.auto_desc).pack(side="left")
        self.proof = ttk.Label(b2, text="", style="Dim.TLabel")
        self.proof.pack(side="left", padx=8)
        ttk.Label(f, text="Checks for this gum", style="Card.TLabel", font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(10, 2))
        self.chk = tk.Text(f, height=8, wrap="word", bg=BG, fg=FG, relief="flat", font=("Segoe UI", 9))
        self.chk.pack(fill="both", expand=True)
        self.chk.tag_configure("ERROR", foreground=BAD)
        self.chk.tag_configure("WARN", foreground=WARN)
        self.chk.tag_configure("OK", foreground=GOOD)
        for k, var in self.v.items():
            var.trace_add("write", lambda *_a, k=k: self.on_field(k))
        self.v_en.trace_add("write", lambda *_a: self.on_field("enabled"))

    def build_test(self, f):
        ttk.Label(f, text="Gums are OFF in the game until you turn them on here (or type  set bw_gums 1  in the console).",
                  style="Card.TLabel", wraplength=640, justify="left").pack(anchor="w")
        ttk.Label(f, text="This writes kronos\\blackwing_gums\\settings.json; the game reads it when a match starts. "
                          "It does not start the game.", style="Dim.TLabel", wraplength=640, justify="left").pack(anchor="w", pady=(2, 10))
        self.t_on = tk.BooleanVar()
        ttk.Checkbutton(f, text="Gums ON at the next match start", variable=self.t_on).pack(anchor="w")
        kf = ttk.Frame(f, style="Card.TFrame")
        kf.pack(anchor="w", pady=6)
        ttk.Label(kf, text="Chew key:", style="Card.TLabel").pack(side="left")
        self.t_key = ttk.Combobox(kf, values=KEYS, state="readonly", width=34)
        self.t_key.pack(side="left", padx=6)
        gf = ttk.Frame(f, style="Card.TFrame")
        gf.pack(anchor="w", pady=6)
        ttk.Label(gf, text="Host gets at spawn:", style="Card.TLabel").pack(side="left")
        self.t_give = ttk.Combobox(gf, state="readonly", width=34)
        self.t_give.pack(side="left", padx=6)
        bf = ttk.Frame(f, style="Card.TFrame")
        bf.pack(anchor="w", pady=8)
        ttk.Button(bf, text="Apply", style="Go.TButton", command=self.apply_test).pack(side="left")
        ttk.Button(bf, text="Give the selected gum at spawn", command=self.test_selected).pack(side="left", padx=6)
        self.t_stat = ttk.Label(f, text="", style="Dim.TLabel")
        self.t_stat.pack(anchor="w")
        ttk.Label(f, text="In the game (console, host):", style="Card.TLabel", font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(12, 2))
        help_txt = ("set bw_gums 1                      gums on / 0 off\n"
                    "set bw_gum_cmd \"give|cold_sweat\"   give a gum to the host (give|random works)\n"
                    "set bw_gum_cmd \"giveall|blackout\"  give a gum to everyone\n"
                    "set bw_gum_cmd chew                 chew the held gum (or the chew key)\n"
                    "set bw_gum_cmd clear                held + running gum gone\n"
                    "set bw_gum_key 4                    D-pad right chews (0 = no key)\n"
                    "bw_gum_state                        <held>|<name>|<uses left>|<running>|<name>|<time left>")
        t = tk.Text(f, height=8, bg=BG, fg=FG, relief="flat", font=("Consolas", 9))
        t.insert("1.0", help_txt)
        t.configure(state="disabled")
        t.pack(fill="x")

    def build_notbuilt(self, f):
        ttk.Label(f, text="Gums from BO3 / the Reaper Collection that need an effect BO7 cannot do with our scripts yet. "
                          "They stay here so nothing is forgotten.", style="Card.TLabel", wraplength=640, justify="left").pack(anchor="w")
        t = tk.Text(f, wrap="word", bg=BG, fg=FG, relief="flat", font=("Segoe UI", 9))
        t.pack(fill="both", expand=True, pady=6)
        for n in self.data.get("not_built", []):
            t.insert("end", "%s\n" % n.get("name"), ())
            t.insert("end", "    why: %s\n    from: %s\n\n" % (n.get("why"), n.get("source")))
        t.configure(state="disabled")

    # ------------------------------------------------------------------ list
    def gum(self, gid):
        for g in self.data["gums"]:
            if g["id"] == gid:
                return g
        return None

    def fill_list(self, keep=None):
        res = C.check_all(self.data)
        self.tree.delete(*self.tree.get_children())
        for g in self.data["gums"]:
            msgs = res.get(g["id"], [])
            ne = sum(1 for lv, _ in msgs if lv == "ERROR")
            nw = len(msgs) - ne
            tag = "bad" if ne else ("warn" if nw else ("off" if not g.get("enabled", True) else ""))
            st = ("%d error" % ne) if ne else (("%d warn" % nw) if nw else "OK")
            if not g.get("enabled", True):
                st += " (off)"
            self.tree.insert("", "end", iid=g["id"], values=(g["name"], g["rarity"], g["activation"], g["effect"], st),
                             tags=(tag,))
        if keep and self.tree.exists(keep):
            self.tree.selection_set(keep)
        self.t_give_values()

    def on_pick(self, _e=None):
        sel = self.tree.selection()
        if not sel:
            return
        g = self.gum(sel[0])
        if g is None or g is self.cur:
            return
        self.cur = g
        self.loading = True
        for k in ("id", "name", "rarity", "colour", "source", "note", "icon_asset"):
            self.v[k].set(g.get(k, ""))
        self.v["activation"].set(act_label(g.get("activation")))
        self.v["effect"].set(fx_label(g.get("effect")))
        self.v["duration"].set(str(g.get("duration", 0)))
        self.v["value"].set(str(g.get("value", 0)))
        self.v_en.set(bool(g.get("enabled", True)))
        self.desc.delete("1.0", "end")
        self.desc.insert("1.0", g.get("description", ""))
        self.desc.edit_modified(False)
        self.loading = False
        self.refresh_side()

    # ------------------------------------------------------------------ editing
    def on_desc(self, _e=None):
        if self.desc.edit_modified():
            self.desc.edit_modified(False)
            if not self.loading and self.cur is not None:
                self.cur["description"] = self.desc.get("1.0", "end").strip()
                self.changed()

    def on_field(self, k):
        if self.loading or self.cur is None:
            return
        g = self.cur
        if k == "enabled":
            g["enabled"] = bool(self.v_en.get())
        elif k == "activation":
            g["activation"] = act_from(self.v[k].get())
        elif k == "effect":
            g["effect"] = fx_from(self.v[k].get())
        elif k == "icon_asset":
            if self.v[k].get().strip():
                g[k] = self.v[k].get().strip()
            else:
                g.pop(k, None)
        elif k in ("duration", "value"):
            try:
                g[k] = int(float(self.v[k].get() or 0))
            except ValueError:
                g[k] = self.v[k].get()
        elif k == "id":
            new = self.v[k].get().strip()
            if new != g["id"] and self.tree.exists(g["id"]):
                old = g["id"]
                g["id"] = new
                g["icon"] = "bw_gum_%s.png" % new
                self.changed(refresh_list=True, keep=new if new else None)
                if not new:
                    self.tree.selection_remove(old)
                return
        else:
            g[k] = self.v[k].get()
        self.changed(refresh_list=k in ("name", "rarity", "activation", "effect", "enabled"))

    def changed(self, refresh_list=False, keep=None):
        self.dirty = True
        self.root.title(APP + "  *")
        if refresh_list:
            cur = self.cur
            self.fill_list(keep or (cur["id"] if cur else None))
            self.cur = cur
        self.refresh_side()

    def refresh_side(self):
        g = self.cur
        if g is None:
            return
        try:
            self.swatch.configure(bg=g.get("colour") or "#000000")
        except tk.TclError:
            pass
        a = g.get("activation")
        e = C.EFFECTS.get(g.get("effect"))
        dh = C.ACTIVATIONS.get(a, {}).get("dur", "")
        if e and e["kind"] == "instant" and a == "auto":
            dh = "not used (acts once, at once): 0"
        self.dur_hint.configure(text=dh)
        if e:
            if e["mode"] == "none":
                self.val_hint.configure(text="not used by this effect: 0")
            elif e["mode"] == "choice":
                self.val_hint.configure(text="which power-up (0 = random)")
            else:
                self.val_hint.configure(text="%d - %d %s" % (e["lo"], e["hi"], e["unit"]))
            if e["mode"] == "choice":
                self.pu_box.pack(side="left", padx=6, before=self.val_hint)
                try:
                    self.pu_box.current(int(g.get("value") or 0))
                except (tk.TclError, ValueError):
                    pass
            else:
                self.pu_box.pack_forget()
            self.proof.configure(text="BO7 way: " + e["proof"])
        # checks
        msgs = C.check_gum(g)
        ids = [x["id"] for x in self.data["gums"]]
        if ids.count(g.get("id")) > 1:
            msgs.insert(0, ("ERROR", "id '%s' is used twice" % g.get("id")))
        self.chk.configure(state="normal")
        self.chk.delete("1.0", "end")
        if not msgs:
            self.chk.insert("end", "OK - every check passes.\n", "OK")
        for lv, m in msgs:
            self.chk.insert("end", "%s  %s\n" % (lv, m), lv)
        self.chk.insert("end", "\nThe game will do: " + C.auto_text(g) + "\n")
        self.chk.configure(state="disabled")
        # icon
        p = os.path.join(C.MOD_IMAGES, C.icon_name(g)) if g.get("id") else ""
        self.img = None
        if p and os.path.isfile(p):
            try:
                im = tk.PhotoImage(file=p)
                self.img = im.subsample(2, 2)
            except tk.TclError:
                self.img = None
        self.icon_lab.configure(image=self.img if self.img else "", text="" if self.img else "(icon after Put it in the game)",
                                fg=DIM, font=("Segoe UI", 8))
        if self.tree.exists(g.get("id", "")):
            res = msgs
            ne = sum(1 for lv, _ in res if lv == "ERROR")
            nw = len(res) - ne
            st = ("%d error" % ne) if ne else (("%d warn" % nw) if nw else "OK")
            if not g.get("enabled", True):
                st += " (off)"
            self.tree.item(g["id"], values=(g["name"], g["rarity"], g["activation"], g["effect"], st),
                           tags=("bad" if ne else ("warn" if nw else ("off" if not g.get("enabled", True) else "")),))

    def find_icon(self):
        """pick one of our existing pictures through the Asset Browser index (tools\\asset_index.py)"""
        if self.cur is None:
            return
        if C.asset_index() is None:
            messagebox.showinfo(APP, "The Asset Browser (tools\\asset_index.py) is not there - the gum ball icon is used.")
            return
        w = tk.Toplevel(self.root)
        w.title("Pick a picture for " + self.cur["name"])
        w.configure(bg=PANEL)
        w.geometry("560x520")
        q = tk.StringVar(value=self.cur["name"].split()[0].lower())
        top = ttk.Frame(w, style="Card.TFrame", padding=8)
        top.pack(fill="x")
        ttk.Entry(top, textvariable=q, width=30).pack(side="left")
        lb = tk.Listbox(w, bg=BG, fg=FG, selectbackground="#1e40af", font=("Consolas", 9))
        lb.pack(fill="both", expand=True, padx=8)
        prev = tk.Label(w, bg=PANEL)
        prev.pack(pady=4)
        hits = []

        def search(*_a):
            hits[:] = C.find_images(q.get().strip())
            lb.delete(0, "end")
            for e in hits:
                lb.insert("end", "%s   %s" % (e["name"], "x".join(str(d) for d in e.get("dims", [])) if e.get("dims") else ""))
            if not hits:
                lb.insert("end", "(nothing found - try another word)")

        def show(_e=None):
            s = lb.curselection()
            if not s or s[0] >= len(hits):
                return
            try:
                im = tk.PhotoImage(file=hits[s[0]]["path"])
                f = max(1, im.width() // 128)
                prev.img = im.subsample(f, f)
                prev.configure(image=prev.img)
            except tk.TclError:
                prev.configure(image="")

        def use():
            s = lb.curselection()
            if s and s[0] < len(hits):
                self.v["icon_asset"].set(hits[s[0]]["name"])
            w.destroy()
        ttk.Button(top, text="Search", command=search).pack(side="left", padx=6)
        ttk.Button(top, text="Use this picture", style="Go.TButton", command=use).pack(side="right")
        lb.bind("<<ListboxSelect>>", show)
        lb.bind("<Double-1>", lambda _e: use())
        search()

    def pick_colour(self):
        if self.cur is None:
            return
        c = colorchooser.askcolor(color=self.cur.get("colour") or "#a855f7", title="Gum colour")
        if c and c[1]:
            self.v["colour"].set(c[1].lower())

    def usual_colour(self):
        if self.cur is not None:
            self.v["colour"].set(C.default_colour(self.cur))

    def auto_desc(self):
        if self.cur is None:
            return
        t = C.auto_text(self.cur)
        if t:
            self.desc.delete("1.0", "end")
            self.desc.insert("1.0", t)

    def new_gum(self):
        n = 1
        while self.gum("new_gum_%d" % n):
            n += 1
        g = dict(id="new_gum_%d" % n, name="New Gum %d" % n, description="", rarity="classic", colour=C.ACTIVATIONS["timed"]["colour"],
                 activation="timed", duration=30, effect="speed", value=25, enabled=True, icon="bw_gum_new_gum_%d.png" % n,
                 source="new (Gum Maker)")
        g["description"] = C.auto_text(g)
        self.add(g)

    def dup_gum(self):
        if self.cur is None:
            return
        g = copy.deepcopy(self.cur)
        base = g["id"] + "_copy"
        gid, n = base, 2
        while self.gum(gid):
            gid, n = "%s%d" % (base, n), n + 1
        g["id"] = gid
        g["name"] = (g["name"] + " II")[:32]
        g["icon"] = "bw_gum_%s.png" % gid
        self.add(g)

    def add(self, g):
        i = self.data["gums"].index(self.cur) + 1 if self.cur in self.data["gums"] else len(self.data["gums"])
        self.data["gums"].insert(i, g)
        self.cur = None
        self.changed()
        self.fill_list(g["id"])
        self.tree.see(g["id"])

    def del_gum(self):
        if self.cur is None:
            return
        if not messagebox.askyesno(APP, "Delete the gum '%s'?\n(Its icon file stays; Save keeps the change.)" % self.cur["name"]):
            return
        self.data["gums"].remove(self.cur)
        self.cur = None
        self.dirty = True
        self.root.title(APP + "  *")
        self.fill_list()
        if self.data["gums"]:
            self.tree.selection_set(self.data["gums"][0]["id"])

    # ------------------------------------------------------------------ save / check / write
    def save(self, quiet=False):
        try:
            C.save(self.data)
        except OSError as ex:
            messagebox.showerror(APP, "Could not save:\n%s" % ex)
            return False
        self.dirty = False
        self.root.title(APP)
        if not quiet:
            self.say("saved %s (%d gums)" % (C.GUMS_JSON, len(self.data["gums"])), "ok")
        return True

    def check_all(self):
        res = C.check_all(self.data)
        ne, nw = C.count(res, "ERROR"), C.count(res, "WARN")
        for gid, msgs in res.items():
            for lv, m in msgs:
                self.say("%-5s %-24s %s" % (lv, gid, m), "bad" if lv == "ERROR" else "warn")
        self.say("checked %d gums: %d errors, %d warnings" % (len(self.data["gums"]), ne, nw), "bad" if ne else "ok")
        self.fill_list(self.cur["id"] if self.cur else None)

    def write_mod(self):
        if self.busy:
            return
        res = C.check_all(self.data)
        if C.count(res, "ERROR"):
            self.check_all()
            messagebox.showwarning(APP, "Some gums have errors (red). Fix them first - nothing was written.")
            return
        if not self.save(quiet=True):
            return
        if self.target.get() == "BO3":
            self.write_bo3(copy.deepcopy(self.data))
            return
        self.busy = True
        self.say("Put it in the game: checks, compile proof, backup, GSC + icons...")
        data = copy.deepcopy(self.data)

        def work():
            try:
                ok, msg = C.write_to_mod(data, log=lambda s: self.q.put(("log", s)))
            except Exception as ex:  # noqa: BLE001 - shown to the user
                ok, msg = False, "failed: %s" % ex
            self.q.put(("done", (ok, msg)))
        threading.Thread(target=work, daemon=True).start()

    def write_bo3(self, data):
        """Target BO3: tools\\gum_bo3_export.py -> D:\\zm_bo7_staging\\bo3_export\\gums (GSC + GDT + icons + zone + README).
        Nothing in the BO7 mod or any BO3 map / mod is touched."""
        import contextlib
        import io
        import json
        import tempfile
        import gum_bo3_export as G3
        self.busy = True
        self.say("BO3 target: writing the Black Ops III gum pack to %s ..." % G3.DEFAULT_OUT)

        def work():
            buf = io.StringIO()
            try:
                tmp = os.path.join(tempfile.gettempdir(), "bw_gums_bo3_input.json")
                with open(tmp, "w", encoding="utf-8") as fh:
                    json.dump(data, fh)
                with contextlib.redirect_stdout(buf):
                    rc = G3.export(tmp, G3.DEFAULT_OUT)
                for ln in buf.getvalue().splitlines():
                    if not ln.startswith("RESULT "):
                        self.q.put(("log", ln))
                ok = rc == 0
                msg = ("BO3 pack written: %d gums -> %s (install steps in README.md)" % (G3.RESULT["gums"], G3.DEFAULT_OUT)
                       if ok else "BO3 pack has problems - see the log (%s)" % G3.DEFAULT_OUT)
            except Exception as ex:  # noqa: BLE001 - shown to the user
                ok, msg = False, "BO3 export failed: %s" % ex
            self.q.put(("done", (ok, msg)))
        threading.Thread(target=work, daemon=True).start()

    def pump(self):
        try:
            while True:
                kind, x = self.q.get_nowait()
                if kind == "log":
                    self.say(x, "ok" if x.startswith("OK") else ("bad" if x.startswith("FAIL") else None))
                elif kind == "done":
                    self.busy = False
                    ok, msg = x
                    self.say(msg, "ok" if ok else "bad")
                    if ok:
                        cur, self.cur = self.cur, None
                        self.fill_list(cur["id"] if cur else None)
                        self.on_pick()
                        messagebox.showinfo(APP, msg if msg.startswith("BO3") else
                                            msg + "\n\nTurn gums on in the 'Test in BO7' tab to try them.")
                    else:
                        messagebox.showerror(APP, msg)
        except queue.Empty:
            pass
        self.root.after(150, self.pump)

    def say(self, s, tag=None):
        self.log.insert("end", s + "\n", (tag,) if tag else ())
        self.log.see("end")

    # ------------------------------------------------------------------ test switch
    def t_give_values(self):
        if hasattr(self, "t_give"):
            self.t_give.configure(values=["(nothing)", "random"] + [g["id"] for g in self.data["gums"] if g.get("enabled", True)])

    def load_test(self):
        st = C.test_status()
        self.t_on.set(st["on"] == "1")
        k = st["key"] if st["key"] in "01234" and st["key"] else "4"
        self.t_key.current(int(k))
        self.t_give.set(st["give"] or "(nothing)")
        self.t_stat.configure(text="now: gums %s, key %s, at spawn: %s" % ("ON" if st["on"] == "1" else "OFF", st["key"],
                                                                         st["give"] or "nothing"))

    def apply_test(self):
        give = self.t_give.get()
        give = "" if give in ("", "(nothing)") else give
        msg = C.test_set(self.t_on.get(), self.t_key.get().split(" ")[0], give)
        self.say(msg, "ok")
        self.load_test()

    def test_selected(self):
        if self.cur is None:
            return
        self.t_on.set(True)
        if self.t_key.get().startswith("0"):
            self.t_key.current(4)
        self.t_give.set(self.cur["id"])
        self.apply_test()

    def close(self):
        if self.dirty:
            a = messagebox.askyesnocancel(APP, "Save your changes before closing?")
            if a is None:
                return
            if a and not self.save():
                return
        self.root.destroy()


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
