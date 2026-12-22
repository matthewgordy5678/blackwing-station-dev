"""One tool as a page of another window (Blackwing Map Studio). The tool stays its own program (its own file, its own process): a tool
that stops cannot take the others with it, and nothing inside the tools had to be changed. bw_ui.py does the other half (page_of).

    p = Page(parent, ["pythonw", "...map_maker.pyw"], cwd, name)     a frame; start() runs it
    p.ask_close()                                                    the tool closes the way its own X does (it may ask to save)
    p.on_end(text) / p.on_stay() / p.on_ready()                      set by the window around it"""
import ctypes
import os
import subprocess
import tempfile
import time
import tkinter as tk

import bw_ui as U

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
u32 = ctypes.WinDLL("user32", use_last_error=True)
k32.CreateEventW.restype = ctypes.c_void_p
k32.CreateEventW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_wchar_p]
k32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint]
k32.SetEvent.argtypes = [ctypes.c_void_p]
k32.CloseHandle.argtypes = [ctypes.c_void_p]
u32.GetWindow.restype = ctypes.c_void_p
u32.GetWindow.argtypes = [ctypes.c_void_p, ctypes.c_uint]
u32.PostMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t]
u32.SetForegroundWindow.argtypes = [ctypes.c_void_p]
ENUM = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)
u32.EnumWindows.argtypes = [ENUM, ctypes.c_void_p]
u32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint)]
u32.IsWindowVisible.argtypes = [ctypes.c_void_p]
FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_count = [0]


def windows_of(pid):
    """the visible windows of its own that a program has (a question, a file dialog; not its page)"""
    out = []

    def one(h, _x):
        p = ctypes.c_uint()
        u32.GetWindowThreadProcessId(h, ctypes.byref(p))
        if p.value == pid and u32.IsWindowVisible(h):
            out.append(h)
        return 1
    u32.EnumWindows(ENUM(one), None)
    return out


