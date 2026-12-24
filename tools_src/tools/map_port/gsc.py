"""The own-maps script: read it, put one more map in, take it out again, check and compile it.

The installed script holds about 100 engine functions that exist nowhere else. So this module never generates the script
again: it adds one map to the text that is installed and leaves every other line as it is."""
import json
import os
import re
import subprocess
import sys

from .env import NOWIN, Stop, read, sha

NAME = re.compile(r'^zm_[a-z0-9_]{1,40}$')
DEF = re.compile(r'(?m)^(?:function +|autoexec +|private +)*([A-Za-z_]\w*)\(([^)\n]*)\)[ \t]*(?://[^\n]*)?\r?\n\{')
CALL = re.compile(r'(?<![\w.:#@])([A-Za-z_]\w*)\(')
WORDS = {'if', 'for', 'foreach', 'while', 'switch', 'return', 'wait', 'thread', 'function', 'waittill', 'notify', 'endon'}
CELL = 8192                                   # a collision tile of BO7: 32 x 32 tiles of 8192 units, the middle at 16,16
FRAG = 'sat_frag_grenade_zm'
STEPS = ('set', 'load', 'looks', 'build')


def mask(t):
    """the same length, but strings and comments are blank: positions stay right"""
    out, i, n = list(t), 0, len(t)
    while i < n:
        two = t[i:i + 2]
        if two == '//':
            j = t.find('\n', i)
            j = n if j < 0 else j
        elif two == '/*':
            j = t.find('*/', i + 2)
            j = n if j < 0 else j + 2
        elif t[i] == '"':
            j = i + 1
            while j < n and t[j] != '"' and t[j] != '\n':
                j += 2 if t[j] == '\\' else 1
            j = min(j + 1, n)
            i += 1                            # the quotes stay, so "empty argument" and "text argument" can be told apart
            for k in range(i, j - 1):
                if t[k] != '\n':
                    out[k] = '_'
            i = j
            continue
        else:
            i += 1
            continue
        for k in range(i, j):
            if out[k] != '\n':
                out[k] = ' '
        i = j
    return ''.join(out)


def functions(t, m=None):
    """{name: dict(start, end, params, line)}; a name that is there twice raises"""
    m = m if m is not None else mask(t)
    out = {}
    for d in DEF.finditer(m):
        a = m.index('{', d.end() - 1)
        depth, k = 0, a
        for b in re.finditer(r'[{}]', m[a:]):
            depth += 1 if b.group() == '{' else -1
            if not depth:
                k = a + b.end()
                break
        else:
            raise Stop('The script has a function without an end: %s' % d.group(1))
        if d.group(1) in out:
            raise Stop('The script has the function %s twice.' % d.group(1))
        out[d.group(1)] = {'start': d.start(), 'end': k, 'body': a, 'line': m.count('\n', 0, d.start()) + 1,
                           'params': [p.strip() for p in d.group(2).split(',') if p.strip()]}
    return out


def calls(m, a=0, b=None):
    """[(name, number of arguments, position)] in masked text"""
    out, b = [], len(m) if b is None else b
    for c in CALL.finditer(m, a, b):
        if c.group(1) in WORDS:
            continue
        depth, commas, some, k = 1, 0, False, c.end()
        while k < b and depth:
            ch = m[k]
            if ch in '([{':
                depth += 1
            elif ch in ')]}':
                depth -= 1
            elif ch == ',' and depth == 1:
                commas += 1
            if depth and not ch.isspace():
                some = True
            k += 1
        out.append((c.group(1), commas + 1 if some else 0, c.start()))
    return out


def body(t, name, fs=None):
    f = (fs or functions(t)).get(name)
    if not f:
        raise Stop('The installed own-maps script has no function %s. It is not the script this tool knows.' % name)
    return t[f['body'] + 1:f['end'] - 1]


