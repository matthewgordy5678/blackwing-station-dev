"""Blackwing Bot Brain Maker - make the computer teammates smarter, like the BO3 brain. Double-click (or py -3 bot_brain_maker.pyw).
main pc helper BOT BRAIN, 11-29. Tkinter only; the work is in tools\\bot_brain_core.py.

  data\\bots\\brain.json      profiles (Rookie / Veteran / Elite / Custom), who uses which (computers 1-250), perks, chat
  Check                      every number in range, names, perk orders + compile checks of the two GSCs
  Put it in the game               checks, backup (tools\\bw_backup.py), then the Kronos store kronos\\blackwing_botbrain\\brain.json
  Test in BO7 switch         kronos\\blackwing_botbrain_cfg\\settings.json (brain / hero looks / move probe). Never starts the game.
  Results                    what the brain wrote in the last match (kronos\\blackwing_botbrain_out\\results.json)
  Target BO3 (12-01)         Put it in the game makes a Black Ops III pack instead: tools\\bot_bo3_export.py ->
                             D:\\zm_bo7_staging\\bo3_export\\bots\\ (test-client computers / AI companions). BO7 unchanged.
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
import queue
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bot_brain_core as B  # noqa: E402
import bo3_ebm_common as K3  # noqa: E402  (Target: BO3)
import game_targets as GT  # noqa: E402  shared per-tool target registry

APP = "Blackwing Bot Brain Maker"
BG = "#1b1f27"
PANEL = "#242a35"
FG = "#e8edf5"
DIM = "#9aa5b8"
ACCENT = "#38bdf8"
GOOD = "#4ade80"
WARN = "#fbbf24"
BAD = "#f87171"


class Tip:
    """hover tooltip"""
    def __init__(self, w, text):
        self.w, self.text, self.top = w, text, None
        w.bind("<Enter>", self.show, add="+")
        w.bind("<Leave>", self.hide, add="+")

    def show(self, _e=None):
        if self.top or not self.text:
            return
        x, y = self.w.winfo_rootx() + 20, self.w.winfo_rooty() + self.w.winfo_height() + 4
        self.top = tk.Toplevel(self.w)
        self.top.wm_overrideredirect(True)
        self.top.wm_geometry("+%d+%d" % (x, y))
        tk.Label(self.top, text=self.text, bg="#0d0f14", fg=FG, justify="left", wraplength=420, padx=8, pady=5,
                 font=("Segoe UI", 9), relief="solid", bd=1).pack()

    def hide(self, _e=None):
        if self.top:
            self.top.destroy()
            self.top = None


class App:
    def __init__(self, root):
        self.root = root
        root.title(APP)
        root.geometry("1380x860")
        root.minsize(1100, 680)
        root.configure(bg=BG)
        self.q = queue.Queue()
        self.busy = False
        self.dirty = False
        self.d = B.load()
        self.cur = 0
        self.vars = {}
        self.heroes = B.heroes()
        self.hero_name = {h[0]: h[1] for h in self.heroes}
        self.style()
        self.build_ui()
        self.show_profile(0)
        self.refresh_computers()
        self.paint_switch()
        self.root.after(100, self.pump)
        self.root.protocol("WM_DELETE_WINDOW", self.close)

    # ------------------------------------------------------------------ look
    def style(self):
        s = ttk.Style(self.root)
        try:
            s.theme_use("clam")
        except tk.TclError:
            pass
        s.configure(".", background=BG, foreground=FG, fieldbackground=PANEL, font=("Segoe UI", 10), bordercolor="#3a4252")
        s.configure("TFrame", background=BG)
        s.configure("TLabel", background=BG, foreground=FG)
        s.configure("Dim.TLabel", foreground=DIM)
        s.configure("Head.TLabel", font=("Segoe UI", 15, "bold"), foreground=ACCENT)
        s.configure("Grp.TLabel", font=("Segoe UI", 10, "bold"), foreground=ACCENT)
        s.configure("TButton", background="#334155", foreground=FG, padding=(10, 5))
        s.map("TButton", background=[("active", "#475569")])
        s.configure("Accent.TButton", background="#0e7490", font=("Segoe UI", 10, "bold"))
        s.configure("New.TButton", background="#15803d", font=("Segoe UI", 10, "bold"))
        s.configure("Red.TButton", background="#9b2c2c", font=("Segoe UI", 10, "bold"))
        s.configure("TEntry", fieldbackground=PANEL, foreground=FG, insertcolor=FG)
        s.configure("TCombobox", fieldbackground=PANEL, foreground=FG, arrowcolor=FG)
        s.configure("TSpinbox", fieldbackground=PANEL, foreground=FG, arrowcolor=FG)
        s.configure("TCheckbutton", background=BG, foreground=FG)
        s.configure("TNotebook", background=BG, borderwidth=0)
        s.configure("TNotebook.Tab", background="#2a303b", foreground=DIM, padding=(14, 6))
        s.map("TNotebook.Tab", background=[("selected", PANEL)], foreground=[("selected", FG)])
        s.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=FG, rowheight=24)
        s.configure("Treeview.Heading", background="#2a303b", foreground=FG)

    def build_ui(self):
        top = ttk.Frame(self.root, padding=(12, 10, 12, 4))
        top.pack(fill="x")
        ttk.Label(top, text="BOT BRAIN MAKER", style="Head.TLabel").pack(side="left")
        ttk.Label(top, text="  computer teammates that play like people (BO3 brain) - up to 250", style="Dim.TLabel").pack(side="left")
        bar = ttk.Frame(self.root, padding=(12, 2))
        bar.pack(fill="x")
        ttk.Button(bar, text="Save", command=self.save).pack(side="left", padx=(0, 6))
        ttk.Button(bar, text="Check", command=self.check).pack(side="left", padx=6)
        ttk.Button(bar, text="Put it in the game", style="Accent.TButton", command=self.write_clicked).pack(side="left", padx=6)
        # 12-01 Target: BO7 (as always) / BO3 = Put it in the game makes the BO3 pack in staging (tools\bot_bo3_export.py)
        self.target = K3.target_combo(bar, tool="bot_brain_maker")
        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=10)
        self.v_looks = tk.IntVar(value=0)
        self.v_move = tk.IntVar(value=0)
        cb = ttk.Checkbutton(bar, text="+ heroes on computers", variable=self.v_looks)
        cb.pack(side="left")
        Tip(cb, "Part of zm_blackwing_botbrain.gsc: every computer wears its hero (pick, else random) - setmodel on an AI is unproven, so it is part of the test switch.")
        cb = ttk.Checkbutton(bar, text="+ move probe (experimental)", variable=self.v_move)
        cb.pack(side="left", padx=(8, 8))
        Tip(cb, "Switches on the move probe (gsc_src/zm_blackwing_botbrain_move.gsc, its own bundle zm_bwb_botmove): setgoalpos walking (explore, strafe, power-ups). No working mod uses setgoalpos yet; if Kronos refuses it only that file is lost.")
        ttk.Label(bar, text="spawn").pack(side="left")
        self.sp_spawn = ttk.Spinbox(bar, from_=0, to=250, width=4)
        self.sp_spawn.set(4)
        self.sp_spawn.pack(side="left", padx=(2, 8))
        Tip(self.sp_spawn, "Computers the brain spawns itself once round 1 runs (Forge Tools scr_gb_spawn, like the self test). 0 = none, add them with +1 Computer.")
        self.b_test = ttk.Button(bar, text="Test in BO7: OFF", style="New.TButton", command=self.toggle_test)
        self.b_test.pack(side="left")
        Tip(self.b_test, "ON = writes the mod first, then the switch file. The next match runs the brain (debug lines on). It never starts or closes the game.")
        self.status = ttk.Label(bar, text="", style="Dim.TLabel")
        self.status.pack(side="left", padx=14)

        self.nb = ttk.Notebook(self.root)
        self.nb.pack(fill="both", expand=True, padx=12, pady=8)
        self.tab_prof = ttk.Frame(self.nb, padding=8)
        self.tab_comp = ttk.Frame(self.nb, padding=8)
        self.tab_perk = ttk.Frame(self.nb, padding=8)
        self.tab_chat = ttk.Frame(self.nb, padding=8)
        self.tab_glob = ttk.Frame(self.nb, padding=8)
        self.tab_res = ttk.Frame(self.nb, padding=8)
        self.tab_log = ttk.Frame(self.nb, padding=8)
        for t, n in ((self.tab_prof, "Profiles"), (self.tab_comp, "Computers 1-250"), (self.tab_perk, "Perks + guns"),
                     (self.tab_chat, "Chat lines"), (self.tab_glob, "Settings + CPU"), (self.tab_res, "Results"),
                     (self.tab_log, "Log")):
            self.nb.add(t, text=n)
        self.build_prof()
        self.build_comp()
        self.build_perk()
        self.build_chat()
        self.build_glob()
        self.build_res()
        self.build_log()

    # ------------------------------------------------------------------ profiles
    def build_prof(self):
        f = self.tab_prof
        left = ttk.Frame(f)
        left.pack(side="left", fill="y")
        ttk.Label(left, text="Profiles", style="Grp.TLabel").pack(anchor="w")
        self.lb_prof = tk.Listbox(left, bg=PANEL, fg=FG, selectbackground="#0e7490", width=22, height=12, bd=0,
                                  font=("Segoe UI", 11), exportselection=False)
        self.lb_prof.pack(fill="y", pady=4)
        self.lb_prof.bind("<<ListboxSelect>>", lambda e: self.pick_profile())
        for t, c in (("New", self.new_profile), ("Copy", self.copy_profile), ("Rename", self.rename_profile),
                     ("Delete", self.del_profile)):
            ttk.Button(left, text=t, command=c).pack(fill="x", pady=2)
        ttk.Label(left, text="\nPerk buy order\n(drag to reorder)", style="Grp.TLabel").pack(anchor="w")
        self.lb_perks = tk.Listbox(left, bg=PANEL, fg=FG, selectbackground="#0e7490", width=22, height=8, bd=0,
                                   exportselection=False)
        self.lb_perks.pack(fill="x", pady=4)
        self.lb_perks.bind("<Button-1>", self.drag_start)
        self.lb_perks.bind("<B1-Motion>", self.drag_move)
        row = ttk.Frame(left)
        row.pack(fill="x")
        self.cb_addperk = ttk.Combobox(row, state="readonly", width=12)
        self.cb_addperk.pack(side="left")
        ttk.Button(row, text="+", width=3, command=self.add_perk_order).pack(side="left", padx=2)
        ttk.Button(row, text="-", width=3, command=self.del_perk_order).pack(side="left")

        right = ttk.Frame(f)
        right.pack(side="left", fill="both", expand=True, padx=(14, 0))
        hdr = ttk.Frame(right)
        hdr.pack(fill="x")
        ttk.Label(hdr, text="Description").pack(side="left")
        self.e_desc = ttk.Entry(hdr, width=70)
        self.e_desc.pack(side="left", padx=6)
        ttk.Label(hdr, text="Personality").pack(side="left", padx=(10, 0))
        self.cb_pers = ttk.Combobox(hdr, values=B.PERSONALITIES, state="readonly", width=9)
        self.cb_pers.pack(side="left", padx=4)
        Tip(self.cb_pers, "BO3 give_personality: deal = round robin chatty / hothead / careful / quiet. Chatty talks x2, quiet x0.5, hothead sees further and stands in trains, careful retreats earlier.")
        ttk.Label(hdr, text="Mix weight").pack(side="left", padx=(10, 0))
        self.sp_mix = ttk.Spinbox(hdr, from_=0, to=20, width=4)
        self.sp_mix.pack(side="left", padx=4)
        Tip(self.sp_mix, "Weight in the 'random mix' assignment (0 = never picked at random).")
        grid = ttk.Frame(right)
        grid.pack(fill="both", expand=True, pady=8)
        groups = []
        for k, grp, *_ in B.FIELDS:
            if grp not in groups:
                groups.append(grp)
        cols = 3
        for gi, grp in enumerate(groups):
            box = ttk.Frame(grid, padding=6)
            box.grid(row=gi // cols, column=gi % cols, sticky="nw", padx=6, pady=4)
            ttk.Label(box, text=grp.upper(), style="Grp.TLabel").grid(row=0, column=0, columnspan=2, sticky="w")
            r = 1
            for k, g2, label, kind, lo, hi, tip in B.FIELDS:
                if g2 != grp:
                    continue
                if kind == "bool":
                    v = tk.IntVar()
                    w = ttk.Checkbutton(box, text=label, variable=v, command=self.mark)
                    w.grid(row=r, column=0, columnspan=2, sticky="w")
                elif kind == "choice":
                    v = tk.StringVar()
                    names = B.TARGETS if k == "tgt" else B.REVIVE_PRI
                    ttk.Label(box, text=label).grid(row=r, column=0, sticky="w")
                    w = ttk.Combobox(box, textvariable=v, values=["%d %s" % (i, n) for i, n in names.items()],
                                     state="readonly", width=16)
                    w.grid(row=r, column=1, sticky="w", padx=4)
                    w.bind("<<ComboboxSelected>>", lambda e: self.mark())
                else:
                    v = tk.StringVar()
                    ttk.Label(box, text=label).grid(row=r, column=0, sticky="w")
                    w = ttk.Spinbox(box, from_=lo, to=hi, textvariable=v, width=8, command=self.mark)
                    w.grid(row=r, column=1, sticky="w", padx=4)
                    w.bind("<KeyRelease>", lambda e: self.mark())
                Tip(w, "%s\n(%s..%s)" % (tip, lo, hi) if kind == "int" else tip)
                self.vars[k] = (kind, v)
                r += 1

    def show_profile(self, i):
        self.lb_prof.delete(0, "end")
        for p in self.d["profiles"]:
            self.lb_prof.insert("end", p["name"])
        i = max(0, min(i, len(self.d["profiles"]) - 1))
        self.cur = i
        self.lb_prof.selection_clear(0, "end")
        self.lb_prof.selection_set(i)
        p = self.d["profiles"][i]
        for k, (kind, v) in self.vars.items():
            val = p.get(k, 0)
            if kind == "choice":
                names = B.TARGETS if k == "tgt" else B.REVIVE_PRI
                v.set("%d %s" % (val, names.get(val, "?")))
            else:
                v.set(val)
        self.e_desc.delete(0, "end")
        self.e_desc.insert(0, p.get("desc", ""))
        self.cb_pers.set(p.get("pers", "deal"))
        self.sp_mix.set(p.get("mix", 0))
        self.lb_perks.delete(0, "end")
        for pid in p.get("perks", []):
            self.lb_perks.insert("end", pid)
        self.cb_addperk["values"] = [x["id"] for x in self.d["perks"]]

    def pull_profile(self):
        """editor -> data (current profile)"""
        if not self.d["profiles"]:
            return
        p = self.d["profiles"][self.cur]
        for k, (kind, v) in self.vars.items():
            try:
                raw = v.get()
                p[k] = int(str(raw).split()[0]) if kind == "choice" else int(float(raw))
            except (ValueError, IndexError, tk.TclError):
                pass
        p["desc"] = self.e_desc.get()
        p["pers"] = self.cb_pers.get() or "deal"
        try:
            p["mix"] = int(self.sp_mix.get())
        except ValueError:
            pass
        p["perks"] = list(self.lb_perks.get(0, "end"))

    def pick_profile(self):
        sel = self.lb_prof.curselection()
        if not sel or sel[0] == self.cur:
            return
        self.pull_profile()
        self.show_profile(sel[0])

    def ask_name(self, title, init=""):
        n = simpledialog.askstring(APP, title, initialvalue=init, parent=self.root)
        if not n:
            return None
        n = n.strip()
        if n.lower() in [x.lower() for x in B.pnames(self.d)]:
            messagebox.showerror(APP, "A profile called %s exists already." % n)
            return None
        return n

    def new_profile(self):
        self.pull_profile()
        n = self.ask_name("Name of the new profile:")
        if n:
            p = copy.deepcopy(B.defaults()["profiles"][1])
            p["name"], p["desc"] = n, "New profile (Veteran values)."
            self.d["profiles"].append(p)
            self.mark()
            self.show_profile(len(self.d["profiles"]) - 1)

    def copy_profile(self):
        self.pull_profile()
        n = self.ask_name("Name of the copy:", self.d["profiles"][self.cur]["name"] + " 2")
        if n:
            p = copy.deepcopy(self.d["profiles"][self.cur])
            p["name"] = n
            self.d["profiles"].append(p)
            self.mark()
            self.show_profile(len(self.d["profiles"]) - 1)

    def rename_profile(self):
        self.pull_profile()
        old = self.d["profiles"][self.cur]["name"]
        n = self.ask_name("New name for %s:" % old, old)
        if not n:
            return
        self.d["profiles"][self.cur]["name"] = n
        a = self.d["assign"]
        if a["all"] == old:
            a["all"] = n
        a["role"] = [n if x == old else x for x in a["role"]]
        for dct in (a["era"], a["slots"]):
            for k in list(dct):
                if dct[k] == old:
                    dct[k] = n
        self.mark()
        self.show_profile(self.cur)
        self.refresh_computers()

    def del_profile(self):
        if len(self.d["profiles"]) <= 1:
            return
        name = self.d["profiles"][self.cur]["name"]
        if not messagebox.askyesno(APP, "Delete profile %s? Computers using it fall back to the first profile." % name):
            return
        del self.d["profiles"][self.cur]
        first = self.d["profiles"][0]["name"]
        a = self.d["assign"]
        if a["all"] == name:
            a["all"] = first
        a["role"] = [first if x == name else x for x in a["role"]]
        for dct in (a["era"], a["slots"]):
            for k in list(dct):
                if dct[k] == name:
                    dct[k] = first
        self.mark()
        self.show_profile(0)
        self.refresh_computers()

    def drag_start(self, e):
        self._drag = self.lb_perks.nearest(e.y)

    def drag_move(self, e):
        i = self.lb_perks.nearest(e.y)
        j = getattr(self, "_drag", None)
        if j is None or i == j:
            return
        txt = self.lb_perks.get(j)
        self.lb_perks.delete(j)
        self.lb_perks.insert(i, txt)
        self.lb_perks.selection_clear(0, "end")
        self.lb_perks.selection_set(i)
        self._drag = i
        self.mark()

    def add_perk_order(self):
        pid = self.cb_addperk.get()
        if pid and pid not in self.lb_perks.get(0, "end"):
            self.lb_perks.insert("end", pid)
            self.mark()

    def del_perk_order(self):
        sel = self.lb_perks.curselection()
        if sel:
            self.lb_perks.delete(sel[0])
            self.mark()

    # ------------------------------------------------------------------ computers 1-71
    def build_comp(self):
        f = self.tab_comp
        top = ttk.Frame(f)
        top.pack(fill="x")
        ttk.Label(top, text="Who uses which profile").pack(side="left")
        self.cb_mode = ttk.Combobox(top, values=list(B.ASSIGN_MODES), state="readonly", width=8)
        self.cb_mode.pack(side="left", padx=6)
        self.cb_mode.bind("<<ComboboxSelected>>", lambda e: self.assign_changed())
        self.l_mode = ttk.Label(top, text="", style="Dim.TLabel")
        self.l_mode.pack(side="left", padx=6)
        ttk.Label(top, text="   'all' / fallback profile").pack(side="left")
        self.cb_all = ttk.Combobox(top, state="readonly", width=12)
        self.cb_all.pack(side="left", padx=6)
        self.cb_all.bind("<<ComboboxSelected>>", lambda e: self.assign_changed())
        mid = ttk.Frame(f)
        mid.pack(fill="x", pady=6)
        ttk.Label(mid, text="Squad roles (position 1-4 in each squad of 4):").pack(side="left")
        self.cb_role = []
        for i in range(4):
            c = ttk.Combobox(mid, state="readonly", width=10)
            c.pack(side="left", padx=3)
            c.bind("<<ComboboxSelected>>", lambda e: self.assign_changed())
            self.cb_role.append(c)
        bulk = ttk.Frame(f)
        bulk.pack(fill="x", pady=4)
        ttk.Label(bulk, text="Bulk:").pack(side="left")
        for t, c in (("All computers -> selected profile", self.bulk_all), ("Random mix", self.bulk_random),
                     ("By hero era...", self.bulk_era), ("By squad role", self.bulk_role),
                     ("Clear per-computer picks", self.bulk_clear)):
            ttk.Button(bulk, text=t, command=c).pack(side="left", padx=3)
        body = ttk.Frame(f)
        body.pack(fill="both", expand=True)
        cols = ("n", "profile", "hero", "squad")
        self.tv = ttk.Treeview(body, columns=cols, show="headings", selectmode="extended")
        for c, w, t in (("n", 80, "Computer"), ("profile", 200, "Profile (pick)"), ("hero", 300, "Hero (pick)"),
                        ("squad", 120, "Squad / role")):
            self.tv.heading(c, text=t)
            self.tv.column(c, width=w, anchor="w")
        sb = ttk.Scrollbar(body, command=self.tv.yview)
        self.tv.configure(yscrollcommand=sb.set)
        self.tv.pack(side="left", fill="both", expand=True)
        sb.pack(side="left", fill="y")
        side = ttk.Frame(body, padding=(10, 0))
        side.pack(side="left", fill="y")
        ttk.Label(side, text="Selected computers:", style="Grp.TLabel").pack(anchor="w")
        self.cb_slotprof = ttk.Combobox(side, state="readonly", width=16)
        self.cb_slotprof.pack(anchor="w", pady=4)
        ttk.Button(side, text="Set profile", command=self.set_slot_profile).pack(fill="x")
        ttk.Button(side, text="Profile: use the mode", command=self.clear_slot_profile).pack(fill="x", pady=2)
        ttk.Label(side, text="\nHero (search):").pack(anchor="w")
        self.e_hero = ttk.Entry(side, width=24)
        self.e_hero.pack(anchor="w")
        self.e_hero.bind("<KeyRelease>", lambda e: self.hero_search())
        self.lb_hero = tk.Listbox(side, bg=PANEL, fg=FG, selectbackground="#0e7490", width=30, height=12, bd=0,
                                  exportselection=False)
        self.lb_hero.pack(anchor="w", pady=4)
        ttk.Button(side, text="Set hero", command=self.set_slot_hero).pack(fill="x")
        ttk.Button(side, text="Hero: random / grid pick", command=self.clear_slot_hero).pack(fill="x", pady=2)
        ttk.Label(side, text="\nHero picks need '+ heroes on computers'.\nAn Operators-grid pick (FOR: COMPUTER N)\nstill wins over this list.",
                  style="Dim.TLabel").pack(anchor="w")
        self.hero_search()

    def refresh_computers(self):
        names = B.pnames(self.d)
        a = self.d["assign"]
        self.cb_mode.set(a["mode"])
        self.l_mode.config(text=B.ASSIGN_MODES.get(a["mode"], ""))
        for c in [self.cb_all, self.cb_slotprof] + self.cb_role:
            c["values"] = names
        self.cb_all.set(a["all"])
        for i, c in enumerate(self.cb_role):
            c.set(a["role"][i] if i < len(a["role"]) else names[0])
        keep = self.tv.selection()
        self.tv.delete(*self.tv.get_children())
        for n in range(1, B.MAX_SLOTS + 1):
            s = str(n)
            prof = a["slots"].get(s)
            if prof:
                ptxt = prof + "  (pick)"
            elif a["mode"] == "role":
                ptxt = (a["role"] + [a["all"]] * 4)[(n - 1) % 4] + "  (role)"
            elif a["mode"] == "random":
                ptxt = "random mix"
            elif a["mode"] == "era":
                ptxt = "by hero era"
            else:
                ptxt = a["all"]
            h = a["heroes"].get(s)
            htxt = ("%d %s  (pick)" % (h, self.hero_name.get(h, "?"))) if h else "random / grid pick"
            self.tv.insert("", "end", iid=s, values=("Computer %d" % n, ptxt, htxt,
                                                     "squad %d / %d" % ((n - 1) // 4 + 1, (n - 1) % 4 + 1)))
        if keep:
            self.tv.selection_set(keep)

    def assign_changed(self):
        a = self.d["assign"]
        a["mode"] = self.cb_mode.get() or "all"
        a["all"] = self.cb_all.get() or a["all"]
        a["role"] = [c.get() for c in self.cb_role]
        self.mark()
        self.refresh_computers()

    def sel_slots(self):
        return list(self.tv.selection())

    def set_slot_profile(self):
        p = self.cb_slotprof.get()
        if not p:
            return
        for s in self.sel_slots():
            self.d["assign"]["slots"][s] = p
        self.mark()
        self.refresh_computers()

    def clear_slot_profile(self):
        for s in self.sel_slots():
            self.d["assign"]["slots"].pop(s, None)
        self.mark()
        self.refresh_computers()

    def hero_search(self):
        t = self.e_hero.get().strip().lower()
        self.lb_hero.delete(0, "end")
        self._hero_rows = [h for h in self.heroes if not t or t in h[1].lower() or t == str(h[0])][:300]
        for h in self._hero_rows:
            self.lb_hero.insert("end", "%d  %s%s" % (h[0], h[1], "" if (h[3] or h[4]) else "  (no look)"))

    def set_slot_hero(self):
        sel = self.lb_hero.curselection()
        if not sel:
            return
        h = self._hero_rows[sel[0]][0]
        for s in self.sel_slots():
            self.d["assign"]["heroes"][s] = h
        self.mark()
        self.refresh_computers()

    def clear_slot_hero(self):
        for s in self.sel_slots():
            self.d["assign"]["heroes"].pop(s, None)
        self.mark()
        self.refresh_computers()

    def bulk_all(self):
        p = self.cb_slotprof.get() or self.cb_all.get()
        self.d["assign"]["mode"] = "all"
        self.d["assign"]["all"] = p
        self.d["assign"]["slots"] = {}
        self.mark()
        self.refresh_computers()
        self.say("all 250 computers -> %s" % p)

    def bulk_random(self):
        self.d["assign"]["mode"] = "random"
        self.mark()
        self.refresh_computers()
        self.say("random mix: weights " + ", ".join("%s %d" % (p["name"], p.get("mix", 0)) for p in self.d["profiles"]))

    def bulk_role(self):
        self.d["assign"]["mode"] = "role"
        self.mark()
        self.refresh_computers()

    def bulk_era(self):
        win = tk.Toplevel(self.root)
        win.title("Profile by hero era")
        win.configure(bg=BG)
        names = B.pnames(self.d)
        boxes = {}
        for i, e in enumerate(B.ERA_NAMES):
            ttk.Label(win, text=e).grid(row=i, column=0, sticky="w", padx=8, pady=3)
            c = ttk.Combobox(win, values=["(fallback)"] + names, state="readonly", width=14)
            c.set(self.d["assign"]["era"].get(str(i), "(fallback)"))
            c.grid(row=i, column=1, padx=8)
            boxes[str(i)] = c

        def ok():
            self.d["assign"]["era"] = {k: c.get() for k, c in boxes.items() if c.get() in names}
            self.d["assign"]["mode"] = "era"
            self.mark()
            self.refresh_computers()
            win.destroy()
        ttk.Button(win, text="Use", style="Accent.TButton", command=ok).grid(row=len(B.ERA_NAMES), column=1, pady=8)

    def bulk_clear(self):
        self.d["assign"]["slots"] = {}
        self.d["assign"]["heroes"] = {}
        self.mark()
        self.refresh_computers()

    # ------------------------------------------------------------------ perks + guns
    def build_perk(self):
        f = self.tab_perk
        ttk.Label(f, text="Perks a computer can buy (SIM buffs: zombie-body computers hold no perk machines' perks)",
                  style="Dim.TLabel").pack(anchor="w")
        self.tv_perk = ttk.Treeview(f, columns=("id", "name", "cost", "effect", "value"), show="headings", height=9)
        for c, w in (("id", 140), ("name", 180), ("cost", 80), ("effect", 120), ("value", 80)):
            self.tv_perk.heading(c, text=c)
            self.tv_perk.column(c, width=w)
        self.tv_perk.pack(fill="x", pady=4)
        r = ttk.Frame(f)
        r.pack(fill="x")
        self.pe = {}
        for k, w in (("id", 14), ("name", 18), ("cost", 7), ("value", 6)):
            ttk.Label(r, text=k).pack(side="left")
            e = ttk.Entry(r, width=w)
            e.pack(side="left", padx=4)
            self.pe[k] = e
        ttk.Label(r, text="effect").pack(side="left")
        self.pe["effect"] = ttk.Combobox(r, values=list(B.EFFECTS), state="readonly", width=8)
        self.pe["effect"].pack(side="left", padx=4)
        Tip(self.pe["effect"], "\n".join("%s: value = %s" % kv for kv in B.EFFECTS.items()))
        ttk.Button(r, text="Add / update", command=self.perk_put).pack(side="left", padx=6)
        ttk.Button(r, text="Delete", command=self.perk_del).pack(side="left")
        self.tv_perk.bind("<<TreeviewSelect>>", lambda e: self.perk_pick())
        ttk.Label(f, text="\nWall-gun tiers (bought in order, as rounds go up; SIM: harder hits)", style="Dim.TLabel").pack(anchor="w")
        self.tv_wall = ttk.Treeview(f, columns=("name", "cost", "dmg", "from"), show="headings", height=5)
        for c, w in (("name", 220), ("cost", 80), ("dmg", 80), ("from", 80)):
            self.tv_wall.heading(c, text={"dmg": "dmg +%", "from": "from round"}.get(c, c))
            self.tv_wall.column(c, width=w)
        self.tv_wall.pack(fill="x", pady=4)
        r2 = ttk.Frame(f)
        r2.pack(fill="x")
        self.we = {}
        for k, w in (("name", 20), ("cost", 7), ("dmg", 5), ("from", 5)):
            ttk.Label(r2, text=k).pack(side="left")
            e = ttk.Entry(r2, width=w)
            e.pack(side="left", padx=4)
            self.we[k] = e
        ttk.Button(r2, text="Add", command=self.wall_add).pack(side="left", padx=6)
        ttk.Button(r2, text="Delete", command=self.wall_del).pack(side="left")
        self.refresh_perks()

    def refresh_perks(self):
        self.tv_perk.delete(*self.tv_perk.get_children())
        for x in self.d["perks"]:
            self.tv_perk.insert("", "end", iid=x["id"], values=(x["id"], x["name"], x["cost"], x["effect"], x["value"]))
        self.tv_wall.delete(*self.tv_wall.get_children())
        for i, w in enumerate(self.d["walls"]):
            self.tv_wall.insert("", "end", iid=str(i), values=(w["name"], w["cost"], w["dmg"], w["from"]))
        self.cb_addperk["values"] = [x["id"] for x in self.d["perks"]]

    def perk_pick(self):
        sel = self.tv_perk.selection()
        if not sel:
            return
        x = next(p for p in self.d["perks"] if p["id"] == sel[0])
        for k in ("id", "name", "cost", "value"):
            self.pe[k].delete(0, "end")
            self.pe[k].insert(0, str(x[k]))
        self.pe["effect"].set(x["effect"])

    def perk_put(self):
        try:
            x = {"id": self.pe["id"].get().strip().lower(), "name": self.pe["name"].get().strip(),
                 "cost": int(self.pe["cost"].get()), "effect": self.pe["effect"].get() or "health",
                 "value": int(self.pe["value"].get())}
        except ValueError:
            messagebox.showerror(APP, "cost and value are whole numbers")
            return
        for i, p in enumerate(self.d["perks"]):
            if p["id"] == x["id"]:
                self.d["perks"][i] = x
                break
        else:
            self.d["perks"].append(x)
        self.mark()
        self.refresh_perks()

    def perk_del(self):
        sel = self.tv_perk.selection()
        if sel:
            self.d["perks"] = [p for p in self.d["perks"] if p["id"] != sel[0]]
            for pr in self.d["profiles"]:
                pr["perks"] = [x for x in pr["perks"] if x != sel[0]]
            self.mark()
            self.refresh_perks()
            self.show_profile(self.cur)

    def wall_add(self):
        try:
            self.d["walls"].append({"name": self.we["name"].get().strip() or "Gun", "cost": int(self.we["cost"].get()),
                                    "dmg": int(self.we["dmg"].get()), "from": int(self.we["from"].get())})
        except ValueError:
            messagebox.showerror(APP, "cost, dmg and from are whole numbers")
            return
        self.mark()
        self.refresh_perks()

    def wall_del(self):
        sel = self.tv_wall.selection()
        if sel:
            del self.d["walls"][int(sel[0])]
            self.mark()
            self.refresh_perks()

    # ------------------------------------------------------------------ chat
    def build_chat(self):
        f = self.tab_chat
        left = ttk.Frame(f)
        left.pack(side="left", fill="y")
        ttk.Label(left, text="Events", style="Grp.TLabel").pack(anchor="w")
        self.lb_ev = tk.Listbox(left, bg=PANEL, fg=FG, selectbackground="#0e7490", width=20, height=12, bd=0,
                                exportselection=False)
        self.lb_ev.pack(pady=4)
        for ev in B.EVENTS:
            self.lb_ev.insert("end", ev)
        self.lb_ev.bind("<<ListboxSelect>>", lambda e: self.chat_pick())
        self.v_hv = tk.IntVar(value=1 if self.d.get("hero_voice", True) else 0)
        cb = ttk.Checkbutton(left, text="hero lines first", variable=self.v_hv, command=self.chat_hv)
        cb.pack(anchor="w", pady=6)
        Tip(cb, "Each hero's own BO3 lines (data\\bo3_hero_vo_lines.json, the Voice Maker data) are used for joined, round start, revive, perk, own down and Pack-a-Punch; these lines are the fallback.")
        right = ttk.Frame(f)
        right.pack(side="left", fill="both", expand=True, padx=12)
        self.l_ev = ttk.Label(right, text="", style="Grp.TLabel")
        self.l_ev.pack(anchor="w")
        ttk.Label(right, text="One line per row. The computer's name is put in front (\"LUKE SKYWALKER: ...\").",
                  style="Dim.TLabel").pack(anchor="w")
        self.t_chat = tk.Text(right, bg=PANEL, fg=FG, insertbackground=FG, height=14, font=("Segoe UI", 10), bd=0)
        self.t_chat.pack(fill="both", expand=True, pady=4)
        self.t_chat.bind("<KeyRelease>", lambda e: self.chat_store())
        r = ttk.Frame(right)
        r.pack(fill="x")
        ttk.Label(r, text="Sound Maker slot (optional)").pack(side="left")
        self.e_snd = ttk.Entry(r, width=28)
        self.e_snd.pack(side="left", padx=6)
        self.e_snd.bind("<KeyRelease>", lambda e: self.chat_store())
        Tip(self.e_snd, "A slot id from the Music & Sound Maker; the brain sends level notify bw_snd_play <slot> (plays only when the Sound Maker hooks are on).")
        self.l_hv = ttk.Label(right, text="", style="Dim.TLabel", wraplength=800, justify="left")
        self.l_hv.pack(anchor="w", pady=6)
        self.hv_cache = None
        self.lb_ev.selection_set(0)
        self.chat_pick()

    def chat_pick(self):
        sel = self.lb_ev.curselection()
        if not sel:
            return
        self.ev = B.EVENTS[sel[0]]
        self.l_ev.config(text=self.ev)
        self._chat_lock = True
        self.t_chat.delete("1.0", "end")
        self.t_chat.insert("1.0", "\n".join(self.d["chat"].get(self.ev, [])))
        self.e_snd.delete(0, "end")
        self.e_snd.insert(0, self.d.get("chat_sounds", {}).get(self.ev, ""))
        self._chat_lock = False
        if self.hv_cache is None:
            self.hv_cache = B.hero_voice_lines()
        n = sum(1 for e in self.hv_cache.values() if self.ev in e)
        ex = next((e[self.ev][0] for e in self.hv_cache.values() if self.ev in e), "")
        self.l_hv.config(text="%d heroes have their own %s line%s" % (n, self.ev, (", e.g. " + ex) if ex else ""))

    def chat_store(self):
        if getattr(self, "_chat_lock", False):
            return
        lines = [x.strip() for x in self.t_chat.get("1.0", "end").splitlines() if x.strip()]
        self.d["chat"][self.ev] = lines
        snd = self.e_snd.get().strip()
        self.d.setdefault("chat_sounds", {})
        if snd:
            self.d["chat_sounds"][self.ev] = snd
        else:
            self.d["chat_sounds"].pop(self.ev, None)
        self.mark()

    def chat_hv(self):
        self.d["hero_voice"] = bool(self.v_hv.get())
        self.mark()

    # ------------------------------------------------------------------ globals
    def build_glob(self):
        f = self.tab_glob
        self.gv = {}
        box = ttk.Frame(f)
        box.pack(side="left", anchor="n")
        for i, (k, lo, hi, tip) in enumerate(B.GLOBALS):
            ttk.Label(box, text=k).grid(row=i, column=0, sticky="w", pady=2)
            v = tk.StringVar(value=str(self.d["globals"].get(k, "")))
            w = ttk.Spinbox(box, from_=lo, to=hi, textvariable=v, width=8, command=self.glob_store)
            w.grid(row=i, column=1, padx=6)
            w.bind("<KeyRelease>", lambda e: self.glob_store())
            ttk.Label(box, text=tip, style="Dim.TLabel").grid(row=i, column=2, sticky="w")
            self.gv[k] = v
        i = len(B.GLOBALS)
        ttk.Label(box, text="door_pay").grid(row=i, column=0, sticky="w")
        self.cb_pay = ttk.Combobox(box, values=["wallet", "host", "free"], state="readonly", width=8)
        self.cb_pay.set(self.d["globals"].get("door_pay", "wallet"))
        self.cb_pay.grid(row=i, column=1, padx=6)
        self.cb_pay.bind("<<ComboboxSelected>>", lambda e: self.glob_store())
        ttk.Label(box, text="Who pays a door a computer opens: its own wallet, the host's Essence, or nobody.",
                  style="Dim.TLabel").grid(row=i, column=2, sticky="w")
        self.l_cpu = ttk.Label(f, text="", justify="left", wraplength=420)
        self.l_cpu.pack(side="left", anchor="n", padx=20)
        self.cpu_text()

    def glob_store(self):
        for k, v in self.gv.items():
            try:
                self.d["globals"][k] = int(float(v.get()))
            except ValueError:
                pass
        self.d["globals"]["door_pay"] = self.cb_pay.get() or "wallet"
        self.mark()
        self.cpu_text()

    def cpu_text(self):
        g = self.d["globals"]
        try:
            per_s = g["max_tick"] * 1000.0 / g["tick_ms"]
            full = min(250, g["full_cap"])
            need = full * 1000.0 / g["near_ms"] + (250 - full) * 1000.0 / (g["near_ms"] * 2)
        except (KeyError, ZeroDivisionError, TypeError):
            return
        self.l_cpu.config(text=(
            "CPU with 250 computers\n\n"
            "Think budget: %.0f thinks a second (max_tick x 1000 / tick_ms).\n"
            "Wanted: about %.0f a second (%d full brains every %d ms + %d lite every %d ms or more).\n"
            "%s\n\n"
            "One think = 1 getaiarrayinradius + a short loop (+ a door list scan every 4th think when buying).\n"
            "zm_blackwing_computers.gsc already does ~2 radius queries per computer every 0.5 s (1000 a second with 250):\n"
            "the brain adds about %.0f%% on top at these numbers.\n\n"
            "Recommended: full_cap 24 (two squads of 4 per player with 3 players), max_tick 6, near 1000 ms, far 3000 ms.\n"
            "250 is the hard cap (owner 11-29: keep adding till the game crashes)." % (
                per_s, need, full, g["near_ms"], 250 - full, g["near_ms"] * 2,
                "OK: every computer gets its turn." if per_s >= need else
                "Budget is SMALLER than wanted: thinks queue up (they still all run, just slower).",
                100.0 * min(per_s, need) / 1000.0)))

    # ------------------------------------------------------------------ results
    def build_res(self):
        f = self.tab_res
        r = ttk.Frame(f)
        r.pack(fill="x")
        ttk.Button(r, text="Refresh", command=self.load_results).pack(side="left")
        self.v_auto = tk.IntVar(value=1)
        ttk.Checkbutton(r, text="auto (5 s)", variable=self.v_auto).pack(side="left", padx=8)
        self.l_res = ttk.Label(r, text="", style="Dim.TLabel")
        self.l_res.pack(side="left", padx=8)
        self.t_tot = tk.Text(f, bg=PANEL, fg=FG, height=7, font=("Consolas", 10), bd=0)
        self.t_tot.pack(fill="x", pady=6)
        self.tv_res = ttk.Treeview(f, columns=B.SLOT_COLS, show="headings")
        for c in B.SLOT_COLS:
            self.tv_res.heading(c, text=c)
            self.tv_res.column(c, width=100)
        self.tv_res.pack(fill="both", expand=True)
        self.load_results()
        self.root.after(5000, self.auto_results)

    def auto_results(self):
        if self.v_auto.get():
            self.load_results()
        self.root.after(5000, self.auto_results)

    def load_results(self):
        tot, rows, mt = B.read_results(self.d)
        self.t_tot.delete("1.0", "end")
        self.tv_res.delete(*self.tv_res.get_children())
        if tot is None:
            self.l_res.config(text="no results yet (" + B.RESULTS + ") - turn the test switch on and play a match")
            return
        self.l_res.config(text="file written %s" % time.strftime("%H:%M:%S", time.localtime(mt)))
        keys = list(tot)
        txt = ""
        for i in range(0, len(keys), 6):
            txt += "   ".join("%s %s" % (k, tot[k]) for k in keys[i:i + 6]) + "\n"
        self.t_tot.insert("1.0", txt)
        for r in rows:
            self.tv_res.insert("", "end", values=[r.get(c, "") for c in B.SLOT_COLS])

    # ------------------------------------------------------------------ log + jobs
    def build_log(self):
        self.log = tk.Text(self.tab_log, bg="#0d0f14", fg=FG, font=("Consolas", 10), wrap="word", bd=0)
        self.log.pack(fill="both", expand=True)
        for t, c in (("bad", BAD), ("warn", WARN), ("good", GOOD)):
            self.log.tag_configure(t, foreground=c)

    def say(self, t):
        self.q.put(t)

    def pump(self):
        try:
            while True:
                t = self.q.get_nowait()
                tag = "bad" if t.startswith(("ERROR", "FAIL", "NOT")) else "warn" if t.startswith("warn") else \
                      "good" if t.startswith(("OK", "written", "switch", "backup")) else ""
                self.log.insert("end", t + "\n", tag)
                self.log.see("end")
                self.status.config(text=t[:110])
        except queue.Empty:
            pass
        self.root.after(100, self.pump)

    def bg(self, work, done=None):
        if self.busy:
            return
        self.busy = True
        self.nb.select(self.tab_log)

        def run():
            try:
                res = work()
            except Exception as e:  # noqa: BLE001 - shown to the user
                self.say("ERROR " + repr(e))
                res = None
            self.root.after(0, lambda: self._done(done, res))
        threading.Thread(target=run, daemon=True).start()

    def _done(self, done, res):
        self.busy = False
        if done:
            done(res)
        self.paint_switch()

    def mark(self):
        self.dirty = True

    def collect(self):
        self.pull_profile()
        return self.d

    def save(self):
        # bot_brain_validate (merged 12-01): save() used to write brain.json with
        # NO validation -- invalid data only failed later at "Put it in the game". Now
        # error-level problems refuse the save (named in the log); warns are shown
        # but still save. Needs the patched bot_brain_core.problems() (same merge).
        d = copy.deepcopy(self.collect())
        probs = B.problems(d)
        errs = [t for lv, t in probs if lv == "error"]
        if errs:
            self.say("ERROR not saved: fix these first (%d):" % len(errs))
            for t in errs:
                self.say("ERROR " + t)
            return False
        for lv, t in probs:
            if lv == "warn":
                self.say("warn  " + t)
        B.save(d)
        self.dirty = False
        self.say("written " + B.DATA)
        return True

    def check(self):
        d = copy.deepcopy(self.collect())
        self.bg(lambda: B.run_checks(d, self.say, with_move=bool(self.v_move.get()))[0],
                lambda ok: self.say("OK    all checks passed" if ok else "ERROR checks failed (see above)"))

    def write_clicked(self):
        try:
            target = GT.key_of(self.target.get())
        except ValueError as exc:
            messagebox.showerror(APP, str(exc))
            return
        if self.target.get() != "BO7" and GT.is_other(self.target.get()):
            # Cross-game exporters are staging-only and consume this in-memory draft.
            if not self.save():
                return
            return GT.gui_export(self.root, "bot_brain_maker", target, log=self.say, app=APP)
        if target == "bo3":
            return self.write_bo3()
        if target == "bo2":
            # T6 exporter reads the canonical brain.json; validate and save first.
            if not self.save():
                return
            return GT.gui_export(self.root, "bot_brain_maker", target, log=self.say, app=APP)
        return self.write()

    def write_bo3(self):
        """Target BO3: tools\\bot_bo3_export.py -> D:\\zm_bo7_staging\\bo3_export\\bots (test-client computers or AI
        companions in T7 GSC, zone lines, README). Nothing in the BO7 mod or any BO3 map / mod is touched."""
        import json
        import tempfile
        d = copy.deepcopy(self.collect())
        tmp = os.path.join(tempfile.gettempdir(), "bw_botbrain_bo3_input.json")
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(d, fh)
        self.say("BO3 target: writing the Black Ops III bot pack ...")

        def done(rc, res):
            ok, msg = K3.done_text("bots", rc, res)
            self.say(msg)
            messagebox.showinfo(APP, msg) if ok else messagebox.showwarning(APP, msg)
        K3.run_export_async(self.root, "bot_bo3_export.py", ["--data", tmp], self.say, done)

    def write(self, then=None):
        d = copy.deepcopy(self.collect())

        def work():
            ok = B.write_to_mod(d, self.say)
            return ok

        def done(ok):
            if ok:
                self.dirty = False
            if then:
                then(ok)
        self.bg(work, done)

    def toggle_test(self):
        if B.read_cfg() is not None:
            B.switch_off(self.say)
            self.paint_switch()
            return

        def after(ok):
            if not ok:
                messagebox.showerror(APP, "Put it in the game failed - the test switch stays OFF. See the Log tab.")
                return
            if self.v_move.get():
                for good, t in B.compile_check(B.MOVE_GSC, B.MOVE_UNPROVEN):
                    self.say(("OK    " if good else "FAIL  ") + t)
            try:
                n = max(0, min(250, int(self.sp_spawn.get())))
            except ValueError:
                n = 0
            B.switch_on(bool(self.v_looks.get()), bool(self.v_move.get()), True, self.say, spawn=n)
            self.paint_switch()
            messagebox.showinfo(APP, "Test switch ON. The next BO7 Zombies match runs the bot brain.\n"
                                     "Add computers with +1 Computer (BOTS tab). In the console: bw_botbrain 0 turns it off.\n"
                                     "Results appear in the Results tab while you play.")
        self.write(after)

    def paint_switch(self):
        v = B.read_cfg()
        if v is None:
            self.b_test.config(text="Test in BO7: OFF", style="New.TButton")
        else:
            extra = (" +looks" if v.get("looks") == "1" else "") + (" +move" if v.get("move") == "1" else "") +                     ((" +spawn " + v.get("spawn")) if v.get("spawn") not in (None, "", "0") else "")
            self.b_test.config(text="Test in BO7: ON%s (click = off)" % extra, style="Red.TButton")

    def close(self):
        if self.dirty and messagebox.askyesno(APP, "Save the changes to data\\bots\\brain.json?"):
            self.save()
        self.root.destroy()


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
