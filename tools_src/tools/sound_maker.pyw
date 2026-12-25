"""Blackwing MUSIC & SOUND MAKER - double-click (desktop shortcut "Blackwing Sound Maker"). No commands needed.

Left: every sound slot of the mod in BO7 - menu music, round start / end, game over, Easter egg songs, boss music,
box / Pack-a-Punch stingers, a jingle per perk, power-up sounds. Pick a slot, pick a file from our sounds on the right
(BO3 mod sounds, Kronos audio, MacLeod tracks, the owner's game rips ...), play it, set volume / trim / fade, SAVE.
INSTALL converts it to what Kronos wants (Ogg Opus 48 kHz) and puts it in Kronos Assets\\Audio (backup first,
refused while BO7 runs). UNINSTALL takes it out again and puts back what was there before.

REPLACE slots swap a sound BO7 already plays (menu music). HOOK slots are played by our script
zm_blackwing_sounds.gsc ("Put the hooks in the game"), which stays OFF until the HOOKS switch is ON.

The data side is sound_maker_core.py (hashes / install helpers shared with the Voice Maker). Tkinter only.
It never starts or touches a game, never downloads anything.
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
import traceback

import tkinter as tk
from tkinter import messagebox, ttk

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sound_maker_core as S  # noqa: E402
import voice_maker_core as V  # noqa: E402
import game_targets as GT  # noqa: E402  (12-01 claude-cod-coverage: one target list, data\game_targets.json)

APP = "Blackwing Sound Maker"
BG, CARD, FG, DIM = "#14161c", "#1f232d", "#f2f4f8", "#9aa3b5"
GREEN, RED, AMB, BLUE = "#2ecc71", "#e74c3c", "#f0b429", "#4aa3ff"
BTN, FIELD = "#3a4056", "#0d0f14"
FONT = "Segoe UI"
STATE_WORD = {"ours": "INSTALLED", "other": "original", "none": "-", "changed": "CHANGED"}
STATE_TAG = {"ours": "ok", "other": "dim", "none": "dim", "changed": "warn"}
LIMITS = ("BO7 LIMITS:  Kronos can only swap or add AUDIO - no new sound aliases of BO7's own. REPLACE works where we know "
          "BO7's hash (menu music). Round / game-over music of BO7 runs through music states whose aliases are not "
          "cracked yet, so those slots are HOOKS: our script plays our file on top. Hooks are OFF until you switch them ON.")


def F(size, bold=False):
    return (FONT, size, "bold" if bold else "normal")


class App:
    def __init__(self, root):
        self.root = root
        self.q = queue.Queue()
        self.busy = False
        self.m = None
        self.cur = None
        self.lib = []
        self.wraps = []
        self.paths = S.Paths()
        self.player = V.Player(self.paths.cache)
        root.title(APP)
        root.configure(bg=BG)
        root.geometry("1500x940")
        root.minsize(1150, 700)
        self.style()
        self.build()
        root.after(50, self.load)
        root.after(150, self.pump)
        root.protocol("WM_DELETE_WINDOW", self.on_close)

    # ------------------------------------------------------------------ look
    def style(self):
        s = ttk.Style(self.root)
        s.theme_use("clam")
        s.configure(".", background=BG, foreground=FG, fieldbackground=FIELD, font=F(10))
        s.configure("Treeview", background=CARD, fieldbackground=CARD, foreground=FG, rowheight=25, borderwidth=0, font=F(10))
        s.map("Treeview", background=[("selected", "#2d3650")], foreground=[("selected", "white")])
        s.configure("Treeview.Heading", background=BTN, foreground="white", font=F(10, True), relief="flat")
        s.map("Treeview.Heading", background=[("active", "#4a5270")])
        s.configure("TCombobox", fieldbackground=FIELD, background=BTN, foreground=FG, arrowcolor="white", padding=3)
        s.map("TCombobox", fieldbackground=[("readonly", FIELD)], foreground=[("readonly", FG)])
        s.configure("Vertical.TScrollbar", background=BTN, troughcolor=BG, arrowcolor="white")
        self.root.option_add("*TCombobox*Listbox.background", FIELD)
        self.root.option_add("*TCombobox*Listbox.foreground", FG)
        self.root.option_add("*TCombobox*Listbox.font", F(10))

    def button(self, parent, text, cmd, color=BTN, size=10):
        return tk.Button(parent, text=text, command=cmd, font=F(size, True), bd=0, bg=color, fg="white",
                         activebackground="#4a5270", activeforeground="white", padx=10, pady=4, cursor="hand2")

    def card(self, parent, title, expand=False):
        c = tk.Frame(parent, bg=CARD, padx=12, pady=8)
        c.pack(fill="both" if expand else "x", expand=expand, pady=(0, 8))
        tk.Label(c, text=title, bg=CARD, fg=FG, font=F(13, True), anchor="w").pack(anchor="w")
        body = tk.Frame(c, bg=CARD)
        body.pack(fill="both" if expand else "x", expand=expand, pady=(4, 0))
        return body

    def label(self, parent, text="", fg=DIM, size=10, bold=False, wrap=True):
        lab = tk.Label(parent, text=text, bg=CARD, fg=fg, font=F(size, bold), anchor="w", justify="left", wraplength=640)
        if wrap:
            self.wraps.append(lab)
        return lab

    def tree(self, parent, cols, height=10):
        f = tk.Frame(parent, bg=CARD)
        t = ttk.Treeview(f, columns=[c[0] for c in cols if c[0] != "#0"],
                         show="tree headings" if cols[0][0] == "#0" else "headings", selectmode="browse", height=height)
        for key, text, w, stretch in cols:
            t.heading(key, text=text)
            t.column(key, width=w, stretch=stretch)
        sb = ttk.Scrollbar(f, orient="vertical", command=t.yview)
        t.configure(yscrollcommand=sb.set)
        t.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        for tag, col in (("ok", GREEN), ("warn", AMB), ("dim", DIM), ("err", RED), ("grp", BLUE)):
            t.tag_configure(tag, foreground=col)
        return f, t

    # ------------------------------------------------------------------ layout
    def build(self):
        r = self.root
        top = tk.Frame(r, bg=BG)
        top.pack(fill="x", padx=14, pady=(10, 4))
        tk.Label(top, text="BLACKWING MUSIC & SOUND MAKER", bg=BG, fg=FG, font=F(20, True)).pack(side="left")
        tk.Label(top, text="   which sound plays for every moment - nothing in the game changes until INSTALL",
                 bg=BG, fg=DIM, font=F(11)).pack(side="left", pady=(6, 0))
        bar = tk.Frame(r, bg=BG)
        bar.pack(fill="x", padx=14, pady=(0, 6))
        self.button(bar, "SAVE", self.save, "#2f7d4f", 11).pack(side="left", padx=(0, 6))
        self.button(bar, "INSTALL this slot", self.install, "#c0392b", 11).pack(side="left", padx=4)
        self.button(bar, "Uninstall this slot", self.uninstall).pack(side="left", padx=4)
        self.b_all = self.button(bar, "Install all picked", self.install_all)
        self.b_all.pack(side="left", padx=4)
        # 12-01 claude-bo3-hud-snd-wpn: output game. BO7 = Kronos install (unchanged); BO3 = the button above writes BO3
        # alias .csv + .szc entry + sound_assets (tools\sound_bo3_export.py) to D:\zm_bo7_staging\bo3_export\sound
        tk.Label(bar, text="Target:", bg=BG, fg=DIM, font=F(10)).pack(side="left", padx=(10, 2))
        self.v_target = tk.StringVar(value=GT.initial_target("sound_maker"))
        tcb = ttk.Combobox(bar, textvariable=self.v_target, values=GT.labels_for("sound_maker"),
                           state="readonly", width=5)
        tcb.pack(side="left", padx=(0, 4))
        _lab = lambda: self.b_all.configure(  # noqa: E731
            text=("Export all picked for " + self.v_target.get()) if self.v_target.get() != "BO7" else "Install all picked")
        tcb.bind("<<ComboboxSelected>>", lambda e: _lab())
        self.root.after(80, _lab)
        self.button(bar, "Put the hooks in the game", self.write_gsc).pack(side="left", padx=(14, 4))
        self.b_hooks = self.button(bar, "HOOKS: off", self.toggle_hooks)
        self.b_hooks.pack(side="left", padx=4)
        self.button(bar, "Reload", self.reload).pack(side="left", padx=(14, 4))
        self.button(bar, "Check game folders", lambda: __import__("kronos_folder_check").open_check(self.root, "audio")).pack(side="left", padx=4)
        self.button(bar, "Help", self.help).pack(side="left", padx=4)
        self.state_lab = tk.Label(bar, text="", bg=BG, fg=AMB, font=F(11, True))
        self.state_lab.pack(side="right")
        lim = tk.Label(r, text=LIMITS, bg=BG, fg=AMB, font=F(10, True), anchor="w", justify="left", wraplength=1450)
        lim.pack(fill="x", padx=14, pady=(0, 6))
        self.lim = lim
        self.wraps.append(lim)

        pw = tk.PanedWindow(r, orient="horizontal", bg=BG, sashwidth=6, bd=0)
        pw.pack(fill="both", expand=True, padx=14)
        left = tk.Frame(pw, bg=BG)
        sf, self.slots = self.tree(left, [("#0", "slot", 250, True), ("mode", "kind", 70, False),
                                          ("state", "in Kronos", 90, False), ("src", "file picked", 210, True)], 24)
        sf.pack(fill="both", expand=True)
        self.slots.bind("<<TreeviewSelect>>", lambda e: self.on_slot())
        pw.add(left, minsize=430, width=600)

        right = tk.Frame(pw, bg=BG)
        pw.add(right, minsize=560)
        d = self.card(right, "Slot")
        self.d_title = self.label(d, fg=FG, size=13, bold=True)
        self.d_title.pack(anchor="w")
        self.d_wire = self.label(d)
        self.d_wire.pack(anchor="w", fill="x")
        self.d_file = self.label(d, fg=BLUE)
        self.d_file.pack(anchor="w", fill="x")
        self.d_src = self.label(d, fg=FG)
        self.d_src.pack(anchor="w", fill="x", pady=(4, 0))
        self.d_lic = self.label(d, fg=AMB)
        self.d_lic.pack(anchor="w", fill="x")
        ed = tk.Frame(d, bg=CARD)
        ed.pack(fill="x", pady=(6, 2))
        self.ev = {}
        for key, text in (("volume_db", "Volume dB"), ("trim_start", "Start at s"), ("trim_len", "Length s (0 = all)"),
                          ("fade_out", "Fade out s")):
            tk.Label(ed, text=text, bg=CARD, fg=DIM, font=F(9)).pack(side="left")
            v = tk.StringVar()
            e = tk.Entry(ed, textvariable=v, width=6, bg=FIELD, fg=FG, insertbackground=FG, relief="flat", font=F(10))
            e.pack(side="left", padx=(3, 10))
            e.bind("<FocusOut>", lambda ev: self.edit_changed())
            e.bind("<Return>", lambda ev: self.edit_changed())
            self.ev[key] = v
        self.v_norm = tk.BooleanVar()
        tk.Checkbutton(ed, text="Even loudness", variable=self.v_norm, command=self.edit_changed, bg=CARD, fg=FG,
                       selectcolor=FIELD, activebackground=CARD, activeforeground=FG, font=F(9)).pack(side="left")
        bb = tk.Frame(d, bg=CARD)
        bb.pack(fill="x", pady=(4, 0))
        self.button(bb, "Play picked file", lambda: self.play(False)).pack(side="left", padx=(0, 4))
        self.button(bb, "Play with edits", lambda: self.play(True)).pack(side="left", padx=4)
        self.button(bb, "Play installed", self.play_installed).pack(side="left", padx=4)
        self.button(bb, "Stop", self.player.stop).pack(side="left", padx=4)
        self.button(bb, "Clear file", self.clear_src).pack(side="left", padx=4)
        self.button(bb, "Replace a BO7 sound...", self.pick_bo7).pack(side="left", padx=(12, 4))
        self.b_hookmode = self.button(bb, "Back to hook", self.back_to_hook)
        self.b_hookmode.pack(side="left", padx=4)

        lb = self.card(right, "Our sounds", expand=True)
        row = tk.Frame(lb, bg=CARD)
        row.pack(fill="x", pady=(0, 4))
        tk.Label(row, text="Library", bg=CARD, fg=DIM).pack(side="left")
        self.v_lib = tk.StringVar(value="All libraries")
        self.c_lib = ttk.Combobox(row, textvariable=self.v_lib, state="readonly", width=42)
        self.c_lib.pack(side="left", padx=(4, 10))
        self.c_lib.bind("<<ComboboxSelected>>", lambda e: self.fill_lib())
        tk.Label(row, text="Search", bg=CARD, fg=DIM).pack(side="left")
        self.v_find = tk.StringVar()
        en = tk.Entry(row, textvariable=self.v_find, width=24, bg=FIELD, fg=FG, insertbackground=FG, relief="flat", font=F(11))
        en.pack(side="left", padx=4)
        en.bind("<KeyRelease>", lambda e: self.fill_lib())
        self.lib_count = tk.Label(row, text="", bg=CARD, fg=DIM)
        self.lib_count.pack(side="left", padx=8)
        lf, self.libt = self.tree(lb, [("name", "file", 260, True), ("lib", "library", 190, False), ("lic", "licence", 90, False),
                                       ("ext", "type", 50, False), ("kb", "KB", 70, False)], 12)
        lf.pack(fill="both", expand=True)
        self.libt.bind("<Double-1>", lambda e: self.use_file())
        b2 = tk.Frame(lb, bg=CARD)
        b2.pack(fill="x", pady=(4, 0))
        self.button(b2, "Use for this slot", self.use_file, "#2f7d4f").pack(side="left", padx=(0, 4))
        self.button(b2, "Play", self.play_lib).pack(side="left", padx=4)
        self.button(b2, "Stop", self.player.stop).pack(side="left", padx=4)
        self.lib_path = self.label(b2, wrap=False)
        self.lib_path.pack(side="left", padx=8)
        self.libt.bind("<<TreeviewSelect>>", lambda e: self.lib_path.configure(text=self.sel_lib() or ""))

        self.txt = tk.Text(r, bg=FIELD, fg=FG, font=("Consolas", 10), wrap="word", bd=0, height=7)
        self.txt.pack(fill="x", padx=14, pady=(6, 10))
        for tag, col in (("err", RED), ("ok", GREEN), ("warn", AMB)):
            self.txt.tag_configure(tag, foreground=col)
        r.bind("<Configure>", lambda e: self.rewrap() if e.widget is r else None)

    def rewrap(self):
        w = self.root.winfo_width()
        for lab in self.wraps:
            try:
                lab.configure(wraplength=max(420, w - 60 if lab is self.lim else w - 720))
            except tk.TclError:
                pass

    # ------------------------------------------------------------------ plumbing
    def log(self, text, tag=None):
        self.q.put(("log", text, tag))

    def pump(self):
        try:
            while True:
                kind, a, b = self.q.get_nowait()
                if kind == "log":
                    self.txt.insert("end", a + "\n", b or ())
                    self.txt.see("end")
                elif kind == "call":
                    a(*b)
        except queue.Empty:
            pass
        self.root.after(120, self.pump)

    def work(self, title, fn, done=None):
        if self.busy:
            messagebox.showinfo(APP, "Still working - wait for it to finish.")
            return
        self.busy = True
        self.state_lab.configure(text=title + " ...")

        def run():
            res = None
            try:
                res = fn()
            except Exception as e:  # noqa: BLE001
                self.log("ERROR: %s\n%s" % (e, traceback.format_exc()), "err")
            self.q.put(("call", self._done, (done, res)))
        threading.Thread(target=run, daemon=True).start()

    def _done(self, done, res):
        self.busy = False
        self.state_lab.configure(text="unsaved changes" if self.m and self.m.dirty else "")
        if done:
            done(res)
        self.refresh()

    # ------------------------------------------------------------------ data
    def load(self):
        try:
            self.m = S.Model(self.paths)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror(APP, "Could not read %s:\n%s" % (self.paths.sounds, e))
            return
        self.c_lib["values"] = ["All libraries"] + [l["name"] for l in self.m.doc["libraries"]]
        self.refresh()
        if V.ffmpeg_exe() is None:
            self.log("ffmpeg is not on PATH: Play and Install of files that are not Ogg Opus will not work.", "warn")
        self.log("finding our sounds ...")
        self.work("Finding sounds", lambda: self.m.scan(progress=lambda n: self.log("  " + n)), self.lib_loaded)

    def lib_loaded(self, rows):
        self.lib = rows or []
        self.log("%d sound files in %d libraries" % (len(self.lib), len({r["lib"] for r in self.lib})), "ok")
        self.fill_lib()

    def reload(self):
        if self.m and self.m.dirty and not messagebox.askyesno(APP, "Throw away the unsaved changes?"):
            return
        self.load()

    def refresh(self):
        if not self.m:
            return
        sel = self.cur
        self.slots.delete(*self.slots.get_children())
        for g in self.m.groups():
            gid = "g:" + g
            self.slots.insert("", "end", gid, text=g, open=True, tags=("grp",))
            for s in self.m.slots():
                if s["group"] != g:
                    continue
                word, _t = self.m.installed_info(s)
                mode = "REPLACE" if s["mode"] == "replace" else "hook"
                self.slots.insert(gid, "end", s["id"], text=s["name"],
                                  values=(mode, STATE_WORD[word], os.path.basename(s.get("source") or "") or "-"),
                                  tags=(STATE_TAG[word],))
        if sel and self.slots.exists(sel):
            self.slots.selection_set(sel)
            self.slots.see(sel)
        on = self.m.hooks_on()
        self.b_hooks.configure(text="HOOKS: ON" if on else "HOOKS: off", bg="#c0392b" if on else BTN)
        self.state_lab.configure(text="unsaved changes" if self.m.dirty else "")
        self.show_slot()

    def on_slot(self):
        sel = self.slots.selection()
        if sel and not sel[0].startswith("g:"):
            self.cur = sel[0]
            self.show_slot()

    def slot(self):
        return self.m.slot(self.cur) if (self.m and self.cur) else None

    def show_slot(self):
        s = self.slot()
        if not s:
            self.d_title.configure(text="Pick a slot on the left")
            for lab in (self.d_wire, self.d_file, self.d_src, self.d_lic):
                lab.configure(text="")
            return
        folder, fn, h = self.m.target(s)
        word, text = self.m.installed_info(s)
        self.d_title.configure(text="%s   (%s)" % (s["name"], "REPLACE a BO7 sound" if s["mode"] == "replace" else "HOOK"))
        if s["mode"] == "replace":
            wire = "BO7 plays it itself; Kronos swaps the audio. " + (s.get("bo7") or "BO7 alias %s" % s.get("bo7_name"))
        else:
            wire = "Played by our script on: %s.  %s" % (S.HOOK_WORDS.get(s.get("hook"), s.get("hook")),
                                                       ("BO7 side: " + s["bo7"]) if s.get("bo7") else "")
        self.d_wire.configure(text=wire + ("\n" + s["notes"] if s.get("notes") else ""))
        self.d_file.configure(text="Kronos file: Assets\\Audio\\%s\\%s   hash %s   now: %s" % (s["folder"], fn, h, text))
        src = s.get("source") or ""
        info = ""
        if src and os.path.isfile(src):
            info = "   (%.1f KB)" % (os.path.getsize(src) / 1024.0)
        elif src:
            info = "   MISSING"
        self.d_src.configure(text="Picked file: " + (src or "- none -") + info)
        lic = self.m.licence_of(src) if src else None
        self.d_lic.configure(text=("Licence: %s. %s" % (S.LICENCE_WORDS.get(lic["licence"], lic["licence"]), lic.get("credit") or ""))
                             if lic and lic["licence"] != "own" else "")
        for k, v in self.ev.items():
            v.set(("%g" % s["edit"].get(k, 0)) if s["edit"].get(k) else "0")
        self.v_norm.set(bool(s["edit"].get("normalize")))
        self.b_hookmode.configure(state="normal" if (s["mode"] == "replace" and s.get("hook")) else "disabled")

    def edit_changed(self):
        s = self.slot()
        if not s:
            return
        vals = {}
        for k, v in self.ev.items():
            try:
                vals[k] = float((v.get() or "0").replace(",", "."))
            except ValueError:
                self.log("%s: not a number: %r" % (k, v.get()), "warn")
                return
        vals["normalize"] = bool(self.v_norm.get())
        if any(s["edit"].get(k) != vals[k] for k in vals):
            self.m.set_source(s["id"], s.get("source"), **vals)
            self.state_lab.configure(text="unsaved changes")

    # ------------------------------------------------------------------ library
    def fill_lib(self):
        t = self.libt
        t.delete(*t.get_children())
        want = self.v_lib.get()
        lid = None
        if self.m and want != "All libraries":
            lid = next((l["id"] for l in self.m.doc["libraries"] if l["name"] == want), None)
        words = [w for w in self.v_find.get().lower().split() if w]
        names = {l["id"]: l["name"] for l in self.m.doc["libraries"]} if self.m else {}
        n = 0
        for i, r in enumerate(self.lib):
            if lid and r["lib"] != lid:
                continue
            hay = (r["rel"] + " " + r["lib"]).lower()
            if any(w not in hay for w in words):
                continue
            n += 1
            if n <= 1500:
                t.insert("", "end", str(i), values=(r["rel"], names.get(r["lib"], r["lib"]), r["licence"], r["ext"],
                                                    "%d" % (r["bytes"] // 1024)),
                         tags=(() if r["licence"] == "own" else ("warn",)))
        self.lib_count.configure(text="%d files%s" % (n, " (first 1500 shown - search to narrow)" if n > 1500 else ""))

    def sel_lib(self):
        sel = self.libt.selection()
        return self.lib[int(sel[0])]["path"] if sel else None

    def use_file(self):
        s, p = self.slot(), self.sel_lib()
        if not s or not p:
            messagebox.showinfo(APP, "Pick a slot on the left and a file in the list first.")
            return
        lic = self.m.licence_of(p)
        if lic and lic["licence"] in ("community", "game") and not messagebox.askyesno(
                APP, "%s\n\nLicence: %s\n%s\n\nUse it anyway?" % (os.path.basename(p), S.LICENCE_WORDS[lic["licence"]],
                                                                  lic.get("credit") or "")):
            return
        self.m.set_source(s["id"], p)
        self.log("%s <- %s (not in the game yet: SAVE, then INSTALL)" % (s["name"], p))
        self.refresh()

    def play_lib(self):
        p = self.sel_lib()
        if p:
            self.play_file(p, None)

    # ------------------------------------------------------------------ play
    def play_file(self, path, edit):
        def go():
            wav = S.render_preview(self.paths, path, edit)
            self.player.play_wav(wav)
            return os.path.basename(path)
        self.work("Preparing", go, lambda name: name and self.log("playing %s%s (first 45 s at most)" % (name, " with edits" if edit else "")))

    def play(self, with_edits):
        s = self.slot()
        if not s or not s.get("source"):
            messagebox.showinfo(APP, "This slot has no file picked yet.")
            return
        self.edit_changed()
        self.play_file(s["source"], dict(s["edit"]) if with_edits else None)

    def play_installed(self):
        s = self.slot()
        if not s:
            return
        folder, fn, _h = self.m.target(s)
        p = os.path.join(folder, fn)
        if not os.path.isfile(p):
            messagebox.showinfo(APP, "Nothing installed in Kronos for this slot.")
            return
        self.play_file(p, None)

    def clear_src(self):
        s = self.slot()
        if s:
            self.m.set_source(s["id"], "")
            self.refresh()

    def pick_bo7(self):
        s = self.slot()
        if not s:
            return
        win = tk.Toplevel(self.root, bg=BG)
        win.title("Replace a BO7 sound - " + s["name"])
        win.geometry("760x520")
        tk.Label(win, text="BO7 sound aliases we know by name (Asset Browser, Forge sound lists). Kronos swaps the audio of "
                           "the one you pick; nothing of ours has to trigger it. Not proven in game until you hear it.",
                 bg=BG, fg=DIM, wraplength=720, justify="left").pack(anchor="w", padx=10, pady=6)
        v = tk.StringVar(value="mus")
        e = tk.Entry(win, textvariable=v, bg=FIELD, fg=FG, insertbackground=FG, relief="flat", font=F(11))
        e.pack(fill="x", padx=10)
        f, t = self.tree(win, [("name", "BO7 alias", 360, True), ("hash", "Kronos hash", 150, False), ("tags", "where", 200, True)], 14)
        f.pack(fill="both", expand=True, padx=10, pady=6)

        def fill(*_a):
            t.delete(*t.get_children())
            for name, h, tags in S.bo7_sound_aliases(v.get())[:800]:
                t.insert("", "end", name, values=(name, h, " ".join(tags[1:4])))
        e.bind("<KeyRelease>", fill)
        fill()

        def ok():
            sel = t.selection()
            if not sel:
                return
            self.m.set_replace(s["id"], sel[0])
            self.log("%s now REPLACES BO7 alias %s (hash %s) - SAVE, then INSTALL" % (s["name"], sel[0], self.m.slot(s["id"])["bo7_hash"]))
            win.destroy()
            self.refresh()
        self.button(win, "Use this BO7 sound", ok, "#2f7d4f").pack(pady=(0, 10))

    def back_to_hook(self):
        s = self.slot()
        if s and self.m.set_hook(s["id"]):
            self.log("%s is a HOOK slot again" % s["name"])
            self.refresh()

    # ------------------------------------------------------------------ actions
    def save(self):
        self.edit_changed()
        r = self.m.save()
        if r["ok"]:
            self.log("saved %s%s" % (self.paths.sounds, ("  (backup " + r["backup"] + ")") if r.get("backup") else ""), "ok")
        else:
            messagebox.showerror(APP, r["error"])
        self.refresh()

    def _report(self, r, what):
        if r and r.get("ok"):
            self.log("%s OK%s" % (what, (" - " + r["note"]) if r.get("note") else ""), "ok")
        else:
            self.log("%s FAILED: %s" % (what, (r or {}).get("error")), "err")
            messagebox.showerror(APP, "%s failed:\n%s" % (what, (r or {}).get("error")))

    def install(self):
        s = self.slot()
        if not s:
            return
        self.edit_changed()
        if self.m.dirty:
            r = self.m.save()
            if not r["ok"]:
                messagebox.showerror(APP, r["error"])
                return
        self.work("Installing", lambda: self.m.install(s["id"], log=self.log), lambda r: self._report(r, "Install " + s["name"]))

    def uninstall(self):
        s = self.slot()
        if not s:
            return
        if not messagebox.askyesno(APP, "Take %s out of Kronos (backup first) and put back what was there before?" % s["name"]):
            return
        self.work("Uninstalling", lambda: self.m.uninstall(s["id"], log=self.log), lambda r: self._report(r, "Uninstall " + s["name"]))

    def export_bo3(self):
        """Target BO3: every slot with a file -> BO3 alias csv + sound_assets in staging (never Kronos, never BO3)"""
        if GT.is_other(self.v_target.get()):        # WaW / BO1 / CoD4 / CoD2 (reads the SAVED sounds.json)
            return GT.gui_export(self.root, 'sound_maker', self.v_target.get(), log=self.log, app=APP)
        todo = [s for s in self.m.slots() if s.get("source")]
        if not todo:
            messagebox.showinfo(APP, "No slot has a file picked yet.")
            return
        self.edit_changed()
        if self.m.dirty:
            r = self.m.save()
            if not r["ok"]:
                messagebox.showerror(APP, r["error"])
                return

        def go():
            import sound_bo3_export
            r = sound_bo3_export.export(sounds_json=self.paths.sounds, say=self.log)
            bad = ["%s: %s" % (p["id"], p["problem"]) for p in r["problems"]]
            self.log("BO3: %d aliases -> %s (README.txt). %s" % (r["aliases"], r["out"], (r.get("budget") or {}).get("text", "")),
                     "ok" if not bad else "warn")
            return {"ok": not bad, "error": "\n".join(bad)}
        self.work("Exporting for BO3", go, lambda r: self._report(r, "Export for BO3"))

    def install_all(self):
        if getattr(self, "v_target", None) is not None and self.v_target.get() != "BO7":
            return self.export_bo3()
        todo = [s for s in self.m.slots() if s.get("source")]
        if not todo:
            return
        if not messagebox.askyesno(APP, "Install all %d slots that have a file picked?" % len(todo)):
            return
        self.edit_changed()
        if self.m.dirty:
            r = self.m.save()
            if not r["ok"]:
                messagebox.showerror(APP, r["error"])
                return

        def go():
            bad = []
            for s in todo:
                r = self.m.install(s["id"], log=self.log)
                if not r["ok"]:
                    bad.append("%s: %s" % (s["name"], r["error"]))
            return {"ok": not bad, "error": "\n".join(bad)}
        self.work("Installing all", go, lambda r: self._report(r, "Install all"))

    def write_gsc(self):
        n = len(self.m.hook_slots())
        if not messagebox.askyesno(APP, "Write the hook script (%d INSTALLED hook slots) into the mod?\n\n%s\n\nIt is "
                                        "compile-checked first and stays OFF until HOOKS is ON." % (n, self.paths.gsc)):
            return
        self.work("Writing hooks", lambda: self.m.write_gsc(log=self.log), lambda r: self._report(r, "Write hooks"))

    def toggle_hooks(self):
        on = not self.m.hooks_on()
        if on and not os.path.isfile(self.paths.gsc):
            messagebox.showinfo(APP, "Press 'Put the hooks in the game' first.")
            return
        if on and not messagebox.askyesno(APP, "Switch the sound HOOKS ON?\n\nFrom the next match load our script plays the "
                                               "hook slots in BO7. Not tested in game yet."):
            return
        self.m.set_hooks(on, log=self.log)
        self.refresh()

    def help(self):
        messagebox.showinfo(APP, __doc__ + "\n\nFiles:\n  data\\sounds\\sounds.json (slots, libraries)\n  data\\sounds\\installed.json "
                            "(what is in Kronos)\n  backups: %s\n  hook switch: %s" % (self.paths.backups, self.paths.store))

    def on_close(self):
        if self.busy:
            messagebox.showinfo(APP, "Still working - wait for it to finish.")
            return
        if self.m and self.m.dirty and not messagebox.askyesno(APP, "You have changes that are not saved. Close anyway?"):
            return
        self.player.stop()
        self.root.destroy()


def main():
    root = tk.Tk()
    try:
        root.tk.call("tk", "scaling", 1.25)
    except tk.TclError:
        pass
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
