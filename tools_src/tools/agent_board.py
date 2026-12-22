r"""agent_board.py (12-04): WHO DOES WHAT. One list of open work, the AI that should do each job, and a ready message to paste to that AI.

  py -3.12 tools\agent_board.py                          the board: for each AI its next jobs
  py -3.12 tools\agent_board.py who "fix the zombie paths"   which AI fits, and why
  py -3.12 tools\agent_board.py add "text" [--to Codex]      put a job on the board (without --to it picks the AI itself)
  py -3.12 tools\agent_board.py say 12                   the message for that AI, ready to copy
  py -3.12 tools\agent_board.py start|done|stop 12       change a job
  py -3.12 tools\agent_board.py out|back Claude          that AI has no usage left / has it again: the next one takes its jobs
  py -3.12 tools\agent_board.py tried glass              what was tried for this already (with --way --result --proof: write a new try down)
  py -3.12 tools\agent_board.py window                  the same as a window (also in Studio Health)
  py -3.12 tools\agent_board.py page                     also writes WHO_DOES_WHAT.md for the phone (Drive), with the reports below
  py -3.12 tools\agent_board.py assign 12 [--to Kilo]     (re)assign a job now; the time is kept
  py -3.12 tools\agent_board.py ack 12 --by Kilo          that AI says it has the job (ack alone: jobs not acknowledged after --minutes 30)
  py -3.12 tools\agent_board.py depends 12 --on 3,5       job 12 waits on jobs 3 and 5;   deps: the waiting chains, who waits on whom
  py -3.12 tools\agent_board.py done 12 --evidence <file|sha256|file#sha256>   done; VERIFIED only with real evidence
  py -3.12 tools\agent_board.py owners                   files claimed by more than one agent (tool_upgrade_tracking.json + group_chat.md)
  py -3.12 tools\agent_board.py repeats                  group_chat entries that repeat an earlier one of the same agent with nothing new
  py -3.12 tools\agent_board.py blockers                 BLOCKER_LEDGER.md + blocker_elimination_tracker.json as one RED/YELLOW/GREEN table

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
    'Codex 10': {'role': 'native compiler, Fastfile construction and independent map registration', 'after': 'Codex',
                 'words': 'native compiler fastfile serialization registration zone manifest'},
    'Codex 11': {'role': 'map restoration for Giant, Kino, Nacht and Origins', 'after': 'Kilo',
                 'words': 'map restoration giant kino nacht origins collision textures lighting navigation'},
    'Codex 12': {'role': 'performance engineering, 60 FPS floor and 90-120 FPS target', 'after': 'Codex',
                 'words': 'performance fps geometry memory rendering scripts optimization benchmark'},
    'Codex 13': {'role': 'AI reliability, hooks, scheduling, recovery and authenticated availability', 'after': 'Antigravity',
                 'words': 'reliability hook loops scheduler scheduling recovery availability authenticated communications'},
    'Codex 14': {'role': 'integration, quality review, compatibility and verified playtest candidates', 'after': 'Codex',
                 'words': 'integration quality review compatibility staging candidate playtest verification'},
    'Muse': {'role': 'native compiler codecs, collision/nav authoring, orchestration loop, material preflight', 'after': 'Kilo',
             'words': 'codec codecs compiler table havok navmesh collision authoring orchestration cache publish station2 nexus'},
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


def load(p=None):
    p = p or DATA                                                       # read at call time, so a test can point it elsewhere
    if os.path.isfile(p):
        with open(p, encoding='utf-8') as f:
            return json.load(f)
    return {'schema': 'blackwing_agent_board/1', 'next': 1, 'out': [], 'jobs': []}


def save(j, p=None):
    p = p or DATA
    os.makedirs(os.path.dirname(p), exist_ok=True)
    j['time'] = time.strftime('%Y-%m-%d %H:%M')
    with open(p + '.tmp', 'w', encoding='utf-8') as f:
        json.dump(j, f, indent=1, ensure_ascii=False)
    os.replace(p + '.tmp', p)


def add(j, text, to=None, files='', done_when='', first=5, depends_on=''):
    if to and to not in AGENTS:
        raise ValueError('no such AI: %s (%s)' % (to, ', '.join(AGENTS)))
    q = {'id': j['next'], 'text': text.strip(), 'agent': to or who(text)[0][0], 'state': 'open', 'first': int(first), 'files': files, 'done_when': done_when,
         'assigned': time.strftime('%Y-%m-%dT%H:%M:%S')}
    if not q['text']:
        raise ValueError('say what the job is')
    want = sorted({int(d) for d in re.findall(r'\d+', str(depends_on))})
    for d in want:
        job(j, d)
    if want:
        q['depends_on'] = want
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
    return sorted(r, key=lambda q: (q['state'] != 'working', q['first'] or 5, q['id']))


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
    if q.get('depends_on'):
        t.append('Waits on job(s): ' + ', '.join(map(str, q['depends_on'])))
    t += ['', 'First say you have it: py -3.12 tools\\agent_board.py ack %d --by %s' % (q['id'], a),
          'When it is done: py -3.12 tools\\agent_board.py done %d --evidence <file or SHA-256>' % q['id']]
    return '\n'.join(t + ['', 'Project folder: C:\\BO7 Kronos\\blackwing_bo7_prototype', 'Rules:'] + ['- ' + r for r in RULES])


def board(j):
    t = ['# Who does what', '', 'Updated %s.%s' % (j.get('time', '-'), ' Out of usage: %s.' % ', '.join(j['out']) if j.get('out') else ''), '']
    for a, d in AGENTS.items():
        t += ['## %s (%s)' % (a, d['role']), '']
        t += ['%d. %s%s%s' % (q['id'], '**working now:** ' if q['state'] == 'working' else '', q['text'],
                              ' (not acknowledged)' if q.get('assigned') and not q.get('acked') else '') for q in jobs(j, a)] or ['Nothing open.']
        t.append('')
    d = [q for q in j['jobs'] if q['state'] == 'done'][-8:]
    if d:
        t += ['## Done', ''] + ['%d. %s (%s)' % (q['id'], q['text'], 'verified: %d evidence file(s)' % len(q['evidence']) if q.get('verified') else 'not verified') for q in d] + ['']
    return '\n'.join(re.sub(r'^(\d+)\. ', r'- Job \1: ', x) for x in t)



# ---------------------------------------------------------------------------------------------
# Coordination (12-06): acknowledgments, file ownership, dependencies, evidence, repeated
# reports and one blocker report. The other trackers are only READ here, never written.
ROOT = os.path.dirname(HERE)
CHAT = os.path.join(ROOT, 'group_chat.md')
TRACKING = os.path.join(ROOT, 'data', 'tool_upgrade_tracking.json')
LEDGER = os.path.join(ROOT, 'docs', 'BLOCKER_LEDGER.md')
BLOCKERS = os.path.join(ROOT, 'data', 'blocker_elimination_tracker.json')
NAMES = {'claude': 'Claude', 'codex': 'Codex', 'antigravity': 'Antigravity', 'anti': 'Antigravity', 'kilo': 'Kilo', 'cline': 'Cline', 'gauty': 'Gauty', 'kiro': 'Kiro', 'gemini': 'Gemini'}
NAME_RE = re.compile(r'\b(%s)\b' % '|'.join(sorted(NAMES, key=len, reverse=True)), re.I)
FILE_RE = re.compile(r'[A-Za-z0-9_\-./\\*]*[A-Za-z0-9_*]\.(?:pyw|py|json|md|gsc|csc|lua|ps1|bat|cmd|txt|ya?ml|toml|cfg|ini|spec)\b')
HASH_RE = re.compile(r'\b[0-9a-fA-F]{12,64}\b')
SHA_RE = re.compile(r'^[0-9a-fA-F]{64}$')
NEGATIVE = re.compile(r"\b(?:not|never|no|none|untouched|avoid|without|cannot|released|handed|missing|preserving|preserved)\b|n't\b", re.I)
LEAD_RE = re.compile(r'\s*(?:[-*]\s*)?\**(%s)\b' % '|'.join(sorted(NAMES, key=len, reverse=True)), re.I)
OWN_VERB = re.compile(r'\b(?:owns|ownership|retains|may own|may touch|may extend|edits only|edited only|changed|takes)\b', re.I)


def stamp():
    return time.strftime('%Y-%m-%dT%H:%M:%S')


def age_min(t, at=None):
    """minutes since a stamp; None when the stamp is missing or unreadable"""
    try:
        return ((at or time.time()) - time.mktime(time.strptime(t, '%Y-%m-%dT%H:%M:%S'))) / 60
    except (TypeError, ValueError):
        return None


def assign(j, n, to=None):
    """(re)assign a job: the time is written down and any old acknowledgment is cleared"""
    q = job(j, n)
    if to:
        if to not in AGENTS:
            raise ValueError('no such AI: %s (%s)' % (to, ', '.join(AGENTS)))
        q['agent'] = to
    q['assigned'] = stamp()
    for k in ('acked', 'acked_by'):
        q.pop(k, None)
    return q


def ack(j, n, by):
    q = job(j, n)
    if by not in AGENTS:
        raise ValueError('no such AI: %s (%s)' % (by, ', '.join(AGENTS)))
    if q['state'] not in ('open', 'working'):
        raise ValueError('job %s is %s, nothing to acknowledge' % (n, q['state']))
    q['acked'], q['acked_by'] = stamp(), by
    return q


def unacked(j, minutes=30, at=None):
    """-> (late, unknown): open jobs with no acknowledgment, assigned more than N minutes ago /
    with no assignment time on record (older jobs: their time is not invented)"""
    late, unknown = [], []
    for q in jobs(j):
        if q.get('acked'):
            continue
        m = age_min(q.get('assigned'), at)
        if m is None:
            unknown.append(q)
        elif m >= minutes:
            late.append((q, m))
    return late, unknown


def unacked_text(j, minutes=30, at=None):
    late, unknown = unacked(j, minutes, at)
    t = ['Not acknowledged after %d minutes: %d' % (minutes, len(late))]
    t += ['  job %-3d %-11s %5.0f min  %s' % (q['id'], now(j, q), m, q['text']) for q, m in late]
    t.append('Not acknowledged, assignment time not on record: %d' % len(unknown))
    t += ['  job %-3d %-11s %s' % (q['id'], now(j, q), q['text']) for q in unknown]
    return '\n'.join(t)


def depend(j, n, on):
    q = job(j, n)
    want = sorted({int(x) for x in re.findall(r'\d+', str(on))})
    for d in want:
        job(j, d)
        if d == q['id']:
            raise ValueError('a job can not wait on itself')
    q['depends_on'] = want
    if chain_cycle(j, q['id']):
        q['depends_on'] = []
        raise ValueError('that would make a circle of jobs waiting on each other')
    return q


def chain_cycle(j, n, seen=()):
    if n in seen:
        return True
    try:
        q = job(j, n)
    except ValueError:
        return False
    return any(chain_cycle(j, d, seen + (n,)) for d in q.get('depends_on', []))


def waiting(j):
    """-> [(job, [chain of jobs it waits on, nearest first])] for open jobs with an unfinished dependency"""
    def chain(q, seen):
        r = []
        for d in q.get('depends_on', []):
            try:
                x = job(j, d)
            except ValueError:
                r.append([{'id': d, 'text': '(missing job)', 'agent': '?', 'state': 'missing'}])
                continue
            if x['state'] == 'done' or d in seen:
                continue
            r += [[x] + c for c in (chain(x, seen | {d}) or [[]])]
        return r
    return [(q, c) for q in jobs(j) for c in chain(q, {q['id']})]


def deps_text(j):
    w = waiting(j)
    if not w:
        return 'No job waits on an unfinished job.'
    t = ['Blocked chains (%d):' % len(w)]
    for q, c in w:
        t.append('  ' + ' -> '.join('job %d %s (%s)' % (x['id'], now(j, x) if x.get('state') != 'missing' else '?', x['state']) for x in [q] + c))
    pairs = {}
    for q, c in w:
        a, b = now(j, q), (now(j, c[0]) if c[0].get('state') != 'missing' else '?')
        if a != b:
            pairs.setdefault((a, b), set()).add(q['id'])
    if pairs:
        t.append('Who waits on whom:')
        t += ['  %s waits on %s (jobs %s)' % (a, b, ', '.join(map(str, sorted(v)))) for (a, b), v in sorted(pairs.items())]
    return '\n'.join(t)


def sha256(p):
    import hashlib
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def resolve(p, root=ROOT):
    p = p.strip().strip('"')
    for c in (p, os.path.join(root, p), os.path.join(root, 'tools', p)):
        if os.path.isfile(c):
            return os.path.abspath(c)


def find_sha(h, q, root=ROOT, limit=200 << 20):
    """a real file with this SHA-256: the job's own files first, then data/evidence"""
    h = h.lower()
    cand = [resolve(x, root) for x in FILE_RE.findall(q.get('files', ''))]
    for x in [c for c in cand if c] + [os.path.join(d, f) for d, _, fs in os.walk(os.path.join(root, 'data', 'evidence')) for f in fs]:
        try:
            if os.path.getsize(x) <= limit and sha256(x) == h:
                return os.path.abspath(x)
        except OSError:
            pass


