"""Kronos Merge Tool: somebody sends you a mod (zip, .7z or folder), you drop it here, it goes into your game.

Double-click the desktop shortcut "Kronos Merge Tool", or drop the file on the shortcut. A clean mod goes in at once and is switched on; only when it
would replace or clash with something does the tool ask. Every change has an Undo. The work is in kronos_merge_core.py.
"""
if __name__ == "__main__":  # the shared Blackwing look (tools/bw_ui.py); off with --classic or BW_UI=0
    try:
        import bw_ui
        bw_ui.install("Kronos Merge Tool")
    except Exception:  # noqa: BLE001 - said below, this window needs it
        pass
import os
import queue
import sys
import threading
import tkinter as tk
import traceback
from tkinter import filedialog, messagebox

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import bw_ui as U  # noqa: E402
import kronos_merge_core as K  # noqa: E402

APP = "Kronos Merge Tool"
PILL = {"ok": ("Clean", "good"), "ask": ("Needs your OK", "warn"), "have": ("You have it", "dim"), "no": ("Not added", "bad"), "in": ("In your game", "good")}


# ------------------------------------------------------------------------------------------------ files dropped on the window
class Drop:
    """Windows' own file drop on a Tk window. The window procedure only notes the names; the window looks at them from its own timer"""

    def __init__(self, root, take):
        self.root, self.take, self.got = root, take, []
        import ctypes
        import ctypes.wintypes as w
        self.u, self.s = ctypes.WinDLL("user32"), ctypes.WinDLL("shell32")
        proc = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, w.HWND, w.UINT, ctypes.c_size_t, ctypes.c_ssize_t)
        self.u.GetAncestor.restype, self.u.GetAncestor.argtypes = w.HWND, [w.HWND, w.UINT]
        self.u.SetWindowLongPtrW.restype, self.u.SetWindowLongPtrW.argtypes = ctypes.c_void_p, [w.HWND, ctypes.c_int, ctypes.c_void_p]
        self.u.CallWindowProcW.restype, self.u.CallWindowProcW.argtypes = ctypes.c_ssize_t, [ctypes.c_void_p, w.HWND, w.UINT, ctypes.c_size_t, ctypes.c_ssize_t]
        self.s.DragAcceptFiles.argtypes = [w.HWND, w.BOOL]
        self.s.DragQueryFileW.argtypes = [ctypes.c_size_t, w.UINT, w.LPWSTR, w.UINT]
        self.s.DragFinish.argtypes = [ctypes.c_size_t]
        self.hwnd = self.u.GetAncestor(root.winfo_id(), 2)

        def inner(h, m, a, b):
            if m == 0x233:                                                  # WM_DROPFILES
                try:
                    for i in range(min(50, self.s.DragQueryFileW(a, 0xFFFFFFFF, None, 0))):
                        n = self.s.DragQueryFileW(a, i, None, 0) + 1
                        t = ctypes.create_unicode_buffer(n)
                        self.s.DragQueryFileW(a, i, t, n)
                        self.got.append(t.value)
                    self.s.DragFinish(a)
                except Exception:  # noqa: BLE001 - never an error out of a window procedure
                    pass
                return 0
            return self.u.CallWindowProcW(self.old, h, m, a, b)
        self.proc = proc(inner)
        self.old = self.u.SetWindowLongPtrW(self.hwnd, -4, ctypes.cast(self.proc, ctypes.c_void_p))
        self.s.DragAcceptFiles(self.hwnd, True)
        root.bind("<Destroy>", self.end, add="+")
        self.look()

    def end(self, e):
        if e.widget is self.root and self.old:
            self.u.SetWindowLongPtrW(self.hwnd, -4, self.old)               # Tk gets its own procedure back before the window goes
            self.old = None

    def look(self):
        if self.got:
            g, self.got = self.got, []
            self.take(g)
        self.root.after(120, self.look)


