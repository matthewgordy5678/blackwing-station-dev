"""map_copier.pyw - Map Copier, the one big map tool: pick a BO3 map (also one somebody made), press COPY AND PLAY, and it stands in BO7.
Copy out of BO3, rooms, floor, doors, perks, light, sky, script, card and loading screen, into BO7, share with a friend: all in this window.
The work is done by bo3_own_map.py, bo3_map_light.py, own_map_play.py and own_map_share.py. BO7 must be closed when a map goes in."""
if __name__ == "__main__":  # the shared Blackwing look (tools/bw_ui.py); off with --classic or BW_UI=0
    try:
        import bw_paths
        __file__ = bw_paths.real_file(__file__)     # in an EXE: the project's folder, not the temporary one
        import bw_ui
        bw_ui.install()
    except Exception:  # noqa: BLE001 - the tool also works without it
        pass
import multiprocessing, os, queue, subprocess, sys, threading, time, tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk
HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
BG, BOX, FG, DIM, HI, GO = '#0e1320', '#161d30', '#e8eefc', '#9fb0c8', '#4dc8f0', '#5a2fd0'
GAMES = ('WaW', 'BO1', 'BO2', 'BO3', 'CW', 'BO6')
LONG = {'WaW': 'WORLD AT WAR', 'BO1': 'BLACK OPS', 'BO2': 'BLACK OPS 2', 'BO3': 'BLACK OPS 3', 'CW': 'COLD WAR', 'BO6': 'BLACK OPS 6'}
STEPS = {'read': 'reading the map', 'solid': 'floors and walls', 'look': 'rooms and light', 'things': 'doors, machines and guns', 'sky': 'sky', 'pictures': 'card and loading screen', 'script': 'game script', 'mod': 'packing'}


