"""Blackwing Relic Maker - make and edit Blackwing Station RELICS (BO3 relics / holocrons / curses: BO6/BO7-style
difficulty modifiers) for BO7 (Kronos) without commands or code. Double-click (or: py -3 relic_maker.pyw).
main pc helper RELIC MAKER, 11-29.

Edits data\\relics\\relics.json. "Write to mod" (tools\\relic_maker_core.py, run with a Python that has lupa) checks
everything (Lua in lupa, GSC compile with acts, no literal zero), backs up to <backups>\\<MMDD_HHMM>_relicmaker\\
and writes scripts\\zm_blackwing_relics.gsc (OFF until switched) + the picker Lua (data\\relics\\build).
"Test in BO7: ON" puts the picker rows into the mod and the switch file; "OFF" takes both out. It never starts the game.
Tkinter only (Python standard library).
"""
import json
import os
import queue
import re
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import messagebox, ttk

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE) if HERE not in sys.path else None
import bw_paths  # noqa: E402  PORTABLE TOOLS 11-30: folders come from the shared config
sys.path.insert(0, HERE)
import relic_maker_core as C  # noqa: E402

APP = "Blackwing Relic Maker"
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
PY_CANDIDATES = bw_paths.python312_candidates(isolated=True)

BG = "#1b1f27"
PANEL = "#242a35"
FG = "#e8edf5"
DIM = "#9aa5b8"
ACCENT = "#38bdf8"
GOOD = "#4ade80"
WARN = "#fbbf24"
BAD = "#f87171"
TIER_RGB = {0: "#7dd3fc", 1: "#72c6e3", 2: "#c2a0fb", 3: "#ff8188"}
OWNER_LABEL = {"relic_maker": "Relic Maker (this tool's GSC)", "holocrons": "Cursed Holocrons GSC (read only)",
               "modes": "F7 relics in modes GSC (read only)"}
UNLOCK_LABEL = {"challenge": "Challenge", "ee_step": "Easter egg step", "trial": "Cursed trial", "free": "Always free"}


def lupa_here():
    try:
        import lupa  # noqa: F401
        return True
    except ImportError:
        return False


def find_py():
    """["inproc"] when this Python (or the packaged exe) has lupa, else another Python that has it"""
    if lupa_here():
        return ["inproc"]
    for c in PY_CANDIDATES:
        if c[0].lower().endswith(".exe") and not os.path.isfile(c[0]):
            continue
        try:
            r = subprocess.run(c + ["-c", "import lupa"], capture_output=True, timeout=30, creationflags=NOWIN)
            if r.returncode == 0:
                return c
        except (OSError, subprocess.SubprocessError):
            continue
    return None


