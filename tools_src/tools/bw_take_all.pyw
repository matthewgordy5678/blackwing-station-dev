"""bw_take_all.pyw - Take Everything: every installed game, one button each. It asks the project's own exporters for every map, weapon, character, model, animation,
picture and sound and lets them write the copies. Read only for the games. It goes on where it stopped, waits while BO7 runs and stops before the drive is full.
  py -3.12 tools/bw_take_all.pyw                      the window
  py -3.12 tools/bw_take_all.pyw <game id> [--limit N] [--out DIR]    without a window (--limit: at most N things of each kind, for a test)"""
import json, os, queue, shutil, subprocess, sys, threading, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
for p in (str(HERE.parent), str(HERE)):
    if p not in sys.path: sys.path.insert(0, p)
import bw_export_panel as P
import bw_conversion_library as library

BASE = HERE.parent
ORDER = ("maps", "weapons", "characters", "models", "animations", "hud", "pictures", "sounds")
KEEP_FREE = 40 << 30                                   # bytes that stay free on the drive
OUT = Path("I:/Blackwing_Exports/everything") if Path("I:/").exists() else BASE / "exports" / "everything"
ON = {k: True for k, _t in P.MAP_BOXES + P.THING_BOXES}
NOWIN = P.NOWIN


def game_runs():
    try: t = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, errors="replace", timeout=30, creationflags=NOWIN).stdout.lower()
    except (OSError, subprocess.TimeoutExpired): return False
    return '"cod25' in t


def games():
    return [r for r in P.installed(BASE) if r["state"] in ("ready", "part")]


def kinds(row):
    w = [k for k in ORDER if k in row["what"]]
    return [k for k in w if not (k == "hud" and "pictures" in w)]      # all pictures holds the HUD ones


def find_cmd(row, what):
    py, t = P.python() + ["-B"], BASE / "tools"
    if row["reader"] == "own": return py + [str(t / "bw_any_game.py"), "find", "--game", row["id"], "--what", what]
    if what == "maps": return py + [str(t / "bw_full_map_export.py"), "list", "--game", row["id"]]
    return py + [str(t / "bw_asset_export.py"), "find", "--game", row["id"], "--what", what]


