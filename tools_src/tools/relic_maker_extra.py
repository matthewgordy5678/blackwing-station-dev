r"""relic_maker_extra.py - the Relic Maker's newer windows (12-02):
  TrialEditor   PORTAL TRIALS: the 66 relics of BO7's own maps and the trial that finds each one (data\relics\hunt.json)
  RewardEditor  TIER REWARDS: what every 3 relic points give, tier 4 and up (data\relics\rewards.json)
  PageView      RELIC PAGE: the real page Lua drawn without BO7, you can click it
  status()      does this relic do something in BO7? (the "Works?" column)
    py -3.12 tools\relic_maker_extra.py page      only the relic page window
"""
import contextlib
import io
import json
import os
import re
import sys
import threading
import tkinter as tk
from tkinter import messagebox, ttk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import relic_hunt_core as RH  # noqa: E402
import relic_maker_core as C  # noqa: E402
import relic_rewards_core as RW  # noqa: E402

BG, PANEL, FG, DIM, ACCENT, GOOD, WARN, BAD = "#1b1f27", "#242a35", "#e8edf5", "#9aa5b8", "#38bdf8", "#4ade80", "#fbbf24", "#f87171"
APP = "Blackwing Relic Maker"
CLASS_RGB = {class_num: RH.difficulty_color(class_num) for class_num in RH.CLASSES}
TRIAL_LABEL = {k: v[:1].upper() + v[1:] for k, v in RH.RULES.items()}
TWIST_LABEL = {k: v[:1].upper() + v[1:] if k else "(no second rule)" for k, v in RH.TWISTS.items()}
STEP_LABEL = {"": "(no step)", "find": "Find things (hold USE)", "shoot": "Shoot things", "race": "Touch things in 45 s", "souls": "Kills at a place",
              "stand": "Stand at a place (seconds)", "pay": "Pay essence", "cull": "Kill zombies", "heads": "Headshot kills",
              "melee": "Melee kills", "close": "Kills up close", "low": "Kills crouched or prone", "hip": "Kills without aiming"}
BACKGROUND = r"D:\zm_bo7_work\relic_page_bg.png"     # the owner's own screenshot, never shipped
PERK_RELICS = ("bantha", "dagobah", "hoth", "bolt", "malachor", "ysalamiri")   # run by zm_blackwing_perks / aug_nosprint


# ------------------------------------------------------------------------------------------------ does it work?
_works = None


def holocron_works():
    """ids of the Blackwing relics whose effect really runs (the menu's own list + the six in the perks script)"""
    global _works
    if _works is None:
        try:
            m = re.search(r"local RELIC_WORKS = \{(.*?)\}", C.read(C.LUA_MENU), re.S)
            _works = set(re.findall(r"(\w+) = true", m.group(1))) | set(PERK_RELICS)
        except (OSError, AttributeError):
            _works = set(PERK_RELICS)
    return _works


def status(r):
    """-> (short text, long text, tag yes / no / wait). 'Yes' = the code for it is in the mod, not that it was played"""
    if not r.get("enabled", True):
        return "Off", "Not in the game: the box 'In the game' is not ticked.", "no"
    if r.get("owner") == "holocrons":
        if r.get("id") in holocron_works():
            return "Yes", "Yes: the script for this relic is in the mod.", "yes"
        return "Not yet", "Not yet: nothing in BO7 runs this effect. The relic page shows it as a ?.", "no"
    if r.get("owner") == "modes":
        return "Yes", "Yes: the F7 modes script runs it.", "yes"
    if not C.EFFECTS.get((r.get("effect") or {}).get("type"), {}).get("gsc"):
        return "Not yet", "Not yet: this effect has no script in BO7 (preview only). Pick another effect.", "no"
    if r.get("source") == "hunt":
        return "Yes", "Yes: found in a Relic Trial on its map, then equipped on the relic page.", "yes"
    if r.get("map", "").lower().startswith(("blackwing", "mustafar", "any")):
        return "Yes", "Yes: the script is in the mod.", "yes"
    return "Needs map", "The effect has a script, but this map is not in BO7 yet. The relic page shows it as a ?.", "wait"


