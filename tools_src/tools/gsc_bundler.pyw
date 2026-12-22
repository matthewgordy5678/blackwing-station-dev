"""Blackwing GSC Bundler window (main pc helper GSC 66 LIMIT, 11-29). Double-click, no commands.

Kronos loads at most 64 custom GSC scripts per match. Our blackwing_menu sources live in
kronos\\mods\\blackwing_menu\\gsc_src\\; this window runs tools\\gsc_bundle.py to pack them into a few
scripts\\zm_bwb_*.gsc bundles (Status = look only, Build + install = compile-check, back up, write).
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
import queue
import subprocess
import sys
import threading
import tkinter as tk

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "gsc_bundle.py")
BG, CARD, FG, DIM = "#14161c", "#1f232d", "#f2f4f8", "#9aa3b5"


class App:
    def __init__(self, root):
        self.root, self.q, self.busy = root, queue.Queue(), False
        root.title("Blackwing GSC Bundler")
        root.configure(bg=BG)
        tk.Label(root, text="GSC Bundler", bg=BG, fg=FG, font=("Segoe UI", 16, "bold")).pack(anchor="w", padx=14, pady=(12, 0))
        tk.Label(root, text="Kronos loads at most 64 custom scripts per match. Edit GSC in mods\\blackwing_menu\\gsc_src, "
                 "then press Build + install.\nBuild + install compiles every bundle (acts, 0 GetZero) and backs up first; "
                 "about 1 minute when a bundle changed.", bg=BG, fg=DIM, font=("Segoe UI", 9), justify="left").pack(anchor="w", padx=14)
        bar = tk.Frame(root, bg=BG)
        bar.pack(fill="x", padx=14, pady=8)
        self.btns = []
        for label, args, color in (("Status", ["status"], "#3a4056"), ("Slot list", ["slots"], "#3a4056"),
                                   ("Build only (stage)", ["stage"], "#3a4056"),
                                   ("Build + install", ["install"], "#2a7a4b")):
            b = tk.Button(bar, text=label, bg=color, fg="white", bd=0, font=("Segoe UI", 10, "bold"),
                          command=lambda a=args: self.run(a))
            b.pack(side="left", padx=(0, 8), ipadx=8, ipady=3)
            self.btns.append(b)
        self.txt = tk.Text(root, width=130, height=32, bg=CARD, fg=FG, insertbackground=FG, font=("Consolas", 9), bd=0)
        self.txt.pack(fill="both", expand=True, padx=14, pady=(0, 14))
        root.after(100, self.pump)
        self.run(["status"])

    def run(self, args):
        if self.busy:
            return
        self.busy = True
        for b in self.btns:
            b.configure(state="disabled")
        self.txt.delete("1.0", "end")
        self.txt.insert("end", "> gsc_bundle.py %s\n" % " ".join(args))

        def work():
            try:
                p = subprocess.Popen([sys.executable, "-I", SCRIPT] + args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     text=True, errors="replace", cwd=HERE,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                for line in p.stdout:
                    self.q.put(line)
                code = p.wait()
                self.q.put("\n%s (exit %d)\n" % ("OK" if code == 0 else "NEEDS ATTENTION", code))
            except Exception as e:  # noqa: BLE001
                self.q.put("could not run: %s\n" % e)
            self.q.put(None)
        threading.Thread(target=work, daemon=True).start()

    def pump(self):
        try:
            while True:
                x = self.q.get_nowait()
                if x is None:
                    self.busy = False
                    for b in self.btns:
                        b.configure(state="normal")
                else:
                    self.txt.insert("end", x)
                    self.txt.see("end")
        except queue.Empty:
            pass
        self.root.after(100, self.pump)


if __name__ == "__main__":
    r = tk.Tk()
    App(r)
    r.mainloop()