class Taker:
    def __init__(self, row, out=OUT, limit=0, tell=print):
        self.row, self.out, self.limit, self.tell, self.stopping, self.proc = row, Path(out) / row["id"], limit, tell, False, None
        self.book = self.out / "taken.json"
        try: self.done = json.loads(self.book.read_text(encoding="utf-8"))
        except (OSError, ValueError): self.done = {}

    def save(self):
        t = self.book.with_suffix(".tmp"); t.write_text(json.dumps(self.done, indent=1), encoding="utf-8"); os.replace(t, self.book)

    def stop(self):
        self.stopping = True
        p = self.proc
        if p and p.poll() is None: subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True, creationflags=NOWIN)

    def run(self, cmd):
        """-> (exit code, lines); the output goes to a file so that nothing can fill up and hang"""
        log = self.out / "last_step.log"
        with open(log, "w", encoding="utf-8") as f:
            self.proc = subprocess.Popen(cmd, cwd=BASE, stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT, env=dict(os.environ, PYTHONIOENCODING="utf-8", BW_TAKE_ALL="1"), creationflags=NOWIN)
            code = self.proc.wait()
        return code, log.read_text(encoding="utf-8", errors="replace").splitlines()

    def wait_for_room(self):
        """False = stop: asked to, or the drive is nearly full"""
        said = False
        while not self.stopping and game_runs():
            if not said: self.tell("Waiting while BO7 is open ..."); said = True
            time.sleep(15)
        if self.stopping: return False
        free = shutil.disk_usage(self.out).free
        if free < KEEP_FREE: self.tell("Stopped: only %d GB free on the drive of %s." % (free >> 30, self.out)); return False
        return True

    def convert_exports(self, selected=None):
        rows = library.read(self.out)
        counts = dict(Converted=0, Review=0, Failed=0, reused=0)
        reports = []
        for pattern in ("*/export_report.json", "*/*/export_report.json"):
            for path in sorted(self.out.glob(pattern)):
                if not any(x.endswith((".bak", ".new")) or x.startswith("_") for x in path.relative_to(self.out).parts):
                    if selected is not None:
                        try:
                            info = json.loads(path.read_text(encoding="utf-8-sig"))
                            if (info.get("what") or "maps") not in selected:
                                continue
                        except (ValueError, OSError, AttributeError):
                            continue
                    reports.append(path)
        issues = 0
        for i in range(0, len(reports), 20):
            if not self.wait_for_room():
                return None
            self.tell(f"Automatically converting exports {i+1}-{min(i+20, len(reports))} of {len(reports)}...")
            code, lines = self.run(P.python() + ["-B", str(HERE / "bw_auto_port.py"), "--take",
                                                str(self.out)] + [str(p) for p in reports[i:i+20]])
            pending = {p.relative_to(self.out).as_posix() for p in reports[i:i+20]}
            for line in lines:
                if not line.startswith("LIBRARY "):
                    continue
                row = json.loads(line[8:])
                if row["source"] not in pending:
                    continue
                pending.remove(row["source"])
                rows[row["source"]] = row
                counts[row["state"]] += 1
                counts["reused"] += int(row.get("reused", False))
            for key in pending:
                rows[key] = dict(source=key, state="Failed", item=Path(key).parent.name, kind="unknown",
                                 detail="Interrupted or incomplete. Resume conversions to retry.")
                counts["Failed"] += 1
            if self.stopping or (i//20) % 10 == 0 or i+20 >= len(reports):
                library.save(self.out, rows)
            if self.stopping:
                return None
            if code or pending:
                issues += 1
                self.tell(next((x for x in lines if x.startswith("ERROR ")), "Conversion failed"))
        self.stats = ("{Converted} converted, {Review} with notes, {Failed} failed, {reused} reused.".format(**counts))
        return issues

    def take(self, selected=None, resume=False):
        import blackwing_validate as validate
        import bw_game_mounts as mounts
        self.out = self.out.absolute()
        mounts.check_output(self.out.parent, self.out, validate.load_config(BASE))
        if any(part.lower() in ("steamapps", "cod25", "battle.net", "kronos", "zm_bo7_publish") for part in self.out.parts):
            raise ValueError("Select an output folder outside the game and publish folders.")
        self.out.mkdir(parents=True, exist_ok=True); failed = 0
        if resume:
            issues = self.convert_exports()
            return "Stopped." if issues is None else self.stats
        for what in (kinds(self.row) if selected is None else [k for k in ORDER if k in selected and k in self.row["what"]]):
            if not self.wait_for_room(): return "Stopped. Press Take Everything again to go on."
            self.tell("%s: looking for %s ..." % (self.row["name"], what))
            code, lines = self.run(find_cmd(self.row, what))
            names = [ln.split(" ", 1)[1].split("\t")[0] for ln in lines if ln.startswith(("ITEM ", "MAP "))]
            if code or not names:
                why = next((ln[6:] for ln in lines if ln.startswith("ERROR ")), "nothing found" if not code else "error %s" % code)
                failed += int(bool(code))
                self.tell("%s: %s: %s" % (self.row["name"], what, why)); continue
            have = set(self.done.get(what, []))
            todo = [n for n in names if n not in have][: self.limit or None]
            step = 1 if what == "maps" else 20
            for i in range(0, len(todo), step):
                if not self.wait_for_room(): return "Stopped. Press Take Everything again to go on."
                part = todo[i:i + step]
                self.tell("%s: %s %d of %d" % (self.row["name"], what, len(have) + i + len(part), len(names)))
                code, lines = self.run(P.command(BASE, what, self.row["id"], part, ON, 1, self.out, self.row["reader"] == "own"))
                if self.stopping: return "Stopped. Press Take Everything again to go on."
                good = part if not code else []
                if code and len(part) > 1:                             # one bad thing must not hold back the others
                    for n in part:
                        if not self.wait_for_room(): break
                        if not self.run(P.command(BASE, what, self.row["id"], [n], ON, 1, self.out, self.row["reader"] == "own"))[0]: good.append(n)
                failed += len(part) - len(good)                        # not written down: tried again next time
                if good: self.done.setdefault(what, []).extend(good); self.save()
        issues = self.convert_exports(selected)
        if issues is None:
            return "Stopped. Press Take Everything again to resume."
        return (f"{self.row['name']}: exports and automatic conversion finished in {self.out}. "
                f"{failed} export failures, {issues} conversion batches need review. {self.stats} Offline only.")


def window(first=""):
    import tkinter as tk
    from tkinter import messagebox, ttk
    root = tk.Tk(); root.title("Take Everything"); root.geometry("820x640"); q = queue.Queue(); now = [None]
    tk.Label(root, text="Your installed games. Export and automatically convert supported assets. Offline only.\nCopies go to %s. A big game can take many hours and hundreds of GB." % OUT,
             justify="left", wraplength=780).pack(anchor="w", padx=12, pady=8)
    status = tk.Label(root, text="Looking at your games ...", anchor="w", justify="left", wraplength=780, font=("Segoe UI", 10, "bold")); status.pack(side="bottom", fill="x", padx=12, pady=8)
    stop = ttk.Button(root, text="Stop", state="disabled", command=lambda: now[0] and now[0].stop()); stop.pack(side="bottom", anchor="e", padx=12)
    canvas = tk.Canvas(root, highlightthickness=0); bar = ttk.Scrollbar(root, orient="vertical", command=canvas.yview); inner = ttk.Frame(canvas)
    inner.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all"))); canvas.create_window((0, 0), window=inner, anchor="nw"); canvas.configure(yscrollcommand=bar.set)
    bar.pack(side="right", fill="y"); canvas.pack(fill="both", expand=True, padx=12); root.bind_all("<MouseWheel>", lambda e: canvas.yview_scroll(-e.delta // 120, "units"))
    buttons = []

    def start(row, ask=True, selected=None, resume=False):
        if now[0] is not None:
            return
        free = shutil.disk_usage(OUT.anchor).free >> 30
        if ask and selected is None and not resume and not messagebox.askokcancel("Take Everything", "Take everything from %s?\n\n%d GB are free. It stops by itself when %d GB are left." % (row["name"], free, KEEP_FREE >> 30), parent=root): return
        now[0] = t = Taker(row, tell=lambda s: q.put(("say", s)))
        for b in buttons: b.state(["disabled"])
        stop.state(["!disabled"])

        def work():
            try: q.put(("end", t.take(selected, resume)))
            except Exception as e:  # noqa: BLE001 - shown in the window
                q.put(("end", "Stopped: %s" % e))
        threading.Thread(target=work, daemon=True).start()

    def choose(row):
        win = tk.Toplevel(root)
        win.title("Choose categories | " + row["name"])
        win.transient(root)
        win.grab_set()
        ttk.Label(win, text="Export and convert selected categories", padding=12).pack()
        toggles = {}
        for label, key in P.KINDS.items():
            if key in row["what"]:
                toggles[key] = tk.BooleanVar(win, False)
                ttk.Checkbutton(win, text=label, variable=toggles[key]).pack(anchor="w", padx=14, pady=3)

        def begin():
            selected = {k for k, var in toggles.items() if var.get()}
            if not selected:
                return
            win.destroy()
            start(row, selected=selected)
        ttk.Button(win, text="Export + Auto Convert", command=begin).pack(pady=12)

    def show(rows):
        for i, r in enumerate(rows):
            frame = ttk.Frame(inner, padding=(6, 8))
            frame.grid(row=i, column=0, sticky="ew")
            ttk.Label(frame, text=r["name"], font=("Segoe UI", 11, "bold")).pack(anchor="w")
            ttk.Label(frame, text=", ".join(r["what"]) + ("   " + r["why"] if r["why"] else ""), wraplength=700).pack(anchor="w")
            for label, fn in (("Take Everything", lambda r=r: start(r)),
                              ("Choose categories...", lambda r=r: choose(r)),
                              ("Resume conversions", lambda r=r: start(r, resume=True)),
                              ("Results", lambda r=r: library.window(root, OUT / r["id"], r["name"]))):
                button = ttk.Button(frame, text=label, command=fn)
                button.pack(side="left", padx=(0, 6), pady=4)
                if label != "Results":
                    buttons.append(button)
        go = next((r for r in rows if r["id"] == first), None)
        if go: start(go, ask=False); return                       # the click in the launcher was the one click
        status.configure(text="%d games can be read." % len(rows) if rows else "No installed game was found that can be read.")

    def pump():
        try:
            while True:
                k, x = q.get_nowait()
                if k == "games": show(x)
                else:
                    status.configure(text=x)
                    if k == "end":
                        now[0] = None; stop.state(["disabled"])
                        for b in buttons: b.state(["!disabled"])
        except queue.Empty: pass
        root.after(200, pump)

    def close():
        if now[0] is None: root.destroy(); return
        if messagebox.askokcancel("Take Everything", "It is still working. Stop and close? It goes on from here next time.", parent=root): now[0].stop(); root.destroy()

    root.protocol("WM_DELETE_WINDOW", close); threading.Thread(target=lambda: q.put(("games", games())), daemon=True).start(); pump(); root.mainloop()


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a or a[0] == "--start": window(a[1] if len(a) > 1 else ""); sys.exit(0)
    opt = lambda k, d: a[a.index(k) + 1] if k in a else d
    row = next((r for r in games() if r["id"] == a[0]), None)
    if not row: sys.exit("No installed game with the id %r. Ids: %s" % (a[0], ", ".join(r["id"] for r in games())))
    print(Taker(row, opt("--out", OUT), int(opt("--limit", 0))).take())
