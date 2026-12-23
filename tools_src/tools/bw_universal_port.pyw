"""Universal Port: a gun, a character or a map of any game -> one checked folder (tools/bw_port). A window over `py -m bw_port`.
Files in, files out: it never writes into BO7 and starts no game."""
if __name__ == "__main__":  # the shared Blackwing look (tools/bw_ui.py)
    try:
        import bw_paths
        __file__ = bw_paths.real_file(__file__)     # in an EXE: the project's folder, not the temporary one
        import bw_ui
        bw_ui.install()
    except Exception:  # noqa: BLE001 - App needs it and says so
        pass
import json
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, ttk

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import bw_paths
import bw_ui as U
from bw_studio_host import FROZEN, python, tools_dir

NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)

KINDS = (("weapon", "Gun"), ("operator", "Character"), ("map", "Map"))
TYPES = [("Models and maps", "*.cast *.semodel *.xmodel_export *.glb *.gltf *.fbx *.obj *.map"), ("All files", "*.*")]
AUTO = "find out by itself"
GUNS = {"Assault rifle": "ar", "SMG": "smg", "Pistol": "pistol", "Shotgun": "shotgun", "Sniper": "sniper", "Machine gun": "lmg"}
SIDES = {"Light side": "LIGHT", "Dark side": "DARK"}
UNITS = {"Metres": "m", "Centimetres": "cm", "Millimetres": "mm", "Inches": "in"}
OLD_MODE = {"Keep the Extinction places as data": "preserve", "Zombies only": "zombies"}
SAY = {"weapon": "A gun of Call of Duty (.cast, .semodel, .xmodel_export) or of any other game (.glb, .gltf, .fbx, .obj).",
       "operator": "A character with or without bones. His hand gets the bone that holds the gun.",
       "map": "A map of Call of Duty (GrayWolf .glb, Husky .obj, BO3 .map) or of any other game. Without Zombies it gets zones, doors, spawners, box, perks and power."}


def command(kind, source, out, name="", choice="", units="", places=""):
    """the line that does the work; choice = the words of the box in this window"""
    a = python() + ["-X", "utf8", "-u", "-m", "bw_port", kind, source, "--out", out]
    if name.strip():
        a += ["--name", name.strip()]
    if kind == "weapon" and choice in GUNS:
        a += ["--set", "archetype=" + GUNS[choice]]
    if kind == "operator" and choice in SIDES:
        a += ["--set", "faction=" + SIDES[choice]]
    if kind == "map":
        a += ["--extinction", OLD_MODE.get(choice, "preserve")]
        if units in UNITS:
            a += ["--units", UNITS[units]]
        if places.strip():
            a += ["--entities", places.strip()]
    return a


