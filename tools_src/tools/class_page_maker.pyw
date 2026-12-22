"""class_page_maker.pyw - Class Page Maker: our original BO3 guns in BO7's OWN class page (CUSTOM LOADOUT > weapon tabs), each in the tab you choose."""
if __name__ == "__main__":  # the shared Blackwing look (tools/bw_ui.py); off with --classic or BW_UI=0
    try:
        import bw_paths
        __file__ = bw_paths.real_file(__file__)     # in an EXE: the project's folder, not the temporary one
        import bw_ui
        bw_ui.install()
    except Exception:  # noqa: BLE001 - the tool also works without it
        pass
import os, queue, sys, threading, tkinter as tk
from tkinter import messagebox, ttk
HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import class_page_core as C

BG, FG, HI = "#0e1320", "#e8eefc", "#4dc8f0"


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Class Page Maker - BO3 guns in BO7's own class page")
        self.geometry("1060x700")
        self.configure(bg=BG)
        self.q, self.busy, self.pics = queue.Queue(), False, {}
        ttk.Style(self).theme_use("clam")
        top = tk.Frame(self, bg=BG)
        top.pack(fill="x", padx=12, pady=8)
        tk.Label(top, text="Pick a tab, pick a gun, move it where you want it. Then press PUT INTO BO7 (BO7 must be closed).", bg=BG, fg=FG, font=("Segoe UI", 11)).pack(side="left")
        mid = tk.Frame(self, bg=BG)
        mid.pack(fill="both", expand=True, padx=12)
        self.tabs = tk.Listbox(mid, width=24, font=("Segoe UI", 12), bg="#161d30", fg=FG, selectbackground="#5a2fd0", exportselection=False)
        self.tabs.pack(side="left", fill="y")
        self.guns = tk.Listbox(mid, width=30, font=("Segoe UI", 12), bg="#161d30", fg=FG, selectbackground="#5a2fd0", exportselection=False)
        self.guns.pack(side="left", fill="y", padx=8)
        right = tk.Frame(mid, bg=BG)
        right.pack(side="left", fill="both", expand=True)
        self.name = tk.Label(right, bg=BG, fg=FG, font=("Segoe UI", 22, "bold"), anchor="w")
        self.name.pack(fill="x")
        self.text = tk.Label(right, bg=BG, fg="#b8c4d6", font=("Segoe UI", 11), anchor="w", justify="left", wraplength=480)
        self.text.pack(fill="x")
        self.pic = tk.Label(right, bg=BG)
        self.pic.pack(pady=20)
        row = tk.Frame(right, bg=BG)
        row.pack(fill="x")
        tk.Label(row, text="Show this gun in:", bg=BG, fg=FG, font=("Segoe UI", 11)).pack(side="left")
        self.cats = C.CATS + [("none", "NOT SHOWN")]
        self.to = ttk.Combobox(row, values=[n for _c, n in self.cats], state="readonly", width=24)
        self.to.pack(side="left", padx=8)
        self.to.bind("<<ComboboxSelected>>", lambda _e: self.move())
        row2 = tk.Frame(right, bg=BG)
        row2.pack(fill="x", pady=10)
        tk.Label(row2, text="Original BO3 sound:", bg=BG, fg=FG, font=("Segoe UI", 11)).pack(side="left")
        for t, part in (("Shot", "f"), ("Hit", "i"), ("Reload", "r")):
            tk.Button(row2, text=t, command=lambda x=part: self.hear(x), bg="#24304d", fg="white", relief="flat", padx=10).pack(side="left", padx=4)
        tk.Button(row2, text="Get all sounds out of my BO3", command=self.sounds, bg="#24304d", fg="white", relief="flat", padx=10).pack(side="left", padx=4)
        bot = tk.Frame(self, bg=BG)
        bot.pack(fill="x", padx=12, pady=10)
        self.all = tk.BooleanVar(value=True)
        tk.Checkbutton(bot, text="also the gun models + the script that gives the gun", variable=self.all, bg=BG, fg=FG, selectcolor="#161d30", activebackground=BG, activeforeground=FG).pack(side="left")
        for t, f in (("PUT INTO BO7", self.put), ("TAKE OUT", self.out), ("MAKE ONLY (no install)", self.make)):
            tk.Button(bot, text=t, command=f, bg="#5a2fd0" if t.startswith("PUT") else "#24304d", fg="white", font=("Segoe UI", 11, "bold"), relief="flat", padx=14, pady=6).pack(side="left", padx=6)
        self.info = tk.Label(self, bg=BG, fg=HI, anchor="w", font=("Segoe UI", 10), justify="left", wraplength=1020)
        self.info.pack(fill="x", padx=12, pady=(0, 10))
        self.tabs.bind("<<ListboxSelect>>", lambda _e: self.show_guns())
        self.guns.bind("<<ListboxSelect>>", lambda _e: self.show_gun())
        self.fill()
        self.state_text()
        self.after(150, self.poll)

    def fill(self, cat=0):
        self.m, self.g = C.cats(), C.all_guns()
        self.tabs.delete(0, "end")
        for c, n in self.cats:
            self.tabs.insert("end", "%s  (%d)" % (n.title(), sum(1 for k in self.g if self.m.get(k) == c)))
        self.tabs.selection_set(cat)
        self.show_guns()

    def cat(self):
        s = self.tabs.curselection()
        return self.cats[s[0]][0] if s else "wonder"

    def show_guns(self):
        c = self.cat()
        self.list = [r[0] for r in C.rows() if r[1] == c] if c != "none" else [k for k in self.g if self.m.get(k) == "none"]
        self.guns.delete(0, "end")
        for k in self.list:
            self.guns.insert("end", self.g[k][1])
        if self.list:
            self.guns.selection_set(0)
        self.show_gun()

    def gun(self):
        s = self.guns.curselection()
        return self.list[s[0]] if s else None

    def show_gun(self):
        k = self.gun()
        self.name.config(text=self.g[k][1] if k else "")
        self.text.config(text=C.about(self.g[k]) if k else "No gun in this tab.")
        p = os.path.join(C.ICONS, "bw_gi_%s.png" % k)
        if k and k not in self.pics and os.path.isfile(p):
            self.pics[k] = tk.PhotoImage(file=p)
        self.pic.config(image=self.pics.get(k, ""))
        if k:
            self.to.set(dict(self.cats)[self.m.get(k, "none")])

    def move(self):
        k = self.gun()
        if k:
            C.move(k, next(c for c, n in self.cats if n == self.to.get()))
            self.fill([c for c, _n in self.cats].index(self.cat()))
            self.info.config(text="%s moved. Press PUT INTO BO7 to use it." % self.g[k][1])

    def state_text(self):
        s = C.status()
        self.info.config(text="In BO7 now: class page %s, script that gives the gun %s, gun models %d of 4, zone loader %s" % (
            "yes" if s[C.MOD] else "no", "yes" if s[C.GUNMOD] else "no", sum(v for k, v in s.items() if k.startswith("bw_guns_")), "yes" if s["stock_mod_zones"] else "NO (needed)"))

    def run(self, what, f):
        if self.busy:
            return
        self.busy = True
        self.info.config(text=what + " ...")

        def work():
            try:
                self.q.put(("ok", f()))
            except Exception as e:
                self.q.put(("bad", str(e)))
        threading.Thread(target=work, daemon=True).start()

    def poll(self):
        try:
            k, v = self.q.get_nowait()
            self.busy = False
            if k == "bad":
                messagebox.showerror("Class Page Maker", v)
            self.state_text()
            if k == "ok":
                self.info.config(text=str(v) + "\n" + self.info.cget("text"))
        except queue.Empty:
            pass
        self.after(150, self.poll)

    def put(self):
        if messagebox.askyesno("Class Page Maker", "Put the class page into BO7's mods? The folder that is there now goes to the backups."):
            g = self.all.get()
            self.run("Working", lambda: "Done: %d guns in the class page." % len(C.install(g)[1]))

    def out(self):
        self.run("Working", lambda: "Taken out: %s" % (", ".join(C.remove()) or "nothing was in"))

    def hear(self, part):
        import bo3_gun_sounds as S, winsound, subprocess, tempfile
        p = os.path.join(S.OUT, "bw_guns", "bw_gs_%s_%s.ogg" % (self.gun(), part))
        if not os.path.isfile(p):
            self.info.config(text="This gun has no such sound yet. Press \"Get all sounds out of my BO3\".")
            return
        w = os.path.join(tempfile.gettempdir(), "bw_gun_sound.wav")
        winsound.PlaySound(None, 0)
        subprocess.run([S.ffmpeg(), "-v", "error", "-y", "-i", p, w], creationflags=S.NOWIN)
        winsound.PlaySound(w, winsound.SND_FILENAME | winsound.SND_ASYNC)

    def sounds(self):
        import bo3_gun_sounds as S
        self.run("Getting the sounds out of BO3, about 5 minutes", lambda: "Sounds for %d guns. They go into BO7 with PUT INTO BO7." % len(S.make(log=lambda *_a: None)))

    def make(self):
        self.run("Working", lambda: "Made, not installed: %s" % C.make(os.path.join(C.FF, "_class_page"))[0])


if __name__ == "__main__":
    if "--smoke" in sys.argv:
        a = App()
        a.update()
        n = a.tabs.size(), a.guns.size()
        a.destroy()
        print("OK", n)
    else:
        App().mainloop()
