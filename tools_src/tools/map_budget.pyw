r"""Blackwing Map Budget - double-click window for tools\map_budget.py (12-01). No console.

One card per map with bars (scripts bytes, script slots, entities, look-alike, sounds, BO3 HUD materials), a
red / yellow / green chip and a plain-English 'You can still add' line. Click a card, then use the What if box on the
right: tick extra staged mods / bundle packs, untick installed mods to park them, press Check (gsc_pool_check
--candidate / --park). Read only: nothing under kronos\mods is changed.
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
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tkinter as tk  # noqa: E402
from tkinter import ttk  # noqa: E402

import map_budget as MB  # noqa: E402

COL = {"green": "#2e9e55", "yellow": "#d9a520", "red": "#d0453a", "grey": "#888888"}
BG, CARD, SEL = "#f3f4f7", "#ffffff", "#dde8ff"


def frac_level(v, cap, warn=0.9):
    if cap <= 0:
        return "grey"
    f = v / float(cap)
    return "red" if f > 1.0 else ("yellow" if f > warn else "green")


class App:
    def __init__(self, root):
        self.root = root
        root.title("Blackwing Map Budget")
        root.geometry("1280x820")
        root.configure(bg=BG)
        try:
            root.iconbitmap(os.path.join(os.path.dirname(os.path.abspath(__file__)), "map_budget.ico"))
        except tk.TclError:
            pass
        self.rows, self.sel, self.cards = [], None, {}
        top = tk.Frame(root, bg=BG)
        top.pack(fill="x", padx=10, pady=(8, 4))
        tk.Label(top, text="What each map already uses, and how much can still be added", bg=BG,
                 font=("Segoe UI", 13, "bold")).pack(side="left")
        self.status = tk.StringVar(value="Measuring...")
        tk.Button(top, text="Refresh", command=self.refresh).pack(side="right")
        self.compile_var = tk.BooleanVar(value=False)
        tk.Checkbutton(top, text="Measure unknown script sizes (acts, slow)", variable=self.compile_var,
                       bg=BG).pack(side="right", padx=8)
        self.inst_var = tk.BooleanVar(value=False)
        tk.Checkbutton(top, text="As installed (don't park other map packs)", variable=self.inst_var,
                       bg=BG).pack(side="right", padx=8)
        tk.Label(root, textvariable=self.status, bg=BG, anchor="w", justify="left", wraplength=1240,
                 font=("Segoe UI", 9)).pack(fill="x", padx=10)

        body = tk.PanedWindow(root, orient="horizontal", bg=BG, sashwidth=6)
        body.pack(fill="both", expand=True, padx=10, pady=6)
        left = tk.Frame(body, bg=BG)
        self.canvas = tk.Canvas(left, bg=BG, highlightthickness=0)
        sb = ttk.Scrollbar(left, orient="vertical", command=self.canvas.yview)
        self.inner = tk.Frame(self.canvas, bg=BG)
        self.inner.bind("<Configure>", lambda _e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=sb.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.canvas.bind_all("<MouseWheel>", lambda e: self.canvas.yview_scroll(int(-e.delta / 120), "units"))
        body.add(left, minsize=760)

        right = tk.LabelFrame(body, text="What if  (selected map)", bg=BG, font=("Segoe UI", 10, "bold"))
        body.add(right, minsize=380)
        self.wi_title = tk.StringVar(value="Click a map card first.")
        tk.Label(right, textvariable=self.wi_title, bg=BG, anchor="w", font=("Segoe UI", 10, "bold")).pack(fill="x", padx=6)
        tk.Label(right, text="Ticked = loaded. Untick an installed mod to park it; tick a staged mod or another "
                             "map pack to add it.", bg=BG, wraplength=360, justify="left").pack(fill="x", padx=6)
        lf = tk.Frame(right, bg=BG)
        lf.pack(fill="both", expand=True, padx=6, pady=4)
        self.wcanvas = tk.Canvas(lf, bg=CARD, highlightthickness=0)
        wsb = ttk.Scrollbar(lf, orient="vertical", command=self.wcanvas.yview)
        self.wbox = tk.Frame(self.wcanvas, bg=CARD)
        self.wbox.bind("<Configure>", lambda _e: self.wcanvas.configure(scrollregion=self.wcanvas.bbox("all")))
        self.wcanvas.create_window((0, 0), window=self.wbox, anchor="nw")
        self.wcanvas.configure(yscrollcommand=wsb.set)
        self.wcanvas.pack(side="left", fill="both", expand=True)
        wsb.pack(side="right", fill="y")
        tk.Button(right, text="Check (would it still fit?)", command=self.what_if).pack(fill="x", padx=6)
        self.wi_out = tk.Text(right, height=12, wrap="word", font=("Consolas", 9))
        self.wi_out.pack(fill="both", padx=6, pady=6)
        self.vars = {}
        self.extras = None
        self.q = queue.Queue()       # worker threads hand results to the Tk thread here
        self.poll()
        self.refresh()

    def poll(self):
        try:
            while True:
                self.q.get_nowait()()
        except queue.Empty:
            pass
        self.root.after(100, self.poll)

    # ------------------------------------------------------------------ data
    def opts(self):
        return {"compile": self.compile_var.get(), "as_installed": self.inst_var.get()}

    def refresh(self):
        self.status.set("Measuring every map (scripts, entities, sounds, BO3)...")
        o = self.opts()

        def work():
            try:
                rows = MB.budget_all(o)
                ex = MB.extras(o)
                self.q.put(lambda: self.show(rows, ex))
            except Exception as e:  # noqa: BLE001
                msg = "Failed: %s" % e
                self.q.put(lambda: self.status.set(msg))
        threading.Thread(target=work, daemon=True).start()

    def show(self, rows, ex):
        self.rows, self.extras = rows, ex
        for w in self.inner.winfo_children():
            w.destroy()
        self.cards = {}
        for r in rows:
            self.card(r)
        snd = rows[0]["sounds"] if rows else {}
        n = {lv: sum(1 for r in rows if r["level"] == lv) for lv in ("green", "yellow", "red")}
        self.status.set("%d maps: %d green, %d yellow, %d red. Scripts = always-loaded mods + this map's pack (one map "
                        "pack at a time). Entities = busiest spot vs the 740 work cap. Sounds are one budget for the whole "
                        "game: %s." % (len(rows), n["green"], n["yellow"], n["red"], snd.get("verdict", "?")))
        if self.sel:
            self.select(self.sel)

    # ------------------------------------------------------------------ cards
    def bar(self, parent, label, used, cap, text, level=None):
        f = tk.Frame(parent, bg=CARD)
        f.pack(fill="x", padx=8, pady=1)
        tk.Label(f, text=label, width=13, anchor="w", bg=CARD, font=("Segoe UI", 9)).pack(side="left")
        c = tk.Canvas(f, width=300, height=14, bg="#e6e6e6", highlightthickness=0)
        c.pack(side="left", padx=4)
        lv = level or frac_level(used, cap)
        w = 0 if cap <= 0 else int(300 * min(1.0, max(0.0, used / float(cap))))
        c.create_rectangle(0, 0, w, 14, fill=COL[lv], width=0)
        tk.Label(f, text=text, anchor="w", bg=CARD, font=("Segoe UI", 9)).pack(side="left", fill="x")

    def card(self, r):
        s, e = r["scripts"], r["entities"]
        fr = tk.Frame(self.inner, bg=CARD, bd=1, relief="solid")
        fr.pack(fill="x", padx=4, pady=4)
        self.cards[r["id"]] = fr
        head = tk.Frame(fr, bg=CARD)
        head.pack(fill="x", padx=6, pady=(4, 2))
        tk.Label(head, text="  ", bg=COL[r["level"]]).pack(side="left", padx=(0, 6))
        tk.Label(head, text=r["title"], bg=CARD, font=("Segoe UI", 11, "bold")).pack(side="left")
        tk.Label(head, text="  on %s" % MB.HOST_TITLES.get(e.get("host"), e.get("host") or "-"), bg=CARD,
                 fg="#555").pack(side="left")
        tk.Label(head, text=r["level"].upper(), bg=CARD, fg=COL[r["level"]], font=("Segoe UI", 10, "bold")).pack(side="right")
        lv = "red" if s.get("refused") else frac_level(s["used"], MB.POOL, 1 - MB.GP.HEADROOM_WARN / float(MB.POOL))
        self.bar(fr, "Scripts (GSC)", s["used"], MB.POOL, "%s of 4,096 KB  (map pack %s, always-loaded %s), free %s" % (
            MB._kb(s["used"]), MB._kb(s.get("map_bytes", 0)), MB._kb(s.get("always_bytes", 0)), MB._kb(s["free"])), lv)
        self.bar(fr, "Script slots", s["slots"], MB.SLOT_CAP, "%d of %d" % (s["slots"], MB.SLOT_CAP),
                 "red" if s.get("refused") else frac_level(s["slots"], MB.SLOT_CAP, 0.95))
        typ = (", typical spot %d" % e["typical"]) if e.get("typical") is not None else ""
        live = (", live %d (%s)" % (e["live"], e["live_from"])) if e.get("live") else ""
        self.bar(fr, "Entities", e["used"], MB.WORK_CAP, "%d of 740 at the busiest spot (host %d + ours %d%s%s)" % (
            e["used"], e.get("base", 0), e.get("ours", 0), typ, live),
                 frac_level(e["used"], MB.WORK_CAP, (MB.WORK_CAP - MB.ZOMBIE_MARGIN) / float(MB.WORK_CAP)))
        la = r.get("lookalike")
        if la and la.get("cap"):
            self.bar(fr, "Look-alike", la["used"], la["cap"], "%s of cap %s pieces live%s" % (
                la["used"], la["cap"], " (measured)" if la["measured"] else " (plan %s pieces)" % la.get("plan_pieces")))
        snd = r.get("sounds") or {}
        if snd.get("limit"):
            self.bar(fr, "Sounds (all)", snd["used"], snd["limit"], "%s - %.2f s mono headroom (whole game, all maps)" % (
                snd["verdict"], snd["headroom_s"]), "yellow" if snd["verdict"] == "SAFE" and snd["headroom_s"] < 2
                else ("green" if snd["verdict"] == "SAFE" else "red"))
        b = r.get("bo3")
        if b:
            self.bar(fr, "BO3 HUD mats", b["materials"], MB.BO3_MATERIAL_CAP, "%d of 512 (keep under ~451)" % b["materials"],
                     "red" if b["materials"] > 512 else ("yellow" if b["materials"] > 451 else "green"))
        tk.Label(fr, text=r["can_add"], bg=CARD, fg=COL[r["level"]] if r["level"] != "green" else "#1d6b3a",
                 anchor="w", justify="left", wraplength=740, font=("Segoe UI", 9, "bold")).pack(fill="x", padx=8, pady=(2, 6))
        for w in [fr] + list(fr.winfo_children()):
            w.bind("<Button-1>", lambda _e, i=r["id"]: self.select(i))
        for sub in fr.winfo_children():
            for w in sub.winfo_children():
                w.bind("<Button-1>", lambda _e, i=r["id"]: self.select(i))

    # ------------------------------------------------------------------ what if
    def select(self, map_id):
        self.sel = map_id
        for i, fr in self.cards.items():
            fr.configure(bg=SEL if i == map_id else CARD)
        r = next((x for x in self.rows if x["id"] == map_id), None)
        if not r or not self.extras:
            return
        self.wi_title.set(r["title"])
        for w in self.wbox.winfo_children():
            w.destroy()
        self.vars = {}
        parked = set(r["scripts"].get("parked") or [])
        own = set(next(m for m in MB.MAPS if m["id"] == map_id).get("mods") or [])
        tk.Label(self.wbox, text="Installed mods (kronos\\mods)", bg=CARD, font=("Segoe UI", 9, "bold")).pack(anchor="w")
        for n, on in self.extras["installed"]:
            v = tk.BooleanVar(value=on and n not in parked)
            self.vars[("inst", n)] = v
            tk.Checkbutton(self.wbox, text=n + ("" if on else " (off in mods.json)"), variable=v, bg=CARD).pack(anchor="w")
        tk.Label(self.wbox, text="Other map packs (bundle)", bg=CARD, font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(6, 0))
        for k in self.extras["packs"]:
            if k == r.get("pack"):
                continue
            v = tk.BooleanVar(value=False)
            self.vars[("pack", k)] = v
            tk.Checkbutton(self.wbox, text=k, variable=v, bg=CARD).pack(anchor="w")
        tk.Label(self.wbox, text="Staged mods (staging\\mods)", bg=CARD, font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(6, 0))
        inst = set(n for n, _on in self.extras["installed"])
        for p in self.extras["staged"]:
            n = os.path.basename(p)
            if n in inst and n not in own:
                continue
            v = tk.BooleanVar(value=False)
            self.vars[("stage", p)] = v
            tk.Checkbutton(self.wbox, text=n, variable=v, bg=CARD).pack(anchor="w")
        self.wi_out.delete("1.0", "end")
        self.wi_out.insert("end", MB.format_row(r))

    def what_if(self):
        if not self.sel:
            return
        park = [k[1] for k, v in self.vars.items() if k[0] == "inst" and not v.get()]
        add = [k[1] for k, v in self.vars.items() if k[0] == "stage" and v.get()]
        packs = [k[1] for k, v in self.vars.items() if k[0] == "pack" and v.get()]
        o = dict(self.opts(), as_installed=True)    # the boxes say exactly what loads
        self.wi_out.delete("1.0", "end")
        self.wi_out.insert("end", "Checking...")
        sel = self.sel

        def work():
            try:
                r = MB.budget_map(sel, o, add=add, park=park, add_packs=packs)
                s = r["scripts"]
                verdict = ("STILL FITS" if not s.get("refused") else "DOES NOT FIT: %d script(s) would not load"
                           % len(s["refused"]))
                txt = verdict + "\n\n" + MB.format_row(r)
            except Exception as e:  # noqa: BLE001
                txt = "Failed: %s" % e
            self.q.put(lambda: (self.wi_out.delete("1.0", "end"), self.wi_out.insert("end", txt)))
        threading.Thread(target=work, daemon=True).start()


if __name__ == "__main__":
    root = tk.Tk()
    App(root)
    root.mainloop()
