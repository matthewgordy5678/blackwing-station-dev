"""Blackwing Character Studio: operators, zombies, classes, voices and teammates in one window.

    Start          one button puts your characters on the zombies; below it: is everything ready, and what did the last match do
    My characters  every character that is loaded; one click and the zombies wear it (or not)
    All tools      the single tools, each opens as a page of this window (bw_studio_host.py)
The facts come from bw_characters.py, the writing is done by the Enemy Maker's own build (enemy_build.py): same checks, same backup."""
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

WRITERS = {"enemy_maker", "round_maker"}                                 # these write the same script
GROUPS = [
    ("Operators", "who you play, in the lobby and in the match", [
        ("character_maker", "Character Maker", "Names, eras, portraits, perks and outfits", 0xE77B, "hero operator skin body"),
        ("voice_maker", "Voice Maker", "Voice lines for every operator", 0xE720, "sound speak"),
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
STEPS = [("data checks", "Check the settings"), ("GSC written", "Write the script"), ("builtins", "Every game function exists"),
         ("GSC compiles", "Compile it"), ("copied into the mod", "Back up, then put it into the mod"),
         ("GSC bundles rebuilt", "Pack the scripts the game loads (1 to 6 minutes)"), ("switch", "Switch the zombie looks on")]
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
CLOSED = "BO7 is open. Close it first."


class App(H.Host):
    def __init__(self, root, pick=""):
        import bw_characters
        self.C, self.busy, self.q, self.words2, self.photos, self.people = bw_characters, False, queue.Queue(), "", {}, []
        super().__init__(root, "Character Studio", GROUPS, "Operators, zombies, classes, voices and teammates in one window.", pick,
                         first=[("start", "Start", self.start_page), ("cast", "My characters", self.cast_page)], gold=("character_maker", "enemy_maker"))
        self.on_page = self.came
        root.bind("<FocusIn>", lambda e: self.came(self.shell.key) if e.widget is root else None, add="+")
        self.pump()

    def came(self, key):
        """something may have changed in a tool or in the Kronos Library meanwhile"""
        if self.busy or key not in ("start", "cast"):
            return
        self.C.S._PACKS.clear()
        if key == "start":
            self.look()
        elif hasattr(self, "tiles"):
            self.read_cast()

    # ---------------------------------------------------------------- start
    def start_page(self, parent):
        f = tk.Frame(parent, bg=U.BG)
        U.PageHead(f, "Star Wars zombies", "Your own characters on the zombies, and the operators you play. Close BO7, press the button, play.").pack(fill="x")
        mid = tk.Frame(f, bg=U.BG)
        mid.pack(fill="x", padx=26, pady=(4, 6))
        left = tk.Frame(mid, bg=U.BG)
        left.pack(side="left", fill="both", expand=True)
        self.hero = U.Hero(left, "Put them into the game", "The zombies wear your characters from the next match on", self.go)
        self.hero.pack(fill="x")
        row = tk.Frame(left, bg=U.BG)
        row.pack(fill="x", pady=(12, 0))
        self.off_b = U.Button(row, text="Zombies: characters off", kind="neutral", command=self.off)
        self.off_b.pack(side="left")
        self.undo_b = U.Button(row, text="Undo the last write", kind="neutral", command=self.undo)
        self.undo_b.pack(side="left", padx=8)
        self.parade = Parade(left)
        self.parade.pack(fill="both", expand=True, pady=(10, 0))
        self.track = U.StepTrack(mid, [(k, t) for k, t in STEPS], bg=U.BG, width=470)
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
            self.parade.show([c["picture"] for c in self.C.cast() if c["looks"] and c["picture"]])
        except Exception:  # noqa: BLE001 - only decoration
            pass
        done = all(st == "ok" for _k, st, _h, _t in now)
        stop = any(st == "bad" for _k, st, _h, _t in now)
        self.hero.set(text="Put them into the game", sub="Something still stops it: see the red line below" if stop else
                      "Everything is in. Press it again after you change something" if done else "The zombies wear your characters from the next match on")

    def fact(self, key, _b):
        if key in ("pack", "switch", "script"):
            self.shell.show("cast")

    def go(self):
        # the share the player chose stays; only when nothing was ever chosen all round zombies get a character
        self.run([["build", "--apply"], ["swz", "on", "--own", "1"] + ([] if self.C.B.sw_values() else ["--pct", "100"])],
                 "The zombies wear your characters in the next match.")

    def undo(self):
        if U.dialog(self.root, self.app, "Put the zombie script from before the last write back into the game?",
                    (("yes", "Undo", "primary"), ("no", "Keep it", "neutral")), icon="question", cancel="no") == "yes":
            self.run([["restore"]], "The script from before is back.")

    def off(self):
        self.shell.console.say(self.C.B.sw_switch(None, own=False), "info")
        self.shell.console.say("The zombies keep their BO7 bodies. The big button brings your characters back.", "info")
        self.look()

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
        self.hero.set(text="Working ...", sub="This takes one to six minutes", on=False)
        self.track.set(STEPS[0][0], "run") if len(jobs) > 1 else None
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
                self.heard(m[1], m[2]) if m[0] == "line" else self.ended(m[1], m[2])
        except queue.Empty:
            pass
        finally:
            self.root.after(120, self.pump)

    def ended(self, ok, text):
        self.busy = False
        for k, (st, _n) in list(self.track.state.items()):                      # nothing runs any more
            if st == "run":
                self.track.set(k, "wait" if ok else "bad", "" if ok else "stopped here")
        for b in (self.off_b, self.undo_b):
            b.configure(state="normal")
        self.hero.set(on=True)
        self.shell.console.say(text, "good" if ok else "bad")
        self.look()
        if not ok:
            U.dialog(self.root, self.app, text, icon="error", detail=self.bad or None)

    bad = ""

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
            for i, (k, _t) in enumerate(STEPS):
                if w[1].startswith(k):
                    self.track.set(k, "ok" if w[0] == "PASS" else "bad", "" if w[0] == "PASS" else "stopped here")
                    if w[0] == "PASS" and job != "restore" and i + 1 < len(STEPS) and STEPS[i + 1][0] not in self.track.state:
                        self.track.set(STEPS[i + 1][0], "run")
            if w[0] == "FAIL":
                self.bad = w[1]
        if s.strip():
            self.shell.console.say(s, "bad" if w[0] == "FAIL" else "info")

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
            on = bool(c["looks"])
            n += on
            by.setdefault(c["looks"][0] if on else "", []).append({
                "key": c["model"], "name": c["name"], "sub": c["era"] or c["model"], "lit": on, "image": self.photos.get(c["model"]),
                "pill": ("Big", "warn") if c["big"] else None,
                "buttons": [{"id": "z", "text": "Zombies wear it" if on else "Put on zombies", "kind": "soft" if on else "neutral", "on": c["star_wars"],
                             "tip": "Stays on Harvest Feast" if not c["star_wars"] else
                             "%s points. A full round of big ones can cost frames." % format(c["verts"], ",") if c["big"] else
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
        if self.busy:
            return U.dialog(self.root, self.app, "The scripts are being written into the game. Please wait until it is done.", icon="warning")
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
