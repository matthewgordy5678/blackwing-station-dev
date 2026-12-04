r"""agent_board.py (12-04): WHO DOES WHAT. One list of open work, the AI that should do each job, and a ready message to paste to that AI.

  py -3.12 tools\agent_board.py                          the board: for each AI its next jobs
  py -3.12 tools\agent_board.py who "fix the zombie paths"   which AI fits, and why
  py -3.12 tools\agent_board.py add "text" [--to Codex]      put a job on the board (without --to it picks the AI itself)
  py -3.12 tools\agent_board.py say 12                   the message for that AI, ready to copy
  py -3.12 tools\agent_board.py start|done|stop 12       change a job
  py -3.12 tools\agent_board.py out|back Claude          that AI has no usage left / has it again: the next one takes its jobs
  py -3.12 tools\agent_board.py tried glass              what was tried for this already (with --way --result --proof: write a new try down)
  py -3.12 tools\agent_board.py window                  the same as a window (also in Studio Health)
  py -3.12 tools\agent_board.py page                     also writes WHO_DOES_WHAT.md for the phone (Drive)

Data: data\agent_board.json. It only advises and writes text: it sends nothing, starts no AI and never starts BO7."""
import argparse, json, os, re, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(os.path.dirname(HERE), 'data', 'agent_board.json')
PAGE = r'G:\My Drive\Blackwing\WHO_DOES_WHAT.md'
TRIED = os.path.join(os.path.dirname(HERE), 'data', 'experiments.json')             # what was tried already, so nobody does it twice
RESULTS = ('works', 'half', 'failed', 'blocked', 'not tested')
YOU = 'You'
# the owner's roles of 2026-12-04. words = what a job sounds like; after = who takes it when that AI is out of usage
AGENTS = {
    'Claude': {'role': 'live BO7 tests, what the engine can and can not do', 'after': 'Codex',
               'words': 'live bo7 test play match launch install photo picture video screenshot proof runner gun guns hands hold weapon nacht kino harvest catwalk engine limit'},
    'Codex': {'role': 'converter, linker, tools, game readers, EXE and Drive', 'after': 'Antigravity',
              'words': 'tool tools gui window button exe build rebuild drive github sync release tracker backlog docs data json list linker converter reader readers format waw bo1 bo2 bo6 cache caching incremental registration shared'},
    'Antigravity': {'role': 'materials, animations, light, parallel conversion', 'after': 'Codex',
                    'words': 'material materials glass leaves foliage smoke particle particles transparent transparency animation animations skeleton rig character characters light lighting fog shadow parallel conversion'},
    'Kilo': {'role': 'script translation, collision, original gameplay', 'after': 'Antigravity',
             'words': 'script scripts translate translation gsc collision floor floors stairs walls paths navigation nav zombie zombies boss bosses trap traps easter egg quest relic relics elevator teleporter gameplay godot'},
    YOU: {'role': 'only you can do it', 'after': YOU, 'words': 'click yes admin windows voice recording decide choose buy friend second player steam owner approve permission'}}
RULES = ['Read AGENTS.md and BLACKWING_DEVELOPMENT_RULES.md first, then the end of group_chat.md.',
         'Take an edit lock (tools\\edit_lock.py) before you change a file. Back up first.',
         'Only Claude starts or installs into BO7, unless the owner says otherwise.',
         'Do not call anything done without a real test. Offline checks are not live proof.',
         'If a way fails, try a different one. Write every try down: py -3.12 tools\\agent_board.py tried "<blocker>" --way "..." --result works|half|failed|blocked --proof "..."',
         'When you finish, write what you changed and tested at the end of group_chat.md.']
STATES = ('open', 'working', 'done', 'stopped')


def who(text):
    """-> [(agent, points, words)] best first. Nothing fits = Codex, who owns the shared tools"""
    w = re.findall(r'[a-z0-9]+', text.lower())
    r = [(a, sum(1 for x in set(w) if x in d['words'].split()), sorted(x for x in set(w) if x in d['words'].split())) for a, d in AGENTS.items()]
    r.sort(key=lambda x: (-x[1], list(AGENTS).index(x[0])))
    return r if r[0][1] else [('Codex', 0, [])]


def load(p=DATA):
    if os.path.isfile(p):
        with open(p, encoding='utf-8') as f:
            return json.load(f)
    return {'schema': 'blackwing_agent_board/1', 'next': 1, 'out': [], 'jobs': []}


def save(j, p=DATA):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    j['time'] = time.strftime('%Y-%m-%d %H:%M')
    with open(p + '.tmp', 'w', encoding='utf-8') as f:
        json.dump(j, f, indent=1, ensure_ascii=False)
    os.replace(p + '.tmp', p)


def add(j, text, to=None, files='', done_when='', first=5):
    if to and to not in AGENTS:
        raise ValueError('no such AI: %s (%s)' % (to, ', '.join(AGENTS)))
    q = {'id': j['next'], 'text': text.strip(), 'agent': to or who(text)[0][0], 'state': 'open', 'first': int(first), 'files': files, 'done_when': done_when}
    if not q['text']:
        raise ValueError('say what the job is')
    j['next'] += 1
    j['jobs'].append(q)
    return q


