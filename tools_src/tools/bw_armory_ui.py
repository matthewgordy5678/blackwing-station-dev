"""The pages of the Blackwing Weapon Tool around the old editor: Armory, Convert, History, Settings. Used by weapon_maker.pyw.

The work itself is in bw_armory_core (what is in the game, install / remove / undo) and own_weapon (guns out of your BO3 and its mods).
Everything slow runs one after the other in one worker thread; the window only shows it.
"""
import os
import queue
import threading
import tkinter as tk
import traceback
from tkinter import filedialog, ttk

import bw_armory_core as A
import bw_ui as U

SUBS = {'k': 'Fully automatic', 'r': 'Wonder weapon'}
PILL = {'in': ('In your game', 'good'), 'out': ('Taken out', 'dim'), 'packoff': ('Ready, pack is off', 'info'), 'ready': ('Ready to install', 'info'),
        'converted': ('Not built yet', 'warn'), 'none': ('No pack', 'dim')}


# ------------------------------------------------------------------------------------------------ pictures
def picture(root, path, hologram, size):
    """a gun picture for a card; blue and with lines when the gun is not in the game"""
    if not path:
        return None
    try:
        from PIL import Image, ImageOps, ImageTk
        im = Image.open(path).convert('RGBA')
        bb = im.getchannel('A').getbbox()
        if bb:
            im = im.crop(bb)
        im.thumbnail(size, Image.LANCZOS)
        if hologram:
            a = im.getchannel('A')
            g = ImageOps.autocontrast(im.convert('L'), cutoff=1)
            lines = Image.new('L', im.size, 215)
            lines.paste(105, (0, 0, im.size[0], 1))
            px = lines.load()
            for y in range(0, im.size[1], 3):
                for x in range(im.size[0]):
                    px[x, y] = 105
            from PIL import ImageChops
            im = ImageOps.colorize(g, (22, 74, 136), (196, 238, 255)).convert('RGBA')
            im.putalpha(ImageChops.multiply(a, lines))
        return ImageTk.PhotoImage(im, master=root)
    except Exception:  # noqa: BLE001 - a missing picture never stops the page
        return None


# ------------------------------------------------------------------------------------------------ one worker
class Worker:
    """jobs one after the other: do(label, work(log), done(result), fail(error)). done and fail run in the window's thread"""

    def __init__(self, root):
        self.root, self.q, self.back, self.now, self.waiting = root, queue.Queue(), queue.Queue(), None, 0
        threading.Thread(target=self._run, daemon=True).start()
        self._pump()

    @property
    def busy(self):
        return self.now is not None or self.waiting > 0

    def do(self, label, work, done=None, fail=None):
        self.waiting += 1
        self.q.put((label, work, done, fail))

    def _run(self):
        while True:
            label, work, done, fail = self.q.get()
            self.back.put(('start', label))
            try:
                r = work(lambda *t: self.back.put(('say', ' '.join(str(x) for x in t))))
                self.back.put(('done', label, done, r))
            except BaseException as e:  # noqa: BLE001 - shown to the owner
                if not isinstance(e, (A.Stop, ValueError)):
                    traceback.print_exc()
                self.back.put(('fail', label, fail, e))

    def _pump(self):
        try:
            for _ in range(200):
                m = self.back.get_nowait()
                bar = getattr(self.root, '_bw_bar', None)
                if m[0] == 'start':
                    self.now, self.waiting = m[1], self.waiting - 1
                    if m[1]:
                        U.status(self.root, m[1] + ' ...', 'info')
                    bar and bar.progress(-1)
                elif m[0] == 'say':
                    if self.now:
                        U.status(self.root, m[1][:150], 'info')
                else:
                    label, self.now = self.now, None
                    bar and not self.waiting and bar.progress(None)
                    if m[0] == 'done':
                        if label:
                            U.status(self.root, label + ': done', 'good')
                        m[2] and m[2](m[3])
                    else:
                        U.status(self.root, (label + ': ' if label else '') + str(m[3])[:140], 'bad')
                        m[2] and m[2](m[3])
        except queue.Empty:
            pass
        except tk.TclError:
            return
        self.root.after(60, self._pump)


