"""bw_procs.py - our own helper programs as one group: low priority, several side by side, all held still while BO7 is open, all stopped at once, none left behind when the window closes.
It only ever touches programs that were started through it (they are in one Windows job, their own helpers too). Nothing else on the PC is opened or changed.
  g = Group(); code, lines = g.run([...]); g.hold(); g.go(); g.stop()"""
import contextlib, ctypes as C, hashlib, os, subprocess, tempfile, threading, time

QUIET = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
STUCK = -9                                                       # exit code of a helper that had to be ended


class _Limit(C.Structure):                                       # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
    _fields_ = [("times", C.c_int64 * 2), ("flags", C.c_uint32), ("sizes", C.c_size_t * 2), ("active", C.c_uint32), ("affinity", C.c_size_t), ("priority", C.c_uint32 * 2), ("io", C.c_uint64 * 6), ("memory", C.c_size_t * 4)]


class _Memory(C.Structure):                                      # MEMORYSTATUSEX
    _fields_ = [("length", C.c_uint32), ("load", C.c_uint32)] + [(k, C.c_uint64) for k in ("total", "free", "page", "page_free", "virtual", "virtual_free", "more")]


def free_memory():
    """bytes of RAM nobody uses right now"""
    try: m = _Memory(length=C.sizeof(_Memory)); return m.free if C.windll.kernel32.GlobalMemoryStatusEx(C.byref(m)) else 4 << 30
    except (AttributeError, OSError): return 4 << 30