def maps_in(t):
    """{map: its number} of the maps the script holds"""
    fs = functions(t)
    listed = re.findall(r'n == "([^"]+)"', body(t, 'bw_m_is', fs))
    out = dict((m, int(i)) for m, i in re.findall(r'level\.bw_own == "([^"]+)"\)[ \t]*(?://[^\n]*)?\s*\{\s*bw_m(\d+)_set\(\);', body(t, 'bw_m_set', fs)))
    if sorted(listed) != sorted(out):
        raise Stop('The installed script lists the maps %s but sets up %s.' % (sorted(listed), sorted(out)))
    return out


# ---- one map as text -------------------------------------------------------------------------------------------------
def tcut(cells):
    """the box round BO7's collision tiles that are replaced, as the engine wants it: 'x0 y0 x1 y1'. The engine uses it for one thing: a
    zombie of ours far under the lowest floor inside the box comes again. So a map that lies on its tiles in an L may name the whole box
    (12-22, mp_alien_town: 497, 498, 529). Tiles that do not touch are not one map: stop"""
    cells = sorted(set(int(c) for c in cells))
    if not cells:
        raise Stop('The collision package names no tile.')
    xs, ys = [c % 32 for c in cells], [c // 32 for c in cells]
    seen, todo = set(), [cells[0]]
    while todo:
        c = todo.pop()
        if c in seen or c not in cells:
            continue
        seen.add(c)
        todo += [c - 32, c + 32] + ([c - 1] if c % 32 else []) + ([c + 1] if c % 32 < 31 else [])
    if len(seen) != len(cells):
        raise Stop('The collision tiles %s do not touch each other; one map must lie in one piece.' % cells)
    return '%d %d %d %d' % ((min(xs) - 16) * CELL, (min(ys) - 16) * CELL, (max(xs) - 15) * CELL, (max(ys) - 15) * CELL)


def _num(v):
    v = int(v) if float(v) == int(v) else v
    return 'level.bw_kia_z' if v == 0 else 'level.bw_kia_z - %s' % -v if v < 0 else '%s' % v


def lift_starts(recipe, up=14):
    """The converter puts the extra start spots exactly on the floor; the maps that work have them 14 above it. It also writes every
    spot at the height of the first one: spots that BO3 has on another floor or far away (a placeholder) are left out."""
    s = dict(recipe.get('bw_script') or {})
    raw, a = [q for q in recipe.get('starts') or [] if len(q) >= 3][:8], recipe.get('start')
    if s.get('starts') and a and len(raw) == len(s['starts']):
        s['starts'] = [q for q, b in zip(s['starts'], raw) if abs(b[2] - a[2]) <= 100 and abs(b[0] - a[0]) + abs(b[1] - a[1]) <= 1500]
    if s.get('starts') and recipe.get('floor_box') is not None and recipe.get('start_floor') is not None:
        base = round(recipe['start_floor'] - round(float(recipe['start_floor'])), 1)
        s['starts'] = [[x, y, round(z + up, 1) if abs(z - base) < 1 else z] for x, y, z in s['starts']]
    return s


def map_text(name, i, data, recipe, collision=None, cells=None, arity=6, tools=None):
    """the generated data of one map (written as map 0) as map i, with the recipe's repairs and its collision tiles"""
    if tools and tools not in sys.path:
        sys.path.insert(0, tools)
    import own_map_fields as F
    own = sorted(set(re.findall(r'\bbw_m(\d+)_(?=\w+\()', mask(data))))
    if len(own) != 1:
        raise Stop('The script data of %s belongs to %d maps, it must be exactly one.' % (name, len(own)))
    t = re.sub(r'\bbw_m%s_(?=\w+\()' % own[0], 'bw_m%d_' % i, data).replace('\r\n', '\n').strip('\n') + '\n'
    s = lift_starts(recipe)
    if s:
        already = 'level.bw_m_starts = [];' in t
        if already:
            s = {}
        elif s.get('wallfrag_rows'):
            s['wallfrag_arity'] = arity
        try:
            t = F.apply(t, i, s)
        except F.FieldError as e:
            raise Stop('A repair for %s does not fit its script data: %s' % (name, e))
    if 'level.bw_zmv' not in t:                                                # zombies walk at their set speed. The engine does that only on Kino by
        k = t.index('\n}', t.index('bw_m%d_set()' % i))                         # itself; all others ran about 400 units a second from round 1 (12-22)
        t = t[:k] + '\n    level.bw_zmv = 1;' + ''.join('\n    level.bw_zmv_%s = int("0");' % q for q in 'tnsm') + t[k:]
    if collision:
        k = t.index('\n}', t.index('bw_m%d_set()' % i))
        t = t[:k] + '\n    level.bw_m_tiles = "%s";\n    level.bw_m_tcut = strtok("%s", " ");' % (collision, tcut(cells)) + t[k:]
    return t


def _title(name):
    """the name a player reads in the script's own messages"""
    from . import convert                      # convert itself needs this file
    return re.sub(r'[^\w .\'-]', '', convert.TITLES.get(name, '')) or name[3:]


def _rows(name, i):
    """what is added to the engine's own functions for this map: {function: text}"""
    out = {}
    for s in STEPS:
        out['bw_m_' + s] = '    if (level.bw_own == "%s")\n    {\n        bw_m%d_%s();\n    }\n' % (name, i, s)
    short = name[3:]
    out['bw_sc_probe'] = ('    if (level.bw_own == "%s")\n    {\n        level.bw_sc_t = "%s";\n        level.bw_sc_p = "bw_own_%s";\n    }\n'
                          % (name, _title(name), short))
    return out


IS = ' || n == "%s"'
RUN = ' && level.bw_own != "%s"'
BEGIN, END = '// ONE-CLICK BEGIN %s', '// ONE-CLICK END %s'


def insert(t, name, map_i_text):
    """-> the script with this map added. Every other line stays byte for byte."""
    if not NAME.match(name):
        raise Stop('%r is no map name' % name)
    if '\r\n' in t:
        raise Stop('The installed script has Windows line ends; the known one has not. Please check which file this is.')
    have = maps_in(t)
    if name in have:
        raise Stop('%s is already in the script.' % name)
    i = int(re.search(r'\bbw_m(\d+)_set\(\)', map_i_text).group(1))
    if i in have.values():
        raise Stop('The number %d is taken.' % i)
    edits, fs = [], functions(t)

    def at_end(fn, text, before=None):
        f = fs[fn]
        k = f['end'] - 1
        if before:
            k = t.index(before, f['body'], f['end'])
        edits.append((k, text))
    for fn, text in _rows(name, i).items():
        if fn not in fs:
            raise Stop('The installed own-maps script has no function %s.' % fn)
        at_end(fn, text, '    level.bw_sc_l = [];' if fn == 'bw_sc_probe' else None)
    k = t.index(';', t.index('return', fs['bw_m_is']['body']))
    edits.append((k, IS % name))
    m = re.search(r'level\.bw_own != "zm_theater"(?: && level\.bw_own != "[^"]+")*', t[fs['bw_sc_run']['body']:fs['bw_sc_run']['end']])
    if not m:
        raise Stop('The installed self-check of the script is not the known one.')
    edits.append((fs['bw_sc_run']['body'] + m.end(), RUN % name))
    for k, text in sorted(edits, reverse=True):
        t = t[:k] + text + t[k:]
    if not t.endswith('\n'):
        t += '\n'
    return t + '\n%s\n%s%s\n' % (BEGIN % name, map_i_text, END % name)


def placed_by_us(t):
    return re.findall(r'(?m)^// ONE-CLICK BEGIN (\w+)$', t)


def remove(t, name):
    """the exact opposite of insert; only for maps this tool put in"""
    b, e = '\n%s\n' % (BEGIN % name), '%s\n' % (END % name)
    if t.count(b) != 1 or t.count(e) != 1:
        raise Stop('%s was not put into the script by this tool, so this tool does not take it out.' % name)
    i = maps_in(t)[name]
    a = t.index(b)
    t = t[:a] + t[t.index(e, a) + len(e):]
    for text in list(_rows(name, i).values()) + [IS % name, RUN % name]:
        shown = '        level.bw_sc_t = "%s";\n' % _title(name)
        if shown in text and t.count(text) != 1:                               # put in with another title (before 12-22: the inner name)
            a, b = (re.escape(q) for q in text.split(shown))
            text = next(iter(re.findall(a + r'        level[.]bw_sc_t = "[^"\n]*";\n' + b, t)), text)
        if t.count(text) != 1:
            raise Stop('The part of %s in the script was changed by hand. Nothing was taken out.' % name)
        t = t.replace(text, '')
    return t


ZERO = re.compile(r'(?<![\w.])-?0(?:\.0+)?(?![\w.])')


def no_zero(t, var='level.bw_kia_z'):
    """Kronos turns a written 0 into "undefined" (measured in the game 11-28): put the variable there. Only in code, never in
    texts, comments or # lines. -> (text, [(line, before, after)])"""
    m, out, at = mask(t), [], 0
    for z in ZERO.finditer(m):
        line = m.rfind('\n', 0, z.start()) + 1
        if m[line:z.start()].lstrip().startswith('#'):
            continue
        out += [t[at:z.start()], var]
        at = z.end()
    new = ''.join(out) + t[at:]
    a, b = t.split('\n'), new.split('\n')
    return new, [(k + 1, x.strip(), y.strip()) for k, (x, y) in enumerate(zip(a, b)) if x != y]


# ---- checks ----------------------------------------------------------------------------------------------------------
def lint(t, engine=None):
    """problems a compiler does not tell: missing functions, wrong number of arguments, too long texts. engine = the script before
    the change: names it uses without defining them are BO7's own and known to work."""
    m = mask(t)
    fs = functions(t, m)
    known = set()
    if engine is not None:
        em = mask(engine)
        ef = functions(engine, em)
        known = {n for n, _a, _p in calls(em) if n not in ef}
    bad = []
    for n, a, p in calls(m):
        f = fs.get(n)
        if f is None:
            if engine is not None and n not in known:
                bad.append('line %d: %s() is not in the script' % (m.count('\n', 0, p) + 1, n))
        elif a > len(f['params']):
            bad.append('line %d: %s() gets %d values, it takes %d' % (m.count('\n', 0, p) + 1, n, a, len(f['params'])))
    if m.count('{') != m.count('}') or m.count('(') != m.count(')'):
        bad.append('the brackets do not match')
    for k, line in enumerate(t.split('\n')):
        for s in re.findall(r'"((?:[^"\\]|\\.)*)"', line.split('//')[0]):
            if len(s) > 255:
                bad.append('line %d: a text with %d letters (255 is the limit)' % (k + 1, len(s)))
    return bad


def exact_arity(map_text_, engine):
    """generated lines must give the engine every value it asks for, not fewer"""
    fs, m = functions(engine), mask(map_text_)
    return ['line %d of the map data: %s() gets %d values, the engine wants %d' % (m.count('\n', 0, p) + 1, n, a, len(fs[n]['params']))
            for n, a, p in calls(m) if n in fs and a != len(fs[n]['params'])]


def spots(map_text_):
    """door cells, point rows: every number a door or window names must be a walk point. -> (points, wrong, doors that close no point:
    you can not walk through them, but zombies would look for a way there)"""
    pts = sum(s.count('|') + 1 for s in re.findall(r'bw_a_pt\("([^"]*)"\)', map_text_))
    bad, none = [], []
    for n, s in re.findall(r'bw_kib_door\("([^"]+)".*"([\d ]*)"\);', map_text_):
        no = [int(q) for q in s.split() if int(q) >= pts]
        if no:
            bad.append('door %s names walk points that do not exist: %s' % (n, no))
        if not s.strip():
            none.append(n)
    return pts, bad, none


def models(map_text_):
    """every model of our own zones the script asks for (the name of the floor package is no model)"""
    t = '\n'.join(q for q in map_text_.split('\n') if 'bw_m_tiles' not in q)
    return sorted(set(re.findall(r'"(bw_own_[a-z0-9_]+)"', t)))


def _checker(tools):
    """checksum of everything that judges a script: the compiler and the two check tools"""
    if tools not in sys.path:
        sys.path.insert(0, tools)
    import gsc_bundle as G
    here = os.path.dirname(os.path.abspath(__file__))
    ps = [G.ACTS, os.path.join(tools, 'gsc_bundle.py'), os.path.join(tools, 'gsc_port_core.py'), os.path.join(here, 'gsc_job.py')]
    return ' '.join(sha(p)[:16] if os.path.isfile(p) else 'none' for p in ps)


def compile_script(path, work, tools, timeout=3600):
    """compile the way Kronos does it, one acts.exe at a time. -> dict(ok, detail, gscc, link)"""
    job = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'gsc_job.py')
    lock = os.path.join(tools, 'bw_acts_lock.py')
    os.makedirs(work, exist_ok=True)
    out = os.path.join(work, 'compile.json')
    checker = _checker(tools)
    try:                                      # a check takes minutes: the same script with the same checkers is not checked twice
        with open(out, encoding='utf-8') as f:
            d = json.load(f)
        if d.get('ok') and d.get('checker') == checker and d.get('source_sha256') == sha(path) and sha(d['gscc']) == d.get('gscc_sha256'):
            return dict(d, detail=d['detail'] + ' (checked before, nothing changed since)')
    except (OSError, ValueError, KeyError, TypeError):
        pass
    if os.path.isfile(out):
        os.replace(out, out + '.old')
    r = subprocess.run([sys.executable, '-B', lock, 'run', '--task', 'one-click map: script check', '--', sys.executable, '-B', job, path, work, out, tools],
                       capture_output=True, text=True, errors='replace', timeout=timeout, creationflags=NOWIN)
    if not os.path.isfile(out):
        return {'ok': False, 'link': 'not checked', 'gscc': None, 'detail': ((r.stderr or r.stdout) or 'no answer').strip()[-600:]}
    with open(out, encoding='utf-8') as f:
        d = json.load(f)
    if d.get('source_sha256') != sha(path):
        return {'ok': False, 'link': 'not checked', 'gscc': None, 'detail': 'the script changed while it was checked'}
    d['checker'] = checker
    with open(out, 'w', encoding='utf-8') as f:
        json.dump(d, f, indent=1)
    return d