class Page(tk.Frame):
    """the place where a tool lives; until it is ready a cover says so"""
    SLOW = 90          # seconds until the cover says that this takes long

    def __init__(self, parent, argv, cwd, name, env=None):
        super().__init__(parent, bg=U.BG)
        self.argv, self.cwd, self.name, self.extra = list(argv), cwd, name, dict(env or {})
        self.on_end = self.on_stay = self.on_ready = lambda *a: None
        self.proc, self.ready, self.asked, self.err, self.events = None, False, 0.0, None, {}
        self.home = None
        self.cover = tk.Canvas(self, bg=U.BG, highlightthickness=0, bd=0)
        self.cover.place(x=0, y=0, relwidth=1, relheight=1)
        self.cover.bind("<Configure>", lambda e: self._paint())
        self.words, self.beat, self.bad = "Opening %s ..." % name, 0, ""
        self.buttons = tk.Frame(self.cover, bg=U.BG)
        U.Button(self.buttons, text="Try again", kind="primary", command=self.start).pack(side="left", padx=4)
        U.Button(self.buttons, text="Open it in its own window", kind="neutral", command=self.outside).pack(side="left", padx=4)

    # ---- start and end
    def start(self):
        self.drop()
        self.bad, self.ready, self.asked, self.began, self.ended = "", False, 0.0, time.monotonic(), False
        self.home = tk.Frame(self, bg=U.BG, container=True)
        self.home.place(x=0, y=0, relwidth=1, relheight=1)
        tk.Misc.lift(self.cover)
        self.update_idletasks()
        _count[0] += 1
        key = "Local\\bw_page_%d_%d_%d" % (os.getpid(), _count[0], int(time.time()))
        self.events = {n: k32.CreateEventW(None, 0, 0, "%s_%s" % (key, n)) for n in ("close", "stay", "ready")}
        self.err = tempfile.TemporaryFile()
        env = dict(os.environ, BW_EMBED=str(self.home.winfo_id()), BW_EMBED_KEY=key, PYTHONDONTWRITEBYTECODE="1", **self.extra)
        try:
            self.proc = subprocess.Popen(self.argv, cwd=self.cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                         stderr=self.err, creationflags=FLAGS, close_fds=True)
        except OSError as e:
            return self.fail("It could not be started: %s" % e)
        self._look()

    def outside(self):
        """the tool as a window of its own, like before"""
        try:
            subprocess.Popen(self.argv, cwd=self.cwd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             creationflags=FLAGS, close_fds=True)
        except OSError as e:
            return self.fail("It could not be started: %s" % e)
        self.on_end("")

    def alive(self):
        return self.proc is not None and self.proc.poll() is None

    def ask_close(self):
        if not self.alive() or not self.ready:
            self.leave()
            return
        self.asked = time.monotonic()
        k32.SetEvent(self.events["close"])

    def asking(self):
        """the tool shows a question or a file dialog: brought to the front"""
        w = windows_of(self.proc.pid) if self.alive() else []
        if w:
            u32.SetForegroundWindow(w[0])
        return bool(w)

    def leave(self):
        """a tool that never became a page: when it has a window of its own somebody may be working in it, so it goes on without us"""
        if self.alive() and windows_of(self.proc.pid):
            self.proc = None
            return True
        self.kill()
        return False

    def kill(self):
        if self.alive():
            self.ended = True
            self.proc.kill()
            self.proc.wait(5)

    def drop(self):
        for h in self.events.values():
            k32.CloseHandle(h)
        self.events = {}
        if self.err is not None:
            self.err.close()
            self.err = None
        if self.home is not None:
            self.home.destroy()
            self.home = None

    def destroy(self):
        self.leave() if not self.ready else self.kill()
        self.drop()
        super().destroy()

    def fail(self, text):
        self.bad = text
        tk.Misc.lift(self.cover)
        self._paint()

    def _hit(self, n):
        return bool(self.events.get(n)) and k32.WaitForSingleObject(self.events[n], 0) == 0

    def _look(self):
        if not self.winfo_exists() or self.proc is None:
            return
        code = self.proc.poll()
        if code is not None:
            self.proc = None
            if code == 0 or self.asked or self.ended:
                self.on_end("")
                return
            self.err.seek(0)
            said = self.err.read().decode("utf-8", "replace").strip()
            self.fail("%s\n\n%s" % ("It stopped by itself." if self.ready else "It stopped while it was opening.", said[-700:] or "code %d" % code))
            return
        if not self.ready and self._hit("ready"):
            self.ready = True
            tk.Misc.lift(self.home)
            self.on_ready()
        if self.asked and self._hit("stay"):
            self.asked = 0.0
            self.on_stay()
        if not self.ready:
            self.beat += 1
            wait = time.monotonic() - self.began
            self.words = "Opening %s ..." % self.name if wait < self.SLOW else "%s takes long to open (%d s). It is still working." % (self.name, wait)
            self._paint()
        self.after(120, self._look)

    def _paint(self):
        c, w, h = self.cover, self.cover.winfo_width(), self.cover.winfo_height()
        c.delete("all")
        if w < 80:
            return
        L = U.look_of(self)
        U.sky(c)
        U.planet(c, w, h)
        y = h // 2 - (60 if self.bad else 20)
        c.create_text(w // 2, y, text=U.spaced(self.name), fill="#ff8f88" if self.bad else U.GOLD, font=L.font(18, semi=True))
        if self.bad:
            c.create_text(w // 2, y + 34, anchor="n", text=self.bad, fill=U.FG, font=L.font(10), width=min(760, w - 80), justify="center", tags="why")
            c.create_window(w // 2, min(h - 40, c.bbox("why")[3] + 34), window=self.buttons)
        else:
            k = abs(self.beat % 40 - 20) / 20.0
            U.saber(c, w // 2 - 150, y + 34, int(90 + 210 * k))
            c.create_text(w // 2, y + 66, text=self.words, fill=U.DIM, font=L.font(10))


def beside(argv, cwd):
    """a tool that only shows a web page or a short box: started next to this window"""
    subprocess.Popen(argv, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=FLAGS, close_fds=True)
