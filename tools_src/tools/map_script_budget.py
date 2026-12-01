"""Read-only inventory of Kronos script candidates, not a runtime link count."""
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
                duplicates={k:v for k,v in names.items() if len(v)>1})


def format_report(report):
    known, unlisted, limit = (report[k] for k in ('known','unlisted','limit'))
    lines = ['ESTIMATED ONLY — not a runtime link count',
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
