"""nozero.py <gsc> <name of the zero variable> - Kronos scripts may not have a literal 0: puts the variable in (not inside strings or comments)"""
import re, sys


def fix(t, var):
    out, n = [], 0
    for line in t.split('\n'):
        if line.lstrip().startswith(('//', '#')):
            out.append(line)
            continue
        parts = re.split(r'("[^"]*")', line)
        for i in range(0, len(parts), 2):
            parts[i], k = re.subn(r'(?<![\w.])-?0(?:\.0+)?(?![\w.])', var, parts[i])
            n += k
        out.append(''.join(parts))
    return '\n'.join(out), n


if __name__ == '__main__':
    p = sys.argv[1]
    t, n = fix(open(p, encoding='utf-8').read(), sys.argv[2])
    open(p, 'w', encoding='utf-8', newline='\n').write(t)
    print(n, 'zeros')
