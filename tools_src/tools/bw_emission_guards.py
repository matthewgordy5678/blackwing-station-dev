"""bw_emission_guards -- catch the call shapes that compile and do nothing.

Two engine functions take more arguments than the generator used to pass:

    bw_kib_wallfrag(wn, x, y, z, a, cost)      six
    bw_kib_machine(kind, x, y, z, name)        five

GSC accepts a short call: the missing parameters arrive as `undefined`. So `bw_kib_wallfrag((x,y,z), 250)` compiles,
passes a vector where a weapon name belongs, fails `weaponexists()`, and returns early after placing a model — a wall
buy that sells nothing and raises no error. `bw_kib_machine("gum", (x,y,z), "GobbleGum")` puts a vector where a scalar
goes, into `level.bw_kib_o + (x, y, z)`.

Neither shows up in a compile log. This scan is the thing that catches them.

    py -3.12 tools\\bw_emission_guards.py <script.gsc> [more.gsc ...]
    exit 0 = clean, 1 = a defective emission or an unparseable call
"""
from __future__ import annotations

import re
import sys

CHECKS = [
    # (name, pattern, explanation)
    ('wallfrag vector argument',
     r'bw_kib_wallfrag\(\s*\(',
     'bw_kib_wallfrag takes (wn, x, y, z, a, cost); the first argument is a weapon name, not a position'),
    ('machine vector argument',
     r'bw_kib_machine\(\s*"[a-z]+"\s*,\s*\(',
     'bw_kib_machine takes (kind, x, y, z, name); x, y, z are scalars, not a position vector'),
]

ARITY = {
    'bw_kib_wallfrag': 6,
    'bw_kib_machine': 5,
    'bw_kib_door': 8,
    'bw_kib_mach2': 9,
    'bw_kib_wallgun': 7,
}


def split_args(s):
    """split a call argument list on top-level commas (parens and quotes respected)."""
    out, cur, depth, q = [], '', 0, False
    for ch in s:
        if q:
            cur += ch
            if ch == '"':
                q = False
            continue
        if ch == '"':
            q = True
            cur += ch
        elif ch == '(':
            depth += 1
            cur += ch
        elif ch == ')':
            depth -= 1
            cur += ch
        elif ch == ',' and depth == 0:
            out.append(cur.strip())
            cur = ''
        else:
            cur += ch
    if cur.strip():
        out.append(cur.strip())
    return out


def check(text, label):
    problems = []
    for name, pat, why in CHECKS:
        for m in re.finditer(pat, text):
            line = text.count('\n', 0, m.start()) + 1
            problems.append('%s:%d  %s\n      %s' % (label, line, name, why))

    for fn, want in ARITY.items():
        for m in re.finditer(r'(?m)^\s*%s\((.*)\);\s*(//.*)?$' % fn, text):
            args = split_args(m.group(1))
            if len(args) != want:
                line = text.count('\n', 0, m.start()) + 1
                problems.append('%s:%d  %s arity %d, expected %d\n      %s'
                                % (label, line, fn, len(args), want, m.group(0).strip()[:110]))
    return problems


def main(argv):
    if not argv:
        print(__doc__.strip().split('\n')[-1])
        return 2
    allp = []
    for p in argv:
        try:
            t = open(p, encoding='utf-8', errors='replace').read()
        except OSError as e:
            print('%s: %s' % (p, e))
            allp.append('%s: unreadable' % p)
            continue
        pr = check(t, p)
        print('%-70s %s' % (p, 'clean' if not pr else '%d problem(s)' % len(pr)))
        allp += pr
    if allp:
        print()
        for x in allp:
            print(x)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
