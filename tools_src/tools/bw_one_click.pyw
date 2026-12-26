"""Blackwing One-Click Map: pick a BO3 map, press one button. The work is in map_port; this file is only the window.

Two pages. "Maps": every map as a tile with its own hologram plan (gold = it is in your game). "Mission": the map you picked,
one big button, and the steps lighting up one after the other. Every step runs in a second thread and talks to the window
through a queue. The only thing that changes the Kronos folder is the install step, and it asks here first."""
import os
import queue
import sys
import threading
import webbrowser

HERE = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, 'frozen', False) else __file__))
CODE = os.path.dirname(os.path.abspath(__file__))
for p in (CODE, HERE):
    if p not in sys.path:
        sys.path.insert(0, p)
APP = 'Blackwing One-Click Map'
if __name__ == '__main__':                    # in an EXE, or without numpy: the real tool in the tools folder does the work
    from map_port import packed
    if packed.needed():
        try:
            sys.exit(packed.hand_over(sys.argv[1:]))
        except packed.Stop as e:
            import tkinter
            from tkinter import messagebox
            r = tkinter.Tk()
            r.withdraw()
            messagebox.showerror(APP, str(e), parent=r)
            sys.exit(2)
    try:                                      # the shared Blackwing look (tools/bw_ui.py)
        import bw_ui
        bw_ui.install('One-Click Map')
    except Exception:  # noqa: BLE001 - said in main()
        pass
import tkinter as tk  # noqa: E402
from tkinter import messagebox  # noqa: E402

import bw_ui as U  # noqa: E402
from map_port import env, install, lookalike, ownhost, pipeline  # noqa: E402

HINT = 'Every BO3 map this PC knows. Gold = in your game already. The little plans are only decoration, not the real layout.'
FAULT = 'No real BO3 map can start in BO7 now: the compiled map script in Kronos is broken. The gold button of a map tells more.'

GUIDE = 'docs/ONE_CLICK_MAP.md'
GUIDE_WEB = 'https://matthewgordy5678.github.io/blackwing-station-bo7/'
STEP = {'wait': 'wait', 'run': 'run', 'ok': 'ok', 'bad': 'bad'}


def guide():
    """the guide next to the program (or one folder up), else its page on the web"""
    for d in (HERE, os.path.dirname(HERE), os.path.dirname(CODE)):
        p = os.path.join(d, *GUIDE.split('/'))
        if os.path.isfile(p):
            return p
    return GUIDE_WEB


def pill_of(m):
    """the small plate on a map tile"""
    s = m['state']
    if s.startswith('in Kronos'):
        return ('In your game', 'good')
    if s in ('zone files made', 'package ready'):
        return ('Ready to go in', 'info')
    if 'fault' in s or 'missing' in s:
        return ('Needs a new run', 'warn')
    if s == 'not out of BO3':
        return ('Not exported', 'dim')
    return ('Not started', 'dim')