# ------------------------------------------------------------------------------------------------ the window
class Tool:
    def __init__(self, root, game=None):
        self.root, self.q, self.back, self.now = root, queue.Queue(), queue.Queue(), None
        self.game = game or K.Game()
        self.found, self.added, self.msg = [], set(), []
        root.title(APP)
        root.geometry("1180x780")
        root.minsize(900, 600)
        self.shell = U.Shell(root, "Kronos Merge Tool", [("add", "Add a mod", self.add_page), ("tools", "My tools", self.tools_page), ("mods", "My mods", self.mods_page), ("history", "History", self.history_page)])
        self.shell.on_show = lambda k: (k == "history" and self.fill_history(), k == "mods" and self.fill_mods(), k == "tools" and self.look_tools())
        threading.Thread(target=self.worker, daemon=True).start()
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.pump()
        try:
            root.update_idletasks()
            self.drop = Drop(root, self.sent)
        except Exception:  # noqa: BLE001 - the two buttons do the same
            self.drop = None

    def close(self):
        if self.now and U.dialog(self.root, "Still working", self.now + " is not finished. Please let it finish.", (("stay", "Keep it open", "primary"), ("go", "Close anyway", "danger")),
                                 icon="warning", cancel="stay") != "go":
            return
        for r in self.found:
            K.tidy(r.get("folder") or "")
        self.root.destroy()

    # -- one job after the other, away from the window
    def do(self, label, work, done, fail=None):
        self.q.put((label, work, done, fail))

    def worker(self):
        while True:
            label, work, done, fail = self.q.get()
            self.back.put(("start", label))
            try:
                r = work(lambda x: self.back.put(("part", x) if isinstance(x, (int, float)) else ("say", x)))
                self.back.put(("done", done, r))
            except BaseException as e:  # noqa: BLE001 - shown to the owner
                if not isinstance(e, K.Stop):
                    traceback.print_exc()
                self.back.put(("fail", fail, e))

    def pump(self):
        try:
            for _ in range(100):
                m = self.back.get_nowait()
                c = self.shell.console
                if m[0] == "start":
                    self.now = m[1]
                    U.status(self.root, m[1] + " ...", "info")
                    c.progress(-1)
                elif m[0] == "say":
                    U.status(self.root, m[1][:150], "info")
                elif m[0] == "part":
                    c.progress(min(1, m[1]) if m[1] >= 0 else -1)
                else:
                    self.now = None
                    c.progress(None)
                    if m[0] == "done":
                        U.status(self.root, "Done", "good")
                        m[1] and m[1](m[2])
                    else:
                        U.status(self.root, str(m[2])[:140], "bad")
                        m[1](m[2]) if m[1] else self.tell("That did not work", str(m[2]), "error")
        except queue.Empty:
            pass
        except tk.TclError:
            return
        self.root.after(60, self.pump)

    def tell(self, title, text, icon="info"):
        U.dialog(self.root, title, text, icon=icon)

    # -- Add a mod
    def add_page(self, parent):
        self.list = U.CardList(parent, "Add a mod", "Drop what somebody sent you anywhere on this window: a .zip, a .7z or a folder.", self.act, right=self.buttons)
        self.list.set_sections([], "Drop a mod here.\n\nIt gets checked, your old files are kept, and it goes in and on.\nPrograms and install scripts are never run.")
        return self.list

    def buttons(self, parent):
        f = tk.Frame(parent, bg=U.BG)
        U.Button(f, text="Pick a file", kind="primary", command=self.pick_file).pack(side="left", padx=(0, 8))
        U.Button(f, text="Pick a folder", kind="neutral", command=self.pick_folder).pack(side="left")
        return f

    def pick_file(self):
        p = filedialog.askopenfilenames(parent=self.root, title="What did they send you?", filetypes=[("Mods", "*.zip *.7z *.rar *.tar"), ("All files", "*.*")])
        p and self.sent(list(p))

    def pick_folder(self):
        p = filedialog.askdirectory(parent=self.root, title="The folder they sent you")
        p and self.sent([p])

    def sent(self, paths):
        self.shell.show("add")
        for p in paths:
            self.do("Checking " + os.path.basename(p.rstrip("\\/")), lambda say, p=p: K.check(p, self.game, progress=say), self.checked,
                    lambda e, p=p: (self.found.insert(0, {"sent": p, "mods": [], "notes": [str(e)], "elsewhere": [], "bad": True}), self.fill()))

    def checked(self, r):
        for x in self.found:
            if x["sent"] == r["sent"] and x.get("folder") and not any(m.get("busy") for m in x["mods"]):
                K.tidy(x["folder"])
        self.found = [x for x in self.found if x["sent"] != r["sent"]]
        self.found.insert(0, r)
        clean = [m for m in r["mods"] if m["verdict"] == "ok"]
        self.fill()
        run = self.game.running()
        if clean and not run:                                              # "it just adds it"
            self.put(r, clean)
        elif clean:
            self.tell("Close %s first" % run, "%s ready to go in. Close %s, then press Add." % (" and ".join(m["name"] for m in clean) + (" is" if len(clean) == 1 else " are"), run), "warning")

    def put(self, r, mods):
        for m in mods:
            m["busy"] = True
        self.fill()

        def done(_rec):
            for m in mods:
                m.pop("busy", None)
                m["in"] = True
            self.fill()
            self.tell("Added", "%s in your game and switched on.%s\n\nDon't like it? Press Undo in History." % (
                " and ".join(m["name"] for m in mods) + (" is" if len(mods) == 1 else " are"), "" if len(mods) == len([m for m in r["mods"] if m["verdict"] in ("ok", "ask") or m.get("in")]) else
                "\nThe others need your OK, see the list."), "good")

        def fail(e):
            for m in mods:
                m.pop("busy", None)
            self.fill()
            self.tell("Nothing was added", str(e), "error")
        self.do("Adding " + ", ".join(m["name"] for m in mods), lambda say: K.add(mods, self.game, r["sent"], say), done, fail)

    def fill(self):
        s = []
        for i, r in enumerate(self.found):
            cards = []
            for j, m in enumerate(r["mods"]):
                why = m["no"] or m["ask"] if m["verdict"] != "have" else m["tell"]
                st = "in" if m.get("in") else m["verdict"]
                b = [{"id": "more", "text": "Details"}]
                if m.get("busy"):
                    b.append({"id": "wait", "text": "Adding", "on": False})
                elif st in ("ok", "ask"):
                    b.append({"id": "add", "text": "Update" if m["old"] else "Add", "kind": "primary"})
                cards.append({"key": "%d.%d" % (i, j), "name": m["name"] + (" " + m["version"] if m["version"] else ""), "pill": PILL[st], "buttons": b,
                              "sub": (why[0] if why and st != "in" else (("by %s  ·  " % m["author"]) if m["author"] else "") + K.says(m))})
            for t in r["notes"] + [t for _k, _n, t in r["elsewhere"]]:
                cards.append({"key": "%d.n%d" % (i, len(cards)), "name": "Could not be read" if r.get("bad") else "Good to know", "sub": t, "pill": None, "buttons": []})
            if not r["mods"] and not r.get("bad"):
                cards.insert(0, {"key": "%d.none" % i, "name": "There is no Kronos mod in it", "sub": "A Kronos mod is a folder with a mod.json in it.", "pill": ("Nothing added", "warn"), "buttons": []})
            s.append({"title": K.label_of(r["sent"]), "note": "", "cards": cards})
        self.list.set_sections(s)

    def act(self, key, b):
        i, j = key.split(".")
        if not j.isdigit() or b == "wait":
            return
        r = self.found[int(i)]
        m = r["mods"][int(j)]
        if b == "add":
            run = self.game.running()
            if run:
                return self.tell("Close %s first" % run, "Mods can only go in while it is closed.", "warning")
            if m["ask"] and U.dialog(self.root, "Update %s?" % m["name"] if m["old"] else "Add %s?" % m["name"], "\n\n".join(m["ask"] + m["tell"]),
                                     (("yes", "Update" if m["old"] else "Add it", "primary"), ("no", "Not now", "neutral")), icon="question", cancel="no") != "yes":
                return
            return self.put(r, [m])
        t = [m["about"]] if m["about"] else []
        t += m["no"] + (m["ask"] if m["verdict"] != "have" else []) + m["tell"]
        ch = m.get("change")
        if ch and m["verdict"] != "have":
            t.append("%d files change, %d are new, %d go away." % (len(ch["changed"]), len(ch["new"]), len(ch["gone"])))
        self.tell(m["name"], "\n\n".join(t) or K.says(m), {"no": "error", "ask": "warning"}.get(m["verdict"], "info"))

    # -- My tools: is what my tools make really in the game, and one button for what is not
    def tools_page(self, parent):
        self.seen = None
        self.tools = U.CardList(parent, "My tools", "What each of your tools puts in the game, looked up in your game folder right now.", self.tool_act, right=self.tools_button)
        self.tools.set_sections([], "Looking ...")
        return self.tools

    def tools_button(self, parent):
        f = tk.Frame(parent, bg=U.BG)
        U.Button(f, text="Put everything in", kind="primary", command=self.all_in).pack(side="left", padx=(0, 8))
        U.Button(f, text="Look again", kind="neutral", command=self.look_tools).pack(side="left")
        return f

    def look_tools(self):
        import bw_in_game as I

        def fail(e):
            self.seen = None
            self.tools.set_sections([], str(e))
        self.do("Looking at your game", lambda say: I.look(self.game), self.fill_tools, fail)

    def fill_tools(self, r):
        self.seen, s = r, []
        n = {k: [x for x in r["rows"] if x["state"] == k] for k in ("off", "missing", "on", "helper")}
        wait = [{"key": "scripts", "name": "Your newest scripts are not in the game yet", "sub": "%s changed. Press Put everything in." % K.many(len(r["scripts"]), "thing"),
                 "pill": ("Waiting", "warn"), "buttons": [{"id": "why", "text": "Details"}]}] if r["scripts"] else []
        for x in n["off"] + n["missing"]:
            fits = x["state"] == "off" and x["folders"][0] in r["todo"]
            wait.append({"key": x["id"], "name": x["name"], "sub": x["why"] or ("%s is switched off. It fits." % x["folders"][0] if fits else x["words"]),
                         "pill": ("Switched off", "warn") if x["state"] == "off" else ("Not there", "bad"),
                         "buttons": [{"id": "why", "text": "Details"}] + ([{"id": "one", "text": "Switch on", "kind": "primary"}] if fits else [])})
        if wait:
            s.append({"title": "Not in the game", "note": str(len(wait)), "cards": wait})
        s.append({"title": "In your game", "note": str(len(n["on"])), "cards": [{"key": x["id"], "name": x["name"], "sub": x["what"][:1].upper() + x["what"][1:], "lit": True, "pill": ("On", "good"),
                                                                              "buttons": [{"id": "why", "text": "Details"}]} for x in n["on"]]})
        s.append({"title": "Helpers", "note": "%d, they put nothing in the game" % len(n["helper"]), "cards": [
            {"key": x["id"], "name": x["name"], "sub": x["what"].replace("tooling: ", "")[:1].upper() + x["what"].replace("tooling: ", "")[1:], "pill": None, "buttons": []} for x in n["helper"]]})
        self.tools.set_sections([x for x in s if x["cards"]])

    def tool_act(self, key, b):
        if not self.seen:
            return
        if key == "scripts":
            return self.tell("Not in the game yet", "\n".join(self.seen["scripts"][:12]))
        x = next(x for x in self.seen["rows"] if x["id"] == key)
        if b == "one":
            return self.go_in([x["folders"][0]], False)
        self.tell(x["name"], "%s\n\n%s" % (x["what"][:1].upper() + x["what"][1:] + ".", x["why"] or ("In: " + x["words"] if x["state"] == "on" else x["words"])), {"on": "good", "missing": "error"}.get(x["state"], "warning"))

    def all_in(self):
        r = self.seen
        if not r:
            return self.look_tools()
        if r["todo"] or r["scripts"]:
            return self.go_in(r["todo"], bool(r["scripts"]))
        left = [x for x in r["rows"] if x["state"] in ("off", "missing")]
        self.tell("Nothing to do" if left else "Everything is in", "%d of your tools have their work in the game.%s" % (
            len([x for x in r["rows"] if x["state"] == "on"]), "\n\nThese cannot go in now:\n" + "\n".join("- %s: %s" % (x["name"], x["why"] or x["words"]) for x in left[:8]) if left else ""), "info" if left else "good")

    def go_in(self, folders, scripts):
        run = self.game.running()
        if run:
            return self.tell("Close %s first" % run, "This can only be done while it is closed.", "warning")
        t = (["Your newest scripts get checked and written. That takes a few minutes. A copy of the old ones is kept."] if scripts else []) + (["This gets switched on:\n" + "\n".join("- " + d for d in folders)] if folders else [])
        if U.dialog(self.root, "Put it in your game?", "\n\n".join(t), (("yes", "Put it in", "primary"), ("no", "Not now", "neutral")), icon="question", cancel="no") != "yes":
            return
        import bw_in_game as I

        def done(_r):
            self.look_tools()
            self.tell("Done", "It is in for the next start of BO7." + ("\n\nHistory > Undo switches it off again." if folders else ""), "good")

        def fail(e):
            self.look_tools()
            self.tell("That did not work", str(e), "error")
        self.do("Putting it in", lambda say: I.put_in(self.game, folders, scripts, say), done, fail)

    # -- My mods
    def mods_page(self, parent):
        self.find = ""
        self.mods = U.CardList(parent, "My mods", "Everything in your Kronos mods folder. Switch a mod on or off for the next start of BO7.", self.switch, right=lambda p: U.Search(p, "Search mods", self.search))
        return self.mods

    def search(self, t):
        self.find = t.lower()
        self.fill_mods()

    def fill_mods(self):
        try:
            sw, rows = self.game.switches(), {True: [], False: []}
            for d in self.game.folders():
                try:
                    j = K.read_json(os.path.join(self.game.mods, d, "mod.json"))
                    j = j if isinstance(j, dict) else {}
                except (OSError, ValueError):
                    j = {}
                name, on = str(j.get("name") or d), self.game.on(d, sw)
                if self.find and self.find not in (name + " " + d).lower():
                    continue
                base = d in K.LOADER
                rows[on].append({"key": d, "name": name, "sub": "%s%s" % (d, "  ·  by %s" % j["author"] if j.get("author") else ""), "lit": on, "pill": ("On", "good") if on else ("Off", "dim"),
                                 "buttons": [{"id": "off" if on else "on", "text": "Switch off" if on else "Switch on", "kind": "neutral" if on else "primary", "on": not base, "tip": "All mods need this one" if base else ""}]})
            self.mods.set_sections([{"title": t, "note": str(len(rows[o])), "cards": rows[o]} for o, t in ((True, "On"), (False, "Off")) if rows[o]], "No mod fits that.")
        except K.Stop as e:
            self.mods.set_sections([], str(e))

    def switch(self, d, b):
        if b not in ("on", "off"):
            return
        need = []
        if b == "on":
            f = K.mod_facts(os.path.join(self.game.mods, d), d)
            f.update(turn_on=[])
            after, now = K.load_after([f], self.game), K.load_after([], self.game)
            if after["scripts"] > K.SCRIPTS:
                need.append("With it you have %d scripts on. Kronos takes %d, so some would not run." % (after["scripts"], K.SCRIPTS))
            for k, (p, z) in after["maps"].items():
                p0, z0 = now["maps"].get(k, (0, 0))
                if (p > K.POINTS and p > p0) or (z > K.ZONES and z > z0):
                    need.append("Too many models on %s: BO7 may crash when the match starts." % k)
            if need and U.dialog(self.root, "Switch it on anyway?", "\n\n".join(need), (("no", "Leave it off", "primary"), ("yes", "Switch on", "danger")), icon="warning", cancel="no") != "yes":
                return
        try:
            self.game.switch({d: b == "on"})
            U.status(self.root, "%s is %s" % (d, b), "good")
        except K.Stop as e:
            self.tell("That did not work", str(e), "error")
        self.fill_mods()

    # -- History
    def history_page(self, parent):
        self.hist = U.CardList(parent, "History", "What this tool added. Undo puts everything back the way it was.", self.undo)
        return self.hist

    def fill_history(self):
        days, rows = {}, K.receipts(self.game, False)
        word = {"in": ("In your game", "good"), "undone": ("Undone", "dim"), "put back": ("Failed, put back", "warn"), "broken": ("Needs a look", "bad"), "started": ("Not finished", "warn")}
        for r in rows[:200]:
            days.setdefault(r["when"][:10], []).append({"key": r["id"], "name": ", ".join(m["name"] for m in r["mods"]) or r.get("title") or r["sent"], "sub": "%s  ·  from %s" % (r["when"][11:16], r["sent"]),
                                                       "pill": word.get(r["state"], (r["state"], "dim")), "buttons": [{"id": "undo", "text": "Undo"}] if r["state"] == "in" else []})
        self.hist.set_sections([{"title": d, "note": "", "cards": c} for d, c in days.items()], "Nothing added yet.")

    def undo(self, rid, b):
        if b == "undo" and U.dialog(self.root, "Undo this?", "What it added goes out again, and what it replaced or switched comes back.", (("yes", "Undo", "primary"), ("no", "Not now", "neutral")), icon="question", cancel="no") == "yes":
            self.do("Undo", lambda say: K.undo(self.game, rid, say), lambda _r: self.fill_history(), lambda e: (self.fill_history(), self.tell("That did not work", str(e), "error")))


def main():
    root = tk.Tk()
    if getattr(root, "_bw_look", None) is None:                             # started with --classic: this window is only there in the new look
        U.install(APP)
        root.destroy()
        root = tk.Tk()
    for p in (os.path.join(HERE, "kronos_merge.ico"),):
        if os.path.isfile(p):
            try:
                root.iconbitmap(p)
            except tk.TclError:
                pass
    try:
        t = Tool(root)
        t.game.ready()
    except K.Stop as e:
        messagebox.showerror(APP, str(e))
        return
    got = [a for a in sys.argv[1:] if os.path.exists(a)]                    # dropped on the desktop icon
    if got:
        root.after(400, lambda: t.sent(got))
    root.mainloop()


if __name__ == "__main__":
    main()
