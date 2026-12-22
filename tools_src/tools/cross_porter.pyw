r"""cross_porter.pyw - Blackwing Cross-Game Porter (window). Engine: tools\cross_porter_core.py (12-01, claude-cross-porter).

Port a CHARACTER (body / head / viewhands) or a WEAPON (view + world model + stats) from one CoD game to another,
from files already on disk (own mod assets, Mod Tools raw, Greyhound / Wraith / Cordycep exports, Asset Hub entries).
Top     what + from / to games + name; the pair line says full / partial / mapped-only and why.
Middle  the input files (file or folder each) + hint words (for nearest-model matching) + licence (auto = detect).
Bottom  Port, Open folder, Support table; the log and the report.
Output: D:\zm_bo7_staging\ports\<name>_<from>_to_<to>\ (README.txt + port_report.json). Never writes into a game,
kronos\mods or the owner's BO3 project; local-only licences are blocked from publishing.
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
import json
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import cross_porter_core as CP  # noqa: E402
import bo7_hybrid_surface as HS  # noqa: E402

TITLE = CP.APP
LICENCES = ("auto", "own", "CC0", "CC-BY", "game-asset-local-only", "no-redistribute", "mod-tools-raw")
CLASSES = ("(from stats)",) + CP.CLASSES


def _src_choices():
    return ["%s - %s" % (k, CP.label(k)) for k in list(CP.GAMES) + list(CP.SOURCE_ONLY)]


def _dst_choices():
    return ["%s - %s" % (k, CP.label(k)) for k in CP.GAMES]


class App:
    def __init__(self, root):
        self.root = root
        root.title(TITLE)
        root.geometry("1100x780")
        try:
            root.iconbitmap(os.path.join(HERE, "cross_porter.ico"))
        except tk.TclError:
            pass
        self.q = queue.Queue()
        self.last_dir = None
        self.v = {k: tk.StringVar() for k in ("kind", "src", "dst", "name", "body", "head", "hands", "view", "world",
                                               "stats", "gun_key", "cls", "hints", "licence", "out", "texdir", "map",
                                               "pair")}
        self.v["kind"].set("character")
        self.v["src"].set(_src_choices()[0])
        self.v["dst"].set(_dst_choices()[2])
        self.v["licence"].set("auto")
        self.v["cls"].set(CLASSES[0])
        self.v["out"].set(CP.out_root())
        self._build()
        for k in ("kind", "src", "dst"):
            self.v[k].trace_add("write", lambda *_: self._update())
        self._update()
        root.after(150, self._pump)

    # ------------------------------------------------------------------ layout
    def _build(self):
        f = ttk.Frame(self.root, padding=8)
        f.pack(fill="both", expand=True)
        top = ttk.LabelFrame(f, text="What to port", padding=6)
        top.pack(fill="x")
        ttk.Radiobutton(top, text="Character", value="character", variable=self.v["kind"]).grid(row=0, column=0)
        ttk.Radiobutton(top, text="Weapon", value="weapon", variable=self.v["kind"]).grid(row=0, column=1)
        ttk.Label(top, text="From").grid(row=0, column=2, padx=(16, 2))
        ttk.Combobox(top, textvariable=self.v["src"], values=_src_choices(), state="readonly", width=26).grid(
            row=0, column=3)
        ttk.Label(top, text="To").grid(row=0, column=4, padx=(12, 2))
        ttk.Combobox(top, textvariable=self.v["dst"], values=_dst_choices(), state="readonly", width=20).grid(
            row=0, column=5)
        ttk.Label(top, text="Name").grid(row=0, column=6, padx=(12, 2))
        ttk.Entry(top, textvariable=self.v["name"], width=24).grid(row=0, column=7)
        self.pair = ttk.Label(top, textvariable=self.v["pair"], wraplength=1040, foreground="#1d5fa8")
        self.pair.grid(row=1, column=0, columnspan=8, sticky="w", pady=(6, 0))

        self.inp = ttk.LabelFrame(f, text="Input files (a file, or a folder: the best model inside is used)", padding=6)
        self.inp.pack(fill="x", pady=6)
        self.rows = {}
        spec = [("body", "Body model *", "character"), ("head", "Head model", "character"),
                ("hands", "Viewhands model", "character"), ("view", "View model (1st person)", "weapon"),
                ("world", "World model (3rd person)", "weapon"),
                ("stats", "Stats (JSON / weapon file / BO3 GDT)", "weapon"), ("texdir", "Extra texture folder", "both")]
        for i, (key, text, kind) in enumerate(spec):
            lab = ttk.Label(self.inp, text=text, width=34)
            ent = ttk.Entry(self.inp, textvariable=self.v[key], width=90)
            b1 = ttk.Button(self.inp, text="File...", command=lambda k=key: self._pick(k, False))
            b2 = ttk.Button(self.inp, text="Folder...", command=lambda k=key: self._pick(k, True))
            self.rows[key] = (kind, (lab, ent, b1, b2), i)
        opt = ttk.Frame(self.inp)
        self.opt = opt
        ttk.Label(opt, text="Hint words (nearest-model match)").pack(side="left")
        ttk.Entry(opt, textvariable=self.v["hints"], width=28).pack(side="left", padx=4)
        ttk.Label(opt, text="Weapon Tool key").pack(side="left", padx=(8, 2))
        ttk.Entry(opt, textvariable=self.v["gun_key"], width=18).pack(side="left")
        ttk.Label(opt, text="Class").pack(side="left", padx=(8, 2))
        ttk.Combobox(opt, textvariable=self.v["cls"], values=CLASSES, state="readonly", width=12).pack(side="left")
        ttk.Label(opt, text="Licence").pack(side="left", padx=(8, 2))
        ttk.Combobox(opt, textvariable=self.v["licence"], values=LICENCES, state="readonly", width=22).pack(side="left")
        ttk.Label(opt, text="BO2 map").pack(side="left", padx=(8, 2))
        ttk.Entry(opt, textvariable=self.v["map"], width=10).pack(side="left")

        bar = ttk.Frame(f)
        bar.pack(fill="x")
        ttk.Label(bar, text="Output root").pack(side="left")
        ttk.Entry(bar, textvariable=self.v["out"], width=50).pack(side="left", padx=4)
        self.go = ttk.Button(bar, text="Port", command=self.port)
        self.go.pack(side="left", padx=4)
        ttk.Button(bar, text="Open folder", command=self.open_folder).pack(side="left", padx=2)
        self.hybrid_btn = ttk.Button(bar, text="World-camo package…", command=self.prepare_hybrid_texture)
        self.hybrid_btn.pack(side="left", padx=2)
        self.kino_btn = ttk.Button(bar, text="Kino hybrid package…", command=self.prepare_kino_hybrid_package)
        self.kino_btn.pack(side="left", padx=2)
        ttk.Button(bar, text="Support table", command=self.table).pack(side="left", padx=2)
        ttk.Button(bar, text="Clear log", command=lambda: self.log.delete("1.0", "end")).pack(side="left", padx=2)
        self.log = tk.Text(f, height=22, wrap="word", font=("Consolas", 9))
        self.log.pack(fill="both", expand=True, pady=(6, 0))

    def _update(self):
        kind = self.v["kind"].get()
        for key, (k, widgets, i) in self.rows.items():
            show = k in (kind, "both")
            for c, w in enumerate(widgets):
                if show:
                    w.grid(row=i, column=c, sticky="we" if c == 1 else "w", padx=2, pady=1)
                else:
                    w.grid_remove()
        self.opt.grid(row=20, column=0, columnspan=4, sticky="w", pady=(6, 0))
        s, d = self._key("src"), self._key("dst")
        if hasattr(self, "hybrid_btn"):
            self.hybrid_btn.configure(state=("normal" if d == "bo7" else "disabled"))
        if hasattr(self, "kino_btn"):
            self.kino_btn.configure(state=("normal" if d == "bo7" else "disabled"))
        lv, why = CP.pair_support(s, d, kind)
        self.v["pair"].set("%s -> %s: %s - %s" % (CP.label(s), CP.label(d), lv.upper(), why))

    def _key(self, var):
        return self.v[var].get().split(" - ")[0].strip()

    def _pick(self, key, folder):
        if folder:
            p = filedialog.askdirectory(title="Pick a folder")
        else:
            p = filedialog.askopenfilename(title="Pick a file", filetypes=[
                ("models / stats", "*.xmodel_export *.semodel *.obj *.gltf *.glb *.fbx *.cast *.json *.gdt *"),
                ("all files", "*.*")])
        if p:
            self.v[key].set(p)
            if not self.v["name"].get() and key in ("body", "view", "world"):
                self.v["name"].set(os.path.splitext(os.path.basename(p.rstrip("/\\")))[0])

    # ------------------------------------------------------------------ actions
    def say(self, msg):
        self.q.put(str(msg))

    def _pump(self):
        try:
            while True:
                m = self.q.get_nowait()
                if isinstance(m, tuple) and m[0] == "done":
                    self.go.configure(state="normal")
                    if hasattr(self, "kino_btn"):
                        self.kino_btn.configure(state="normal")
                    continue
                self.log.insert("end", m + "\n")
                self.log.see("end")
        except queue.Empty:
            pass
        self.root.after(150, self._pump)

    def port(self):
        name = self.v["name"].get().strip()
        if not name:
            messagebox.showwarning(TITLE, "Give the port a name first.")
            return
        kind = self.v["kind"].get()
        args = dict(name=name, src=self._key("src"), dst=self._key("dst"), licence=self.v["licence"].get(),
                    out=self.v["out"].get().strip() or None,
                    texture_dirs=[self.v["texdir"].get()] if self.v["texdir"].get() else [], log=self.say)
        g = lambda k: self.v[k].get().strip() or None  # noqa: E731
        self.go.configure(state="disabled")

        def run():
            try:
                if kind == "character":
                    r = CP.port_character(body=g("body"), head=g("head"), hands=g("hands"), hints=self.v["hints"].get(),
                                          prefer_map=self.v["map"].get().strip(), **args)
                else:
                    cls = self.v["cls"].get()
                    r = CP.port_weapon(view=g("view"), world=g("world"), stats=g("stats"),
                                       gun_key=self.v["gun_key"].get().strip(),
                                       cls="" if cls.startswith("(") else cls, **args)
                self.last_dir = r["dir"]
                if args["dst"] == "bo7" and self.v["texdir"].get().strip():
                    try:
                        candidates = HS.scan_texture_directory(self.v["texdir"].get().strip())
                        path = os.path.join(r["dir"], "hybrid_texture_candidates.json")
                        with open(path, "w", encoding="utf-8") as fh:
                            json.dump(candidates, fh, indent=2)
                        self.say("BO7 hybrid texture name scan: %d files, %d exact Mustafar fixture name matches" % (
                            candidates["scanned_count"], candidates["exact_live_fixture_name_matches"]))
                        self.say("Candidates target stock AK-27 camo props only; ordinary stock world materials remain unchanged.")
                    except (OSError, ValueError) as exc:
                        self.say("Hybrid texture candidate scan skipped: %s" % exc)
                self.say("")
                self.say(CP.readme(r))
            except CP.PortError as e:
                self.say("ERROR: %s" % e)
            except Exception as e:  # noqa: BLE001 - show it in the log, keep the window alive
                import traceback
                self.say("ERROR: %s\n%s" % (e, traceback.format_exc()))
            finally:
                self.q.put(("done",))
        threading.Thread(target=run, daemon=True).start()

    def open_folder(self):
        d = self.last_dir or self.v["out"].get()
        if d and os.path.isdir(d):
            subprocess.Popen(["explorer", os.path.normpath(d)])
        else:
            messagebox.showinfo(TITLE, "Nothing ported yet (%s does not exist)." % d)

    def prepare_hybrid_texture(self):
        if self._key("dst") != "bo7":
            messagebox.showinfo(TITLE, "Select BO7 as the destination first.")
            return
        source = filedialog.askopenfilename(parent=self.root, title="Choose one original BO3 texture",
                                            filetypes=(("Image files", "*.png *.tga *.tif *.tiff *.jpg *.jpeg *.bmp"),
                                                       ("All files", "*.*")))
        if not source:
            return
        match = HS.suggest_camo(source)
        camo = simpledialog.askstring(TITLE, "BO7 camo name:",
                                      initialvalue=match.get("camo") or "sat_camo_base_05_zm", parent=self.root)
        if camo is None:
            return
        options = "\n".join("%s — %s" % (r["id"], r["label"]) for r in HS.carrier_options() if r["buildable"])
        carrier_id = simpledialog.askstring(TITLE,
                                            "Enter an exact carrier profile ID. Unknown IDs stop; they never fall back to AK-27.\n\n" + options,
                                            initialvalue=HS.DEFAULT_VERIFIED_CARRIER, parent=self.root)
        if carrier_id is None:
            return
        experimental = carrier_id.strip().lower() not in ("ak27", "ak27_baseline", "sat_ar_kite_mp")
        parent = filedialog.askdirectory(parent=self.root, title="Choose a parent folder for a new hybrid package")
        if not parent:
            return
        slug = os.path.splitext(os.path.basename(source))[0].lower().replace(" ", "_")[:48]
        output = os.path.join(parent, "Blackwing_Port_Hybrid_" + slug)

        def run():
            try:
                report = HS.prepare_package(source, output, camo_name=camo, carrier_id=carrier_id,
                                            allow_experimental=experimental)
                self.say("Hybrid visual package: %s" % output)
                self.say("Texture auto-match: %s (%s)" % (report["source"].get("live_fixture_label") or "unmatched",
                                                           "verified source hash" if report["source"]["live_fixture_match"] else "not live-verified"))
                self.say("Carrier: %s (%s). Dimensions and UV alignment remain estimated/unverified." % (
                    report["carrier"]["display_name"],
                    "live verified" if report["carrier"]["live_world_camo_verified"] else "experimental"))
                self.say("This does not convert or register the original model.")
                self.say("No installation or BO7 launch was performed.")
            except Exception as exc:  # noqa: BLE001 - keep the porter UI responsive
                self.say("Hybrid package failed: %s" % exc)
        threading.Thread(target=run, daemon=True).start()

    def prepare_kino_hybrid_package(self):
        """Use Map Maker's shared package builder; this never deploys or launches BO7."""
        if self._key("dst") != "bo7":
            messagebox.showinfo(TITLE, "Select BO7 as the destination first.")
            return
        parent = filedialog.askdirectory(parent=self.root, title="Choose a parent folder for the Kino hybrid package")
        if not parent:
            return
        base = os.path.join(parent, "Blackwing_Kino_Hybrid")
        output, suffix = base, 2
        while os.path.exists(output):
            output = "%s_%d" % (base, suffix)
            suffix += 1
        self.kino_btn.configure(state="disabled")

        def run():
            try:
                report = HS.prepare_kino_hybrid_package(output)
                self.last_dir = report["output_dir"]
                self.say("Kino hybrid package: %s" % report["package_zip"])
                self.say("Earth selector metadata upserted once; host target=%s; native=%s; Play=%s" % (
                    report["selector_entry"].get("hybrid_host_map"), report["native_bo7_certified"], report["play_enabled"]))
                self.say("Uses stock Ashes architecture; collision, waypoints, GSC and menu routing remain unverified. Nothing installed or launched.")
            except Exception as exc:  # noqa: BLE001 - keep the porter responsive
                self.say("Kino hybrid package failed: %s" % exc)
            finally:
                self.q.put(("done",))
        threading.Thread(target=run, daemon=True).start()

    def table(self):
        kind = self.v["kind"].get()
        self.say("Support table (%s) - full / partial / mapped (existing assets only) / no:" % kind)
        for s, d, lv, why in CP.matrix(kind):
            if s in ("bo3", "waw", "bo1", "cod4", "bo2", "iw4x", "iw5", "bo7", "own", "bo6"):
                self.say("  %-6s -> %-5s %-8s %s" % (s, d, lv, why[:150]))
        self.say("Targets never offered (online anti-cheat): BO4, Cold War, Vanguard, MW2019+, BO6 (sources only).")


def main():
    try:
        import bw_paths
        bw_paths.boot(TITLE)
    except Exception:  # noqa: BLE001
        pass
    root = tk.Tk()
    App(root)
    from shared_asset_review import attach
    attach(root, skeleton=False)
    root.mainloop()


if __name__ == "__main__":
    main()
