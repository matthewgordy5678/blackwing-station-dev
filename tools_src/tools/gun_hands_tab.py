"""gun_hands_tab.py: the tab "In the hands" of the Weapon Maker: every custom weapon in the hands of a BO7 operator - holding, running, aiming, reloading, and seen from outside -
with what looks wrong, before the game is started. The pictures come from tools/gun_hands (run.py = through the player's eyes, third.py + outside.py = from outside). Draws only; installs nothing."""
import json, os, queue, subprocess, sys, threading, tkinter as tk
from tkinter import ttk
HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'gun_hands')
WORK = os.environ.get('BW_GUN_HANDS', 'D:/zm_bo7_work/hand_hold_1225')
SHOW = ('All weapons', 'Something looks wrong', 'Looks good')


def weapons():
    """{key: name} of all custom weapons on this PC, also the ones without a picture"""
    try:
        if HERE not in sys.path:
            sys.path.append(HERE)
        import run
        return {k: k.replace('_', ' ') for _kind, k in run.names()}
    except Exception:  # noqa: BLE001 - no weapon folders on this PC: only what has a picture
        return {}


def rows(work=WORK, more=None):
    """-> [{key, name, faults: [plain words], eye: picture or None, out: picture or None}]"""
    def load(n):
        try:
            with open(os.path.join(work, n), encoding='utf-8') as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}
    looks, third, r = load('looks.json'), load('third.json'), []
    for k, x in looks.items():
        f = ['could not be drawn' if a == 'failed' else b for a, b in x.get('faults', [])]
        t = third.get(k)
        if k != 'tt_wedding_cake' and (t is None or 'at' not in t or t.get('palm', 9) > 2.2):
            f.append('has no exact place in the hand yet when seen from outside')
        p = [os.path.join(work, d, k + '.png') for d in ('pic', 'out')]
        r.append(dict(key=k, name=x.get('name') or k, faults=f, eye=p[0] if os.path.isfile(p[0]) else None, out=p[1] if os.path.isfile(p[1]) else None))
    for k, n in (more or {}).items():
        if k not in looks:
            r.append(dict(key=k, name=n, faults=['has not been drawn yet'], eye=None, out=None))
    return sorted(r, key=lambda q: q['name'].lower())


def python():
    return [sys.executable] if not getattr(sys, 'frozen', False) else ['py', '-3.12']


def steps(key, work=WORK):
    return [python() + ['-u', os.path.join(HERE, s), work, key] for s in ('run.py', 'third.py', 'outside.py')]


class HandsTab(ttk.Frame):
    def __init__(self, parent, work=WORK, more=None):
        super().__init__(parent, padding=8)
        self.more = weapons() if more is None else more
        self.work, self.data, self.cur, self.img, self.q, self.busy = work, {}, None, None, queue.Queue(), False
        top = ttk.Frame(self)
        top.pack(fill='x')
        ttk.Label(top, text='Search:').pack(side='left')
        self.find, self.show, self.side = tk.StringVar(), tk.StringVar(value=SHOW[0]), tk.StringVar(value='eye')
        ttk.Entry(top, textvariable=self.find, width=20).pack(side='left', padx=4)
        ttk.Combobox(top, textvariable=self.show, values=SHOW, state='readonly', width=22).pack(side='left', padx=4)
        ttk.Radiobutton(top, text='Through your eyes', value='eye', variable=self.side, command=self.draw).pack(side='left', padx=(14, 4))
        ttk.Radiobutton(top, text='From outside', value='out', variable=self.side, command=self.draw).pack(side='left')
        self.again = ttk.Button(top, text='Draw this weapon', command=self.redraw)
        self.again.pack(side='right')
        body = ttk.Frame(self)
        body.pack(fill='both', expand=True, pady=(8, 0))
        lf = ttk.Frame(body)
        lf.pack(side='left', fill='y')
        self.tree = ttk.Treeview(lf, columns=('n',), show='tree headings', selectmode='browse')
        self.tree.heading('#0', text='Weapon')
        self.tree.heading('n', text='To fix')
        self.tree.column('#0', width=210)
        self.tree.column('n', width=55, anchor='center')
        sb = ttk.Scrollbar(lf, command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side='left', fill='y', expand=True)
        sb.pack(side='left', fill='y')
        rf = ttk.Frame(body)
        rf.pack(side='left', fill='both', expand=True, padx=(10, 0))
        self.words = ttk.Label(rf, text='', justify='left', wraplength=700)
        self.words.pack(side='bottom', anchor='w', fill='x', pady=(8, 0))
        self.pic = tk.Label(rf, bg='#120c22', fg='#e6e9f0', text='Pick a weapon on the left.')
        self.pic.pack(fill='both', expand=True)
        self.pic.bind('<Configure>', lambda e: self.draw())
        self.tree.bind('<<TreeviewSelect>>', self.pick)
        self.find.trace_add('write', lambda *a: self.fill())
        self.show.trace_add('write', lambda *a: self.fill())
        self.load()

    def load(self):
        self.data = {r['key']: r for r in rows(self.work, self.more)}
        self.fill()

    def fill(self):
        q, s = self.find.get().strip().lower(), self.show.get()
        self.tree.delete(*self.tree.get_children())
        for k, r in self.data.items():
            if (q and q not in r['name'].lower() and q not in k) or (s == SHOW[1] and not r['faults']) or (s == SHOW[2] and r['faults']):
                continue
            self.tree.insert('', 'end', iid=k, text=r['name'], values=(len(r['faults']) or '',))
        if self.cur and self.tree.exists(self.cur):
            self.tree.selection_set(self.cur)
        elif not self.data:
            self.pic.configure(image='', text='No pictures yet.')

    def pick(self, _e=None):
        s = self.tree.selection()
        if s:
            self.cur = s[0]
            self.draw()

    def draw(self):
        r = self.data.get(self.cur)
        if not r:
            return
        if not self.busy:
            self.words.configure(text='This weapon ' + ';  '.join(r['faults']) + '.' if r['faults'] else 'Nothing looks wrong.')
        p, w, h = r[self.side.get()], self.pic.winfo_width(), self.pic.winfo_height()
        if not p:
            self.img = None
            self.pic.configure(image='', text='No picture from this side yet.')
            return
        from PIL import Image, ImageTk
        with Image.open(p) as i:
            i = i.convert('RGB')
            i.thumbnail((max(200, w - 4), max(120, h - 4)))
            self.img = ImageTk.PhotoImage(i, master=self)
        self.pic.configure(image=self.img, text='')

    def redraw(self):
        if self.busy or not self.cur:
            return
        try:
            os.makedirs(self.work, exist_ok=True)
        except OSError as e:
            self.words.configure(text='Cannot create the drawing folder: %s' % e)
            return
        self.busy, k = True, self.cur
        self.again.state(['disabled'])
        self.words.configure(text='Drawing %s. This takes about a minute.' % self.data[k]['name'])

        def work():
            bad = ''
            for c in steps(k, self.work):
                p = subprocess.run(c, capture_output=True, text=True, errors='replace', creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
                if p.returncode:
                    bad = (p.stderr.strip().splitlines() or ['no reason given'])[-1]
                    break
            self.q.put(bad)
        threading.Thread(target=work, daemon=True).start()
        self.after(300, self.wait)

    def wait(self):
        try:
            bad = self.q.get_nowait()
        except queue.Empty:
            self.after(300, self.wait)
            return
        self.busy = False
        self.again.state(['!disabled'])
        self.load()
        self.draw()
        if bad:
            self.words.configure(text='The drawing stopped: ' + bad)
