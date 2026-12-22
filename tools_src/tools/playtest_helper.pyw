"""Blackwing Play Test Helper - a checklist that fills itself in while you play (12-02).

It only reads BO7's log (tools\\playtest_core.py): it never starts, clicks or changes the game."""
if __name__ == "__main__":  # the shared Blackwing look (tools/bw_ui.py); off with --classic or BW_UI=0
    try:
        import bw_paths
        __file__ = bw_paths.real_file(__file__)     # in an EXE: the project's folder, not the temporary one
        import bw_ui
        bw_ui.install()
    except Exception:  # noqa: BLE001 - the tool also works without it
        pass
import os
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import playtest_core as PC  # noqa: E402

APP = "Blackwing Play Test Helper"
BG, PANEL, FG, DIM = "#1b1f27", "#242a35", "#e8edf5", "#9aa5b8"
COL = {PC.PASS: "#4ade80", PC.FAIL: "#f87171", PC.WARN: "#fbbf24", PC.NOSEE: "#9aa5b8"}


class App:
    def __init__(self, root):
        self.root, self.lists, self.log, self.seen = root, PC.checklists(), PC.live_log(), None
        self.match, self.checks = None, []
        root.title(APP)
        root.geometry("1180x780")
        root.configure(bg=BG)
        top = tk.Frame(root, bg=BG)
        top.pack(fill="x", padx=14, pady=(12, 4))
        tk.Label(top, text="Map:", bg=BG, fg=FG, font=("Segoe UI", 11)).pack(side="left")
        self.pick = ttk.Combobox(top, state="readonly", width=40, values=[c["name"] for c in self.lists])
        self.pick.current(0)
        self.pick.pack(side="left", padx=8)
        self.pick.bind("<<ComboboxSelected>>", lambda _e: self.change_map())
        for text, cmd in (("Save result", self.save), ("Copy report", self.copy), ("Open old log...", self.open_log),
                          ("Back to live log", self.live), ("Earlier tests...", self.earlier)):
            tk.Button(top, text=text, command=cmd, bg="#334155", fg=FG, relief="flat", padx=10, pady=3).pack(side="left", padx=3)
        self.head = tk.Label(root, bg=BG, fg=FG, font=("Segoe UI", 16, "bold"), anchor="w")
        self.head.pack(fill="x", padx=14)
        self.src = tk.Label(root, bg=BG, fg=DIM, anchor="w")
        self.src.pack(fill="x", padx=14)
        self.how = tk.Label(root, bg=PANEL, fg=FG, justify="left", anchor="w", padx=10, pady=8, wraplength=1120)
        self.how.pack(fill="x", padx=14, pady=8)
        body = tk.Frame(root, bg=BG)
        body.pack(fill="both", expand=True, padx=14, pady=(0, 12))
        body.columnconfigure(0, weight=1, uniform="a")
        body.columnconfigure(1, weight=1, uniform="a")
        body.rowconfigure(0, weight=1)
        self.auto = tk.Frame(body, bg=PANEL, padx=10, pady=8)
        self.auto.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        self.ask = tk.Frame(body, bg=PANEL, padx=10, pady=8)
        self.ask.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        self.change_map()
        self.poll()

    @property
    def cl(self):
        return self.lists[self.pick.current()]

    def answers(self):
        return {k: {"answer": a.get(), "note": n.get().strip()} for k, (a, n) in self.vars.items()}

    def dirty(self):
        return any(a["answer"] or a["note"] for a in self.answers().values())

    def change_map(self):
        self.how.configure(text="\n".join("%d. %s" % (i, s) for i, s in enumerate(self.cl["start"], 1)))
        for w in self.ask.winfo_children():
            w.destroy()
        tk.Label(self.ask, text="You answer these", bg=PANEL, fg=FG, font=("Segoe UI", 12, "bold")).pack(anchor="w")
        self.vars = {}
        for q in self.cl["questions"]:
            a, n = tk.StringVar(self.root, ""), tk.StringVar(self.root, "")
            self.vars[q["id"]] = (a, n)
            tk.Label(self.ask, text=q["ask"], bg=PANEL, fg=FG, anchor="w", wraplength=520, justify="left").pack(fill="x", pady=(4, 0))
            r = tk.Frame(self.ask, bg=PANEL)
            r.pack(fill="x")
            for text, val in (("Yes", "yes"), ("No", "no"), ("Not checked", "")):
                tk.Radiobutton(r, text=text, value=val, variable=a, command=self.headline, bg=PANEL, fg=DIM, selectcolor=BG,
                               activebackground=PANEL, activeforeground=FG).pack(side="left")
            tk.Entry(r, textvariable=n, bg=BG, fg=FG, insertbackground=FG, relief="flat").pack(side="left", fill="x", expand=True, padx=6)
        self.seen = None
        self.refresh()

    def poll(self):
        self.refresh()
        self.root.after(3000, self.poll)

    def refresh(self):
        try:
            st = os.stat(self.log)
            mark = (self.log, st.st_size, st.st_mtime)
            if mark == self.seen:
                return
            self.match, self.checks = PC.evaluate(PC.read_log(self.log), self.cl)
            self.seen = mark
            self.src.configure(text="Reading: " + self.log)
        except OSError as e:
            self.seen, self.match, self.checks = None, None, []
            self.src.configure(text="No log to read yet (%s)" % e.strerror)
        for w in self.auto.winfo_children():
            w.destroy()
        tk.Label(self.auto, text="The log fills these in", bg=PANEL, fg=FG, font=("Segoe UI", 12, "bold")).pack(anchor="w")
        for c in self.checks:
            r = tk.Frame(self.auto, bg=PANEL)
            r.pack(fill="x", pady=3)
            tk.Label(r, text=c["status"], bg=PANEL, fg=COL[c["status"]], width=9, anchor="nw", font=("Segoe UI", 10, "bold")).pack(side="left", anchor="n")
            tk.Label(r, text=c["title"] + ("\n" + c["detail"] if c["detail"] else ""), bg=PANEL, fg=FG, justify="left",
                     anchor="w", wraplength=440).pack(side="left", fill="x")
        self.headline()

    def result(self):
        return PC.make_result(self.cl, self.checks, self.answers(), self.log, self.match)

    def headline(self):
        v = self.result()["verdict"]
        self.head.configure(text=v, fg=COL[PC.FAIL] if v.startswith("PROBLEMS") else COL[PC.PASS] if v.startswith("WORKS") else COL[PC.WARN])

    def save(self):
        if not self.match and not self.dirty():
            messagebox.showinfo(APP, "There is nothing to save yet: no match in the log and no answers.", parent=self.root)
            return
        try:
            messagebox.showinfo(APP, "Saved:\n" + PC.save_result(self.result()), parent=self.root)
        except OSError as e:
            messagebox.showerror(APP, "Could not save: %s" % e, parent=self.root)

    def copy(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(PC.report(self.result(), self.cl))
        self.src.configure(text="Report copied. Paste it to Claude or a friend.")

    def open_log(self):
        p = filedialog.askopenfilename(parent=self.root, initialdir=PC.bw_paths.logs(), filetypes=[("Logs", "*.log"), ("All", "*.*")])
        if p:
            self.log, self.seen = p, None
            self.refresh()

    def live(self):
        self.log, self.seen = PC.live_log(), None
        self.refresh()

    def earlier(self):
        h = PC.history()
        messagebox.showinfo(APP, "\n".join("%s  %s\n      %s" % (s.replace("T", " "), n, v) for s, n, v in h[:15]) or "No saved tests yet.",
                            parent=self.root)


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
