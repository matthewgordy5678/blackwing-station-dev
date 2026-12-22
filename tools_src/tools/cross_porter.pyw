r"""cross_porter.pyw - Blackwing Cross-Game Porter (window). Engine: tools\cross_porter_core.py (12-01, claude-cross-porter).

Port a CHARACTER (body / head / viewhands) or a WEAPON (view + world model + stats) from one CoD game to another,
from files already on disk (own mod assets, Mod Tools raw, Greyhound / Wraith / Cordycep exports, Asset Hub entries).
Three pages (12-22):
  Port          1 the games, 2 the files, 3 the gold button; the line under the games says full / partial / mapped-only and why.
  BO7 packages  the world-camo package (one BO3 picture on a stock BO7 gun) and the Kino hybrid package.
  What works    every game to every game.
Output: D:\zm_bo7_staging\ports\<name>_<from>_to_<to>\ (README.txt + port_report.json). Never writes into a game,
kronos\mods or the owner's BO3 project; local-only licences are blocked from publishing.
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
import json
import os
import subprocess
import sys
import tkinter as tk
from tkinter import ttk

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import bo7_hybrid_surface as HS  # noqa: E402
import bw_port_ui as P  # noqa: E402
from bw_port_ui import Page, field, words  # noqa: E402
import bw_ui as U  # noqa: E402
import cross_porter_core as CP  # noqa: E402

TITLE = CP.APP
LICENCES = ("auto", "own", "CC0", "CC-BY", "game-asset-local-only", "no-redistribute", "mod-tools-raw")
CLASSES = ("(from stats)",) + CP.CLASSES
FULL = {"bo3": "Black Ops III", "waw": "World at War", "bo1": "Black Ops", "cod4": "Call of Duty 4", "cod2": "Call of Duty 2",
        "bo2": "Black Ops II", "iw4x": "Modern Warfare 2 (2009)", "iw5": "Modern Warfare 3 (2011)", "bo7": "Black Ops 7",
        "bo4": "Black Ops 4", "cw": "Black Ops Cold War", "vg": "Vanguard", "mw2019": "Modern Warfare (2019)",
        "mw2022": "Modern Warfare II (2022)", "mw2023": "Modern Warfare III (2023)", "bo6": "Black Ops 6", "own": "My own / Blender"}
CODE = {v: k for k, v in FULL.items()}
LEVEL = {"full": ("good", "Full port"), "partial": ("warn", "Partial port"), "mapped": ("run", "Closest stock match"),
         "no": ("bad", "Not possible")}
MODELS = [("Models", "*.xmodel_export *.semodel *.obj *.gltf *.glb *.fbx *.cast")]
SLOTS = [("body", "Body model", "The character without the head: a file, or the folder of an export", "character", MODELS),
         ("head", "Head model", "Only when the head is a file of its own", "character", MODELS),
         ("hands", "Viewhands", "The arms you see in first person", "character", MODELS),
         ("view", "View model", "The gun in first person: a file, or the folder of an export", "weapon", MODELS),
         ("world", "World model", "The gun in third person", "weapon", MODELS),
         ("stats", "Stats", "JSON, weapon file or BO3 GDT. Empty = the stats of its class", "weapon", [("Stats", "*.json *.gdt *")]),
         ("texdir", "More textures", "A folder with pictures that are not next to the model", "both", [])]
NEVER = "Never a target, because of online anti-cheat: Black Ops 4, Cold War, Vanguard, Modern Warfare 2019 and newer, Black Ops 6. They only work as a source."


def _src_choices():
    return [FULL.get(k, k) for k in list(CP.GAMES) + list(CP.SOURCE_ONLY)]


def _dst_choices():
    return [FULL.get(k, k) for k in CP.GAMES]


Page.plain += (CP.PortError,)


class App:
    def __init__(self, root):
        self.root, self.L = root, U.look_of(root)
        root.title(TITLE)
        root.geometry("1240x860")
        root.minsize(900, 600)
        try:
            root.iconbitmap(os.path.join(HERE, "cross_porter.ico"))
        except tk.TclError:
            pass
        self.last_dir = None
        self.v = {k: tk.StringVar() for k in ("kind", "src", "dst", "name", "body", "head", "hands", "view", "world",
                                              "stats", "gun_key", "cls", "hints", "licence", "out", "texdir", "map",
                                              "pic", "camo", "carrier", "packs")}
        self.v["kind"].set("character")
        self.v["src"].set(_src_choices()[0])
        self.v["dst"].set(_dst_choices()[2])
        self.v["licence"].set("auto")
        self.v["cls"].set(CLASSES[0])
        self.v["out"].set(CP.out_root())
        self.guess = "sat_camo_base_05_zm"
        self.v["camo"].set(self.guess)
        self.carriers = {r["label"].split(" [")[0]: r["id"] for r in HS.carrier_options() if r["buildable"]}
        self.v["carrier"].set(next((k for k, i in self.carriers.items() if i == HS.DEFAULT_VERIFIED_CARRIER), ""))
        self.shell = U.Shell(root, "Cross-Game Porter", [("port", "Port", self.port_page), ("packs", "BO7 packages", self.packs_page),
                                                         ("table", "What works", self.table_page)])
        self.shell.page("packs")
        self.shell.page("table")
        for k in ("kind", "src", "dst"):
            self.v[k].trace_add("write", lambda *_: self._update())
        for k in ("body", "head", "hands", "view", "world", "stats", "name"):
            self.v[k].trace_add("write", lambda *_: self._ready())
        self._update()

    # ------------------------------------------------------------------ the Port page
    def kinds(self, parent):
        """Character | Weapon"""
        f = tk.Frame(parent, bg=U.BG)
        for k, t in (("character", "Character"), ("weapon", "Weapon")):
            b = U.Button(f, text=t, kind="ghost", padx=22, pady=7, command=lambda k=k: self.v["kind"].set(k))
            b.pack(side="left", padx=(0, 6))
            self.kind_b.append((k, b))
        return f

    def port_page(self, parent):
        self.kind_b, v = [], self.v
        self.p = p = Page(parent, "Cross-Game Porter", "Characters and guns from one Call of Duty to another, out of files you already have on this PC.")
        self.steps = P.Steps(p.f, [("games", "1  Pick the games"), ("files", "2  Pick the files"), ("port", "3  Port it")])
        self.steps.pack(fill="x", pady=(0, 8))
        top = tk.Frame(p.f, bg=U.BG)
        top.pack(fill="x", pady=(0, 10))
        self.kinds(top).pack(side="left")
        tk.Label(top, text="Name", bg=U.BG, fg=U.GOLD_SOFT, font=self.L.font(10)).pack(side="left", padx=(18, 8))
        self.name_e = ttk.Entry(top, textvariable=v["name"])
        self.name_e.pack(side="left", fill="x", expand=True)
        P.Route(p.f, _src_choices(), v["src"], _dst_choices(), v["dst"], {FULL[k]: CP.label(k) for k in FULL if k != "own"} | {FULL["own"]: "Own model"}
                ).pack(fill="x")
        row = tk.Frame(p.f, bg=U.BG)
        row.pack(fill="x", pady=(8, 10))
        self.light = tk.Label(row, bg=U.BG)
        self.light.pack(side="left", anchor="n", padx=(4, 8), pady=5)
        self.pair_head = tk.Label(row, bg=U.BG, fg=U.FG, font=self.L.font(11, semi=True))
        self.pair_head.pack(anchor="w")
        self.pair = words(row)
        self.pair.pack(fill="x")

        self.inp = tk.Frame(p.f, bg=U.BG)
        self.inp.pack(fill="x")
        self.rows = {}
        for key, label, hint, kind, types in SLOTS:
            self.rows[key] = (kind, P.Slot(self.inp, label, v[key], hint, ("folder",) if key == "texdir" else ("file", "folder"), types,
                                           need=key == "body", on_change=lambda k=key: self._picked(k)))
        self.rows["out"] = ("both", P.Slot(self.inp, "Ports go to", v["out"], "The usual ports folder", ("folder",), save=""))
        self.inp.bind("<Configure>", lambda e: self._grid())

        box = U.Panel(p.f, "Options")
        box.pack(fill="x", pady=(2, 10))
        f = box.inside
        self.opt = {}

        def entry(k):
            return lambda parent: ttk.Entry(parent, textvariable=v[k], width=10)

        def pick(k, vals):
            return lambda parent: ttk.Combobox(parent, textvariable=v[k], values=vals, state="readonly", width=10)
        field(f, "Words that describe it (to find the closest match)", entry("hints"), 0, 0, 2)
        field(f, "Licence (auto = found out)", pick("licence", LICENCES), 2)
        self.opt["character"] = [field(f, "BO2 map to prefer", entry("map"), 3)]
        self.opt["weapon"] = [field(f, "Gun class", pick("cls", CLASSES), 3), field(f, "Weapon Tool key", entry("gun_key"), 0, 1)]

        self.log = p.out = P.Out(p.f, "Report", "What was converted, what was replaced and what is left to do by hand will stand here.", height=9)
        p.out.pack(fill="both", expand=True)

        self.verdict = p.verdict
        self.go = p.hero("Port it", "", self.port, ("Open the folder", "soft", self.open_folder))
        return p

    def _grid(self):
        """one or two files next to each other"""
        kind, wide = self.v["kind"].get(), self.inp.winfo_width() > 1100
        shown = [w for k, w in self.rows.values() if k in (kind, "both")]
        if (now := (wide, kind)) == getattr(self, "_as", None):
            return
        self._as = now
        for _k, w in self.rows.values():
            w.grid_remove()
        for c in (0, 1):
            self.inp.grid_columnconfigure(c, weight=1 if c == 0 or wide else 0, uniform="s" if wide else "")
        for i, w in enumerate(shown):
            r, c = divmod(i, 2) if wide else (i, 0)
            w.grid(row=r, column=c, sticky="we", padx=(8 if c else 0, 0), pady=(0, 8))

    def _update(self):
        kind = self.v["kind"].get()
        for k, b in self.kind_b:
            b.configure(kind="on" if k == kind else "ghost")
        self._grid()
        for k, fields in self.opt.items():
            for f in fields:
                f.grid() if k == kind else f.grid_remove()
        s, d = self._key("src"), self._key("dst")
        lv, why = CP.pair_support(s, d, kind)
        col, head = LEVEL.get(lv, ("dim", lv))
        self.light.configure(image=self.L.ball(11, P.COL[col]))
        self.pair_head.configure(text="%s to %s: %s" % (CP.label(s), CP.label(d), head))
        self.pair.configure(text=why[:1].upper() + why[1:])
        self.fill_table()
        self._ready()

    def _missing(self):
        """what still has to be picked, in words"""
        g = lambda k: self.v[k].get().strip()  # noqa: E731
        return [t for ok, t in ((g("body") or g("kind") != "character", "a body model"), (g("name"), "a name")) if not ok]

    def _ready(self):
        if getattr(self.p, "_bw_job", False):
            return
        miss = self._missing()
        gone = [t for k, t, _h, kind, _y in SLOTS if kind == self.v["kind"].get() and (p := self.v[k].get().strip()) and not os.path.exists(p)]
        self.go.set("Port it", "Still needed: " + " and ".join(miss) if miss else "Not there any more: " + ", ".join(gone) if gone else
                    "Writes a new folder, never into a game or your mods")
        self.steps.done("games")
        self.steps.done("files", not (miss or gone))
        self.steps.done("port", False)
        self.steps.at("files" if miss or gone else "port")

    def _key(self, var):
        return CODE.get(self.v[var].get(), self.v[var].get())

    def _picked(self, key):
        p = self.v[key].get().strip()
        if p and key in ("body", "view", "world") and not self.v["name"].get():
            self.v["name"].set(os.path.splitext(os.path.basename(p.rstrip("/\\")))[0])

    # ------------------------------------------------------------------ actions
    def port(self):
        name = self.v["name"].get().strip()
        if self._missing():
            if not name:
                self.name_e.focus_set()
            return self.verdict.show("warn", "Not yet", "Still needed: " + " and ".join(self._missing()) + ".")
        kind, texdir = self.v["kind"].get(), self.v["texdir"].get().strip()
        g = {k: self.v[k].get().strip() or None for k in ("body", "head", "hands", "view", "world", "stats", "out")}
        t = {k: self.v[k].get().strip() for k in ("map", "gun_key", "cls")}
        hints = self.v["hints"].get()
        args = dict(name=name, src=self._key("src"), dst=self._key("dst"), licence=self.v["licence"].get(), out=g["out"],
                    texture_dirs=[texdir] if texdir else [])

        def work(say):
            args["log"] = say
            if kind == "character":
                r = CP.port_character(body=g["body"], head=g["head"], hands=g["hands"], hints=hints, prefer_map=t["map"], **args)
            else:
                r = CP.port_weapon(view=g["view"], world=g["world"], stats=g["stats"], gun_key=t["gun_key"],
                                   cls="" if t["cls"].startswith("(") else t["cls"], **args)
            if args["dst"] == "bo7" and texdir:
                try:
                    candidates = HS.scan_texture_directory(texdir)
                    with open(os.path.join(r["dir"], "hybrid_texture_candidates.json"), "w", encoding="utf-8") as fh:
                        json.dump(candidates, fh, indent=2)
                    say("BO7 hybrid texture name scan: %d files, %d exact Mustafar fixture name matches" % (
                        candidates["scanned_count"], candidates["exact_live_fixture_name_matches"]))
                    say("Candidates target stock AK-27 camo props only; ordinary stock world materials remain unchanged.")
                except (OSError, ValueError) as exc:
                    say("Hybrid texture candidate scan skipped: %s" % exc, "warn")
            say("")
            say(CP.readme(r))
            return r

        def done(r):
            self.last_dir = r["dir"]
            self.p.newest()
            self.steps.done("port")
            n = [len(r.get(k) or []) for k in ("converted", "mapped", "manual", "warnings")]
            self.verdict.show("warn" if n[2] or n[3] else "good", "%s is ported" % name,
                              "%d converted, %d replaced by stock, %d to do by hand, %d warning%s. Not tested in a game." % (*n, "" if n[3] == 1 else "s"))
        self.p.job("Porting " + name, work, done, self._ready)

    def open_folder(self):
        d = self.last_dir or self.v["out"].get()
        if d and os.path.isdir(d):
            subprocess.Popen(["explorer", os.path.normpath(d)])
        else:
            self.verdict.show("warn", "Nothing ported yet", "%s does not exist." % d)

    # ------------------------------------------------------------------ the BO7 packages page
    def packs_page(self, parent):
        v = self.v
        self.k = p = Page(parent, "BO7 packages", "Folders for BO7 with stock parts. They are only made here: nothing is installed or started.")
        P.Slot(p.f, "New packages go into", v["packs"], "Pick the folder that gets the new package", ("folder",), need=True).pack(fill="x", pady=(0, 10))
        box = U.Panel(p.f, "World camo")
        box.pack(fill="x", pady=(0, 10))
        f = box.inside
        words(f, "One original BO3 picture on a stock BO7 gun that stands in the world. Size and fit are estimated. Only the AK-27 was seen working "
                 "in the game. Your model itself is not converted.").pack(fill="x", pady=(0, 8))
        P.Slot(f, "Picture", v["pic"], "One original BO3 texture", ("file",), [("Pictures", "*.png *.tga *.tif *.tiff *.jpg *.jpeg *.bmp")], need=True,
               on_change=self._pictured, bg=U.CARD).pack(fill="x", pady=(0, 10))
        g = tk.Frame(f, bg=U.CARD)
        g.pack(fill="x")
        field(g, "BO7 camo to use", lambda q: ttk.Entry(q, textvariable=v["camo"], width=10), 0)
        field(g, "Gun that carries it", lambda q: ttk.Combobox(q, textvariable=v["carrier"], values=list(self.carriers), state="readonly", width=10), 1)
        box = U.Panel(p.f, "Kino hybrid")
        box.pack(fill="x", pady=(0, 10))
        self.kino_btn = U.Button(box.inside, text="Make the Kino package", kind="soft", padx=18, command=self.prepare_kino_hybrid_package)
        self.kino_btn.pack(side="right", padx=(16, 0))
        words(box.inside, "Kino on the stock building of Ashes of the Damned, plus its entry on the map picker. Walls, zombie paths, scripts and the menu "
                          "are not tested.").pack(side="left", fill="x", expand=True)
        p.out = P.Out(p.f, "Report", "What the package holds will stand here.", height=8)
        p.out.pack(fill="both", expand=True)
        self.pack_verdict = p.verdict
        self.hybrid_btn = p.hero("Make the camo package", "Writes a new folder, never into the game", self.prepare_hybrid_texture,
                                 ("Open the folder", "soft", self.open_pack))
        self.pack_dir = None
        p.busy.append(self.kino_btn)
        return p

    def open_pack(self):
        d = self.pack_dir or self.v["packs"].get()
        if d and os.path.isdir(d):
            subprocess.Popen(["explorer", os.path.normpath(d)])
        else:
            self.pack_verdict.show("warn", "Nothing made yet", "Pick a folder and make a package first.")

    def _pictured(self):
        """a picture we know brings its camo with it; a name the user typed stays"""
        p = self.v["pic"].get()
        if p and self.v["camo"].get().strip() in ("", self.guess):
            self.guess = HS.suggest_camo(p).get("camo") or "sat_camo_base_05_zm"
            self.v["camo"].set(self.guess)

    def _parent(self):
        d = self.v["packs"].get().strip()
        if not os.path.isdir(d):
            self.pack_verdict.show("warn", "Not yet", "Pick the folder for the new package first.")
            return None
        return d

    def prepare_hybrid_texture(self):
        source = self.v["pic"].get().strip()
        if not os.path.isfile(source):
            return self.pack_verdict.show("warn", "Not yet", "Pick one original BO3 picture first.")
        parent = self._parent()
        if not parent:
            return None
        camo, carrier_id = self.v["camo"].get().strip(), self.carriers.get(self.v["carrier"].get(), self.v["carrier"].get())
        experimental = carrier_id.strip().lower() not in ("ak27", "ak27_baseline", "sat_ar_kite_mp")
        slug = os.path.splitext(os.path.basename(source))[0].lower().replace(" ", "_")[:48]
        output = os.path.join(parent, "Blackwing_Port_Hybrid_" + slug)

        def work(say):
            report = HS.prepare_package(source, output, camo_name=camo, carrier_id=carrier_id, allow_experimental=experimental)
            say("Hybrid visual package: %s" % output)
            say("Texture auto-match: %s (%s)" % (report["source"].get("live_fixture_label") or "unmatched",
                                                 "verified source hash" if report["source"]["live_fixture_match"] else "not live-verified"))
            say("Carrier: %s (%s). Dimensions and UV alignment remain estimated/unverified." % (
                report["carrier"]["display_name"],
                "live verified" if report["carrier"]["live_world_camo_verified"] else "experimental"))
            say("This does not convert or register the original model.")
            say("No installation or BO7 launch was performed.")
            return output

        def done(d):
            self.pack_dir = d
            self.pack_verdict.show("good", "The camo package is made", "Not installed, not tested in the game. " + d)
        return self.k.job("Making the camo package", work, done)

    def prepare_kino_hybrid_package(self):
        """Use Map Maker's shared package builder; this never deploys or launches BO7."""
        parent = self._parent()
        if not parent:
            return None
        base = os.path.join(parent, "Blackwing_Kino_Hybrid")
        output, suffix = base, 2
        while os.path.exists(output):
            output = "%s_%d" % (base, suffix)
            suffix += 1

        def work(say):
            report = HS.prepare_kino_hybrid_package(output)
            say("Kino hybrid package: %s" % report["package_zip"])
            say("Earth selector metadata upserted once; host target=%s; native=%s; Play=%s" % (
                report["selector_entry"].get("hybrid_host_map"), report["native_bo7_certified"], report["play_enabled"]))
            say("Uses stock Ashes architecture; collision, waypoints, GSC and menu routing remain unverified. Nothing installed or launched.")
            return report["output_dir"]

        def done(d):
            self.pack_dir = d
            self.pack_verdict.show("good", "The Kino package is made", "Not installed, not tested in the game. " + d)
        return self.k.job("Making the Kino package", work, done)

    # ------------------------------------------------------------------ the What works page
    def table_page(self, parent):
        self.t = p = Page(parent, "What works", "Every game to every game. This is what the porter can write, not what was seen in a match.")
        top = tk.Frame(p.f, bg=U.BG)
        top.pack(fill="x", pady=(0, 8))
        self.kinds(top).pack(side="left")
        self.find = U.Search(top, "Search a game ...", lambda _t: self.fill_table())
        self.find.pack(side="right")
        box = tk.Frame(p.f, bg=U.FIELD, highlightthickness=1, highlightbackground=U.FIELD_LINE)
        box.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(box, columns=("src", "dst", "lv", "why"), show="headings", height=8, selectmode="browse")
        for c, t, w in (("src", "From", 160), ("dst", "To", 160), ("lv", "Result", 210), ("why", "Why", 300)):
            self.tree.heading(c, text=t, anchor="w")
            self.tree.column(c, width=w, minwidth=90, anchor="w", stretch=c == "why")
        for k, (col, _t) in LEVEL.items():
            self.tree.tag_configure(k, foreground=P.COL[col])
        sb = ttk.Scrollbar(box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._why())
        self.tree.bind("<Double-1>", lambda e: self.tree.identify_row(e.y) and self._take())
        self.why = words(p.foot, "Click a line to read all of it, double click to use it.", fg=U.FG, size=10, height=3)
        self.why.pack(fill="x")
        words(p.foot, NEVER).pack(fill="x", pady=(4, 0))
        self.fill_table()
        return p

    def fill_table(self):
        if not hasattr(self, "why"):
            return
        kind, want = self.v["kind"].get(), self.find.get().lower()
        self.lines = {}
        self.tree.delete(*self.tree.get_children())
        self.why.configure(text="Click a line to read all of it, double click to use it.")
        for s, d, lv, why in CP.matrix(kind):
            a, b = FULL.get(s, s), FULL.get(d, d)
            if want and want not in " ".join((a, b, s, d, CP.label(s), CP.label(d))).lower():
                continue
            self.lines[self.tree.insert("", "end", values=(a, b, LEVEL.get(lv, ("", lv))[1], why[:1].upper() + why[1:]), tags=(lv,))] = (a, b, why)

    def _why(self):
        if self.tree.selection():
            a, b, why = self.lines[self.tree.selection()[0]]
            self.why.configure(text="%s to %s: %s." % (a, b, why))

    def _take(self):
        if self.tree.selection():
            a, b, _w = self.lines[self.tree.selection()[0]]
            self.v["src"].set(a)
            self.v["dst"].set(b)
            self.shell.show("port")

    def table(self):
        self.shell.show("table")

    def menu_to_side(self):
        """the shared Asset Review menu: its commands stand at the bottom of the side bar instead of on a menu line of their own"""
        bar = self.root.nametowidget(self.root.cget("menu"))
        for m in bar.winfo_children():
            for i in range((m.index("end") or 0) + 1):
                self.shell.bar.add_action(m.entrycget(i, "label"), lambda m=m, i=i: m.invoke(i))
        self.root.configure(menu="")


def main():
    try:
        import bw_paths
        bw_paths.boot(TITLE)
    except Exception:  # noqa: BLE001
        pass
    root = tk.Tk()
    app = App(root)
    from shared_asset_review import attach
    attach(root, skeleton=False)
    app.menu_to_side()
    root.mainloop()


if __name__ == "__main__":
    main()