# ------------------------------------------------------------------------------------------------ text for an effect
def effect_text(k, v):
    if C.EFFECTS.get(k, {}).get("text"):
        return C.card_text(k, v)
    n = float(v or 0)
    pct = int(round(abs(1 - n) * 100))
    return {"zombie_damage_mult": "Zombies take %d%% %s damage" % (pct, "less" if n < 1 else "more"),
            "headshot_only": "Bullets only hurt zombies on the head", "melee_no_damage": "Your knife does no damage",
            "explosive_damage_mult": "Fire and explosions do %d%% %s damage" % (pct, "less" if n < 1 else "more"),
            "points_mult": "%d%% %s points" % (pct, "fewer" if n < 1 else "more"),
            "start_no_points": "The match starts with no points", "bonus_start_points": "Start with %d extra points" % n,
            "max_health_cap": "%d max health" % n,
            "player_damage_mult": "Zombie hits do %d%% %s damage" % (pct, "less" if n < 1 else "more"),
            "zombies_sprint": "Every zombie sprints", "no_powerups": "No power-ups drop from kills", "no_jump": "No jumping",
            "no_mystery_box": "No Mystery Box", "extra_ammo_per_shot": "Every shot uses %d more bullet%s" % (n, "" if n == 1 else "s"),
            "round_points_tax": "Everyone pays %d%% of their points each round" % n,
            "max_ammo_each_round": "Max Ammo at every round start", "free_perk_at_start": "One free random perk at the start",
            "still_health_drain": "Stand still over 2 seconds and you lose health until you move"}.get(k, "")


def number(text, whole=False):
    v = float(str(text).strip().replace(",", "."))
    if v != v or abs(v) > 1e9:
        raise ValueError
    return int(round(v)) if whole or v == int(v) else v


# ------------------------------------------------------------------------------------------------ write + install + check
def install_all(build, say):
    """build(write=True) of a core, then the script bundles and the release checks -> True when everything passed"""
    if RH.bo7_running():
        say("STOP  BO7 is running. Close it and press the button again. Nothing was changed.")
        return False
    if not build(True, say):
        say("FAIL  nothing was installed")
        return False

    def quiet(fn):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            try:
                rc = fn()
            except SystemExit as ex:
                rc = ex.code
        return rc, [x for x in buf.getvalue().splitlines() if x.strip()]
    import gsc_bundle
    r, lines = quiet(gsc_bundle.install)
    ok = bool(r and r.get("ok"))
    say(("PASS  " if ok else "FAIL  ") + (lines[-1].strip() if lines else "script bundles"))
    if not ok:
        for x in lines[-6:]:
            say("      " + x)
        return False
    import release_check
    rc, lines = quiet(release_check.main)
    clean = any("clean" in x for x in lines[:2])
    say("PASS  release check: clean" if clean else "note  release check: " + "; ".join(lines[:4]))
    say("DONE  it is in the mod. Start BO7 to play it.")
    return True


class Window:
    """shared look: title, a line of help, a log at the bottom, jobs in a thread"""

    def __init__(self, master, title, help_text, size, log=7):
        self.win = tk.Toplevel(master)
        self.win.title(APP + " - " + title)
        self.win.configure(bg=BG)
        self.win.geometry(size)
        tk.Label(self.win, text=title.upper(), bg=BG, fg=ACCENT, font=("Segoe UI", 14, "bold")).pack(anchor="w", padx=10, pady=(8, 0))
        tk.Label(self.win, text=help_text, bg=BG, fg=DIM, justify="left", anchor="w", wraplength=1080).pack(fill="x", padx=10)
        self.body = tk.Frame(self.win, bg=BG)
        if log:
            self.log = tk.Text(self.win, height=log, bg="#11151c", fg=FG, font=("Consolas", 9), wrap="word")
            self.log.pack(side="bottom", fill="x", padx=10, pady=(0, 10))
            for t, c in (("PASS", GOOD), ("DONE", GOOD), ("FAIL", BAD), ("STOP", BAD), ("note", WARN)):
                self.log.tag_configure(t, foreground=c)
        self.body.pack(fill="both", expand=True, padx=10, pady=6)
        self.lines, self.busy = [], False
        self.dirty = False
        self.win.protocol("WM_DELETE_WINDOW", self.close)

    def say(self, text):
        self.lines.append(str(text))

    def show(self, text):
        tag = str(text)[:4]
        self.log.insert("end", str(text) + "\n", (tag,) if tag in ("PASS", "DONE", "FAIL", "STOP", "note") else ())
        self.log.see("end")

    def job(self, fn):
        if self.busy:
            return
        self.busy = True

        def work():
            try:
                fn()
            except Exception as ex:  # noqa: BLE001  shown to the owner, the window must live on
                self.say("FAIL  %s: %s" % (type(ex).__name__, ex))
            self.busy = False
        threading.Thread(target=work, daemon=True).start()
        self.pump()

    def pump(self):
        if not self.win.winfo_exists():
            return
        busy = self.busy
        while self.lines:
            self.show(self.lines.pop(0))
        if busy or self.lines:
            self.win.after(100, self.pump)

    def buttons(self, parent, items):
        bar = tk.Frame(parent, bg=BG)
        bar.pack(fill="x", pady=4)
        for txt, cmd, accent in items:
            ttk.Button(bar, text=txt, command=cmd, style="Accent.TButton" if accent else "TButton").pack(side="left", padx=2)

    def form(self, parent):
        f = tk.Frame(parent, bg=BG)
        f.columnconfigure(1, weight=1)
        f.rows = 0
        return f

    @staticmethod
    def row(f, label, widget):
        tk.Label(f, text=label, bg=BG, fg=DIM, anchor="e", width=15).grid(row=f.rows, column=0, sticky="e", pady=3)
        widget.grid(row=f.rows, column=1, sticky="we", pady=3, padx=4)
        f.rows += 1

    @staticmethod
    def entry(f, var):
        return tk.Entry(f, textvariable=var, bg=PANEL, fg=FG, insertbackground=FG)

    def save(self):
        return True

    def close(self):
        if self.busy:
            messagebox.showinfo(APP, "Still working. Wait a moment.", parent=self.win)
            return
        if self.dirty:
            a = messagebox.askyesnocancel(APP, "Save your changes first?", parent=self.win)
            if a is None or (a and not self.save()):
                return
        self.win.destroy()