def job(j, n):
    for q in j['jobs']:
        if q['id'] == int(n):
            return q
    raise ValueError('no job number %s' % n)


def now(j, q):
    """who does it today: the next AI when its own one is out of usage"""
    a, seen = q['agent'], set()
    while a in j.get('out', []) and a not in seen:
        seen.add(a)
        a = AGENTS[a]['after']
    return a if a not in j.get('out', []) else q['agent']


def jobs(j, agent=None):
    r = [q for q in j['jobs'] if q['state'] in ('open', 'working') and (agent is None or now(j, q) == agent)]
    return sorted(r, key=lambda q: (q['state'] != 'working', q['first'], q['id']))


def raw(p=TRIED):
    """the whole list file: another AI may keep its own keys in it, they stay"""
    if not os.path.isfile(p):
        return {}
    with open(p, encoding='utf-8') as f:
        return json.load(f)


def tries(words='', p=TRIED):
    """[try] of the shared list that fit the words (each word may stand anywhere in it)"""
    if not os.path.isfile(p):
        return []
    r = raw(p).get('tries', [])
    w = re.findall(r'[a-z0-9]+', words.lower())
    return [x for x in r if all(k in json.dumps(x).lower() for k in w)]


def note(blocker, way, result, proof='', agent='', p=TRIED):
    if result not in RESULTS:
        raise ValueError('result must be one of: ' + ', '.join(RESULTS))
    if not blocker.strip() or not way.strip():
        raise ValueError('say the blocker and what was tried')
    j = raw(p)
    r = j.setdefault('tries', [])
    r.append({'blocker': blocker.strip().lower(), 'way': way.strip(), 'result': result, 'proof': proof, 'agent': agent, 'time': time.strftime('%Y-%m-%d')})
    with open(p + '.tmp', 'w', encoding='utf-8') as f:
        json.dump(j, f, indent=1, ensure_ascii=False)
    os.replace(p + '.tmp', p)
    return r[-1]


def line(x):
    return '[%s] %s: %s%s' % (x['result'], x['blocker'], x['way'], ' (%s)' % x['proof'] if x['proof'] else '')


def message(j, q):
    a = now(j, q)
    if a == YOU:
        return 'This one is for you: ' + q['text']
    t = ['%s, this is job %d of the Blackwing project.' % (a, q['id']), '', 'Job: ' + q['text']]
    if a != q['agent']:
        t.append('(You take it because %s is out of usage.)' % q['agent'])
    if q['files']:
        t.append('Files to start with: ' + q['files'])
    if q['done_when']:
        t.append('It is done when: ' + q['done_when'])
    old = [x for x in tries() if x['blocker'] in q['text'].lower()]
    if old:
        t += ['', 'Already tried, do not repeat without new evidence:'] + ['- ' + line(x) for x in old[-10:]]
    return '\n'.join(t + ['', 'Project folder: C:\\BO7 Kronos\\blackwing_bo7_prototype', 'Rules:'] + ['- ' + r for r in RULES])


def board(j):
    t = ['# Who does what', '', 'Updated %s.%s' % (j.get('time', '-'), ' Out of usage: %s.' % ', '.join(j['out']) if j.get('out') else ''), '']
    for a, d in AGENTS.items():
        t += ['## %s (%s)' % (a, d['role']), '']
        t += ['%d. %s%s' % (q['id'], '**working now:** ' if q['state'] == 'working' else '', q['text']) for q in jobs(j, a)] or ['Nothing open.']
        t.append('')
    d = [q for q in j['jobs'] if q['state'] == 'done'][-8:]
    if d:
        t += ['## Done', ''] + ['%d. %s' % (q['id'], q['text']) for q in d] + ['']
    return '\n'.join(re.sub(r'^(\d+)\. ', r'- Job \1: ', x) for x in t)


