"""map_copier.pyw - Map Copier: your Black Ops III maps in one list. Add a map out of your own BO3 (also one somebody made), look at it, change its light,
read a map file of a friend or give one away. Into BO7 goes a map only with Blackwing One-Click Map: the big button opens it there.
The work is done by bo3_own_map.py and own_map_share.py. This window never writes into BO7.

12-22: "Copy and play", "Copy only" and "Take my maps out of BO7" are gone. They used the old installer own_map_play.py, which deletes the packs of other maps
and puts its older script over the one in Kronos. Scripts:  map_copier.pyw --tool bo3_own_map|own_map_share|own_map_play <what that tool takes>
own_map_play only answers status and --dry here; everything else of it ends with code 2 and points to One-Click Map."""
if __name__ == "__main__":  # the shared Blackwing look (tools/bw_ui.py)
    try:
        import bw_paths
        __file__ = bw_paths.real_file(__file__)     # in an EXE: the project's folder, not the temporary one
        import bw_ui
        bw_ui.install()
    except Exception:  # noqa: BLE001 - main() needs it and says so
        pass
import multiprocessing, os, queue, re, subprocess, sys, tempfile, threading, time, tkinter as tk
from tkinter import filedialog, ttk
HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import bw_ui as U
import bw_port_ui as P
GAMES = ('WaW', 'BO1', 'BO2', 'BO3', 'CW', 'BO6')
LONG = {'WaW': 'WORLD AT WAR', 'BO1': 'BLACK OPS', 'BO2': 'BLACK OPS 2', 'BO3': 'BLACK OPS 3', 'CW': 'COLD WAR', 'BO6': 'BLACK OPS 6'}
STEPS = {'read': 'reading the map', 'solid': 'floors and walls', 'look': 'rooms and light', 'things': 'doors, machines and guns', 'sky': 'sky', 'pictures': 'card and loading screen', 'script': 'game script', 'mod': 'packing'}
TOOLS = ('bo3_own_map', 'own_map_share')                                       # all that this window starts
LIGHT = {'in BO7': 'good', 'copied': 'run', 'started': 'warn', 'not copied': 'dim'}
WHY = 'Why there: the old copy button threw other maps and newer scripts out of BO7. One-Click Map keeps them.'
GONE = ('Not done, nothing was changed. The old installer takes other maps out of BO7 and can overwrite newer script work.\n'
        'Use Blackwing One-Click Map instead: bw_one_click.pyw <map>, or bw_one_click.py run <map> / undo <map>.')


def python():
    exe = os.path.join(os.path.dirname(sys.executable), 'python.exe')
    return exe if os.path.isfile(exe) else sys.executable


def command(tool, *a):
    """a tool of ours as its own process (also from inside the EXE)"""
    if tool not in TOOLS:
        raise ValueError(GONE)
    if getattr(sys, 'frozen', False):
        return [sys.executable, '--tool', tool, *map(str, a)]
    return [python(), '-u', os.path.join(HERE, tool + '.py'), *map(str, a)]


def refused(tool, args):
    """why this --tool line may not run here, or ''. The old installer may only look (status, --dry); no tool gets the game as its output folder"""
    if tool == 'own_map_play':
        dry = '--dry' in args and not {'--', 'all', 'out'} & set(args)          # `out` does not know --dry and `all` builds before it looks at it
        return '' if dry or not args or args[0] in ('status', '-h', '--help') else GONE
    if tool == 'bo3_own_map':                                                  # its mod step would write the script straight into --mods
        for a in args:
            for p in {a, a.partition('=')[2]} - {''}:
                parts = os.path.realpath(p).lower().replace('\\', '/').split('/')
                if 'cod25' in parts or 'kronos' in parts:
                    return 'This would write into the BO7 folder: %s\n%s' % (p, GONE)
    return ''


def one_click(m):
    """opens the One-Click Map window with this map chosen. A start that fails is told; a window that stands goes on by itself"""
    if getattr(sys, 'frozen', False):
        from map_port import packed
        return packed.hand_over([m] if m else [])
    with tempfile.TemporaryFile() as err:
        p = subprocess.Popen([python(), '-B', os.path.join(HERE, 'bw_one_click.pyw'), *([m] if m else [])], cwd=HERE, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=err, creationflags=0x08000000 if os.name == 'nt' else 0)
        try:
            code = p.wait(4)
        except subprocess.TimeoutExpired:
            return 0
        if code:
            err.seek(0)
            raise RuntimeError(err.read().decode('utf-8', 'replace').strip()[-400:] or 'it ended with code %d' % code)
    return 0


