"""bw_take_all.pyw - Take Everything: every installed game, one button each. It asks the project's own exporters for every map, weapon, character, model, animation,
picture and sound, lets them write the copies and converts each copy right away. Read only for the games. Several helpers work side by side at low priority, as many as the free
RAM allows. They all stand still while BO7 is open. It goes on where it stopped and stops before a drive is full.
  py -3.12 tools/bw_take_all.pyw                      the window
  py -3.12 tools/bw_take_all.pyw <game id> [--limit N] [--what maps,sounds] [--out DIR]    without a window (--limit: at most N things of each kind, for a test)"""
import hashlib, json, os, queue, shutil, subprocess, sys, tempfile, threading, time
from concurrent.futures import ThreadPoolExecutor, wait
from pathlib import Path

HERE = Path(__file__).resolve().parent
for p in (str(HERE.parent), str(HERE)):
    if p not in sys.path: sys.path.insert(0, p)
import bw_export_panel as P
import bw_conversion_library as library
import bw_procs
from bw_copy_queue import CopyQueue, run_exclusive

BASE = HERE.parent
ORDER = ("maps", "weapons", "characters", "models", "animations", "hud", "pictures", "sounds")
KEEP_FREE = 40 << 30                                   # bytes that stay free on the drive
SCRATCH_FREE = 12 << 30                                # and on the drives where the helpers put things for a moment
OUT = Path("I:/Blackwing_Exports/everything") if Path("I:/").exists() else BASE / "exports" / "everything"
ON = {k: True for k, _t in P.MAP_BOXES + P.THING_BOXES}
NOWIN = P.NOWIN
GB = 1 << 30
#       things of one reading, readers side by side, RAM of one reader; things of one conversion
PLAN = {"maps": (1, 5, 4 * GB, 1), "weapons": (10, 3, 2 * GB, 10), "characters": (30, 3, 2 * GB, 30), "models": (80, 3, 2 * GB, 80), "animations": (400, 2, GB, 200),
        "hud": (150, 3, 2 * GB, 150), "pictures": (150, 3, 2 * GB, 150), "sounds": (400, 2, GB, 200)}
LEAVE = 4 * GB                                         # RAM that stays free for the owner when another helper starts
CONVERTERS, CONVERTER = 2, 3 * GB                       # side by side, RAM of one: each has some helpers of its own (bw_auto_port.helpers)
LINE = 26000                                           # letters of one command line
QUIET = {"maps": 3600}; SLOW = 900                     # seconds without a word: a helper that is stuck is ended and its work done again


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
    return py + [str(t / "bw_asset_export.py"), "find", "--game", row["id"], "--what", what, "--reading-order"]      # what lies in one game file comes together: one reading


def as_weapon(row):
    """-> what turns the name of a model into the name of its weapon"""
    if row["reader"] == "own": return lambda n: n
    import bw_asset_export; return bw_asset_export.stem


def converter_version():
    """another one when the converter changes: what failed before is tried again then"""
    f = [HERE / "bw_auto_port.py", HERE / "mp_to_zm.py", *sorted((HERE / "bw_port").glob("*.py"))]
    return hashlib.sha1(repr([(x.name, x.stat().st_size, x.stat().st_mtime_ns) for x in f if x.is_file()]).encode()).hexdigest()[:12]


def scratch():
    """the folders where the helpers put things for a moment"""
    try: import prop_match; return [Path(prop_match.GW_OUT), Path(tempfile.gettempdir())]
    except Exception: return [Path(tempfile.gettempdir())]  # noqa: BLE001 - no GrayWolf on this PC


