"""Blackwing Character Studio: operators, zombies, classes, voices and teammates in one window.

    Start          one button puts everything in: your operator and the zombies' characters. Below it: is everything ready, and what did the last match do
    New characters a model file becomes a hero: add it, say who wears it, press the same one button
    My operator    every hero of the OPERATORS page: click the one you want to play. The same one button is here too
    Voices         who speaks with an own voice, every line to read and to hear. They go in with the same button
    My characters  every character that is loaded; one click and the zombies wear it (or not)
    All tools      the single tools, each opens as a page of this window (bw_studio_host.py)
The one button is bw_one_button.py, the operators are bw_my_operator.py, the new ones bw_new_characters.py, and who wears them bw_new_wish.py, the voices bw_hero_voices.py. The facts come from bw_characters.py, the writing of the zombies is done by the Enemy Maker's own build (enemy_build.py): same checks, same backup."""
import os
import queue
import subprocess
import sys
import threading

if __name__ == "__main__":
    try:
        import bw_paths
        __file__ = bw_paths.real_file(__file__)     # in an EXE: the project's folder, not the temporary one
    except Exception:  # noqa: BLE001 - it also works without it
        pass
HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
if __name__ == "__main__":
    import bw_real_python
    bw_real_python.ensure(__file__)
    try:
        import bw_ui
        bw_ui.install("Character Studio")
    except Exception:  # noqa: BLE001 - said in main()
        pass
import tkinter as tk  # noqa: E402

import bw_studio_host as H  # noqa: E402
import bw_ui as U  # noqa: E402
from bw_studio_host import sign  # noqa: E402

WRITERS = {"enemy_maker", "round_maker"}                                 # these write the same script
GROUPS = [
    ("Operators", "who you play, in the lobby and in the match", [
        ("character_maker", "Character Maker", "Names, eras, portraits, perks and outfits", 0xE77B, "hero operator skin body"),
        ("voice_maker", "Voice Maker", "Voice lines for every operator", 0xE720, "sound speak"),
        ("movement_tool", "Movement", "Transfer animation clips or match a whole cast with All enemies", 0xE805, "animation walk run anim enemy friendly copy paste bvh fbx"),
        ("cross_porter", "Cross-Game Porter", "Characters and guns from one COD to another", 0xE895, "weapon port waw"),
        ("bw_universal_port", "Universal Port", "A character, gun or map of any game into one BO7 folder", 0xE898,
         "unreal unity source blender lego gltf fbx obj cast greyhound"),
        ("bw_unit_readiness", "Ready or Not", "What a character or gun still needs", 0xE9D5, "readiness missing"),
    ]),
    ("Zombies", "how they look, what they do, how many come", [
        ("enemy_maker", "Enemy Maker", "Zombie looks, special enemies, round plan", 0xE7BA, "zombie boss droid"),
        ("round_maker", "Round Maker", "Rounds and difficulty for each map", 0xE9D9, "health count"),
    ]),
    ("Loadouts and teammates", "", [
        ("class_maker", "Class Maker", "Your classes for every COD", 0xE8FD, "loadout create a class"),
        ("class_page_maker", "Class Page Maker", "BO3 guns inside BO7's own class page", 0xE8A9, "weapon menu"),
        ("bot_brain_maker", "Bot Brain", "Make the computer teammates smarter", 0xE99A, "computer ai teammate"),
    ]),
]
STEPS = [("new", "New characters: model, face, pack"), ("ready", "All operators: the packs and the scripts"), ("hero", "Your operator, for the menus and every map")]
ZSTEPS = [("data checks", "Zombies: check the settings"), ("GSC written", "Write the script"), ("builtins", "Every game function exists"),
         ("GSC compiles", "Compile it"), ("copied into the mod", "Back up, then put it into the mod"),
         ("GSC bundles rebuilt", "Pack the scripts the game loads (1 to 6 minutes)"), ("switch", "Switch the zombie looks on")]
BIG = "Put my characters in the game"
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
CLOSED = "BO7 is open. Close it first."
MODELS = "*.glb *.gltf *.fbx *.blend *.cast *.xmodel_bin *.zip"