def work(argv):
    """start it in the real tools folder; an EXE needs the start that leaves its own Python behind"""
    kw = dict(cwd=tools_dir(), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    if FROZEN:
        from map_port import packed
        return packed._popen(argv, **kw)
    return subprocess.Popen(argv, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"), creationflags=NOWIN | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0), **kw)


def result(lines):
    """the last JSON the tool printed -> {result, manifest, problems}"""
    text = "\n".join(lines)
    at = text.rfind("\n{")
    try:
        return json.loads(text[at:])
    except ValueError:
        return None


def words(res):
    """what a person has to know: [(text, tag)]"""
    if res is None:
        return [("It stopped before the end. The last line above says why.", "bad")]
    out = [("Everything that can be checked in files is right." if res["result"] == "PASS" else "Not finished: something is wrong with the result.", "good" if res["result"] == "PASS" else "bad")]
    out += [("  " + p, "bad") for p in res["problems"]]
    with open(res["manifest"], encoding="utf-8") as f:
        m = json.load(f)
    look = [f for f in m["flags"] if f["level"] != "info"]
    if look:
        out.append(("Please look at this:", "warn"))
        out += [("  %s: %s" % (f["where"], f["text"]), "warn") for f in look]
    if m["kind"] != "map":
        gone = [k for k, c in m["animations"].items() if c["method"] != "source"]
        if gone:
            out.append(("Moves BO7 plays itself: " + ", ".join(gone), ""))
        if m["kind"] == "weapon":
            out.append(("Its own moves and sounds are kept in the folder. BO7 can not load new ones yet: there it uses those of its own gun.", ""))
    out.append(("These are files. Nothing of it was seen in BO7 yet.", ""))
    return out


class App:
    def __init__(self, root):
        self.root, self.kind, self.q, self.run, self.lines, self.folder = root, "weapon", queue.Queue(), None, [], ""
        root.title("Universal Port")
        root.geometry("1040x760")
        root.minsize(820, 620)
        root.configure(bg=U.BG)
        U.PageHead(root, "Universal Port", "A gun, a character or a map of any game becomes one checked folder. Nothing goes into BO7 here.").pack(fill="x")
        f = tk.Frame(root, bg=U.BG)
        f.pack(fill="x", padx=26)
        f.columnconfigure(1, weight=1)
        pick = tk.Frame(f, bg=U.BG)
        pick.grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, 4))
        self.v = {k: tk.StringVar(root) for k in ("kind", "source", "out", "name", "choice", "units", "places")}
        self.v["kind"].set("weapon")
        for k, t in KINDS:
            ttk.Radiobutton(pick, text=t, value=k, variable=self.v["kind"], command=self.turn).pack(side="left", padx=(0, 18))
        self.say = tk.Label(f, bg=U.BG, fg=U.DIM, anchor="w", justify="left", wraplength=900)
        self.say.grid(row=1, column=0, columnspan=4, sticky="w", pady=(0, 8))
        self.line(f, 2, "File or folder", "source", ("File ...", self.file), ("Folder ...", self.dir))
        self.line(f, 3, "Result goes to", "out", ("Folder ...", self.to))
        self.line(f, 4, "Name", "name")
        self.what = tk.Label(f, bg=U.BG, fg=U.FG, anchor="w")
        self.what.grid(row=5, column=0, sticky="w", pady=4)
        self.box = ttk.Combobox(f, textvariable=self.v["choice"], state="readonly", width=38)
        self.box.grid(row=5, column=1, sticky="w", pady=4)
        self.extra = tk.Frame(root, bg=U.BG)
        g = self.extra
        g.columnconfigure(1, weight=1)
        self.line(g, 0, "Places (JSON)", "places", ("File ...", lambda: self.v["places"].set(filedialog.askopenfilename(parent=root, filetypes=[("Places", "*.json *.map_ents *.txt")]) or self.v["places"].get())))
        tk.Label(g, text="Unit of the file", bg=U.BG, fg=U.FG, anchor="w").grid(row=1, column=0, sticky="w", pady=4)
        ttk.Combobox(g, textvariable=self.v["units"], state="readonly", width=38, values=[AUTO, *UNITS]).grid(row=1, column=1, sticky="w", pady=4)
        self.v["units"].set(AUTO)
        self.go = U.Hero(root, "Make the folder", "", self.start)
        self.go.pack(fill="x", padx=26, pady=10)
        self.stop = ttk.Button(root, text="Stop", command=self.halt)
        self.open = ttk.Button(root, text="Open the folder", command=lambda: os.startfile(self.folder))
        self.text = tk.Text(root, height=12, bg=U.FIELD, fg=U.FG, relief="flat", font=("Consolas", 9), wrap="word", state="disabled")
        self.text.pack(fill="both", expand=True, padx=26, pady=(0, 16))
        for t, c in (("good", U.GOOD), ("bad", U.BAD), ("warn", U.WARN)):
            self.text.tag_configure(t, foreground=c)
        self.v["out"].set(os.path.join(bw_paths.work_dir(), "universal_port"))
        self.turn()
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.tick()

    def line(self, f, row, name, key, *buttons):
        tk.Label(f, text=name, bg=U.BG, fg=U.FG, anchor="w", width=16).grid(row=row, column=0, sticky="w", pady=4)
        ttk.Entry(f, textvariable=self.v[key]).grid(row=row, column=1, sticky="ew", pady=4)
        for i, (t, c) in enumerate(buttons):
            ttk.Button(f, text=t, command=c).grid(row=row, column=2 + i, padx=(8, 0))

    def turn(self):
        self.kind = self.v["kind"].get()
        self.say.config(text=SAY[self.kind])
        name, rows = {"weapon": ("Kind of gun", [AUTO, *GUNS]), "operator": ("Side", [AUTO, *SIDES]), "map": ("Extinction map", list(OLD_MODE))}[self.kind]
        self.what.config(text=name)
        self.box.config(values=rows)
        self.v["choice"].set(rows[0])
        if self.kind == "map":
            self.extra.pack(fill="x", padx=26, before=self.go)
        else:
            self.extra.pack_forget()

    def file(self):
        p = filedialog.askopenfilename(parent=self.root, filetypes=TYPES)
        if p:
            self.v["source"].set(p)

    def dir(self):
        p = filedialog.askdirectory(parent=self.root)
        if p:
            self.v["source"].set(p)

    def to(self):
        p = filedialog.askdirectory(parent=self.root)
        if p:
            self.v["out"].set(p)

    def put(self, text, tag=""):
        self.text.config(state="normal")
        self.text.insert("end", text + "\n", tag)
        self.text.see("end")
        self.text.config(state="disabled")

    def start(self):
        if self.run:
            return
        s, o = self.v["source"].get().strip(), self.v["out"].get().strip()
        if not os.path.exists(s) or not o:
            return U.dialog(self.root, "Universal Port", "Pick the file or folder first, and where the result goes.", icon="info")
        self.text.config(state="normal")
        self.text.delete("1.0", "end")
        self.text.config(state="disabled")
        self.open.pack_forget()
        self.lines = []
        try:
            argv = command(self.kind, s, o, *(self.v[k].get() for k in ("name", "choice", "units", "places")))
            self.run = work(argv)
        except Exception as e:  # noqa: BLE001 - no Python on this PC, or no such folder
            self.run = None
            return U.dialog(self.root, "Universal Port", str(e), icon="error")
        self.go.set("Working ...", "a gun takes seconds, a big map up to half an hour", on=False)
        self.stop.pack(before=self.text, anchor="w", padx=26, pady=(0, 6))
        threading.Thread(target=self.read, args=(self.run,), daemon=True).start()

    def read(self, p):
        for ln in p.stdout:
            self.q.put(ln.rstrip())
        self.q.put(p.wait())

    def tick(self):
        try:
            while True:
                x = self.q.get_nowait()
                if isinstance(x, int):
                    self.done()
                else:
                    self.lines.append(x)
                    if x[:1] not in "{}" and not x.startswith(' "'):
                        self.put(x)
        except queue.Empty:
            pass
        self.after = self.root.after(120, self.tick)

    def done(self):
        self.run = None
        self.go.set("Make the folder", "", on=True)
        self.stop.pack_forget()
        res = result(self.lines)
        self.put("")
        for t, tag in words(res):
            self.put(t, tag)
        if res:
            self.folder = os.path.dirname(res["manifest"])
            self.open.pack(before=self.text, anchor="w", padx=26, pady=(0, 6))

    def halt(self):
        if self.run:                                             # its helpers for the pictures go with it
            subprocess.run(["taskkill", "/PID", str(self.run.pid), "/T", "/F"], capture_output=True, creationflags=NOWIN)

    def close(self):
        if self.run and U.dialog(self.root, "Universal Port", "It is still working. Stop it?", buttons=(("no", "Keep working", ""), ("yes", "Stop", "danger")), cancel="no") != "yes":
            return
        self.halt()
        self.root.after_cancel(self.after)
        self.root.destroy()


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