# ------------------------------------------------------------------------------------------------ the Armory page
class ArmoryPage:
    FILTERS = [('all', 'All guns'), ('in', 'In your game'), ('can', 'Ready to install'), ('rest', 'Not built yet')]

    def __init__(self, parent, tool):
        self.t, self.root = tool, parent._root()
        self.find, self.pick, self.pics, self.busy = '', 'all', {}, {}
        self.rack = U.Rack(parent, 'Armory', 'Reading your game ...', self.act, right=self.top)
        self.rack.pack(fill='both', expand=True)
        self.load()

    def top(self, parent):
        f = tk.Frame(parent, bg=U.BG)
        self.which = ttk.Combobox(f, values=[n for _k, n in self.FILTERS], state='readonly', width=16)
        self.which.current(0)
        self.which.bind('<<ComboboxSelected>>', lambda e: self.choose(self.FILTERS[self.which.current()][0]))
        self.which.pack(side='left', padx=(0, 10))
        U.Search(f, 'Search guns', self.search, width=22).pack(side='left')
        return f

    def choose(self, k):
        self.pick = k
        self.fill()

    def search(self, t):
        self.find = t.lower()
        self.fill()

    def load(self):
        def work(_log):
            a = self.t.armory
            a.refresh()
            return {'room': a.room(), 'new': {k for k, g in a.guns.items() if g['state'] == 'in' and a.newer(k)}}

        def done(r):
            self.info = r
            self.fill()
        self.t.work.do('', work, done, lambda e: self.rack.set_sections([], str(e)))

    info = None

    def card(self, g):
        k, st = g['key'], g['state']
        new = k in self.info['new']
        lit = st == 'in'
        if (k, lit) not in self.pics:
            self.pics[(k, lit)] = picture(self.root, g['image'], not lit, U.Rack.PIC)
        b = [{'id': 'view', 'text': 'View'}]
        if k in self.busy:
            b.append({'id': 'wait', 'text': self.busy[k], 'on': False})
        elif lit:
            b += [{'id': 'update', 'text': 'Update', 'kind': 'primary' if new else 'neutral', 'on': new, 'tip': '' if new else 'You have the newest one'},
                  {'id': 'remove', 'text': 'Remove', 'kind': 'danger'}]
        elif st in ('converted',):
            b.append({'id': 'build', 'text': 'Build', 'kind': 'primary', 'tip': 'Makes its pack. After that you can install it.'})
        else:
            b.append({'id': 'install', 'text': 'Install', 'kind': 'primary', 'on': st != 'none'})
        n = g['nums']
        sub = 'Your own gun' if g['mine'] else ('Magazine %d  ·  %d a minute' % (n[1], n[0]) if len(n) > 2 and g['kind'] != 'm' else 'Close combat' if g['kind'] == 'm' else '')
        return {'key': k, 'name': g['name'], 'sub': sub, 'image': self.pics[(k, lit)], 'lit': lit, 'pill': ('New version ready', 'warn') if new else PILL[st], 'buttons': b}

    def fill(self):
        a = self.t.armory
        if self.info is None:
            return
        gs = list(a.guns.values())
        n = sum(g['state'] == 'in' for g in gs)
        head = '%d of %d guns are in your game. Full colour = in your game. Blue hologram = not yet.' % (n, len(gs))
        self.rack.head.set(sub=a.problem or head)
        want = {'all': None, 'in': ('in',), 'can': ('ready', 'packoff', 'out'), 'rest': ('converted', 'none')}[self.pick]
        out = []
        for tab, title in A.TABS:
            all_ = [g for g in gs if (g['tab'] if g['tab'] in dict(A.TABS) else 'own') == tab]
            show = [g for g in all_ if (want is None or g['state'] in want) and (not self.find or self.find in (g['name'] + ' ' + g['key'] + ' ' + title).lower())]
            if show:
                out.append({'title': title, 'note': '%d of %d in your game' % (sum(g['state'] == 'in' for g in all_), len(all_)), 'cards': [self.card(g) for g in show]})
        self.rack.set_sections(out, 'No gun fits that.')

    # -- clicks
    def act(self, k, b):
        g = self.t.armory.guns.get(k)
        if not g or b == 'wait':
            return
        if b in ('', 'view'):
            return self.view(g)
        if b == 'build':
            return self.t.build(k, lambda: self.after(k))
        if k in self.busy:
            return
        run = U.bo7_running()
        if run:
            return self.t.tell('Close BO7 first', 'BO7 is running. Guns can only go in or out while it is closed.', 'warning')
        if b in ('install', 'update'):
            p = self.t.armory.plan(k)
            if p['no']:
                return self.t.tell(g['name'], p['no'], 'info')
            text = 'This puts %s in your game.' % g['name'] if b == 'install' else 'This puts the newer version of %s in your game.' % g['name']
            if p['say']:
                text += '\n\n' + '\n'.join(p['say'])
            if not self.t.ask('Install %s?' % g['name'] if b == 'install' else 'Update %s?' % g['name'], text, 'Install' if b == 'install' else 'Update'):
                return
            self.go(k, 'Installing ' + g['name'], lambda log: self.t.armory.install(k, log), 'Installing')
        elif b == 'remove':
            if self.t.ask('Remove %s?' % g['name'], '%s no longer shows up in the box and in the class page. You can put it back with one click.' % g['name'], 'Remove', 'danger'):
                self.go(k, 'Removing ' + g['name'], lambda log: self.t.armory.remove(k, log), 'Removing')

    def go(self, k, label, work, short):
        self.busy[k] = short
        self.fill()

        def fail(e):
            self.after(k)
            self.t.tell('That did not work', str(e), 'error')
        self.t.work.do(label, work, lambda _r: self.after(k), fail)

    def after(self, k=None):
        self.busy.pop(k, None)
        self.t.changed()

    def view(self, g):
        a = self.t.armory
        n, lines = g['nums'], []
        if len(n) > 6:
            lines.append('Magazine %d   Spare %d   %d shots a minute   Damage %d' % (n[1], n[2], n[0], n[6]))
        lines.append(SUBS.get(g['kind'], '') if len(n) > 6 else g['about'])
        for q in g['on']:
            lines.append('Loads on ' + A.words(A.MAP_NAMES.get(m, m) for m in q['maps'] or A.GUN_MAPS) + '.')
        b = [('close', 'Close', 'neutral')]
        p = a.plan(g['key']) if g['state'] == 'in' or not U.bo7_running() else {'no': 'BO7 is running. Close it to change guns.', 'steps': [], 'say': []}
        if g['state'] != 'in':
            lines += [p['no']] if p['no'] else p['say']
            if not p['no']:
                b.insert(0, ('install', 'Install', 'primary'))
        big = picture(self.root, g['image'], g['state'] != 'in', (440, 190))

        def build(f):
            c = tk.Label(f, image=big, bg=U.CARD) if big else tk.Label(f, bg=U.CARD)
            c.pack(pady=(14, 4))
        r = U.dialog(self.root, g['name'], '\n'.join(x for x in lines if x), tuple(b), icon='good' if g['state'] == 'in' else 'info', cancel='close', build=build,
                     detail='Short name: %s   State: %s' % (g['key'], A.SAY[g['state']]))
        if r == 'install':
            self.act(g['key'], 'install')


