r"""map_look_gui.py (12-04): the Map Maker window "Look of this map": floors, walls, ceilings and doors of your own for a new BO7 map, or the original
BO3 look for an imported one. Picture first (Blender), then Build, then Put into BO7 / Take out (BO7 closed, with a backup)."""
import glob, json, os, queue, shutil, subprocess, sys, tempfile, threading, time, traceback
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
BO3 = {'kino': 'zm_theater', 'giant': 'zm_factory', 'origins': 'zm_tomb', 'harvest': 'zm_harvest_feast', 'mustafar': 'zm_battlefront_mustafar',
       'blackwing': 'zm_battlefront_outbreak', 'nacht': 'zm_prototype', 'zod': 'zm_zod', 'shadows': 'zm_zod'}


def out_dir():
    d = os.environ.get('BW_CUSTOM_FF_OUT') or r'E:\zm_bo7_custom_ff'
    return d if os.path.isdir(os.path.splitdrive(d)[0] + os.sep) else os.path.join(os.path.expanduser('~'), 'Documents', 'Blackwing custom FF')


def guess_bo3(proj):
    k = proj.get('map', '')
    return next((v for n, v in BO3.items() if n in k), '')


def running():
    r = subprocess.run(['tasklist', '/FI', 'IMAGENAME eq cod25-cod.exe'], capture_output=True, text=True, creationflags=0x08000000 if os.name == 'nt' else 0)
    return 'cod25-cod' in r.stdout


def look_mods(proj, out=None):
    """the built zones of this map"""
    key = proj['map']
    r = []
    for d in sorted(glob.glob(os.path.join(out or out_dir(), '*', 'look.json'))):
        with open(d, encoding='utf-8') as f:
            if json.load(f).get('map') == key:
                r.append(os.path.dirname(d))
    return r


def one_script(proj, kronos, mods, live):
    """Kronos links only 64 scripts per match: the look script goes into the script of the solid pack, so both need one place"""
    host = [p for p in glob.glob(os.path.join(live, 'scripts', '*.gsc')) if 'import_%s.gsc' % proj['map'] in p]
    for m in mods:
        for s in glob.glob(os.path.join(kronos, 'mods', os.path.basename(m), 'scripts', 'zm_blackwing_look_*.gsc')):
            if host:
                with open(s, encoding='utf-8') as f:
                    t = [x for x in f.read().split('\n') if not x.startswith(('#using', '//'))]
                with open(host[0], 'a', encoding='utf-8', newline='\n') as f:
                    f.write('\n' + '\n'.join(t) + '\n')
                os.remove(s)


def install(proj, kronos, on, out=None, backups=None, log=print):
    """the look and the solid pack of this map go into / out of Kronos. BO7 closed. Nothing is deleted: taken out = moved to the backup"""
    if running():
        raise RuntimeError('BO7 is running. Close it first.')
    if on and not os.path.isfile(os.path.join(os.path.dirname(kronos.rstrip('\\/')), 'd3dcompiler_47.dll')):
        raise RuntimeError('The Stock Mod Zones loader is not in BO7. Without it BO7 can not show own models.')
    mods, js = look_mods(proj, out), os.path.join(kronos, 'mods.json')
    if on and not mods:
        raise RuntimeError('Build the look first.')
    b = os.path.join(backups or os.path.join(out or out_dir(), '_backups'), 'look_' + time.strftime('%m%d_%H%M%S'))
    os.makedirs(b)
    shutil.copy2(js, b)
    with open(js, encoding='utf-8') as f:
        j = json.load(f)
    for m in mods:
        n = os.path.basename(m)
        d = os.path.join(kronos, 'mods', n)
        if os.path.isdir(d):
            shutil.move(d, os.path.join(b, n))
        if on:
            shutil.copytree(m, d)
            j.setdefault('enabled', {})[n] = True
        else:
            j.setdefault('enabled', {}).pop(n, None)
        log(('in: ' if on else 'out: ') + n)
    with open(js, 'w', encoding='utf-8') as f:
        json.dump(j, f, indent=4)
    import map_import as MI
    if on and not os.path.isdir(MI.mod_dir(proj)):
        raise RuntimeError('The look is in, but the solid walls are not built yet: Map Maker > Build, then press this again.')
    MI.switch(proj, 'on' if on else 'off')
    if on:
        one_script(proj, kronos, mods, MI.live_dir(proj))
    return b