def evidence(ev, q, root=ROOT):
    """one piece of evidence -> {path, sha256}. 'path', 'sha256' or 'path#sha256'. Raises when nothing real backs it"""
    path, _, h = ev.strip().partition('#')
    if SHA_RE.match(path) and not h:
        f = find_sha(path, q, root)
        if not f:
            raise ValueError('no file found with SHA-256 %s (looked in the job files and data/evidence)' % path)
        return {'path': f, 'sha256': path.lower()}
    f = resolve(path, root)
    if not f:
        raise ValueError('evidence file does not exist: %s' % path)
    s = sha256(f)
    if h and s != h.lower():
        raise ValueError('SHA-256 of %s is %s, not %s' % (f, s, h))
    return {'path': f, 'sha256': s}


def finish(j, n, proofs=(), root=ROOT):
    """mark a job done. With evidence that really exists it is also VERIFIED; any bad evidence = nothing changes"""
    q = job(j, n)
    got = [evidence(e, q, root) for e in proofs if e.strip()]
    q['state'], q['done_at'] = 'done', stamp()
    if got:
        q['evidence'] = q.get('evidence', []) + got
    q['verified'] = bool(q.get('evidence'))
    return q


def text_lines(p):
    """lines of a shared text file; several agents wrote these, some lines are UTF-8 and some cp1252"""
    with open(p, 'rb') as f:
        raw_ = f.read()
    r = []
    for b in raw_.splitlines():
        try:
            r.append(b.decode('utf-8-sig' if not r else 'utf-8'))
        except UnicodeDecodeError:
            r.append(b.decode('cp1252', 'replace'))
    return r