def window(root=None):
    """the board as a window: every AI with its jobs, a button that copies the message for it"""
    import tkinter as tk
    from tkinter import messagebox, ttk
    w = tk.Toplevel(root) if root else tk.Tk()
    w.title('Who does what')
    w.geometry('1040x640')
    out = {a: tk.BooleanVar(w) for a in AGENTS if a != YOU}
    top, new = ttk.Frame(w), ttk.Frame(w)
    top.pack(fill='x', padx=10, pady=8)
    ttk.Label(top, text='Out of usage now:').pack(side='left')
    tree = ttk.Treeview(w, columns=('job', 'state'), height=16)
    for c, n, x in (('#0', 'AI', 260), ('job', 'Job', 660), ('state', 'State', 80)):
        tree.heading(c, text=n)
        tree.column(c, width=x, stretch=c == 'job')
    tree.pack(fill='both', expand=True, padx=10)
    say = tk.StringVar(w, 'Pick a job, then press "Copy message" and paste it to that AI.')
    buttons = ttk.Frame(w)

    def fill():
        j = load()
        tree.delete(*tree.get_children())
        for a, d in AGENTS.items():
            js = jobs(j, a)
            if a in out:
                out[a].set(a in j.get('out', []))
            n = tree.insert('', 'end', text='%s (%d)' % (a, len(js)), values=(d['role'], 'out' if a in j.get('out', []) else ''), open=True)
            for q in js:
                tree.insert(n, 'end', iid='job%d' % q['id'], text='   job %d' % q['id'], values=(q['text'], q['state']))

    def usage():
        j = load()
        j['out'] = sorted(a for a, v in out.items() if v.get())
        save(j)
        fill()

    def picked():
        s = tree.selection()
        if s and s[0].startswith('job'):
            return s[0][3:]
        say.set('Pick a job in the list first.')

    def copy():
        n = picked()
        if n:
            j = load()
            q = job(j, n)
            w.clipboard_clear()
            w.clipboard_append(message(j, q))
            say.set('Copied. Now paste it to %s.' % now(j, q) if now(j, q) != YOU else 'This job is for you.')

    def state(s):
        n = picked()
        if n:
            j = load()
            job(j, n)['state'] = s
            save(j)
            fill()
            say.set('Job %s: %s' % (n, s))

    def put():
        try:
            j = load()
            q = add(j, text.get(), None if to.get() == 'best fit' else to.get())
        except ValueError as e:
            messagebox.showinfo('Who does what', str(e), parent=w)
            return
        save(j)
        text.delete(0, 'end')
        fill()
        tree.selection_set('job%d' % q['id'])
        say.set('Job %d is for %s.' % (q['id'], q['agent']))

    for a, v in out.items():
        ttk.Checkbutton(top, text=a, variable=v, command=usage).pack(side='left', padx=6)
    new.pack(fill='x', padx=10, pady=8)
    ttk.Label(new, text='New job:').pack(side='left')
    text = ttk.Entry(new)
    text.pack(side='left', fill='x', expand=True, padx=6)
    to = ttk.Combobox(new, values=['best fit', *AGENTS], state='readonly', width=12)
    to.set('best fit')
    to.pack(side='left')
    ttk.Button(new, text='Add', command=put).pack(side='left', padx=6)
    buttons.pack(fill='x', padx=10)
    for n, f in (('Copy message', copy), ('Working on it', lambda: state('working')), ('Done', lambda: state('done')), ('Remove', lambda: state('stopped')), ('Reload', fill)):
        ttk.Button(buttons, text=n, command=f).pack(side='left', padx=(0, 6))
    ttk.Label(w, textvariable=say).pack(anchor='w', padx=10, pady=8)
    fill()
    return w


def main(a=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('do', nargs='?', default='board', choices=('board', 'who', 'add', 'say', 'start', 'done', 'stop', 'out', 'back', 'page', 'window', 'tried'))
    p.add_argument('what', nargs='?', default='')
    p.add_argument('--to')
    p.add_argument('--files', default='')
    p.add_argument('--done-when', default='')
    p.add_argument('--way', default='')
    p.add_argument('--result', default='', help=', '.join(RESULTS))
    p.add_argument('--proof', default='')
    p.add_argument('--agent', default='')
    p.add_argument('--first', type=int, default=5, help='1 = first, 9 = last')
    o = p.parse_args(a)
    j = load()
    try:
        if o.do == 'window':
            window().mainloop()
        elif o.do == 'tried':
            print(line(note(o.what, o.way, o.result, o.proof, o.agent)) if o.way else '\n'.join(map(line, tries(o.what))) or 'nothing yet')
        elif o.do == 'board':
            print(board(j))
        elif o.do == 'who':
            for n, s, w in [x for x in who(o.what) if x[1] or len(who(o.what)) == 1][:3]:
                print('%-12s %s%s' % (n, AGENTS[n]['role'], ' (because of: %s)' % ', '.join(w) if w else ' (nothing fits better)'))
        elif o.do == 'say':
            print(message(j, job(j, o.what)))
        elif o.do == 'page':
            with open(PAGE, 'w', encoding='utf-8') as f:
                f.write(board(j))
            print(PAGE)
        else:
            if o.do == 'add':
                q = add(j, o.what, o.to, o.files, o.done_when, o.first)
                print('job %d for %s' % (q['id'], q['agent']))
            elif o.do in ('out', 'back'):
                if o.what not in AGENTS or o.what == YOU:
                    raise ValueError('which AI? ' + ', '.join(x for x in AGENTS if x != YOU))
                j['out'] = sorted(set(j.get('out', [])) - {o.what} | ({o.what} if o.do == 'out' else set()))
            else:
                job(j, o.what)['state'] = {'start': 'working', 'done': 'done', 'stop': 'stopped'}[o.do]
            save(j)
    except ValueError as e:
        sys.exit(str(e))


if __name__ == '__main__':
    main()