# ------------------------------------------------------------------------------------------------ Convert
class ConvertPage:
    MOST = 120

    def __init__(self, parent, tool):
        self.t, self.root, self.lib, self.find, self.busy = tool, parent._root(), None, '', {}
        self.list = U.CardList(parent, 'Convert', 'Every gun in your Black Ops 3 and its mods. Pick one, then press Build in the Armory.', self.act, right=self.top)
        self.list.pack(fill='both', expand=True)
        self.list.set_sections([], 'Reading the guns of your Black Ops 3. The first time this takes a few minutes.')
        self.load()

    def top(self, parent):
        f = tk.Frame(parent, bg=U.BG)
        U.Button(f, text='From a folder', kind='neutral', command=self.folder).pack(side='left', padx=(0, 10))
        U.Search(f, 'Search guns', self.search, width=26).pack(side='left')
        return f

    def search(self, t):
        self.find = t.lower()
        self.fill()

    def load(self):
        def work(log):
            return A.guns_job(['gunlist'], self.t.armory.built, log)

        def done(lib):
            self.lib = lib
            self.fill()
        self.t.work.do('Reading the guns of your Black Ops 3', work, done, lambda e: self.list.set_sections([], 'Your Black Ops 3 guns could not be read: %s' % e))

    def fill(self):
        if self.lib is None:
            return
        have, out, n, left = self.t.armory.guns, {}, 0, 0
        for r in self.lib:
            name = r['shown'] or r['weapon']
            if self.find and self.find not in (name + ' ' + r['weapon'] + ' ' + r['title'] + ' ' + r['key']).lower():
                continue
            if n >= self.MOST:
                left += 1
                continue
            n += 1
            g = have.get(r['pack'] or r['key'])
            b = [{'id': 'wait', 'text': self.busy[r['key']], 'on': False}] if r['key'] in self.busy else \
                [{'id': 'show', 'text': 'In the Armory', 'on': True}] if g else [{'id': 'convert', 'text': 'Convert', 'kind': 'primary'}]
            out.setdefault(r['title'], []).append({'key': r['key'], 'name': name, 'sub': '%s  ·  %s' % (r['class'] or 'gun', r['weapon']), 'pill': PILL[g['state']] if g else None, 'buttons': b})
        s = [{'title': t, 'note': '%d shown' % len(c), 'cards': c} for t, c in out.items()]
        if left:
            s.append({'title': '%d more' % left, 'note': 'type in the search box to find them', 'cards': []})
        self.list.set_sections(s, 'No gun fits that.')

    def act(self, k, b):
        if b == 'show':
            self.t.show_gun(next((r['pack'] for r in self.lib if r['key'] == k), None) or k)
        elif b == 'convert' and k not in self.busy:
            self.go(k, k)

    def folder(self):
        d = filedialog.askdirectory(parent=self.root, title='The folder with the gun (its .cast model and pictures)')
        if d:
            self.go(d, os.path.basename(d))

    def go(self, what, name):
        self.busy[what] = 'Converting'
        self.fill()

        def work(log):
            return A.guns_job(['convert', what], self.t.armory.built, log)

        def done(new):
            self.busy.pop(what, None)
            self.t.changed()
            self.fill()
            if self.t.ask('Converted', 'The gun is converted and in your Armory under its class.\n\nBuild its pack now? BO7 has to be closed for that, and it takes a few minutes.', 'Build now'):
                self.t.build(new[0] if new else None, self.t.changed)

        def fail(e):
            self.busy.pop(what, None)
            self.fill()
            self.t.tell('This gun could not be converted', str(e), 'error')
        self.t.work.do('Converting ' + name, work, done, fail)