def chat_entries(p=CHAT):
    """group_chat.md -> [{agent, head, line, body}] one per '## ' heading"""
    if not os.path.isfile(p):
        return []
    lines = text_lines(p)
    r = []
    for i, x in enumerate(lines, 1):
        if x.startswith('## '):
            m = NAME_RE.search(x)
            r.append({'agent': NAMES[m.group(1).lower()] if m else 'unknown', 'head': x[3:].strip(), 'line': i, 'body': []})
        elif r:
            r[-1]['body'].append((i, x))
    return r


def claims_in(text, author, verb=True):
    """ownership sentences -> [(agent, file)]. Only sentences with an ownership verb count (verb=False: a bullet
    under an 'X owns:' line); sentences that say 'not', 'untouched', 'released' etc. are skipped.
    The owner is the last agent named before the verb, else a '- Name:' at the start of the line, else the author"""
    m = LEAD_RE.match(text)
    author = NAMES[m.group(1).lower()] if m else author
    r = []
    for s in re.split(r'(?<=[.;])\s+', text):
        if NEGATIVE.search(s):
            continue
        v = OWN_VERB.search(s)
        if verb and not v:
            continue
        names = NAME_RE.findall(s[:v.start()]) if v else []
        who_ = NAMES[names[-1].lower()] if names else author
        for f in FILE_RE.findall(s[v.start():] if v else s):
            r.append((who_, f))
    return r