# ------------------------------------------------------------------------------------------------ portal trials
class TrialEditor(Window):
    def __init__(self, master, select=None, on_saved=None):
        Window.__init__(self, master, "Portal trials", (
            "The relics of BO7's own maps. Each one is locked (a ? on the relic page) until its portal trial is done. The squad first does the "
            "2 to 4 steps of the relic, then a portal opens and moves it to the trial. Like BO7: Grim from round %d, Sinister %d, Wicked %d, Doomed %d, "
            "and only when the easier ones of the map are found. Every relic needs its own pair of rules. The Eternal relic comes by itself when the other 10 of the map are found."
            ) % tuple(RH.ROUNDS[c] for c in (1, 2, 3, 4)), "1180x900")
        self.on_saved = on_saved
        self.H = RH.load()
        self.cur = None
        left = tk.Frame(self.body, bg=BG)
        left.pack(side="left", fill="both", expand=True)
        legend = tk.Frame(left, bg=BG)
        legend.pack(fill="x", pady=(0, 4))
        tk.Label(legend, text="Trial difficulty:", bg=BG, fg=DIM).pack(side="left", padx=(0, 6))
        for label, band in (("Easy (green portal)", "easy"), ("Medium (orange portal)", "medium"), ("Hard (red portal)", "hard")):
            tk.Label(legend, text=label, bg=BG, fg=RH.DIFFICULTY_COLORS[band],
                     font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 10))
        self.tree = ttk.Treeview(left, columns=("cls", "fx", "trial"), show="tree headings", selectmode="browse")
        for c, w, t in (("#0", 210, "Map / relic"), ("cls", 120, "Class, portal"), ("fx", 190, "When equipped"), ("trial", 190, "Trial")):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor="w")
        sb = ttk.Scrollbar(left, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="left", fill="y")
        for k, c in CLASS_RGB.items():
            self.tree.tag_configure("c%d" % k, foreground=c)
        self.tree.bind("<<TreeviewSelect>>", self.pick)
        right = tk.Frame(self.body, bg=BG, width=430)
        right.pack(side="left", fill="y", padx=(12, 0))
        f = self.form(right)
        f.pack(fill="x")
        self.v = {k: tk.StringVar() for k in ("name", "effect", "value", "text", "trial", "twist", "need", "art")}
        self.head = tk.Label(f, bg=BG, fg=FG, anchor="w", font=("Segoe UI", 11, "bold"), width=34)
        self.row(f, "", self.head)
        self.row(f, "Name", self.entry(f, self.v["name"]))
        self.fx = {"%s  -  %s" % (k, e["label"]): k for k, e in C.EFFECTS.items() if e.get("gsc")}
        cb = ttk.Combobox(f, textvariable=self.v["effect"], values=list(self.fx), state="readonly", width=40)
        cb.bind("<<ComboboxSelected>>", lambda _e: self.effect_changed())
        self.row(f, "When equipped", cb)
        self.row(f, "How much", self.entry(f, self.v["value"]))
        self.fxhelp = tk.Label(f, bg=BG, fg=DIM, anchor="w", justify="left", wraplength=300)
        self.row(f, "", self.fxhelp)
        self.row(f, "Text on the card", self.entry(f, self.v["text"]))
        self.row(f, "", ttk.Button(f, text="Write the text for me", command=self.auto))
        self.steps = []
        for i in range(4):
            g = tk.Frame(f, bg=BG)
            k, n, t = tk.StringVar(), tk.StringVar(), tk.StringVar()
            cb = ttk.Combobox(g, textvariable=k, values=list(STEP_LABEL.values()), state="readonly", width=24)
            cb.pack(side="left")
            ne = self.entry(g, n)
            ne.configure(width=6)
            ne.pack(side="left", padx=3)
            te = self.entry(g, t)
            te.configure(width=20)
            te.pack(side="left", fill="x", expand=True)
            self.steps.append((k, n, t, cb, ne, te))
            self.row(f, "Step %d" % (i + 1), g)
        tk.Label(f, text="step, how many, thing or place", bg=BG, fg=DIM, anchor="w").grid(row=f.rows, column=1, sticky="w", padx=4)
        f.rows += 1
        self.trial_cb = ttk.Combobox(f, textvariable=self.v["trial"], values=list(TRIAL_LABEL.values()), state="readonly")
        self.row(f, "Then the trial", self.trial_cb)
        self.twist_cb = ttk.Combobox(f, textvariable=self.v["twist"], values=list(TWIST_LABEL.values()), state="readonly")
        self.row(f, "Second rule", self.twist_cb)
        self.need_e = self.entry(f, self.v["need"])
        self.row(f, "Kills each wave", self.need_e)
        pics = sorted(C.image_names())
        arts = [n for n in pics if n.startswith("bw_rel_")] + [n[8:] for n in pics if n.startswith("bw_holo_")] + [n for n in pics if n.startswith("bw_tier_")]
        art = ttk.Combobox(f, textvariable=self.v["art"], values=arts, state="readonly")
        art.bind("<<ComboboxSelected>>", lambda _e: self.show_art())
        self.row(f, "Picture", art)
        self.pic = tk.Label(f, bg=PANEL)
        self.row(f, "", self.pic)
        self.buttons(right, (("Use these changes", self.apply, False), ("Save", self.save, False)))
        self.buttons(right, (("Check", lambda: self.run(False), False), ("Save and put in the game", lambda: self.run(True), True)))
        self.buttons(right, (("Make every relic a ? again...", self.reset, False),))
        self.fill()
        if select and self.tree.exists(select):
            self.tree.selection_set(select)
            self.tree.see(select)

    def relic(self, rid):
        return next(((m, r) for m, r in RH.rows(self.H) if r["id"] == rid), (None, None))

    def values(self, r):
        t = "the other 10 of the map" if r["class"] == 5 else RH.trial_text(r)
        cls = RH.CLASSES[r["class"]].title()
        return cls if r["class"] == 5 else "%s, %s" % (cls, RH.COLOURS[r["class"]]), r["description"], t

    def fill(self):
        for m in self.H["maps"]:
            self.tree.insert("", "end", iid=m["id"], text=m["name"], open=m is self.H["maps"][0])
            for r in m["relics"]:
                self.tree.insert(m["id"], "end", iid=r["id"], text=r["name"], values=self.values(r), tags=("c%d" % r["class"],))

    def pick(self, _e=None):
        s = self.tree.selection()
        m, r = self.relic(s[0]) if s else (None, None)
        if r is None or r["id"] == self.cur:
            return
        if self.cur and not self.apply(quiet=True):
            self.tree.selection_set(self.cur)
            return
        self.cur = r["id"]
        self.head.configure(text="%s  -  %s" % (RH.CLASSES[r["class"]], m["name"].title()), fg=CLASS_RGB[r["class"]])
        self.v["name"].set(r["name"])
        self.v["effect"].set(next((k for k, e in self.fx.items() if e == r["effect"]), ""))
        self.v["value"].set("%g" % r["value"])
        self.v["text"].set(r["description"])
        eternal = r["class"] == 5
        self.v["trial"].set("" if eternal else TRIAL_LABEL[r["trial"]])
        self.v["need"].set("" if eternal else str(r["need"]))
        self.v["twist"].set("" if eternal else TWIST_LABEL[r.get("twist", "")])
        self.trial_cb.configure(state="disabled" if eternal else "readonly")
        self.twist_cb.configure(state="disabled" if eternal else "readonly")
        for i, (k, n, t, cb, ne, te) in enumerate(self.steps):
            st = (r.get("steps") or [])[i:i + 1]
            kind, num, thing = st[0] if st else ("", "", "")
            k.set(STEP_LABEL.get(kind, ""))
            n.set(str(num))
            t.set(thing)
            cb.configure(state="disabled" if eternal else "readonly")
            ne.configure(state="disabled" if eternal else "normal")
            te.configure(state="disabled" if eternal else "normal")
        self.need_e.configure(state="disabled" if eternal else "normal")
        self.v["art"].set(r["art"])
        self.help()
        self.show_art()

    def help(self):
        e = C.EFFECTS.get(self.fx.get(self.v["effect"].get()), {})
        rng = {"flag": "On or off: leave 1.", "mult": "A number like 0.8 (less) or 1.5 (more).", "pct": "A percent, 1 to 90.",
               "int": "A whole number, %s to %s." % (e.get("lo"), e.get("hi"))}.get(e.get("value"), "")
        self.fxhelp.configure(text=(rng + " " + (e.get("help") or "")).strip())

    def effect_changed(self):
        e = C.EFFECTS.get(self.fx.get(self.v["effect"].get()), {})
        self.v["value"].set(str(e["default"]) if "default" in e else {"flag": "1", "mult": "0.8", "pct": "10"}.get(e.get("value"), str(e.get("lo", 1))))
        self.help()
        self.auto()

    def auto(self):
        try:
            self.v["text"].set(effect_text(self.fx.get(self.v["effect"].get()), number(self.v["value"].get())))
        except ValueError:
            self.show("FAIL  'How much' must be a number")

    def show_art(self):
        a = self.v["art"].get()
        n = (a if a.startswith("bw_") else "bw_holo_" + a) + ".png"
        p = next((q for q in (os.path.join(RH.ART, n), os.path.join(C.IMAGES, n)) if os.path.isfile(q)), "")
        try:
            img = tk.PhotoImage(master=self.win, file=p)
            k = max(1, img.width() // 90)
            self.img = img.subsample(k, k)
            self.pic.configure(image=self.img)
        except tk.TclError:
            self.pic.configure(image="")

    def read_steps(self):
        """the step rows -> [[kind, number, thing]]; empty rows are skipped, ValueError when a number is wrong"""
        kinds, out = {v: k for k, v in STEP_LABEL.items()}, []
        for k, n, t, *_ in self.steps:
            kind = kinds.get(k.get(), "")
            if kind:
                out.append([kind, int(number(n.get(), True)), "" if kind in RH.STEP_KILLS else t.get().strip()])
        return out

    def apply(self, quiet=False):
        m, r = self.relic(self.cur)
        if r is None:
            return True
        k = self.fx.get(self.v["effect"].get())
        spec = C.EFFECTS.get(k, {})
        try:
            v = 1 if spec.get("value") == "flag" else number(self.v["value"].get(), spec.get("value") in ("int", "pct"))
            need = 0 if r["class"] == 5 else number(self.v["need"].get(), True)
            steps = self.read_steps()
        except ValueError:
            self.show("FAIL  'How much', 'Kills each wave' and the step numbers must be numbers")
            return False
        lo, hi = {"mult": (0.05, 5), "pct": (1, 90), "flag": (1, 1)}.get(spec.get("value"), (spec.get("lo", 1), spec.get("hi", 1)))
        if not lo <= v <= hi:
            self.show("FAIL  'How much' must be %g to %g for this effect" % (lo, hi))
            return False
        new = dict(r, name=self.v["name"].get().strip(), effect=k, value=v, description=self.v["text"].get().strip(), need=need,
                   art=self.v["art"].get())
        if r["class"] < 5:
            new["steps"] = steps
            new["trial"] = next((a for a, b in TRIAL_LABEL.items() if b == self.v["trial"].get()), r["trial"])
            new["twist"] = next((a for a, b in TWIST_LABEL.items() if b == self.v["twist"].get()), r.get("twist", ""))
        if not new["name"] or not new["description"] or len(new["name"]) > 28 or len(new["description"]) > 90:
            self.show("FAIL  the name (28 letters at most) and the text (90 at most) must be filled in")
            return False
        if new == r:
            return True
        old = dict(r)
        r.clear()
        r.update(new)
        errs = RH.validate(self.H)
        if errs:
            r.clear()
            r.update(old)
            self.show("FAIL  not changed: " + "; ".join(errs[:3]))
            return False
        self.dirty = True
        self.tree.item(r["id"], text=r["name"], values=self.values(r))
        if not quiet:
            self.show("PASS  %s changed. Save keeps it, 'Save and put in the game' installs it." % r["name"])
        return True

    def save(self):
        if not self.apply(quiet=True):
            return False
        if self.dirty:
            C.write(RH.HUNT, json.dumps(self.H, indent=1, ensure_ascii=False) + "\n")
            self.dirty = False
        self.show("PASS  saved " + RH.HUNT)
        return True

    def run(self, write):
        if self.busy or not self.save():
            return
        if not write:
            self.job(lambda: RH.build(False, self.say))
            return

        def go():
            if install_all(RH.build, self.say) and self.on_saved:
                self.win.after(0, self.on_saved)
        self.job(go)

    def reset(self):
        if messagebox.askyesno(APP, "Forget every relic you found?\n\nAll 66 go back to ? and must be found again. "
                                    "A backup is made. BO7 must be closed.", parent=self.win):
            self.job(lambda: RH.reset(self.say))


# ------------------------------------------------------------------------------------------------ tier rewards
class RewardEditor(Window):
    def __init__(self, master, on_saved=None):
        Window.__init__(self, master, "Tier rewards", (
            "Every 3 relic points open the next tier. Tiers 1 to 3 are BO7's own and cannot be changed. A bigger reward of the "
            "same kind replaces the smaller one (Points x2 replaces Points x1.5). Every reward in the list has a script in the mod."),
            "1040x700")
        self.on_saved = on_saved
        self.R = RW.load()
        left = tk.Frame(self.body, bg=BG)
        left.pack(side="left", fill="both", expand=True)
        self.tree = ttk.Treeview(left, columns=("t", "p", "r", "k"), show="headings", selectmode="browse")
        for c, w, t in (("t", 50, "Tier"), ("p", 60, "Points"), ("r", 260, "Text on the skull"), ("k", 190, "Reward")):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor="w")
        sb = ttk.Scrollbar(left, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="left", fill="y")
        self.tree.tag_configure("bo7", foreground=DIM)
        self.tree.bind("<<TreeviewSelect>>", self.pick)
        right = tk.Frame(self.body, bg=BG)
        right.pack(side="left", fill="y", padx=(12, 0))
        f = self.form(right)
        f.pack(fill="x")
        self.v = {k: tk.StringVar() for k in ("type", "value", "text")}
        self.head = tk.Label(f, bg=BG, fg=FG, anchor="w", font=("Segoe UI", 11, "bold"), width=34, text="Pick a tier")
        self.row(f, "", self.head)
        self.kinds = {t[0]: k for k, t in RW.TYPES.items()}
        cb = ttk.Combobox(f, textvariable=self.v["type"], values=list(self.kinds), state="readonly", width=36)
        cb.bind("<<ComboboxSelected>>", lambda _e: self.type_changed())
        self.row(f, "Reward", cb)
        self.row(f, "How much", self.entry(f, self.v["value"]))
        self.rng = tk.Label(f, bg=BG, fg=DIM, anchor="w")
        self.row(f, "", self.rng)
        self.row(f, "Text", self.entry(f, self.v["text"]))
        self.row(f, "", ttk.Button(f, text="Write the text for me", command=self.auto))
        self.buttons(right, (("Use these changes", self.apply, False), ("Move up", lambda: self.move(-1), False),
                             ("Move down", lambda: self.move(1), False)))
        self.buttons(right, (("Add a tier at the end", self.add, False), ("Remove the last tier", self.remove, False)))
        self.buttons(right, (("Save", self.save, False), ("Check", lambda: self.run(False), False),
                             ("Save and put in the game", lambda: self.run(True), True)))
        self.cur = None
        self.fill()

    def rows(self):
        return self.R["tiers"]

    def fill(self, select=None):
        self.tree.delete(*self.tree.get_children())
        for i, s in enumerate(RW.BO7_TIERS):
            self.tree.insert("", "end", iid="b%d" % i, values=(i + 1, (i + 1) * 3, s, "BO7's own"), tags=("bo7",))
        for i, r in enumerate(self.rows()):
            r["tier"] = i + 4
            t = RW.TYPES[r["type"]]
            k = t[0] if t[3] == "flag" else "%s: %g" % (t[0], r["value"])
            self.tree.insert("", "end", iid=str(i), values=(i + 4, (i + 4) * 3, r["text"], k))
        self.cur = None
        if select is not None:
            self.tree.selection_set(str(select))
            self.tree.see(str(select))

    def pick(self, _e=None):
        s = self.tree.selection()
        if not s or s[0].startswith("b"):
            self.cur = None
            self.head.configure(text="BO7's own tier" if s else "Pick a tier")
            return
        self.cur = int(s[0])
        r = self.rows()[self.cur]
        self.head.configure(text="TIER %d  -  %d points" % (self.cur + 4, (self.cur + 4) * 3))
        self.v["type"].set(RW.TYPES[r["type"]][0])
        self.v["value"].set("%g" % r["value"])
        self.v["text"].set(r["text"])
        self.show_range()

    def show_range(self):
        t = RW.TYPES.get(self.kinds.get(self.v["type"].get()))
        self.rng.configure(text="" if not t else "On or off: leave 1." if t[3] == "flag" else "%g to %g" % (t[4], t[5]))

    def type_changed(self):
        t = RW.TYPES[self.kinds[self.v["type"].get()]]
        self.v["value"].set("%g" % t[4])
        self.show_range()
        self.auto()

    def auto(self):
        try:
            k = self.kinds[self.v["type"].get()]
            self.v["text"].set(RW.auto_text(k, number(self.v["value"].get())))
        except (KeyError, ValueError):
            self.show("FAIL  pick a reward and type a number first")

    def apply(self):
        if self.cur is None:
            self.show("note  pick tier 4 or higher on the left first")
            return False
        i = self.cur
        try:
            new = dict(tier=i + 4, type=self.kinds[self.v["type"].get()], value=number(self.v["value"].get()), text=self.v["text"].get().strip())
        except (KeyError, ValueError):
            self.show("FAIL  'How much' must be a number")
            return False
        trial = dict(self.R, tiers=[new if k == i else r for k, r in enumerate(self.rows())])
        errs, notes = RW.validate(trial)
        if errs:
            self.show("FAIL  not changed: " + "; ".join(errs[:3]))
            return False
        self.dirty = self.dirty or new != self.rows()[i]
        self.R = trial
        self.fill(i)
        self.show("PASS  tier %d = %s" % (i + 4, new["text"]))
        for n in notes:
            self.show("note  " + n)
        return True

    def move(self, step):
        i = self.cur
        if i is None or not 0 <= i + step < len(self.rows()):
            return
        r = self.rows()
        r[i], r[i + step] = r[i + step], r[i]
        self.dirty = True
        self.fill(i + step)

    def add(self):
        if len(self.rows()) + 3 >= RW.MAX_TIERS:
            self.show("note  %d tiers at most" % RW.MAX_TIERS)
            return
        best = max([r["value"] for r in self.rows() if r["type"] == "points_mult"] or [1])
        v = min(10, best + 0.5)
        self.rows().append(dict(type="points_mult", value=v, text=RW.auto_text("points_mult", v)))
        self.dirty = True
        self.fill(len(self.rows()) - 1)

    def remove(self):
        if len(self.rows()) > 1 and messagebox.askyesno(APP, "Remove tier %d (%s)?" % (len(self.rows()) + 3, self.rows()[-1]["text"]), parent=self.win):
            self.rows().pop()
            self.dirty = True
            self.fill()

    def save(self):
        errs, _n = RW.validate(self.R)
        if errs:
            self.show("FAIL  not saved: " + "; ".join(errs[:3]))
            return False
        RW.save(self.R)
        self.dirty = False
        self.show("PASS  saved " + RW.JSON)
        return True

    def run(self, write):
        if self.busy:
            return
        # the form may hold a change that was not used yet
        if self.cur is not None:
            r = self.rows()[self.cur]
            if (self.kinds.get(self.v["type"].get()), self.v["text"].get().strip(), self.v["value"].get().strip()) != (
                    r["type"], r["text"], "%g" % r["value"]) and not self.apply():
                return
        if not self.save():
            return

        def go():
            if install_all(RW.build, self.say) and self.on_saved:
                self.win.after(0, self.on_saved)
        self.job(go if write else lambda: RW.build(False, self.say))


