"""Which gsc_src files are actually loaded by the game, and which are dead weight.

Kronos only runs scripts that are in `mods\\<mod>\\scripts` (a `.gsc` there, or the matching `scripts\\compiled\\<name>.gscc`).
The mod keeps ~50 sources in `gsc_src`; a source is live only when its code was bundled into one of the live scripts (the
GSC Bundler concatenates them) or copied into `scripts` under its own name. This decides, per source, which it is - by
looking for that source's own autoexec/function names inside the live script text, not by trusting a list.

    py -3.12 tools\\bw_gsc_live_map.py [--mod blackwing_menu]
"""
import argparse
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import bw_paths  # noqa: E402


def read(p):
    try:
        with open(p, encoding='utf-8', errors='replace') as f:
            return f.read()
    except OSError:
        return ''


def markers(text):
    """The names that identify this source: its autoexec entries and its top-level functions."""
    auto = re.findall(r'^\s*autoexec\s+([A-Za-z_]\w*)\s*\(', text, re.M)
    funcs = re.findall(r'^([A-Za-z_]\w*)\s*\([^)]*\)\s*\n?\{', text, re.M)
    own = [n for n in (auto or funcs) if not n.startswith(('bw_rm_tier',))]
    return own[:6] or funcs[:3]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--mod', default='blackwing_menu')
    a = ap.parse_args(argv)
    mod = os.path.join(bw_paths.kronos_mods(), a.mod)
    src_dir = os.path.join(mod, 'gsc_src')
    live = {}
    for f in sorted(os.listdir(os.path.join(mod, 'scripts'))):
        if f.endswith('.gsc'):
            live[f] = read(os.path.join(mod, 'scripts', f))
    bundle_text = '\n'.join(live.values())
    rows = []
    for f in sorted(os.listdir(src_dir)) if os.path.isdir(src_dir) else []:
        if not f.endswith('.gsc'):
            continue
        text = read(os.path.join(src_dir, f))
        mk = markers(text)
        where = []
        if os.path.isfile(os.path.join(mod, 'scripts', f)):
            where.append('scripts/' + f)
        for name, t in live.items():
            for m in mk:
                if name != f and re.search(r'^\s*(?:autoexec\s+)?%s\s*\([^)]*\)\s*$' % re.escape(m), t, re.M):
                    where.append('%s via %s()' % (name, m))
                    break
        rows.append({'source': f, 'markers': mk, 'live_in': sorted(set(where)),
                     'state': 'LIVE' if where else 'NOT LOADED'})
    rows.sort(key=lambda r: (r['state'] == 'LIVE', r['source']))
    for r in rows:
        print('%-9s %-44s %s' % (r['state'], r['source'], ', '.join(r['live_in'])[:80]))
    n_live = len([r for r in rows if r['state'] == 'LIVE'])
    print('\n%d sources: %d live, %d not loaded' % (len(rows), n_live, len(rows) - n_live))
    return 0


if __name__ == '__main__':
    sys.exit(main())