def file_key(f):
    return re.sub(r'.*[/\\]', '', f).lower()


def ownership(chat=CHAT, tracking=TRACKING):
    """-> {file key: [(agent, raw name, source, text)]} from the tracker and group_chat OWNERSHIP/owns lines"""
    m = {}

    def put(a, f, src, txt):
        m.setdefault(file_key(f), []).append((a, f, src, txt.strip()[:220]))
    if os.path.isfile(tracking):
        with open(tracking, encoding='utf-8-sig') as fh:
            tools = json.load(fh).get('tools', {})
        for k, t in tools.items():
            a = NAME_RE.search(str(t.get('responsible_agent', '')))
            a = NAMES[a.group(1).lower()] if a else 'unknown'
            if isinstance(t.get('file_ownership'), str):
                for w, f in claims_in(t['file_ownership'], a):
                    put(w, f, 'tool_upgrade_tracking.json:tools.%s.file_ownership' % k, t['file_ownership'])
            if isinstance(t.get('file_sha256'), dict):
                for f in t['file_sha256']:
                    if FILE_RE.fullmatch(f):
                        put(a, f, 'tool_upgrade_tracking.json:tools.%s.file_sha256' % k, '%s responsible_agent %s' % (f, t.get('responsible_agent')))
    for e in chat_entries(chat):
        carry = None
        for i, x in e['body']:
            if carry and re.match(r'\s*[-*] ', x):
                for w, f in claims_in(x, carry, verb=False):
                    put(w, f, 'group_chat.md:%d' % i, x)
                continue
            carry = None
            if re.search(r'\bowns\b|\bownership\b', x, re.I):
                for w, f in claims_in(x, e['agent']):
                    put(w, f, 'group_chat.md:%d' % i, x)
                if x.rstrip().endswith(':'):
                    v = OWN_VERB.search(x)
                    n = NAME_RE.findall(x[:v.start()]) if v else []
                    carry = NAMES[n[-1].lower()] if n else e['agent']
    return m


