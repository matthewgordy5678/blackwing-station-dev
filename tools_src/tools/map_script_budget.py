"""Kronos 64-script budget (read only).

12-01 (Muse's script_budget_log idea, adapted): the old inventory estimate (audit) is now backed by two REAL counts:
  real_count(kronos, candidate)  - the slot count map_import's bundle prints ("Kronos script cap: ... = N of 64"),
                                   from gsc_bundle.load_order() = the files Kronos places, in its order. A candidate
                                   pack replaces the installed blackwing_import_* packs, as map_import counts it.
  bundle_count_from_text(text)   - reads N back out of a saved map_import bundle log / output.
  match_log(path)                - counts the 'gsc: <file> -> <hash> placed' lines per match in poi_reg.log
                                   (same regexes as log_doctor.pyw): what a match really linked.
CLI:
  py -3.12 map_script_budget.py [audit] <kronos> [--candidate PACK]   real slot count (+ the inventory estimate)
  py -3.12 map_script_budget.py --bundle-log bundle_output.txt          N of 64 from map_import's bundle output
  py -3.12 map_script_budget.py --log poi_reg.log [--json]              real per-match count from a match log
Exit 0 = under/at the cap, 1 = over the cap (or nothing to count).
12-01: also the GSC BYTE POOL (tools/gsc_pool_check.py): Kronos skips every script that does not fit its 4 MB custom
region ("does not fit"); that limit is hit long before 64 slots. Any predicted / logged refusal = exit 1 too.
"""
import os
import re
import sys
from collections import defaultdict
import json
from pathlib import Path

LIMIT = 64
SCRIPT_EXTS = {'.gsc', '.gscc', '.csc', '.cscc'}


def audit(kronos, candidate=None):
    root = Path(kronos)
    flags = json.loads((root / 'mods.json').read_text(encoding='utf-8-sig'))['enabled']
    if not isinstance(flags, dict) or any(type(v) is not bool for v in flags.values()):
        raise ValueError('Unrecognized mods.json enabled flags')
    rows, unknowns = [], []
    unknowns.append('Loader selection, host/mode filtering, source/cache precedence and final linked total need a real match log.')

    def linked(p):
        return p.is_symlink() or (hasattr(p, 'is_junction') and p.is_junction())

    def scan(path, label, enabled):
        groups = defaultdict(list)
        if not path.is_dir() or linked(path):
            if enabled is not False:
                unknowns.append(f'{label}: missing or linked script directory: {path}')
            return
        def visit(folder):
            for item in sorted(folder.iterdir(), key=lambda p: p.name.casefold()):
                if linked(item):
                    unknowns.append(f'{label}: skipped linked entry {item.name}')
                elif item.is_dir():
                    visit(item)
                elif item.is_file() and item.suffix.lower() in SCRIPT_EXTS:
                    rel = item.relative_to(path)
                    scope = rel.parent.parts
                    if scope[:1] == ('compiled',):
                        scope = scope[1:]
                    key = '/'.join((*scope, item.stem + item.suffix.lower()[:4])).casefold()
                    groups[key].append(rel.as_posix())
        visit(path)
        for name, files in groups.items():
            rows.append(dict(owner=label, enabled=enabled, script=name, files=files))

    scan(root / 'custom_scripts', 'custom_scripts', True)
    seen = set()
    mods = root / 'mods'
    if not mods.is_dir() or linked(mods):
        raise ValueError('Kronos mods directory missing or linked')
    for mod in sorted(mods.iterdir(), key=lambda p: p.name.casefold()):
        if linked(mod):
            unknowns.append(f'Skipped linked mod entry: {mod.name}')
            continue
        if not mod.is_dir():
            continue
        seen.add(mod.name)
        state = flags.get(mod.name)
        if (mod / 'scripts').exists() or linked(mod / 'scripts'):
            scan(mod / 'scripts', mod.name, state)
    unknowns.extend(f'Enabled mod missing: {name}' for name, enabled in flags.items() if enabled and name not in seen)
    if candidate is not None:
        pack = Path(candidate)
        if linked(pack):
            raise ValueError('Candidate pack must not be linked')
        scan(pack / 'scripts', 'proposed pack', True)
    known = sum(r['enabled'] is True for r in rows)
    unlisted = sum(r['enabled'] is None for r in rows)
    names = defaultdict(list)
    for row in rows:
        if row['enabled'] is not False:
            names[row['script']].append(row['owner'])
    return dict(limit=LIMIT, known=known, unlisted=unlisted, candidate=sum(r['owner']=='proposed pack' for r in rows),
                status='ESTIMATED_ONLY', scripts=rows, unknowns=unknowns,
                duplicates={k:v for k,v in names.items() if len(v)>1}, real=_real_or_none(kronos, candidate))


