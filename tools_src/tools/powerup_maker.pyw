r"""Blackwing Power-Up Maker - window (12-01, Muse's powerup_maker.py, window added by main PC).

The power-up table (data\powerups\powerups.json): 10 stock BO7 drops (Max Ammo = full_ammo, Nuke, ...) with their
drop rates, and the Star Wars themed drops (Rebel Supply Drop, Force Push, Sith Lightning, Jedi Reflex) that announce
a themed name and drop a stock power-up from their own pool. Edit a rate, Validate (every pool must sum to 1.000),
Save the table.

Target BO7: STAGE writes zm_blackwing_powerups.gsc + INSTALL.txt to D:\zm_bo7_staging\powerups (acts compile,
GetZero must be 0; optional sandbox bundle + pool check). It never writes kronos\mods - main Claude installs it into
an existing bundle. In game it is OFF until dvar bw_powerups 1, and nothing calls the drop functions yet.
Target BO3: data + reference only (no BO3 power-up format is proven) -> D:\zm_bo7_staging\bo3_export\powerups.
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
import json
import os
import queue
import sys
import threading
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import powerup_maker as PM  # noqa: E402

TITLE = "Blackwing Power-Up Maker"
BO3_OUT = os.path.join(os.environ.get("BW_BO3_EXPORT_OUT") or r"D:\zm_bo7_staging\bo3_export", "powerups")


def target_labels():
    try:
        import game_targets as GT
        return tuple(GT.labels_for(PM.TOOL_ID)) or ("BO7",), GT.initial_target(PM.TOOL_ID)
    except Exception:  # noqa: BLE001
        return ("BO7", "BO3"), "BO7"


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(TITLE)
        self.geometry("1080x720")
        self.path = PM.default_catalogue_path()
        self.table = PM.load_table(self.path)
        self.saved = copy.deepcopy(self.table)
        self.q = queue.Queue()
        top = ttk.Frame(self, padding=6)
        top.pack(fill="x")
        ttk.Label(top, text="Table: " + self.path).pack(side="left")
        labels, first = target_labels()
        self.target = tk.StringVar(value=first if first in labels else labels[0])
        ttk.Combobox(top, textvariable=self.target, values=list(labels), width=6,
                     state="readonly").pack(side="right", padx=4)
        ttk.Label(top, text="Target:").pack(side="right")
        cols = ("display", "rate", "pool", "effect")
        self.tree = ttk.Treeview(self, columns=cols, height=18)
        self.tree.heading("#0", text="id")
        self.tree.column("#0", width=200)
        for c, w in zip(cols, (160, 60, 300, 420)):
            self.tree.heading(c, text=c)
            self.tree.column(c, width=w, anchor="w")
        self.tree.pack(fill="both", expand=True, padx=6, pady=4)
        self.tree.bind("<Double-1>", lambda _e: self.edit_rate())
        bar = ttk.Frame(self, padding=6)
        bar.pack(fill="x")
        ttk.Button(bar, text="Edit rate...", command=self.edit_rate).pack(side="left", padx=2)
        ttk.Button(bar, text="Validate", command=self.validate).pack(side="left", padx=2)
        ttk.Button(bar, text="Save table", command=self.save).pack(side="left", padx=2)
        ttk.Button(bar, text="Build for target", command=self.build).pack(side="left", padx=(16, 2))
        self.pool = tk.BooleanVar(value=False)
        ttk.Checkbutton(bar, text="BO7: also pool check (minutes)", variable=self.pool).pack(side="left", padx=4)
        self.log = tk.Text(self, height=10, wrap="word")
        self.log.pack(fill="x", padx=6, pady=(0, 6))
        self.say("Rates are shares of their pool and must add up to 1.000 (steps of 0.001). Star Wars drops always "
                 "drop a STOCK power-up from their pool, announced under the themed name.")
        self.fill()

    def say(self, text):
        self.log.insert("end", text + "\n")
        self.log.see("end")

    def fill(self):
        self.tree.delete(*self.tree.get_children())
        st = self.tree.insert("", "end", iid="#stock", text="STOCK POOL", open=True)
        for i, e in enumerate(self.table.get("stock", [])):
            self.tree.insert(st, "end", iid="s:%d" % i, text=e.get("id"),
                             values=(e.get("display"), "%.3f" % e.get("default_rate", 0), "", e.get("effect", "")))
        sw = self.tree.insert("", "end", iid="#sw", text="STAR WARS DROPS", open=True)
        for i, e in enumerate(self.table.get("star_wars", [])):
            node = self.tree.insert(sw, "end", iid="w:%d" % i, text=e.get("id"), open=True,
                                    values=(e.get("display"), "", ", ".join(
                                        "%s %.3f" % (r.get("id"), r.get("rate", 0)) for r in e.get("stock_pool", [])),
                                        e.get("effect", "")))
            for j, r in enumerate(e.get("stock_pool", [])):
                self.tree.insert(node, "end", iid="p:%d:%d" % (i, j), text="  -> " + str(r.get("id")),
                                 values=("", "%.3f" % r.get("rate", 0), "", ""))

    def edit_rate(self):
        sel = self.tree.selection()
        if not sel or sel[0].startswith("#") or sel[0].startswith("w:"):
            messagebox.showinfo(TITLE, "Pick a stock row or a themed drop's pool row (-> id).")
            return
        parts = sel[0].split(":")
        row = (self.table["stock"][int(parts[1])] if parts[0] == "s"
               else self.table["star_wars"][int(parts[1])]["stock_pool"][int(parts[2])])
        key = "default_rate" if parts[0] == "s" else "rate"
        v = simpledialog.askfloat(TITLE, "New rate for %s (0..1, steps of 0.001):" % row.get("id"),
                                  initialvalue=row.get(key, 0), minvalue=0.0, maxvalue=1.0, parent=self)
        if v is None:
            return
        row[key] = round(v, 3)
        self.fill()
        self.validate()

    def validate(self):
        try:
            warns = PM.validate_table(self.table)
        except PM.PowerupError as e:
            self.say("NOT OK:\n" + str(e))
            return False
        self.say("Table OK: %d stock, %d Star Wars drops%s" % (len(self.table["stock"]), len(self.table.get(
            "star_wars", [])), ("; warnings: " + "; ".join(warns)) if warns else ""))
        return True

    def save(self):
        if not self.validate():
            messagebox.showerror(TITLE, "Fix the table first (see the log).")
            return
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as fh:
            json.dump(self.table, fh, indent=1, ensure_ascii=False)
            fh.write("\n")
        self.saved = copy.deepcopy(self.table)
        self.say("Saved " + self.path)

    def build(self):
        if not self.validate():
            return
        tgt = self.target.get().upper()
        if tgt == "BO3":
            rep = PM.emit(self.table, "bo3", BO3_OUT)
            self.say("BO3 (data + reference only) -> %s: %s" % (BO3_OUT, ", ".join(rep["files_written"])))
            return
        if tgt != "BO7":
            self.say("Target %s: no power-up backend for this game." % tgt)
            return
        pool = self.pool.get()
        self.say("BO7 stage -> %s (compile%s)..." % (PM.STAGE_DIR, " + pool check, a few minutes" if pool else ""))
        table = copy.deepcopy(self.table)

        def work():
            lines = []
            try:
                r = PM.stage_bo7(table, None, pool=pool, log=lines.append)
                self.q.put((lines, r, None))
            except Exception as e:  # noqa: BLE001
                self.q.put((lines, None, "%s: %s" % (type(e).__name__, e)))
        threading.Thread(target=work, daemon=True).start()
        self.after(200, self.poll)

    def poll(self):
        try:
            lines, r, err = self.q.get_nowait()
        except queue.Empty:
            self.after(300, self.poll)
            return
        for ln in lines:
            self.say(ln)
        if err:
            self.say("ERROR " + err)
            return
        self.say("Staged to %s - %s. INSTALL.txt says what main Claude does next." % (
            r["out"], "OK" if r["ok"] else "PROBLEM"))


def main():
    App().mainloop()


if __name__ == "__main__":
    main()