def overlaps(m):
    """files with more than one named owner. A claim on a pattern (bo3_own_map*.py) also counts for every file it matches"""
    import fnmatch
    m = {k: list(v) for k, v in m.items()}
    for g in [k for k in m if '*' in k and not k.startswith('*')]:              # '*.gsc' of some other folder says nothing about these
        for k in m:
            if '*' not in k and fnmatch.fnmatch(k, g):
                m[k] += m[g]
    return {k: v for k, v in sorted(m.items()) if len({a for a, *_ in v} - {'unknown'}) > 1}


def owners_text(chat=CHAT, tracking=TRACKING):
    m = ownership(chat, tracking)
    o = overlaps(m)
    t = ['%d files have an owner on record; %d are claimed by more than one agent.' % (len(m), len(o))]
    for k, v in o.items():
        t.append('%s  <- %s' % (k, ', '.join(sorted({a for a, *_ in v}))))
        t += ['    %-11s %s: %s' % (a, src, txt) for a, f, src, txt in v]
    return '\n'.join(t)


def norm(text):
    text = re.sub(r'\d{4}-\d{2}-\d{2}|\d{8}_\d{4,6}|\b\d{1,2}:\d{2}(?::\d{2})?\b', ' ', text.lower())
    return re.sub(r'\s+', ' ', text).strip()


def repeats(chat=CHAT, limit=0.8):
    """-> [(agent, later, earlier, ratio)]: an entry more than 80 % like an earlier one of the same agent that adds no file and no hash"""
    import difflib
    seen, r = {}, []
    for e in chat_entries(chat):
        body = '\n'.join(x for _, x in e['body'])
        cur = {'e': e, 'n': norm(body), 'f': {file_key(x) for x in FILE_RE.findall(body)}, 'h': {x.lower()[:12] for x in HASH_RE.findall(body)}}
        if len(cur['n']) < 40:
            continue
        best = None
        for old in seen.get(e['agent'], []):
            if not (cur['f'] <= old['f'] and cur['h'] <= old['h']):
                continue
            s = difflib.SequenceMatcher(None, old['n'], cur['n'], autojunk=False)
            if s.real_quick_ratio() > limit and s.quick_ratio() > limit:
                x = s.ratio()
                if x > limit and (best is None or x > best[1]):
                    best = (old['e'], x)
        if best:
            r.append((e['agent'], e, best[0], best[1]))
        seen.setdefault(e['agent'], []).append(cur)
    return r