def format_report(report):
    known, unlisted, limit = (report[k] for k in ('known','unlisted','limit'))
    real = report.get('real')
    head = []
    if real:
        head = [f'REAL SLOT COUNT (what map_import bundle prints): {real["total"]} of {real["cap"]} - {real["status"]}'
                f'  ({real["installed"]} installed now + {real["candidate"]} from the candidate, which replaces installed import packs)',
                f'  last placed: {real["last_placed"] or "-"}' + (f';  DROPPED: {", ".join(real["dropped"][:12])}'
                                                              if real["dropped"] else ''), '']
    lines = head + ['ESTIMATED ONLY — not a runtime link count',
             f'{known} candidate script names across global scripts, enabled mods and the proposed pack ({report["candidate"]}).',
             f'{unlisted} additional candidates in mods with no saved enable flag.',
             f'Comparison with {limit}-script planning limit: {limit-known:+d} estimated headroom, {limit-known-unlisted:+d} including unlisted mods.', '',
             *report['unknowns'], '', 'Duplicate names (not subtracted):']
    lines.extend(f'  {name}: {", ".join(owners)}' for name, owners in report['duplicates'].items())
    lines.extend(['', 'Inventory:'])
    for r in report['scripts']:
        state = {True:'included',False:'disabled',None:'unknown'}[r['enabled']]
        lines.append(f'[{state}] {r["owner"]} — {", ".join(r["files"])}')
    return '\n'.join(lines)


# ------------------------------------------------------------------------------------- real counts (12-01)
RE_BUNDLE_CAP = re.compile(r"Kronos script cap: .*?= (\d+) of (\d+)")
RE_FINALIZE = re.compile(r"gsc: linker finalize .* frontend=0")      # log_doctor match start
RE_PLACED = re.compile(r"^gsc: (\S+) -> [0-9a-fA-F]+ placed")        # log_doctor slot-cap check


def _status(n, cap):
    return 'OK' if n < cap else ('AT CAP' if n == cap else 'OVER')


def real_count(kronos=None, candidate=None):
    """The slot count map_import.build_bundle() prints: scripts Kronos places now (gsc_bundle.load_order, import packs
    left out when a candidate replaces them) + the candidate pack's scripts. Returns a dict (status OK / AT CAP / OVER)."""
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    import gsc_bundle
    rows = gsc_bundle.load_order(str(kronos) if kronos else None)
    cand = []
    if candidate is not None:
        cand = [('proposed pack', f, os.path.join(str(candidate), 'scripts', f))
                for f in gsc_bundle._dir_scripts(os.path.join(str(candidate), 'scripts'))]
        rows = [r for r in rows if not r[0].startswith('blackwing_import_')]
    order = rows + cand
    cap = gsc_bundle.SLOT_CAP
    return dict(status=_status(len(order), cap), total=len(order), cap=cap, installed=len(rows), candidate=len(cand),
                headroom=cap - len(order), last_placed=('%s\\%s' % order[min(len(order), cap) - 1][:2]) if order else None,
                dropped=['%s\\%s' % r[:2] for r in order[cap:]], source='gsc_bundle.load_order (same as map_import bundle)')


def _real_or_none(kronos, candidate):
    try:
        return real_count(kronos, candidate)
    except Exception:  # noqa: BLE001 - the estimate still works without gsc_bundle
        return None


def bundle_count_from_text(text):
    """N and cap from map_import bundle output ('Kronos script cap: ... = N of 64'); the LAST such line wins. None if absent."""
    hits = RE_BUNDLE_CAP.findall(text or '')
    if not hits:
        return None
    n, cap = int(hits[-1][0]), int(hits[-1][1])
    return dict(status=_status(n, cap), total=n, cap=cap, headroom=cap - n, source='map_import bundle output')


def match_log(path, cap=LIMIT):
    """Real per-match count of 'gsc: ... placed' lines in a poi_reg.log (a match starts at 'linker finalize ... frontend=0';
    no such line = the whole file is one match). status NO_PLACED_LINES when nothing was placed (never a silent pass)."""
    with open(path, encoding='utf-8', errors='replace') as fh:
        lines = fh.read().splitlines()
    starts = [i for i, t in enumerate(lines) if RE_FINALIZE.search(t)]
    segs = [(0, len(lines), 'whole file (no finalize line)')] if not starts else \
        [(st, starts[k + 1] if k + 1 < len(starts) else len(lines), 'line %d' % (st + 1)) for k, st in enumerate(starts)]
    matches = []
    for a, b, where in segs:
        placed = [m.group(1) for m in (RE_PLACED.match(t) for t in lines[a:b]) if m]
        if placed:
            matches.append(dict(match=len(matches) + 1, start=where, count=len(placed), cap=cap, headroom=cap - len(placed),
                                status=_status(len(placed), cap), last_placed=placed[-1], placed=placed))
    worst = max(matches, key=lambda m: m['count']) if matches else None
    return dict(cap=cap, matches=matches, worst=worst, status=worst['status'] if worst else 'NO_PLACED_LINES')