def command(tool, *a):
    """a tool of ours as its own process (also from inside the EXE)"""
    if getattr(sys, 'frozen', False):
        return [sys.executable, '--tool', tool, *map(str, a)]
    exe = os.path.join(os.path.dirname(sys.executable), 'python.exe')
    return [exe if os.path.isfile(exe) else sys.executable, '-u', os.path.join(HERE, tool + '.py'), *map(str, a)]


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        import bo3_own_map as M, own_map_play as P
        self.M, self.P = M, P
        self.title('Map Copier - BO3 maps into BO7')
        self.geometry('1120x760')
        self.minsize(900, 640)
        self.configure(bg=BG)
        self.q, self.proc, self.pic, self.stop = queue.Queue(), None, None, False
        st = ttk.Style(self)
        st.theme_use('clam')
        st.configure('Treeview', background=BOX, fieldbackground=BOX, foreground=FG, rowheight=26, font=('Segoe UI', 11), borderwidth=0)
        st.map('Treeview', background=[('selected', GO)])
        st.configure('TProgressbar', background=HI, troughcolor=BOX, borderwidth=0)
        left = tk.Frame(self, bg=BG)
        left.pack(side='left', fill='y', padx=(12, 6), pady=12)
        tk.Label(left, text='Search', bg=BG, fg=DIM, font=('Segoe UI', 9), anchor='w').pack(fill='x')
        self.find = tk.Entry(left, bg=BOX, fg=FG, insertbackground=FG, relief='flat', font=('Segoe UI', 11))
        self.find.pack(fill='x', ipady=5)
        self.find.bind('<KeyRelease>', lambda _e: self.fill())
        self.tree = ttk.Treeview(left, columns=('state',), show='tree', selectmode='browse')
        self.tree.column('#0', width=235)
        self.tree.column('state', width=110)
        self.tree.pack(fill='both', expand=True, pady=8)
        self.tree.bind('<<TreeviewSelect>>', lambda _e: self.show())
        self.button(left, 'ADD A MAP FROM MY BO3', self.add).pack(fill='x')
        self.button(left, 'OPEN A MAP FILE FROM A FRIEND', self.friend_file).pack(fill='x', pady=(6, 0))
        self.button(left, 'GET A MAP FROM A FRIEND (same network)', self.join).pack(fill='x', pady=(6, 0))
        r = tk.Frame(self, bg=BG)
        r.pack(side='left', fill='both', expand=True, padx=(6, 12), pady=12)
        self.name = tk.Label(r, bg=BG, fg=FG, font=('Segoe UI', 24, 'bold'), anchor='w')
        self.name.pack(fill='x')
        self.text = tk.Label(r, bg=BG, fg=DIM, font=('Segoe UI', 11), anchor='w', justify='left', wraplength=700)
        self.text.pack(fill='x')
        self.card = tk.Label(r, bg=BG, anchor='w')
        self.card.pack(fill='x', pady=8)
        row = tk.Frame(r, bg=BG)
        row.pack(fill='x', pady=4)
        self.go = self.button(row, 'COPY AND PLAY', lambda: self.copy(True), big=True)
        self.go.pack(side='left')
        self.button(row, 'Copy only', lambda: self.copy(False)).pack(side='left', padx=6)
        self.button(row, 'Take my maps out of BO7', self.out).pack(side='left')
        self.button(row, 'Give to a friend', self.share).pack(side='left', padx=6)
        self.halt = self.button(row, 'Stop', self.cancel)
        self.halt.pack(side='left')
        li = tk.LabelFrame(r, text=' LIGHT ', bg=BG, fg=HI, font=('Segoe UI', 10, 'bold'), bd=1, relief='solid')
        li.pack(fill='x', pady=8)
        self.gain, self.sky = tk.DoubleVar(value=4), tk.DoubleVar(value=12)
        for t, v, hi in (('Lamps and rooms', self.gain, 12), ('Daylight', self.sky, 40)):
            f = tk.Frame(li, bg=BG)
            f.pack(side='left', fill='x', expand=True, padx=8, pady=4)
            tk.Label(f, text=t, bg=BG, fg=FG, font=('Segoe UI', 10)).pack(anchor='w')
            tk.Scale(f, variable=v, from_=.25, to=hi, resolution=.25, orient='horizontal', bg=BG, fg=FG, troughcolor=BOX, highlightthickness=0, bd=0).pack(fill='x')
        self.button(li, 'Make this light', self.relight).pack(side='left', padx=8)
        self.bar = ttk.Progressbar(r, mode='determinate', maximum=100)
        self.bar.pack(fill='x', pady=(6, 2))
        self.info = tk.Label(r, bg=BG, fg=HI, anchor='w', font=('Segoe UI', 11), justify='left', wraplength=720)
        self.info.pack(fill='x')
        self.log = tk.Text(r, height=8, bg=BOX, fg=DIM, relief='flat', font=('Consolas', 9), state='disabled')
        self.log.pack(fill='both', expand=True, pady=(6, 0))
        self.fill()
        self.after(150, self.poll)

    def button(self, where, t, f, big=False):
        return tk.Button(where, text=t, command=f, bg=GO if big else '#24304d', fg='white', activebackground=HI, relief='flat', padx=18 if big else 10, pady=9 if big else 5,
                         font=('Segoe UI', 14 if big else 10, 'bold' if big else 'normal'))

    # the list
    def maps(self):
        try:
            st = {m: (t, s) for m, t, s in self.P.status()}
        except (self.P.Stop, OSError) as e:
            st = {}
            self.info.config(text=str(e))
        out = {}
        for m, (t, g) in self.M.NAMES.items():
            out[m] = [t, g, 'in your BO3']
        for m, (t, s) in st.items():
            g = out.get(m, [0, 'BO3'])[1]
            if m not in out:
                try:
                    g = self.P.recipe(m).get('game') or 'BO3'
                except (self.P.Stop, OSError, ValueError):
                    pass
            out[m] = [t, g if g in GAMES else 'BO3', {'in BO7': 'IN BO7', 'ready': 'ready'}.get(s, 'started')]
        return out

    def fill(self, pick=None):
        pick = pick or self.map()
        self.all, w = self.maps(), self.find.get().lower()
        self.tree.delete(*self.tree.get_children())
        for g in GAMES:
            ms = sorted((m for m in self.all if self.all[m][1] == g and (w in self.all[m][0].lower() or w in m)), key=lambda m: self.all[m][0])
            if ms:
                self.tree.insert('', 'end', 'g_' + g, text=LONG[g], open=True)
                for m in ms:
                    self.tree.insert('g_' + g, 'end', m, text=self.all[m][0], values=(self.all[m][2],))
        pick = pick if pick and self.tree.exists(pick) else next((m for g in self.tree.get_children() for m in self.tree.get_children(g)), None)
        if pick:
            self.tree.selection_set(pick)
            self.tree.see(pick)

    def map(self):
        s = self.tree.selection() if hasattr(self, 'tree') else ()
        return s[0] if s and not s[0].startswith('g_') else None

    def show(self):
        m = self.map()
        if not m:
            return
        t, g, s = self.all[m]
        self.name.config(text=t)
        try:
            r = self.P.recipe(m)
        except (self.P.Stop, OSError, ValueError):
            r = None
        if r:
            n = lambda k: sum(p.get('kind') == k for p in r.get('props', []))
            self.text.config(text='%s   |   %s   |   %d doors, %d wall guns, %d box places, %d windows' % (LONG[g].title(), {'IN BO7': 'in BO7 now', 'ready': 'ready to play'}.get(s, 'not finished yet'),
                             len(r.get('doors', [])), n('wallbuy'), n('box'), n('window')))
            self.gain.set((r.get('build') or {}).get('gain', 4))
            self.sky.set((r.get('build') or {}).get('sky', 12))
        else:
            self.text.config(text='%s   |   not copied yet. The first time takes a while, after that PLAY is quick.' % LONG[g].title())
        p, self.pic = os.path.join(self.M.OUT, '_own', m, 'images', 'bw_own_%s_loading.png' % m), None
        if os.path.isfile(p):
            from PIL import Image, ImageTk
            with Image.open(p) as im:
                im = im.convert('RGB')
                im.thumbnail((560, 260))
                self.pic = ImageTk.PhotoImage(im)
        self.card.config(image=self.pic or '')

    # work
    def run(self, jobs, then='Ready.'):
        """jobs = [(what the player reads, command)], one after the other; a job that fails ends the row"""
        if self.proc:
            return self.info.config(text='Please wait, I am still working.')
        self.proc, self.stop = True, False
        self.bar['value'] = 0

        def work():
            for i, (what, cmd) in enumerate(jobs):
                self.q.put(('info', what + ' ...'))
                last = ''
                try:
                    self.proc = subprocess.Popen(cmd, cwd=HERE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace',
                                                 env={**os.environ, 'PYTHONIOENCODING': 'utf-8'}, creationflags=0x08004000 if os.name == 'nt' else 0)     # no black window, the PC stays usable
                    for line in self.proc.stdout:
                        line = line.rstrip()
                        if line:
                            last = line
                            self.q.put(('line', line))
                    code = self.proc.wait()
                except OSError as e:
                    code, last = 1, str(e)
                if self.stop or code:
                    self.q.put(('end', 'Stopped.' if self.stop else last or 'That did not work.'))
                    return
            self.q.put(('end', then))
        threading.Thread(target=work, daemon=True).start()

    def poll(self):
        try:
            while True:
                k, v = self.q.get_nowait()
                if k == 'line':
                    self.log.config(state='normal')
                    self.log.insert('end', v + '\n')
                    self.log.see('end')
                    self.log.config(state='disabled')
                    for i, s in enumerate(STEPS):
                        if v.endswith('===== ' + s):
                            self.bar['value'] = 100 * i / len(STEPS)
                            self.info.config(text='%s: %s ...' % (self.name['text'], STEPS[s]))
                else:
                    self.info.config(text=v)
                if k == 'end':
                    self.proc = None
                    self.bar['value'] = 100 if v.startswith('Ready') else 0
                    self.fill()
        except queue.Empty:
            pass
        self.after(150, self.poll)

    def closed(self):
        if self.P.running():
            messagebox.showinfo('BO7 is open', 'Please close BO7 first. A map can only go in while the game is closed.')
            return False
        return True

    def copy(self, play):
        m = self.map()
        if not m or play and not self.closed():
            return
        jobs = [] if self.all[m][2] in ('IN BO7', 'ready') else [('Copying %s out of BO3' % self.all[m][0], command('bo3_own_map', m, '--allow-live-out'))]
        if play:
            jobs.append(('Putting it into BO7', command('own_map_play', 'play', m)))
        if not jobs:
            return self.info.config(text='It is copied already. Press COPY AND PLAY.')
        self.run(jobs, 'Ready. In BO7: Zombies > Select Match > Standard > %s.' % self.all[m][0] if play else 'Ready. Press COPY AND PLAY when you want to play.')

    def relight(self):
        m = self.map()
        if m and self.all[m][2] in ('IN BO7', 'ready'):
            self.run([('Making the new light', command('bo3_own_map', m, '--relight', '--gain', self.gain.get(), '--sky', self.sky.get(), '--allow-live-out'))], 'Ready. Press COPY AND PLAY to see the new light.')
        else:
            self.info.config(text='Copy the map first. These numbers are then changed for that map.')

    def out(self):
        if self.closed() and messagebox.askyesno('Take out', 'Take all copied maps out of BO7? They stay on this PC and can go in again.'):
            self.run([('Taking the maps out', command('own_map_play', 'out'))], 'Ready. BO7 is as it was before.')

    def add(self):
        m = simpledialog.askstring('A map from your BO3', 'Name of the map, as its folder or file is called (for example zm_moon, or zm_mymap of a usermap):', parent=self)
        if m:
            m = os.path.basename(m.strip().lower()).removesuffix('.ff')
            self.run([('Copying %s out of BO3' % m, command('bo3_own_map', m, '--allow-live-out'))], 'Ready. It is in the list now.')

    def friend_file(self):
        p = filedialog.askopenfilename(title='Map file from a friend', filetypes=[('Blackwing map', '*.bwmap'), ('all', '*.*')])
        if p:
            self.run([('Opening the map file', command('own_map_share', 'recipe', 'import', p))], 'Ready. It is in the list now. Press COPY AND PLAY: it is made out of YOUR BO3.')

    def join(self):
        a = simpledialog.askstring('From a friend', 'Address that your friend reads to you (like 192.168.1.20:50123):', parent=self)
        c = a and simpledialog.askstring('From a friend', 'Code that your friend reads to you:', parent=self)
        if c:
            self.run([('Getting the map', command('own_map_share', 'join', a.strip(), c.strip()))], 'Ready. It is in the list now. Press COPY AND PLAY: it is made out of YOUR BO3.')

    def share(self):
        m = self.map()
        if not m or self.all[m][2] not in ('IN BO7', 'ready'):
            return self.info.config(text='Copy the map first.')
        w = messagebox.askyesnocancel('Give to a friend', 'YES: make a map file you can send.\nNO: give it to a PC in this network now (30 minutes, only the map plan, only with the code).\n\n'
                                      'No game files go out. Your friend needs their own BO3 and BO7 with Kronos.')
        if w is None:
            return
        if w:
            p = filedialog.asksaveasfilename(defaultextension='.bwmap', initialfile=m + '.bwmap')
            if p:
                self.run([('Making the map file', command('own_map_share', 'recipe', 'export', m, '--to', p))], 'Ready. Send that file to your friend.')
        else:
            self.run([('Waiting for your friend (read them the address and the code below)', command('own_map_share', 'host', m))])

    def cancel(self):
        p = self.proc
        if isinstance(p, subprocess.Popen):
            self.stop = True
            subprocess.run(['taskkill', '/T', '/F', '/PID', str(p.pid)], capture_output=True, creationflags=0x08000000)


def main():
    multiprocessing.freeze_support()
    if len(sys.argv) > 2 and sys.argv[1] == '--tool':                           # the EXE starts its own tools
        t = sys.argv[2]
        if t not in ('bo3_own_map', 'own_map_play', 'own_map_share'):
            sys.exit('no such tool')
        sys.argv = [t] + sys.argv[3:]
        return __import__(t).main()
    a = App()
    if '--smoke' in sys.argv:                                                  # for the tests: draw once, print the maps, end
        a.update()
        print(len(a.all), 'maps,', a.name['text'])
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