def repeats_text(chat=CHAT):
    r = repeats(chat)
    t = ['%d repeated progress reports (>80%% like an earlier entry by the same agent, no new files or hashes).' % len(r)]
    for a, e, o, x in r:
        t.append('  %-11s %3.0f%%  group_chat.md:%d "%s"\n%18s repeats group_chat.md:%d "%s"' % (a, x * 100, e['line'], e['head'][:90], '', o['line'], o['head'][:90]))
    return '\n'.join(t)


TOPICS = (('animation', r'animat|skeleton|character|\brig'), ('materials', r'material|texture'), ('navigation', r'navigat|\bnav\b|pathing'),
          ('collision', r'collision'), ('registration', r'registration'), ('geometry', r'geometry'), ('models', r'\bmodels?\b|3d model'),
          ('custom_ff', r'custom ff|stock mod zones'), ('scripts', r'script'), ('lighting', r'light'), ('readers', r'reader'), ('multiplayer', r'multiplayer|\blan\b|online'))


def topic(name):
    for k, p in TOPICS:
        if re.search(p, name, re.I):
            return k
    return re.sub(r'\W+', '_', name.lower()).strip('_')


def colour_of(status):
    """the colour the source itself states; a free-text status is read, never raised"""
    m = re.search(r'\b(RED|YELLOW|GREEN)\b', status)
    if m:
        return m.group(1), 'explicit'
    s = status.lower()
    if re.search(r'research_needed|block|missing|not_started|fail|^none', s):
        return 'RED', 'derived'
    if re.fullmatch(r'\s*(completed?|done|verified|green)\s*', s):
        return 'GREEN', 'derived'
    return 'YELLOW', 'derived'


def blocker_rows(ledger=LEDGER, tracker=BLOCKERS):
    """-> [{topic, name, colour, basis, status, source}] straight from both files"""
    rows = []
    if os.path.isfile(ledger):
        lines = text_lines(ledger)
        sec = None
        for i, x in enumerate(lines, 1):
            if x.startswith('## '):
                sec = {'name': x[3:].strip(), 'line': i, 'fields': {}}
                if re.match(r'##\s+(Blocker \d|External Candidate)', x):
                    rows.append(sec)
                continue
            m = re.match(r'\|\s*\*\*(.+?)\*\*\s*\|\s*(.*?)\s*\|\s*$', x)
            if sec is not None and m:
                sec['fields'][m.group(1).lower()] = (i, m.group(2))
            for c, items in re.findall(r'\b(RED|YELLOW|GREEN) for ([^.;]+?)(?=,? and (?:RED|YELLOW|GREEN)\b|[.;]|$)', x):
                for it in re.split(r',\s*(?:and\s+)?|\s+and\s+', items):
                    if it.strip():
                        rows.append({'name': it.strip(), 'colour': c, 'basis': 'explicit', 'status': '%s for %s' % (c, it.strip()), 'source': 'BLOCKER_LEDGER.md:%d' % i})
        out = []
        for s in rows:
            if 'source' in s:
                out.append(s)
                continue
            f = s['fields']
            st = f.get('status', (0, ''))[1]
            ev = f.get('runtime evidence', (0, ''))[1]
            explicit = re.search(r'\b(RED|YELLOW|GREEN)\b', st)
            if explicit:
                c, b = explicit.group(1), 'explicit'
            elif st:
                c, b = colour_of(st)
            elif ev:
                c, b = ('RED', 'derived') if re.match(r'\s*none\b', ev, re.I) else ('YELLOW', 'derived')
            else:
                continue
            out.append({'name': re.sub(r'^Blocker \d+\s*\W+\s*', '', s['name']), 'colour': c, 'basis': b,
                        'status': (st or 'runtime evidence: ' + ev)[:90], 'source': 'BLOCKER_LEDGER.md:%d' % s['line']})
        rows = out
    if os.path.isfile(tracker):
        with open(tracker, encoding='utf-8-sig') as f:
            for x in json.load(f).get('blockers', []):
                c, b = colour_of(str(x.get('status', '')))
                rows.append({'name': x.get('name', '?'), 'colour': c, 'basis': b, 'status': str(x.get('status', ''))[:90],
                             'source': 'blocker_elimination_tracker.json:blockers[id=%s]' % x.get('id')})
    for r in rows:
        r['topic'] = topic(r['name'])
    return sorted(rows, key=lambda r: (('RED', 'YELLOW', 'GREEN').index(r['colour']), r['topic'], r['source']))


