r"""Blackwing Trap Maker - window (12-01, Muse's trap_maker.py, window added by main PC).

Electric / fire / spin traps on a map project (data\maps\<key>.json, top-level "traps" list): add, remove, list,
validate (real room, sane height, not in a wall, reachable from the start, power switch present when needed, use
points not crowded). Save writes a COPY (<stem>_traps.json next to the project) - never the project itself.

What a trap does in game TODAY: nothing yet. The import-pack hook (map_import.py machine rows + "Trap armed" branch)
is a patch main Claude merges with edit locks, and even then a bought trap only arms a flag - the damage/effect
thread is a documented follow-up (trap_maker.EFFECT_THREAD_GAP). Target BO3 = data + validation only.
Offline only: no game launch, no mod writes.
"""
if __name__ == "__main__":  # the shared Blackwing look (tools/bw_ui.py); off with --classic or BW_UI=0
    try:
        import bw_paths
        __file__ = bw_paths.real_file(__file__)     # in an EXE: the project's folder, not the temporary one
        import bw_ui
        bw_ui.install()
    except Exception:  # noqa: BLE001 - the tool also works without it
        pass
import glob
import json
import os
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import trap_maker as TM  # noqa: E402

TITLE = "Blackwing Trap Maker"
WORKBENCH = os.path.dirname(HERE)
MAPS = os.path.join(WORKBENCH, "data", "maps")


def target_labels():
    try:
        import game_targets as GT
        return tuple(GT.labels_for(TM.TOOL_ID)) or ("BO7",), GT.initial_target(TM.TOOL_ID)
    except Exception:  # noqa: BLE001
        return ("BO7", "BO3"), "BO7"


def project_files():
    return [p for p in sorted(glob.glob(os.path.join(MAPS, "*.json")))
            if not os.path.basename(p).endswith(("_markers.json", "_traps.json", "_ddm.json"))]