class App:
    def __init__(self, root):
        self.root = root
        root.title(APP)
        root.configure(bg=BG)
        root.geometry("1280x800")
        root.minsize(1050, 650)
        ico = os.path.join(HERE, "relic_maker.ico")
        if os.path.isfile(ico):
            try:
                root.iconbitmap(ico)
            except tk.TclError:
                pass
        st = ttk.Style()
        try:
            st.theme_use("clam")
        except tk.TclError:
            pass
        st.configure(".", background=BG, foreground=FG, fieldbackground=PANEL)
        st.configure("TLabel", background=BG, foreground=FG)
        st.configure("Dim.TLabel", background=BG, foreground=DIM)
        st.configure("TButton", background=PANEL, foreground=FG)
        st.configure("Accent.TButton", background="#0e7490", foreground="white")
        st.configure("Treeview", background=PANEL, foreground=FG, fieldbackground=PANEL, rowheight=22)
        st.configure("Treeview.Heading", background="#2f3746", foreground=FG)
        st.configure("TCombobox", fieldbackground=PANEL, foreground=FG)
        st.configure("TCheckbutton", background=BG, foreground=FG)
        self.q = queue.Queue()
        self.busy = False
        self.dirty = False
        self.cur = None
        self.py = None
        self.ee = C.ee_steps()
        self.load_data()
        self.build_ui()
        self.refresh_list()
        self.update_switch_label()
        threading.Thread(target=self._find_py, daemon=True).start()
        root.after(100, self.pump)
        root.protocol("WM_DELETE_WINDOW", self.on_close)

    # ------------------------------------------------------------------ data
    def load_data(self):
        if not os.path.isfile(C.RELICS_JSON):
            D = C.seed()
            C.save(D)
        self.D = C.load()

    def _find_py(self):
        self.py = find_py()
        self.q.put(("log", "checks will use: " + (" ".join(self.py) if self.py else "NO Python with lupa found")))

    # ------------------------------------------------------------------ UI
    def build_ui(self):
        top = tk.Frame(self.root, bg=BG)
        top.pack(fill="x", padx=10, pady=(10, 4))
        tk.Label(top, text="RELIC MAKER", bg=BG, fg=ACCENT, font=("Segoe UI", 16, "bold")).pack(side="left")
        tk.Label(top, text="  relics = difficulty modifiers you equip (harder = more points, easier = Blessing)",
                 bg=BG, fg=DIM, font=("Segoe UI", 10)).pack(side="left")
        self.sw_lbl = tk.Label(top, text="", bg=BG, fg=WARN, font=("Segoe UI", 10, "bold"))
        self.sw_lbl.pack(side="right")

        bar = tk.Frame(self.root, bg=BG)
        bar.pack(fill="x", padx=10, pady=4)
        for txt, cmd, sty in (("New relic", self.new_relic, "TButton"), ("Duplicate", self.dup_relic, "TButton"),
                              ("Delete", self.del_relic, "TButton"), ("Save", self.save, "TButton"),
                              ("Check (change nothing)", lambda: self.run_core("--check"), "TButton"),
                              ("Write to mod", lambda: self.run_core("--write"), "Accent.TButton"),
                              ("Test in BO7: ON", lambda: self.run_core("on"), "TButton"),
                              ("Test in BO7: OFF", lambda: self.run_core("off"), "TButton")):
            ttk.Button(bar, text=txt, command=cmd, style=sty).pack(side="left", padx=3)

        body = tk.PanedWindow(self.root, orient="horizontal", bg=BG, sashwidth=6)
        body.pack(fill="both", expand=True, padx=10, pady=4)

        left = tk.Frame(body, bg=BG)
        flt = tk.Frame(left, bg=BG)
        flt.pack(fill="x")
        tk.Label(flt, text="Search", bg=BG, fg=DIM).pack(side="left")
        self.search = tk.StringVar()
        self.search.trace_add("write", lambda *_: self.refresh_list())
        tk.Entry(flt, textvariable=self.search, bg=PANEL, fg=FG, insertbackground=FG, width=18).pack(side="left", padx=4)
        tk.Label(flt, text="Map", bg=BG, fg=DIM).pack(side="left")
        self.map_f = ttk.Combobox(flt, state="readonly", width=24)
        self.map_f.pack(side="left", padx=4)
        self.map_f.bind("<<ComboboxSelected>>", lambda e: self.refresh_list())
        self.tree = ttk.Treeview(left, columns=("name", "map", "tier", "effect", "who"), show="headings", selectmode="browse")
        for c, w, t in (("name", 170, "Relic"), ("map", 130, "Map"), ("tier", 70, "Tier"), ("effect", 190, "Effect"),
                        ("who", 80, "Applied by")):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor="w")
        sb = ttk.Scrollbar(left, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True, pady=4)
        sb.pack(side="left", fill="y", pady=4)
        self.tree.bind("<<TreeviewSelect>>", self.on_pick)
        for t, col in TIER_RGB.items():
            self.tree.tag_configure("t%d" % t, foreground=col)
        self.tree.tag_configure("ro", foreground=DIM)
        body.add(left, minsize=560)

        right = tk.Frame(body, bg=BG)
        body.add(right, minsize=430)
        self.form = tk.Frame(right, bg=BG)
        self.form.pack(fill="x")
        self.v = {}
        self.ro_combos = []

        def row(r, label, widget):
            tk.Label(self.form, text=label, bg=BG, fg=DIM, anchor="e", width=16).grid(row=r, column=0, sticky="e", pady=2)
            widget.grid(row=r, column=1, sticky="we", pady=2, padx=4)

        self.form.columnconfigure(1, weight=1)

        def entry(key):
            self.v[key] = tk.StringVar()
            e = tk.Entry(self.form, textvariable=self.v[key], bg=PANEL, fg=FG, insertbackground=FG)
            self.v[key].trace_add("write", lambda *_: self.edited())
            return e

        def combo(key, values, width=None):
            self.v[key] = tk.StringVar()
            cb = ttk.Combobox(self.form, textvariable=self.v[key], values=values, state="readonly")
            self.ro_combos.append(cb)
            cb.bind("<<ComboboxSelected>>", lambda e: self.edited())
            return cb

        row(0, "Id", entry("id"))
        row(1, "Name", entry("name"))
        self.map_cb = ttk.Combobox(self.form, values=[])
        self.v["map"] = tk.StringVar()
        self.map_cb.configure(textvariable=self.v["map"])
        self.v["map"].trace_add("write", lambda *_: self.edited())
        row(2, "Map", self.map_cb)
        row(3, "Tier", combo("tier", ["0  Blessing (easier)", "1  Grim", "2  Sinister", "3  Wicked"]))
        row(4, "Description", entry("description"))
        row(5, "Unlock type", combo("utype", [UNLOCK_LABEL[k] for k in C.UNLOCK_TYPES]))
        row(6, "Unlock text", entry("utext"))
        self.ee_cb = ttk.Combobox(self.form, values=[""] + ["%s  |  %s" % s for s in self.ee])
        self.v["ee"] = tk.StringVar()
        self.ee_cb.configure(textvariable=self.v["ee"])
        self.v["ee"].trace_add("write", lambda *_: self.edited())
        row(7, "EE Maker step", self.ee_cb)
        self.ee_note = tk.Label(self.form, bg=BG, fg=DIM, anchor="w",
                                text=("%d steps from data\\ee" % len(self.ee)) if self.ee else
                                "data\\ee not made yet (EE Maker): type a step id, it is checked once it exists")
        self.ee_note.grid(row=8, column=1, sticky="w")
        self.eff_keys = list(C.EFFECTS)
        row(9, "Effect", combo("etype", ["%s  -  %s" % (k, C.EFFECTS[k]["label"]) for k in self.eff_keys]))
        row(10, "Effect value", entry("evalue"))
        self.eff_help = tk.Label(self.form, bg=BG, fg=DIM, anchor="w", justify="left", wraplength=420)
        self.eff_help.grid(row=11, column=1, sticky="w")
        icons = sorted(n for n in C.image_names() if n.startswith("bw_holo_") or n.startswith("bw_tier_"))
        self.v["icon"] = tk.StringVar()
        ic = ttk.Combobox(self.form, textvariable=self.v["icon"], values=icons)
        self.v["icon"].trace_add("write", lambda *_: self.edited())
        row(12, "Icon (image)", ic)
        row(13, "Applied by", combo("owner", [OWNER_LABEL[k] for k in C.OWNERS]))
        self.v["enabled"] = tk.BooleanVar(value=True)
        ttk.Checkbutton(self.form, text="In the game (unticked = kept in the list only)", variable=self.v["enabled"],
                        command=self.edited).grid(row=14, column=1, sticky="w")
        row(15, "Video status", combo("vstatus", ["later", "script written", "recorded", "uploaded"]))
        row(16, "Video note", entry("vnote"))
        tk.Label(self.form, text="Video = how-to-unlock video in the owner's voice (later).", bg=BG, fg=DIM
                 ).grid(row=17, column=1, sticky="w")
        self.prev = tk.Label(right, bg=PANEL, fg=FG, anchor="nw", justify="left", wraplength=470,
                             font=("Segoe UI", 10), padx=8, pady=6)
        self.prev.pack(fill="x", pady=6)
        self.log = tk.Text(right, height=10, bg="#11151c", fg=FG, insertbackground=FG, font=("Consolas", 9), wrap="word")
        self.log.pack(fill="both", expand=True)
        for t, c in (("PASS", GOOD), ("FAIL", BAD), ("note", WARN)):
            self.log.tag_configure(t, foreground=c)
        self.say("Data: " + C.RELICS_JSON)
        self.say("%d relics. Pick one on the left to edit it; Save, then Write to mod." % len(self.D["relics"]))
        self.set_form_state(False)

    # ------------------------------------------------------------------ list
    def maps(self):
        out = []
        for r in self.D["relics"]:
            if r.get("map") and r["map"] not in out:
                out.append(r["map"])
        return out

    def refresh_list(self):
        ms = self.maps()
        self.map_f.configure(values=["(every map)"] + ms)
        if not self.map_f.get():
            self.map_f.set("(every map)")
        self.map_cb.configure(values=ms)
        want_map = self.map_f.get()
        s = self.search.get().strip().lower()
        sel = self.cur
        self.tree.delete(*self.tree.get_children())
        for i, r in enumerate(self.D["relics"]):
            if want_map not in ("", "(every map)") and r.get("map") != want_map:
                continue
            if s and s not in json.dumps(r).lower():
                continue
            e = r.get("effect") or {}
            v = e.get("value")
            eff = e.get("type", "") + ("" if v in (None, 1) else " %s" % v)
            if not C.EFFECTS.get(e.get("type"), {}).get("gsc"):
                eff += " (preview)"
            who = {"relic_maker": "this tool", "holocrons": "holocrons", "modes": "F7 relics"}.get(r.get("owner"), "?")
            tags = ("t%d" % r.get("points", 1),) if r.get("owner") == "relic_maker" else ("ro",)
            name = r.get("name", "") + ("" if r.get("enabled", True) else "  [not in game]")
            self.tree.insert("", "end", iid=str(i), values=(name, r.get("map", ""), C.TIERS.get(r.get("points"), "?"),
                                                            eff, who), tags=tags)
        if sel is not None and self.tree.exists(str(sel)):
            self.tree.selection_set(str(sel))
            self.tree.see(str(sel))

    def on_pick(self, _e=None):
        s = self.tree.selection()
        if not s:
            return
        i = int(s[0])
        if i == self.cur:
            return
        if self.cur is not None and not self.apply_form():
            self.tree.selection_set(str(self.cur))
            return
        self.cur = i
        self.fill_form(self.D["relics"][i])

    # ------------------------------------------------------------------ form
    def set_form_state(self, on):
        for w in self.form.winfo_children():
            try:
                w.configure(state=("normal" if on else "disabled"))
            except tk.TclError:
                pass
        if on:
            for w in self.ro_combos:
                w.configure(state="readonly")

    def fill_form(self, r):
        self.filling = True
        self.set_form_state(True)
        u = r.get("unlock") or {}
        e = r.get("effect") or {}
        vd = r.get("video") or {}
        self.v["id"].set(r.get("id", ""))
        self.v["name"].set(r.get("name", ""))
        self.v["map"].set(r.get("map", ""))
        self.v["tier"].set(["0  Blessing (easier)", "1  Grim", "2  Sinister", "3  Wicked"][r.get("points", 1)])
        self.v["description"].set(r.get("description", ""))
        self.v["utype"].set(UNLOCK_LABEL.get(u.get("type"), "Challenge"))
        self.v["utext"].set(u.get("text", ""))
        sid = u.get("ee_step", "")
        lab = next(("%s  |  %s" % s for s in self.ee if s[0] == sid), sid)
        self.v["ee"].set(lab)
        k = e.get("type", "custom")
        self.v["etype"].set("%s  -  %s" % (k, C.EFFECTS.get(k, {}).get("label", "")))
        self.v["evalue"].set("" if e.get("value") is None else str(e.get("value")))
        self.v["icon"].set(r.get("icon", ""))
        self.v["owner"].set(OWNER_LABEL.get(r.get("owner"), OWNER_LABEL["relic_maker"]))
        self.v["enabled"].set(bool(r.get("enabled", True)))
        self.v["vstatus"].set(vd.get("status", "later"))
        self.v["vnote"].set(vd.get("note", ""))
        self.filling = False
        self.show_preview(r)

    def form_relic(self):
        """the form as a relic dict, or raise ValueError"""
        old = self.D["relics"][self.cur]
        k = self.v["etype"].get().split("  -  ")[0].strip()
        spec = C.EFFECTS.get(k, {})
        raw = self.v["evalue"].get().strip()
        if spec.get("value") == "flag":
            val = 1
        elif spec.get("value") == "none":
            val = None
        else:
            try:
                val = float(raw)
            except ValueError:
                raise ValueError("Effect value must be a number for %s" % k)
            if spec.get("value") in ("int", "pct"):
                val = int(round(val))
        utype = next((a for a, b in UNLOCK_LABEL.items() if b == self.v["utype"].get()), "challenge")
        owner = next((a for a, b in OWNER_LABEL.items() if b == self.v["owner"].get()), "relic_maker")
        r = dict(old)
        r.update(id=self.v["id"].get().strip(), name=self.v["name"].get().strip(), map=self.v["map"].get().strip(),
                 points=int(self.v["tier"].get()[:1] or 1), description=self.v["description"].get().strip(),
                 unlock=dict(type=utype, text=self.v["utext"].get().strip(),
                             ee_step=self.v["ee"].get().split("  |  ")[0].strip()),
                 effect=dict(type=k, value=val), icon=self.v["icon"].get().strip(), owner=owner,
                 enabled=bool(self.v["enabled"].get()),
                 video=dict(old.get("video") or {}, status=self.v["vstatus"].get() or "later", voice="owner",
                            note=self.v["vnote"].get().strip()))
        return r

    def edited(self):
        if getattr(self, "filling", False) or self.cur is None:
            return
        k = self.v["etype"].get().split("  -  ")[0].strip()
        spec = C.EFFECTS.get(k, {})
        kind = spec.get("value")
        rng = {"flag": "value 1 (on)", "mult": "a multiplier 0.05..5", "pct": "a percent 1..90", "none": "no value",
               "int": "a whole number %s..%s" % (spec.get("lo"), spec.get("hi"))}.get(kind, "")
        self.eff_help.configure(text=("%s. Value: %s. %s" % (spec.get("help", ""), rng,
                                      "" if spec.get("gsc") else "PREVIEW ONLY: no GSC effect yet.")).strip(". "))
        self.dirty = True
        try:
            self.show_preview(self.form_relic())
        except ValueError:
            pass

    def show_preview(self, r):
        e = r.get("effect") or {}
        spec = C.EFFECTS.get(e.get("type"), {})
        tier = C.TIERS.get(r.get("points"), "?")
        u = r.get("unlock") or {}
        lines = ["%s   [%s%s]   %s" % (r.get("name", "").upper(), tier,
                                        (" +%d" % r["points"]) if r.get("points") else "", r.get("map", "")),
                 r.get("description", ""),
                 "Unlock (%s): %s%s" % (UNLOCK_LABEL.get(u.get("type"), "?"), u.get("text", ""),
                                        ("   EE step " + u["ee_step"]) if u.get("ee_step") else ""),
                 "Equipped: %s = %s%s" % (e.get("type"), e.get("value"),
                                          "" if spec.get("gsc") else "  (preview only)"),
                 "In game: Settings > BLACKWING STATION: RELICS - %s > dvar bw_rm_%s" % (r.get("map", "").upper(), r.get("id"))
                 if r.get("owner") == "relic_maker" else "Applied by another GSC: " + OWNER_LABEL.get(r.get("owner"), "?")]
        self.prev.configure(text="\n".join(lines), fg=TIER_RGB.get(r.get("points"), FG))

    def apply_form(self, quiet=False):
        if self.cur is None:
            return True
        try:
            r = self.form_relic()
        except ValueError as ex:
            if not quiet:
                messagebox.showerror(APP, str(ex))
            return False
        self.D["relics"][self.cur] = r
        return True

    # ------------------------------------------------------------------ actions
    def new_relic(self):
        if not self.apply_form():
            return
        n = 1
        while any(r["id"] == "new_relic_%d" % n for r in self.D["relics"]):
            n += 1
        self.D["relics"].append(dict(
            id="new_relic_%d" % n, name="New Relic %d" % n, map=self.map_cb.get() or "Blackwing Station", points=1,
            description="Zombies take 10% less damage",
            unlock=dict(type="challenge", text="Reach round 10", ee_step=""),
            effect=dict(type="zombie_damage_mult", value=0.9), icon="bw_holo_charm", owner="relic_maker", enabled=True,
            video=dict(status="later", voice="owner", note="")))
        self.cur = None
        self.dirty = True
        self.refresh_list()
        i = len(self.D["relics"]) - 1
        if self.tree.exists(str(i)):
            self.tree.selection_set(str(i))
            self.tree.see(str(i))
        else:
            self.cur = i
            self.fill_form(self.D["relics"][i])

    def dup_relic(self):
        if self.cur is None or not self.apply_form():
            return
        r = json.loads(json.dumps(self.D["relics"][self.cur]))
        base = r["id"][:26]
        n = 2
        while any(x["id"] == "%s_%d" % (base, n) for x in self.D["relics"]):
            n += 1
        r["id"] = "%s_%d" % (base, n)
        r["name"] += " %d" % n
        r["owner"] = "relic_maker"
        self.D["relics"].insert(self.cur + 1, r)
        self.cur = None
        self.dirty = True
        self.refresh_list()

    def del_relic(self):
        if self.cur is None:
            return
        r = self.D["relics"][self.cur]
        if r.get("owner") != "relic_maker":
            messagebox.showinfo(APP, "This one belongs to another script (%s). Untick 'In the game' instead."
                                % OWNER_LABEL.get(r.get("owner")))
            return
        if not messagebox.askyesno(APP, "Delete relic %s?" % r.get("name")):
            return
        del self.D["relics"][self.cur]
        self.cur = None
        self.dirty = True
        self.set_form_state(False)
        self.refresh_list()

    def save(self, quiet=False):
        if not self.apply_form():
            return False
        errs, warns = C.validate(self.D)
        if errs:
            self.say("FAIL  not saved: " + "; ".join(errs[:5]))
            if not quiet:
                messagebox.showerror(APP, "Not saved:\n\n" + "\n".join(errs[:10]))
            return False
        C.save(self.D)
        self.dirty = False
        self.refresh_list()
        self.say("saved %s (%d relics, %d notes)" % (C.RELICS_JSON, len(self.D["relics"]), len(warns)))
        return True

    def run_core(self, cmd):
        if self.busy:
            return
        if cmd in ("--check", "--write") and not self.save(quiet=False):
            return
        if cmd in ("--check", "--write") and not self.py:
            messagebox.showerror(APP, "The checks need a Python 3.12 with lupa. None was found: set it in Settings > Paths.")
            return
        if cmd == "on" and not messagebox.askyesno(APP, "Switch the Relic Maker ON for the next BO7 match load?\n\n"
                                                         "The picker rows go into BO7 Settings and equipped relics work."):
            return
        self.busy = True
        py = self.py or ["inproc"]
        self.say("---- " + {"--check": "Check", "--write": "Write to mod", "on": "Test in BO7: ON",
                            "off": "Test in BO7: OFF"}[cmd])

        def work_inproc():
            try:
                if cmd in ("on", "off"):
                    ok, msg = C.switch(cmd == "on")
                    self.q.put(("log", ("PASS  " if ok else "FAIL  ") + msg))
                    for ln in C.status_text().splitlines():
                        self.q.put(("log", ln))
                    self.q.put(("done", 0 if ok else 1))
                    return
                R = C.build(C.load(), apply=(cmd == "--write"), say=lambda t: self.q.put(("log", t)))
                if R.get("backup"):
                    self.q.put(("log", "backup: " + R["backup"]))
                self.q.put(("done", 0 if R["ok"] else 1))
            except Exception as ex:  # noqa: BLE001
                self.q.put(("log", "FAIL  %s" % ex))
                self.q.put(("done", 1))

        def work():
            if cmd in ("on", "off") or py == ["inproc"]:
                work_inproc()
                return
            try:
                p = subprocess.Popen(py + [os.path.join(HERE, "relic_maker_core.py"), cmd], stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, text=True, errors="replace", creationflags=NOWIN,
                                     cwd=HERE)
                for ln in p.stdout:
                    self.q.put(("log", ln.rstrip()))
                p.wait()
                self.q.put(("done", p.returncode))
            except OSError as ex:
                self.q.put(("log", "FAIL  could not run: %s" % ex))
                self.q.put(("done", 1))
        threading.Thread(target=work, daemon=True).start()

    def update_switch_label(self):
        s = C.switch_state()
        self.sw_lbl.configure(text="Test in BO7: " + ("ON" if s["store"] else "OFF") +
                              ("" if s["gsc"] else "   (GSC not written yet)"), fg=GOOD if s["store"] else WARN)

    # ------------------------------------------------------------------ log
    def say(self, text):
        tag = "PASS" if text.startswith("PASS") else "FAIL" if text.startswith("FAIL") else \
            "note" if text.startswith("note") or text.startswith("SKIP") else None
        self.log.insert("end", text + "\n", (tag,) if tag else ())
        self.log.see("end")

    def pump(self):
        try:
            while True:
                kind, val = self.q.get_nowait()
                if kind == "log":
                    self.say(val)
                elif kind == "done":
                    self.busy = False
                    self.say("---- " + ("done" if val == 0 else "FAILED (nothing in the mod was changed by a failed check)"))
                    self.update_switch_label()
        except queue.Empty:
            pass
        self.root.after(100, self.pump)

    def on_close(self):
        if self.dirty and self.cur is not None:
            self.apply_form(quiet=True)
        if self.dirty and messagebox.askyesno(APP, "Save your changes to relics.json first?"):
            if not self.save():
                return
        self.root.destroy()


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
