"""bw_export_panel.py - the one Export panel of Map Maker and the Launcher: maps, weapons, characters, models, animations, pictures and sounds out of your own games.
It only starts tools/bw_full_map_export.py, tools/bw_asset_export.py and (games that are no Call of Duty) tools/bw_any_game.py beside the window and shows what they say. Read only for the games.
  py -3.12 tools/bw_export_panel.py      (the panel alone)"""
import json, os, queue, re, subprocess, sys, threading, tkinter as tk
from pathlib import Path
from tkinter import ttk, messagebox
import bw_asset_bundle as bundles
import bw_launcher_handoff as handoff

HERE = Path(__file__).resolve().parent
for p in (str(HERE.parent), str(HERE)):
    if p not in sys.path: sys.path.insert(0, p)
import blackwing_validate as V
import bw_game_mounts as M

KINDS = {"Maps": "maps", "Weapons": "weapons", "Characters + zombies": "characters", "All models": "models", "Animations": "animations", "HUD + menu pictures": "hud", "All pictures": "pictures", "Sounds": "sounds"}
MAP_BOXES = (("geometry", "Geometry & Collision"), ("textures", "Textures & PBR Materials (DDS BC1/BC3/BC5/BC7)"), ("lighting", "Lighting, Skybox & Fog (lighting.json)"), ("fx", "Environment FX & Ambient Audio (environment_fx.json)"))
THING_BOXES = (("textures", "Textures & Materials (DDS)"), ("animations", "Its animations"), ("sounds", "Its sounds"))
SIZES = {"Textures: original size": 1, "Textures: 2x larger": 2, "Textures: 4x larger (very big)": 4}
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def python():
    """the EXE has no Python of its own for the tools"""
    if getattr(sys, "frozen", False): return ["py", "-3.12"]
    return [re.sub(r"pythonw(\.exe)?$", r"python\1", sys.executable)]


def preview(base, target):
    tool = V.base_dir() / "tools/bw_converted_preview.py"
    if not tool.is_file() or not target.is_file():
        raise ValueError("Preview requires the viewer tool and a completed conversion.")
    subprocess.Popen(python() + ["-B", str(tool), str(base.resolve()), str(target.absolute())],
                     stdin=subprocess.DEVNULL, creationflags=NOWIN)


def installed(base):
    """every game on this PC: the rows of tools/bw_any_game.py (looks only, under a second)"""
    try:
        p = subprocess.run(python() + ["-B", str(Path(base) / "tools" / "bw_any_game.py"), "games", "--json"], cwd=base, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=60, creationflags=NOWIN); rows = json.loads(p.stdout.decode("utf-8", "replace"))
        return [r for r in rows if isinstance(r, dict) and {"id", "name", "state", "what", "why", "reader"} <= set(r)]
    except (OSError, ValueError, TypeError, subprocess.TimeoutExpired): return []


def command(base, kind, game, names, on, size, out=None, own=False):
    """the command line of one export. own: a game of tools/bw_any_game.py"""
    tools = Path(base) / "tools"; tail = (["--upscale", str(size)] if size > 1 else []) + (["--out", str(out)] if out else [])
    if own: return python() + ["-B", str(tools / "bw_any_game.py"), "export", "--game", game, "--what", kind] + [x for n in names for x in ("--name", n)] + ([] if on["textures"] else ["--no-textures"]) + tail
    if kind == "maps": return python() + ["-B", str(tools / "bw_full_map_export.py"), "export", "--game", game, "--map", names[0]] + ["--no-" + k for k, _t in MAP_BOXES if not on[k]] + tail
    return python() + ["-B", str(tools / "bw_asset_export.py"), "export", "--game", game, "--what", kind] + [x for n in names for x in ("--name", n)] + ["--no-" + k for k, _t in THING_BOXES if not on[k]] + tail