class App:
    def __init__(self, root, E=None, pick=''):
        self.root, self.E, self.q, self.runner, self.maps, self.busy = root, E or env.Env(), queue.Queue(), None, [], False
        self.pick = pick                      # bw_one_click.pyw <map>: that map is chosen at the start (Map Maker does this)
        self.map = pick or None               # the key of the map on the Mission page
        self.problem, self.result = '', ('', 'dim')
        self.fault = ''
        root.title(APP)
        root.geometry('1180x800')
        root.minsize(940, 720)
        self.only, self.tour = tk.BooleanVar(root, False), tk.BooleanVar(root, True)
        self.alone = tk.BooleanVar(root, True)                # a level of its own under the map, no BO7 map
        self.plain = tk.BooleanVar(root, False)               # Ghosts Extinction maps: False = keep hives, drill and Cryptid places (the owner's default)
        self.shell = U.Shell(root, 'One-Click Map', [('maps', 'Maps', self.maps_page), ('mission', 'Mission', self.mission_page)])
        self.shell.bar.add_action('Guide', lambda: self.open(guide()))
        self.shell.bar.add_action('Open Kronos', self.kronos)
        self.shell.page('mission')
        root.protocol('WM_DELETE_WINDOW', self.close)
        root.after(80, self.pump)
        self.reload()

    # ---- the Maps page -------------------------------------------------------------------------------------------------
    def maps_page(self, parent):
        self.rack = U.Rack(parent, 'Pick a map', HINT, self.tile,
                           right=self.top_buttons, tile=292, tile_h=226)
        self.rack.set_sections([], 'Looking at your maps ...')
        return self.rack

    def top_buttons(self, parent):
        f = tk.Frame(parent, bg=U.BG)
        U.Button(f, text='Look again', kind='neutral', command=self.reload).pack(side='left')
        return f

    def tile(self, key, _button):
        if not (self.busy and self.runner):   # while a map is being made, the Mission page stays with that map
            self.choose(key)
        elif key != self.map:
            self.line('One map at a time: this one is still being made.', 'warn')
        self.shell.show('mission')

    def fill(self):
        if self.problem:
            return self.rack.set_sections([], 'The map list could not be read:\n\n%s\n\nNothing was changed. Press "Look again" when it is fixed.' % self.problem)
        secs = []
        mp = lambda m: m['map'].startswith('mp_')
        for head, way in (('Real BO3 maps', ('known', 'new')), ('Multiplayer maps (become Zombies maps)', None), ('Rebuilt from BO7 props (Map Maker)', ('lookalike',))):
            rows = [m for m in self.maps if (m['way'] in way and not mp(m) if way else mp(m))]
            if not rows and not way:
                continue
            inn = sum(1 for m in rows if m['state'].startswith('in Kronos'))
            secs.append({'title': head, 'note': '%d of %d in your game' % (inn, len(rows)), 'cards': [
                {'key': m['map'], 'name': m['title'], 'sub': m['state'][:1].upper() + m['state'][1:], 'lit': m['state'].startswith('in Kronos'),
                 'image': U.map_picture(self.root, m['map'], m['state'].startswith('in Kronos')), 'pill': pill_of(m),
                 'buttons': [{'id': 'open', 'text': 'Open', 'kind': 'soft' if m['state'].startswith('in Kronos') else 'primary',
                              'tip': 'Opens this map on the Mission page. Nothing is changed yet.'}]} for m in rows]})
        self.rack.set_sections(secs, 'No BO3 map was found on this PC.\n\nThe Guide (left) says where the tool looks.')

    # ---- the Mission page ----------------------------------------------------------------------------------------------
    def mission_page(self, parent):
        self.head = U.PageHead(parent, 'Mission', 'Pick a map on the Maps page first.', right=self.back_button)
        self.head.pack(fill='x')
        self.cv = c = tk.Canvas(parent, bg=U.BG, highlightthickness=0, bd=0)
        c.pack(fill='both', expand=True)
        self.p_steps = U.Panel(c, 'Mission steps', pad=16)
        self.track = U.StepTrack(self.p_steps.inside, pipeline.STAGES, bg=U.CARD, width=340)
        self.track.pack(fill='both', expand=True)
        self.hero = U.Hero(c, 'Put this map into BO7', 'Pick a map first', self.start, on=False)
        self.p_opt = U.Panel(c, 'Options', pad=16)
        o = self.p_opt.inside
        kw = dict(bg=U.CARD, fg=U.FG, selectcolor=U.FIELD, activebackground=U.CARD, activeforeground=U.FG, anchor='w')
        tk.Checkbutton(o, text='Only make the package, do not install', variable=self.only, **kw).pack(fill='x')
        self.c_alone = tk.Checkbutton(o, text='On a map of its own, no BO7 map under it', variable=self.alone, **kw)
        self.c_alone.pack(fill='x', pady=(2, 0))
        self.c_tour = tk.Checkbutton(o, text='The map tests itself in the next match (prop maps)', variable=self.tour, state='disabled', **kw)
        self.c_tour.pack(fill='x', pady=(2, 0))
        self.c_plain = tk.Checkbutton(o, text='Extinction map: normal Zombies rules, no hives and drill', variable=self.plain, state='disabled', **kw)
        self.c_plain.pack(fill='x', pady=(2, 0))
        self.row = U.Panel(c, 'This map', pad=16)
        r = self.row.inside
        self.b_sel = U.Button(r, text='Load this map', kind='soft', command=lambda: self.other('choose'), state='disabled')
        self.b_out = U.Button(r, text='Take it out', kind='danger', command=lambda: self.other('undo'), state='disabled')
        self.b_stop = U.Button(r, text='Stop after this step', kind='warn', command=self.stop, state='disabled')
        self.b_folder = U.Button(r, text='Package folder', kind='neutral', command=self.folder, state='disabled')
        for i, b in enumerate((self.b_sel, self.b_out, self.b_stop, self.b_folder)):
            b.grid(row=i // 2, column=i % 2, sticky='ew', padx=(0, 8) if i % 2 == 0 else 0, pady=(0, 8) if i < 2 else 0)
        r.columnconfigure(0, weight=1, uniform='b')
        r.columnconfigure(1, weight=1, uniform='b')
        for p in (self.p_opt, self.row):
            p.inside.bind('<Configure>', lambda e: self.root.after_idle(self.lay), add='+')
        self.p_log = U.Panel(c, 'Log', pad=14, stretch=True)
        self.log = tk.Text(self.p_log.inside, height=6, bg=U.FIELD, fg='#cfe0f0', relief='flat', wrap='word', font=('Consolas', 9), state='disabled',
                           highlightthickness=0, bd=0, padx=8, pady=6)
        self.log.pack(fill='both', expand=True)
        for tag, col in (('bad', '#ff8f88'), ('good', U.GOOD), ('note', U.WARN), ('dim', U.DIM), ('hint', U.FAINT)):
            self.log.tag_configure(tag, foreground=col)
        self.say('What the tool does shows up here, line by line.', 'hint')
        self.ids = [c.create_window(0, 0, window=x, anchor='nw') for x in (self.p_steps, self.hero, self.p_opt, self.row, self.p_log)]
        c.bind('<Configure>', lambda e: self.lay())
        return None

    def back_button(self, parent):
        f = tk.Frame(parent, bg=U.BG)
        U.Button(f, text='All maps', kind='neutral', command=lambda: self.shell.show('maps')).pack(side='left')
        return f

    def lay(self):
        """steps on the left, the big button and the options on the right, the log under both"""
        c = self.cv
        W, H = c.winfo_width(), c.winfo_height()
        if W < 200:
            return
        c.delete('back')
        U.sky(c, 0, -self.head.hh)
        U.planet(c, W, H)
        c.tag_lower('planet')
        c.tag_lower('sky')
        c.addtag_withtag('back', 'sky')
        c.addtag_withtag('back', 'planet')
        x0, gap, top = 26, 16, 4
        lw = max(330, min(430, int((W - x0 - 22) * .44)))
        sh = self.track.winfo_reqheight() + 16 * 2 + 26
        rx, rw = x0 + lw + gap, W - 22 - (x0 + lw + gap)
        s, h, o, r, g = self.ids
        c.coords(s, x0, top)
        c.itemconfigure(s, width=lw, height=sh)
        c.coords(h, rx, top)
        c.itemconfigure(h, width=rw, height=self.hero.hh)
        tall = lambda p: p.inside.winfo_reqheight() + p.top + p.pad
        oy = top + self.hero.hh + gap
        oh, rh = tall(self.p_opt), tall(self.row)
        c.coords(o, rx, oy)
        c.itemconfigure(o, width=rw, height=oh)
        ry = oy + oh + gap
        c.coords(r, rx, ry)
        c.itemconfigure(r, width=rw, height=rh)
        ly = max(top + sh, ry + rh) + gap
        if H - ly - 14 < 110:                                              # a low window: the log goes beside the steps
            ly = ry + rh + gap
            c.coords(g, rx, ly)
            c.itemconfigure(g, width=rw, height=max(60, H - ly - 14))
        else:
            c.coords(g, x0, ly)
            c.itemconfigure(g, width=W - 22 - x0, height=H - ly - 14)

    def say(self, text, tag=None):
        if tag is None:
            s = text.strip()
            tag = 'bad' if s.startswith(('STOP', 'FAIL')) else 'note' if s.startswith('note') else 'dim' if text.startswith('  ') else ''
        self.log.configure(state='normal')
        self.log.insert('end', text + '\n', tag)
        self.log.see('end')
        self.log.configure(state='disabled')

    def open(self, p):
        if p.startswith('http'):
            webbrowser.open(p)
        else:
            os.startfile(p)

    def line(self, text, kind='dim'):
        self.shell.console.say(text, kind)

    # ---- what the threads send -----------------------------------------------------------------------------------------
    def pump(self):
        try:
            while True:
                kind, *a = self.q.get_nowait()
                if kind == 'log':
                    self.say(a[0])
                elif kind == 'step':
                    self.track.set(a[0], STEP.get(a[1], 'wait'), a[2][:90])
                    n = len(pipeline.STAGES)
                    self.shell.console.progress(min(1.0, (self.track.done() + (.5 if a[1] == 'run' else 0)) / n))
                    if a[1] == 'run':
                        self.line(dict(pipeline.STAGES).get(a[0], a[0]) + ' ...', 'info')
                elif kind == 'maps':
                    self.show(a[0])
                elif kind == 'ask':
                    a[1].append(U.dialog(self.root, APP, a[0], (('yes', 'Yes', 'primary'), ('no', 'No', 'neutral')), icon='question', cancel='no') == 'yes')
                    a[2].set()
                elif kind == 'pick':
                    k = U.dialog(self.root, APP, a[0], tuple((q, t, 'neutral') for q, t in a[1]) + (('', 'Stop', 'danger'),), icon='question', cancel='')
                    a[2].append(k or None)
                    a[3].set()
                elif kind == 'end':
                    self.finished(*a)
        except queue.Empty:
            pass
        except tk.TclError:
            return
        self.root.after(80, self.pump)

    def ask(self, text):
        """called in the work thread: the question is shown in the window, the thread waits for the click"""
        out, ev = [], threading.Event()
        self.q.put(('ask', text, out, ev))
        ev.wait()
        return bool(out and out[0])

    def pick_one(self, text, options):
        """like ask(), with more than yes and no; None = stop"""
        out, ev = [], threading.Event()
        self.q.put(('pick', text, options, out, ev))
        ev.wait()
        return out[0] if out else None

    def work(self, fn, words='', listing=False):
        if self.busy:
            return
        self.busy = True
        if not listing:
            self.result = ('', 'dim')
        self.buttons()
        self.line(words, 'info')
        self.shell.console.progress(-1)

        def go():
            try:
                self.q.put(('end', True, fn() or '', listing))
            except env.Stop as e:
                self.q.put(('end', False, str(e), listing))
            except Exception as e:  # noqa: BLE001
                self.q.put(('end', False, '%s: %s' % (type(e).__name__, e), listing))
        threading.Thread(target=go, daemon=True).start()

    def finished(self, ok, text, listing=False):
        self.busy, self.runner = False, None
        self.shell.console.progress(None)
        if listing:                           # only the list was read
            self.problem = '' if ok else text
            if not ok:
                self.say(text, 'bad')
                self.fill()
            self.line(*(self.result if ok else (text.split('\n')[0][:160], 'bad')))
            return self.buttons()
        if text:
            self.say(text, 'good' if ok else 'bad')
        self.result = (text.split('\n')[0][:160], 'good' if ok else 'bad')
        self.line(*self.result)
        self.buttons()
        if text:
            self.reload()

    # ---- the list ------------------------------------------------------------------------------------------------------
    def reload(self):
        def look():
            self.fault = install.script_fault(self.E)
            self.q.put(('maps', pipeline.catalog(self.E) + lookalike.catalog(self.E, self.pick)))
        self.work(look, 'Looking at your maps ...', listing=True)

    def show(self, maps):
        self.maps, self.problem = maps, ''
        self.rack.head.set('Pick a map', FAULT if self.fault else HINT)
        self.fill()
        first = self.pick and not getattr(self, '_picked', False)
        if self.map and self.chosen():
            self.choose(self.map, keep_steps=True)
            if first:
                self._picked = True
                self.shell.show('mission')
                self.rack.see(self.map)
        else:
            self.choose(None)

    def chosen(self):
        return next((m for m in self.maps if m['map'] == self.map), None)

    def choose(self, key, keep_steps=False):
        self.map = key
        m = self.chosen()
        self.head.set(m['title'] if m else 'Mission', (m['state'][:1].upper() + m['state'][1:] + '.  ' + ('A multiplayer map: it becomes a Zombies map first, then it shows up under its new name.' if m['map'].startswith('mp_') else 'A real BO3 map.' if m['way'] != 'lookalike' else 'Rebuilt from BO7 props in the Map Maker.'))
                      if m else 'Pick a map on the Maps page first.')
        if not self.busy and not keep_steps:
            self.track.reset()
        self.buttons()

    def buttons(self):
        m = self.chosen()
        on = lambda c: 'normal' if c and not self.busy else 'disabled'
        real = m and m['way'] != 'lookalike'
        if self.busy and self.runner:
            self.hero.set('Working ...', 'Nothing goes into Kronos without your OK.', on=False)
        elif not m:
            self.hero.set('Put this map into BO7', 'Pick a map first', on=False)
        elif self.only.get():
            self.hero.set('Make the package', '%s: every step up to the checked package, nothing is installed' % m['title'], on=not self.busy)
        else:
            self.hero.set('Put this map into BO7', '%s: convert, check, package, then it asks before it goes into Kronos' % m['title'], on=not self.busy)
        self.c_alone.configure(state=on(real))
        self.c_tour.configure(state=on(m and not real))
        self.c_plain.configure(state=on(m and m['map'].startswith('mp_alien_')))
        self.b_sel.configure(state=on(real and m['state'].startswith('in Kronos')))
        self.b_out.configure(state=on(m and (install.last(self.E, m['map']) or (install.cut_off(self.E) or {}).get('map') == m['map'])))
        self.b_folder.configure(state=on(m and self.package(m['map'])))
        self.b_stop.configure(state='normal' if self.busy and self.runner else 'disabled')

    # ---- the buttons ---------------------------------------------------------------------------------------------------
    def start(self):
        m = self.chosen()
        if not m or self.busy:
            return
        confirm = None if self.only.get() else self.ask
        log = lambda s: self.q.put(('log', s))
        go_ = lookalike.run if m['way'] == 'lookalike' else pipeline.run
        self.track.reset()
        self.runner = r = pipeline.Run(self.E, m['map'], log, lambda k, s, t='': self.q.put(('step', k, s, t)))
        r.self_tour = self.tour.get()
        r.own_level, r.pick = self.alone.get(), self.pick_one
        more = {'mode': 'zombies' if self.plain.get() else 'preserve'} if m['map'].startswith('mp_alien_') else {}

        def go():
            d = go_(self.E, m['map'], log, confirm, runner=r, **more)
            if d['state'] == 'installed' and d['way'] == 'lookalike':
                return '%s is in Kronos. Start a solo match on %s to play it: only the game shows that it works.' % (d['title'], d['facts']['host'])
            if d['state'] == 'installed':
                return '%s is in Kronos and switched on. Now play it: only the game shows that it works.' % d['title']
            return '%s: the package is ready and checked: %s' % (d['title'], d['facts']['package'])
        self.work(go, 'Working on %s ...' % m['title'])
        self.buttons()

    def stop(self):
        if self.runner:
            self.runner.stop_after = True
            self.line('It stops after this step.', 'warn')

    def other(self, what):
        m, log = self.chosen(), lambda s: self.q.put(('log', s))
        if what == 'undo':
            self.work(lambda: install.undo(self.E, m['map'], self.ask, log) and 'It is out of Kronos.')
        elif ownhost.of_map(self.E, m['map']):
            self.work(lambda: '%s is loaded now.' % m['title'] if ownhost.swap_in(self.E, m['map'], self.ask, self.pick_one, log) is not None else '')
        else:
            self.work(lambda: '%s is the map that loads now.' % m['title'] if install.choose(
                self.E, m['map'], pipeline.packs_in_kronos(self.E, m['map']), self.ask, log) is not None else '')

    def package(self, name):
        try:
            w = lookalike.work_of(self.E, name) if name.startswith('imp_') else pipeline.C.work_of(self.E, name)
            d = env.jread(os.path.join(w, 'one_click', 'report.json'), {}) or {}
        except OSError:
            return None
        p = (d.get('facts') or {}).get('package')
        return p if p and os.path.isdir(p) else None

    def folder(self):
        m = self.chosen()
        p = m and self.package(m['map'])
        if p:
            os.startfile(p)

    def kronos(self):
        p = os.path.join(self.E.game, 'KronosLauncher.exe')
        if not os.path.isfile(p):
            return U.dialog(self.root, APP, 'KronosLauncher.exe is not in %s' % self.E.game, icon='info')
        if self.busy:
            return U.dialog(self.root, APP, 'Wait until this step is done, then start the game.', icon='info')
        if U.dialog(self.root, APP, 'Start the Kronos launcher now?', (('yes', 'Start it', 'primary'), ('no', 'Not now', 'neutral')), icon='question', cancel='no') == 'yes':
            os.startfile(p, cwd=self.E.game)

    def close(self):
        if self.busy and self.runner and U.dialog(self.root, 'Still working', 'It is still working. Close anyway? The next start goes on from the last finished step.',
                                                  (('stay', 'Keep it open', 'primary'), ('go', 'Close anyway', 'danger')), icon='warning', cancel='stay') != 'go':
            return
        self.root.destroy()


def main():
    root = tk.Tk()
    if getattr(root, '_bw_look', None) is None:                             # started with --classic: this window is only there in the new look
        U.install('One-Click Map')
        root.destroy()
        root = tk.Tk()
    try:
        app = App(root, pick=next((a for a in sys.argv[1:] if not a.startswith('-')), ''))
    except env.Stop as e:
        messagebox.showerror(APP, str(e))
        return
    app.only.trace_add('write', lambda *_a: app.buttons())
    root.mainloop()


if __name__ == '__main__':
    main()
