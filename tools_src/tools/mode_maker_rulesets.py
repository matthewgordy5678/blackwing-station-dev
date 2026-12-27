"""Mode Maker window: the RULE SETS tab (12-01). Edits data\\modes\\rulesets.json with the building blocks of
tools\\mode_blocks.py: a list of rule sets on the left; on the right the Select Match card and one page per block
(Economy, Shop, Boss waves, Pick 1 of 3, Meta) whose fields and lists come from mode_blocks.FIELDS / LISTS (data, so a
new field there shows up here by itself), a round-by-round Preview, Checks, and "Write STAGED mod" (mode_blocks.py
stage: D:\\zm_bo7_staging\\mode_maker, never the live mod). Tkinter only.
"""
import copy
import json
import os
import tkinter as tk
from tkinter import messagebox, ttk

import mode_blocks as MBK
import mode_extinction as EXT

BG = "#1b1f27"
PANEL = "#242a35"
FG = "#e8edf5"
DIM = "#9aa5b8"
GOOD = "#4ade80"
WARN = "#fbbf24"
BAD = "#f87171"


def _to_value(kind, s):
    if kind == "int":
        try:
            return int(str(s).strip())
        except ValueError:
            return str(s).strip()
    return s


def _word(s):
    return (s or "").strip().split("  ")[0].strip()


class ListEditor(ttk.Frame):
    """a table of rows (shop items / pick pool / meta upgrades) + an edit line under it"""

    def __init__(self, parent, cols, on_change):
        super().__init__(parent)
        self.cols = cols
        self.rows = []
        self.on_change = on_change
        self.tree = ttk.Treeview(self, columns=[c[0] for c in cols], show="headings", height=8, selectmode="browse")
        for key, label, kind, extra in cols:
            self.tree.heading(key, text=label)
            self.tree.column(key, width=170 if key in ("name", "stat") else 80, anchor="w")
        self.tree.pack(fill="x")
        self.tree.bind("<<TreeviewSelect>>", self.picked)
        ed = ttk.Frame(self)
        ed.pack(fill="x", pady=4)
        self.vars = {}
        for i, (key, label, kind, extra) in enumerate(cols):
            ttk.Label(ed, text=label, style="Dim.TLabel").grid(row=0, column=i, sticky="w", padx=2)
            v = tk.StringVar()
            if kind == "choice":
                w = ttk.Combobox(ed, textvariable=v, width=14, state="readonly",
                                 values=["%s  %s" % c for c in extra])
            elif kind == "stat":
                w = ttk.Combobox(ed, textvariable=v, width=20, state="readonly",
                                 values=["%s  %s%s" % (k, s["label"], "" if s["gsc"] else "  (GSC can't yet)")
                                         for k, s in MBK.STATS.items()])
            else:
                w = ttk.Entry(ed, textvariable=v, width=22 if key == "name" else 9)
            w.grid(row=1, column=i, sticky="w", padx=2)
            self.vars[key] = v
        bar = ttk.Frame(self)
        bar.pack(fill="x")
        ttk.Button(bar, text="Add row", command=self.add).pack(side="left")
        ttk.Button(bar, text="Update selected", command=self.update).pack(side="left", padx=4)
        ttk.Button(bar, text="Remove", command=self.remove).pack(side="left")
        ttk.Button(bar, text="Up", command=lambda: self.move(-1)).pack(side="left", padx=4)
        ttk.Button(bar, text="Down", command=lambda: self.move(1)).pack(side="left")

    def set_rows(self, rows):
        self.rows = rows
        self.refresh()

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        for i, r in enumerate(self.rows):
            self.tree.insert("", "end", iid=str(i), values=[r.get(c[0], "") for c in self.cols])

    def sel(self):
        s = self.tree.selection()
        return int(s[0]) if s else None

    def picked(self, e=None):
        i = self.sel()
        if i is None:
            return
        r = self.rows[i]
        for key, label, kind, extra in self.cols:
            v = r.get(key, "")
            if kind == "choice":
                m = [c for c in extra if c[0] == v]
                v = "%s  %s" % m[0] if m else v
            elif kind == "stat" and v in MBK.STATS:
                s = MBK.STATS[v]
                v = "%s  %s%s" % (v, s["label"], "" if s["gsc"] else "  (GSC can't yet)")
            self.vars[key].set(str(v))

    def read(self):
        out = {}
        for key, label, kind, extra in self.cols:
            raw = self.vars[key].get()
            out[key] = _word(raw) if kind in ("choice", "stat") else _to_value(kind, raw.strip())
        return out

    def add(self):
        r = self.read()
        if not r.get("id"):
            r["id"] = "row%d" % (len(self.rows) + 1)
        self.rows.append(r)
        self.refresh()
        self.on_change()

    def update(self):
        i = self.sel()
        if i is None:
            return
        self.rows[i].update(self.read())
        self.refresh()
        self.tree.selection_set(str(i))
        self.on_change()

    def remove(self):
        i = self.sel()
        if i is None:
            return
        del self.rows[i]
        self.refresh()
        self.on_change()

    def move(self, d):
        i = self.sel()
        if i is None or not 0 <= i + d < len(self.rows):
            return
        self.rows[i], self.rows[i + d] = self.rows[i + d], self.rows[i]
        self.refresh()
        self.tree.selection_set(str(i + d))
        self.on_change()