def side_by_side(each, most, keep=6 << 30):
    """how many helpers of this size (bytes of RAM each) can work next to each other; some RAM and some threads stay for the owner"""
    return max(1, min(most, (os.cpu_count() or 4) * 3 // 5, int((free_memory() - keep) // each)))


def alive(pid):
    """does a program with this number run now?"""
    if os.name != "nt":
        try: os.kill(pid, 0); return True
        except OSError: return False
    k = C.WinDLL("kernel32"); k.OpenProcess.restype, k.OpenProcess.argtypes = C.c_void_p, [C.c_uint32, C.c_int, C.c_uint32]; k.GetExitCodeProcess.argtypes, k.CloseHandle.argtypes = [C.c_void_p, C.c_void_p], [C.c_void_p]
    h, code = k.OpenProcess(0x1000, False, pid), C.c_uint32(0)                                                         # only to ask for its state
    if not h: return False
    try: return bool(k.GetExitCodeProcess(h, C.byref(code))) and code.value == 259
    finally: k.CloseHandle(h)


@contextlib.contextmanager
def turn(what, wait=None):
    """only one of our programs at a time is in here with this name; when one is killed inside, its place is free again. wait: called once when another one is in"""
    if os.name != "nt": yield; return
    import msvcrt
    with open(os.path.join(tempfile.gettempdir(), "bw_turn_%s.lock" % hashlib.sha1(str(what).lower().encode()).hexdigest()[:16]), "a+b") as f:
        while True:
            try: f.seek(0); msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1); break
            except OSError:
                if wait: wait(); wait = None
                time.sleep(.03)
        try: yield
        finally: f.seek(0); msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


class Group:
    def __init__(self):
        self.lock, self.free, self.procs, self.held, self.stopped = threading.RLock(), threading.Event(), set(), [], False; self.free.set(); self.job = None
        if os.name != "nt": return
        self.k, self.nt = C.WinDLL("kernel32", use_last_error=True), C.WinDLL("ntdll")
        for f, r, a in ((self.k.CreateJobObjectW, C.c_void_p, [C.c_void_p, C.c_wchar_p]), (self.k.AssignProcessToJobObject, C.c_int, [C.c_void_p, C.c_void_p]), (self.k.SetInformationJobObject, C.c_int, [C.c_void_p, C.c_int, C.c_void_p, C.c_uint32]),
                        (self.k.QueryInformationJobObject, C.c_int, [C.c_void_p, C.c_int, C.c_void_p, C.c_uint32, C.c_void_p]), (self.k.TerminateJobObject, C.c_int, [C.c_void_p, C.c_uint32]), (self.k.OpenProcess, C.c_void_p, [C.c_uint32, C.c_int, C.c_uint32]), (self.k.IsProcessInJob, C.c_int, [C.c_void_p, C.c_void_p, C.c_void_p]),
                        (self.k.CloseHandle, C.c_int, [C.c_void_p]), (self.nt.NtSuspendProcess, C.c_long, [C.c_void_p]), (self.nt.NtResumeProcess, C.c_long, [C.c_void_p])): f.restype, f.argtypes = r, a
        self.job = self._new_job()

    def _new_job(self):
        """the programs in a job go when its last handle goes: when this program ends, however it ends"""
        job, q = self.k.CreateJobObjectW(None, None), _Limit(flags=0x2000)
        if job: self.k.SetInformationJobObject(job, 9, C.byref(q), C.sizeof(q))
        return job

    def pids(self):
        """the helpers that run now, with the helpers they started"""
        if not self.job: return []
        n = 4096; buf = (C.c_uint64 * (n + 1))()                                                                      # two 32 bit counts, then the numbers
        if not self.k.QueryInformationJobObject(self.job, 3, buf, C.sizeof(buf), None): return []
        return [int(x) for x in buf[1:1 + (buf[0] >> 32)]]

    def start(self, cmd, **more):
        """like subprocess.Popen, but quiet and in the group. None when the group is stopped"""
        self.free.wait()
        with self.lock:
            if self.stopped: return None
            p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, creationflags=QUIET, **more); self.procs.add(p); p.own_job = None
            if self.job:
                self.k.AssignProcessToJobObject(self.job, int(p._handle)); p.own_job = self._new_job()                  # a job inside the job: this helper with the helpers it starts
                if p.own_job: self.k.AssignProcessToJobObject(p.own_job, int(p._handle))
            if not self.free.is_set(): self._hold()                                                                   # BO7 came in this very moment
            return p

    def run(self, cmd, line=None, quiet=None, **more):
        """-> (exit code, lines). line: called with every line at once. quiet = seconds: a helper that says nothing for so long is stuck, it is ended with everything it started (code STUCK); the time BO7 is open does not count"""
        p = self.start(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", **more)
        if p is None: return -1, []
        out, last, over, stuck = [], [time.monotonic()], None, False
        def read():
            for ln in p.stdout:
                out.append(ln.rstrip("\n")); last[0] = time.monotonic()
                if line: line(out[-1])
        t = threading.Thread(target=read, daemon=True); t.start()
        try:
            while t.is_alive():
                t.join(1); now = time.monotonic()
                if not self.free.is_set(): last[0] = now; continue
                if p.poll() is not None: over = over or now
                stuck = stuck or bool(quiet and over is None and now - last[0] > quiet)
                if stuck or over and now - over > 10: self.end(p)                                                     # over: it is done, but something it started still holds its line
            return (STUCK if stuck else p.wait()), out
        finally:
            self.end(p); p.stdout.close(); self.procs.discard(p)

    def end(self, p):
        """one helper and everything it started"""
        with self.lock:
            if p.own_job: self.k.TerminateJobObject(p.own_job, 1); self.k.CloseHandle(p.own_job); p.own_job = None
            if p.poll() is None: p.kill()

    def _hold(self):
        for _round in range(20):                                                                                      # a helper may start another one while we count
            new = [q for q in self.pids() if q not in dict(self.held)]
            if not new: return
            for q in new:
                h = self.k.OpenProcess(0x0800 | 0x1000, False, q); inside = C.c_int(0)                                # PROCESS_SUSPEND_RESUME + ask for its job
                if not h: continue
                if self.k.IsProcessInJob(h, self.job, C.byref(inside)) and inside.value and self.nt.NtSuspendProcess(h) == 0: self.held.append((q, h))
                else: self.k.CloseHandle(h)

    def hold(self):
        """all helpers stand still where they are, new ones wait. They go on with go()"""
        with self.lock:
            self.free.clear()
            if self.job: self._hold()

    def go(self):
        with self.lock:
            for _q, h in reversed(self.held): self.nt.NtResumeProcess(h); self.k.CloseHandle(h)
            self.held = []; self.free.set()

    def stop(self):
        """end all helpers now"""
        with self.lock:
            self.stopped = True
            if self.job: self.k.TerminateJobObject(self.job, 1)
            for p in list(self.procs):
                if p.poll() is None: p.kill()
            for _q, h in self.held: self.k.CloseHandle(h)
            self.held = []; self.free.set()
