"""The window that holds many tools: Blackwing Map Studio and Blackwing Character Studio are made of this.

A studio gives its groups of tools; every tool opens as a page of the one window and stays its own program (bw_embed.py), so nothing
about what the tools do has changed and each can still be started alone.

    Host(root, "Map Studio", GROUPS, "what the first page says", pick="map_maker")
    main("Map Studio", lambda root, pick: Host(...))"""
import os
import sys
import time
import tkinter as tk
from tkinter import ttk

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import bw_embed  # noqa: E402
import bw_tool_catalog as catalog
import bw_ui as U  # noqa: E402

FROZEN = getattr(sys, "frozen", False)


def tools_dir():
    """the tools folder; an EXE starts the real tools of the workbench"""
    if FROZEN:
        import bw_paths
        return os.path.join(bw_paths.workbench(), "tools")
    return HERE


def python():
    """argv of the Python that runs the tools"""
    if FROZEN:
        from map_port import packed
        return packed.python()
    p = os.path.join(os.path.dirname(sys.executable), "python.exe")
    return [p if os.path.isfile(p) else sys.executable]


def sign(widget, code, lit=False):
    """a sign of Windows' own symbol font as a hologram picture; without Pillow or the font there is just no picture"""
    look = U.look_of(widget)
    col = U.GOLD if lit else U.HOLO

    def make():
        import io
        from PIL import Image, ImageDraw, ImageFilter, ImageFont
        font = ImageFont.truetype(os.path.join(os.environ.get("WINDIR", "C:/Windows"), "Fonts", "segmdl2.ttf"), 54)
        a = Image.new("L", (120, 92), 0)
        ImageDraw.Draw(a).text((60, 46), chr(code), font=font, fill=255, anchor="mm")
        rgb = tuple(int(col[i:i + 2], 16) for i in (1, 3, 5))
        im = Image.new("RGBA", a.size, rgb + (0,))
        px = a.load()
        for y in range(0, a.size[1], 3):                                # scan lines
            for x in range(a.size[0]):
                px[x, y] = px[x, y] * 6 // 10
        glow = a.filter(ImageFilter.GaussianBlur(7)).point(lambda v: min(255, int(v * .9)))
        im.putalpha(glow)
        top = Image.new("RGBA", a.size, tuple(c + (255 - c) * 45 // 100 for c in rgb) + (0,))
        top.putalpha(a)
        out = io.BytesIO()
        Image.alpha_composite(im, top).save(out, "PNG")
        return out.getvalue()
    try:
        return look.photo(("sign", code, col), make)
    except Exception:  # noqa: BLE001
        return None


class Host:
    """groups = [(head, note, [(file in tools/ without .pyw, name, one line, sign code of Segoe MDL2 Assets, words for the search)])]
    beside = tools that only show a web page or a short box: started next to the window
    first = pages of the studio itself before the tools page: [(key, label, builder(parent))]; gold = tools with a gold button"""

    def __init__(self, root, short, groups, line, pick="", beside=(), first=(), gold=(), all_name="All tools"):
        self.root, self.pages, self.closing, self.words = root, {}, False, ""
        self.library = catalog.Library(tools_dir())
        self.library_mode = tk.StringVar(root, value=catalog.FILTERS[0])
        self.short, self.groups, self.line, self.beside, self.gold, self.all_name = short, groups, line, set(beside), set(gold), all_name
        self.app = "Blackwing " + short
        self.tools = {t[0]: t for _g, _n, ts in groups for t in ts}
        self.fixed = [(k, n) for k, n, _b in first] + [("home", all_name)]
        self.on_page = lambda key: None
        root.title(self.app)
        w, h = min(1860, root.winfo_screenwidth() - 40), min(1040, root.winfo_screenheight() - 90)      # the widest tools need 1600 beside the side bar
        root.geometry("%dx%d+%d+%d" % (w, h, (root.winfo_screenwidth() - w) // 2, max(0, (root.winfo_screenheight() - h) // 3)))
        root.minsize(1000, 660)
        self.shell = U.Shell(root, short, list(first) + [("home", all_name, self.home)], width=212)
        self.shell.on_show = self.shown
        root.protocol("WM_DELETE_WINDOW", self.close)
        for k in ("<Control-Tab>", "<Control-Shift-Tab>"):
            root.bind(k, lambda e, d=1 if k == "<Control-Tab>" else -1: self.turn(d))
        root.bind_all("<ButtonPress-1>", self.keys_here, add="+")
        self.shown(self.shell.key)
        self.own_title()
        if pick in self.tools:
            root.after(200, self.open, pick)

    def keys_here(self, e):
        """after a tool on a page had the keyboard, Tk would leave it there: a click on our own part takes it back"""
        w = e.widget
        if isinstance(w, tk.Misc) and w.winfo_toplevel() is self.root:
            w.after_idle(lambda: w.winfo_exists() and w.focus_force())

    def own_title(self):
        """a tool on a page sets the title of its window, and Windows gives that to the window around it: ours comes back"""
        if self.root.title() != self.app:
            self.root.title(self.app)
        self.titles = self.root.after(400, self.own_title)

    # ---- the first page
    def home(self, parent):
        note = self.line
        if self.tools:
            note = "%d tools%s" % (len(self.tools), ("  •  " + self.line) if self.line else "")
        self.rack = U.Rack(parent, self.all_name if len(self.fixed) > 1 else self.short, note,
                           self.click, right=self.search, tile=236, tile_h=226)
        self.fill()
        return self.rack

    def search(self, parent):
        wrap = tk.Frame(parent, bg=U.BG)
        self.find = U.Search(wrap, "Search tools", self.typed, width=16)
        self.find.pack(side="left")
        view = ttk.Combobox(wrap, state="readonly", width=10, textvariable=self.library_mode, values=catalog.FILTERS[:3])
        view.pack(side="left", padx=(6, 0))
        view.bind("<<ComboboxSelected>>", lambda e: self.refresh_library())
        self.find.e.bind("<Return>", self.open_match)
        U.Button(wrap, text="External Tools", kind="soft", padx=10, pady=4, font=("Segoe UI", 9),
                 command=self.show_external_tools).pack(side="left", padx=(8, 0))
        U.Button(wrap, text="Disk Space", kind="soft", padx=10, pady=4, font=("Segoe UI", 9),
                 command=self.show_disk_space).pack(side="left", padx=(6, 0))
        return wrap

    def show_external_tools(self):
        try:
            import bw_external_tools as ext
            text = ext.format_report(ext.scan())
        except Exception as exc:  # noqa: BLE001
            return U.dialog(self.root, self.app + " - External Tools", "Could not run external helper check:\n%s" % exc, icon="warning")
        res = U.dialog(self.root, self.app + " - External Tools", text,
                       buttons=(("copy", "Copy report", "soft"), ("ok", "OK", "primary")), icon="info", width=620)
        if res == "copy":
            try:
                self.root.clipboard_clear()
                self.root.clipboard_append(text)
                self.shell.console.say("External Tools report copied.", "good")
            except tk.TclError:
                pass

    def show_disk_space(self):
        try:
            import bw_disk_inspector as di
            text = di.format_report(di.scan(quick=True))
        except Exception as exc:  # noqa: BLE001
            return U.dialog(self.root, self.app + " - Disk Space", "Could not run disk space check:\n%s" % exc, icon="warning")
        res = U.dialog(self.root, self.app + " - Disk Space", text + "\n\nTip: for full scratch breakdown, run: py -3.12 -B tools/bw_disk_inspector.py --breakdown",
                       buttons=(("copy", "Copy report", "soft"), ("ok", "OK", "primary")), icon="info", width=660)
        if res == "copy":
            try:
                self.root.clipboard_clear()
                self.root.clipboard_append(text)
                self.shell.console.say("Disk Space report copied.", "good")
            except tk.TclError:
                pass

    def typed(self, text):
        self.words = text.lower()
        self.fill()
        self.rack.cv.yview_moveto(0)

    def refresh_library(self):
        self.library.reload()
        self.typed(self.find.get())

    def open_match(self, event):
        self.typed(self.find.get())
        if catalog.words(self.words) and len(self.visible_keys) == 1:
            self.open(self.visible_keys[0])
        return "break"

    def fill(self):
        there, secs = tools_dir(), []
        self.visible_keys = []
        for head, note, tools in self.library.select(self.groups, self.words, self.library_mode.get()):
            cards = []
            for key, name, line, code, more in tools:
                self.visible_keys.append(key)
                here, on = os.path.isfile(os.path.join(there, key + ".pyw")), key in self.pages
                cards.append({"key": key, "name": name, "sub": line, "lit": on, "image": sign(self.root, code, on),
                              "pill": ("Open", "good") if on else None if here else ("Not here", "dim"),
                              "buttons": [{"id": "open", "text": "Go to it" if on else "Open", "kind": "soft" if on else "primary" if key in self.gold else "neutral",
                                           "on": on or here, "tip": line},
                                          {"id": "pin", "text": "Unpin" if key in self.library.pins else "Pin", "kind": "neutral"}]})
            if cards:
                secs.append({"title": head, "note": note, "cards": cards})
        self.rack.set_sections(secs, "No matches. Try All tools or clear the search.")

    def click(self, key, _button):
        if _button == "pin":
            try:
                self.library.toggle(key)
                self.fill()
            except OSError as exc:
                self.shell.console.say("Could not save pin - %s" % exc, "warn")
            return
        self.open(key)

    def ready(self, key):
        try:
            self.library.opened(key)
        except OSError as exc:
            self.shell.console.say("Could not save recent tool - %s" % exc, "warn")
        self.shell.console.say("%s is ready." % self.tools[key][1], "good")

    # ---- the tools
    def open(self, key):
        if key in self.pages:
            return self.shell.show("t:" + key)
        path = os.path.join(tools_dir(), key + ".pyw")
        name = self.tools[key][1]
        error = catalog.problem(tools_dir(), key)
        if error:
            return self.shell.console.say("%s - %s" % (name, error), "bad")
        try:
            argv = python() + [path]
        except Exception as e:  # noqa: BLE001 - no Python on this PC: said by map_port
            return U.dialog(self.root, self.app, str(e), icon="error")
        if key in self.beside:
            try:
                bw_embed.beside(argv, os.path.dirname(path))
            except OSError as exc:
                return self.shell.console.say("%s - %s" % (name, exc), "bad")
            self.ready(key)
            return self.shell.console.say("%s opens beside this window." % name, "info")

        def build(parent):
            p = bw_embed.Page(parent, argv, os.path.dirname(path), name)
            p.on_end = lambda _t: self.gone(key)
            p.on_stay = lambda: self.stays(key)
            p.on_ready = lambda: self.ready(key)
            self.pages[key] = p
            p.pack(fill="both", expand=True)
            self.root.after(30, p.start)
            return p
        self.shell.pages["t:" + key] = build
        self.shell.show("t:" + key)
        self.shell.console.say("Opening %s ..." % name, "info")
        self.items()

    def items(self):
        """the side bar and the tools page say which tools are open"""
        self.shell.bar.set_items(self.fixed + [("t:" + k, self.tools[k][1]) for k in self.pages])
        self.shell.bar.select(self.shell.key)
        if hasattr(self, "rack"):
            self.fill()

    def shown(self, key):
        """the page's own actions at the foot of the side bar"""
        if key == "home" and hasattr(self, "rack"):
            self.library.reload()
            self.fill()
        bar = self.shell.bar
        bar.actions = [("Close this tool", self.shut)] if key and key.startswith("t:") else []
        bar.draw()
        self.on_page(key)

    def turn(self, d):
        keys = [k for k, _n in self.fixed] + ["t:" + k for k in self.pages]
        self.shell.show(keys[(keys.index(self.shell.key) + d) % len(keys)])

    def shut(self):
        key = self.shell.key[2:]
        p = self.pages.get(key)
        if p is None:
            return
        if p.asked and p.asking() and time.monotonic() - p.asked < 60:
            return self.shell.console.say("%s is asking you something: answer in its box." % self.tools[key][1], "warn")
        if p.asked and time.monotonic() - p.asked < 10:            # a double click on the X is no sign of trouble
            return self.shell.console.say("%s is closing ..." % self.tools[key][1], "info")
        if p.asked:                                                # asked before and still there
            if U.dialog(self.root, self.app, "%s does not answer. End it now? What you did not save in it is lost. A job it started may run on by itself." % self.tools[key][1],
                        (("wait", "Keep waiting", "primary"), ("end", "End it", "danger")), icon="warning", cancel="wait") == "end":
                p.kill()
            return
        p.ask_close()
        if not p.alive():
            self.gone(key)

    def gone(self, key):
        """the tool has ended: its page goes"""
        if key not in self.pages:
            return
        p = self.pages.pop(key)
        was = self.shell.key == "t:" + key
        if was:
            self.shell.show("home")
        self.shell.pages.pop("t:" + key, None)
        f = self.shell.built.pop("t:" + key, None)
        self.root.after_idle(lambda: (p.destroy(), f is not None and f.destroy()))
        self.items()
        if self.closing:
            self.root.after(20, self.close)
        else:
            self.shell.console.say("%s is closed." % self.tools[key][1])

    def stays(self, key):
        self.closing = False
        self.shell.console.say("%s stays open." % self.tools[key][1], "warn")

    def close(self):
        """one tool after the other is asked to close (it may want to save); a tool that stays keeps the window open"""
        if not self.pages:
            self.root.after_cancel(self.titles)
            return self.root.destroy()
        key = next(iter(self.pages))
        p = self.pages[key]
        if self.closing and p.asked:
            self.shell.show("t:" + key)
            return self.shut()
        self.closing = True
        if not p.ready or not p.alive():
            p.leave()
            return self.gone(key)
        self.shell.show("t:" + key)
        self.shell.console.say("Closing %s ..." % self.tools[key][1], "info")
        p.ask_close()


def main(short, make):
    """make(root, tool to open first or "")"""
    root = tk.Tk()
    if getattr(root, "_bw_look", None) is None:                             # --classic: this window only exists in the new look
        os.environ.pop("BW_UI", None)
        U.install(short)
        root.destroy()
        root = tk.Tk()
    make(root, next((a for a in sys.argv[1:] if not a.startswith("-")), ""))
    root.mainloop()
