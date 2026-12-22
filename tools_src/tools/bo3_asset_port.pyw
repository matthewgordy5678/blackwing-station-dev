"""Blackwing BO3 ASSET PORT window (main pc helper BO3 ASSET PORT, 11-29). Double-click to open.

Tabs: One asset (type a BO3 name -> every path's answer) | Map table (Harvest / Mustafar / Blackwing) |
Texture test (stage / install / uninstall / status of the Kronos texture-override test) | Source pack (.glb copies) |
Texture pack (our BO3 walls and floors on BO7 surfaces, matched by itself) | Camo maker (our picture as a weapon camo).
All work is done by tools\\bo3_asset_port.py (the Map Maker calls the same port_asset()).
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
from tkinter import filedialog, messagebox, simpledialog, ttk

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bo3_asset_port as BAP  # noqa: E402
import bo7_texture_pack as TP  # noqa: E402
import camo_maker as CM  # noqa: E402

TITLE = "Blackwing BO3 Asset Port"


def bo7_running():
    try:
        import voice_maker_core as V
        return V.bo7_running()
    except Exception:  # noqa: BLE001
        return False


class App:
    def __init__(self, root):
        self.root = root
        root.title(TITLE)
        root.geometry("1180x720")
        nb = ttk.Notebook(root)
        nb.pack(fill="both", expand=True)
        self.tab_asset(nb)
        self.tab_table(nb)
        self.tab_texture(nb)
        self.tab_pack(nb)
        self.tab_texpack(nb)
        self.tab_camo(nb)
        self.status = tk.StringVar(value="Ready. BO7 pictures: use the Texture pack tab. Weapon camos: the Camo maker tab. Nothing goes into the game until you press PUT IN GAME.")
        ttk.Label(root, textvariable=self.status, anchor="w").pack(fill="x", padx=6, pady=3)

    # ------------------------------------------------------------------ helpers
    def run(self, fn, done):
        self.status.set("Working ...")

        def work():
            try:
                r = fn()
                self.root.after(0, lambda: (done(r), self.status.set("Done.")))
            except Exception as e:  # noqa: BLE001
                self.root.after(0, lambda: (self.status.set("Failed: %s" % e), messagebox.showerror(TITLE, str(e))))
        threading.Thread(target=work, daemon=True).start()

    def text_box(self, parent):
        t = tk.Text(parent, wrap="word", font=("Consolas", 10))
        sb = ttk.Scrollbar(parent, command=t.yview)
        t.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y"); t.pack(fill="both", expand=True)
        return t

    def show(self, t, text):
        t.delete("1.0", "end"); t.insert("1.0", text)

    # ------------------------------------------------------------------ tab 1
    def tab_asset(self, nb):
        f = ttk.Frame(nb); nb.add(f, text="One asset")
        top = ttk.Frame(f); top.pack(fill="x", padx=6, pady=6)
        ttk.Label(top, text="BO3 asset name:").pack(side="left")
        self.name = tk.StringVar(value="zm_outbreak_autumn_barrel")
        ttk.Entry(top, textvariable=self.name, width=50).pack(side="left", padx=4)
        self.map1 = tk.StringVar(value="harvest")
        ttk.Combobox(top, textvariable=self.map1, values=["harvest", "mustafar", "blackwing", "any"], width=10,
                     state="readonly").pack(side="left")
        self.conv = tk.BooleanVar(value=False)
        ttk.Checkbutton(top, text="also write the .glb (Path C)", variable=self.conv).pack(side="left", padx=6)
        ttk.Button(top, text="Port it", command=self.do_port).pack(side="left")
        self.out1 = self.text_box(f)

    def do_port(self):
        m = self.map1.get()
        self.run(lambda: BAP.port_asset(self.name.get().strip(), None if m == "any" else m, self.conv.get()),
                 lambda r: self.show(self.out1, self.describe(r)))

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

    # ------------------------------------------------------------------ tab 2
    def tab_table(self, nb):
        f = ttk.Frame(nb); nb.add(f, text="Map table")
        top = ttk.Frame(f); top.pack(fill="x", padx=6, pady=6)
        self.map2 = tk.StringVar(value="harvest")
        ttk.Combobox(top, textvariable=self.map2, values=list(BAP.MAPS), width=12, state="readonly").pack(side="left")
        ttk.Button(top, text="Build table", command=self.do_table).pack(side="left", padx=4)
        self.cov = tk.StringVar()
        ttk.Label(top, textvariable=self.cov).pack(side="left", padx=8)
        cols = ("bo3", "kind", "placements", "bo7", "score", "reason", "path_c")
        self.tree = ttk.Treeview(f, columns=cols, show="headings")
        for c, w in zip(cols, (300, 70, 70, 300, 60, 520, 100)):
            self.tree.heading(c, text=c); self.tree.column(c, width=w, anchor="w")
        sb = ttk.Scrollbar(f, command=self.tree.yview); self.tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y"); self.tree.pack(fill="both", expand=True)

    def do_table(self):
        m = self.map2.get()

        def work():
            path, rows = BAP.write_table(m)
            return rows, BAP.coverage(m), path

        def done(r):
            rows, cov, path = r
            self.tree.delete(*self.tree.get_children())
            for x in rows:
                self.tree.insert("", "end", values=(x["bo3"], x["kind"], x["placements"], x["bo7"],
                                                    "" if x["score"] is None else "%.2f" % x["score"], x["reason"], x["path_c"]))
            q = cov["A_quality"]
            self.cov.set("A %s%% (good %d / fair %d / weak %d)   B %s%%   C %s%%   D %s%%   saved %s" % (
                cov["A_pct"], q["good_0_7"], q["fair_0_5"], q["weak"], cov["B_pct"], cov["C_pct"], cov.get("D_pct"),
                os.path.basename(path)))
        self.run(work, done)

    # ------------------------------------------------------------------ tab 3
    def tab_texture(self, nb):
        f = ttk.Frame(nb); nb.add(f, text="Texture test")
        top = ttk.Frame(f); top.pack(fill="x", padx=6, pady=6)
        self.set3 = tk.StringVar(value="all")
        ttk.Combobox(top, textvariable=self.set3, values=["all", "prop", "skin"], width=6, state="readonly").pack(side="left")
        for txt, fn in (("1. Stage (make files)", self.t_stage), ("2. Install into Kronos", self.t_install),
                        ("3. Status (after a game)", self.t_status), ("4. Uninstall", self.t_uninstall)):
            ttk.Button(top, text=txt, command=fn).pack(side="left", padx=3)
        self.out3 = self.text_box(f)
        self.show(self.out3, HELP_TEXT)

    def t_stage(self):
        self.run(BAP.texture_test_stage, lambda r: self.show(self.out3, json.dumps(r, indent=1)))

    def t_install(self):
        if bo7_running():
            return messagebox.showinfo(TITLE, "BO7 is running. Close it first, nothing was changed.")
        self.run(lambda: BAP.texture_test_install(self.set3.get()), lambda r: self.show(self.out3, json.dumps(r, indent=1)))

    def t_status(self):
        self.run(BAP.texture_test_status, lambda r: self.show(self.out3, json.dumps(r, indent=1)))

    def t_uninstall(self):
        self.run(BAP.texture_test_uninstall, lambda r: self.show(self.out3, json.dumps(r, indent=1)))

    # ------------------------------------------------------------------ tab 4
    def tab_pack(self, nb):
        f = ttk.Frame(nb); nb.add(f, text="Source pack")
        top = ttk.Frame(f); top.pack(fill="x", padx=6, pady=6)
        self.map4 = tk.StringVar(value="harvest")
        ttk.Combobox(top, textvariable=self.map4, values=list(BAP.MAPS), width=12, state="readonly").pack(side="left")
        ttk.Button(top, text="Build .glb pack in %s" % BAP.PACK, command=self.do_pack).pack(side="left", padx=4)
        self.out4 = self.text_box(f)

    def do_pack(self):
        lines = []
        self.run(lambda: BAP.build_pack(self.map4.get(), log=lines.append),
                 lambda r: self.show(self.out4, "\n".join(lines) + "\n\nmanifest: %s" % os.path.join(BAP.PACK, self.map4.get(), "manifest.json")))


    # ------------------------------------------------------------------ tab 5: texture pack
    def picture(self, label, path, w=700):
        """show the top of a preview picture"""
        from PIL import Image, ImageTk
        if not path or not os.path.isfile(path):
            label.configure(image="", text="no preview yet")
            return
        with Image.open(path) as im:
            im = im.convert("RGB")
            if im.width > w:
                im = im.resize((w, im.height * w // im.width))
            self.keep = getattr(self, "keep", {})
            self.keep[str(label)] = ImageTk.PhotoImage(im)
        label.configure(image=self.keep[str(label)], text="")

    def scroll_picture(self, parent):
        c = tk.Canvas(parent, width=720, highlightthickness=0)
        sb = ttk.Scrollbar(parent, command=c.yview)
        c.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y"); c.pack(side="right", fill="both", expand=True)
        lab = ttk.Label(c)
        c.create_window(0, 0, window=lab, anchor="nw")
        lab.bind("<Configure>", lambda _e: c.configure(scrollregion=c.bbox("all")))
        c.bind_all("<MouseWheel>", lambda e: c.winfo_ismapped() and c.yview_scroll(-e.delta // 120, "units"), add="+")
        return lab

    def tab_texpack(self, nb):
        f = ttk.Frame(nb); nb.add(f, text="Texture pack")
        top = ttk.Frame(f); top.pack(fill="x", padx=6, pady=6)
        ttk.Label(top, text="Our BO3 map:").pack(side="left")
        self.t_src = tk.StringVar(value="mustafar")
        ttk.Combobox(top, textvariable=self.t_src, values=list(BAP.MAPS), width=11, state="readonly").pack(side="left", padx=3)
        ttk.Label(top, text="on BO7 map:").pack(side="left")
        import bo7_zone_db as Z
        self.t_map = tk.StringVar(value="zm_sat_firefly")
        ttk.Combobox(top, textvariable=self.t_map, values=list(Z.MAPS), width=15, state="readonly").pack(side="left", padx=3)
        ttk.Label(top, text="surfaces:").pack(side="left")
        self.t_n = tk.IntVar(value=8)
        ttk.Spinbox(top, from_=1, to=60, textvariable=self.t_n, width=4).pack(side="left", padx=3)
        self.t_ch = tk.BooleanVar(value=True)
        ttk.Checkbutton(top, text="only surfaces with the best chance", variable=self.t_ch).pack(side="left", padx=4)
        ttk.Button(top, text="Match and make", command=self.tp_auto).pack(side="left", padx=2)
        ttk.Button(top, text="Make the fair test", command=self.tp_fair).pack(side="left", padx=2)
        row = ttk.Frame(f); row.pack(fill="x", padx=6)
        ttk.Label(row, text="Pack:").pack(side="left")
        self.t_pack = tk.StringVar()
        self.t_box = ttk.Combobox(row, textvariable=self.t_pack, width=32, state="readonly")
        self.t_box.pack(side="left", padx=3); self.t_box.bind("<<ComboboxSelected>>", lambda _e: self.tp_show())
        ttk.Button(row, text="PUT IN GAME", command=self.tp_install).pack(side="left", padx=2)
        ttk.Button(row, text="TAKE ALL OUT", command=self.tp_restore).pack(side="left", padx=2)
        self.t_state = ttk.Label(row); self.t_state.pack(side="left", padx=8)
        body = ttk.Frame(f); body.pack(fill="both", expand=True, padx=6, pady=6)
        self.t_pic = self.scroll_picture(body)
        self.t_text = tk.Text(body, wrap="word", font=("Segoe UI", 10), width=50); self.t_text.pack(side="left", fill="both", expand=True)
        self.tp_refresh()

    def tp_refresh(self, pick=None):
        st = TP.status()
        self.t_box.configure(values=st["packs"])
        if pick or (not self.t_pack.get() and st["packs"]):
            self.t_pack.set(pick or st["packs"][0])
        self.t_state.configure(text="in the game now: " + (", ".join(st["in_the_game"]) or "none"))
        self.tp_show()

    def tp_show(self):
        n = self.t_pack.get()
        if not n:
            self.show(self.t_text, TEXPACK_HELP)
            return
        p = TP.jload(os.path.join(TP.PACKS, n, "pack.json"), {"rows": []})
        lines = [TEXPACK_HELP, "PACK %s: %d pictures for %s, %s MB" % (n, len(p["rows"]), p.get("map"), p.get("memory_mb")), ""]
        self.show(self.t_text, "\n".join(lines + ["%s: %s" % c for c in TP.check(n)]))
        self.picture(self.t_pic, os.path.join(TP.PACKS, n, "preview.png"))

    def tp_auto(self):
        a = self.t_src.get(), self.t_map.get(), self.t_n.get(), self.t_ch.get()
        self.run(lambda: TP.build(TP.plan_from_map(*a)), lambda p: self.tp_refresh(p["name"]))

    def tp_fair(self):
        m = self.t_map.get()
        self.run(lambda: TP.build(TP.fair_test(m)), lambda p: self.tp_refresh(p["name"]))

    def tp_install(self):
        n = self.t_pack.get()
        if n and messagebox.askyesno(TITLE, "Put '%s' in the game? It works after the next BO7 start, for every map.\nTAKE ALL OUT brings the normal pictures back." % n):
            self.run(lambda: TP.install(n), lambda _r: self.tp_refresh())

    def tp_restore(self):
        self.run(TP.restore, lambda _r: self.tp_refresh())

    # ------------------------------------------------------------------ tab 6: camo maker
    def tab_camo(self, nb):
        f = ttk.Frame(nb); nb.add(f, text="Camo maker")
        sub = ttk.Notebook(f); sub.pack(fill="both", expand=True)
        replacement = ttk.Frame(sub); sub.add(replacement, text="BO7 Camo Replacement")
        self.tab_camo_replacement(replacement)
        skins = ttk.Frame(sub); sub.add(skins, text="BO3 Gun Skin Library (offline)")
        self.tab_bo3_weapon_skins(skins)

    def tab_camo_replacement(self, f):
        top = ttk.Frame(f); top.pack(fill="x", padx=6, pady=6)
        ttk.Label(top, text="BO7 camo to change:").pack(side="left")
        self.c_camo = tk.StringVar()
        self.c_names = ttk.Combobox(top, textvariable=self.c_camo, values=sorted(TP.jload(CM.NAMES, {})), width=32)
        self.c_names.pack(side="left", padx=3)
        ttk.Label(top, text="slots:").pack(side="left")
        self.c_slots = tk.StringVar(value="0-6,21-27,35")
        ttk.Entry(top, textvariable=self.c_slots, width=14).pack(side="left", padx=3)
        ttk.Button(top, text="Pick a picture and make", command=self.cm_make).pack(side="left", padx=2)
        ttk.Button(top, text="Make the number test", command=self.cm_test).pack(side="left", padx=2)
        row = ttk.Frame(f); row.pack(fill="x", padx=6)
        ttk.Label(row, text="Camo:").pack(side="left")
        self.c_pack = tk.StringVar()
        self.c_box = ttk.Combobox(row, textvariable=self.c_pack, width=32, state="readonly")
        self.c_box.pack(side="left", padx=3); self.c_box.bind("<<ComboboxSelected>>", lambda _e: self.cm_show())
        ttk.Button(row, text="PUT IN GAME", command=self.cm_install).pack(side="left", padx=2)
        ttk.Button(row, text="TAKE ALL OUT", command=self.cm_restore).pack(side="left", padx=2)
        self.c_state = ttk.Label(row); self.c_state.pack(side="left", padx=8)
        body = ttk.Frame(f); body.pack(fill="both", expand=True, padx=6, pady=6)
        self.c_pic = self.scroll_picture(body)
        self.c_text = tk.Text(body, wrap="word", font=("Segoe UI", 10), width=40); self.c_text.pack(side="left", fill="both", expand=True)
        self.cm_refresh()

    def tab_bo3_weapon_skins(self, f):
        catalog = CM.bo3_weapon_catalog()
        self.ws_catalog = {"%s — %s" % (item["display_name"], item["id"]): item for item in catalog}
        box = ttk.LabelFrame(f, text="Existing BO3 weapon catalog (%d guns)" % len(catalog))
        box.pack(fill="x", padx=8, pady=8)
        ttk.Label(box, text="Gun:").grid(row=0, column=0, sticky="w", padx=5, pady=5)
        self.ws_gun = tk.StringVar(value=next(iter(self.ws_catalog), ""))
        ttk.Combobox(box, textvariable=self.ws_gun, values=list(self.ws_catalog), state="readonly", width=46).grid(
            row=0, column=1, sticky="w", padx=5, pady=5)
        ttk.Label(box, text="Skin name:").grid(row=0, column=2, sticky="w", padx=5, pady=5)
        self.ws_name = tk.StringVar()
        ttk.Entry(box, textvariable=self.ws_name, width=24).grid(row=0, column=3, sticky="w", padx=5, pady=5)

        self.ws_normal = tk.StringVar()
        self.ws_pap = tk.StringVar()
        ttk.Label(box, text="Normal skin picture:").grid(row=1, column=0, sticky="w", padx=5, pady=4)
        ttk.Entry(box, textvariable=self.ws_normal, width=70, state="readonly").grid(row=1, column=1, columnspan=2, sticky="ew", padx=5, pady=4)
        ttk.Button(box, text="Choose picture…", command=self.ws_choose_normal).grid(row=1, column=3, sticky="w", padx=5, pady=4)
        ttk.Label(box, text="Pack-a-Punch picture:").grid(row=2, column=0, sticky="w", padx=5, pady=4)
        ttk.Entry(box, textvariable=self.ws_pap, width=70, state="readonly").grid(row=2, column=1, columnspan=2, sticky="ew", padx=5, pady=4)
        ttk.Button(box, text="Choose picture…", command=self.ws_choose_pap).grid(row=2, column=3, sticky="w", padx=5, pady=4)
        self.ws_same = tk.BooleanVar(value=False)
        ttk.Checkbutton(box, text="Use the normal picture for Pack-a-Punch too", variable=self.ws_same,
                        command=self.ws_preview).grid(row=3, column=1, columnspan=2, sticky="w", padx=5, pady=3)
        ttk.Button(box, text="Create offline skin pair", command=self.ws_create).grid(row=3, column=3, sticky="w", padx=5, pady=3)
        box.columnconfigure(1, weight=1)

        saved = ttk.LabelFrame(f, text="Saved skin pairs")
        saved.pack(fill="x", padx=8, pady=(0, 6))
        self.ws_saved = tk.StringVar()
        self.ws_saved_box = ttk.Combobox(saved, textvariable=self.ws_saved, state="readonly", width=82)
        self.ws_saved_box.pack(side="left", padx=5, pady=5)
        self.ws_saved_box.bind("<<ComboboxSelected>>", self.ws_select_saved)
        ttk.Button(saved, text="Refresh", command=self.ws_refresh).pack(side="left", padx=4)

        body = ttk.Frame(f); body.pack(fill="both", expand=True, padx=8, pady=6)
        preview_box = ttk.LabelFrame(body, text="Preview — Normal / Pack-a-Punch")
        preview_box.pack(side="left", fill="both", expand=True, padx=(0, 6))
        self.ws_preview_label = ttk.Label(preview_box, text="Choose one or two pictures to preview.")
        self.ws_preview_label.pack(fill="both", expand=True, padx=6, pady=6)
        self.ws_info = tk.Text(body, wrap="word", font=("Segoe UI", 10), width=42, height=12)
        self.ws_info.pack(side="left", fill="y")
        self.show(self.ws_info, "Offline skin authoring for the full 87-gun catalog.\n\n" +
                  "Each saved pair contains normal.png, pack_a_punch.png, skin.json and a preview.\n\n" +
                  "This prepares original-image packages; it does not add a BO3/BO7 runtime skin or install files.\n" +
                  "Project snapshot/Drive availability depends on the existing sync destination; remote cloud state is not assumed.")
        self.ws_refresh()

    def ws_choose_normal(self):
        path = filedialog.askopenfilename(title="Choose the normal skin picture",
            filetypes=[("Pictures", "*.png *.jpg *.jpeg *.tga *.bmp *.webp"), ("All files", "*.*")])
        if path:
            self.ws_normal.set(path)
            self.ws_preview()

    def ws_choose_pap(self):
        path = filedialog.askopenfilename(title="Choose the Pack-a-Punch skin picture",
            filetypes=[("Pictures", "*.png *.jpg *.jpeg *.tga *.bmp *.webp"), ("All files", "*.*")])
        if path:
            self.ws_pap.set(path)
            self.ws_preview()

    def ws_preview(self):
        from PIL import Image, ImageDraw, ImageTk
        normal_path = self.ws_normal.get()
        pap_path = normal_path if self.ws_same.get() else self.ws_pap.get()
        if not normal_path and not pap_path:
            self.ws_preview_label.configure(image="", text="Choose one or two pictures to preview.")
            return
        w, h, gap, top = 300, 300, 18, 34
        board = Image.new("RGB", (w * 2 + gap + 24, h + top + 18), (24, 26, 32))
        draw = ImageDraw.Draw(board)
        for index, (caption, path) in enumerate((("NORMAL", normal_path), ("PACK-A-PUNCH", pap_path))):
            x = 8 + index * (w + gap)
            draw.text((x, 8), caption, fill=(245, 245, 248))
            if path and os.path.isfile(path):
                with Image.open(path) as source:
                    im = source.convert("RGBA")
                    edge = min(im.size)
                    left, y = (im.width - edge) // 2, (im.height - edge) // 2
                    im = im.crop((left, y, left + edge, y + edge)).resize((w, h), Image.Resampling.LANCZOS)
                    board.paste(im.convert("RGB"), (x, top))
            else:
                draw.rectangle((x, top, x + w - 1, top + h - 1), fill=(48, 50, 58), outline=(110, 112, 120))
                draw.text((x + 10, top + 10), "No picture selected", fill=(210, 210, 215))
        self.keep = getattr(self, "keep", {})
        self.keep["bo3_skin_pair_live_preview"] = ImageTk.PhotoImage(board)
        self.ws_preview_label.configure(image=self.keep["bo3_skin_pair_live_preview"], text="")

    def ws_create(self):
        item = self.ws_catalog.get(self.ws_gun.get())
        if not item:
            messagebox.showerror(TITLE, "Choose a gun from the catalog.")
            return
        name = self.ws_name.get().strip()
        normal = self.ws_normal.get()
        pap = None if self.ws_same.get() else self.ws_pap.get()
        if not normal:
            messagebox.showerror(TITLE, "Choose the normal skin picture.")
            return
        if not pap and not self.ws_same.get():
            messagebox.showerror(TITLE, "Choose a Pack-a-Punch picture or select the same-picture option.")
            return
        self.run(lambda: CM.make_bo3_weapon_skin(item["id"], name, normal, pap), self.ws_created)

    def ws_created(self, info):
        self.ws_refresh("%s — %s [%s/%s]" % (info["gun_name"], info["skin_name"], info["gun_id"], info["skin_id"]))
        self.picture(self.ws_preview_label, info["preview_path"], w=700)
        self.show(self.ws_info, "Offline skin pair created.\n\nGun: %s (%s)\nSkin: %s\nFolder: %s\n\nRuntime status: unverified; no game files were installed.\nCloud replication: not verified." %
                  (info["gun_name"], info["gun_id"], info["skin_name"], info["path"]))

    def ws_refresh(self, pick=None):
        packs = CM.bo3_weapon_skin_packs()
        labels = ["%s — %s [%s/%s]" % (x.get("gun_name"), x.get("skin_name"), x.get("gun_id"), x.get("skin_id")) for x in packs]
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
        info = self.ws_saved_lookup.get(self.ws_saved.get(), {})
        preview = info.get("preview_path")
        if preview:
            self.picture(self.ws_preview_label, preview, w=700)
            self.show(self.ws_info, "Saved offline skin pair.\n\nGun: %s (%s)\nSkin: %s\nPackage: %s\n\nRuntime status: unverified. Cloud replication is not asserted." %
                      (info.get("gun_name"), info.get("gun_id"), info.get("skin_name"), info.get("path")))

    def cm_refresh(self, pick=None):
        ps = [p["name"] for p in CM.packs()]
        self.c_box.configure(values=ps)
        if pick or (not self.c_pack.get() and ps):
            self.c_pack.set(pick or ps[0])
        self.c_state.configure(text="in the game now: " + (", ".join(CM.installed()) or "none"))
        self.cm_show()

    def cm_show(self):
        n = self.c_pack.get()
        self.show(self.c_text, CAMO_HELP + ("\n".join("%s: %s" % c for c in CM.check(n)) if n else ""))
        if n:
            self.picture(self.c_pic, os.path.join(CM.MADE, n, "preview.png"))

    def cm_make(self):
        p = filedialog.askopenfilename(title="Your camo picture", filetypes=[("Pictures", "*.png *.jpg *.jpeg *.tga *.bmp *.webp")])
        n = p and simpledialog.askstring(TITLE, "Name for your camo:", initialvalue=os.path.splitext(os.path.basename(p))[0])
        if n:
            a = n, p, self.c_camo.get(), self.c_slots.get()
            self.run(lambda: CM.make(*a), lambda d: self.cm_refresh(d["name"]))

    def cm_test(self):
        c = self.c_camo.get()
        self.run(lambda: CM.make_test(c), lambda d: self.cm_refresh(d["name"]))

    def cm_install(self):
        n = self.c_pack.get()
        if n and messagebox.askyesno(TITLE, "Put the camo '%s' in the game? It works after the next BO7 start." % n):
            self.run(lambda: CM.install(n), lambda _r: self.cm_refresh())

    def cm_restore(self):
        self.run(CM.restore, lambda _r: self.cm_refresh())


TEXPACK_HELP = """Puts our own BO3 wall and floor pictures on BO7 surfaces.
Left in the preview = the BO7 picture now, right = ours.