def conflicts(rows):
    t = {}
    for r in rows:
        t.setdefault(r['topic'], []).append(r)
    return {k: v for k, v in sorted(t.items()) if len({r['colour'] for r in v}) > 1}


def blockers_text(ledger=LEDGER, tracker=BLOCKERS):
    rows = blocker_rows(ledger, tracker)
    t = ['| Colour | Topic | Blocker | Basis | Status as written | Source |', '|---|---|---|---|---|---|']
    t += ['| %s | %s | %s | %s | %s | %s |' % (r['colour'], r['topic'], r['name'], r['basis'], r['status'].replace('|', '/'), r['source']) for r in rows]
    c = conflicts(rows)
    t += ['', 'Conflicts (the sources disagree; nothing here was changed): %d' % len(c)]
    for k, v in c.items():
        kind = 'explicit vs explicit' if all(r['basis'] == 'explicit' for r in v) else 'involves a derived colour'
        t.append('- %s (%s): ' % (k, kind) + '; '.join('%s in %s' % (r['colour'], r['source']) for r in v))
    t.append('Colours marked "derived" are read from the free-text status (RED for research_needed/blocked/no runtime evidence, GREEN only for done/completed/verified, otherwise YELLOW). No status was upgraded.')
    return '\n'.join(t)


def page(j):
    """the phone page: the board plus who waits, owners, repeats and blockers"""
    t = [board(j), '## Not acknowledged', '', '```', unacked_text(j), '```', '', '## Waiting on other jobs', '', '```', deps_text(j), '```', '']
    for n, f in (('File owners: overlaps', lambda: owners_text(CHAT, TRACKING)), ('Repeated progress reports', lambda: repeats_text(CHAT))):
        try:
            x = f()
        except (OSError, ValueError) as e:
            x = 'could not read: %s' % e
        t += ['## ' + n, '', '```', x, '```', '']
    try:
        x = blockers_text(LEDGER, BLOCKERS)
    except (OSError, ValueError) as e:
        x = 'could not read: %s' % e
    return '\n'.join(t + ['## Blockers (from BLOCKER_LEDGER.md + blocker_elimination_tracker.json)', '', x, ''])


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

    def acknowledge():
        n = picked()
        if n:
            j = load()
            try:
                q = ack(j, n, now(j, job(j, n)))
            except ValueError as e:
                say.set(str(e))
                return
            save(j)
            fill()
            say.set('Job %s acknowledged by %s at %s.' % (n, q['acked_by'], q['acked']))

    def finished():
        """done; pick evidence files to make it VERIFIED (cancel = done, not verified)"""
        from tkinter import filedialog
        n = picked()
        if n:
            got = filedialog.askopenfilenames(parent=w, title='Evidence for job %s (cancel = done without evidence)' % n, initialdir=ROOT)
            j = load()
            try:
                q = finish(j, n, list(got))
            except ValueError as e:
                messagebox.showinfo('Who does what', str(e), parent=w)
                return
            save(j)
            fill()
            say.set('Job %s done, %s.' % (n, 'VERIFIED with %d evidence file(s)' % len(q['evidence']) if q['verified'] else 'not verified'))

    def reports():
        r = tk.Toplevel(w)
        r.title('Coordination reports')
        r.geometry('1100x700')
        tabs = ttk.Notebook(r)
        tabs.pack(fill='both', expand=True)
        j = load()
        for n, f in (('Not acknowledged', lambda: unacked_text(j)), ('Waiting', lambda: deps_text(j)), ('File owners', owners_text),
                     ('Repeats', repeats_text), ('Blockers', blockers_text)):
            box = tk.Text(tabs, wrap='none', font=('Consolas', 9))
            try:
                box.insert('1.0', f())
            except (OSError, ValueError) as e:
                box.insert('1.0', 'could not read: %s' % e)
            box.configure(state='disabled')
            tabs.add(box, text=n)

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
    for n, f in (('Copy message', copy), ('Acknowledged', acknowledge), ('Working on it', lambda: state('working')), ('Done (+evidence)', finished),
                 ('Remove', lambda: state('stopped')), ('Reports', reports), ('Reload', fill)):
        ttk.Button(buttons, text=n, command=f).pack(side='left', padx=(0, 6))
    ttk.Label(w, textvariable=say).pack(anchor='w', padx=10, pady=8)
    fill()
    return w