class ExportPanel(ttk.Frame):
    def __init__(self, parent, base=None, out=None, more=None):
        """more: rows of installed() when somebody has them already"""
        super().__init__(parent); self.more, self.rows = more, {}; self.base, self.out, self.q = Path(base or V.base_dir()), out, queue.Queue(); self.proc = None; self.folder = None; self.names = []; self.warned = 0; self.asked = None
        top = ttk.Frame(self); top.pack(fill="x", padx=4, pady=(4, 2)); self.game, self.kind, self.size, self.text = (tk.StringVar(self) for _ in range(4))
        self.games = {}; self.game_box = ttk.Combobox(top, textvariable=self.game, state="readonly", width=40); self.game_box.pack(side="left", padx=2); self.game_box.bind("<<ComboboxSelected>>", lambda _e: self.changed())
        self.kind.set("Maps"); self.kind_box = ttk.Combobox(top, textvariable=self.kind, values=list(KINDS), state="readonly", width=21); self.kind_box.pack(side="left", padx=2); self.kind_box.bind("<<ComboboxSelected>>", lambda _e: self.changed())
        row = ttk.Frame(self); row.pack(fill="x", padx=4, pady=2); ttk.Label(row, text="Name contains").pack(side="left", padx=2); e = ttk.Entry(row, textvariable=self.text, width=20); e.pack(side="left", padx=2, fill="x", expand=True); e.bind("<Return>", lambda _e: self.find())
        self.find_button = ttk.Button(row, text="Find", command=self.find); self.find_button.pack(side="left", padx=2)
        box = ttk.Frame(self); box.pack(fill="both", expand=True, padx=6, pady=2); self.list = tk.Listbox(box, height=8, selectmode="extended", exportselection=False, activestyle="none"); bar = ttk.Scrollbar(box, orient="vertical", command=self.list.yview); self.list.configure(yscrollcommand=bar.set)
        look = ttk.Style(self); bg, fg = look.lookup("TEntry", "fieldbackground"), look.lookup("TEntry", "foreground")
        if bg and fg: self.list.configure(bg=bg, fg=fg, highlightthickness=1, relief="flat")
        bar.pack(side="right", fill="y"); self.list.pack(side="left", fill="both", expand=True); self.list.bind("<<ListboxSelect>>", lambda _e: self.state())
        self.boxes = ttk.Frame(self); self.boxes.pack(fill="x", padx=6, pady=2); self.on = {k: tk.BooleanVar(self, True) for k, _t in MAP_BOXES + THING_BOXES}
        self.size.set(next(iter(SIZES))); self.size_box = ttk.Combobox(self, textvariable=self.size, values=list(SIZES), state="readonly", width=30); self.size_box.pack(anchor="w", padx=8, pady=2)
        go = ttk.Frame(self); go.pack(fill="x", padx=4, pady=2); self.go = ttk.Button(go, text="Export", command=self.export); self.go.pack(side="left", padx=2); self.stop_button = ttk.Button(go, text="Stop", command=self.stop); self.stop_button.pack(side="left", padx=2)
        self.preview_button = ttk.Button(go, text="Preview", command=self.preview_batch)
        self.preview_button.pack(side="left", padx=2)
        self.open_button = ttk.Button(go, text="Open Export Folder", command=self.open_folder); self.open_button.pack(side="right", padx=2)
        self.batch = self.pending = None
        self.sending = False
        actions = ttk.Frame(self)
        actions.pack(fill="x", padx=6, pady=3)
        self.pack_button = ttk.Button(actions, text="Export + Auto Convert", command=lambda: self.export(True))
        self.pack_button.pack(side="left")
        self.send_button = ttk.Button(actions, text="Send staged to Kronos...", command=self.send)
        self.send_button.pack(side="left", padx=6)
        self.load_button = ttk.Button(actions, text="Load staged...", command=self.load_bundle)
        self.load_button.pack(side="left")
        self.bar = ttk.Progressbar(self, maximum=1000); self.bar.pack(fill="x", padx=8, pady=(4, 2)); self.say_label = ttk.Label(self, justify="left", wraplength=420); self.say_label.pack(fill="x", padx=8); self.sum_label = ttk.Label(self, justify="left", wraplength=420, font=("Segoe UI", 9, "bold")); self.sum_label.pack(fill="x", padx=8, pady=(0, 4))
        self.bind("<Configure>", lambda e: [w.configure(wraplength=max(200, e.width - 24)) for w in (self.say_label, self.sum_label)]); self.bind("<Destroy>", lambda e: self.stop() if e.widget is self else None)
        self.refresh(); self.after(100, self.pump)

    # ---- what is there
    def refresh(self):
        """the mounted games of launcher_config.json"""
        st = M.status(V.load_config(self.base)); self.games = {M.GAMES[g][0]: g for g, s in st.items() if s["mounted"] and s["enabled"]}; self.rows = {r["id"]: r for r in self.more or () if r["reader"] == "own"}; self.games.update({r["name"]: r["id"] for r in self.rows.values()}); self.game_box.configure(values=list(self.games))
        if self.game.get() not in self.games: self.game.set(next(iter(self.games), ""))
        self.changed()
        if self.more is None: self.more = []; threading.Thread(target=lambda: self.q.put(("more", installed(self.base))), daemon=True).start()

    def others(self, rows):
        """the other games of this PC come a moment later; what is picked stays"""
        self.more = rows
        if self.proc is None and not self.names: self.refresh()

    def own(self): return self.rows.get(self.games.get(self.game.get()))

    def changed(self):
        r = self.own(); kinds = [k for k, v in KINDS.items() if r is None or v in r["what"]]; self.kind_box.configure(values=kinds)
        if self.kind.get() not in kinds: self.kind.set(kinds[0])
        self.names = []; self.list.delete(0, "end"); maps = self.kind.get() == "Maps"; self.list.configure(selectmode="browse" if maps else "extended")
        for w in self.boxes.winfo_children(): w.destroy()
        weapons = self.kind.get() == "Weapons"
        for k, t in MAP_BOXES if maps else THING_BOXES:
            if (maps or k == "textures" or weapons) and (r is None or k == "textures"): ttk.Checkbutton(self.boxes, text=t, variable=self.on[k], command=self.state).pack(anchor="w")
        if self.kind.get() in ("Animations", "Sounds"): [w.destroy() for w in self.boxes.winfo_children()]
        self.say("Press Find, then pick %s in the list.%s" % ("a map" if maps else "what you want", "  " + r["why"] if r and r["why"] else "") if self.games else "No game is mounted. Open the Launcher, Game Mounts, and tick Mount for your games."); self.sum_label.configure(text=""); self.state()

    def picked(self): return [self.names[i] for i in self.list.curselection()]
    def say(self, text): self.say_label.configure(text=text)

    def state(self):
        busy = self.proc is not None or self.sending; f = lambda b, on: b.state(["!disabled" if on else "disabled"])
        keys = [k for k, _t in MAP_BOXES] if self.kind.get() == "Maps" and not self.own() else ["textures"]; on = any(self.on[k].get() for k in keys) or self.kind.get() != "Maps"
        f(self.pack_button, not busy and self.picked() and on and (self.kind.get() != "Maps" or self.own() or self.on["geometry"].get()))
        f(self.preview_button, not busy and self.batch and (self.batch / "_converted/conversion.json").is_file())
        f(self.load_button, not busy)
        f(self.send_button, not busy and self.batch is not None)
        f(self.find_button, not busy and self.games); f(self.go, not busy and self.picked() and on); f(self.stop_button, busy); f(self.open_button, bool(self.folder and os.path.isdir(self.folder)))
        for b in (self.game_box, self.kind_box): b.state(["disabled" if busy else "!disabled", "readonly"])
        self.size_box.state(["!disabled" if self.on["textures"].get() and self.kind.get() not in ("Animations", "Sounds") else "disabled", "readonly"])

    # ---- work beside the window
    def _start(self, cmd, what):
        try: p = subprocess.Popen(cmd, cwd=self.base, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", creationflags=NOWIN)
        except OSError as e: self.say("Could not start: %s" % e); return
        self.proc, self.asked, self.last = p, what, ""; self.state()
        pending = self.pending if what == "export" else None
        def read():
            for ln in p.stdout: self.q.put((p, ln.rstrip("\n")))
            code = p.wait()
            if not code and pending:
                try:
                    bundles.finish(*pending)
                except Exception as exc:
                    self.q.put((p, "ERROR " + str(exc)))
                    code = 1
            self.q.put((p, code))
        threading.Thread(target=read, daemon=True).start()

    def find(self):
        if self.proc or self.sending or not self.games: return
        kind, game = KINDS[self.kind.get()], self.games[self.game.get()]; self.names = []; self.list.delete(0, "end"); self.bar.configure(mode="indeterminate"); self.bar.start(15); self.say("Looking in %s ... the first time in a game can take some minutes." % self.game.get()); self.sum_label.configure(text="")
        cmd = [str(self.base / "tools" / "bw_full_map_export.py"), "list", "--game", game] if kind == "maps" else [str(self.base / "tools" / "bw_asset_export.py"), "find", "--game", game, "--what", kind, "--text", self.text.get().strip()]
        if self.own(): cmd = [str(self.base / "tools" / "bw_any_game.py"), "find", "--game", game, "--what", kind, "--text", self.text.get().strip()]
        self._start(python() + ["-B"] + cmd, "find")

    def preview_batch(self):
        try:
            preview(self.batch, self.batch / "_converted/conversion.json")
        except (OSError, ValueError) as exc:
            self.say(V.redact(str(exc)))

    def load_bundle(self):
        from tkinter import filedialog
        root = self.base.resolve() / "exports/asset_bundles"
        folder = filedialog.askdirectory(parent=self, title="Choose a staged batch", initialdir=root)
        if not folder:
            return
        path = Path(folder).resolve()
        if path.parent != root or not (path / bundles.MANIFEST).is_file():
            self.say("Choose a completed batch in exports/asset_bundles.")
            return
        self.batch, self.folder = path, str(path)
        self.say("Loaded " + path.name + ". Send checks this batch before copying.")
        self.state()

    def send(self):
        if self.sending or self.proc or not self.batch:
            return
        batch = self.batch
        client = V.load_config(self.base).get("kronos_client_dir")
        if not client or not Path(client).is_dir():
            self.say("Set the Kronos handoff folder in Launcher Settings first.")
            return
        try:
            items = json.loads((batch / bundles.MANIFEST).read_text(encoding="utf8"))["items"]
            self.batch_label = f"{len(items)} items: " + ", ".join(str(i["name"])[:55] for i in items[:3])
        except (OSError, ValueError, TypeError, KeyError):
            self.say("Missing or invalid batch manifest.")
            return
        self.sending = True
        self.state()
        self.say("Checking the staged files and client folder...")
        def worker(dry):
            try:
                result = handoff.send_to_kronos(batch.name, batch, client, base=self.base, dry_run=dry)
            except Exception as exc:
                result = str(exc)
            self.q.put(("bundle", (dry, result, client)))
        self.send_worker = worker
        threading.Thread(target=worker, args=(True,), daemon=True).start()

    def sent(self, dry, result, client):
        if isinstance(result, str):
            self.say(V.redact(result))
        elif not result.ok:
            self.say(V.redact("; ".join(result.errors) or result.message))
        elif dry:
            items = self.batch_label
            prompt = f"{items}\nCopy {len(result.files_copied)} files ({handoff.format_bytes(result.total_bytes)}) from {self.batch.name} to {client}/blackwing_handoff?\nExisting slot backed up. This does not install playable assets."
            if messagebox.askyesno("Send staged assets", prompt, parent=self):
                self.say("Copying staged files...")
                threading.Thread(target=self.send_worker, args=(False,), daemon=True).start()
                return
            self.say("Cancelled. No client files changed.")
        else:
            self.say("Copied to blackwing_handoff/" + self.batch.name + ". Offline files only.")
        self.sending = False
        self.state()

    def export(self, stage=False):
        names = self.picked()
        if self.proc or self.sending or not names: return
        kind = KINDS[self.kind.get()]; self.warned = 0; self.folder = None; self.bar.configure(value=0); self.sum_label.configure(text="")
        self.pending = self.batch = None
        out = self.out
        if stage:
            try:
                out = bundles.reserve(self.base, V.load_config(self.base))
            except (ValueError, OSError) as exc:
                self.say(V.redact(str(exc)))
                self.state()
                return
            self.pending = (out, self.games[self.game.get()], kind, 1 if kind == "maps" and not self.own() else len(names))
        self._start(command(self.base, kind, self.games[self.game.get()], names, {k: v.get() for k, v in self.on.items()}, SIZES[self.size.get()] if self.on["textures"].get() else 1, out, self.own() is not None), "export")

    def stop(self):
        p = self.proc
        if p and p.poll() is None:
            if os.name == "nt": subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NOWIN)      # with the reader it started
            else: p.kill()
            self.asked = "stopped"

    def pump(self):
        try:
            for _ in range(2000):
                p, x = self.q.get_nowait()
                if p == "bundle": self.sent(*x); continue
                if p == "more": self.others(x); continue
                if p is self.proc: self.line(x) if isinstance(x, str) else self.done(x)
        except queue.Empty: pass
        self.after(100, self.pump)

    def line(self, s):
        k, _, rest = s.partition(" ")
        if k == "PROGRESS": n, _, t = rest.partition(" "); self.bar.configure(value=float(n) * 1000); self.say(t)
        elif k == "MAP" or k == "ITEM":
            n, _, t = rest.partition("\t")
            if k == "MAP" and self.text.get().strip().lower() not in (n + " " + t).lower(): return
            self.names.append(n); self.list.insert("end", n if k == "ITEM" else "%s   (%s)" % (t, n) if t and t != n else n)
        elif k == "WARN": self.warned += 1; self.last = rest
        elif k == "ERROR": self.last = rest
        elif k == "FOLDER": self.folder = rest
        elif k == "SUMMARY": self.sum_label.configure(text=rest)
        elif s.strip(): self.last = s.strip()

    def done(self, code):
        what, self.proc = self.asked, None; self.bar.stop(); self.bar.configure(mode="determinate", value=1000 if code == 0 and what in ("export", "convert") else 0)
        if what == "stopped": self.say("Stopped.")
        elif code: self.say("Not finished: %s" % (V.redact(self.last) or "error %s" % code))
        elif what == "find": self.say("%d found%s. Pick %s, then Export." % (len(self.names), "" if KINDS[self.kind.get()] == "maps" else " (Ctrl or Shift for more than one)", "one" if KINDS[self.kind.get()] == "maps" else "what you want") if self.names else "Nothing found. Try another part of the name.")
        elif self.pending and what == "export":
            self.folder = str(self.pending[0])
            self.state()
            self.say("Exported. Converting automatically for offline use...")
            self._start(python() + ["-B", str(self.base / "tools/bw_auto_port.py"), self.folder], "convert")
            return
        elif self.pending:
            self.batch = self.pending[0]
            self.folder = str(self.batch)
            self.say(f"Converted and staged {self.pending[3]} {self.pending[2]} in {self.batch.name}. Private files only, not installed." + (" Warning: " + V.redact(self.last) if self.warned else ""))
        else: self.say("Done. A copy for making things: not in BO7 yet, and private, because the art belongs to the game's maker." + ("  Note: " + V.redact(self.last) if self.warned else ""))
        self.state()

    def open_folder(self):
        if self.folder:
            r = V.open_path(self.folder)
            if isinstance(r, tuple) and not r[0]: self.say(str(r[1]))


def window(root, base=None, out=None, more=None):
    """the panel in its own window; a second click brings the first one back"""
    old = getattr(root, "_bw_export", None)
    if old is not None and old.winfo_exists(): old.deiconify(); old.lift(); old.panel.refresh() if old.panel.proc is None else None; return old
    w = tk.Toplevel(root); w.title("Export From a Game"); w.geometry("620x640"); w.minsize(480, 520); w.panel = ExportPanel(w, base, out, more); w.panel.pack(fill="both", expand=True, padx=8, pady=8); root._bw_export = w; return w


if __name__ == "__main__":
    r = tk.Tk(); r.title("Export From a Game"); r.geometry("620x640"); ExportPanel(r).pack(fill="both", expand=True, padx=8, pady=8); r.mainloop()