# ------------------------------------------------------------------------------------------------ the relic page
def can_draw():
    try:
        import lupa  # noqa: F401
        import PIL  # noqa: F401
        return True
    except ImportError:
        return False


class PageView(Window):
    """the real relic page (blackwing_cursed_holocrons_post.lua) with a pretend game behind it. Changes nothing."""

    def __init__(self, master):
        Window.__init__(self, master, "Relic page", (
            "The real page from the mod, drawn without BO7. Click the arrows, boxes and buttons like in the game. Nothing here is "
            "saved. It shows what you saved in Portal trials and Tier rewards, also before it is in the game."), "1240x850", log=0)
        import relic_page_preview as PV
        self.PV = PV
        bar = tk.Frame(self.body, bg=BG)
        bar.pack(fill="x")
        self.mode = tk.StringVar(value="Some relics found")
        self.bo7 = tk.StringVar(value="10")
        tk.Label(bar, text="Show", bg=BG, fg=DIM).pack(side="left")
        cb = ttk.Combobox(bar, textvariable=self.mode, state="readonly", width=20, values=["No relics found", "Some relics found", "Every relic found"])
        cb.pack(side="left", padx=4)
        cb.bind("<<ComboboxSelected>>", lambda _e: self.restart())
        tk.Label(bar, text="   Points from BO7's own relics", bg=BG, fg=DIM).pack(side="left")
        sp = tk.Spinbox(bar, from_=0, to=60, textvariable=self.bo7, width=5, bg=PANEL, fg=FG, command=self.restart)
        sp.pack(side="left", padx=4)
        sp.bind("<Return>", lambda _e: self.restart())
        ttk.Button(bar, text="Start again", command=self.restart).pack(side="left", padx=4)
        ttk.Button(bar, text="Save picture", command=self.save_picture).pack(side="left", padx=4)
        self.note = tk.Label(bar, bg=BG, fg=DIM)
        self.note.pack(side="left", padx=8)
        self.canvas = tk.Canvas(self.body, bg="#070b16", highlightthickness=0, width=1200, height=675, cursor="hand2")
        self.canvas.pack(pady=6)
        self.canvas.bind("<Button-1>", self.on_click)
        self.restart()

    def restart(self):
        H = RH.load()
        n = len(RH.rows(H))
        found = {"No": "0" * n, "So": ("1111001001111011" + "0" * n)[:n], "Ev": "1" * n}[self.mode.get()[:2]]
        try:
            b = max(0, min(60, int(self.bo7.get())))
        except ValueError:
            b = 0
        try:
            page = C.read(os.path.join(C.MOD, "lua", "blackwing_cursed_holocrons_post.lua"))
            self.L = self.PV.run(page, RH.lua_text(H), "bwrel=%s.%s.0.0;" % (found, "0" * n))
            t = C.lstr
            rows = RW.BO7_TIERS + [r["text"] for r in RW.load()["tiers"]]
            self.L.execute("do local r = BLACKWING_MENU.holocrons.rewards; for i = #r, 1, -1 do r[i] = nil end; for i, s in ipairs({ %s }) do r[i] = s end end"
                           % ", ".join(t(s) for s in rows))
            self.L.execute('Dvar.SetDvarString("bw_ph_bo7", "%d")' % b)
            self.PV.click(self.L, 364, 588)
            self.draw()
        except Exception as ex:  # noqa: BLE001
            self.L = None
            self.note.configure(text="Could not draw the page: %s" % ex, fg=BAD)

    def draw(self):
        bad = self.L.eval("MOCK_LOG()")
        if "could not" in bad:
            raise ValueError(bad.splitlines()[-1])
        bg = BACKGROUND if os.path.isfile(BACKGROUND) else None
        buf = io.BytesIO()
        self.PV.paint(self.L, buf, bg, "PNG")
        self.png = buf.getvalue()
        from PIL import Image
        small = io.BytesIO()
        Image.open(io.BytesIO(self.png)).resize((1200, 675), Image.LANCZOS).save(small, "PNG")
        import base64
        self.img = tk.PhotoImage(master=self.win, data=base64.b64encode(small.getvalue()))
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, image=self.img, anchor="nw")
        self.note.configure(text="" if bg else "BO7's own heads and boxes are not in this picture (no screenshot on this PC)", fg=DIM)

    def on_click(self, e):
        if self.L is None:
            return
        try:
            self.PV.click(self.L, e.x * 1.6, e.y * 1.6)
            self.draw()
        except Exception as ex:  # noqa: BLE001
            self.note.configure(text="%s" % ex, fg=BAD)

    def save_picture(self):
        p = os.path.join(C.RELIC_DIR, "preview", "relic_page.png")
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as fh:
            fh.write(self.png)
        self.note.configure(text="Saved " + p, fg=GOOD)


def style(root):
    st = ttk.Style(root)
    try:
        st.theme_use("clam")
    except tk.TclError:
        pass
    st.configure(".", background=BG, foreground=FG, fieldbackground=PANEL)
    st.configure("TButton", background=PANEL, foreground=FG)
    st.configure("Accent.TButton", background="#0e7490", foreground="white")
    st.map("TCombobox", fieldbackground=[("readonly", PANEL)], foreground=[("readonly", FG)])


def main(argv):
    if argv[:1] != ["page"]:
        print(__doc__)
        return 2
    root = tk.Tk()
    root.withdraw()
    style(root)
    v = PageView(root)
    v.win.protocol("WM_DELETE_WINDOW", root.destroy)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