class Maps(tk.Canvas):
    """the list: a headline for each game, a light and a state for each map. Mouse, wheel and arrow keys"""
    ROW = 32

    def __init__(self, parent, on_pick):
        super().__init__(parent, bg=U.BG, highlightthickness=0, bd=0, width=100, yscrollincrement=1, takefocus=1)
        self.look, self.on_pick, self.rows, self.now, self.hot = U.look_of(self), on_pick, [], None, None
        self.bind('<Configure>', lambda e: (self._bw_draw(), self.see()))
        self.bind('<Button-1>', lambda e: (self.focus_set(), self.pick(self.at(e.y))))
        self.bind('<Motion>', lambda e: self._warm(self.at(e.y)))
        self.bind('<Leave>', lambda e: self._warm(None))
        self.bind('<MouseWheel>', lambda e: self._by(-e.delta // 2))
        for k, n in (('<Up>', -1), ('<Down>', 1)):
            self.bind(k, lambda e, n=n: self.step(n))

    def set(self, rows, now):
        """rows = [(key or None for a headline, words, state)]"""
        self.rows, self.now = rows, now
        self._bw_draw()
        self.see()

    def keys(self):
        return [k for k, _t, _s in self.rows if k]

    def at(self, y):
        i = int(self.canvasy(y)) // self.ROW
        return self.rows[i][0] if 0 <= i < len(self.rows) else None

    def pick(self, key):
        if key and key != self.now:
            self.now = key
            self._bw_draw()
            self.see()
            self.on_pick()

    def step(self, n):
        ks = self.keys()
        if ks:
            self.pick(ks[max(0, min(len(ks) - 1, ks.index(self.now) + n if self.now in ks else 0))])
        return 'break'

    def see(self):
        i = next((i for i, r in enumerate(self.rows) if r[0] and r[0] == self.now), None)
        if i is None or self.winfo_height() < 50:
            return
        y, top, h = i * self.ROW, self.canvasy(0), self.winfo_height()
        if y < top + self.ROW:                                                 # with the headline above it
            self._by(y - self.ROW - top)
        elif y + self.ROW > top + h:
            self._by(y + self.ROW - top - h)

    def _by(self, n):
        if self.yview() != (0.0, 1.0):
            self.yview_scroll(int(n), 'units')

    def _warm(self, key):
        if key != self.hot:
            self.hot = key
            self.configure(cursor='hand2' if key else '')
            self._bw_draw()

    def _bw_draw(self):
        w, L, R = self.winfo_width(), self.look, self.ROW
        self.delete('all')
        if w < 60:
            return
        for i, (key, words, state) in enumerate(self.rows):
            y = i * R
            if not key:
                self.create_text(4, y + R // 2 + 3, anchor='w', text=U.spaced(words), fill=U.HOLO, font=L.font(9, semi=True))
                continue
            here = key == self.now
            if here or key == self.hot:
                self.create_image(0, y + 1, anchor='nw', image=L.box(w - 6, R - 2, 8, U.NAV if here else U.NAV_HI, U.HOLO if here else U.CARD_LINE))
            kind = LIGHT.get(state, 'dim')
            self.create_image(16, y + R // 2, image=L.ball(9, U.FAINT if kind == 'dim' else P.COL[kind]))
            f, s = L.font(10, semi=here), L.font(9)
            self.create_text(w - 18, y + R // 2, anchor='e', text=state, fill=P.COL[kind], font=s)
            self.create_text(30, y + R // 2, anchor='w', text=U.fit(words, f, w - 60 - s.measure(state)), fill=U.GOLD if here else U.FG, font=f)
        if not self.rows:
            self.create_text(w // 2, 50, text='No map with that name.', fill=U.DIM, font=L.font(10), width=w - 30, justify='center')
        self.configure(scrollregion=(0, 0, w, max(len(self.rows) * R, self.winfo_height())))


class Card(tk.Canvas):
    """the chosen map: its loading screen (or a hologram), its name, what is known about it"""

    def __init__(self, parent):
        super().__init__(parent, height=150, bg=U.BG, highlightthickness=0, bd=0)
        self.hh, self.look, self.name, self.state, self.lines, self.pic = 150, U.look_of(self), '', '', (), None
        self.bind('<Configure>', lambda e: self._bw_draw())

    def set(self, name, state, lines, pic):
        self.name, self.state, self.lines, self.pic = name, state, lines, pic
        self._bw_draw()

    def _bw_draw(self):
        w, h, L = self.winfo_width(), self.hh, self.look
        self.delete('all')
        if w < 100:
            return
        self.create_image(0, 0, anchor='nw', image=L.box(w, h, 16, U.CARD, U.CARD_LINE))
        if self.pic:
            self.create_image(12 if w < 560 else 17, h // 2, anchor='w', image=self.pic)
        x, f, s = (12 if w < 560 else 17) + (self.pic.width() if self.pic else 0) + 22, L.font(18, semi=True), L.font(10)
        y, gap = (h // 2 - 43, 24) if h > 130 else (h // 2 - 36, 21)
        self.create_text(x, y, anchor='w', text=U.fit(self.name or 'Pick a map', f, w - x - 20), fill='#ffffff', font=f)
        col = P.COL[LIGHT.get(self.state, 'dim')]
        if self.state:
            self.create_image(x + 6, y + gap + 7, image=L.ball(10, col))
        for i, t in enumerate(self.lines):
            self.create_text(x + (18 if i == 0 and self.state else 0), y + 7 + gap * (i + 1), anchor='w', text=U.fit(t, s, w - x - 34), fill=col if i == 0 else U.DIM, font=s)


class Blade(tk.Canvas):
    """a slider: the longer the blade, the more light. Mouse, wheel and arrow keys, in quarters"""

    def __init__(self, parent, words, var, low, high):
        super().__init__(parent, height=48, bg=U.CARD, highlightthickness=0, bd=0, width=120, takefocus=1, cursor='hand2')
        self.words, self.var, self.low, self.high, self.look = words, var, low, high, U.look_of(self)
        self.bind('<Configure>', lambda e: self._bw_draw())
        for k in ('<Button-1>', '<B1-Motion>'):
            self.bind(k, self._drag)
        self.bind('<MouseWheel>', lambda e: self.add(.25 if e.delta > 0 else -.25))
        for k, n in (('<Left>', -.25), ('<Right>', .25)):
            self.bind(k, lambda e, n=n: self.add(n))
        for k in ('<FocusIn>', '<FocusOut>'):
            self.bind(k, lambda e: self._bw_draw())
        var.trace_add('write', lambda *a: self.winfo_exists() and self._bw_draw())

    def put(self, v):
        self.var.set(max(self.low, min(self.high, round(v * 4) / 4)))

    def add(self, n):
        self.put(self.var.get() + n)

    def _drag(self, e):
        self.focus_set()
        self.put(self.low + (e.x - 66) / max(1, self.winfo_width() - 80) * (self.high - self.low))

    def _bw_draw(self):
        w, L, v = self.winfo_width(), self.look, self.var.get()
        self.delete('all')
        if w < 90:
            return
        self.create_text(0, 10, anchor='w', text=U.fit(self.words, L.font(10), w - 54), fill=U.FG, font=L.font(10))
        self.create_text(w - 14, 10, anchor='e', text='%g' % v, fill=U.GOLD, font=L.font(11, semi=True))
        self.create_line(66, 34, w - 14, 34, fill=U.HOLO if self.focus_get() is self else U.CARD_LINE, width=3)
        U.saber(self, 0, 34, int(66 + max(0, min(1, (v - self.low) / (self.high - self.low))) * (w - 80)))


class Light(tk.Label):
    """is BO7 running? The shared look keeps it up to date (bw_ui.watch_bo7)"""

    def status(self, text, kind='info'):
        self.configure(text='●  ' + text, fg={'good': U.GOOD, 'warn': U.WARN}.get(kind, U.HOLO))


class App(tk.Tk):
    IMPORTED = "Ready. The plan is in the list. \"Add a map\" uses it with YOUR BO3; One-Click Map makes a plan of its own."

    def __init__(self):
        super().__init__()
        import bo3_own_map as M, own_map_play as old                           # the old installer is only read here: recipe() and status()
        self.M, self.P = M, old
        self._bw_framed = True                                                 # the page head is the header; no second one above it
        self.title('Map Copier - your BO3 maps')
        self.geometry('1180x820')
        self.minsize(900, 640)
        self.q, self.proc, self.pic, self.stop, self.known, self.all, self.after_job, self.doing = queue.Queue(), None, None, False, None, {}, None, ''
        U.PageHead(self, 'Map Copier', 'Your Black Ops III maps: add them, light them, share them. One-Click Map puts them into BO7.', right=self.light).pack(fill='x')
        body = tk.Frame(self, bg=U.BG)
        body.pack(fill='both', expand=True, padx=26, pady=(4, 14))
        left = tk.Frame(body, bg=U.BG, width=300)
        left.pack(side='left', fill='y')
        left.pack_propagate(False)
        self.find = U.Search(left, 'Search a map', lambda _t: self.fill(again=False))
        self.find.pack(fill='x')
        low = tk.Frame(left, bg=U.BG)
        low.pack(side='bottom', fill='x')
        for t, f, k in (('Add a map from my BO3', self.add, 'soft'), ('Open a map file from a friend', self.friend_file, 'neutral'), ('Get a map over my network', self.join, 'neutral')):
            self.button(low, t, f, k).pack(fill='x', pady=(8, 0))
        mid = tk.Frame(left, bg=U.BG)
        mid.pack(fill='both', expand=True, pady=(6, 0))
        self.tree = Maps(mid, self.picked)
        sb = ttk.Scrollbar(mid, orient='vertical', command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        sb.pack(side='right', fill='y')
        self.tree.pack(side='left', fill='both', expand=True)
        r = tk.Frame(body, bg=U.BG)
        r.pack(side='left', fill='both', expand=True, padx=(18, 0))
        self.card = Card(r)
        self.card.pack(fill='x')
        self.go = U.Hero(r, 'Open in One-Click Map', '', self.open_one_click)
        self.go.pack(fill='x', pady=(10, 0))
        why = tk.Label(r, text=WHY, bg=U.BG, fg=U.DIM, font=('Segoe UI', 9), anchor='w', justify='left')
        why.pack(fill='x', pady=(5, 8))
        why.bind('<Configure>', lambda e: why.configure(wraplength=e.width - 4))
        two = tk.Frame(r, bg=U.BG)
        two.pack(fill='x')
        li, sh = U.Panel(two, 'Light', pad=14), U.Panel(two, 'Friends', pad=14)
        sh.pack(side='right', fill='both', padx=(10, 0))
        li.pack(side='left', fill='both', expand=True)
        self.gain, self.sky = tk.DoubleVar(self, value=4), tk.DoubleVar(self, value=12)
        for i, (t, v, hi) in enumerate((('Lamps and rooms', self.gain, 12), ('Daylight', self.sky, 40))):
            Blade(li.inside, t, v, .25, hi).grid(row=0, column=i, sticky='ew', padx=(0, 12))
            li.inside.columnconfigure(i, weight=1, uniform='l')
        self.b_light = self.button(li.inside, 'Make this light', self.relight, 'soft')
        self.b_light.grid(row=1, column=0, sticky='w', pady=(6, 0))
        self.hint = tk.Label(li.inside, text='For the copy on this PC.\nA map in BO7 keeps its light.', bg=U.CARD, fg=U.DIM, font=('Segoe UI', 9), justify='left')
        self.hint.grid(row=1, column=1, sticky='w', pady=(6, 0))
        tk.Label(sh.inside, text='Only the map plan goes out,\nnever game files.', bg=U.CARD, fg=U.DIM, font=('Segoe UI', 9), justify='left', anchor='w').pack(fill='x', pady=(4, 0))
        self.b_share = self.button(sh.inside, 'Give to a friend', self.share, 'soft')
        self.b_share.pack(side='bottom', anchor='w', pady=(12, 0))
        job = tk.Frame(r, bg=U.BG)
        job.pack(fill='x', pady=(8, 0))
        self.halt = self.button(job, 'Stop', self.cancel, 'danger')
        self.info = P.Verdict(job)
        self.info.pack(side='left', fill='x', expand=True)
        self.bar = ttk.Progressbar(r, mode='determinate', maximum=100)
        self.log = P.Out(r, 'Report', 'What a job says while it works will stand here.', height=3)
        self.log.pack(fill='both', expand=True, pady=(4, 0))
        self.left, self.low, self.slim = left, False, False
        self.fill()
        self.bind('<Configure>', self.lay, add='+')
        self.after(150, self.poll)
        self.look()
        self.protocol('WM_DELETE_WINDOW', self.close)

    def lay(self, e):
        """a low window: a flatter card and button, so that the report keeps its lines; a narrow one: a slimmer list"""
        if e.widget is not self:
            return
        now = e.height < 760, e.width < 960
        if now != (self.low, self.slim):
            self.low, self.slim = now
            self.left.configure(width=236 if self.slim else 300)
            self.hint.grid_remove() if self.slim else self.hint.grid()             # it is said again when the light is made
            self.card.hh, self.go.hh = (112, 60) if self.low else (150, 76)
            self.card.configure(height=self.card.hh)
            self.go.configure(height=self.go.hh)
            self.show(False)

    def light(self, parent):
        self._bw_bar = Light(parent, bg=U.CARD, fg=U.DIM, font=('Segoe UI', 9), padx=10, pady=3, highlightthickness=1, highlightbackground=U.CARD_LINE)
        U.watch_bo7(self, self._bw_bar)
        return self._bw_bar

    def button(self, where, t, f, kind='neutral'):
        return U.Button(where, text=t, command=f, kind=kind)

    # the list
    def look(self):
        """asks One-Click Map's own list (it only reads) what is really in Kronos: the old receipt does not know what others put in"""
        def ask():
            try:
                from map_port import env, pipeline
                self.q.put(('known', {m['map']: (m['title'], m['state']) for m in pipeline.catalog(env.Env())}))
            except Exception as e:  # noqa: BLE001 - the list also works without it
                self.q.put(('line', 'note: the list of One-Click Map could not be read (%s)' % e))
        threading.Thread(target=ask, daemon=True).start()

    def maps(self):
        """{map: [title, game, state, there is a finished copy on this PC]}"""
        try:
            st = {m: (t, s) for m, t, s in self.P.status()}
        except (self.P.Stop, OSError) as e:
            st = {}
            if not self.proc and not self.info.said[0]:                        # never over the outcome of a job
                self.say('warn', 'BO7 was not found', str(e))
        out = {}
        for m, (t, g) in self.M.NAMES.items():
            out[m] = [t, g if g in GAMES else 'BO3', 'not copied', False]
        for m, (t, s) in st.items():
            g = out.get(m, [0, 'BO3'])[1]
            if m not in out:
                try:
                    g = self.P.recipe(m).get('game') or 'BO3'
                except (self.P.Stop, OSError, ValueError):
                    pass
            out[m] = [t, g if g in GAMES else 'BO3', {'in BO7': 'in BO7', 'ready': 'copied'}.get(s, 'started'), s in ('in BO7', 'ready')]
        if self.known is not None:
            for m, (t, _s) in self.known.items():
                out.setdefault(m, [t, 'BO3', 'not copied', False])
            for m, v in out.items():
                if self.known.get(m, ('', ''))[1].startswith('in Kronos'):
                    v[2] = 'in BO7'
                elif v[2] == 'in BO7':
                    v[2] = 'copied'
        return out

    def fill(self, pick=None, again=True):
        pick = pick or self.map()
        if again or not self.all:
            self.all = self.maps()
        w, rows = self.find.get().lower(), []
        for g in GAMES:
            ms = sorted((m for m in self.all if self.all[m][1] == g and (w in self.all[m][0].lower() or w in m)), key=lambda m: self.all[m][0])
            if ms:
                rows += [(None, LONG[g], '')] + [(m, self.all[m][0], self.all[m][2]) for m in ms]
        ks = [k for k, _t, _s in rows if k]
        was = self.map()
        self.tree.set(rows, pick if pick in ks else ks[0] if ks else None)
        self.show(was != self.map())

    def map(self):
        return self.tree.now if hasattr(self, 'tree') else None

    def picked(self):
        if not self.proc:                                                      # how the last job ended was about another map
            self.say('', '')
        self.show()

    def show(self, new=True):
        """new = another map was picked: its own light goes into the sliders"""
        m = self.map()
        if not m:
            self.card.set('', '', ('Nothing in your list has that name.',), None)
            return self.buttons()
        t, g, s, _own = self.all[m]
        try:
            r = self.P.recipe(m)
        except (self.P.Stop, OSError, ValueError):
            r = None
        words = [{'in BO7': 'In your BO7 now', 'copied': 'Copied, not in BO7', 'started': 'Started, not finished', 'not copied': 'Not copied yet'}[s] + '   |   ' + LONG[g].title()]
        if r:
            n = lambda k: sum(p.get('kind') == k for p in r.get('props', []))
            words.append('%d doors, %d wall guns, %d box places, %d windows' % (len(r.get('doors', [])), n('wallbuy'), n('box'), n('window')))
            if new:
                self.gain.set((r.get('build') or {}).get('gain', 4))
                self.sky.set((r.get('build') or {}).get('sky', 12))
        if self.known is not None:
            words.append('One-Click Map says: ' + self.known.get(m, ('', 'not out of your BO3 yet'))[1])
        self.card.set(t, s, words, self.picture(m, s == 'in BO7'))
        self.buttons()

    def picture(self, m, lit):
        p = os.path.join(self.M.OUT, '_own', m, 'images', 'bw_own_%s_loading.png' % m)
        if os.path.isfile(p):
            try:
                from PIL import Image, ImageTk
                with Image.open(p) as im:
                    im = im.convert('RGB')
                    im.thumbnail((250, self.card.hh - 20))
                    self.pic = ImageTk.PhotoImage(im, master=self)
                return self.pic
            except (ImportError, OSError):
                pass
        return U.map_picture(self, m, lit, (236, 86) if self.winfo_width() >= 960 else (150, 70))

    def buttons(self):
        m, busy = self.map(), bool(self.proc)
        own = 'normal' if m and self.all[m][3] and not busy else 'disabled'
        self.b_light.configure(state=own)
        self.b_share.configure(state=own)
        if not m:
            self.go.set(sub='you pick the map there', on=True)
        elif self.known is not None and m not in self.known:
            self.go.set(sub='%s is not out of your BO3 yet: add it first' % self.all[m][0], on=False)
        else:
            self.go.set(sub='%s is made and checked there. You are asked before anything goes into BO7' % self.all[m][0], on=True)

    def open_one_click(self):
        m = self.map()
        t = self.all[m][0] if m else 'the map list'

        def done(_r, e):
            if self.proc:                                                      # the line belongs to the job that runs
                return e and self.log.say('One-Click Map did not open: %s' % e, 'bad')
            if e is not None:
                self.log.say(str(e), 'bad')
                return self.say('bad', 'One-Click Map did not open', str(e).split('\n')[-1])
            self.say('good', 'One-Click Map is open', 'Go on there with %s.' % t)
        if P.run(self.card, lambda _say: one_click(m), done) and not self.proc:
            self.say('run', 'Opening One-Click Map ...', t)

    # work
    def say(self, kind, head, line=''):
        self.info.show(kind, head, line)

    def busy(self):
        if self.proc:
            self.say('run', 'Please wait, I am still working', '%s. Stop ends it.' % self.doing)
        return bool(self.proc)

    def run(self, jobs, then='Ready.', pick=None):
        """jobs = [(what the player reads, command)], one after the other; a job that fails ends the row"""
        if self.busy():
            return
        self.proc, self.stop, self.after_job = True, False, pick
        self.bar['value'] = 0
        self.halt.pack(side='right', padx=(10, 0), before=self.info)
        self.buttons()

        def work():
            for what, cmd in jobs:
                self.q.put(('info', what))
                last = ''
                try:
                    self.proc = subprocess.Popen(cmd, cwd=HERE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace',
                                                 env={**os.environ, 'PYTHONIOENCODING': 'utf-8'}, creationflags=0x08004000 if os.name == 'nt' else 0)     # no black window, the PC stays usable
                    if self.stop:                                              # Stop was pressed before the program was there
                        self.kill()
                    for line in self.proc.stdout:
                        line = line.rstrip()
                        if line:
                            last = line
                            self.q.put(('line', line))
                    code = self.proc.wait()
                except OSError as e:
                    code, last = 1, str(e)
                if self.stop or code:
                    self.q.put(('end', 'warn', 'Stopped', '') if self.stop else ('end', 'bad', 'That did not work', last or 'The tool gave no reason.'))
                    return
            self.q.put(('end', 'good', 'Ready', then.removeprefix('Ready.').strip()))
        threading.Thread(target=work, daemon=True).start()

    def poll(self):
        try:
            while True:
                k, v, *more = self.q.get_nowait()
                if k == 'line':
                    self.log.say(v)
                    got = re.search(r'is here: .*_own[\\/](\w+)[\\/]recipe\.json$', v)      # own_map_share: the plan of a friend
                    if got:
                        self.after_job = got.group(1)
                    for i, s in enumerate(STEPS):
                        if v.endswith('===== ' + s):
                            if not self.bar.winfo_manager():                   # only a job that has steps gets a bar
                                self.bar.pack(fill='x', pady=(6, 0), before=self.log)
                            self.bar['value'] = 100 * i / len(STEPS)
                            self.say('run', self.doing, STEPS[s] + ' ...')
                elif k == 'info':
                    self.doing, _bar, line = v.partition('|')
                    self.log.say(self.doing, 'head')
                    self.say('run', self.doing, line or 'This can take a while. The report below shows every step.')
                elif k == 'known':
                    self.known = v
                    self.fill()
                elif k == 'end':
                    self.proc = None
                    self.bar.pack_forget()
                    self.halt.pack_forget()
                    m = self.after_job if v == 'good' else None
                    if m and self.find.get():                                  # the search may hide the new map
                        self.find.clear()
                        self.focus_set()
                        self.find._out(None)
                    self.fill(m)
                    if m:
                        self.show()                                            # its light may be another one now
                    self.say(v, *more)
                    self.look()
        except queue.Empty:
            pass
        self.after(150, self.poll)

    def relight(self):
        m = self.map()
        if m and self.all[m][3]:
            self.run([('New light for %s' % self.all[m][0], command('bo3_own_map', m, '--relight', '--gain', self.gain.get(), '--sky', self.sky.get(), '--allow-live-out'))],
                     'Ready. The copy on this PC has the new light. A map that is in BO7 already keeps its old one.')
        else:
            self.say('warn', 'Not copied yet', 'Copy the map first. These numbers are then changed for that map.')

    def ask(self, title, text, fields, go, first=''):
        """a small window with one line for each field -> [texts], or None"""
        vs = [tk.StringVar(self, first if not i else '') for i, _f in enumerate(fields)]

        def build(box):
            for i, (f, v) in enumerate(zip(fields, vs)):
                tk.Label(box, text=f, bg=U.CARD, fg=U.GOLD_SOFT, font=('Segoe UI', 9), anchor='w').pack(fill='x', pady=(12, 2))
                e = ttk.Entry(box, textvariable=v, width=44)
                e.pack(fill='x')
                if not i:
                    e.after(150, lambda e=e: (e.focus_set(), e.select_range(0, 'end')))
        ok = U.dialog(self, title, text, (('go', go, 'primary'), ('no', 'Cancel', 'neutral')), icon='question', cancel='no', build=build) == 'go'
        out = [v.get().strip() for v in vs]
        if ok and not all(out):
            self.say('warn', 'Nothing was done', 'Please fill in: ' + ', '.join(f.split(',')[0] for f, v in zip(fields, out) if not v))
        return out if ok and all(out) else None

    def add(self):
        if self.busy():
            return
        m = self.map()
        a = self.ask('Add a map from your BO3', 'Type the name of the map as its folder or file is called. Your BO3 is only read. A map that was never taken out starts the '
                     'exporter GrayWolf; that needs time and 40 GB of free space.', ['Map name, like zm_moon or zm_mymap'], 'Add it', m if m and not self.all[m][3] else '')
        if a:
            m = os.path.basename(a[0].lower().rstrip('/\\')).removesuffix('.ff')
            if not re.fullmatch(r'[a-z0-9_][a-z0-9_.-]*', m) or m == 'list':       # `list` is a word of the tool itself
                return self.say('warn', 'That is not the name of a map', 'It is one word like zm_moon: the name of its file or folder, without spaces.')
            self.run([('Copying %s out of BO3' % m, command('bo3_own_map', m, '--allow-live-out'))], 'Ready. It is in the list now. To play it, open it in One-Click Map.', m)

    def friend_file(self):
        p = None if self.busy() else filedialog.askopenfilename(parent=self, title='Map file from a friend', filetypes=[('Blackwing map', '*.bwmap'), ('all', '*.*')])
        if p:
            self.run([('Opening the map file', command('own_map_share', 'recipe', 'import', p))], self.IMPORTED)

    def join(self):
        a = None if self.busy() else self.ask('Get a map from a friend', 'Your friend picks "Give to a friend" and "Same network", then reads you two things.',
                     ['Address, like 192.168.1.20:50123', 'Code'], 'Get it')
        if a:
            self.run([('Getting the map', command('own_map_share', 'join', *a))], self.IMPORTED)

    def share(self):
        if self.busy():
            return
        m = self.map()
        if not m or not self.all[m][3]:
            return self.say('warn', 'Not copied yet', 'Only a finished copy can be given away.')
        w = U.dialog(self, 'Give a map to a friend', '%s: as a file you can send, or straight to a PC in this network. That way is open for 30 minutes, and only with the code.' % self.all[m][0],
                     (('file', 'Make a map file', 'primary'), ('net', 'Same network', 'soft'), ('no', 'Cancel', 'neutral')), icon='question', cancel='no',
                     detail='No game files go out. Your friend needs their own BO3, and BO7 with Kronos. Not tested with two players yet.')
        if w == 'file':
            p = filedialog.asksaveasfilename(parent=self, title='Map file for a friend', defaultextension='.bwmap', initialfile=m + '.bwmap', filetypes=[('Blackwing map', '*.bwmap')])
            if p:
                self.run([('Making the map file', command('own_map_share', 'recipe', 'export', m, '--to', p))], 'Ready. Send this file to your friend: ' + os.path.basename(p))
        elif w == 'net':
            self.run([('Waiting for your friend|Read them the address and the code from the report below. Stop ends it.', command('own_map_share', 'host', m))], 'Ready. The code no longer works.')

    def cancel(self):
        self.stop = bool(self.proc)
        self.kill()

    def kill(self):
        p = self.proc
        if isinstance(p, subprocess.Popen):
            subprocess.run(['taskkill', '/T', '/F', '/PID', str(p.pid)], capture_output=True, creationflags=0x08000000)

    def close(self):
        """a job is a program of its own: without this it would go on (or go on sharing) where nobody sees it"""
        if self.proc:
            if U.dialog(self, 'Still working', '%s. Stop it and close? What is finished stays, the rest is made the next time.' % self.doing,
                        (('stay', 'Keep working', 'primary'), ('go', 'Stop and close', 'danger')), icon='warning', cancel='stay') != 'go':
                return
            self.cancel()
        self.destroy()


def main():
    multiprocessing.freeze_support()
    if len(sys.argv) > 2 and sys.argv[1] == '--tool':                           # the EXE starts its own tools
        t = sys.argv[2]
        if t not in TOOLS + ('own_map_play',):
            sys.exit('no such tool')
        no = refused(t, sys.argv[3:])
        if no:
            print(no, flush=True)
            return 2
        sys.argv = [t] + sys.argv[3:]
        return __import__(t).main()
    os.environ.pop('BW_UI', None)                                              # this window exists only in the shared look
    U.install()
    a = App()
    if '--smoke' in sys.argv:                                                  # for the tests: draw once, print the maps, end
        a.update()
        print(len(a.all), 'maps,', a.card.name)
        if sys.argv[-1].endswith('.png'):
            a.lift()
            a.attributes('-topmost', True)
            a.update()
            time.sleep(.6)
            from PIL import ImageGrab
            ImageGrab.grab((a.winfo_rootx(), a.winfo_rooty(), a.winfo_rootx() + a.winfo_width(), a.winfo_rooty() + a.winfo_height())).save(sys.argv[-1])
        return a.destroy()
    a.mainloop()


if __name__ == '__main__':
    sys.exit(main())
