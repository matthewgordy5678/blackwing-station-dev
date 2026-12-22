"""bw_extract_backend -- one router over the external CoD extractors, with honest capability states.

The project does not need a fourth extractor; it needs one place that knows which *verified* tool can pull which game's
assets, drives it when it has a usable interface, and says exactly what to do when it does not. That is this module.

What is recorded per backend, and why:
  interface   cli | gui | library  -- a gui-only tool cannot be automated by an agent (no input injection), so it is
                                      reported as a manual step instead of being pretended to be callable
  games       which game ids the tool claims, from its own data (e.g. GrayWolf's zonekit profiles)
  state       verified | present_unverified | missing
              `verified` means *we* ran it here and saw output; nothing else earns that word

Measured on this PC (2026-12-14):
  GrayWolf 0.14.4  C:\\Tools\\GrayWolf\\app\\GrayWolf.exe  GPL-3.0  gui + a documented CLI
      zonekit profiles present for: bo4, bo6, bo6sp, bo7, codol, h1, iw3, iw4, iw4x86, iw5, iw5x86, iw6 (Ghosts)
      CLI: `disk-export --game <id> --install <dir> --out <dir>`; `list-installs`, `identify`, `coverage`, `mcp`
      STATE: present_unverified -- invoked here (`list-installs`, `--help`, `disk-export` on the BO3 install): the
      process starts, logs a session line, then produces no stdout and no output files, so a headless run cannot be
      claimed. It works as a GUI (the log shows real exports from 2026-12-13 22:20).
  Saluki   D:\\zm_bo7_staging\\public_bo7_tools\\saluki.zip (single Saluki.exe, no docs shipped) -- present_unverified
  Greyhound D:\\zm_outbreak_stage\\greyhound\\Greyhound.exe -- present_unverified, gui
  CAST, SETools, CoDLuaDecompiler, OpenAssetTools, GSC Tool, FFmpeg -- not present as tools on this PC

    py -3.12 tools\\bw_extract_backend.py list
    py -3.12 tools\\bw_extract_backend.py pick --game iw6 --kind model
    py -3.12 tools\\bw_extract_backend.py run  --game bo3 --kind model --install <dir> --out <dir>
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
STATE = os.path.join(PROJECT, 'data', 'extract_backends.json')

GRAYWOLF = r'C:\Tools\GrayWolf\app\GrayWolf.exe'
GRAYWOLF_PROFILES = r'C:\Tools\GrayWolf\app\zonekit\profiles'
SALUKI_ZIP = r'D:\zm_bo7_staging\public_bo7_tools\saluki.zip'
GREYHOUND = r'D:\zm_outbreak_stage\greyhound\Greyhound.exe'

# game ids used by this project's target table, and the id each tool wants for the same game
GAME_ALIASES = {'bo7': 'bo7', 'bo3': 'bo3', 'bo2': 'bo2', 'bo1': 'bo1', 'waw': 'waw',
                'ghosts': 'iw6', 'iw6': 'iw6', 'iw4x': 'iw4x86', 'iw5': 'iw5x86', 'cod4': 'iw3', 'cod2': 'iw2'}


def _sha(path, cap=1 << 26):
    h = hashlib.sha256()
    n = 0
    with open(path, 'rb') as f:
        for c in iter(lambda: f.read(1 << 20), b''):
            h.update(c)
            n += len(c)
            if n >= cap:
                break
    return h.hexdigest()


def _zonekit_games():
    if not os.path.isdir(GRAYWOLF_PROFILES):
        return []
    return sorted(d for d in os.listdir(GRAYWOLF_PROFILES)
                  if os.path.isdir(os.path.join(GRAYWOLF_PROFILES, d)))


def backends():
    """Every known extractor, measured now: presence, hash, games, interface, verification state."""
    out = []
    out.append({
        'id': 'graywolf', 'name': 'GrayWolf', 'version': '0.14.4',
        'path': GRAYWOLF, 'present': os.path.isfile(GRAYWOLF),
        'sha256_64mb': _sha(GRAYWOLF) if os.path.isfile(GRAYWOLF) else None,
        'licence': 'GPL-3.0', 'interface': 'gui+cli', 'source': 'https://github.com/Kenshin9977/GrayWolf',
        'games': _zonekit_games(),
        'kinds': ['model', 'image', 'sound', 'anim', 'map', 'rawfile', 'material', 'fx', 'string'],
        'state': 'present_unverified',
        'why': ('CLI starts and logs a session but produces no stdout or output files here (tried list-installs, '
                '--help, disk-export on the BO3 install); the GUI does export (log shows real runs). Treat as a '
                'manual/GUI step until a headless run is seen writing files.'),
        'cli': ['{exe} disk-export --game {game} --install {install} --out {out}',
                '{exe} list-installs', '{exe} identify <name|hash>', '{exe} coverage <ff>'],
    })
    out.append({
        'id': 'saluki', 'name': 'Saluki', 'version': None,
        'path': SALUKI_ZIP, 'present': os.path.isfile(SALUKI_ZIP),
        'sha256_64mb': _sha(SALUKI_ZIP) if os.path.isfile(SALUKI_ZIP) else None,
        'licence': 'check upstream (echo000/saluki-releases)', 'interface': 'gui', 'source': 'https://github.com/echo000/saluki-releases',
        'games': ['bo7'], 'kinds': ['model', 'image', 'material', 'anim'],
        'state': 'present_unverified' if os.path.isfile(SALUKI_ZIP) else 'missing',
        'why': 'shipped as a single exe inside a zip with no docs; not run here',
        'cli': [],
    })
    out.append({
        'id': 'greyhound', 'name': 'Greyhound', 'version': None,
        'path': GREYHOUND, 'present': os.path.isfile(GREYHOUND),
        'sha256_64mb': _sha(GREYHOUND) if os.path.isfile(GREYHOUND) else None,
        'licence': 'check upstream (Scobalula/Greyhound)', 'interface': 'gui', 'source': 'https://github.com/Scobalula/Greyhound',
        'games': ['bo3'], 'kinds': ['model', 'image', 'material'],
        'state': 'present_unverified' if os.path.isfile(GREYHOUND) else 'missing',
        'why': 'GUI exporter for BO3; not run here',
        'cli': [],
    })
    for name, repo in (('CAST', 'https://github.com/dtzxporter/cast'), ('SETools', 'https://github.com/SE2Dev/SE-Tools'),
                       ('CoDLuaDecompiler', 'https://github.com/countercept/CoDLuaDecompiler'),
                       ('OpenAssetTools', 'https://github.com/Laupetin/OpenAssetTools'),
                       ('GSC Tool', 'https://github.com/Scobalula/GscTool'), ('FFmpeg', 'https://ffmpeg.org')):
        out.append({'id': name.lower().replace(' ', '_'), 'name': name, 'version': None, 'path': None,
                    'present': False, 'sha256_64mb': None, 'licence': 'check upstream', 'interface': 'unknown',
                    'source': repo, 'games': [], 'kinds': [], 'state': 'missing',
                    'why': 'not present on this PC; acquiring it needs the owner (install or download approval)',
                    'cli': []})
    return out


def pick(game, kind=None):
    """The best backend for a game/kind: verified first, then present_unverified, never a missing one silently."""
    g = GAME_ALIASES.get(str(game or '').lower(), str(game or '').lower())
    rows = [b for b in backends() if b['present'] and g in b['games']]
    if kind:
        rows = [b for b in rows if kind in b['kinds']] or rows
    order = {'verified': 0, 'present_unverified': 1}
    rows.sort(key=lambda b: order.get(b['state'], 9))
    return rows


def run(game, kind, install, out, exe=None, timeout=900):
    """Drive the chosen backend. Returns what actually happened, including 'it needs a human' as a real answer."""
    rows = pick(game, kind)
    if not rows:
        return {'ok': False, 'why': 'no present backend claims game %r (see `list`)' % game}
    b = rows[0]
    if b['state'] != 'verified':
        return {'ok': False, 'backend': b['id'], 'needs': 'manual',
                'why': '%s is %s: %s' % (b['name'], b['state'], b.get('why')),
                'how': (b['cli'][0].format(exe=b['path'], game=GAME_ALIASES.get(game, game), install=install, out=out)
                        if b['cli'] else 'open %s and export by hand' % b['path'])}
    argv = [exe or b['path'], 'disk-export', '--game', GAME_ALIASES.get(game, game),
            '--install', install, '--out', out]
    t = time.time()
    p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
    made = sum(len(f) for _r, _d, f in os.walk(out)) if os.path.isdir(out) else 0
    rec = {'ok': p.returncode == 0 and made > 0, 'backend': b['id'], 'argv': argv, 'exit': p.returncode,
           'files_written': made, 'seconds': round(time.time() - t, 1), 'tail': (p.stdout or p.stderr or '')[-800:]}
    _record(rec)
    return rec


def _record(rec):
    d = {}
    if os.path.isfile(STATE):
        try:
            d = json.load(open(STATE, encoding='utf-8'))
        except (OSError, ValueError):
            d = {}
    d.setdefault('history', []).append(dict(rec, at=time.strftime('%Y-%m-%dT%H:%M:%S')))
    d['history'] = d['history'][-50:]
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    json.dump(d, open(STATE, 'w', encoding='utf-8'), indent=1)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('cmd', choices=['list', 'pick', 'run', 'json'])
    ap.add_argument('--game', default=None)
    ap.add_argument('--kind', default=None)
    ap.add_argument('--install', default=None)
    ap.add_argument('--out', default=None)
    a = ap.parse_args(argv)
    if a.cmd in ('list', 'json'):
        rows = backends()
        if a.cmd == 'json':
            print(json.dumps(rows, indent=1))
            return 0
        print('%-12s %-8s %-9s %-16s %s' % ('tool', 'state', 'interface', 'licence', 'games'))
        for b in rows:
            print('%-12s %-8s %-9s %-16s %s' % (b['name'][:12], b['state'][:8], b['interface'][:9],
                                                (b['licence'] or '')[:16], ', '.join(b['games'][:8]) or '-'))
        return 0
    if a.cmd == 'pick':
        print(json.dumps([{k: b[k] for k in ('id', 'name', 'state', 'interface', 'why')} for b in pick(a.game, a.kind)],
                         indent=1))
        return 0
    if not (a.install and a.out):
        raise SystemExit('run needs --game --install --out')
    print(json.dumps(run(a.game, a.kind, a.install, a.out), indent=1))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
