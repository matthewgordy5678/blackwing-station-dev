"""Blackwing Economy Maker - POINTS + SALVAGE, the one economy every tool reads (12-01).
Double-click the desktop shortcut "Blackwing Economy Maker" (or: py -3.12 economy_maker.pyw).

Left: every value (All maps); pick a map to override values for that map only. Right: the economy preview (points and
salvage by round 5 / 10 / 20 against door, perk, box, Pack-a-Punch, rarity and workbench prices).
1. Check, 2. Save & Build: Target BO7 = data\\economy.json + zm_blackwing_weapons.gsc rows (compile GetZero 0, pool check,
install when BO7 is closed); Target BO3 = a custom currency script (staging only). Engine: tools\\economy_core.py.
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
import economy_core as E  # noqa: E402
import gun_tool_core as G  # noqa: E402
import gun_tool_tabs as T  # noqa: E402
import game_targets as GT  # noqa: E402  (12-01 claude-cod-coverage: one target list, data\game_targets.json)

APP = "Blackwing Economy Maker"


class App:
    def __init__(self, root):
        self.root = root
        root.title(APP)
        root.geometry("1320x820")
        root.configure(bg=T.BG)
        T.apply_style(root)
        self.econ = E.load()
        self.dirty = False
        self.busy = False
        self.bar = T.BuildBar(root, self, tool='economy_maker', only=("bo7", "bo3", "waw", "bo1"))
        self.bar.pack(fill="x", padx=10, pady=(10, 4))
        pw = tk.PanedWindow(root, orient="horizontal", bg=T.BG, sashwidth=6, bd=0)
        pw.pack(fill="both", expand=True, padx=10)
        left = ttk.Frame(pw)
        top = ttk.Frame(left)
        top.pack(fill="x")
        ttk.Label(top, text="Values for:", style="Big.TLabel").pack(side="left")
        self.map = tk.StringVar(value=T.MAP_CHOICES[0])
        cb = ttk.Combobox(top, textvariable=self.map, values=T.MAP_CHOICES, state="readonly", width=40)
        cb.pack(side="left", padx=6)
        cb.bind("<<ComboboxSelected>>", lambda e: self.fill())
        canvas = tk.Canvas(left, bg=T.BG, highlightthickness=0)
        sb = ttk.Scrollbar(left, orient="vertical", command=canvas.yview)
        self.inner = ttk.Frame(canvas)
        self.inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=self.inner, anchor="nw")
        canvas.configure(yscrollcommand=sb.set)
        canvas.pack(side="left", fill="both", expand=True, pady=4)
        sb.pack(side="right", fill="y")
        self.vars, self.marks = {}, {}
        sec = None
        for k, label, s, d, lo, hi, wired in E.FIELDS:
            if s != sec:
                sec = s
                ttk.Label(self.inner, text=s.upper(), style="Big.TLabel").pack(anchor="w", pady=(8, 2))
            r = ttk.Frame(self.inner)
            r.pack(fill="x", pady=1)
            ttk.Label(r, text=label + ("" if wired else "  [BO3 / preview only]"), width=62,
                      style="TLabel" if wired else "Dim.TLabel").pack(side="left")
            v = tk.StringVar()
            self.vars[k] = v
            e = ttk.Entry(r, textvariable=v, width=10)
            e.pack(side="left")
            e.bind("<FocusOut>", lambda ev, k=k: self.changed(k))
            e.bind("<Return>", lambda ev, k=k: self.changed(k))
            self.marks[k] = ttk.Label(r, text="", style="Dim.TLabel", width=22)
            self.marks[k].pack(side="left", padx=4)
            ttk.Button(r, text="x", width=2, command=lambda k=k: self.reset(k)).pack(side="left")
        pw.add(left, minsize=600, width=780)
        right = ttk.Frame(pw)
        pr = ttk.Frame(right)
        pr.pack(fill="x")
        ttk.Label(pr, text="Economy preview", style="Big.TLabel").pack(side="left")
        ttk.Label(pr, text="  players").pack(side="left")
        self.players = tk.StringVar(value="1")
        sp = ttk.Spinbox(pr, from_=1, to=18, textvariable=self.players, width=4, command=self.preview)
        sp.pack(side="left")
        ttk.Button(pr, text="Refresh", command=self.preview).pack(side="left", padx=6)
        self.pv = tk.Text(right, bg=T.PANEL, fg=T.FG, font=("Consolas", 9), relief="flat", wrap="none")
        self.pv.pack(fill="both", expand=True, pady=4)
        pw.add(right, minsize=420)
        self.logbox = T.LogBox(root, height=7)
        self.logbox.pack(fill="x", padx=10, pady=(4, 10))
        self.logbox.log("Economy: %s. Starting points belong to this tool (the Round Maker's start_points is only read as the "
                        "first default)." % (E.ECON_JSON if os.path.isfile(E.ECON_JSON) else "no data\\economy.json yet - defaults shown"))
        for x in E.UNVERIFIED:
            self.logbox.log("NOTE  not proven in BO7: " + x, "NOTE")
        self.fill()
        root.protocol("WM_DELETE_WINDOW", self.on_close)

    def mid(self):
        m = T.map_from_choice(self.map.get())
        return None if m == "all" else m

    def fill(self):
        mid = self.mid()
        ov = self.econ["maps"].get(mid, {}) if mid else {}
        for k in self.vars:
            self.vars[k].set(str(E.value(self.econ, k, mid)))
            self.marks[k].configure(text=("this map" if k in ov else "= All maps") if mid else "")
        self.preview()

    def changed(self, k):
        mid = self.mid()
        v = E.clamp(k, self.vars[k].get())
        if mid:
            if v != self.econ["values"][k] or k in self.econ["maps"].get(mid, {}):
                self.econ["maps"].setdefault(mid, {})[k] = v
        else:
            self.econ["values"][k] = v
        self.dirty = True
        self.fill()

    def reset(self, k):
        mid = self.mid()
        if mid:
            self.econ["maps"].get(mid, {}).pop(k, None)
            if not self.econ["maps"].get(mid):
                self.econ["maps"].pop(mid, None)
        else:
            self.econ["values"][k] = E.FIELD[k][3]
        self.dirty = True
        self.fill()

    def preview(self):
        self.pv.delete("1.0", "end")
        try:
            p = max(1, int(T.num(self.players.get(), 1)))
            self.pv.insert("end", E.preview_text(self.econ, self.mid(), p))
        except Exception as e:  # noqa: BLE001
            self.pv.insert("end", "preview failed: %s" % e)

    def do_check(self, target):
        probs = E.check(self.econ)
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
            return GT.gui_export(self.root, 'economy_maker', target, log=self.logbox.log, app=APP)
        if any(p[0] == "ERROR" for p in E.check(self.econ)):
            self.do_check(target)
            messagebox.showerror(APP, "Fix the problems first (see the log).")
            return
        if target == "BO7" and install and C.bo7_running():
            if not messagebox.askyesno(APP, "BO7 is running: nothing can be installed now.\n\nBuild and check only?"):
                return
            install = False
        econ = E.normalize(copy.deepcopy(self.econ))
        self.busy = True
        self.bar.busy(True)
        lb = self.logbox
        lb.log("---- Save & Build (%s) ----" % target, "NOTE")

        def work():
            try:
                if target == "BO3":
                    import bo3_target
                    out = os.path.join(bo3_target.out_root(), "economy")
                    files = E.bo3_export(econ, out)
                    r = {"ok": True, "stage": out, "changed": files, "warnings": []}
                else:
                    r = G.build(economy=econ, install=install, log=lb.post)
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
                    lb.log("OK  saved data\\economy.json + installed. In game: dvars bw_salvage / bw_gt_now.")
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
        root.iconbitmap(os.path.join(HERE, "economy_maker.ico"))
    except tk.TclError:
        pass
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