class RuleSetsTab:
    def __init__(self, app, notebook):
        self.app = app
        self.data = MBK.load_rulesets()
        self.saved = self.sig()
        self.enemies = MBK.load_enemies()
        self.cur = None
        self.filling = False
        f = ttk.Frame(notebook, padding=8)
        notebook.add(f, text="Rule sets")
        self.tab = f
        ttk.Label(f, text="RULE SETS: new ways to play built from blocks (economy, shop, boss waves, pick 1 of 3, "
                          "meta). Saved in data\\modes\\rulesets.json. 'Write STAGED mod' builds into "
                          "D:\\zm_bo7_staging\\mode_maker (never the live mod); 'ship' puts a rule set into the "
                          "normal Write to mod.", style="Dim.TLabel", wraplength=1000, justify="left").pack(anchor="w")
        body = ttk.Frame(f)
        body.pack(fill="both", expand=True, pady=4)
        left = ttk.Frame(body)
        left.pack(side="left", fill="y")
        self.lb = tk.Listbox(left, width=24, height=18, bg=PANEL, fg=FG, selectbackground="#2f5f8a",
                             exportselection=False, bd=0, highlightthickness=0)
        self.lb.pack(fill="y", expand=True)
        self.lb.bind("<<ListboxSelect>>", self.on_pick)
        for txt, cmd in (("Import Game Mode", self.import_game_mode), ("New rule set", self.new), ("Copy", self.copy), ("Remove", self.remove),
                         ("Add the Bullet Bank example", self.example)):
            ttk.Button(left, text=txt, command=cmd).pack(fill="x", pady=1)
        right = ttk.Frame(body)
        right.pack(side="left", fill="both", expand=True, padx=(10, 0))
        self.nb = ttk.Notebook(right)
        self.nb.pack(fill="both", expand=True)
        self.vars = {}
        self.lists = {}
        self.build_card()
        for b in MBK.BLOCKS:
            self.build_block(b)
        self.build_extinction()
        self.build_preview()
        self.build_checks()
        self.nb.bind("<<NotebookTabChanged>>", self.sub_tab)
        bar = ttk.Frame(f)
        bar.pack(fill="x")
        self.status = ttk.Label(bar, text="", style="Dim.TLabel")
        self.status.pack(side="left")
        ttk.Button(bar, text="Write STAGED mod", style="Accent.TButton", command=self.stage).pack(side="right")
        ttk.Button(bar, text="Save rule sets", command=self.save).pack(side="right", padx=6)
        ttk.Button(bar, text="Check", command=lambda: (self.nb.select(self.chk_tab), self.fill_checks())).pack(
            side="right")
        self.refresh_list()
        if self.data["rulesets"]:
            self.select(0)
        else:
            self.update_status()

    # ------------------------------------------------------------------ data
    def sig(self):
        return json.dumps(self.data.get("rulesets"), sort_keys=True)

    def changed(self):
        return self.sig() != self.saved

    def rs(self):
        rl = self.data["rulesets"]
        return rl[self.cur] if self.cur is not None and self.cur < len(rl) else None

    def refresh_list(self):
        probs = MBK.validate_all(self.data, self.enemies)
        self.lb.delete(0, "end")
        for i, r in enumerate(self.data["rulesets"]):
            e = len([p for p in probs if p[0] == "ERROR" and p[1].startswith(r.get("id", "?") + "/")])
            self.lb.insert("end", "%s%s%s" % (r.get("name", r.get("id")), "  [ship]" if r.get("ship") else "",
                                              "  (%d errors)" % e if e else ""))
            self.lb.itemconfig(i, fg=BAD if e else FG)
        if self.cur is not None and self.cur < self.lb.size():
            self.lb.selection_set(self.cur)

    def on_pick(self, e=None):
        s = self.lb.curselection()
        if s and s[0] != self.cur:
            self.select(s[0])

    def select(self, i):
        self.cur = i
        self.lb.selection_clear(0, "end")
        self.lb.selection_set(i)
        self.fill()

    def ids(self):
        return {r.get("id") for r in self.data["rulesets"]}

    def free_id(self, base):
        rid, n = base, 2
        while rid in self.ids() or rid in {m["id"] for m in self.app.data["modes"]}:
            rid = "%s_%d" % (base, n)
            n += 1
        return rid

    def import_game_mode(self):
        from tkinter import filedialog
        import bw_mode_import
        path = filedialog.askopenfilename(parent=self.tab, title="Import mode rules from any game",
            filetypes=[("Mode settings", "*.json *.ini *.cfg")])
        if not path:
            return
        try:
            rs, notes = bw_mode_import.convert(path, self.free_id)
        except (OSError, ValueError, RecursionError) as exc:
            messagebox.showerror("Cannot import mode", str(exc)[:600], parent=self.tab)
            return
        text = rs["name"] + "\n\n" + "\n".join(notes)
        text += "\n\nCreate an editable draft? Stock payouts remain active. Scripts and AI are excluded. Nothing is installed."
        if messagebox.askokcancel("Review imported mode", text, parent=self.tab):
            self.data["rulesets"].append(rs)
            self.refresh_list()
            self.select(len(self.data["rulesets"]) - 1)

    def new(self):
        rid = self.free_id("ruleset")
        self.data["rulesets"].append(MBK.new_ruleset(rid, "New Rule Set"))
        self.refresh_list()
        self.select(len(self.data["rulesets"]) - 1)

    def copy(self):
        r = self.rs()
        if not r:
            return
        c = copy.deepcopy(r)
        c["id"] = self.free_id(r["id"][:20])
        c["name"] = (r["name"] + " copy")[:32]
        c["ship"] = False
        self.data["rulesets"].append(c)
        self.refresh_list()
        self.select(len(self.data["rulesets"]) - 1)

    def remove(self):
        r = self.rs()
        if not r or not messagebox.askyesno("Rule sets", "Remove the rule set '%s'?" % r.get("name")):
            return
        del self.data["rulesets"][self.cur]
        self.cur = 0 if self.data["rulesets"] else None
        self.refresh_list()
        if self.cur is not None:
            self.select(0)

    def example(self):
        bb = MBK.bullet_bank()
        if "bullet_bank" in self.ids():
            if not messagebox.askyesno("Rule sets", "Bullet Bank is already in the list. Put the example values back?"):
                return
            self.data["rulesets"] = [r for r in self.data["rulesets"] if r.get("id") != "bullet_bank"]
        self.data["rulesets"].append(bb)
        self.refresh_list()
        self.select(len(self.data["rulesets"]) - 1)

    # ------------------------------------------------------------------ pages
    def field_row(self, parent, r, store_key, key, label, kind, extra):
        ttk.Label(parent, text=label).grid(row=r, column=0, sticky="w", pady=2, padx=(0, 8))
        if kind == "bool":
            v = tk.BooleanVar()
            w = ttk.Checkbutton(parent, variable=v)
        elif kind == "choice":
            v = tk.StringVar()
            w = ttk.Combobox(parent, textvariable=v, state="readonly", width=44,
                             values=["%s  %s" % c for c in extra])
        else:
            v = tk.StringVar()
            w = ttk.Entry(parent, textvariable=v, width=46 if kind == "text" else 12)
        w.grid(row=r, column=1, sticky="w")
        rng = "%s..%s" % extra if kind == "int" else ""
        ttk.Label(parent, text=rng, style="Dim.TLabel").grid(row=r, column=2, sticky="w", padx=6)
        self.vars[(store_key, key)] = (v, kind, extra)
        v.trace_add("write", lambda *a: self.form_changed())

    def build_card(self):
        f = ttk.Frame(self.nb, padding=10)
        self.nb.add(f, text="Card")
        r = 0
        for key, label, kind, extra in (("id", "Id (small letters, _): also the mode id and bw_rs_mode", "text", 24),
                                        ("name", "Name (Select Match card, 2-32)", "text", 32),
                                        ("ship", "Ship with the normal Write to mod (live mod)", "bool", None)):
            self.field_row(f, r, "rs", key, label, kind, extra)
            r += 1
        for key, label, kind, extra in (("description", "Description (10-220)", "text", 220),
                                        ("image", "Picture (blank = the banner)", "text", 64),
                                        ("template", "Cloned from BO7 mode", "choice",
                                         [(k, v[0]) for k, v in MBK.MB.TEMPLATES.items()]),
                                        ("plain", "Start from the PLAIN rules", "bool", None)):
            self.field_row(f, r, "card", key, label, kind, extra)
            r += 1
        self.card_note = ttk.Label(f, text="", style="Dim.TLabel", wraplength=800, justify="left")
        self.card_note.grid(row=r, column=0, columnspan=3, sticky="w", pady=(10, 0))

    def build_block(self, b):
        f = ttk.Frame(self.nb, padding=10)
        self.nb.add(f, text=MBK.BLOCK_TITLES[b])
        top = ttk.Frame(f)
        top.pack(fill="x")
        v = tk.BooleanVar()
        ttk.Checkbutton(top, text="Use the %s block in this rule set" % MBK.BLOCK_TITLES[b].upper(), variable=v).pack(
            side="left")
        self.vars[(b, "on")] = (v, "bool", None)
        v.trace_add("write", lambda *a: self.form_changed())
        grid = ttk.Frame(f)
        grid.pack(fill="x", pady=6)
        for r, (key, label, kind, extra) in enumerate(MBK.FIELDS[b]):
            self.field_row(grid, r, b, key, label, kind, extra)
        if b == "waves":
            bx = ttk.Frame(f)
            bx.pack(fill="x", pady=4)
            ttk.Label(bx, text="Bosses (Enemy Maker, data\\enemies\\enemies.json): the waves take them in turn").pack(
                anchor="w")
            self.boss_lb = tk.Listbox(bx, selectmode="multiple", height=7, width=60, bg=PANEL, fg=FG,
                                      exportselection=False, bd=0, highlightthickness=0)
            self.boss_ids = MBK.boss_choices(self.enemies)
            for eid in self.boss_ids:
                e = self.enemies[eid]
                self.boss_lb.insert("end", "%s  (%s, %s)" % (eid, e.get("name", eid), e.get("kind", "?")))
            self.boss_lb.pack(anchor="w")
            self.boss_lb.bind("<<ListboxSelect>>", lambda e: self.form_changed())
        if b in MBK.LISTS:
            lk, cols = MBK.LISTS[b]
            ttk.Label(f, text={"shop": "SHOP ITEMS (each = one F7 row; price of level L+1 from the curve)",
                               "pick3": "UPGRADE POOL (3 random ones are offered; weight = how often)",
                               "meta": "META UPGRADES (bought with tokens, kept between matches)"}[b],
                      style="H.TLabel").pack(anchor="w", pady=(6, 2))
            le = ListEditor(f, cols, self.form_changed)
            le.pack(fill="x")
            self.lists[b] = le
        note = ttk.Label(f, text="", style="Warn.TLabel", wraplength=900, justify="left")
        note.pack(anchor="w", pady=6)
        self.vars[(b, "_note")] = (note, "note", None)

    def add_ruleset(self, rs):
        """a rule set made by the New mode wizard"""
        self.data["rulesets"].append(rs)
        self.refresh_list()
        self.app.nb.select(self.tab)
        self.select(len(self.data["rulesets"]) - 1)

    def ext_fields(self):
        """(where in the block, key, label, kind, extra) of the Extinction page"""
        words = lambda k: k.replace("_", " ").capitalize()  # noqa: E731
        out = [("", "map_profile", "Map", "choice", EXT.MAP_PROFILES), ("", "difficulty", "Difficulty", "choice", EXT.DIFFICULTIES),
               ("", "chaos_mode", "Chaos mode", "bool", None), ("", "challenges_on", "A challenge at every hive", "bool", None),
               ("", "disable_zombies_clutter", "No perks, box, gums or boards", "bool", None),
               ("", "boss_cryptid", "Boss at the last hive", "choice", [(i, words(i)) for i in sorted(EXT.BOSS_CRYPTID_IDS)])]
        out += [("", k, words(k), "int", v[:2]) for k, v in EXT.INT_BOUNDS.items() if k != "teeth_balance"]
        cls = [(c, words(c)) for c in EXT.CLASS_ORDER]
        out += [("loadout", "class", "Class", "choice", cls), ("loadout", "class2", "Second class (needs Double Class)", "choice", [("", "none")] + cls)]
        out += [("loadout", s, words(s), "choice", [(i["id"], i.get("name", words(i["id"]))) for i in EXT.LOADOUT_SLOTS[s]])
                for s in ("pistol", "ammo", "team_support", "strike_package", "equalizer")]
        return out

    def build_extinction(self):
        f = ttk.Frame(self.nb, padding=10)
        self.nb.add(f, text="Extinction")
        self.x = {}
        v = tk.BooleanVar()
        ttk.Checkbutton(f, text="Make this rule set EXTINCTION (Call of Duty: Ghosts). It replaces the five blocks before it.", variable=v).pack(anchor="w")
        self.x[("", "on")] = (v, "bool", None)
        ttk.Label(f, text=MBK.EXT_WHY[:1].upper() + MBK.EXT_WHY[1:] + ". You can set it up here, but it can not go into the game yet."
                  if not MBK.EXT_READY else "", style="Warn.TLabel", wraplength=900, justify="left").pack(anchor="w")
        grid = ttk.Frame(f)
        grid.pack(fill="x", pady=6)
        rows = self.ext_fields()
        half = (len(rows) + 1) // 2
        for n, (sub, key, label, kind, extra) in enumerate(rows):
            c, y = (0 if n < half else 3), n % half
            ttk.Label(grid, text=label).grid(row=y, column=c, sticky="w", pady=1, padx=(0 if c == 0 else 18, 6))
            if kind == "bool":
                v = tk.BooleanVar()
                w = ttk.Checkbutton(grid, variable=v)
            else:
                v = tk.StringVar()
                w = ttk.Combobox(grid, textvariable=v, state="readonly", width=30, values=["%s  %s" % (a, b) for a, b in extra]) if kind == "choice" \
                    else ttk.Entry(grid, textvariable=v, width=9)
            w.grid(row=y, column=c + 1, sticky="w")
            ttk.Label(grid, text="%s..%s" % tuple(extra) if kind == "int" else "", style="Dim.TLabel").grid(row=y, column=c + 2, sticky="w", padx=4)
            self.x[(sub, key)] = (v, kind, extra)
        ttk.Label(f, text="RELICS: harder, +20% score and Teeth each", style="H.TLabel").pack(anchor="w", pady=(6, 2))
        rg = ttk.Frame(f)
        rg.pack(fill="x")
        for n, rel in enumerate(EXT.RELICS):
            v = tk.BooleanVar()
            ttk.Checkbutton(rg, text=rel["name"], variable=v).grid(row=n // 5, column=n % 5, sticky="w", padx=(0, 14))
            self.x[("relics", rel["id"])] = (v, "bool", None)
        self.ext_mult = ttk.Label(f, text="", style="Good.TLabel")
        self.ext_mult.pack(anchor="w", pady=4)
        note = ttk.Label(f, text="", style="Warn.TLabel", wraplength=900, justify="left")
        note.pack(anchor="w", pady=4)
        self.vars[(MBK.EXT_BLOCK, "_note")] = (note, "note", None)
        for v, _k, _e in self.x.values():
            v.trace_add("write", lambda *a: self.ext_changed())

    def ext_fill(self, r):
        cfg = MBK.ext_config(r)
        for (sub, key), (v, kind, extra) in self.x.items():
            val = MBK.ext_on(r) if key == "on" else (key in (cfg.get("relics") or [])) if sub == "relics" else (cfg[sub] if sub else cfg).get(key)
            if kind == "bool":
                v.set(bool(val))
            elif kind == "choice":
                v.set(next(("%s  %s" % (a, b) for a, b in extra if a == (val or "")), str(val or "")))
            else:
                v.set(str(val))
        self.ext_mult.config(text="Score and Teeth x%.1f" % EXT.relic_multiplier(cfg.get("relics"))[0])

    def ext_changed(self):
        r = self.rs()
        if self.filling or not r:
            return
        blocks = r.setdefault("blocks", {})
        if MBK.EXT_BLOCK not in blocks and not self.x[("", "on")][0].get():
            return                                       # untouched rule sets do not get the block
        bl = blocks.setdefault(MBK.EXT_BLOCK, {k: v for k, v in MBK.ext_config(r).items() if k not in ("id", "name", "mode_kind")})
        for (sub, key), (v, kind, extra) in self.x.items():
            if sub == "relics":
                continue
            raw = v.get()
            val = bool(raw) if kind == "bool" else (raw.split("  ")[0].strip() if kind == "choice" else _to_value(kind, raw))
            (bl.setdefault(sub, {}) if sub else bl)[key] = val
        bl["relics"] = [x["id"] for x in EXT.RELICS if self.x[("relics", x["id"])][0].get()]
        self.ext_mult.config(text="Score and Teeth x%.1f" % EXT.relic_multiplier(bl["relics"])[0])
        self.refresh_list_labels()
        self.show_probs()

    def build_preview(self):
        f = self.pv_tab = ttk.Frame(self.nb, padding=10)
        self.nb.add(f, text="Preview")
        top = ttk.Frame(f)
        top.pack(fill="x")
        self.pv = {}
        for key, label, val in (("rounds", "Rounds", "30"), ("gun", "Gun damage / shot", "100"),
                                ("hs", "Headshot share %", "30"), ("acc", "Shots that hit %", "100"), ("players", "Players", "1")):
            ttk.Label(top, text=label).pack(side="left", padx=(8, 2))
            v = tk.StringVar(value=val)
            ttk.Entry(top, textvariable=v, width=6).pack(side="left")
            self.pv[key] = v
        ttk.Button(top, text="Refresh", command=self.fill_preview).pack(side="left", padx=8)
        ttk.Label(f, text="One player, round by round, with the same math as the game script. A guess: how many zombies come, their health, and "
                          "how you spend. ~ = the boss health is BO7's own, so guessed. Red = you run out or go down.",
                  style="Dim.TLabel", wraplength=1000, justify="left").pack(anchor="w")
        self.pv_sum = ttk.Label(f, text="", style="Good.TLabel", wraplength=1000, justify="left")
        self.pv_sum.pack(anchor="w", pady=3)
        cols = (("round", 46), ("kills", 44), ("zombie_hp", 66), ("damage_x", 66), ("boss_x", 56), ("earned", 60), ("ammo_used", 74), ("shop", 54),
                ("balance", 62), ("cap", 54), ("tokens", 52), ("mult", 44), ("score", 60), ("events", 380))
        self.pcols = [c[0] for c in cols]
        self.ptree = ttk.Treeview(f, columns=self.pcols, show="headings", height=20)
        for c, w in cols:
            self.ptree.heading(c, text=c.replace("_", " "))
            self.ptree.column(c, width=w, anchor="w")
        self.ptree.tag_configure("wave", foreground=WARN)
        self.ptree.tag_configure("broke", foreground=BAD)
        self.ptree.tag_configure("won", foreground=GOOD)
        self.ptree.pack(fill="both", expand=True, pady=4)

    def build_checks(self):
        f = self.chk_tab = ttk.Frame(self.nb, padding=10)
        self.nb.add(f, text="Checks / log")
        self.chk = tk.Text(f, bg="#0d0f14", fg=FG, font=("Consolas", 10), wrap="word", bd=0)
        self.chk.pack(fill="both", expand=True)
        for t, c in (("ERROR", BAD), ("WARN", WARN), ("OK", GOOD), ("PASS", GOOD), ("FAIL", BAD)):
            self.chk.tag_configure(t, foreground=c)

    # ------------------------------------------------------------------ form <-> data
    def fill(self):
        r = self.rs()
        if not r:
            return
        self.filling = True
        try:
            for (store, key), (v, kind, extra) in self.vars.items():
                if kind == "note":
                    continue
                if store == "rs":
                    val = r.get(key)
                elif store == "card":
                    val = (r.get("card") or {}).get(key, {"template": "sat_zm_category_classic",
                                                          "plain": True}.get(key, ""))
                else:
                    val = MBK.block(r, store).get(key)
                if kind == "bool":
                    v.set(bool(val))
                elif kind == "choice":
                    m = [c for c in extra if c[0] == val]
                    v.set("%s  %s" % m[0] if m else str(val or ""))
                else:
                    v.set("" if val is None else str(val))
            for b, le in self.lists.items():
                lk = MBK.LISTS[b][0]
                r.setdefault("blocks", {}).setdefault(b, copy.deepcopy(MBK.DEFAULTS[b]))
                r["blocks"][b].setdefault(lk, [])
                le.set_rows(r["blocks"][b][lk])
            bosses = MBK.block(r, "waves").get("bosses") or []
            self.boss_lb.selection_clear(0, "end")
            for i, eid in enumerate(self.boss_ids):
                if eid in bosses:
                    self.boss_lb.selection_set(i)
            self.ext_fill(r)
        finally:
            self.filling = False
        self.show_probs()

    def form_changed(self):
        if self.filling:
            return
        r = self.rs()
        if not r:
            return
        old_id = r.get("id")
        for (store, key), (v, kind, extra) in self.vars.items():
            if kind == "note":
                continue
            raw = v.get()
            val = bool(raw) if kind == "bool" else (_word(raw) if kind == "choice" else _to_value(kind, raw))
            if store == "rs":
                r[key] = val
            elif store == "card":
                r.setdefault("card", {})[key] = val
            else:
                r.setdefault("blocks", {}).setdefault(store, copy.deepcopy(MBK.DEFAULTS[store]))[key] = val
        wv = r.setdefault("blocks", {}).setdefault("waves", copy.deepcopy(MBK.DEFAULTS["waves"]))
        picked = [self.boss_ids[i] for i in self.boss_lb.curselection()]
        # keep the wave order of the bosses already chosen; newly ticked ones go last
        wv["bosses"] = [b for b in wv.get("bosses") or [] if b in picked] + [
            b for b in picked if b not in (wv.get("bosses") or [])]
        if r.get("id") != old_id:
            self.refresh_list()
        else:
            self.refresh_list_labels()
        self.show_probs()

    def refresh_list_labels(self):
        sel = self.cur
        self.refresh_list()
        if sel is not None and sel < self.lb.size():
            self.lb.selection_set(sel)

    def show_probs(self):
        r = self.rs()
        probs = MBK.validate_ruleset(r, self.enemies, [x.get("id") for x in self.data["rulesets"]]) if r else []
        for b in MBK.BLOCKS + [MBK.EXT_BLOCK, "card"]:
            note = self.vars.get((b, "_note"))
            mine = [p for p in probs if p[1].endswith("/" + b)]
            if note:
                note[0].config(text="\n".join("%s  %s: %s%s" % (p[0], p.field, p.why, "  ->  " + p.fix if p.fix else "") for p in mine) or "No problems.",
                               style="Bad.TLabel" if any(p[0] == "ERROR" for p in mine) else
                               ("Warn.TLabel" if mine else "Good.TLabel"))
        card = [p for p in probs if not any(p[1].endswith("/" + b) for b in MBK.BLOCKS + [MBK.EXT_BLOCK])]
        self.card_note.config(text=("Select Match: mode '%s' sets %s=%s. " % (
            r.get("id"), MBK.MODE_DVAR, r.get("id")) if r else "") + (
            "\n".join("%s: %s" % (p[0], p[2]) for p in card) or "No problems."),
            style="Bad.TLabel" if any(p[0] == "ERROR" for p in card) else "Dim.TLabel")
        self.update_status(probs)

    def update_status(self, probs=None):
        allp = MBK.validate_all(self.data, self.enemies)
        e = len([p for p in allp if p[0] == "ERROR"])
        self.status.config(text="%d rule sets   %s   %d errors, %d notes" % (
            len(self.data["rulesets"]), "UNSAVED CHANGES (Save rule sets)" if self.changed() else "saved", e,
            len(allp) - e), style="Warn.TLabel" if self.changed() or e else "Dim.TLabel")

    def sub_tab(self, e=None):
        now = self.nb.select()
        if now == str(self.pv_tab):
            self.fill_preview()
        elif now == str(self.chk_tab):
            self.fill_checks()

    def fill_preview(self):
        r = self.rs()
        self.ptree.delete(*self.ptree.get_children())
        if not r:
            return
        try:
            rows = MBK.preview(r, int(self.pv["rounds"].get()), int(self.pv["gun"].get()), int(self.pv["hs"].get()),
                               players=max(1, int(self.pv["players"].get())), enemies=self.enemies, accuracy=int(self.pv["acc"].get()),
                               data=self.app.data)
        except (ValueError, KeyError, TypeError, ZeroDivisionError) as ex:
            self.ptree.insert("", "end", values=["-"] * (len(self.pcols) - 1) + ["cannot preview yet: %s" % ex])
            self.pv_sum.config(text="Fix the red lines on the Checks page first.", style="Bad.TLabel")
            return
        for row in rows:
            ev = " | ".join(x for x in (row["events"], row["bought"]) if x)
            self.ptree.insert("", "end", values=[ev if c == "events" else row.get(c, "") for c in self.pcols],
                              tags=("won",) if row.get("won") else ("broke",) if row["broke"] else (("wave",) if row["wave"] else ()))
        lines = MBK.preview_summary(r, rows)
        self.pv_sum.config(text="\n".join(lines), style="Bad.TLabel" if any(x.startswith("LOSE: out") for x in lines) else "Good.TLabel")

    def fill_checks(self):
        self.chk.delete("1.0", "end")
        probs = MBK.validate_all(self.data, self.enemies)
        if not probs:
            self.chk.insert("end", "All %d rule sets pass every check.\n" % len(self.data["rulesets"]), "OK")
        for p in probs:
            self.chk.insert("end", "%-5s %s\n      field  %s\n      why    %s\n%s\n" % (p[0], p[1], p.field, p.why, "      fix    %s\n" % p.fix if p.fix else ""), p[0])
        self.chk.insert("end", "\nStats the blocks can change (GSC = the runtime does it):\n")
        for k, s in MBK.STATS.items():
            self.chk.insert("end", "  %-16s %-5s %s\n" % (k, "GSC" if s["gsc"] else "NO", s["how"]),
                            None if s["gsc"] else "WARN")

    # ------------------------------------------------------------------ save / stage
    def save(self):
        errs = [p for p in MBK.validate_all(self.data, self.enemies) if p[0] == "ERROR"]
        if errs and not messagebox.askyesno("Rule sets", "%d errors (see Checks). Save anyway? (Builds refuse them.)"
                                            % len(errs)):
            return
        MBK.save_rulesets(self.data)
        self.saved = self.sig()
        self.update_status()
        self.app.say("rule sets saved to %s" % MBK.RULESETS_JSON)

    def work_file(self):
        p = os.path.join(os.path.dirname(self.app.write_work()), "rulesets_edit.json")
        with open(p, "w", encoding="utf-8") as fh:
            json.dump(self.data, fh, indent=2, ensure_ascii=False)
        return p

    def stage(self):
        if not self.app.py:
            messagebox.showerror("Rule sets", "The checks need a Python with lupa (py -3.12).")
            return
        errs = [p for p in MBK.validate_all(self.data, self.enemies) if p[0] == "ERROR"]
        if errs:
            self.nb.select(self.chk_tab)
            self.fill_checks()
            messagebox.showerror("Rule sets", "Fix these first:\n\n" + "\n".join("%s: %s" % (p[1], p[2])
                                                                                 for p in errs[:10]))
            return
        self.nb.select(self.chk_tab)
        self.chk.delete("1.0", "end")
        cmd = self.app.py + [os.path.join(os.path.dirname(os.path.abspath(__file__)), "mode_blocks.py"), "stage",
                             "--rulesets", self.work_file(), "--data", self.app.write_work()]

        def line(ln):
            if not ln.startswith("RESULT "):
                tag = "PASS" if ln.startswith("PASS") else ("FAIL" if ln.startswith(("FAIL", "CHECKS FAILED")) else None)
                self.chk.insert("end", ln + "\n", tag)
                self.chk.see("end")

        def done(code, lines):
            res = {}
            for ln in lines:
                if ln.startswith("RESULT "):
                    try:
                        res = json.loads(ln[7:])
                    except ValueError:
                        pass
            if res.get("ok"):
                messagebox.showinfo("Rule sets", "Staged (not installed):\n%s" % res.get("dir"))
            else:
                messagebox.showerror("Rule sets", "Staged build failed:\n\n" + "\n".join((res.get("errors") or
                                                                                        ["see the log"])[:8]))

        self.app.say("building the staged mod...")
        self.app.runner.start(cmd, line, done)
