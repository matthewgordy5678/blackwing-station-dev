"""Blackwing BO3 ASSET PORT window (main pc helper BO3 ASSET PORT, 11-29). Double-click to open.

Pages: One asset (type a BO3 name -> every way it can come to BO7) | Whole map (the same for Harvest / Mustafar / Blackwing) |
Texture pack (our BO3 walls and floors on BO7 surfaces, matched by itself) | Weapon camo (our picture as a BO7 camo) |
Gun skins (normal + Pack-a-Punch pictures for a BO3 gun, offline) | Model copies (.glb files) |
Texture test (does Kronos put our pictures on BO7 props and bodies?).
All work is done by tools\\bo3_asset_port.py (the Map Maker calls the same port_asset()), bo7_texture_pack.py and camo_maker.py.
"""
if __name__ == "__main__":  # the shared Blackwing look (tools/bw_ui.py)
    try:
        import bw_paths
        __file__ = bw_paths.real_file(__file__)     # in an EXE: the project's folder, not the temporary one
    except Exception:  # noqa: BLE001 - the tool also works without it
        pass
    import bw_ui
    if not bw_ui.install():                         # --classic / BW_UI=0: this window only exists in the new look
        __import__("os").environ.pop("BW_UI", None)
        bw_ui.install()
import os
import subprocess
import sys
import tkinter as tk
from tkinter import messagebox, ttk

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bo3_asset_port as BAP  # noqa: E402
import bo7_texture_pack as TP  # noqa: E402
import bw_port_ui as P  # noqa: E402
from bw_port_ui import Page, field, words  # noqa: E402
import bw_ui as U  # noqa: E402
import camo_maker as CM  # noqa: E402

TITLE = "Blackwing BO3 Asset Port"
OURS = {"harvest": "Harvest", "mustafar": "Mustafar", "blackwing": "Blackwing Station"}
BO7 = {"zm_sat_firefly": "Ashes of the Damned", "zm_sat_ruby": "Astra Malorum", "zm_sat_hornet": "Kowakujo", "zm_sat_locust": "Totenreich",
       "zm_sat_mantis": "Paradox Junction", "zm_sat_scarab": "Rex Infernus"}
PICS = [("Pictures", "*.png *.jpg *.jpeg *.tga *.bmp *.webp")]


def bo7_running():
    try:
        import voice_maker_core as V
        return V.bo7_running()
    except Exception:  # noqa: BLE001
        return False


def tick(parent, text, var, command=None):
    return tk.Checkbutton(parent, text=text, variable=var, bg=parent.cget("bg"), fg=U.FG, **({"command": command} if command else {}))


def combo(var, values):
    return lambda parent: ttk.Combobox(parent, textvariable=var, values=values, width=12, state="readonly")


