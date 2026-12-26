r"""Blackwing Class Maker - create-a-class / loadouts for every CoD target (12-01, claude-class-maker).
Engine + outputs: tools\class_core.py. Data: data\classes\classes.json. Staged output: D:\zm_bo7_staging\classes\<game>\.
"""
if __name__ == "__main__":  # the shared Blackwing look (tools/bw_ui.py); off with --classic or BW_UI=0
    try:
        import bw_paths
        __file__ = bw_paths.real_file(__file__)     # in an EXE: the project's folder, not the temporary one
        import bw_ui
        bw_ui.install()
    except Exception:  # noqa: BLE001 - the tool also works without it
        pass
import json
import os
import sys
import threading
import tkinter as tk
from tkinter import messagebox, ttk

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import class_core as C  # noqa: E402
import bw_put_in_game  # noqa: E402

TITLE = "Blackwing Class Maker"


class App:
    def __init__(self, root):
        self.root = root
        root.title(TITLE)
        root.geometry("1180x760")
        try:
            root.iconbitmap(os.path.join(HERE, "class_maker.ico"))
        except tk.TclError:
            pass
        self.data = C.load()
        self.cat = C.guns()
        self.perk_list = C.perks()
        self.fu = C.field_upgrades()
        self.am = C.ammo_mods()
        self.heroes = C.heroes()
        self.labels = C.game_targets()
        self.cur = None
        self.dirty = False
        self.gun_ids = [""] + sorted(self.cat, key=lambda g: (g.startswith("bo7:"), self.cat[g]["name"].lower()))
        self.gun_text = ["(none)"] + ["%s  [%s, %s]" % (self.cat[g]["name"], self.cat[g]["cls"], g) for g in self.gun_ids[1:]]
        self._ui()
        self._fill_list()
        if self.data["classes"]:
            self.lst.selection_set(0)
            self._select()
        self.saved = self._now()
        root.protocol("WM_DELETE_WINDOW", self.close)

    def _now(self):
        return json.dumps(self._collect(), sort_keys=True)

    def close(self):
        if self._now() != self.saved:
            a = messagebox.askyesnocancel(TITLE, "Your classes have changes that are not saved. Save them?", parent=self.root)
            if a is None:
                return
            if a:
                try:
                    self.save()
                except OSError as e:
                    messagebox.showerror(TITLE, "Could not save: %s" % e, parent=self.root)
                    return
        self.root.destroy()

    # ------------------------------------------------------------------ layout
    def _ui(self):
        top = ttk.Frame(self.root, padding=6)
        top.pack(fill="x")
        ttk.Label(top, text="Target:").pack(side="left")
        self.target = tk.StringVar(value=C.GAMES[0])
        cb = ttk.Combobox(top, state="readonly", width=24, values=["%s - %s" % (g, self.labels.get(g, g)) for g in C.GAMES])
        cb.current(0)
        cb.bind("<<ComboboxSelected>>", lambda e: self.target.set(C.GAMES[cb.current()]))
        cb.pack(side="left", padx=4)
        ttk.Button(top, text="Save", command=self.save).pack(side="left", padx=2)
        ttk.Button(top, text="Check", command=self.check).pack(side="left", padx=2)
        ttk.Button(top, text="Build target", command=lambda: self.build(self.target.get())).pack(side="left", padx=2)
        ttk.Button(top, text="Build ALL games", command=lambda: self.build("all")).pack(side="left", padx=2)
        ttk.Button(top, text="Add rows to F7 menu", command=self.menu).pack(side="left", padx=2)
        ttk.Button(top, text="Put it in the game", command=self.put_in_game).pack(side="left", padx=2)
        ttk.Button(top, text="Open output", command=lambda: os.startfile(C.out_root()) if os.path.isdir(C.out_root())
                   else None).pack(side="left", padx=2)

        opt = ttk.LabelFrame(self.root, text="Options (all classes)", padding=4)
        opt.pack(fill="x", padx=6)
        o = self.data["options"]
        self.o_mode = tk.StringVar(value=o["mode"])
        ttk.Radiobutton(opt, text="Class locks the starting loadout only", value="lock", variable=self.o_mode).pack(side="left")
        ttk.Radiobutton(opt, text="Refill on respawn", value="refill", variable=self.o_mode).pack(side="left", padx=8)
        self.o_spick = tk.BooleanVar(value=o["spawn_pick"])
        ttk.Checkbutton(opt, text="Players pick at spawn (D-pad left)", variable=self.o_spick).pack(side="left", padx=8)
        ttk.Label(opt, text="seconds").pack(side="left")
        self.o_secs = tk.IntVar(value=o["pick_seconds"])
        ttk.Spinbox(opt, from_=3, to=30, width=4, textvariable=self.o_secs).pack(side="left")
        self.o_rep = tk.BooleanVar(value=o["replace_start"])
        ttk.Checkbutton(opt, text="Replace start guns", variable=self.o_rep).pack(side="left", padx=8)
        self.o_equip = tk.BooleanVar(value=o["equip"])
        ttk.Checkbutton(opt, text="BO7 lethal/tactical (UNVERIFIED)", variable=self.o_equip).pack(side="left", padx=8)

        body = ttk.Frame(self.root, padding=6)
        body.pack(fill="both", expand=True)
        left = ttk.Frame(body)
        left.pack(side="left", fill="y")
        self.lst = tk.Listbox(left, width=26, height=26, exportselection=False)
        self.lst.pack(fill="y", expand=True)
        self.lst.bind("<<ListboxSelect>>", lambda e: self._select())
        bf = ttk.Frame(left)
        bf.pack(fill="x")
        for t, f in (("New", self.new), ("Copy", self.copy), ("Delete", self.delete), ("Up", lambda: self.move(-1)),
                     ("Down", lambda: self.move(1))):
            ttk.Button(bf, text=t, width=6, command=f).pack(side="left")

        form = ttk.Frame(body, padding=(10, 0))
        form.pack(side="left", fill="both", expand=True)
        self.v = {}
        r = 0

        def row(label, w):
            nonlocal r
            ttk.Label(form, text=label).grid(row=r, column=0, sticky="w", pady=2)
            w.grid(row=r, column=1, sticky="we", pady=2)
            r += 1
            return w
        form.columnconfigure(1, weight=1)
        self.v["name"] = tk.StringVar()
        row("Name", ttk.Entry(form, textvariable=self.v["name"]))
        self.w_icon = row("Icon", ttk.Combobox(form, state="readonly", values=list(C.ICONS)))
        for slot in ("primary", "secondary"):
            fr = ttk.Frame(form)
            g = ttk.Combobox(fr, state="readonly", values=self.gun_text, width=58)
            g.pack(side="left", fill="x", expand=True)
            rar = ttk.Combobox(fr, state="readonly", values=C.RARITY, width=10)
            rar.pack(side="left", padx=4)
            att = tk.StringVar()
            ttk.Label(fr, text="attachments").pack(side="left")
            ttk.Entry(fr, textvariable=att, width=22).pack(side="left")
            row(slot.title(), fr)
            self.v[slot] = (g, rar, att)
        ttk.Label(form, text="  attachments: comma list, e.g. reflex,extclip (BO3 / BO2 MP / MW2 / MW3 / CoD4; BO7 keeps "
                  "defaults; rarity = BO7 only)", foreground="#666").grid(row=r, column=1, sticky="w")
        r += 1
        fr = ttk.Frame(form)
        self.w_leth = ttk.Combobox(fr, state="readonly", values=[x or "(none)" for x in C.LETHAL_KEYS], width=12)
        self.w_leth.pack(side="left")
        ttk.Label(fr, text="  Tactical").pack(side="left")
        self.w_tac = ttk.Combobox(fr, state="readonly", values=[x or "(none)" for x in C.TACTICAL_KEYS], width=12)
        self.w_tac.pack(side="left")
        row("Lethal", fr)
        fr = ttk.Frame(form)
        self.w_perks = tk.Listbox(fr, selectmode="extended", height=9, exportselection=False, width=44)
        for p in self.perk_list:
            self.w_perks.insert("end", "%s  (%s)" % (p["name"], p["cat"]))
        sb = ttk.Scrollbar(fr, command=self.w_perks.yview)
        self.w_perks.config(yscrollcommand=sb.set)
        self.w_perks.pack(side="left", fill="both", expand=True)
        sb.pack(side="left", fill="y")
        self.w_stock = tk.Listbox(fr, selectmode="extended", height=9, exportselection=False, width=20)
        for k in C.STOCK_KEYS:
            self.w_stock.insert("end", k)
        self.w_stock.pack(side="left", fill="y", padx=6)
        row("Perks (ours | stock)", fr)
        fr = ttk.Frame(form)
        self.v["perk_level"] = tk.IntVar(value=1)
        ttk.Label(fr, text="our perk level").pack(side="left")
        ttk.Spinbox(fr, from_=1, to=6, width=4, textvariable=self.v["perk_level"]).pack(side="left")
        ttk.Label(fr, text="  Field upgrade").pack(side="left")
        self.w_fu = ttk.Combobox(fr, state="readonly", values=["%d %s" % x for x in self.fu], width=20)
        self.w_fu.pack(side="left")
        ttk.Label(fr, text="  Ammo mod").pack(side="left")
        self.w_am = ttk.Combobox(fr, state="readonly", values=["%d %s" % x for x in self.am], width=18)
        self.w_am.pack(side="left")
        row("Specials", fr)
        fr = ttk.Frame(form)
        self.v["points"] = tk.IntVar(value=0)
        ttk.Label(fr, text="start points").pack(side="left")
        ttk.Spinbox(fr, from_=0, to=100000, increment=250, width=8, textvariable=self.v["points"]).pack(side="left")
        self.v["armor"] = tk.IntVar(value=0)
        ttk.Label(fr, text="  armor plates (BO7)").pack(side="left")
        ttk.Spinbox(fr, from_=0, to=3, width=4, textvariable=self.v["armor"]).pack(side="left")
        ttk.Label(fr, text="  Hero (BO7)").pack(side="left")
        self.w_hero = ttk.Combobox(fr, state="readonly", values=["%d %s" % x for x in self.heroes], width=30)
        self.w_hero.pack(side="left")
        row("Start", fr)
        fr = ttk.Frame(form)
        self.w_mmode = ttk.Combobox(fr, state="readonly", values=["all", "only", "except"], width=8)
        self.w_mmode.pack(side="left")
        self.v["maps"] = tk.StringVar()
        ttk.Entry(fr, textvariable=self.v["maps"], width=60).pack(side="left", padx=4, fill="x", expand=True)
        row("Maps", fr)
        known = ", ".join(sorted(C._box_maps())) or "mustafar, blackwing, harvest ..."
        ttk.Label(form, text="  map ids: %s, or any mapname (zm_tomb, mp_rust)" % known, foreground="#666",
                  wraplength=760).grid(row=r, column=1, sticky="w")
        r += 1
        self.log = tk.Text(form, height=9, wrap="word")
        self.log.grid(row=r, column=0, columnspan=2, sticky="nsew", pady=4)
        form.rowconfigure(r, weight=1)

    # ------------------------------------------------------------------ list
    def _fill_list(self):
        self.lst.delete(0, "end")
        for c in self.data["classes"]:
            self.lst.insert("end", c["name"])

    def _select(self):
        sel = self.lst.curselection()
        if not sel:
            return
        self._store()
        self.cur = sel[0]
        c = self.data["classes"][self.cur]
        self.v["name"].set(c["name"])
        self.w_icon.set(c["icon"])
        for slot in ("primary", "secondary"):
            g, rar, att = self.v[slot]
            gid = c[slot]["gun"]
            g.current(self.gun_ids.index(gid) if gid in self.gun_ids else 0)
            rar.current(c[slot]["rarity"])
            att.set(",".join(c[slot]["attachments"]))
        self.w_leth.current(C.LETHAL_KEYS.index(c["lethal"]))
        self.w_tac.current(C.TACTICAL_KEYS.index(c["tactical"]))
        self.w_perks.selection_clear(0, "end")
        ids = [p["id"] for p in self.perk_list]
        for p in c["perks"]:
            if p in ids:
                self.w_perks.selection_set(ids.index(p))
        self.w_stock.selection_clear(0, "end")
        for p in c["stock_perks"]:
            self.w_stock.selection_set(C.STOCK_KEYS.index(p))
        self.v["perk_level"].set(c["perk_level"])
        self.w_fu.current(next((i for i, x in enumerate(self.fu) if x[0] == c["field_upgrade"]), 0))
        self.w_am.current(next((i for i, x in enumerate(self.am) if x[0] == c["ammo_mod"]), 0))
        self.v["points"].set(c["points"])
        self.v["armor"].set(c["armor"])
        self.w_hero.current(next((i for i, x in enumerate(self.heroes) if x[0] == c["hero"]), 0))
        self.w_mmode.set(c["maps"]["mode"])
        self.v["maps"].set(", ".join(c["maps"]["list"]))

    def _store(self):
        if self.cur is None or self.cur >= len(self.data["classes"]):
            return
        c = self.data["classes"][self.cur]
        try:
            c["name"] = C._name(self.v["name"].get())
            c["icon"] = self.w_icon.get() or "custom"
            for slot in ("primary", "secondary"):
                g, rar, att = self.v[slot]
                c[slot] = {"gun": self.gun_ids[max(0, g.current())], "rarity": max(0, rar.current()),
                           "attachments": [a.strip() for a in att.get().split(",") if a.strip()]}
            c["lethal"] = C.LETHAL_KEYS[max(0, self.w_leth.current())]
            c["tactical"] = C.TACTICAL_KEYS[max(0, self.w_tac.current())]
            c["perks"] = [self.perk_list[i]["id"] for i in self.w_perks.curselection()]
            c["stock_perks"] = [C.STOCK_KEYS[i] for i in self.w_stock.curselection()]
            c["perk_level"] = C._int(self.v["perk_level"].get(), 1, 1, 6)
            c["field_upgrade"] = self.fu[max(0, self.w_fu.current())][0]
            c["ammo_mod"] = self.am[max(0, self.w_am.current())][0]
            c["points"] = C._int(self.v["points"].get(), 0, 0, 100000)
            c["armor"] = C._int(self.v["armor"].get(), 0, 0, 3)
            c["hero"] = self.heroes[max(0, self.w_hero.current())][0]
            c["maps"] = {"mode": self.w_mmode.get() or "all",
                         "list": [m.strip() for m in self.v["maps"].get().split(",") if m.strip()]}
        except (tk.TclError, ValueError, IndexError):
            return
        self.lst.delete(self.cur)
        self.lst.insert(self.cur, c["name"])
        self.lst.selection_set(self.cur)

    def _collect(self):
        self._store()
        self.data["options"] = {"mode": self.o_mode.get(), "spawn_pick": self.o_spick.get(),
                                "pick_seconds": C._int(self.o_secs.get(), 8, 3, 30), "replace_start": self.o_rep.get(),
                                "equip": self.o_equip.get()}
        self.data = C.normalize(self.data)
        return self.data

    def new(self):
        self._store()
        self.data["classes"].append(C.empty_class("Class %d" % (len(self.data["classes"]) + 1)))
        self._fill_list()
        self.cur = None
        self.lst.selection_set("end")
        self._select()

    def copy(self):
        if self.cur is None:
            return
        self._store()
        c = json.loads(json.dumps(self.data["classes"][self.cur]))
        c["name"] = C._name(c["name"] + " copy")
        c["id"] = ""
        self.data["classes"].insert(self.cur + 1, c)
        at = self.cur + 1
        self.data = C.normalize(self.data)
        self._fill_list()
        self.cur = None
        self.lst.selection_set(at)
        self._select()

    def delete(self):
        if self.cur is None or not messagebox.askyesno(TITLE, "Delete class '%s'?" % self.data["classes"][self.cur]["name"]):
            return
        del self.data["classes"][self.cur]
        self.cur = None
        self._fill_list()
        if self.data["classes"]:
            self.lst.selection_set(0)
            self._select()

    def move(self, d):
        if self.cur is None:
            return
        self._store()
        i, j = self.cur, self.cur + d
        cl = self.data["classes"]
        if 0 <= j < len(cl):
            cl[i], cl[j] = cl[j], cl[i]
            self._fill_list()
            self.cur = None
            self.lst.selection_set(j)
            self._select()

    # ------------------------------------------------------------------ actions
    def say(self, txt):
        self.log.insert("end", txt + "\n")
        self.log.see("end")

    def save(self):
        p = C.save(self._collect())
        self.saved = self._now()
        self.say("saved %s" % p)

    def check(self):
        e, w = C.check(self._collect())
        self.say("CHECK: %d errors, %d warnings" % (len(e), len(w)))
        for x in e:
            self.say("  ERROR " + x)
        for x in w:
            self.say("  warn  " + x)

    def menu(self):
        ok, msg = C.apply_menu(self._collect())
        self.say(("MENU: " if ok else "MENU FAILED: ") + msg)

    def put_in_game(self):
        data = self._collect()
        C.save(data)
        self.saved = self._now()
        bw_put_in_game.press(self.root, "these classes", lambda log: C.install_bo7(data, log=log), self.say)

    def build(self, game):
        data = self._collect()
        C.save(data)
        self.saved = self._now()
        self.say("building %s ... (BO7 also runs the acts compile + GSC pool check: a few minutes)" % game)

        def work():
            try:
                rs = C.build_all(data) if game == "all" else {game: C.build(game, data)}
                lines = []
                for k, r in rs.items():
                    lines.append("%s %s  %s" % (k, "OK" if r["ok"] else "FAIL", r["out"]))
                    for name, ok, det in r["checks"]:
                        lines.append("    [%s] %s %s" % ({True: "OK", False: "FAIL", None: "SKIP"}[ok], name, det or ""))
                    for x in r["errors"]:
                        lines.append("    ERROR " + x)
                    lines.append("    " + r["verified"])
            except Exception as ex:  # noqa: BLE001
                lines = ["BUILD FAILED: %s" % ex]
            self.root.after(0, lambda: [self.say(x) for x in lines])
        threading.Thread(target=work, daemon=True).start()


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