class App(tk.Tk):
    def __init__(self, path=None):
        super().__init__()
        self.title(TITLE)
        self.geometry("1120x760")
        self.path, self.proj, self.dirty = None, None, False
        self.protocol("WM_DELETE_WINDOW", self.close)
        top = ttk.Frame(self, padding=6)
        top.pack(fill="x")
        ttk.Label(top, text="Map project:").pack(side="left")
        self.files = project_files()
        self.pick = ttk.Combobox(top, values=[os.path.basename(p) for p in self.files], width=34, state="readonly")
        self.pick.pack(side="left", padx=4)
        self.pick.bind("<<ComboboxSelected>>", lambda _e: self.load(self.files[self.pick.current()]))
        ttk.Button(top, text="Browse...", command=self.browse).pack(side="left")
        labels, first = target_labels()
        ttk.Label(top, text="Target:").pack(side="left", padx=(12, 0))
        self.target = tk.StringVar(value=first if first in labels else labels[0])
        ttk.Combobox(top, textvariable=self.target, values=list(labels), width=6,
                     state="readonly").pack(side="left", padx=4)
        ttk.Label(self, text="In game today a bought trap only arms a flag (\"Trap armed\"): the damage / effect thread "
                             "is a follow-up. BO3 = data + validation only.", foreground="#8a5a00",
                  padding=(6, 0)).pack(fill="x")

        cols = ("kind", "room", "pos", "cost", "cooldown", "duration", "power", "label")
        self.tree = ttk.Treeview(self, columns=cols, height=10)
        self.tree.heading("#0", text="id")
        self.tree.column("#0", width=90)
        for c, w in zip(cols, (80, 70, 230, 60, 70, 70, 60, 200)):
            self.tree.heading(c, text=c)
            self.tree.column(c, width=w, anchor="w")
        self.tree.pack(fill="both", expand=True, padx=6, pady=4)

        form = ttk.LabelFrame(self, text="Add a trap (pos = the floor use point the player stands at, BO3 frame)",
                              padding=6)
        form.pack(fill="x", padx=6)
        self.v = {}
        fields = (("kind", "electric"), ("x", ""), ("y", ""), ("z", "0"), ("cost", str(TM.DEFAULT_COST)),
                  ("cooldown_s", "30"), ("duration_s", "10"), ("label", ""))
        for i, (k, d) in enumerate(fields):
            ttk.Label(form, text=k).grid(row=0, column=i, sticky="w")
            self.v[k] = tk.StringVar(value=d)
            if k == "kind":
                w = ttk.Combobox(form, textvariable=self.v[k], values=list(TM.TRAP_KINDS), width=9, state="readonly")
            else:
                w = ttk.Entry(form, textvariable=self.v[k], width=(18 if k == "label" else 9))
            w.grid(row=1, column=i, padx=2)
        self.power = tk.BooleanVar(value=False)
        ttk.Checkbutton(form, text="needs power", variable=self.power).grid(row=1, column=len(fields), padx=6)
        ttk.Button(form, text="Add", command=self.add).grid(row=1, column=len(fields) + 1, padx=4)

        bar = ttk.Frame(self, padding=6)
        bar.pack(fill="x")
        for text, fn in (("Remove selected", self.remove), ("Validate", self.refresh),
                         ("Show GSC rows", self.rows), ("Save copy...", self.save)):
            ttk.Button(bar, text=text, command=fn).pack(side="left", padx=2)
        ttk.Label(bar, text="Save writes <map>_traps.json; the project is never overwritten.",
                  foreground="gray").pack(side="right")
        self.report = tk.Text(self, height=10, wrap="word")
        self.report.pack(fill="x", padx=6, pady=(0, 6))
        self.status = ttk.Label(self, text="Pick a map project.", anchor="w", padding=(6, 2))
        self.status.pack(fill="x")
        if path:
            self.load(path)
        elif self.files:
            want = [p for p in self.files if os.path.basename(p) == "imp_blackwing.json"]
            self.load(want[0] if want else self.files[0])

    def browse(self):
        p = filedialog.askopenfilename(title="Map project", initialdir=MAPS, filetypes=[("JSON", "*.json")])
        if p:
            self.load(p)

    def load(self, path):
        if self.dirty and not messagebox.askyesno(TITLE, "Unsaved trap changes are lost. Load another map?"):
            return
        try:
            self.proj = TM.load_project(path)
        except (OSError, ValueError) as e:
            messagebox.showerror(TITLE, str(e))
            return
        self.path, self.dirty = path, False
        names = [os.path.basename(p) for p in self.files]
        if os.path.basename(path) in names:
            self.pick.current(names.index(os.path.basename(path)))
        self.refresh()

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        self.report.delete("1.0", "end")
        if not self.proj:
            return
        for t in TM.list_traps(self.proj):
            self.tree.insert("", "end", iid=str(t["id"]), text=str(t["id"]), values=(
                t["kind"], t["room"], t["pos"], t["cost"], t["cooldown_s"], t["duration_s"],
                "yes" if t["requires_power"] else "", t["label"]))
        rows = TM.validate_traps(self.proj)
        for r in rows:
            self.report.insert("end", "[%s] %s\n" % (r["level"], r["text"]))
        if not rows:
            self.report.insert("end", "No traps on this map yet (or nothing to report).\n")
        bad = sum(r["level"] == "bad" for r in rows)
        self.status.config(text="%s: %d trap(s), %d bad, %d warn%s" % (
            os.path.basename(self.path), len(self.proj.get("traps") or []), bad,
            sum(r["level"] == "warn" for r in rows), "  (unsaved changes)" if self.dirty else ""))

    def add(self):
        try:
            pos = [float(self.v["x"].get()), float(self.v["y"].get()), float(self.v["z"].get())]
            cost = float(self.v["cost"].get())
            cd, du = float(self.v["cooldown_s"].get()), float(self.v["duration_s"].get())
        except ValueError:
            messagebox.showerror(TITLE, "x, y, z, cost, cooldown and duration must be numbers.")
            return
        try:
            rec = TM.add_trap(self.proj, pos, self.v["kind"].get(), cost=cost, cooldown_s=cd, duration_s=du,
                              requires_power=self.power.get(), label=self.v["label"].get().strip() or None)
        except ValueError as e:
            messagebox.showerror(TITLE, str(e))
            return
        self.dirty = True
        self.refresh()
        self.status.config(text="added %s (%s) in room %s - Save copy to keep it" % (rec["id"], rec["kind"], rec["room"]))

    def remove(self):
        sel = self.tree.selection()
        if not sel:
            return
        TM.remove_trap(self.proj, sel[0])
        self.dirty = True
        self.refresh()

    def rows(self):
        try:
            out = TM.machine_rows_for_traps(self.proj, target=self.target.get())
        except ValueError as e:
            messagebox.showinfo(TITLE, str(e))
            return
        self.report.delete("1.0", "end")
        self.report.insert("end", "Machine rows the BO7 import pack will carry once main Claude merges the "
                                  "map_import hook:\n" + ("\n".join(out) or "(no traps)") + "\n")

    def close(self):
        if self.dirty:
            a = messagebox.askyesnocancel(TITLE, "Your traps have changes that are not saved. Save a copy now?", parent=self)
            if a:
                self.save()
            if a is None or a and self.dirty:
                return
        self.destroy()

    def save(self):
        if not self.proj:
            return
        stem = os.path.splitext(os.path.basename(self.path))[0]
        out = filedialog.asksaveasfilename(title="Save trap copy", initialdir=os.path.dirname(self.path),
                                           initialfile=stem + "_traps.json", defaultextension=".json",
                                           filetypes=[("JSON", "*.json")])
        if not out:
            return
        try:
            TM.save_project_copy(self.proj, out, src=self.path)
        except (OSError, ValueError) as e:
            messagebox.showerror(TITLE, str(e))
            return
        self.dirty = False
        self.refresh()
        messagebox.showinfo(TITLE, "Saved the COPY:\n%s\n\nOpen it in the Map Maker to keep it." % out)


def main():
    path = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1].lower().endswith(".json") else None
    App(path).mainloop()


if __name__ == "__main__":
    main()