class App(H.Host):
    def __init__(self, root, pick=""):
        import bw_characters
        self.C, self.busy, self.q, self.words2, self.photos, self.people = bw_characters, False, queue.Queue(), "", {}, []
        self.words3, self.era, self.crowd, self.want3, self.me = "", None, [], [], None
        self.now, self.halt, self.waiting = None, threading.Event(), ""
        self.fresh, self.adding = [], False
        self.words5, self.voices, self.talk, self.want5 = "", None, None, []
        super().__init__(root, "Character Studio", GROUPS, "Operators, zombies, classes, voices and teammates in one window.", pick,
                         first=[("start", "Start", self.start_page), ("new", "New characters", self.new_page), ("me", "My operator", self.me_page), ("voices", "Voices", self.voice_page), ("cast", "My characters", self.cast_page)], gold=("character_maker", "enemy_maker"))
        self.on_page = self.came
        root.bind("<FocusIn>", lambda e: self.came(self.shell.key) if e.widget is root else None, add="+")
        self.pump()

    def came(self, key):
        """something may have changed in a tool or in the Kronos Library meanwhile"""
        if self.busy or key not in ("start", "cast", "me", "new", "voices"):
            return
        if key == "new":
            return self.read_new()
        if key == "voices":
            return self.read_voices()
        self.C.S._PACKS.clear()
        if key == "me":
            return self.read_me()
        if key == "start":
            self.look()
        elif hasattr(self, "tiles"):
            self.read_cast()

    # ---------------------------------------------------------------- start
    def start_page(self, parent):
        f = tk.Frame(parent, bg=U.BG)
        U.PageHead(f, "Your characters", "One button: your operator, in the match and on the home screen, and your characters on the zombies.").pack(fill="x")
        mid = tk.Frame(f, bg=U.BG)
        mid.pack(fill="x", padx=26, pady=(4, 6))
        left = tk.Frame(mid, bg=U.BG)
        left.pack(side="left", fill="both", expand=True)
        self.hero = U.Hero(left, "Looking ...", "", self.go, on=False)
        self.hero.pack(fill="x")
        row = tk.Frame(left, bg=U.BG)
        row.pack(fill="x", pady=(12, 0))
        self.off_b = U.Button(row, text="Zombies: characters off", kind="neutral", command=self.off)
        self.off_b.pack(side="left")
        self.undo_b = U.Button(row, text="Undo the last change", kind="neutral", command=self.undo)
        self.undo_b.pack(side="left", padx=8)
        self.parade = Parade(left)
        self.parade.pack(fill="both", expand=True, pady=(10, 0))
        self.track = U.StepTrack(mid, STEPS + ZSTEPS, bg=U.BG, width=470)
        self.track.pack(side="right", padx=(24, 0))
        self.facts = U.CardList(f, "Before you play", "Green is ready. The last match is read from the game's own log.", self.fact, card_h=66, head_h=92)
        self.facts.pack(fill="both", expand=True)
        self.root.after(50, self.look)
        return f

    def look(self):
        if not hasattr(self, "facts"):
            return
        try:
            now, last = self.C.checks(), self.C.last_match()
        except Exception as e:  # noqa: BLE001 - a broken settings file must not close the window
            return self.facts.set_sections([{"cards": [{"key": "err", "name": "The settings could not be read", "sub": str(e), "pill": ("Fault", "bad")}]}])
        pill = {"ok": ("Ready", "good"), "warn": ("To do", "warn"), "bad": ("Stop", "bad")}
        cards = [{"key": k, "name": head, "sub": text, "pill": pill[st]} for k, st, head, text in now]
        sign = {"good": ("Worked", "good"), "bad": ("Fault", "bad"), "info": ("Note", "dim")}
        said = [{"key": "l%d" % i, "name": t.split(": ", 1)[0] if ": " in t else "Log", "sub": t.split(": ", 1)[-1], "pill": sign[k]}
                for i, (k, t) in enumerate(last["lines"])]
        self.facts.set_sections([{"title": "Ready for a match?", "note": "", "cards": cards},
                                 {"title": "Last match", "note": last["map"], "cards": said}])
        try:
            self.parade.show([c["picture"] for c in self.C.cast() if c["looks"] and c["on"] and c["picture"]])
        except Exception:  # noqa: BLE001 - only decoration
            pass
        self.face()

    def seen(self, g, hero=None):
        """what a click would do now. Who waits and was never asked for gets the usual wish first: you and the zombies. ["fresh"] = the words for them"""
        import bw_new_characters as N
        import bw_new_wish as W
        import bw_one_button as O
        n = O.look(g, hero)
        n["fresh"] = ""
        if "new" in n["todo"]:
            rows = [i for i in N.waiting(g, False) if not i["why_not"]]
            if W.ask(g, rows):
                n = O.look(g, hero)
            n["fresh"] = W.line(g, rows)
        return n

    def face(self):
        """the words on the one button, on all its pages: what a click would do now"""
        if self.busy:
            return
        was = (self.now or {}).get("blocked")
        try:
            self.now = n = self.seen(self.game()[1])
        except Exception as e:  # noqa: BLE001 - said on the button
            self.now = None
            return self.both("Not possible here", str(e), False)
        if n["blocked"] != was and hasattr(self, "box") and self.fresh:         # the cards say why a wish cannot be fulfilled
            self.draw_new()
        if n["undo"]:
            return self.both("Finish the undo", "It was stopped half way. The rest of the files from before come back", True)
        import bw_one_button as O
        rest = O.open_points(n["notes"])
        what = (["the new characters"] if "new" in n["todo"] else []) + (["the heroes' own voices"] if n["voices"] == "only" else ["all operators"] if "ready" in n["todo"] else []) + ([n["name"] or "your operator"] if "hero" in n["todo"] else []) + (["the zombies' characters"] if "zombies" in n["todo"] else [])
        if n["stop"]:
            short = n["stop"].split(". ")[0]
            self.both(BIG, short if len(short) < 70 else "Something stops it. Click to read what", True)
        elif n["fresh"]:                                                        # nobody measured how long that takes
            self.both(BIG, "One click: %s. Making new characters takes a while" % n["fresh"], True)
        elif what:
            self.both(BIG, "One click: %s. %s" % (" and ".join([", ".join(what[:-1]), what[-1]] if what[1:] else what),
                                                  "Making them takes a while" if "new" in n["todo"] else "3 to 25 minutes" if "ready" in n["todo"] and n["voices"] != "only" else "1 to 8 minutes" if "zombies" in n["todo"] else "The files are small" if n["voices"] else "A few seconds"), True)
        elif n["todo"]:
            self.both("Repair the last change", "It was cut off. The old files are put back", True)
        elif n["plan"] and rest:
            self.both("Not everything is in the game", "%s is in. %s. Click to read why" % (n["name"], ", ".join(rest)), True)
        elif n["plan"]:
            self.both("Everything is in the game", "%s%s. Start BO7" % (n["name"], " and the zombies' characters" + (" (not on %d of your maps, see the question box)" % len(n["plan"]["gaps"]) if n["plan"]["gaps"] else "") if n["plan"]["zombies"] else ". The zombies wear BO7 bodies as long as this hero is in"), bool(n["notes"]))
        elif n["missing"]:
            self.both("The character packs are not on this PC", "Expected in %s. The zombies' part is done" % n["missing"], len(n["notes"]) > 1)
        else:                                                                   # the whole reason stands in the question box of a click
            self.both("The zombies are ready", (n["notes"] or ["Choose your operator on the page My operator"])[0], bool(n["notes"]))

    def both(self, text, sub, on):
        self.words4 = text, sub, on
        for b in (getattr(self, "hero", None), getattr(self, "me_b", None), getattr(self, "new_b", None), getattr(self, "voice_b", None)):
            if b is not None:
                b.set(text=text, sub=sub, on=on)

    def fact(self, key, _b):
        if key in ("pack", "switch", "script"):
            self.shell.show("cast")
        elif key == "operator":
            self.shell.show("me")

    def go(self):
        self.all_in(None)

    def all_in(self, h):
        """the one click: everything that is missing, one question, then nothing more to press. h None = the operator picked already"""
        if self.waiting:                                                        # the same button stops the waiting
            self.halt.set()
            return
        if self.wait() or self.writer():
            return
        import bw_one_button as O
        g = self.game()[1]
        try:
            n = self.seen(g, h and h["idx"])
        except (O.Stop, OSError) as e:
            return U.dialog(self.root, self.app, str(e), icon="warning")
        if n["stop"]:
            return U.dialog(self.root, self.app, n["stop"], icon="warning")
        notes = O.brief(n["notes"])
        if n["undo"]:
            if U.dialog(self.root, self.app, "Finish the undo first?", (("yes", "Yes, do it", "primary"), ("no", "Not now", "neutral")), icon="question", cancel="no",
                        detail="The last undo was stopped half way. The rest of the files from before come back now. After that the button puts your characters in again when you want.") == "yes":
                self.start_work()
                self.work(lambda: "Done. " + " ".join(O.run(g, None, None, self.say, None, lambda s, j: self.q.put(("line", s, j)), self.halt, self.held)["notes"]))
            return None
        if not n["todo"]:
            if n["plan"]:
                return U.dialog(self.root, self.app, "Not everything is in the game." if O.open_points(n["notes"]) else "Everything is in the game already.", detail="\n".join(notes) or None, width=560)
            return U.dialog(self.root, self.app, "This operator cannot go in yet." if n["hero"] else "The zombies are ready. Your operator is still missing.", icon="warning", detail="\n".join(notes) or None, width=560)
        you = "" if h else n["you"]                                              # a new character that becomes your operator
        p, who, todo = n["plan"], you or n["name"] or "your operator", n["todo"] + n["then"]
        rows = {"repair": "The last change was cut off: its old files come back first.",
                "new": "%s: made and packed first. The game folder is not touched while that runs, and nobody measured yet how long it takes." % (n["fresh"] or "The new characters"),
                "ready": " ".join((["All operators: the newest character packs and four script files. These are files of Blackwing, not of the game's maker."] if n["voices"] != "only" else []) +
                                  (["The heroes' own voices: the recordings from this PC and one small script."] if n["voices"] else [])),
                "hero": "%s becomes your operator, for the menus and every map." % who if h or you or not p else "The packs for %s and the zombies are switched on." % who,
                "zombies": "The zombies wear your characters%s: script, check, switch." % (", now %s too" % O.N._and(n["wear"][:4] + (["%d more" % (len(n["wear"]) - 4)] if n["wear"][4:] else [])) if n["wear"] else "")}
        more = [rows[k] for k in O.WORDS if k in todo] + notes
        if h and self.now and self.now["you"] and self.now["you"] != n["name"]:
            more.append("%s was meant for you. Now it is %s." % (self.now["you"], who))
        if p and p["off"]:
            more.append("Switched off, to make room: %s." % ", ".join("pack " + x[-2:] if O.M.PACK.match(x) else x for x in p["off"]))
        elif "ready" in todo:
            more.append("When there is no room for both, the pack of the zombies makes way for your operator.")
        more.append("The old files are kept: Undo takes all of it back.")
        try:
            open_now = g.running()
        except Exception:  # noqa: BLE001 - run() looks again
            open_now = ""
        if open_now:
            more.append("%s is open. It waits until you close it, then goes on by itself. Leave this window open." % (open_now[:1].upper() + open_now[1:]))
        if U.dialog(self.root, self.app, "Put %s in the game?" % (who if todo == ["hero"] else "your characters"), (("yes", "Yes, do it", "primary"), ("no", "Not now", "neutral")),
                    icon="question", cancel="no", detail="\n".join(more), width=560) != "yes":
            return
        self.start_work()
        if "new" not in n["todo"]:
            self.track.set("new", "ok", "nobody waits")
        for k, words in STEPS[1:] + ZSTEPS:
            if k not in todo and (k in ("ready", "hero") and p or k not in ("ready", "hero") and "zombies" not in todo):
                self.track.set(k, "ok", "in already")
        grp = h and h.get("grp")

        def job():
            d = O.run(g, h and h["idx"], grp, self.say, lambda k, st, note: self.q.put(("step", k, st, note)), lambda s, j: self.q.put(("line", s, j)), self.halt, self.held)
            z = d["notes"]
            return ("%s is in. Start BO7 and look at the home screen. After a match this page says what the game really did." % d["name"] if d["name"] and (self.C.my_operator() or {}).get("in") and not z
                    else " ".join(["The new characters are not in. The rest is done." if O.N.failed() else "Done."] + z))
        self.work(job)

    def say(self, t):
        self.q.put(("say", str(t)))

    def held(self, name):
        """bw_one_button waits for BO7 (name), or goes on (''). Comes from the working thread"""
        self.waiting = name
        self.q.put(("wait", name))

    def start_work(self):
        self.busy, self.bad = True, ""
        self.halt.clear()
        self.shell.show("start")
        self.track.reset()
        for b in (self.off_b, self.undo_b) + ((self.me_undo,) if hasattr(self, "me_undo") else ()):
            b.configure(state="disabled")
        self.both("Working ...", "Please leave BO7 closed. The steps are on the page Start", False)

    def work(self, job):
        def run():
            try:
                self.q.put(("done", True, job()))
            except Exception as e:  # noqa: BLE001 - every reason is shown
                self.q.put(("done", None if e.__class__.__name__ == "Cancelled" else False, str(e) or e.__class__.__name__))
        threading.Thread(target=run, daemon=True).start()

    def undo(self):
        """the whole last click; a single write of the zombie script when there was none"""
        if self.wait() or self.writer():
            return
        import bw_one_button as O
        g = self.game()[1]
        try:
            g.closed()
            what = O.last(g)
        except (O.Stop, OSError) as e:
            return U.dialog(self.root, self.app, str(e), icon="warning")
        if not what:
            if not O._write_of():
                return U.dialog(self.root, self.app, "There is nothing to undo.")
            if U.dialog(self.root, self.app, "Put the zombie script from before the last write back into the game?",
                        (("yes", "Undo", "primary"), ("no", "Keep it", "neutral")), icon="question", cancel="no") == "yes":
                self.run([["restore"]], "The script from before is back.")
            return
        r = what[1]
        if U.dialog(self.root, self.app, "Take this back: %s?" % (r["title"] or "the last change"), (("yes", "Undo", "primary"), ("no", "Keep it", "neutral")), icon="question", cancel="no",
                    detail="Done on %s. The files and switches from before come back, what the zombies wore, and the operator you had picked, unless you picked another one in the game since.%s" % (
                        r["when"][:16], " The new characters stay on this PC, and the next click puts them in again." if r.get("wish") else "")) == "yes":
            self.start_work()
            self.work(lambda: "Taken back: %s." % (O.undo(g, self.say, lambda s, j: self.q.put(("line", s, j)), self.halt, self.held) or "the last change"))

    def off(self):
        self.shell.console.say(self.C.B.sw_switch(None, own=False), "info")
        self.shell.console.say("The zombies keep their BO7 bodies. The big button brings your characters back.", "info")
        self.look()
        self.face()

    def writer(self):
        """a page that writes the same files is open: said, True"""
        k = next((k for k in self.pages if k in WRITERS), None)
        if k:
            U.dialog(self.root, self.app, "The %s is open in this window. Save there and close it first, so both do not write at the same time." % self.tools[k][1])
        return bool(k)

    def open(self, key):
        if self.busy:
            return U.dialog(self.root, self.app, "Please wait until the big button is done.", icon="warning")
        return super().open(key)

    def run(self, jobs, good):
        """enemy_build.py beside the window, one job after the other"""
        if self.busy:
            return
        if self.writer():
            return None
        if self.C.B.game_open():
            return U.dialog(self.root, self.app, CLOSED, icon="warning")
        self.busy, self.bad = True, ""
        for b in (self.off_b, self.undo_b):
            b.configure(state="disabled")
        self.track.reset()
        self.both("Working ...", "This takes one to six minutes", False)
        try:
            py = H.python()
        except Exception as e:  # noqa: BLE001 - no Python: said by map_port
            self.q.put(("done", False, str(e)))
            return

        def work():
            for args in jobs:
                try:
                    p = subprocess.Popen(py + ["-u", "-B", os.path.join(H.tools_dir(), "enemy_build.py")] + args, cwd=H.tools_dir(), stdout=subprocess.PIPE,
                                         stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace", creationflags=NOWIN)
                    for ln in p.stdout:
                        self.q.put(("line", ln.rstrip(), args[0]))
                    ok = p.wait() == 0
                except OSError as e:
                    ok = False
                    self.q.put(("line", "FAIL could not start: %s" % e, args[0]))
                if not ok:
                    self.q.put(("done", False, "The undo did not happen." if args[0] == "restore" else "It stopped at a red step. The report at the bottom says what is in the game now."))
                    return
            self.q.put(("done", True, good))
        threading.Thread(target=work, daemon=True).start()

    def pump(self):
        try:
            while True:
                m = self.q.get_nowait()
                if m[0] == "say":
                    self.shell.console.say(m[1], "info")
                elif m[0] == "step":
                    self.lit(*m[1:])
                elif m[0] == "wait":
                    if m[1] == "another build on this PC":
                        self.both("Waiting for another build", "It goes on by itself when that is done. Click here to stop waiting", True)
                    elif m[1]:
                        self.both("Waiting: close %s" % ("BO7" if m[1].startswith("BO7") else "the Kronos launcher"), "It goes on by itself when it is closed. Click here to stop waiting", True)
                    else:
                        self.both("Working ...", "Please leave BO7 closed", False)
                elif m[0] == "put":
                    self.added(m[1], m[2])
                else:
                    self.heard(m[1], m[2]) if m[0] == "line" else self.ended(m[1], m[2])
        except queue.Empty:
            pass
        finally:
            self.root.after(120, self.pump)

    def lit(self, key, state, note):
        if key == "zombies" and state == "run":
            self.track.set(ZSTEPS[0][0], "run")
        elif key == "zombies" and state == "ok":                                # the script was in already: only the switch was missing
            for k, _t in ZSTEPS:
                if self.track.state.get(k, ("",))[0] != "ok":
                    self.track.set(k, "ok", "in already")
        elif key in ("new", "ready", "hero"):
            self.track.set(key, state, note)

    def ended(self, ok, text):
        """ok None = the player stopped the waiting"""
        self.busy, self.waiting = False, ""
        self.C.S._PACKS.clear()
        for k, (st, _n) in list(self.track.state.items()):                      # nothing runs any more
            if st == "run":
                self.track.set(k, "wait" if ok else "bad", "" if ok else "stopped here")
        for b in (self.off_b, self.undo_b) + ((self.me_undo,) if hasattr(self, "me_undo") else ()):
            b.configure(state="normal")
        self.shell.console.say(text, "warn" if ok and text.startswith("The new characters are not in.") else "good" if ok else "info" if ok is None else "bad")
        self.look()
        self.read_me()
        self.read_new()
        self.read_voices()
        if ok is False:
            U.dialog(self.root, self.app, text, icon="error", detail=self.bad or None)

    bad, words4 = "", ("Looking ...", "", False)

    def heard(self, s, job):
        if s.startswith("RESULT "):
            return
        w = s.split(" ", 1)
        if job == "swz":
            if s.startswith("Star Wars zombies ON"):
                self.track.set("switch", "ok", "on")
        elif job == "restore" and w[0] not in ("PASS", "FAIL"):
            self.bad = s or self.bad                                            # its last line says why
        elif w[0] in ("PASS", "FAIL") and len(w) == 2:
            for i, (k, _t) in enumerate(ZSTEPS):
                if w[1].startswith(k):
                    self.track.set(k, "ok" if w[0] == "PASS" else "bad", "" if w[0] == "PASS" else "stopped here")
                    if w[0] == "PASS" and job != "restore" and i + 1 < len(ZSTEPS) and self.track.state.get(ZSTEPS[i + 1][0], ("wait",))[0] == "wait":
                        self.track.set(ZSTEPS[i + 1][0], "run")
            if w[0] == "FAIL":
                self.bad = w[1]
        if s.strip():
            self.shell.console.say(s, "bad" if w[0] == "FAIL" else "info")

    # ---------------------------------------------------------------- new characters
    def new_page(self, parent):
        f = tk.Frame(parent, bg=U.BG)
        self.box = U.CardList(f, "New characters", "Add a model file, or a folder or zip with one, and say who wears it. The big button makes the character, packs it and puts it in the game.",
                              self.new_click, right=self.add_buttons, card_h=104, pic_w=92)
        top = tk.Frame(f, bg=U.BG)
        self.new_b = U.Hero(top, self.words4[0], self.words4[1], self.go, on=self.words4[2])
        self.new_b.pack(fill="x")
        self.box.pack(fill="both", expand=True)
        top.pack(in_=self.box, fill="x", padx=26, pady=(0, 10), after=self.box.head)
        self.root.after(30, self.read_new)
        return f

    def add_buttons(self, parent):
        f = tk.Frame(parent, bg=U.BG)
        U.Button(f, text="Add characters", kind="primary", command=self.add_files).pack(side="left")
        U.Button(f, text="Add a folder", kind="neutral", command=self.add_folder).pack(side="left", padx=(8, 0))
        return f

    def add_files(self):
        from tkinter import filedialog
        if not self.wait():
            fs = filedialog.askopenfilenames(parent=self.root, title="Model files of new characters", filetypes=[("Character models", MODELS), ("Every file", "*.*")])
            self.put(list(fs or []))

    def add_folder(self):
        from tkinter import filedialog
        if not self.wait():
            d = filedialog.askdirectory(parent=self.root, title="A folder with the model of a character", mustexist=True)
            self.put([d] if d else [])

    def put(self, files):
        """copies them into the inbox beside the window"""
        if not files:
            return
        import bw_new_characters as N
        import bw_new_wish as W
        self.adding, g = True, self.game()[1]
        self.shell.console.say("Copying ...", "info")

        def run():
            try:
                at = N.put_in(files, self.say)
                W.ask(g, N.waiting(g, False))
                self.q.put(("put", len(at), ""))
            except Exception as e:  # noqa: BLE001 - every reason is shown
                self.q.put(("put", 0, str(e) or e.__class__.__name__))
        threading.Thread(target=run, daemon=True).start()

    def added(self, n, why):
        self.adding = False
        self.read_new()
        self.face()
        if why:
            self.shell.console.say(why, "bad")
            return U.dialog(self.root, self.app, "That could not be added.", icon="warning", detail=why)
        self.shell.console.say("%s added. Say who wears it, then press the big button." % ("1 thing" if n == 1 else "%d things" % n), "good")

    def read_new(self):
        if not hasattr(self, "box"):
            return
        import bw_new_wish as W
        try:
            self.fresh, bad = W.people(self.game()[1]), ""
        except Exception as e:  # noqa: BLE001 - said on the page
            self.fresh, bad = [], str(e)
        for r in self.fresh:
            k = r["face"] and "f:%s:%d" % (r["face"], os.path.getmtime(r["face"]))
            if k and k not in self.photos:
                self.photos[k] = portrait(self.root, r["face"], 88)
            r["photo"] = self.photos.get(k) or sign(self.root, 0xE77B)
        self.draw_new(bad)

    def draw_new(self, bad=""):
        import bw_new_wish as W
        secs = {"waits": [], "out": [], "made": []}
        blocked, secs["look"] = (self.now or {}).get("blocked") or {}, []
        for n, r in enumerate(self.fresh):
            r["later"] = later = blocked.get(r["place"], "")
            open_ = r["state"] == "waits" and r["place"] or r["state"] == "made" and (r["you"] or r["zombies"])
            b = [{"id": "you", "text": "You: %s" % ("yes" if r["you"] else "no"), "kind": "soft" if r["you"] else "neutral", "tip": "You play this one, in the menus and on every map. One new character at a time"},
                 {"id": "z", "text": "Zombies: %s" % ("yes" if r["zombies"] else "no"), "kind": "soft" if r["zombies"] else "neutral", "tip": "The zombies wear this one"}] if open_ else []
            if r["picture"]:
                b.insert(0, {"id": "see", "text": "Look", "kind": "neutral", "tip": "Front, back, side and walking, as it was made"})
            if r["state"] == "look":
                b += [{"id": "fine", "text": "Looks right", "kind": "primary", "tip": "Comes in with the next click on the big button"},
                      {"id": "forget", "text": "Take it out", "kind": "neutral", "tip": "Not this one. What was made of it is kept in the folder taken_out"}]
            if r["state"] == "out" and r["place"].startswith("file:"):
                b.append({"id": "out", "text": "Take it out", "kind": "neutral", "tip": "Out of this list. The file is kept in the folder taken_out"})
            sub = r["why_not"].replace(W.N.LOOKS, "").strip() or ("Not in yet. " + later if later and open_ else "Made, in pack %s, hero number %d. %s" % (r["pack"][-2:], r["idx"], "Goes on with the next click" if open_ else "Change who wears it on My operator and My characters") if r["state"] == "made" else
                                   "It was made and is not in the game yet" if not r["place"] else "From %s" % r["source"])
            pill = None if r["state"] == "look" else ("Not possible", "bad") if r["state"] == "out" else ("Who wears it? " + W.words(r)[:1].upper() + W.words(r)[1:], "good" if (r["you"] or r["zombies"]) and not later else "warn") if open_ else None
            secs[r["state"]].append({"key": "n%d" % n, "name": r["name"], "sub": sub, "image": r["photo"], "pill": pill, "buttons": b})
        self.box.set_sections([{"title": "Waiting for the big button", "note": "%d" % len(secs["waits"]), "cards": secs["waits"]},
                               {"title": "Look at the picture first", "note": "Looks right: comes in with the next click", "cards": secs["look"]},
                               {"title": "Not possible", "note": "a better file with the same name is tried again", "cards": secs["out"]},
                               {"title": "Made", "note": "%d%s" % (len(secs["made"]), ", the newest 60 are shown" if secs["made"][60:] else ""), "cards": secs["made"][:60]}],
                              bad or "Nobody waits. Press Add characters and choose a model file (glb, gltf, fbx, blend, cast, xmodel_bin), or a zip or folder with one.")

    def new_click(self, key, b):
        import bw_new_wish as W
        r = self.fresh[int(key[1:])]
        if not b:                                                               # the whole sentence: a line of a card is short
            why = r["why_not"] or r.get("later")
            return U.dialog(self.root, self.app, r["name"], detail=why, icon="warning") if why else None
        if b == "see":
            return self.show_made(r)
        if self.wait():
            return None
        try:
            if b in ("fine", "forget"):
                getattr(W.N, b)(r["place"])
                self.shell.console.say("%s %s" % (r["name"], "comes in with the next click on the big button." if b == "fine" else "is out of the list."), "info")
            elif b == "out":
                W.take_out(r["place"])
                self.shell.console.say("%s is out of the list. The file is kept." % r["name"], "info")
            else:
                W.choose(r["place"], r["name"], **({"you": not r["you"]} if b == "you" else {"zombies": not r["zombies"]}))
        except Exception as e:  # noqa: BLE001 - every reason is shown
            U.dialog(self.root, self.app, str(e), icon="warning")
        self.read_new()
        self.face()

    def show_made(self, r):
        def build(body):
            from PIL import Image, ImageTk
            with Image.open(r["picture"]) as im:
                im = im.convert("RGB")
                im.thumbnail((1100, 600), Image.LANCZOS)
                p = ImageTk.PhotoImage(im, master=self.root)
            w = tk.Label(body, image=p, bg=U.CARD)
            w.photo = p
            w.pack(pady=(10, 0))
        try:
            U.dialog(self.root, self.app, "%s, as it was made." % r["name"], build=build)
        except Exception as e:  # noqa: BLE001 - no Pillow or a broken picture
            U.dialog(self.root, self.app, "The picture cannot be shown (%s)." % e, icon="warning")

    # ---------------------------------------------------------------- my operator
    def me_page(self, parent):
        f = tk.Frame(parent, bg=U.BG)
        self.herd = U.Rack(f, "My operator", "The hero you play, with an own body in the match, on the home screen and in the lobby. Gold = in the game now.", self.me_click,
                           right=self.find_me, tile=236, tile_h=226)
        top = tk.Frame(f, bg=U.BG)
        self.me_b = U.Hero(top, self.words4[0], self.words4[1], self.go, on=self.words4[2])
        self.me_b.pack(side="left", fill="x", expand=True)
        self.me_undo = U.Button(top, text="Undo the last change", kind="neutral", command=self.undo)
        self.me_undo.pack(side="right", padx=(12, 0))
        self.herd.pack(fill="both", expand=True)
        top.pack(in_=self.herd, fill="x", padx=26, pady=(0, 10), after=self.herd.head)
        self.root.after(30, self.read_me)
        return f

    def find_me(self, parent):
        return U.Search(parent, "Search a hero ...", self.typed3, width=24)

    def typed3(self, text):
        self.words3 = text.lower().strip()
        self.draw_me()

    def game(self):
        import bw_my_operator as M
        return M, M.K.Game(os.path.dirname(os.path.dirname(self.C.B.KRONOS)), running=M.open_now)

    def read_me(self):
        if not hasattr(self, "herd") or self.busy and not self.waiting:        # never while files are written: a file that is open here cannot be replaced there
            return
        try:
            M, g = self.game()
            self.me, self.crowd = self.C.my_operator() or M.status(g), M.people(g)
        except Exception as e:  # noqa: BLE001 - said on the page
            self.me, self.crowd = None, []
            if not self.busy:
                self.me_b.set(text="Not possible here", sub=str(e), on=False)
            return self.herd.set_sections([], str(e))
        self.face()
        self.draw_me()

    def tile(self, h):
        me = self.me["hero"] == h["idx"]
        ready = not self.me["setup"] and not self.me["needs"]                  # before the first click the packs in the game are the old ones
        live = h["on"] and ready
        done = me and self.me["in"]
        return {"key": "h%d" % h["idx"], "name": h["name"], "sub": h["era"], "lit": live, "image": self.photos.get("h%d" % h["idx"]),
                "pill": ("You", "good") if me else ("In", "good") if live else None,
                "buttons": [{"id": "go", "text": "You play this one" if done else "Play this hero" if h["pack"] else "BO7 look", "kind": "soft" if done else "neutral",
                             "on": bool(h["pack"]) and not done and not self.me["needs"],
                             "tip": "Pack %s. One click brings this hero in and picks it for you, with everything else that is missing" % h["pack"][-2:] if h["pack"]
                             else "No own model is ready: wears a BO7 operator in the match"}]}

    def draw_me(self):
        if self.me is None:
            return
        shown, secs = [], []
        if self.words3:
            shown = [h for h in self.crowd if all(w in ("%s %s" % (h["name"], h["era"])).lower() for w in self.words3.split())]
            secs = [{"title": "Found", "note": "%d%s" % (len(shown), ", the first 60 are shown" if len(shown) > 60 else ""), "cards": [self.tile(h) for h in shown[:60]]}]
        elif self.era:
            shown = [h for h in self.crowd if h["era"] == self.era]
            secs = [{"title": self.era, "note": "%d heroes" % len(shown), "cards": [{"key": "back", "name": "All groups", "sub": "", "image": sign(self.root, 0xE72B),
                     "buttons": [{"id": "back", "text": "Back", "kind": "neutral"}]}] + [self.tile(h) for h in shown]}]
        else:
            mine = [h for h in self.crowd if h["idx"] == self.me["hero"]]
            groups = {}
            for h in self.crowd:
                groups.setdefault(h["era"], []).append(h)
            faces = {e: next((h for h in hs if h["picture"]), hs[0]) for e, hs in groups.items()}
            shown = mine + list(faces.values())
            secs = [{"title": "You play", "note": "", "cards": [self.tile(h) for h in mine]},
                    {"title": "Groups", "note": "%d heroes, %d with their own body" % (len(self.crowd), len([h for h in self.crowd if h["pack"]])), "cards": [
                        {"key": "e:" + e, "name": e, "sub": "%d heroes%s" % (len(hs), ", %d in the game" % len([h for h in hs if h["on"]]) if any(h["on"] for h in hs) else ""),
                         "image": self.photos.get("h%d" % faces[e]["idx"]), "lit": any(h["on"] for h in hs),
                         "buttons": [{"id": "open", "text": "Look inside", "kind": "neutral"}]}
                        for e, hs in sorted(groups.items(), key=lambda x: (x[0] == "Wear a BO7 look", x[0]))]}]
        self.herd.set_sections(secs, "No hero has this in the name.")
        idle = not self.want3
        self.want3 = [h for h in shown if h["picture"] and "h%d" % h["idx"] not in self.photos]
        if self.want3 and idle:
            self.root.after(10, self.faces)

    def faces(self):
        for h in self.want3[:6]:
            self.photos["h%d" % h["idx"]] = portrait(self.root, h["picture"])
        self.want3 = self.want3[6:]
        if len(self.want3) % 24 < 6:
            rest, self.want3 = self.want3, [None]                               # the drawing must not start this again
            self.draw_me()
            self.want3 = rest
        if self.want3:
            self.root.after(15, self.faces)

    def me_click(self, key, b):
        if key == "back":
            self.era = None
        elif key.startswith("e:"):
            self.era = key[2:]
        elif b == "go":
            if self.waiting:
                return U.dialog(self.root, self.app, "It waits already, and goes on by itself.", detail="To choose another hero, press the big button first: that stops the waiting. Then click the hero.")
            h = next(h for h in self.crowd if "h%d" % h["idx"] == key)
            return self.all_in(None if h["idx"] == self.me["hero"] else h)       # his saved outfit decides the pack
        else:
            return None
        self.herd.cv.yview_moveto(0)
        self.draw_me()

    def wait(self):
        """something is being written: said, True"""
        if self.busy:
            U.dialog(self.root, self.app, "Files are being written into the game folder. Please wait until it is done.", icon="warning")
        elif self.adding:
            U.dialog(self.root, self.app, "The files of your new characters are being copied. Please wait until that is done.", icon="warning")
        return self.busy or self.adding

    # ---------------------------------------------------------------- voices
    def voice_page(self, parent):
        f = tk.Frame(parent, bg=U.BG)
        self.choir = U.CardList(f, "Voices", "With the voices in the game, every hero with recordings on this PC speaks with them. Click a hero to read and hear the lines.",
                                self.voice_click, right=self.find_voice, card_h=96, pic_w=92)
        top = tk.Frame(f, bg=U.BG)
        self.voice_b = U.Hero(top, self.words4[0], self.words4[1], self.go, on=self.words4[2])
        self.voice_b.pack(fill="x")
        self.choir.pack(fill="both", expand=True)
        top.pack(in_=self.choir, fill="x", padx=26, pady=(0, 10), after=self.choir.head)
        self.root.after(30, self.read_voices)
        return f

    def find_voice(self, parent):
        return U.Search(parent, "Search a hero or a line ...", self.typed5, width=26)

    def typed5(self, text):
        self.words5, self.talk = text.lower().strip(), None
        self.draw_voices()

    def read_voices(self):
        """{'table', 'people', 'state', 'bad'}"""
        if not hasattr(self, "choir") or self.busy and not self.waiting:
            return
        import bw_hero_voices as V
        g = self.game()[1]
        v = self.voices = {"table": None, "people": [], "bad": "", "state": V.standing(g)}
        try:
            v["table"] = V.table(v["state"]["folder"])
            v["people"] = V.people(v["table"]) if v["table"] else []
            pics, heroes = os.path.join(g.mods, "blackwing_menu", "images"), self.C._heroes()
            for r in v["people"]:
                r["picture"] = os.path.join(pics, str(((heroes.get(r["idx"]) or {}).get("row") or {}).get("img") or "-") + ".png")
        except Exception as e:  # noqa: BLE001 - said on the page
            v["bad"] = str(e)
        self.draw_voices()

    def voice_card(self, r):
        sub = {"own": "Spoken by %s, %d lines" % (r["by"], r["lines"]), "kind": "Spoken by %s, a voice of the same kind, %d lines" % (r["by"], r["lines"]), "silent": "No recordings on this PC, so nothing is said",
               "bo7": "No recordings on this PC. The voice of the BO7 operator under this hero is heard"}[r["how"]]
        return {"key": "v%d" % r["idx"], "name": r["name"], "sub": sub, "image": self.photos.get("v%d" % r["idx"]) or sign(self.root, 0xE720),
                "pill": {"own": ("Own voice", "good"), "kind": ("Same kind", "warn"), "silent": ("Silent", "dim"), "bo7": ("BO7 voice", "dim")}[r["how"]],
                "buttons": [{"id": "open", "text": "Lines", "kind": "neutral", "tip": "Read and hear them"}] if r["speaker"] else []}

    def line_card(self, x, who=""):
        there = self.line_file(x)
        when = " and ".join([", ".join(x["when"][:-1]), x["when"][-1]] if x["when"][1:] else x["when"])
        return {"key": "l:" + x["rel"], "name": x["text"], "sub": "%s, %s" % (who, when) if who else when[:1].upper() + when[1:],
                "image": sign(self.root, 0xE8BD), "pill": None if there else ("No recording here", "dim"),
                "buttons": [{"id": "play", "text": "Play", "kind": "neutral", "tip": "On this PC, not in the game"}] if there else []}

    def line_file(self, x):
        import bw_hero_voices as V
        return V.where(self.game()[1], self.voices["state"]["folder"], x["rel"])

    def draw_voices(self):
        import bw_hero_voices as V
        v = self.voices
        if v is None:
            return
        t, rows, shown = v["table"], v["people"], []
        note = lambda n: "%d%s" % (n, ", the first 60 are shown" if n > 60 else "")
        if not t:
            secs = []
        elif self.talk:
            r = next((r for r in rows if r["idx"] == self.talk), None)
            ls = V.lines(t, r["speaker"]) if r and r["speaker"] else []
            secs = [{"title": r["name"] if r else "", "note": "%s, %d lines" % (r["by"], len(ls)) if r else "", "cards": [{"key": "back", "name": "All heroes", "sub": "", "image": sign(self.root, 0xE72B),
                     "buttons": [{"id": "back", "text": "Back", "kind": "neutral"}]}] + [self.line_card(x) for x in ls]}]
        elif self.words5:
            hit = lambda text: all(w in text.lower() for w in self.words5.split())
            who = [r for r in rows if hit("%s %s" % (r["name"], r["by"]))]
            said = [(x, s["name"]) for k, s in t["speakers"].items() for x in V.lines(t, k) if hit(x["text"])]
            shown = who[:60]
            secs = [{"title": "Heroes", "note": note(len(who)), "cards": [self.voice_card(r) for r in shown]},
                    {"title": "Lines", "note": note(len(said)), "cards": [self.line_card(x, n) for x, n in said[:60]]}]
        else:
            big, small = V.count(rows)
            st = v["state"]
            pill = ("Next click", "warn") if st["files"] else ("In the game", "good") if st["in"] and st["on"] else ("Switched off", "warn") if st["in"] else ("Not in the game", "dim")
            head, _x, tail = st["say"].partition(": ")                          # a long reason needs both lines of the card
            tail = tail[:1].upper() + tail[1:] or "Never played in BO7 yet. A match has to show how it sounds"
            secs = [{"title": "How it stands", "note": "", "cards": [{"key": "count", "name": big, "sub": small, "image": sign(self.root, 0xE9D9)},
                                                                     {"key": "state", "name": head, "sub": tail, "image": sign(self.root, 0xE946), "pill": pill}]}]
            for how, title in (("own", "Own voice"), ("kind", "A voice of the same kind"), ("silent", "No recordings, silent"), ("bo7", "No recordings, BO7's voice")):
                them = [r for r in rows if r["how"] == how]
                part = them if how in ("own", "kind") else them[:60]
                shown += part
                secs.append({"title": title, "note": note(len(them)) if part != them else "%d" % len(them), "cards": [self.voice_card(r) for r in part]})
        self.choir.set_sections([s for s in secs if s["cards"]], v["bad"] or (v["state"]["say"] if not t else "No hero and no line has this in it."))
        idle = not self.want5
        self.want5 = [r for r in shown if "v%d" % r["idx"] not in self.photos and os.path.isfile(r.get("picture") or "")]
        if self.want5 and idle:
            self.root.after(10, self.voice_faces)

    def voice_faces(self):
        for r in self.want5[:6]:
            self.photos["v%d" % r["idx"]] = portrait(self.root, r["picture"], 80)
        self.want5 = self.want5[6:]
        if len(self.want5) % 24 < 6:
            rest, self.want5 = self.want5, [None]                               # the drawing must not start this again
            self.draw_voices()
            self.want5 = rest
        if self.want5:
            self.root.after(15, self.voice_faces)

    def voice_click(self, key, b):
        import bw_hero_voices as V
        if key == "back":
            self.talk = None
        elif key == "count":
            return U.dialog(self.root, self.app, "%s." % V.count(self.voices["people"])[0], detail="%s. BO7 takes the voice of the operator under the hero; the voice script switches that off for every hero it knows." % V.count(self.voices["people"])[1])
        elif key == "state":
            return U.dialog(self.root, self.app, self.voices["state"]["say"], detail="The recordings are yours and stay on this PC: %s" % self.voices["state"]["folder"])
        elif key.startswith("l:"):
            return self.hear(key[2:]) if b == "play" else None
        else:
            r = next(r for r in self.voices["people"] if "v%d" % r["idx"] == key)
            if not r["speaker"]:
                return None
            self.talk = r["idx"]
        self.choir.cv.yview_moveto(0)
        return self.draw_voices()

    def hear(self, rel):
        import bw_hero_voices as V
        if self.busy and not self.waiting:                                      # a file that is open here cannot be written there
            return self.wait()
        f = self.line_file({"rel": rel})

        def run():
            try:
                V.play(f)
            except Exception as e:  # noqa: BLE001 - every reason is shown
                self.q.put(("say", "This line cannot be played: %s" % e))
        threading.Thread(target=run, daemon=True).start()
        return None

    # ---------------------------------------------------------------- my characters
    def cast_page(self, parent):
        self.tiles = U.Rack(parent, "My characters", "Gold = the zombies wear it. A click on the button changes that; it counts after the big button on the first page.",
                            self.pick, right=self.find_place, tile=236, tile_h=226)
        self.read_cast()
        return self.tiles

    def find_place(self, parent):
        self.find2 = U.Search(parent, "Search a character ...", self.typed2, width=24)
        return self.find2

    def typed2(self, text):
        self.words2 = text.lower()
        self.draw_cast()

    def read_cast(self):
        try:
            self.people, self.names = self.C.cast(), dict(self.C.looks())
        except Exception as e:  # noqa: BLE001
            self.shell.console.say("The characters could not be read: %s" % e, "bad")
            self.people, self.names = [], {}
        self.draw_cast()
        self.wait_for = [c for c in self.people if c["picture"] and c["model"] not in self.photos]
        self.portraits()

    def portraits(self):
        """a few pictures at a time, so the window never stops"""
        for c in self.wait_for[:6]:
            self.photos[c["model"]] = portrait(self.root, c["picture"])
        more = bool(self.wait_for)
        self.wait_for = self.wait_for[6:]
        if more:
            if not self.wait_for or len(self.wait_for) % 18 < 6:
                self.draw_cast()
            self.root.after(15, self.portraits)

    def draw_cast(self):
        by, n = {}, 0
        for c in self.people:
            if self.words2 and not all(w in ("%s %s %s" % (c["name"], c["era"], c["model"])).lower() for w in self.words2.split()):
                continue
            chosen = bool(c["looks"])
            on = chosen and c["on"]                                             # the game has no model of a pack that is off
            n += on
            by.setdefault(c["looks"][0] if chosen else "", []).append({
                "key": c["model"], "name": c["name"], "sub": c["era"] or c["model"], "lit": on, "image": self.photos.get(c["model"]),
                "pill": ("Big", "warn") if c["big"] else None,
                "buttons": [{"id": "z", "text": "Zombies wear it" if on else "Chosen, pack is off" if chosen else "Put on zombies", "kind": "soft" if on else "neutral", "on": c["star_wars"],
                             "tip": "Stays on Harvest Feast" if not c["star_wars"] else
                             "%s points. A full round of big ones can cost frames." % format(c["verts"], ",") if c["big"] else
                             "The zombies wear it when its character pack is switched on. Click to take it off the zombies" if chosen and not on else
                             "Click to take it off the zombies" if on else "Click and the zombies wear it"}]})
        secs = [{"title": self.names.get(k, k), "note": "%d" % len(v), "cards": v} for k, v in by.items() if k]
        secs.sort(key=lambda s: s["title"])
        if by.get(""):
            secs.append({"title": "Operators only", "note": "the zombies do not wear these", "cards": by[""]})
        self.tiles.set_sections(secs, "No character has this in its name." if self.people else
                                "No character is loaded. Switch a character pack on in the Kronos Library.")

    def pick(self, model, b):
        if b != "z":
            return
        if self.busy:
            return U.dialog(self.root, self.app, "Please wait until the big button is done.")
        if self.writer():
            return None
        c = next(c for c in self.people if c["model"] == model)
        try:
            ok, text = self.C.set_zombie(model, not c["looks"])
        except (OSError, ValueError, KeyError) as e:
            ok, text = False, "The settings could not be saved: %s" % e
        if not ok:
            return U.dialog(self.root, self.app, text, icon="warning")
        self.shell.console.say("%s: %s" % (c["name"], text if text != "saved" else "the zombies wear it" if not c["looks"] else "not on the zombies any more"),
                               "good" if text == "saved" else "warn")
        self.people = self.C.cast()
        self.draw_cast()

    # ---------------------------------------------------------------- end
    def close(self):
        if self.waiting and U.dialog(self.root, self.app, "Your characters are not in the game yet.", (("wait", "Keep waiting", "primary"), ("end", "Close and forget it", "neutral")),
                                     icon="question", cancel="wait", detail="This window must stay open: it goes on when the way is free.") != "end":
            return
        if self.waiting:                                                        # nothing is being written yet; the thread looks at halt after it cleared waiting
            self.halt.set()
            if self.waiting:
                self.busy = False
        if self.busy:
            return U.dialog(self.root, self.app, "Files are being written into the game folder. Please wait until it is done.", icon="warning")
        if self.adding:
            return self.wait()
        super().close()


class Parade(tk.Canvas):
    """some of the characters the zombies wear, next to each other on their projectors; they change every few seconds"""
    STEP = 118

    def __init__(self, parent):
        super().__init__(parent, bg=U.BG, highlightthickness=0, bd=0, height=120)
        self.files, self.at, self.kept, self.job = [], 0, {}, None
        self.bind("<Configure>", lambda e: self.draw())
        self.after(6000, self.turn)

    def show(self, files):
        if files != self.files:
            self.files, self.at = files, 0
            self.draw()

    def turn(self):
        if self.winfo_viewable() and len(self.files) > self.room():
            self.at = (self.at + 1) % len(self.files)
            self.draw()
        self.after(3500, self.turn)

    def room(self):
        return max(1, (self.winfo_width() - 10) // self.STEP)

    def draw(self):
        self.delete("all")
        w, h, n = self.winfo_width(), self.winfo_height(), min(self.room(), len(self.files))
        if w < 60 or h < 90 or not n:
            return
        pad = U.look_of(self).art("PAD_ON")
        x0 = (w - n * self.STEP) // 2 + self.STEP // 2
        for i in range(n):
            f = self.files[(self.at + i) % len(self.files)]
            if f not in self.kept:
                self.kept[f] = portrait(self, f, 88)
            x = x0 + i * self.STEP
            self.create_image(x, h // 2 + 58, anchor="s", image=pad)
            if self.kept[f] is not None:
                self.create_image(x, h // 2 + 44, anchor="s", image=self.kept[f])


def cut_out(im):
    """the plain grey behind a portrait goes, the figure stays: filled from the upper corners as long as the colour is the same"""
    from PIL import Image, ImageDraw, ImageFilter
    if im.getchannel("A").getextrema()[0] < 250:
        return im                                                           # it has its own cut-out
    im = im.copy()
    im.thumbnail((256, 256), Image.LANCZOS)
    w, h = im.size
    rgb, key = im.convert("RGB"), (255, 0, 254)
    for x, y in ((1, 1), (w - 2, 1), (1, h // 3), (w - 2, h // 3), (w // 2, 1)):
        if rgb.getpixel((x, y)) != key and sum(abs(a - b) for a, b in zip(rgb.getpixel((x, y)), im.getpixel((1, 1)))) < 40:
            ImageDraw.floodfill(rgb, (x, y), key, thresh=30)
    r, g, b = rgb.split()
    hit = Image.eval(r, lambda v: 255 if v == 255 else 0)
    from PIL import ImageChops
    hit = ImageChops.darker(hit, ImageChops.darker(Image.eval(g, lambda v: 255 if v == 0 else 0), Image.eval(b, lambda v: 255 if v == 254 else 0)))
    share = hit.histogram()[255] / float(w * h)
    if not .05 < share < .92:                                               # no plain background, or it ran through the figure
        return im
    im.putalpha(ImageChops.invert(hit).filter(ImageFilter.GaussianBlur(.8)))
    return im


def portrait(root, path, high=96):
    """the operator's portrait for a tile, 92 pixels high, with soft lower edge"""
    try:
        from PIL import Image, ImageTk
        with Image.open(path) as im:
            im = im.convert("RGBA")
            im = cut_out(im)
            box = im.getchannel("A").getbbox()
            im = im.crop(box) if box else im
            im.thumbnail((210 * high // 96, high), Image.LANCZOS)
        a, h = im.getchannel("A"), im.size[1]
        fade = Image.new("L", (1, h), 255)
        for y in range(max(0, h - 14), h):
            fade.putpixel((0, y), int(255 * (h - y) / 15))
        from PIL import ImageChops
        im.putalpha(ImageChops.multiply(a, fade.resize(im.size)))
        return ImageTk.PhotoImage(im, master=root)
    except Exception:  # noqa: BLE001 - no Pillow or a broken picture: a tile without a picture
        return None


if __name__ == "__main__":
    H.main("Character Studio", App)