# ------------------------------------------------------------------------------------------------ History
class HistoryPage:
    WORD = {'install': 'put in your game', 'remove': 'taken out', 'update': 'updated'}
    STATE = {'in': ('Done', 'good'), 'undone': ('Undone', 'dim'), 'put back': ('Failed, put back', 'warn'), 'broken': ('Needs a look', 'bad'), 'started': ('Not finished', 'warn')}

    def __init__(self, parent, tool):
        self.t = tool
        self.list = U.CardList(parent, 'History', 'What this tool changed in your game. Undo takes the newest one back.', self.act)
        self.list.pack(fill='both', expand=True)
        self.fill()

    def fill(self):
        h = self.t.armory.history()
        last = next((r['id'] for r in h if r['state'] == 'in'), None)
        days = {}
        for r in h[:200]:
            b = [{'id': 'undo', 'text': 'Undo'}] if r['id'] == last else []
            if r.get('error'):
                b.append({'id': 'why', 'text': 'Why?'})
            days.setdefault(r['when'][:10], []).append({'key': r['id'], 'name': '%s %s' % (r.get('name') or ', '.join(r['guns']), self.WORD.get(r['what'], r['what'])), 'sub': r['when'][11:16] + '  ·  the old files are kept',
                                                       'pill': self.STATE.get(r['state'], (r['state'], 'dim')), 'buttons': b})
        self.list.set_sections([{'title': d, 'note': '', 'cards': c} for d, c in days.items()], 'Nothing changed yet.')

    def act(self, k, b):
        r = next((r for r in self.t.armory.history() if r['id'] == k), None)
        if b == 'why' and r:
            self.t.tell('What went wrong', r.get('error') or '', 'info')
        elif b == 'undo' and self.t.ask('Undo this?', 'Your game goes back to how it was before.', 'Undo'):
            self.t.work.do('Undo', self.t.armory.undo, lambda _r: self.t.changed(), lambda e: (self.t.changed(), self.t.tell('That did not work', str(e), 'error')))


