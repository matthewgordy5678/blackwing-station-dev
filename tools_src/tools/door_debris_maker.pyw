r"""Blackwing Door & Debris Maker - window (12-01, Muse's door_debris_maker.py, window added by main PC).

One list of every door and debris pile of a map project (data\maps\<key>.json): price, kind, the two rooms /
zones it opens, depth from the start, slab count + the validation report. Edits (price, opens, remove, BO3 depth
reprice) ALWAYS write a COPY (<stem>_ddm.json next to the project) - the project itself is never overwritten.
Open the copy in the Map Maker to keep it.

Target: the same project feeds BO7 (map_import pack) and BO3 (tools\export_to_bo3.py zombie_door triggers), so the
list and the edits are the same for both; the combo only says which path will read the copy.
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
import os
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import door_debris_maker as DD  # noqa: E402

TITLE = "Blackwing Door & Debris Maker"
WORKBENCH = os.path.dirname(HERE)
MAPS = os.path.join(WORKBENCH, "data", "maps")
TOOL_ID = "door_debris_maker"
TARGET_NOTE = {
    "BO7": "BO7: map_import.py turns each door row into a buyable GSC door (debris buys exactly like a door).",
    "BO3": "BO3: export_to_bo3.py writes each door row as a zombie_door trigger + slab brushmodel (debris too).",
}


def target_labels():
    try:
        import game_targets as GT
        return tuple(GT.labels_for(TOOL_ID)) or ("BO7",), GT.initial_target(TOOL_ID)
    except Exception:  # noqa: BLE001
        return ("BO7", "BO3"), "BO7"


def project_files():
    out = []
    for p in sorted(glob.glob(os.path.join(MAPS, "*.json"))):
        n = os.path.basename(p)
        if n.endswith("_markers.json") or n.endswith("_ddm.json"):
            continue
        out.append(p)
    return out


class App(tk.Tk):
    def __init__(self, path=None):
        super().__init__()
        self.title(TITLE)
        self.geometry("1180x720")
        self.path = None
        self.proj = None
        top = ttk.Frame(self, padding=6)
        top.pack(fill="x")
        ttk.Label(top, text="Map project:").pack(side="left")
        self.files = project_files()
        self.pick = ttk.Combobox(top, values=[os.path.basename(p) for p in self.files], width=34, state="readonly")
        self.pick.pack(side="left", padx=4)
        self.pick.bind("<<ComboboxSelected>>", lambda _e: self.load(self.files[self.pick.current()]))
        ttk.Button(top, text="Browse...", command=self.browse).pack(side="left")
        ttk.Label(top, text="Show:").pack(side="left", padx=(12, 0))
        self.kind = tk.StringVar(value="all")
        ttk.Combobox(top, textvariable=self.kind, values=["all", "door", "debris"], width=7,
                     state="readonly").pack(side="left", padx=4)
        ttk.Label(top, text="Sort:").pack(side="left")
        self.sort = tk.StringVar(value="id")
        ttk.Combobox(top, textvariable=self.sort, values=["id", "price", "depth"], width=7,
                     state="readonly").pack(side="left", padx=4)
        for v in (self.kind, self.sort):
            v.trace_add("write", lambda *_a: self.refresh())
        labels, first = target_labels()
        ttk.Label(top, text="Target:").pack(side="left", padx=(12, 0))
        self.target = tk.StringVar(value=first if first in labels else labels[0])
        ttk.Combobox(top, textvariable=self.target, values=list(labels), width=6,
                     state="readonly").pack(side="left", padx=4)
        self.target.trace_add("write", lambda *_a: self.tnote.config(text=TARGET_NOTE.get(self.target.get(), "")))
        self.tnote = ttk.Label(self, text=TARGET_NOTE.get(self.target.get(), ""), foreground="gray", padding=(6, 0))
        self.tnote.pack(fill="x")

        cols = ("kind", "price", "opens", "zones", "depth", "slabs", "locked")
        self.tree = ttk.Treeview(self, columns=cols, height=16)
        self.tree.heading("#0", text="id")
        self.tree.column("#0", width=170)
        for c, w in zip(cols, (70, 70, 240, 300, 60, 60, 70)):
            self.tree.heading(c, text=c)
            self.tree.column(c, width=w, anchor="w")
        self.tree.pack(fill="both", expand=True, padx=6)
        bar = ttk.Frame(self, padding=6)
        bar.pack(fill="x")
        for text, fn in (("Set price...", self.set_price), ("Set opens...", self.set_opens),
                         ("Remove", self.remove), ("BO3 depth reprice...", self.reprice),
                         ("Validate", self.refresh)):
            ttk.Button(bar, text=text, command=fn).pack(side="left", padx=2)
        ttk.Label(bar, text="Edits write a <map>_ddm.json COPY; the project is never overwritten.",
                  foreground="gray").pack(side="right")
        self.report = tk.Text(self, height=11, wrap="none")
        self.report.pack(fill="x", padx=6, pady=(0, 6))
        self.status = ttk.Label(self, text="Pick a map project.", anchor="w", padding=(6, 2))
        self.status.pack(fill="x")
        if path:
            self.load(path)
        elif self.files:
            want = [p for p in self.files if os.path.basename(p) == "harvest.json"]
            self.load(want[0] if want else self.files[0])

    # ------------------------------------------------------------------ data
    def browse(self):
        p = filedialog.askopenfilename(title="Map project", initialdir=MAPS, filetypes=[("JSON", "*.json")])
        if p:
            self.load(p)

    def load(self, path):
        try:
            self.proj = DD.load_project(path)
        except (OSError, ValueError, DD.MakerError) as e:
            messagebox.showerror(TITLE, str(e))
            return
        self.path = path
        names = [os.path.basename(p) for p in self.files]
        if os.path.basename(path) in names:
            self.pick.current(names.index(os.path.basename(path)))
        self.refresh()

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        self.report.delete("1.0", "end")
        if not self.proj:
            return
        rows = DD.list_rows(self.proj)
        k = self.kind.get()
        rows = [r for r in rows if k == "all" or r["kind"] == k]
        key = self.sort.get()
        if key == "price":
            rows.sort(key=lambda r: (r["price"] is None, r["price"] or 0, str(r["id"])))
        elif key == "depth":
            rows.sort(key=lambda r: (r["depth"] is None, r["depth"] or 0, str(r["id"])))
        else:
            rows.sort(key=lambda r: str(r["id"]))
        for r in rows:
            self.tree.insert("", "end", iid=str(r["id"]), text=str(r["id"]), values=(
                r["kind"], "-" if r["price"] is None else r["price"], " -> ".join(r["opens"]) or "-",
                "%s -> %s" % (r["zone_a"] or "?", r["zone_b"] or "?"),
                "-" if r["depth"] is None else r["depth"], r["slabs"], "yes" if r["locked"] else ""))
        rep = DD.validate(self.proj)
        self.report.insert("end", DD.format_report(rep))
        total = sum(r["price"] for r in rows if isinstance(r["price"], (int, float)))
        self.status.config(text="%s: %d rows (%d doors, %d debris), %d Essence total | %d errors, %d warnings" % (
            os.path.basename(self.path), len(rows), sum(r["kind"] == "door" for r in rows),
            sum(r["kind"] == "debris" for r in rows), total, len(rep["errors"]), len(rep["warnings"])))

    def selected(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo(TITLE, "Pick a door in the list first.")
            return None
        return sel[0]

    def write_copy(self, what):
        try:
            out = DD.save_copy(self.proj, self.path)
        except (OSError, DD.MakerError) as e:
            messagebox.showerror(TITLE, str(e))
            return
        messagebox.showinfo(TITLE, "%s\n\nWritten to the COPY:\n%s\n\nOpen it in the Map Maker to keep it." % (what, out))
        self.refresh()

    # ------------------------------------------------------------------ edits (always to a copy)
    def set_price(self):
        did = self.selected()
        if not did:
            return
        v = simpledialog.askinteger(TITLE, "New price for %s (Essence):" % did, minvalue=0, parent=self)
        if v is None:
            return
        try:
            old = DD.set_price(self.proj, did, v)
        except DD.MakerError as e:
            messagebox.showerror(TITLE, str(e))
            return
        self.write_copy("%s price %s -> %d" % (did, old, v))

    def set_opens(self):
        did = self.selected()
        if not did:
            return
        txt = simpledialog.askstring(TITLE, "The two room ids %s opens (e.g. r12 r40):" % did, parent=self)
        if not txt:
            return
        parts = txt.replace(",", " ").split()
        if len(parts) != 2:
            messagebox.showerror(TITLE, "Give exactly two room ids.")
            return
        try:
            DD.set_opens(self.proj, did, parts[0], parts[1])
        except DD.MakerError as e:
            messagebox.showerror(TITLE, str(e))
            return
        self.write_copy("%s opens %s + %s (zones refreshed)" % (did, parts[0], parts[1]))

    def remove(self):
        did = self.selected()
        if not did or not messagebox.askyesno(TITLE, "Remove %s and its slab walls (in a copy)?" % did):
            return
        n = DD.remove_door(self.proj, did)
        self.write_copy("removed %s and %d slab wall(s)" % (did, n))

    def reprice(self):
        plan = DD.reprice_plan(self.proj)
        if not plan:
            messagebox.showinfo(TITLE, "Nothing to change: every unlocked door is already at its BO3 depth price.")
            return
        lines = "\n".join("%s: %s -> %s" % (d, o, n) for d, (o, n) in sorted(plan.items()))
        if not messagebox.askyesno(TITLE, "BO3 depth prices for unlocked doors (owner / BO3 prices kept):\n\n%s\n\n"
                                          "Write these to a copy?" % lines):
            return
        for did, (_o, new) in plan.items():
            DD.set_price(self.proj, did, new)
        self.write_copy("%d prices changed" % len(plan))


def main():
    path = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1].lower().endswith(".json") else None
    App(path).mainloop()


if __name__ == "__main__":
    main()
