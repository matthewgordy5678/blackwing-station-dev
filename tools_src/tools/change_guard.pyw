"""Blackwing Change Guard - the window for tools\\change_guard.py (12-02).

Opens with a check: big line at the top says if finished work was lost. Click a file to see what changed.
It only writes when you press Save snapshot, Guard this text or Put this file back (asks first, backs up first)."""
if __name__ == "__main__":  # the shared Blackwing look (tools/bw_ui.py); off with --classic or BW_UI=0
    try:
        import bw_paths
        __file__ = bw_paths.real_file(__file__)     # in an EXE: the project's folder, not the temporary one
        import bw_ui
        bw_ui.install()
    except Exception:  # noqa: BLE001 - the tool also works without it
        pass
import os
import queue
import sys
import threading
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import change_guard as CG  # noqa: E402

APP = "Blackwing Change Guard"
BG, PANEL, FG, DIM = "#1b1f27", "#242a35", "#e8edf5", "#9aa5b8"
COL = {"lost": "#f87171", "look": "#fbbf24", "changed": "#e8edf5", "new": "#4ade80"}
NAME = {"lost": "LOST", "look": "LOOK AT", "changed": "changed", "new": "new"}


class App:
    def __init__(self, root):
        self.root, self.g, self.q, self.busy = root, CG.Guard(), queue.Queue(), False
        self.since = None
        root.title(APP)
        root.geometry("1180x720")
        root.configure(bg=BG)
        st = ttk.Style(root)
        st.theme_use("clam")
        st.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=FG, rowheight=23, borderwidth=0)
        st.configure("Treeview.Heading", background=BG, foreground=DIM)
        st.map("Treeview", background=[("selected", "#334155")])
        self.head = tk.Label(root, text="Checking...", bg=BG, fg=FG, font=("Segoe UI", 16, "bold"), anchor="w")
        self.head.pack(fill="x", padx=14, pady=(12, 0))
        self.sub = tk.Label(root, text="", bg=BG, fg=DIM, font=("Segoe UI", 10), anchor="w")
        self.sub.pack(fill="x", padx=14)
        bar = tk.Frame(root, bg=BG)
        bar.pack(fill="x", padx=14, pady=8)
        for text, cmd in (("Check again", self.check), ("Save snapshot", self.snap), ("Put this file back...", self.restore),
                          ("Guard text in this file...", self.guard), ("Guards...", self.guards)):
            tk.Button(bar, text=text, command=cmd, bg="#334155", fg=FG, relief="flat", padx=10, pady=4).pack(side="left", padx=(0, 6))
        tk.Label(bar, text="Compare with:", bg=BG, fg=DIM).pack(side="left", padx=(14, 4))
        self.pick = ttk.Combobox(bar, state="readonly", width=44)
        self.pick.pack(side="left")
        self.pick.bind("<<ComboboxSelected>>", self.picked)
        pan = tk.PanedWindow(root, orient="vertical", bg=BG, sashwidth=6)
        pan.pack(fill="both", expand=True, padx=14, pady=(0, 12))
        f1 = tk.Frame(pan, bg=BG)
        self.tree = ttk.Treeview(f1, columns=("what", "file", "why"), show="headings")
        for c, t, w in (("what", "", 80), ("file", "File", 470), ("why", "What happened", 520)):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, stretch=c == "why")
        sb = ttk.Scrollbar(f1, command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self.show)
        for k, c in COL.items():
            self.tree.tag_configure(k, foreground=c)
        self.text = tk.Text(pan, bg=PANEL, fg=FG, font=("Consolas", 10), wrap="none", relief="flat")
        self.text.tag_configure("+", foreground="#4ade80")
        self.text.tag_configure("-", foreground="#f87171")
        pan.add(f1, height=330)
        pan.add(self.text)
        self.pump()
        self.check()

    def run(self, work, done):
        if self.busy:
            return
        self.busy = True

        def go():
            try:
                self.q.put((done, work(), None))
            except Exception as e:  # noqa: BLE001   shown to the user
                self.q.put((done, None, e))
        threading.Thread(target=go, daemon=True).start()

    def pump(self):
        try:
            while True:
                done, res, err = self.q.get_nowait()
                self.busy = False
                if err:
                    self.head.configure(text="That did not work", fg=COL["lost"])
                    self.sub.configure(text=str(err))
                else:
                    done(res)
        except queue.Empty:
            pass
        self.root.after(80, self.pump)

    def check(self):
        self.head.configure(text="Checking...", fg=FG)
        self.run(lambda: (self.g.check(self.since), self.g.snapshots()), self.fill)

    def fill(self, r):
        res, snaps = r
        self.tree.delete(*self.tree.get_children())
        self.text.delete("1.0", "end")
        for k in ("lost", "look", "changed", "new"):
            for x in res[k]:
                self.tree.insert("", "end", values=(NAME[k], x["file"], x["why"]), tags=(k,))
        n = len(res["lost"])
        if n:
            self.head.configure(text="%d thing%s may be LOST - look at the red rows" % (n, "" if n == 1 else "s"), fg=COL["lost"])
        elif not snaps:
            self.head.configure(text="No snapshot yet - press Save snapshot to start", fg=COL["look"])
        else:
            self.head.configure(text="Nothing is lost", fg=COL["new"])
        b = res["base"]
        self.sub.configure(text="%d changed, %d new, %d to look at%s" % (
            len(res["changed"]), len(res["new"]), len(res["look"]),
            " since " + b["time"].replace("T", " ") if b else ""))
        self.ids = [s["id"] for s in snaps]
        self.pick["values"] = ["%s  %s" % (s["time"].replace("T", " ")[:16], s["label"]) for s in snaps]
        if b:
            self.pick.current(self.ids.index(b["id"]))

    def picked(self, _e=None):
        self.since = self.ids[self.pick.current()]
        self.check()

    def sel(self):
        s = self.tree.selection()
        if not s:
            messagebox.showinfo(APP, "Click a file in the list first.", parent=self.root)
            return None
        return self.tree.item(s[0], "values")[1]

    def show(self, _e=None):
        s = self.tree.selection()
        if not s:
            return
        self.text.delete("1.0", "end")
        try:
            d = self.g.diff(self.tree.item(s[0], "values")[1], self.since)
        except (OSError, ValueError) as e:
            d = str(e)
        lines = (d or "(no difference to the snapshot)").split("\n")
        for ln in lines[:3000]:
            self.text.insert("end", ln + "\n", ln[:1] if ln[:1] in "+-" and ln[:1] else "")
        if len(lines) > 3000:
            self.text.insert("end", "... %d more lines" % (len(lines) - 3000))

    def snap(self):
        if any(self.tree.item(i, "values")[0] == "LOST" for i in self.tree.get_children()) and not messagebox.askyesno(
                APP, "Some rows are red. A snapshot now makes them the new normal.\n\nSave it anyway?", parent=self.root,
                icon="warning", default="no"):
            return
        label = simpledialog.askstring(APP, "A short note for this snapshot (optional):", parent=self.root)
        if label is None:
            return
        self.since = None
        self.head.configure(text="Saving...", fg=FG)
        self.run(lambda: self.g.snapshot(label), lambda _s: self.check())

    def restore(self):
        key = self.sel()
        if not key:
            return
        vs = self.g.versions(key)
        if not vs:
            messagebox.showinfo(APP, "There is no saved copy of that file.", parent=self.root)
            return
        win = tk.Toplevel(self.root, bg=BG)
        win.title("Which version?")
        lb = tk.Listbox(win, width=70, height=min(14, len(vs) + 1), bg=PANEL, fg=FG)
        for v in vs:
            lb.insert("end", "%s  %s" % (v[1].replace("T", " "), v[2]))
        lb.selection_set(0)
        lb.pack(padx=12, pady=12)

        def go():
            v = vs[lb.curselection()[0]] if lb.curselection() else None
            win.destroy()
            if v and messagebox.askyesno(APP, "Put back\n%s\nfrom %s?\n\nThe file as it is now is backed up first."
                                         % (key, v[1].replace("T", " ")), parent=self.root):
                self.run(lambda: self.g.restore(key, v[0], True), lambda _r: self.check())
        tk.Button(win, text="Put this version back", command=go).pack(pady=(0, 12))

    def guard(self):
        key = self.sel()
        if not key:
            return
        text = simpledialog.askstring(APP, "Text that must always stay in\n%s" % key, parent=self.root)
        if not text:
            return
        try:
            self.g.add_guard(key, text, simpledialog.askstring(APP, "Why? (optional)", parent=self.root) or "")
            self.check()
        except (ValueError, OSError) as e:
            messagebox.showerror(APP, str(e), parent=self.root)

    def guards(self):
        win = tk.Toplevel(self.root, bg=BG)
        win.title("Guarded text")
        lb = tk.Listbox(win, width=120, height=14, bg=PANEL, fg=FG)
        lb.pack(padx=12, pady=12)

        def fill():
            lb.delete(0, "end")
            for g in self.g.guards():
                lb.insert("end", "%s:  \"%s\"  %s" % (g["file"], g["text"][:60], g.get("why", "")))

        def rem():
            if lb.curselection() and messagebox.askyesno(APP, "Stop guarding this text?", parent=win):
                self.g.remove_guard(lb.curselection()[0])
                fill()
                self.check()
        tk.Button(win, text="Stop guarding", command=rem).pack(pady=(0, 12))
        fill()


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