def build(proj, how, out=None, theme='station', pics=None, bo3='', pieces=2, tex=512, hd=0, log=print):
    """-> list of zone folders, with look.json and the script in the first one"""
    import map_look_to_ff as L
    out = out or out_dir()
    os.makedirs(out, exist_ok=True)
    if proj.get('yaw'):
        raise L.C.BadInput('This map is turned (yaw %s). Not supported yet.' % proj['yaw'])
    if how == 'own':
        mods, place = L.own_look(proj, out, theme, pics, log=log)
    else:
        if bo3.lower().endswith('.glb'):
            glb = bo3
        else:
            import bo3_fetch as F
            log('looking for %s in your BO3 ...' % bo3)
            s = F.Source()
            try:
                glb = s.map(bo3.strip().lower())
            finally:
                s.close()
        mods, place, rep = L.real_look(proj, glb, out, most=pieces, cap=tex, hd=hd, log=log)
        bad = [r for r in rep if 'skipped' in r]
        if bad:
            log('%d of %d parts keep the BO7 look: their original place is not known' % (len(bad), len(rep)))
    if not mods:
        raise L.C.BadInput('Nothing fits: the original floors are not under the rooms of this map.')
    d = os.path.join(mods[0], 'scripts')
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, 'zm_blackwing_look_%s.gsc' % proj['map']), 'w', encoding='utf-8', newline='\n') as f:
        f.write(L.script(proj, place, original=how == 'real'))
    for m in mods:
        with open(os.path.join(m, 'look.json'), 'w', encoding='utf-8') as f:
            json.dump({'map': proj['map'], 'how': how, 'theme': theme if how == 'own' else '', 'bo3': bo3 if how == 'real' else '', 'zones': [os.path.basename(x) for x in mods]}, f, indent=1)
    return mods