class App:
    def __init__(self, root):
        self.root, self.L = root, U.look_of(root)
        root.title(TITLE)
        root.geometry("1240x860")
        root.minsize(900, 600)
        self.keep, self.t_in, self.c_in = {}, [], []
        self.shell = U.Shell(root, "BO3 Asset Port", [
            ("asset", "One asset", self.tab_asset), ("table", "Whole map", self.tab_table), ("tex", "Texture pack", self.tab_texpack),
            ("camo", "Weapon camo", self.tab_camo_replacement), ("skins", "Gun skins", self.tab_bo3_weapon_skins),
            ("pack", "Model copies", self.tab_pack), ("test", "Texture test", self.tab_texture)])
        self.shell.console.say("Nothing goes into the game until you press \"Put it in the game\".")

    # ------------------------------------------------------------------ helpers
    def show(self, out, text):
        """a new report; the A / B / C / D lines stand out"""
        out.clear()
        for ln in text.split("\n"):
            out.say(ln, "head" if ln[:1] in ("A", "B", "C", "D") and ln[1:3] == "  " else "" if ln.endswith("missing: nothing") else None)
        out.see("1.0")

    def picture(self, label, path):
        """a preview picture, as wide as the page allows"""
        from PIL import Image, ImageTk
        if not path or not os.path.isfile(path):
            label.configure(image="", text="No preview yet")
            return
        w = max(300, self.shell.body.winfo_width() - 60)
        with Image.open(path) as im:
            im = im.convert("RGB")
            if im.width > w:
                im = im.resize((w, im.height * w // im.width))
            self.keep[str(label)] = ImageTk.PhotoImage(im)
        label.configure(image=self.keep[str(label)], text="")

    def preview(self, page, title):
        tk.Label(page.f, text=U.spaced(title), bg=U.BG, fg=U.HOLO, font=self.L.font(10, semi=True)).pack(anchor="w", pady=(12, 4))
        t = tk.Label(page.f, bg=U.BG, fg=U.DIM, anchor="w", text="No preview yet", font=self.L.font(10))
        t.pack(anchor="w", pady=(0, 14))
        return t

    def folder(self, page, d):
        if os.path.isdir(d):
            subprocess.Popen(["explorer", os.path.normpath(d)])
        else:
            page.verdict.show("warn", "Nothing made yet", "%s does not exist." % d)

    # ------------------------------------------------------------------ One asset
    def tab_asset(self, parent):
        self.p1 = p = Page(parent, "BO3 Asset Port", "Type a name from our BO3 maps and see every way it can come to BO7.")
        box = U.Panel(p.f, "Which asset")
        box.pack(fill="x", pady=(0, 10))
        self.name = tk.StringVar(value="zm_outbreak_autumn_barrel")
        self.map1 = tk.StringVar(value="harvest")
        self.conv = tk.BooleanVar(value=False)

        def entry(f):
            e = ttk.Entry(f, textvariable=self.name)
            e.bind("<Return>", lambda _e: self.do_port())
            return e
        field(box.inside, "BO3 model or sound name", entry, 0, 0, 2)
        field(box.inside, "From our map", combo(self.map1, ["harvest", "mustafar", "blackwing", "any"]), 2)
        tick(box.inside, "Also write an open copy of the model (.glb)", self.conv).grid(row=1, column=0, columnspan=3, sticky="w")
        self.out1 = p.out = P.Out(p.f, "What it can become", "A   a stock BO7 model that looks like it\nB   our picture on a BO7 surface\n"
                                  "C   the real model, for a loader that does not exist yet\nD   the sound")
        p.out.pack(fill="both", expand=True)
        p.hero("Find the way to BO7", "Only looks things up. Nothing goes into the game", self.do_port)
        return p

    def do_port(self):
        n, m, c = self.name.get().strip(), self.map1.get(), self.conv.get()
        if not n:
            return self.p1.verdict.show("warn", "Not yet", "Type the name of a BO3 asset first.")

        def done(r):
            self.show(self.out1, self.describe(r))
            a, d = r["paths"].get("A") or {}, r["paths"].get("D")
            if r.get("best") == "A":
                self.p1.verdict.show("good", "Works today: %s" % a.get("bo7_model"), "A stock BO7 model stands in for it. Likeness %s of 1." % a.get("score"))
            elif r.get("best") == "D":
                self.p1.verdict.show("good", "The sound can be used", (d or {}).get("how", ""))
            else:
                self.p1.verdict.show("warn", "Nothing works today yet", "The report says what is missing.")
        return self.p1.job("Looking for " + n, lambda say: BAP.port_asset(n, None if m == "any" else m, c), done)

    @staticmethod
    def describe(r):
        lines = ["%s  (%s, map %s)   works today: %s" % (r["name"], r["kind"], r.get("map"), r.get("best") or "nothing yet"), ""]
        a = r["paths"].get("A")
        if a:
            lines += ["A  SUBSTITUTE  [%s]" % a["status"],
                      "   BO7 stand-in: %s   scale %s  yaw %s  score %s" % (a.get("bo7_model"), a.get("scale"), a.get("yaw"), a.get("score")),
                      "   why: %s" % a.get("reason", "")]
            for alt in a.get("alternates") or []:
                lines.append("   alt: %s (%s)" % (alt.get("bo7_model"), alt.get("score")))
            lines.append("")
        b = r["paths"].get("B")
        if b:
            lines += ["B  TEXTURE RE-SKIN  [%s]" % b["status"], "   " + b["reason"],
                      "   BO3 textures: " + ", ".join(os.path.basename(x) for x in b["bo3_textures"]),
                      "   BO7 images we could target: " + (", ".join(b["targetable_bo7_images"]) or "none"),
                      "   needs: " + b["needs"], ""]
        c = r["paths"].get("C")
        if c:
            lines += ["C  REAL MODEL LATER  [%s]" % c["status"], "   source: %s (%s)" % (c["source"], c["source_kind"]),
                      "   open copy: %s" % c["glb"], "   missing: %s" % ("; ".join(c["missing"]) or "nothing"),
                      "   a loader needs: " + c["loader_needs"], ""]
        d = r["paths"].get("D")
        if d:
            lines += ["D  SOUND  [%s]" % d["status"], "   wav: %s" % d["wav"], "   " + d["how"]]
        return "\n".join(lines)

    # ------------------------------------------------------------------ Whole map
    def tab_table(self, parent):
        self.p2 = p = Page(parent, "Whole map", "Every BO3 asset of one of our maps, with the BO7 model that would stand in for it.")
        top = tk.Frame(p.f, bg=U.BG)
        top.pack(fill="x", pady=(0, 8))
        self.map2 = tk.StringVar(value="harvest")
        tk.Label(top, text="Our map", bg=U.BG, fg=U.GOLD_SOFT, font=self.L.font(10)).pack(side="left", padx=(2, 8))
        ttk.Combobox(top, textvariable=self.map2, values=list(BAP.MAPS), width=18, state="readonly").pack(side="left")
        self.find = U.Search(top, "Search an asset ...", lambda _t: self.fill_table())
        self.find.pack(side="right")
        box = tk.Frame(p.f, bg=U.FIELD, highlightthickness=1, highlightbackground=U.FIELD_LINE)
        box.pack(fill="both", expand=True)
        cols = ("bo3", "kind", "placements", "bo7", "score", "reason", "path_c")
        self.tree = ttk.Treeview(box, columns=cols, show="headings", height=8, selectmode="browse")
        for c, t, w in zip(cols, ("BO3 asset", "Kind", "Placed", "BO7 stand-in", "Score", "Why", "Real model"), (205, 58, 58, 225, 50, 200, 110)):
            self.tree.heading(c, text=t, anchor="w")
            self.tree.column(c, width=w, minwidth=w, anchor="w", stretch=c in ("bo3", "bo7", "reason"))
        for k, c in (("good", U.GOOD), ("fair", U.FG), ("weak", U.WARN), ("none", U.DIM)):
            self.tree.tag_configure(k, foreground=c)
        sb, sx = ttk.Scrollbar(box, orient="vertical", command=self.tree.yview), ttk.Scrollbar(box, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=sb.set, xscrollcommand=sx.set)
        sb.pack(side="right", fill="y")
        sx.pack(side="bottom", fill="x")
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.bind("<Double-1>", lambda e: self.tree.identify_row(e.y) and self.take_row())
        self.none = tk.Label(self.tree, text="Pick a map and press the gold button.", bg=U.FIELD, fg=U.DIM, font=self.L.font(10))
        self.none.place(relx=.5, rely=.5, anchor="center")
        self.table_rows = []
        self.cov = p.out = P.Out(p.f, "How much of the map", "Build the table to see how much of the map BO7 can show today.\n"
                                 "Double click a line to look at that asset.", height=4)
        p.out.pack(fill="x", pady=(10, 0))
        p.hero("Build the table", "Also saved as .json and .csv in the project's data folder", self.do_table)
        return p

    def do_table(self):
        m = self.map2.get()

        def work(_say):
            path, rows = BAP.write_table(m)
            return rows, BAP.coverage(m), path

        def done(r):
            self.table_rows, cov, path = r
            self.none.place_forget()
            self.fill_table()
            q = cov["A_quality"]
            self.cov.clear()
            self.cov.say("A  %s%% have a stock BO7 stand-in: %d good, %d fair, %d weak" % (cov["A_pct"], q["good_0_7"], q["fair_0_5"], q["weak"]), "")
            self.cov.say("B  %s%% could get our own texture today" % cov["B_pct"], "")
            self.cov.say("C  %s%% of the models are ready for a real model loader" % cov["C_pct"], "")
            if cov.get("D_pct") is not None:
                self.cov.say("D  %s%% of the sounds have a file" % cov["D_pct"], "")
            self.cov.see("1.0")
            self.p2.verdict.show("good", "%s: %d assets" % (OURS.get(m, m), len(self.table_rows)), "Saved as " + os.path.basename(path))
        self.p2.job("Building the table of " + OURS.get(m, m), work, done)

    def fill_table(self):
        want = self.find.get().lower()
        self.tree.delete(*self.tree.get_children())
        for x in self.table_rows:
            if want and want not in (x["bo3"] + " " + str(x["bo7"])).lower():
                continue
            s = x["score"]
            self.tree.insert("", "end", values=(x["bo3"], x["kind"], x["placements"], x["bo7"], "" if s is None else "%.2f" % s, x["reason"], x["path_c"]),
                             tags=("none" if s is None else "good" if s >= .7 else "fair" if s >= .5 else "weak",))

    def take_row(self):
        if self.tree.selection():
            self.name.set(self.tree.set(self.tree.selection()[0], "bo3"))
            self.map1.set(self.map2.get())
            self.shell.show("asset")

    # ------------------------------------------------------------------ Model copies
    def tab_pack(self, parent):
        self.p4 = p = Page(parent, "Model copies", "Every model of one of our maps as an open .glb file, for Blender or a later loader.")
        box = U.Panel(p.f, "Which map")
        box.pack(fill="x", pady=(0, 10))
        self.map4 = tk.StringVar(value="harvest")
        field(box.inside, "Our map", combo(self.map4, list(BAP.MAPS)), 0)
        field(box.inside, "The copies go into", lambda q: tk.Label(q, text=BAP.PACK or "The folder is not set on this PC", bg=U.CARD, fg=U.FG, anchor="w",
                                                                   font=self.L.font(10)), 1, 0, 2).grid_configure(sticky="nwe")
        self.out4 = p.out = P.Out(p.f, "Report", "Every model and how it went will stand here.")
        p.out.pack(fill="both", expand=True)
        p.hero("Make the .glb copies", "Nothing goes into the game", self.do_pack,
               ("Open the folder", "soft", lambda: self.folder(p, os.path.join(BAP.PACK, self.map4.get()))))
        return p

    def do_pack(self):
        m = self.map4.get()

        def done(r):
            path = os.path.join(BAP.PACK, m, "manifest.json")
            self.out4.say("\nmanifest: %s" % path)
            self.p4.verdict.show("good", "%d models looked at" % len((r or {}).get("models") or {}), "The list is in " + path)
        self.p4.job("Making the copies of " + OURS.get(m, m), lambda say: BAP.build_pack(m, log=say), done)

    # ------------------------------------------------------------------ Texture pack
    def tab_texpack(self, parent):
        import bo7_zone_db as Z
        self.p5 = p = Page(parent, "Texture pack", "Our own BO3 wall and floor pictures on the surfaces of a BO7 map.")
        self.t_steps = P.Steps(p.f, [("a", "1  Make a pack"), ("b", "2  Look at it"), ("c", "3  Put it in the game")])
        self.t_steps.pack(fill="x", pady=(0, 8))
        self.t_src = tk.StringVar(value="mustafar")
        self.t_map = tk.StringVar(value="zm_sat_firefly")
        P.Route(p.f, list(BAP.MAPS), self.t_src, list(Z.MAPS), self.t_map, {**OURS, **BO7}).pack(fill="x", pady=(0, 10))
        box = U.Panel(p.f, "Make a pack")
        box.pack(fill="x", pady=(0, 10))
        self.t_n = tk.IntVar(value=8)
        self.t_ch = tk.BooleanVar(value=True)
        row = tk.Frame(box.inside, bg=U.CARD)
        row.pack(fill="x")
        tk.Label(row, text="Surfaces", bg=U.CARD, fg=U.GOLD_SOFT, font=self.L.font(9)).pack(side="left", padx=(0, 8))
        ttk.Spinbox(row, from_=1, to=60, textvariable=self.t_n, width=4).pack(side="left")
        tick(row, "Only the ones with the best chance", self.t_ch).pack(side="left", padx=14)
        b2 = U.Button(row, text="Make the fair test", kind="neutral", command=self.tp_fair)
        b1 = U.Button(row, text="Match and make", kind="soft", command=self.tp_auto)
        b2.pack(side="right", padx=(8, 0))
        b1.pack(side="right")
        words(box.inside, "Not proven in a match yet. Make the fair test first: surfaces with pink numbers should change, blue ones are there to compare."
              ).pack(fill="x", pady=(10, 0))
        box = U.Panel(p.f, "Pack")
        box.pack(fill="x", pady=(0, 10))
        self.t_pack = tk.StringVar()
        row = tk.Frame(box.inside, bg=U.CARD)
        row.pack(fill="x")
        self.t_box = ttk.Combobox(row, textvariable=self.t_pack, width=34, state="readonly")
        self.t_box.pack(side="left")
        self.t_box.bind("<<ComboboxSelected>>", lambda _e: self.tp_show())
        self.t_state = words(row, fg=U.FG)
        self.t_state.pack(side="left", fill="x", expand=True, padx=14)
        words(box.inside, "A picture changes on every object that uses it. Kronos loads pictures when BO7 starts: put the pack in, start BO7, play, "
                          "take it out again.").pack(fill="x", pady=(10, 0))
        self.t_text = p.out = P.Out(p.f, "Check of the pack", "Make a pack first.", height=7)
        p.out.pack(fill="x")
        self.t_pic = self.preview(p, "Now in BO7 (left), ours (right)")
        self.t_hero = p.hero("Put it in the game", "", self.tp_install, ("Take all out", "danger", self.tp_restore))
        p.busy += [b1, b2]
        p.after_idle(self.tp_refresh)
        return p

    def tp_refresh(self, pick=None):
        st = TP.status()
        self.t_box.configure(values=st["packs"])
        if pick or (not self.t_pack.get() and st["packs"]):
            self.t_pack.set(pick or st["packs"][0])
        self.t_state.configure(text="In the game now: " + (", ".join(st["in_the_game"]) or "none"))
        self.t_in = st["in_the_game"]
        self.tp_show()

    def tp_show(self):
        n = self.t_pack.get()
        self.t_hero.set(sub="'%s' works after the next BO7 start, on every map" % n if n else "Make or pick a pack first")
        self.t_steps.done("a", bool(n))
        self.t_steps.done("c", n in self.t_in)         # this pack, not any one
        self.t_steps.at("b" if n else "a")
        if not n:
            return
        p = TP.jload(os.path.join(TP.PACKS, n, "pack.json"), {"rows": []})
        self.t_text.clear()
        self.t_text.say("%s: %d pictures for %s, %s MB" % (n, len(p["rows"]), BO7.get(p.get("map"), p.get("map")), p.get("memory_mb")), "head")
        for k, t in TP.check(n):
            self.t_text.say("%s: %s" % (k, t), "bad" if k == "STOP" else "warn")
        self.t_text.see("1.0")
        self.picture(self.t_pic, os.path.join(TP.PACKS, n, "preview.png"))

    def tp_made(self, p):
        self.tp_refresh(p["name"])
        self.p5.verdict.show("good", "%s is made" % p["name"], "Look at it below. It is not in the game yet.")

    def tp_auto(self):
        try:
            a = self.t_src.get(), self.t_map.get(), self.t_n.get(), self.t_ch.get()
        except tk.TclError:
            return self.p5.verdict.show("warn", "Not yet", "Surfaces has to be a number, 1 to 60.")
        return self.p5.job("Matching the surfaces", lambda say: TP.build(TP.plan_from_map(*a), log=say), self.tp_made)

    def tp_fair(self):
        m = self.t_map.get()
        self.p5.job("Making the fair test", lambda say: TP.build(TP.fair_test(m), log=say), self.tp_made)

    def tp_install(self):
        n = self.t_pack.get()
        if not n:
            return self.p5.verdict.show("warn", "Not yet", "Make or pick a pack first.")

        def done(_r):
            self.tp_refresh()
            self.p5.verdict.show("good", "%s is in the game" % n, "Start BO7 to see it. \"Take all out\" brings the normal pictures back.")
        if messagebox.askyesno(TITLE, "Put '%s' in the game? It works after the next BO7 start, for every map.\n"
                               "\"Take all out\" brings the normal pictures back." % n):
            self.p5.job("Putting %s in the game" % n, lambda say: TP.install(n), done)
        return None

    def tp_restore(self):
        def done(r):
            self.tp_refresh()
            self.p5.verdict.show("good", "The normal pictures are back", "They show after the next BO7 start. Taken out: " + (", ".join(r or []) or "nothing was in"))
        self.p5.job("Taking the packs out", lambda say: TP.restore(), done)

    # ------------------------------------------------------------------ Weapon camo
    def tab_camo_replacement(self, parent):
        self.p6 = p = Page(parent, "Weapon camo", "Your own picture as a BO7 weapon camo, on every gun that wears it.")
        self.c_steps = P.Steps(p.f, [("a", "1  Make the camo"), ("b", "2  Look at it"), ("c", "3  Put it in the game")])
        self.c_steps.pack(fill="x", pady=(0, 8))
        box = U.Panel(p.f, "Make a camo")
        box.pack(fill="x", pady=(0, 10))
        f = box.inside
        self.c_file, self.c_name, self.c_camo = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self.c_slots = tk.StringVar(value="0-6,21-27,35")
        P.Slot(f, "Your picture", self.c_file, "A square one looks best, it repeats over the gun", ("file",), PICS, need=True, bg=U.CARD,
               on_change=lambda: self.c_name.get() or self.c_name.set(os.path.splitext(os.path.basename(self.c_file.get()))[0])).pack(fill="x", pady=(0, 10))
        g = tk.Frame(f, bg=U.CARD)
        g.pack(fill="x")
        self.camo_names = sorted(TP.jload(CM.NAMES, {}))

        def fits():                                    # hundreds of names: the list shows the ones with the typed letters, a whole name shows all
            t = self.c_camo.get().strip().lower()
            return self.camo_names if t in self.camo_names else [n for n in self.camo_names if t in n.lower()] or self.camo_names

        def names(q):
            c = self.c_names = ttk.Combobox(q, textvariable=self.c_camo, values=self.camo_names, width=12)
            c.configure(postcommand=lambda: c.configure(values=fits()))
            return c
        field(g, "BO7 camo to change (type a part, open the list)", names, 0, 0, 2)
        field(g, "Name of yours", lambda q: ttk.Entry(q, textvariable=self.c_name, width=10), 2)
        field(g, "Slots", lambda q: ttk.Entry(q, textvariable=self.c_slots, width=10), 3)
        row = tk.Frame(f, bg=U.CARD)
        row.pack(fill="x", pady=(4, 0))
        b2 = U.Button(row, text="Make the number test", kind="neutral", command=self.cm_test)
        b1 = U.Button(row, text="Make the camo", kind="soft", command=self.cm_make)
        b2.pack(side="right", padx=(8, 0))
        b1.pack(side="right")
        words(row, "Changes a camo BO7 already has, it does not add one. Not proven in a match yet: the number test shows which slot is what.").pack(
            side="left", fill="x", expand=True, padx=(0, 14))
        box = U.Panel(p.f, "Camo")
        box.pack(fill="x", pady=(0, 10))
        self.c_pack = tk.StringVar()
        self.c_box = ttk.Combobox(box.inside, textvariable=self.c_pack, width=34, state="readonly")
        self.c_box.pack(side="left")
        self.c_box.bind("<<ComboboxSelected>>", lambda _e: self.cm_show())
        self.c_state = words(box.inside, fg=U.FG)
        self.c_state.pack(side="left", fill="x", expand=True, padx=14)
        self.c_text = p.out = P.Out(p.f, "Check of the camo", "Make a camo first.", height=5)
        p.out.pack(fill="x")
        self.c_pic = self.preview(p, "The slots")
        self.c_hero = p.hero("Put it in the game", "", self.cm_install, ("Take all out", "danger", self.cm_restore))
        p.busy += [b1, b2]
        p.after_idle(self.cm_refresh)
        return p

    def cm_refresh(self, pick=None):
        ps = [p["name"] for p in CM.packs()]
        self.c_box.configure(values=ps)
        if pick or (not self.c_pack.get() and ps):
            self.c_pack.set(pick or ps[0])
        now = CM.installed()
        self.c_state.configure(text="In the game now: " + (", ".join(now) or "none"))
        self.c_in = now
        self.cm_show()

    def cm_show(self):
        n = self.c_pack.get()
        self.c_hero.set(sub="'%s' works after the next BO7 start" % n if n else "Make or pick a camo first")
        self.c_steps.done("a", bool(n))
        self.c_steps.done("c", n in self.c_in)
        self.c_steps.at("b" if n else "a")
        if not n:
            return
        self.c_text.clear()
        for k, t in CM.check(n):
            self.c_text.say("%s: %s" % (k, t), "bad" if k == "STOP" else "warn")
        self.picture(self.c_pic, os.path.join(CM.MADE, n, "preview.png"))

    def cm_made(self, d):
        self.cm_refresh(d["name"])
        self.p6.verdict.show("good", "%s is made" % d["name"], "Look at it below. It is not in the game yet.")

    def cm_make(self):
        a = self.c_name.get().strip(), self.c_file.get().strip(), self.c_camo.get().strip(), self.c_slots.get()
        miss = [t for v, t in zip(a, ("a name", "a picture", "the BO7 camo to change")) if not v]
        if miss:
            return self.p6.verdict.show("warn", "Not yet", "Still needed: " + ", ".join(miss) + ".")
        return self.p6.job("Making " + a[0], lambda say: CM.make(*a), self.cm_made)

    def cm_test(self):
        c = self.c_camo.get().strip()
        if not c:
            return self.p6.verdict.show("warn", "Not yet", "Pick the BO7 camo to change first.")
        return self.p6.job("Making the number test", lambda say: CM.make_test(c), self.cm_made)

    def cm_install(self):
        n = self.c_pack.get()
        if not n:
            return self.p6.verdict.show("warn", "Not yet", "Make or pick a camo first.")

        def done(_r):
            self.cm_refresh()
            self.p6.verdict.show("good", "%s is in the game" % n, "Start BO7 to see it. \"Take all out\" brings the normal camo back.")
        if messagebox.askyesno(TITLE, "Put the camo '%s' in the game? It works after the next BO7 start." % n):
            self.p6.job("Putting %s in the game" % n, lambda say: CM.install(n), done)
        return None

    def cm_restore(self):
        def done(r):
            self.cm_refresh()
            self.p6.verdict.show("good", "The normal camos are back", "They show after the next BO7 start. Taken out: " + (", ".join(r or []) or "nothing was in"))
        self.p6.job("Taking the camos out", lambda say: CM.restore(), done)

    # ------------------------------------------------------------------ Gun skins
    def tab_bo3_weapon_skins(self, parent):
        self.p7 = p = Page(parent, "BO3 Gun Skin Library (offline)", "A normal and a Pack-a-Punch picture for one BO3 gun, kept together on this PC. "
                           "Not a skin in a game yet.")
        catalog = CM.bo3_weapon_catalog()
        self.ws_catalog = {"%s — %s" % (item["display_name"], item["id"]): item for item in catalog}
        self.ws_gun = tk.StringVar(value=next(iter(self.ws_catalog), ""))
        self.ws_name, self.ws_normal, self.ws_pap = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self.ws_same = tk.BooleanVar(value=False)
        self.ws_saved_lookup = {}
        g = tk.Frame(p.f, bg=U.BG)
        g.pack(fill="x", pady=(0, 6))
        field(g, "Gun (%d in the list)" % len(catalog), combo(self.ws_gun, list(self.ws_catalog)), 0)
        field(g, "Name of the skin", lambda q: ttk.Entry(q, textvariable=self.ws_name), 1)
        P.Slot(p.f, "Normal picture", self.ws_normal, "How the gun looks before Pack-a-Punch", ("file",), PICS, need=True,
               on_change=self.ws_preview).pack(fill="x", pady=(0, 8))
        self.ws_pap_slot = P.Slot(p.f, "Pack-a-Punch picture", self.ws_pap, "How it looks after Pack-a-Punch", ("file",), PICS, on_change=self.ws_preview)
        self.ws_pap_slot.pack(fill="x", pady=(0, 4))
        tick(p.f, "Use the normal picture for Pack-a-Punch too", self.ws_same, self.ws_preview).pack(anchor="w", pady=(0, 8))
        box = U.Panel(p.f, "Saved skins")
        box.pack(fill="x", pady=(0, 4))
        self.ws_saved = tk.StringVar()
        U.Button(box.inside, text="Look again", kind="ghost", command=self.ws_refresh).pack(side="right", padx=(8, 0))
        self.ws_saved_box = ttk.Combobox(box.inside, textvariable=self.ws_saved, state="readonly")
        self.ws_saved_box.pack(side="left", fill="x", expand=True)
        self.ws_saved_box.bind("<<ComboboxSelected>>", self.ws_select_saved)
        self.ws_preview_label = self.preview(p, "Preview")
        self.ws_info = p.out = P.Out(p.f, "About this skin", "Each saved skin holds normal.png, pack_a_punch.png, skin.json and a preview.\n"
                                     "Nothing is installed or uploaded. Whether a copy reached the Drive is not checked here.", height=6)
        p.out.pack(fill="both", expand=True)
        p.hero("Make the skin", "Saves both pictures as one skin on this PC", self.ws_create,
               ("Open the folder", "soft", lambda: self.folder(p, self.ws_saved_lookup.get(self.ws_saved.get(), {}).get("path") or CM.WEAPON_SKINS)))
        p.after_idle(self.ws_refresh)
        return p

    def ws_preview(self):
        from PIL import Image, ImageDraw, ImageTk
        normal_path = self.ws_normal.get()
        pap_path = normal_path if self.ws_same.get() else self.ws_pap.get()
        if not normal_path and not pap_path:
            self.ws_preview_label.configure(image="", text="No preview yet")
            return
        w, h, gap, top = 300, 300, 18, 34
        board = Image.new("RGB", (w * 2 + gap + 24, h + top + 18), (11, 19, 31))
        draw = ImageDraw.Draw(board)
        for index, (caption, path) in enumerate((("NORMAL", normal_path), ("PACK-A-PUNCH", pap_path))):
            x = 8 + index * (w + gap)
            draw.text((x, 8), caption, fill=(245, 245, 248))
            try:
                with Image.open(path) as source:
                    im = source.convert("RGBA")
                edge = min(im.size)
                left, y = (im.width - edge) // 2, (im.height - edge) // 2
                im = im.crop((left, y, left + edge, y + edge)).resize((w, h), Image.Resampling.LANCZOS)
                board.paste(im.convert("RGB"), (x, top))
            except (OSError, ValueError):
                draw.rectangle((x, top, x + w - 1, top + h - 1), fill=(16, 29, 46), outline=(42, 95, 138))
                draw.text((x + 10, top + 10), "This is not a picture" if path else "No picture yet", fill=(143, 168, 192))
        self.keep["bo3_skin_pair_live_preview"] = ImageTk.PhotoImage(board)
        self.ws_preview_label.configure(image=self.keep["bo3_skin_pair_live_preview"], text="")

    def ws_create(self):
        item = self.ws_catalog.get(self.ws_gun.get())
        name, normal = self.ws_name.get().strip(), self.ws_normal.get()
        pap = None if self.ws_same.get() else self.ws_pap.get()
        miss = [t for ok, t in ((item, "a gun"), (name, "a name"), (normal, "the normal picture"),
                                (pap or self.ws_same.get(), "a Pack-a-Punch picture (or the tick for the same one)")) if not ok]
        if miss:
            return self.p7.verdict.show("warn", "Not yet", "Still needed: " + ", ".join(miss) + ".")
        return self.p7.job("Making " + name, lambda say: CM.make_bo3_weapon_skin(item["id"], name, normal, pap), self.ws_created)

    @staticmethod
    def ws_label(x):
        return "%s — %s [%s/%s]" % (x.get("gun_name"), x.get("skin_name"), x.get("gun_id"), x.get("skin_id"))

    def ws_created(self, info):
        self.ws_refresh(self.ws_label(info))
        self.ws_tell(info)
        self.p7.verdict.show("good", "%s for the %s is made" % (info["skin_name"], info["gun_name"]), "Saved on this PC only. Not installed, not seen in a game.")

    def ws_refresh(self, pick=None):
        packs = CM.bo3_weapon_skin_packs()
        labels = [self.ws_label(x) for x in packs]
        self.ws_saved_lookup = dict(zip(labels, packs))
        self.ws_saved_box.configure(values=labels)
        if pick in labels:
            self.ws_saved.set(pick)
            self.ws_select_saved()
        elif not self.ws_saved.get() and labels:
            self.ws_saved.set(labels[0])
            self.ws_select_saved()
        elif not labels:
            self.ws_saved.set("")

    def ws_select_saved(self, _event=None):
        self.ws_tell(self.ws_saved_lookup.get(self.ws_saved.get(), {}))

    def ws_tell(self, info):
        if info.get("preview_path"):
            self.picture(self.ws_preview_label, info["preview_path"])
            self.show(self.ws_info, "Gun: %s (%s)\nSkin: %s\nFolder: %s\nIn a game: not installed, not tested. Drive copy: not checked." % (
                info.get("gun_name"), info.get("gun_id"), info.get("skin_name"), info.get("path")))

    # ------------------------------------------------------------------ Texture test
    def tab_texture(self, parent):
        self.p3 = p = Page(parent, "Texture test", "Can Kronos put our pictures on BO7 props and bodies? It can on menus. This test finds out for the world.")
        self.x_steps = P.Steps(p.f, [("a", "1  Make"), ("b", "2  Put in"), ("c", "3  Play"), ("d", "4  Check"), ("e", "5  Take out")])
        self.x_steps.pack(fill="x", pady=(0, 8))
        box = U.Panel(p.f, "The test pictures")
        box.pack(fill="x", pady=(0, 10))
        self.set3 = tk.StringVar(value="all")
        row = tk.Frame(box.inside, bg=U.CARD)
        row.pack(fill="x", pady=(0, 10))
        tk.Label(row, text="Test", bg=U.CARD, fg=U.GOLD_SOFT, font=self.L.font(9)).pack(side="left", padx=(0, 8))
        ttk.Combobox(row, textvariable=self.set3, values=["all", "prop", "skin"], width=8, state="readonly").pack(side="left")
        b2 = U.Button(row, text="Check after a game", kind="soft", command=self.t_status)
        b1 = U.Button(row, text="Only make the pictures", kind="neutral", command=self.t_stage)
        b2.pack(side="right", padx=(8, 0))
        b1.pack(side="right")
        for ln in HELP_TEXT:
            words(box.inside, ln, fg=U.FG).pack(fill="x", pady=(0, 4))
        self.out3 = p.out = P.Out(p.f, "Report", "What was made, put in and loaded will stand here.")
        p.out.pack(fill="both", expand=True)
        p.hero("Put it in the game", "Copies the test pictures into Kronos, with a backup. They show after the next BO7 start", self.t_install,
               ("Take the test out", "danger", self.t_uninstall))
        p.busy += [b1, b2]
        return p

    def t_stage(self):
        def done(r):
            self.out3.clear()
            for k, rows in r["sets"].items():
                self.out3.say(k.upper(), "head")
                for x in rows:
                    self.out3.say("  %s  %sx%s\n     look for: %s\n     used by: %s" % (x["name"], x["size"][0], x["size"][1], x["look"], x["used_by"]), "")
            self.out3.say("made for: %s" % r["install_to"], "dim")
            self.out3.see("1.0")
            self.x_steps.done("a")
            self.x_steps.at("b")
            self.p3.verdict.show("good", "The test pictures are made", "They are not in the game yet.")
        self.p3.job("Making the test pictures", lambda say: BAP.texture_test_stage(), done)

    def t_install(self):
        if bo7_running():
            return self.p3.verdict.show("bad", "BO7 is running", "Close it first. Nothing was changed.")
        w = self.set3.get()
        if not messagebox.askyesno(TITLE, "Copy the test pictures (%s) into Kronos? They show after the next BO7 start.\n"
                                   "\"Take the test out\" removes exactly these files." % w):
            return None

        def done(r):
            self.show(self.out3, "Put into Kronos:\n  " + "\n  ".join(r["installed"]) + "\nbackup: %s" % r["backup"])
            for k in "ab":
                self.x_steps.done(k)
            self.x_steps.at("c")
            self.p3.verdict.show("good", "The test is in the game", "Start BO7, look at the objects, then press \"Check after a game\".")
        return self.p3.job("Putting the test in the game", lambda say: BAP.texture_test_install(w), done)

    def t_status(self):
        def done(r):
            self.out3.clear()
            for x in r:
                self.out3.say("%s\n     in Kronos: %s   loaded at the last start: %s   texture: %s\n     look for: %s" % (
                    x["name"], "yes" if x["installed"] else "no", "yes" if x["loaded_last_launch"] else "no", x["texture"] or "-", x["look"]),
                    "good" if x["loaded_last_launch"] else "")
            self.out3.see("1.0")
            n, i = sum(x["loaded_last_launch"] for x in r), sum(x["installed"] for x in r)
            for k in "cd":
                self.x_steps.done(k, bool(n))
            self.x_steps.at("e" if n and i else "c" if i else "a")
            self.p3.verdict.show("good" if n else "warn", "%d of %d were loaded at the last start" % (n, len(r)),
                                 "%d are in Kronos now. Loaded is not the same as visible: only your eyes in the match can tell." % i)
        self.p3.job("Reading the last start", lambda say: BAP.texture_test_status(), done)

    def t_uninstall(self):
        def done(r):
            self.show(self.out3, "Taken out:\n  " + ("\n  ".join(r["removed"]) or "nothing") + "\nLeft alone (not ours):\n  " +
                      ("\n  ".join(r["kept_not_ours"]) or "nothing"))
            for k in "bcd":
                self.x_steps.done(k, False)
            self.x_steps.at("a")
            self.p3.verdict.show("good", "%d test pictures taken out" % len(r["removed"]), "Only our own test files are removed.")
        self.p3.job("Taking the test out", lambda say: BAP.texture_test_uninstall(), done)


HELP_TEXT = ("Props: play Ashes of the Damned with the Harvest layer on and look at the garden fence or a trash can, or spawn "
             "decor_training_target_01_big with Forge.",
             "Bodies: play any map and look at the zombies, or pick Luke Skywalker and look at the robe.",
             "Black and white or pink squares = it works. A normal look = it does not. The Texture pack page is the full version: it also "
             "reaches pictures without a known name.")


def main():
    try:
        import bw_paths
        bw_paths.boot(TITLE)
    except Exception:  # noqa: BLE001
        pass
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