def stage_extinction(base, rows):
    """Attach existing Blackwing mode rules to verified Ghosts exports, offline only."""
    import mode_extinction as mode
    import bw_game_mounts as mounts
    import blackwing_validate as validate
    base = Path(base).resolve()
    config = validate.load_config(BASE)
    target = base / "_modes" / "extinction.json"
    mounts.check_output(base, target, config)
    template = json.loads((BASE / "data/modes/modes.json").read_text(encoding="utf-8"))
    card = next((m for m in template["modes"] if m["id"] == "extinction"), None)
    if not card:
        raise ValueError("Missing Extinction mode definition")
    maps, assets = {}, {}
    for path in sorted((BASE / "data/extinction/points").glob("mp_alien_*.json")):
        profile = mode.resolve_map(path.stem, map_profile="ghosts_native")
        if profile.get("ok") and profile.get("checked_floor") and not profile.get("sample"):
            maps[path.stem] = profile
    if not maps:
        raise ValueError("No checked Ghosts map points")
    for source, row in rows.items():
        name = str(row.get("item", ""))
        if row.get("kind") != "models" or not name.startswith("alien_") or row.get("state") != "Converted":
            continue
        report = (base / source).resolve()
        model = (base / (row.get("output") or "")).resolve()
        if not all(p.is_relative_to(base) and p.is_file() for p in (report, model)):
            continue
        if model.suffix.lower() != ".cast" or not model.stat().st_size:
            continue
        doc = json.loads(report.read_text(encoding="utf-8-sig"))
        if doc.get("game") == "ghosts" and doc.get("thing") == name and doc.get("what") == "models":
            with model.open("rb") as handle:
                digest = hashlib.file_digest(handle, "sha256").hexdigest()
            assets[name] = dict(output=model.relative_to(base).as_posix(), counts=doc.get("counts", {}),
                                sha256=digest)
    mounts._write_json(target, dict(offline_only=True, runtime_verified=False, mode=card,
        maps=maps, enemy_roles=mode.CRYPTID_TIERS, alien_model_candidates=assets,
        notes="Map points and model files only. Enemy bindings, animations and AI unverified."))
    return f" Extinction: {len(maps)} map profiles, {len(assets)} alien model candidates. Offline only."