class Window(tk.Toplevel):
    def __init__(self, root, proj, kronos, room=None):
        super().__init__(root)
        self.proj, self.kronos, self.room, self.q, self.busy = proj, kronos, room, queue.Queue(), False
        self.title('Look of this map: ' + (proj.get('title') or proj['map']))
        self.geometry('980x700')
        self.minsize(820, 560)
        left = ttk.Frame(self, padding=10)
        left.pack(side='left', fill='y')
        self.how = tk.StringVar(value='real' if isinstance((proj.get('import') or {}).get('levels'), list) and guess_bo3(proj) else 'own')
        ttk.Label(left, text='1. Which look?', font=('Segoe UI', 11, 'bold')).pack(anchor='w')
        ttk.Radiobutton(left, text='My own look (theme or my pictures)', variable=self.how, value='own', command=self.mode).pack(anchor='w')
        ttk.Radiobutton(left, text='The original BO3 look (imported maps)', variable=self.how, value='real', command=self.mode).pack(anchor='w')
        import map_look_to_ff as L
        self.own = ttk.Frame(left, padding=(0, 8))
        self.theme = tk.StringVar(value='station')
        r = ttk.Frame(self.own)
        r.pack(anchor='w')
        ttk.Label(r, text='Theme').pack(side='left')
        ttk.Combobox(r, textvariable=self.theme, values=list(L.THEMES), state='readonly', width=14).pack(side='left', padx=6)
        self.pics = {}
        for p in L.PARTS:
            r = ttk.Frame(self.own)
            r.pack(anchor='w', fill='x', pady=1)
            ttk.Label(r, text=p.capitalize(), width=8).pack(side='left')
            v = self.pics[p] = tk.StringVar()
            ttk.Entry(r, textvariable=v, width=24).pack(side='left')
            ttk.Button(r, text='Picture...', command=lambda v=v: self.pick(v)).pack(side='left', padx=3)
        self.real = ttk.Frame(left, padding=(0, 8))
        self.bo3 = tk.StringVar(value=guess_bo3(proj))
        self.pieces, self.tex = tk.IntVar(value=2), tk.IntVar(value=512)
        for t, w in (('BO3 map name (or .glb)', lambda f: ttk.Entry(f, textvariable=self.bo3, width=26)),
                     ('Most zones for one big level', lambda f: ttk.Spinbox(f, from_=1, to=8, textvariable=self.pieces, width=5)),
                     ('Sharpest picture', lambda f: ttk.Combobox(f, textvariable=self.tex, values=[256, 512, 1024, 2048], width=6, state='readonly'))):
            ttk.Label(self.real, text=t).pack(anchor='w')
            w(self.real).pack(anchor='w', pady=(0, 4))
        self.hd = tk.IntVar(value=0)
        ttk.Checkbutton(self.real, text='Also a sharper version (F7 menu: Map Look)', variable=self.hd).pack(anchor='w')
        self.bf = ttk.Frame(left)
        self.bf.pack(side='bottom', fill='x')
        self.b = []
        for t, f in (('Picture first (Blender)', self.preview), ('2. Build the look', self.build), ('3. Put into BO7', lambda: self.inst(True)), ('Take out of BO7', lambda: self.inst(False))):
            x = ttk.Button(self.bf, text=t, command=f)
            x.pack(fill='x', pady=2)
            self.b.append(x)
        ttk.Label(left, wraplength=300, justify='left', foreground='#666', text='Solid walls, doors, perks and zombies come from the normal Map Maker build. This adds what you see. '
                  'It needs the Stock Mod Zones loader and the BO7 Linker. Offline or private matches only.').pack(side='bottom', pady=8)
        right = ttk.Frame(self, padding=6)
        right.pack(side='left', fill='both', expand=True)
        self.pic = ttk.Label(right, anchor='center', text='No picture yet')
        self.pic.pack(fill='both', expand=True)
        self.log = tk.Text(right, height=9, state='disabled', wrap='word')
        self.log.pack(fill='x')
        self.mode()
        self.after(150, self.poll)

    def pick(self, v):
        p = filedialog.askopenfilename(parent=self, filetypes=[('Pictures', '*.png *.jpg *.jpeg *.tga *.bmp *.webp'), ('All', '*.*')])
        if p:
            v.set(p)

    def mode(self):
        for f in (self.own, self.real):
            f.pack_forget()
        (self.own if self.how.get() == 'own' else self.real).pack(anchor='w', fill='x')
        self.b[0].configure(state='normal' if self.how.get() == 'own' else 'disabled')

    def say(self, *a):
        self.q.put(('log', ' '.join(str(x) for x in a)))

    def run(self, fn, done):
        if self.busy:
            return
        self.busy = True
        for x in self.b:
            x.configure(state='disabled')

        def work():
            try:
                self.q.put(('done', done, fn()))
            except Exception as e:                                               # noqa: BLE001
                self.q.put(('log', traceback.format_exc()))
                self.q.put(('bad', str(e) or repr(e)))
        threading.Thread(target=work, daemon=True).start()

    def poll(self):
        if not self.winfo_exists():
            return
        try:
            while True:
                m = self.q.get_nowait()
                if m[0] == 'log':
                    self.log.configure(state='normal')
                    self.log.insert('end', m[1] + '\n')
                    self.log.see('end')
                    self.log.configure(state='disabled')
                    continue
                self.busy = False
                for x in self.b:
                    x.configure(state='normal')
                self.mode()
                if m[0] == 'bad':
                    messagebox.showerror('Look', m[1], parent=self)
                else:
                    m[1](m[2])
        except queue.Empty:
            pass
        self.after(150, self.poll)

    def own_pics(self):
        return {k: v.get().strip() or None for k, v in self.pics.items()}

    def preview(self):
        import map_look_preview as P
        t, pics, o = self.theme.get(), self.own_pics(), os.path.join(tempfile.mkdtemp(prefix='bw_look_'), 'look.png')
        self.say('Blender draws the picture (about half a minute). It is NOT a BO7 picture: the light will be different.')
        self.run(lambda: P.render(self.proj, o, t, self.room, (960, 720), pics), self.show)

    def show(self, p):
        from PIL import Image, ImageTk
        im = Image.open(p)
        im.thumbnail((max(200, self.pic.winfo_width()), max(200, self.pic.winfo_height())))
        self.img = ImageTk.PhotoImage(im)
        self.pic.configure(image=self.img, text='')

    def build(self):
        a = dict(how=self.how.get(), theme=self.theme.get(), pics=self.own_pics(), bo3=self.bo3.get().strip(), pieces=int(self.pieces.get()), tex=int(self.tex.get()), hd=max(1024, min(2048, 2 * int(self.tex.get()))) if self.hd.get() else 0)
        if a['how'] == 'real' and not a['bo3']:
            messagebox.showinfo('Look', 'Type the name of the BO3 map, for example zm_theater.', parent=self)
            return
        self.run(lambda: build(self.proj, log=self.say, **a), lambda m: messagebox.showinfo('Look', 'Built:\n%s\n\nNext: put it into BO7.' % '\n'.join(m), parent=self))

    def inst(self, on):
        if on and not messagebox.askyesno('Look', 'Put this map and its look into BO7 now?\n\nBO7 must be closed. A backup is made first. Start a Standard match on %s to play it.'
                                          % (self.proj.get('bo7_title') or self.proj['bo7map']), parent=self):
            return
        self.run(lambda: install(self.proj, self.kronos, on, log=self.say), lambda b: messagebox.showinfo('Look', ('It is in.' if on else 'It is out.') + '\nBackup: ' + b, parent=self))


def open_window(root, proj, kronos, room=None):
    return Window(root, proj, kronos, room)


if __name__ == '__main__':
    r = tk.Tk()
    r.withdraw()
    with open(sys.argv[1], encoding='utf-8') as f_:
        w = open_window(r, json.load(f_), os.environ.get('BLACKWING_KRONOS_ROOT', r'C:\BO7 Kronos\cod25\kronos'))
    if '--smoke' in sys.argv:
        w.after(1500, r.destroy)
    w.bind('<Destroy>', lambda e: e.widget is w and r.quit())
    r.mainloop()