NOT PROVEN in a match yet. Make the fair test first: pink numbers = surfaces that should change, blue = to compare.
A picture sits on every object that uses it. Kronos loads pictures when BO7 starts, so "a pack for one map" means:
put it in, start BO7, play that map, take it out.

"""
CAMO_HELP = """Puts your own picture on a BO7 weapon camo, on every weapon that wears it.
It changes a camo BO7 already has. It does not add a new one.

NOT PROVEN in a match yet. The number test gives every slot its own number, so one look at the gun shows which slot is what.
The real BO7 camo names come out of the first Capability Lab match; the list is empty until then.

"""
HELP_TEXT = """TEXTURE OVERRIDE TEST (can Kronos put our textures on BO7 props and bodies?)

What we know: Kronos makes a BO7 image from every PNG in kronos\\Assets\\Images, named by the file name, and answers the
game's image look-ups with it. That works for menus (proven). Whether WORLD materials (props, bodies) look their images up
the same way is unknown: this test decides it.

1. Stage  makes 6 checker PNGs named after BO7 images we know the names of (not installed).
2. Install copies them into kronos\\Assets\\Images (a backup is made first; files only take effect at the next launch).
3. Play:  PROP: Ashes of the Damned (firefly) with the Harvest layer on: look at the garden fence, a trash can, or spawn
          decor_training_target_01_big with Forge.  SKIN: any map: look at zombies (and pick LUKE SKYWALKER: robe body).
          PASS = black/white or magenta squares on them.  FAIL = they look normal.
4. Status  reads poi_reg.log: each name must show 'images: <name> texture ...' (loaded).
5. Uninstall  removes exactly those files.

The full version of this is the "Texture pack" tab: it also reaches BO7 pictures without a known name.
"""


def main():
    try:
        import bw_paths
        bw_paths.boot(TITLE)
    except Exception:  # noqa: BLE001
        pass
    root = tk.Tk()
    try:
        root.tk.call("tk", "scaling", 1.25)
    except tk.TclError:
        pass
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