# ------------------------------------------------------------------------------------------------ Settings
def settings_page(parent, tool):
    root = parent._root()
    U.PageHead(parent, 'Settings', 'The colour is for all Blackwing tools. The folders are the ones all tools share.').pack(fill='x')
    f = tk.Frame(parent, bg=U.BG)
    f.pack(fill='both', expand=True, padx=26, pady=8)
    p = U.Panel(f, 'Blade colour')
    p.pack(fill='x', pady=(0, 14))
    v = tk.StringVar(root, value=U.saber_name())
    for n in U.SABERS:
        tk.Radiobutton(p.inside, text=n.capitalize(), value=n, variable=v, bg=U.CARD, fg=U.FG, command=lambda: U.set_saber(v.get(), root)).pack(side='left', padx=(0, 18))
    p = U.Panel(f, 'Folders')
    p.pack(fill='x', pady=(0, 14))
    a = tool.armory
    for t, d in (('Your game', a.game.root), ('Finished gun packs', a.built), ('Backups', a.keep)):
        r = tk.Frame(p.inside, bg=U.CARD)
        r.pack(fill='x', pady=2)
        tk.Label(r, text=t, width=20, anchor='w', bg=U.CARD, fg=U.DIM).pack(side='left')
        tk.Label(r, text=d, anchor='w', bg=U.CARD, fg=U.FG).pack(side='left')
        U.Button(r, text='Open', kind='neutral', command=lambda d=d: os.path.isdir(d) and os.startfile(d)).pack(side='right')
    try:
        import bw_paths
        U.Button(p.inside, text='Change folders', kind='neutral', command=lambda: bw_paths.paths_dialog(root, 'Blackwing Weapon Tool')).pack(anchor='w', pady=(10, 0))
    except (ImportError, AttributeError):
        pass
    p = U.Panel(f, 'Room for models')
    p.pack(fill='x', pady=(0, 14))
    box = tk.Label(p.inside, text='Reading ...', justify='left', anchor='w', bg=U.CARD, fg=U.FG)
    box.pack(anchor='w')

    def room(r):
        box.configure(text='\n'.join('%s: %s of %s points used, %d of %d packs' % (A.MAP_NAMES.get(m, m), format(p_, ','), format(A.K.POINTS, ','), z, A.K.ZONES) for m, (p_, z) in r.items()))
    tool.on_change.append(lambda: tool.work.do('', lambda _l: a.room(), room))
    tool.work.do('', lambda _l: a.room(), room)
    tk.Label(f, text='Gun sounds are off: BO7 crashed with added sounds on 10 December, so this tool leaves them out.', bg=U.BG, fg=U.DIM, justify='left').pack(anchor='w', padx=4)


# ------------------------------------------------------------------------------------------------ the whole tool
class WeaponTool:
    """root + workbench(parent) = the old editor, unchanged, as its own page"""

    def __init__(self, root, workbench, start='armory', armory=None):
        self.root, self.on_change = root, []
        self.armory = armory or A.Armory()
        self.shell = None
        self.work = Worker(root)
        self.pages = {}
        self.shell = U.Shell(root, 'Weapon Tool', [
            ('armory', 'Armory', self.make('armory', ArmoryPage)), ('workbench', 'Workbench', workbench), ('convert', 'Convert', self.make('convert', ConvertPage)),
            ('history', 'History', self.make('history', HistoryPage)), ('settings', 'Settings', lambda p: settings_page(p, self))], start=start)
        self.shell.on_show = self.shown

    def shown(self, k):
        if k == 'history' and 'history' in self.pages:
            self.pages['history'].fill()
        if k == 'workbench' and self.on_workbench:
            self.on_workbench()

    on_workbench = None

    def close(self, really):
        """the window's X: a job that writes into the game is never cut off"""
        if self.work.now and not self.ask('Still working', self.work.now + ' is not finished. Close anyway?\n\nA gun that is going in right now would be left half done.', 'Close anyway', 'danger'):
            return
        really()

    def make(self, key, cls):
        def build(parent):
            self.pages[key] = cls(parent, self)
        return build

    def changed(self):
        if 'armory' in self.pages:
            self.pages['armory'].load()
        if 'history' in self.pages:
            self.pages['history'].fill()
        for f in self.on_change:
            f()

    def show_gun(self, key):
        self.shell.show('armory')
        p = self.pages['armory']
        p.pick = 'all'
        p.which.current(0)
        p.fill()
        self.root.after(80, lambda: p.rack.see(key))

    def build(self, key, after):
        g = self.armory.guns.get(key)
        if U.bo7_running():
            return self.tell('Close BO7 first', 'Building a pack needs the whole PC. Close BO7 and press Build again.', 'warning')

        def done(packs):
            after()
            self.tell('Built', 'The pack is ready. Press Install on the gun to put it in your game.' if packs else 'Your packs were already up to date.', 'good')
        self.work.do('Building the pack for ' + (g['name'] if g else 'your guns'), lambda log: A.guns_job(['build'] + ([key] if key else []), self.armory.built, log), done, lambda e: (after(), self.tell('The pack was not built', str(e), 'error')))

    def tell(self, title, text, icon='info'):
        U.dialog(self.root, title, text, icon=icon)

    def ask(self, title, text, yes, kind='primary'):
        return U.dialog(self.root, title, text, (('yes', yes, kind), ('no', 'Not now', 'neutral')), icon='question', cancel='no') == 'yes'