__all__ = [n for n in dir() if not n.startswith('_')] + ['read']


SQUARE = '                    level.bw_kib_hq = distancesquared(level.bw_kib_he.origin, level.bw_kib_pl.origin);' + chr(10)
WIDE = SQUARE + '''                    if (level.bw_kib_hq >= 8100 && level.bw_kib_hq < 1000000 && level.bw_kib_he.bw_kia_kind == "ndoor" && isdefined(level.bw_kib_he.bw_kib_wd) && level.bw_kib_he.bw_kib_wd > 128)
                    {
                        // 12-23 (claude_2): a wide door can be bought anywhere along it, as in BO3, not only within 90 of its middle
                        level.bw_kib_hr = level.bw_kib_pl.origin - level.bw_kib_he.origin;
                        level.bw_kib_ha = level.bw_kib_hr[level.bw_kia_z] * level.bw_kib_he.bw_kib_pl + level.bw_kib_hr[1] * (1 - level.bw_kib_he.bw_kib_pl);
                        level.bw_kib_hb = level.bw_kib_hr[level.bw_kia_z] * (1 - level.bw_kib_he.bw_kib_pl) + level.bw_kib_hr[1] * level.bw_kib_he.bw_kib_pl;
                        if (abs(level.bw_kib_ha) < level.bw_kib_he.bw_kib_wd / 2 && abs(level.bw_kib_hr[2]) < 60)
                        {
                            level.bw_kib_hq = level.bw_kib_hb * level.bw_kib_hb + 3000;   // a gun or machine right beside the player still wins
                        }
                    }
'''


def has_wide(t):
    """does this script offer a door wider than 128 along its whole width?"""
    return 'level.bw_kib_he.bw_kib_wd > 128' in t


def wide_doors(t):
    """puts that rule into a script that does not have it yet; a script with another engine stays as it is (then has_wide says no)"""
    crlf = chr(13) + chr(10) in t
    u = t.replace(chr(13) + chr(10), chr(10))
    if has_wide(u) or u.count(SQUARE) != 1:
        return t
    u = u.replace(SQUARE, WIDE)
    return u.replace(chr(10), chr(13) + chr(10)) if crlf else u