def format_match_log(r):
    out = [f'SCRIPT BUDGET from a real match log (cap {r["cap"]} per match)']
    if not r['matches']:
        out.append("  no 'gsc: ... placed' lines: this log proves nothing about the script budget")
    for m in r['matches']:
        out.append(f'  match {m["match"]} ({m["start"]}): {m["count"]} placed, headroom {m["headroom"]:+d}, '
                   f'{m["status"]}, last placed {m["last_placed"]}')
    return '\n'.join(out)


def main(argv=None):
    import argparse
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ['audit']:
        argv = argv[1:]
    ap = argparse.ArgumentParser(description='Kronos 64-script budget: real slot count, bundle output or match log.')
    ap.add_argument('kronos', nargs='?', help='Kronos dir (default: gsc_bundle.KRONOS)')
    ap.add_argument('--candidate', default=None, help='proposed pack dir (replaces installed import packs)')
    ap.add_argument('--log', default=None, help="poi_reg.log: count real 'gsc: ... placed' lines per match")
    ap.add_argument('--bundle-log', default=None, help="saved map_import bundle output: read 'N of 64'")
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)
    if a.log:
        r = match_log(a.log)
        print(json.dumps(r, indent=1) if a.json else format_match_log(r))
        pool_bad = False
        try:   # 12-01: the 4 MB byte pool ('does not fit') is the limit we hit first, not the 64 slots
            import gsc_pool_check
            if not a.json:
                print(gsc_pool_check.format_log(a.log))
            pool_bad = any(x[3] != 'placed' for p in gsc_pool_check.read_log(a.log) for x in p['items'])
        except Exception:  # noqa: BLE001
            pass
        return 0 if r['status'] in ('OK', 'AT CAP') and not pool_bad else 1
    if a.bundle_log:
        r = bundle_count_from_text(open(a.bundle_log, encoding='utf-8', errors='replace').read())
        print(json.dumps(r, indent=1) if a.json else (
            'no "Kronos script cap: ... of 64" line in that output' if r is None else
            f'map_import bundle: {r["total"]} of {r["cap"]} scripts - {r["status"]}'))
        return 0 if r and r['status'] in ('OK', 'AT CAP') else 1
    if a.kronos:
        r = audit(a.kronos, a.candidate)
        print(json.dumps(r, indent=1, default=str) if a.json else format_report(r))
        real = r.get('real')
    else:
        real = real_count(None, a.candidate)
        print(json.dumps(real, indent=1) if a.json else
              f'REAL SLOT COUNT: {real["total"]} of {real["cap"]} - {real["status"]}; last placed {real["last_placed"]}')
    pool = pool_prediction(a.kronos, a.candidate)
    if pool and not a.json:
        print(pool['line'])
    return 0 if (real is None or real['status'] in ('OK', 'AT CAP')) and not (pool and pool['refused']) else 1


def pool_prediction(kronos=None, candidate=None):
    """12-01 GSC BYTE POOL (tools/gsc_pool_check.py): {'line', 'refused', 'free', 'demand'} or None. The 64 slots are
    not the first limit any more: Kronos skips every script that does not fit its 4 MB custom region."""
    try:
        here = os.path.dirname(os.path.abspath(__file__))
        if here not in sys.path:
            sys.path.insert(0, here)
        import gsc_pool_check
        r = gsc_pool_check.predict(str(kronos) if kronos else None, [str(candidate)] if candidate else [])
    except Exception:  # noqa: BLE001
        return None
    line = (f'GSC BYTE POOL: {r["status"]} - demand {r["demand"]:,} of {r["pool"]:,} bytes, free {r["free"]:,}, '
            f'{len(r["refused"])} script(s) would NOT load' +
            (': ' + ', '.join(f'{x["source"]}\\{x["file"]}' for x in r['refused'][:10]) if r['refused'] else '') +
            (f' ({r["estimates"]} sizes estimated)' if r['estimates'] else ''))
    return dict(line=line, refused=len(r['refused']), free=r['free'], demand=r['demand'])


if __name__ == '__main__':
    sys.exit(main())