class Taker:
    def __init__(self, row, out=OUT, limit=0, tell=print):
        self.row, self.out, self.limit, self.tell, self.stopping = row, Path(out) / row["id"], limit, tell, False
        self.progress = lambda *args: None
        self.group, self.lock, self.held, self.full, self.asked, self.stats = bw_procs.Group(), threading.RLock(), False, "", 0, ""
        self.book = self.out / "taken.json"
        try: self.done = json.loads(self.book.read_text(encoding="utf-8"))
        except (OSError, ValueError): self.done = {}
        self.rows, self.counts, self.issues, self.saved, self.version, self.bad = {}, dict(Converted=0, Review=0, Failed=0, reused=0), 0, time.monotonic(), converter_version(), {}
        self.working, self.started = {}, {}                          # helpers of each kind that run now, when the last one started
        self.now, self.sizes = "", [0, 0]                           # what is being taken, conversions done / asked for

    def update_progress(self, phase, done, total, start):
        elapsed = time.monotonic() - start
        eta = int(elapsed * max(0,total-done) / done) if done else None
        self.progress(phase, done, total, eta)

    def say(self, text=None):
        """one line: what is taken now and how far the converting is"""
        self.now = self.now if text is None else text; done, asked = self.sizes
        self.tell(self.now + (("   |   " if self.now else "") + "converted %s of %s" % (format(done, ","), format(asked, ",")) if asked else ""))

    def save(self, every=False):
        """every = the library too: it is large, so only once a minute"""
        with self.lock:
            self.out.mkdir(parents=True, exist_ok=True); t = self.book.with_suffix(".tmp"); t.write_text(json.dumps(self.done, indent=1), encoding="utf-8"); os.replace(t, self.book)
            if every or time.monotonic() - self.saved > 60:
                if self.rows: library.save(self.out, self.rows)
                self.saved = time.monotonic()

    def stop(self):
        self.stopping = True; self.group.stop()

    def run(self, cmd, kind=None):
        """-> (exit code, lines)"""
        return self.group.run(cmd, quiet=QUIET.get(kind, SLOW), cwd=BASE, env=dict(os.environ, PYTHONIOENCODING="utf-8", BW_TAKE_ALL="1"))

    # ---- room: BO7 comes first, and no drive gets full
    def bo7(self):
        """asks at most every few seconds; the watcher asks too"""
        with self.lock:
            if time.monotonic() - self.asked > 5: self.held = game_runs(); self.asked = time.monotonic()
            return self.held

    def watch(self, end):
        """beside the work: BO7 opens -> all helpers stand still at once; it closes -> they go on where they were"""
        still = False
        while not end.wait(6):
            on = self.bo7()
            if on and not still: still = True; self.group.hold(); self.tell("Waiting while BO7 is open ...")
            elif still and not on: still = False; self.group.go(); self.say()
        if still: self.group.go()

    def wait_for_room(self):
        """False = stop: asked to, or a drive is nearly full"""
        said = False
        while not self.stopping and self.bo7():
            if not said: self.tell("Waiting while BO7 is open ..."); said = True
            time.sleep(3)
        if self.stopping or self.full: return False
        free = shutil.disk_usage(self.out).free
        if free < KEEP_FREE: self.full = "Stopped: only %d GB free on the drive of %s." % (free >> 30, self.out)
        for d in scratch():
            try: free = shutil.disk_usage(d if d.exists() else d.anchor).free
            except OSError: continue
            if free < SCRATCH_FREE and not self.full: self.full = "Stopped: only %d GB free on drive %s, where the readers put their files." % (free >> 30, d.anchor)
        if self.full: self.tell(self.full)
        return not self.full

    def wait_for_memory(self, need, kind=None):
        """asked again before every helper, so a run that starts while the RAM is full gets faster when it is free again. The first helper of a kind never waits.
        Two never start at the same moment (maps: 45 seconds apart), so that the RAM of the one before is already counted"""
        while not self.stopping:
            with self.lock:
                now = time.monotonic(); alone = not self.working.get(kind); calm = now - self.started.get(kind, -1e9) >= (45 if kind == "maps" else 1)
                if alone or calm and bw_procs.free_memory() >= need + LEAVE: self.working[kind] = self.working.get(kind, 0) + 1; self.started[kind] = now; return
            time.sleep(.5)
        with self.lock: self.working[kind] = self.working.get(kind, 0) + 1

    def ended(self, kind):
        with self.lock: self.working[kind] -= 1

    # ---- converting, beside the taking
    def converted(self, path):
        """an earlier run did this report already: nothing changed and the result is there"""
        row = self.rows.get(path.relative_to(self.out).as_posix())
        try: q = path.stat(); same = bool(row) and row.get("stamp") == [q.st_size, q.st_mtime_ns]
        except OSError: return True                                  # the export is gone
        if not same: return False
        return row.get("tool") == self.version if row.get("state") == "Failed" else bool(row.get("output")) and (self.out / row["output"]).is_file()

    def convert(self, reports, pool, what=None):
        """gives reports to the converters -> the running jobs. what: the kind of all of them"""
        groups = {}
        for q in reports: groups.setdefault(what or self.kind_of(q) or "maps", []).append(q)
        jobs = []
        for k, qs in groups.items():
            most, parts = PLAN.get(k, PLAN["maps"])[3], []; self.sizes[1] += len(qs)
            for q in qs:
                if not parts or len(parts[-1]) >= most or sum(len(str(x)) + 3 for x in parts[-1]) > LINE: parts.append([])
                parts[-1].append(q)
            jobs += [pool[k == "maps"].submit(self._convert, part, k) for part in parts]
        return jobs

    def _convert(self, reports, kind):
        if not self.wait_for_room(): return
        pending = {p.relative_to(self.out).as_posix(): p for p in reports}
        stamps = {k: [q.stat().st_size, q.stat().st_mtime_ns] for k, q in pending.items() if q.is_file()}
        team = "convert maps" if kind == "maps" else "convert"; self.wait_for_memory(CONVERTER, team)
        try: code, lines = self.run(P.python() + ["-B", str(HERE / "bw_auto_port.py"), "--take", str(self.out)] + [str(p) for p in reports], kind)
        finally: self.ended(team)
        if self.stopping: return
        with self.lock:
            for line in lines:
                if not line.startswith("LIBRARY "): continue
                row = json.loads(line[8:])
                if row["source"] not in pending: continue
                del pending[row["source"]]; self.rows[row["source"]] = dict(row, stamp=stamps.get(row["source"]), tool=self.version)
                self.counts[row["state"]] += 1; self.counts["reused"] += int(row.get("reused", False)); self.sizes[0] += 1
            gone = {p.relative_to(self.out).as_posix() for p in reports} - (set(pending) if len(reports) > 1 else set())
            if "_open" in self.done: self.done["_open"] = [q for q in self.done["_open"] if q not in gone]
        if pending and len(reports) > 1:                             # it stopped on one: that one alone, then the others
            left = list(pending.values()); self._convert(left[:1], kind); return self._convert(left[1:], kind) if left[1:] else None
        with self.lock:
            for key in pending:
                self.rows[key] = dict(source=key, state="Failed", item=Path(key).parent.name, kind="unknown", detail="Interrupted or incomplete. Resume conversions to retry.")
                self.counts["Failed"] += 1; self.sizes[0] += 1
            if code or pending: self.issues += 1
            self.save()
        self.say()

    def kind_of(self, path):
        row = self.rows.get(path.relative_to(self.out).as_posix())
        if row and row.get("kind") in PLAN: return row["kind"]
        try: return json.loads(path.read_text(encoding="utf-8-sig")).get("what") or "maps"
        except (ValueError, OSError, AttributeError): return None

    def reports(self):
        """every export of this game's folder"""
        return [p for pattern in ("*/export_report.json", "*/*/export_report.json") for p in sorted(self.out.glob(pattern))
                if not any(x.endswith((".bak", ".new")) or x.startswith("_") for x in p.relative_to(self.out).parts)]

    def convert_exports(self, selected=None):
        """Resume conversions: looks at every export again. -> how many need review, None = stopped"""
        self.tell("Looking at the exports ..."); todo = [p for p in self.reports() if selected is None or self.kind_of(p) in selected]; start = time.monotonic(); self.sizes = [0, 0]
        with self.converters() as pool:
            jobs = self.convert(todo, pool)
            while jobs:
                _q, jobs = wait(jobs, timeout=2); jobs = list(jobs); self.update_progress("Conversion", self.sizes[0], len(todo), start)
        return self.finish()

    def converters(self):
        """two teams, so that a map, which takes minutes, never blocks the small things: pool[False] small things, pool[True] maps"""
        class Pool(dict):
            def __enter__(q): return q
            def __exit__(q, *e): [x.shutdown(wait=True) for x in q.values()]
        return Pool({k: ThreadPoolExecutor(CONVERTERS) for k in (False, True)})

    def finish(self):
        self.stats = "{Converted} converted, {Review} with notes, {Failed} failed, {reused} reused.".format(**self.counts)
        self.save(True)
        if self.stopping or self.full:
            return None
        if self.row["id"] == "ghosts":
            try:
                self.stats += stage_extinction(self.out, self.rows)
            except (ImportError, OSError, ValueError, KeyError, TypeError) as exc:
                self.stats += f" Extinction incomplete: {exc}"
                self.issues += 1
        return self.issues

    # ---- taking
    def came_already(self, names):
        """models that came as a weapon or a character and could be converted: not a second time. A head or a shoe of the characters list is no whole character, so it comes as a model too"""
        with self.lock: good = {(r.get("kind"), str(r.get("item")).lower()) for r in self.rows.values() if r.get("state") in ("Converted", "Review")}
        if not any(k in ("weapons", "characters") for k, _n in good): return set()
        gun = as_weapon(self.row); return {n for n in names if ("characters", n.lower()) in good or ("weapons", gun(n).lower()) in good}

    def part(self, what, names):
        """one reading -> (what came: {name: folder}, what did not: {name: why})"""
        if not self.wait_for_room(): return {}, {}
        self.wait_for_memory(PLAN[what][2], what)
        try: done, bad, lines, code = self._part(what, names)
        finally: self.ended(what)
        if self.stopping: return done, {}
        left = [n for n in names if n not in done and n not in bad]
        if left and len(names) > 1:                                  # the helper itself fell over: smaller parts, so that one bad thing does not hold back the others
            h = max(1, len(left) // 2)
            for some in (left[:h], left[h:]):
                if some: a, b = self.part(what, some); done.update(a); bad.update(b)
        elif left: bad[left[0]] = next((x[6:] for x in reversed(lines) if x.startswith("ERROR ")), "the reader stopped (%s)" % code)
        return done, bad

    def _part(self, what, names):
        """the helper itself -> what came, what did not, its lines, its exit code"""
        own = self.row["reader"] == "own"; done, bad = {}, {}
        if what == "maps" and not own:
            code, lines = self.run(P.command(BASE, what, self.row["id"], names, ON, 1, self.out), what); home = next((x[7:] for x in lines if x.startswith("FOLDER ")), None)
            if home and not code: done[names[0]] = home
        else:
            fd, lst = tempfile.mkstemp(prefix="bw_names_", suffix=".txt")
            with os.fdopen(fd, "w", encoding="utf-8") as f: f.write("\n".join(names))
            try: code, lines = self.run(P.command(BASE, what, self.row["id"], [], ON, 1, self.out, own) + ["--names-file", lst, "--keep-going"], what)
            finally: Path(lst).unlink(missing_ok=True)
            for x in lines:
                if x.startswith("DONE "): n, _t, d = x[5:].partition("\t"); done[n] = d
                elif x.startswith("FAILED "): n, _t, d = x[7:].partition("\t"); bad[n] = d
        return done, bad, lines, code

    def take(self, selected=None, resume=False):
        import blackwing_validate as validate
        import bw_game_mounts as mounts
        self.out = self.out.absolute()
        mounts.check_output(self.out.parent, self.out, validate.load_config(BASE))
        if any(part.lower() in ("steamapps", "cod25", "battle.net", "kronos", "zm_bo7_publish") for part in self.out.parts):
            raise ValueError("Select an output folder outside the game and publish folders.")
        self.out.mkdir(parents=True, exist_ok=True); self.rows = library.read(self.out); self.counts = dict.fromkeys(self.counts, 0); self.issues, self.sizes, self.full = 0, [0, 0], ""
        end = threading.Event(); watcher = threading.Thread(target=self.watch, args=(end,), daemon=True); watcher.start()
        try:
            if resume: return self.full or "Stopped." if self.convert_exports() is None else self.stats
            return self._take(selected)
        finally: end.set(); watcher.join()

    def _take(self, selected):
        failed, jobs, stopped = 0, [], "Stopped. Press Take Everything again to go on."
        if not self.wait_for_room(): return self.full or stopped
        with self.converters() as pool:
            # what an earlier run took but did not convert, and what failed with an older converter
            old = [self.out / q for q in self.done["_open"]] + [self.out / k for k, r in self.rows.items() if r.get("state") == "Failed"] if "_open" in self.done else self.reports(); self.done.setdefault("_open", [])
            old = [p for p in dict.fromkeys(old) if p.is_file() and not self.converted(p) and (selected is None or self.kind_of(p) in selected)]; jobs += self.convert(old, pool)
            for what in (kinds(self.row) if selected is None else [k for k in ORDER if k in selected and k in self.row["what"]]):
                if not self.wait_for_room(): break
                self.say("%s: looking for %s ..." % (self.row["name"], what)); code, lines = self.run(find_cmd(self.row, what))
                names = [ln.split(" ", 1)[1].split("\t")[0] for ln in lines if ln.startswith(("ITEM ", "MAP "))]
                if code or not names:
                    why = next((ln[6:] for ln in lines if ln.startswith("ERROR ")), "nothing found" if not code else "error %s" % code)
                    failed += int(bool(code)); self.tell("%s: %s: %s" % (self.row["name"], what, why)); continue
                have = set(self.done.get(what, [])); skip = set()
                if what == "models": skip = self.came_already(names)
                todo = [n for n in names if n not in have and n not in skip][: self.limit or None]; step, most = PLAN[what][:2]; start, total, here = time.monotonic(), len(todo), len(names) - len(todo) if not self.limit else 0
                self.update_progress(what, 0, total, start); n = 0
                with ThreadPoolExecutor(max(1, min(most, (os.cpu_count() or 4) * 3 // 5))) as readers:
                    parts = {readers.submit(self.part, what, todo[i:i + step]): len(todo[i:i + step]) for i in range(0, total, step)}
                    self.say("%s: %s, %s to take" % (self.row["name"], what, format(total, ",")))
                    while parts:
                        ready, _q = wait(parts, return_when="FIRST_COMPLETED")
                        for q in ready:
                            n += parts.pop(q); good, bad = q.result(); failed += len(bad)      # what failed is not written down: tried again next time
                            fresh = [Path(d) / "export_report.json" for d in good.values()]
                            with self.lock:
                                if bad: self.bad.setdefault(what, {}).update(bad)
                                if good: self.done.setdefault(what, []).extend(good); self.done["_open"].extend(p.relative_to(self.out).as_posix() for p in fresh); self.save()
                            jobs += self.convert(fresh, pool, what); self.update_progress(what, n, total, start); self.say("%s: %s %s of %s" % (self.row["name"], what, format(here + n, ","), format(here + total, ",")))
                if self.stopping or self.full: break
            start, first = time.monotonic(), self.sizes[0]; self.say("" if not self.stopping else None)
            while jobs:
                _q, jobs = wait(jobs, timeout=2); jobs = list(jobs); self.update_progress("Conversion", self.sizes[0] - first, max(1, self.sizes[1] - first), start)
        self.write_bad(); issues = self.finish()
        if issues is None: return self.full or "Stopped. Press Take Everything again to resume."
        return (f"{self.row['name']}: exports and automatic conversion finished in {self.out}. "
                f"{failed} export failures, {issues} conversion batches need review. {self.stats} Offline only.")

    def write_bad(self):
        """what did not come out this time and why, for the owner to read"""
        f = self.out / "not_taken.txt"
        if self.bad: f.write_text("\n".join("%s\t%s\t%s" % (k, n, why) for k, q in self.bad.items() for n, why in sorted(q.items())) + "\n", encoding="utf-8")
        elif not self.stopping: f.unlink(missing_ok=True)


def window(first=""):
    import tkinter as tk
    from tkinter import messagebox, ttk
    root = tk.Tk(); root.title("Take Everything"); root.geometry("820x640"); q = queue.Queue(); now = [None]
    tk.Label(root, text="Your installed games. Export and automatically convert supported assets. Offline only.\nCopies go to %s. A big game can take many hours and hundreds of GB." % OUT,
             justify="left", wraplength=780).pack(anchor="w", padx=12, pady=8)
    def import_mode():
        try:
            subprocess.Popen(P.python() + ["-B", str(HERE / "mode_maker.pyw")],
                             cwd=BASE, env=dict(os.environ, BW_IMPORT_MODE_DIALOG="1"), creationflags=NOWIN)
        except OSError as exc:
            messagebox.showerror("Mode Maker", str(exc), parent=root)

    modes = ttk.Frame(root)
    modes.pack(fill="x", padx=12)
    ttk.Button(modes, text="Import Game Mode", command=import_mode).pack(side="left")
    ttk.Label(modes, text="  Any game  |  JSON, INI or CFG rules  |  Review in Mode Maker").pack(side="left")
    status = tk.Label(root, text="Looking at your games ...", anchor="w", justify="left", wraplength=780, font=("Segoe UI", 10, "bold")); status.pack(side="bottom", fill="x", padx=12, pady=8)
    stop = ttk.Button(root, text="Stop", state="disabled", command=lambda: now[0] and now[0].stop()); stop.pack(side="bottom", anchor="e", padx=12)
    meter = ttk.Progressbar(root, maximum=100)
    meter.pack(side="bottom",fill="x",padx=12)
    timing = ttk.Label(root)
    timing.pack(side="bottom",fill="x",padx=12)
    canvas = tk.Canvas(root, highlightthickness=0); bar = ttk.Scrollbar(root, orient="vertical", command=canvas.yview); inner = ttk.Frame(canvas)
    inner.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all"))); canvas.create_window((0, 0), window=inner, anchor="nw"); canvas.configure(yscrollcommand=bar.set)
    bar.pack(side="right", fill="y"); canvas.pack(fill="both", expand=True, padx=12); root.bind_all("<MouseWheel>", lambda e: canvas.yview_scroll(-e.delta // 120, "units"))
    buttons = []

    def start(row, ask=True, selected=None, resume=False):
        if now[0] is not None:
            return
        free = shutil.disk_usage(OUT.anchor).free >> 30
        if ask and selected is None and not resume and not messagebox.askokcancel("Take Everything", "Take everything from %s?\n\n%d GB are free. It stops by itself when %d GB are left." % (row["name"], free, KEEP_FREE >> 30), parent=root): return
        tell = lambda s: q.put(("say", s))
        now[0] = t = CopyQueue(row, tell, Taker, kinds) if isinstance(row, list) else Taker(row, tell=tell)
        meter.configure(value=0)
        timing.configure(text="Checking available content...")
        t.progress = lambda *args: q.put(("progress",args))
        for b in buttons: b.state(["disabled"])
        stop.state(["!disabled"])

        def work():
            try: q.put(("end", run_exclusive(t, selected, resume)))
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
        if first == "--all-games":
            root.title("Copy & Paste All Games | Offline library")
            start(rows, ask=False)
            return
        go = next((r for r in rows if r["id"] == first), None)
        if go: start(go, ask=False); return                       # the click in the launcher was the one click
        status.configure(text="%d games can be read." % len(rows) if rows else "No installed game was found that can be read.")

    def pump():
        try:
            while True:
                k, x = q.get_nowait()
                if k == "games": show(x)
                elif k == "progress":
                    phase, n, total, seconds = x
                    meter.configure(value=100*n/max(1,total))
                    eta = "estimating..." if seconds is None else f"~{seconds//60}m {seconds%60}s remaining"
                    timing.configure(text=f"{phase}: {n:,}/{total:,}   {eta}")
                else:
                    status.configure(text=x)
                    if k == "end":
                        timing.configure(text="")
                        if isinstance(now[0], CopyQueue) and now[0].results:
                            report = tk.Toplevel(root)
                            report.title("Copy & Paste results | Offline library")
                            from tkinter.scrolledtext import ScrolledText
                            view = ScrolledText(report, width=88, height=22, wrap="word")
                            view.pack(fill="both", expand=True)
                            for name, result in now[0].results:
                                view.insert("end", f"{name}\n{result}\n\n")
                            view.configure(state="disabled")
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
    print(run_exclusive(Taker(row, opt("--out", OUT), int(opt("--limit", 0)), lambda t: print(time.strftime("%H:%M:%S"), t, flush=True)), set(opt("--what", "").split(",")) if "--what" in a else None, False))
