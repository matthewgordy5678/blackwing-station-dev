"""Blackwing Workbench Maker - crafting tables per map + the recipe list (12-01).
Double-click the desktop shortcut "Blackwing Workbench Maker" (or: py -3.12 workbench_maker.pyw).

Top: where the workbenches stand on each map (BO7 world positions). Bottom: what can be crafted (armor, plates, max
ammo, guns, points; ammo mods / field upgrades are listed but NOT WIRED in BO7 yet), with Salvage / Rare / Essence costs
(the one economy: data\\economy.json, Economy Maker) and a max per round. In game: tap [Use] = next recipe, hold = craft.
1. Check, 2. Save & Build: Target BO7 = data\\workbench.json + zm_blackwing_weapons.gsc rows (compile GetZero 0, pool check,
install when BO7 is closed); Target BO3 = crafting-table T7 script + spots (staging only). Engine: tools\\workbench_core.py.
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
import sys
import threading
import tkinter as tk
from tkinter import messagebox, ttk

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
try:
    import bw_paths  # noqa: F401
except Exception:  # noqa: BLE001
    pass
import box_maker_core as C  # noqa: E402
import gun_tool_core as G  # noqa: E402
import gun_tool_tabs as T  # noqa: E402
import game_targets as GT  # noqa: E402  (12-01 claude-cod-coverage: one target list, data\game_targets.json)
import workbench_core as WK  # noqa: E402

APP = "Blackwing Workbench Maker"
COLS = ("id", "name", "kind", "give", "salvage", "rare", "points", "max_round")


class App:
    def __init__(self, root):
        self.root = root
        root.title(APP)
        root.geometry("1240x860")
        root.configure(bg=T.BG)
        T.apply_style(root)
        self.cat = C.catalog()
        self.wb = WK.load()
        self.dirty = False
        self.busy = False
        self.bar = T.BuildBar(root, self, tool='workbench_maker', only=("bo7", "bo3", "waw", "bo1"))
        self.bar.pack(fill="x", padx=10, pady=(10, 4))

        def set_(mid, lst):
            if lst:
                self.wb["maps"][mid] = lst
            else:
                self.wb["maps"].pop(mid, None)
        self.spots = T.SpotList(root, "Workbenches", [("glow", "Glow", "glow", "yellow")], lambda m: self.wb["maps"].get(m, []),
                                set_, self.mark, cat=self.cat)
        self.spots.pack(fill="x", padx=10)
        lf = ttk.LabelFrame(root, text="Recipes (every bench, every map)")
        lf.pack(fill="both", expand=True, padx=10, pady=6)
        f, self.t = T.make_tree(lf, COLS, (130, 220, 80, 140, 60, 50, 60, 70), height=10)
        f.pack(fill="both", expand=True, padx=4, pady=4)
        self.t.bind("<<TreeviewSelect>>", self.on_sel)
        fr = ttk.Frame(lf)
        fr.pack(fill="x", padx=4, pady=4)
        self.v = {k: tk.StringVar() for k in COLS}
        for k in COLS:
            ttk.Label(fr, text=k).pack(side="left")
            if k == "kind":
                ttk.Combobox(fr, textvariable=self.v[k], values=list(WK.KINDS), state="readonly", width=10).pack(side="left", padx=(2, 6))
            else:
                ttk.Entry(fr, textvariable=self.v[k], width=22 if k == "name" else 12 if k in ("id", "give") else 6).pack(side="left", padx=(2, 6))
        fr2 = ttk.Frame(lf)
        fr2.pack(fill="x", padx=4, pady=(0, 4))
        ttk.Button(fr2, text="Add", command=lambda: self.edit("add")).pack(side="left")
        ttk.Button(fr2, text="Update", command=lambda: self.edit("upd")).pack(side="left", padx=4)
        ttk.Button(fr2, text="Remove", command=lambda: self.edit("del")).pack(side="left")
        ttk.Button(fr2, text="Up", command=lambda: self.move(-1)).pack(side="left", padx=(12, 2))
        ttk.Button(fr2, text="Down", command=lambda: self.move(1)).pack(side="left")
        ttk.Button(fr2, text="Default recipes", command=self.defaults).pack(side="left", padx=12)
        self.kind_l = ttk.Label(fr2, text="", style="Dim.TLabel")
        self.kind_l.pack(side="left")
        self.logbox = T.LogBox(root, height=7)
        self.logbox.pack(fill="x", padx=10, pady=(0, 10))
        self.logbox.log("Workbench: %s. Costs use the Economy Maker's salvage (data\\economy.json)." % (
            WK.WB_JSON if os.path.isfile(WK.WB_JSON) else "no data\\workbench.json yet - default recipes, no bench placed"))
        self.fill()
        root.protocol("WM_DELETE_WINDOW", self.on_close)

    def mark(self):
        self.dirty = True

    def fill(self):
        self.t.delete(*self.t.get_children())
        for i, r in enumerate(self.wb["recipes"]):
            tag = "" if r["kind"] in WK.WIRED else "dim"
            self.t.insert("", "end", iid=str(i), values=[r[k] for k in COLS], tags=(tag,) if tag else ())

    def on_sel(self, _e=None):
        s = self.t.selection()
        if s:
            r = self.wb["recipes"][int(s[0])]
            for k in COLS:
                self.v[k].set(str(r[k]))
            self.kind_l.configure(text=WK.KINDS.get(r["kind"], ""))

    def item(self):
        return {k: self.v[k].get().strip() for k in COLS}

    def edit(self, what):
        s = self.t.selection()
        if what == "add":
            self.wb["recipes"].append(self.item())
        elif s and what == "upd":
            self.wb["recipes"][int(s[0])] = self.item()
        elif s:
            del self.wb["recipes"][int(s[0])]
        self.wb = WK.normalize(self.wb)
        self.mark()
        self.fill()

    def move(self, d):
        s = self.t.selection()
        if not s:
            return
        i = int(s[0])
        j = i + d
        if 0 <= j < len(self.wb["recipes"]):
            r = self.wb["recipes"]
            r[i], r[j] = r[j], r[i]
            self.mark()
            self.fill()
            self.t.selection_set(str(j))

    def defaults(self):
        if messagebox.askyesno(APP, "Replace the recipe list with the defaults?"):
            self.wb["recipes"] = WK.default_recipes()
            self.mark()
            self.fill()

    def do_check(self, target):
        probs = WK.check(self.wb, self.cat)
        self.logbox.log("---- Check (%s) ----" % target, "NOTE")
        for lvl, _m, t in probs:
            self.logbox.log("%-5s %s" % (lvl, t), lvl)
        ne = len([p for p in probs if p[0] == "ERROR"])
        self.logbox.log("%s: %d errors" % ("CHECKS FAILED" if ne else "OK check", ne))

    def do_build(self, target, install):
        if self.busy:
            return
        if GT.is_other(target):                     # WaW / BO1: GSC from the SAVED data (oldcod_content_gen)
            if getattr(self, "dirty", False):
                messagebox.showinfo(APP, "Save first: the %s export reads the saved file." % target)
                return
            return GT.gui_export(self.root, 'workbench_maker', target, log=self.logbox.log, app=APP)
        if any(p[0] == "ERROR" for p in WK.check(self.wb, self.cat)):
            self.do_check(target)
            messagebox.showerror(APP, "Fix the problems first (see the log).")
            return
        if target == "BO7" and install and C.bo7_running():
            if not messagebox.askyesno(APP, "BO7 is running: nothing can be installed now.\n\nBuild and check only?"):
                return
            install = False
        wb = WK.normalize(copy.deepcopy(self.wb))
        self.busy = True
        self.bar.busy(True)
        lb = self.logbox
        lb.log("---- Save & Build (%s) ----" % target, "NOTE")

        def work():
            try:
                if target == "BO3":
                    import bo3_target
                    out = os.path.join(bo3_target.out_root(), "workbench")
                    r = {"ok": True, "stage": out, "changed": WK.bo3_export(wb, out), "warnings": []}
                else:
                    r = G.build(workbench=wb, install=install, log=lb.post)
                for w in r.get("warnings", [])[:30]:
                    lb.post("WARN " + w)
                ok, applied, where = r.get("ok"), bool(r.get("applied")), r.get("stage")
            except Exception as e:  # noqa: BLE001
                ok, applied, where = False, False, None
                lb.post("ERROR %s: %s" % (type(e).__name__, e))

            def done():
                self.busy = False
                self.bar.busy(False)
                if applied:
                    self.dirty = False
                    lb.log("OK  saved data\\workbench.json + installed. In game: dvars bw_gt_now / bw_gt_last.")
                else:
                    lb.log(("OK  built into %s" % where) if ok else "FAIL see the lines above")
            lb.call(done)
        threading.Thread(target=work, daemon=True).start()

    def on_close(self):
        if self.dirty and not messagebox.askyesno(APP, "Changes are not saved (Save & Build, Target BO7 + Install). Close anyway?"):
            return
        self.root.destroy()


def main():
    try:
        from ctypes import windll
        windll.shcore.SetProcessDpiAwareness(1)
    except Exception:  # noqa: BLE001
        pass
    root = tk.Tk()
    try:
        root.iconbitmap(os.path.join(HERE, "workbench_maker.ico"))
    except tk.TclError:
        pass
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