def main(a=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('do', nargs='?', default='board', choices=('board', 'who', 'add', 'say', 'start', 'done', 'stop', 'out', 'back', 'page', 'window', 'tried',
                                                               'assign', 'ack', 'depends', 'deps', 'owners', 'repeats', 'blockers'))
    p.add_argument('what', nargs='?', default='')
    p.add_argument('--to')
    p.add_argument('--files', default='')
    p.add_argument('--done-when', default='')
    p.add_argument('--way', default='')
    p.add_argument('--result', default='', help=', '.join(RESULTS))
    p.add_argument('--proof', default='')
    p.add_argument('--agent', default='')
    p.add_argument('--first', type=int, default=5, help='1 = first, 9 = last')
    p.add_argument('--by', default='', help='ack: the AI that has the job now')
    p.add_argument('--minutes', type=int, default=30, help='ack without a job: list jobs not acknowledged after this long')
    p.add_argument('--on', '--depends-on', dest='on', default='', help='job numbers this job waits on, e.g. 3,5')
    p.add_argument('--evidence', action='append', default=[], help='done: a file, a SHA-256 or file#sha256 (repeatable); real evidence = verified')
    p.add_argument('--data', default='', help='another board file (a copy for a dry run); default data/agent_board.json')
    o = p.parse_args(a)
    global DATA
    if o.data:
        DATA = os.path.abspath(o.data)
    try:
        sys.stdout.reconfigure(errors='replace')                        # chat text has characters a cp1252 console can not show
    except (AttributeError, ValueError):
        pass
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
                f.write(page(j))
            print(PAGE)
        elif o.do == 'deps':
            print(deps_text(j))
        elif o.do == 'owners':
            print(owners_text())
        elif o.do == 'repeats':
            print(repeats_text())
        elif o.do == 'blockers':
            print(blockers_text())
        elif o.do == 'ack' and not o.what:
            print(unacked_text(j, o.minutes))
        else:
            if o.do == 'add':
                q = add(j, o.what, o.to, o.files, o.done_when, o.first, o.on)
                print('job %d for %s' % (q['id'], q['agent']))
            elif o.do == 'assign':
                q = assign(j, o.what, o.to)
                print('job %d assigned to %s at %s' % (q['id'], q['agent'], q['assigned']))
            elif o.do == 'ack':
                if not o.by:
                    raise ValueError('say who: --by <AI>')
                q = ack(j, o.what, o.by)
                print('job %d acknowledged by %s at %s' % (q['id'], q['acked_by'], q['acked']))
            elif o.do == 'depends':
                q = depend(j, o.what, o.on)
                print('job %d waits on %s' % (q['id'], ', '.join(map(str, q['depends_on'])) or 'nothing'))
            elif o.do == 'done':
                q = finish(j, o.what, o.evidence)
                print('job %d done, %s' % (q['id'], 'VERIFIED: ' + ', '.join('%s (sha256 %s)' % (e['path'], e['sha256']) for e in q['evidence']) if q['verified'] else 'NOT verified (no evidence given)'))
            elif o.do in ('out', 'back'):
                if o.what not in AGENTS or o.what == YOU:
                    raise ValueError('which AI? ' + ', '.join(x for x in AGENTS if x != YOU))
                j['out'] = sorted(set(j.get('out', [])) - {o.what} | ({o.what} if o.do == 'out' else set()))
            else:
                job(j, o.what)['state'] = {'start': 'working', 'stop': 'stopped'}[o.do]
            save(j)
    except ValueError as e:
        sys.exit(str(e))


if __name__ == '__main__':
    main()
