"""Zone packs (one mod folder with a mod.ff each): what a map needs and whether BO7 has room for it. Read-only."""
import glob
import os
import re

from .env import HOST, jread

# measured in the game; the sources are in data/research/bo7_map_structs_offsets_20261222.md
LIST_ROOM = 32                                # entries of one map's zone list
HOST_ZONES = 9                                # of those the host map's own
PROVEN = 14                                   # the most packs of ours that were served together and worked
POINTS, TOO_MANY = 8110794, 8580000           # model points that were on at once and worked | that threw the players out; the real limit is between
FOLDER = re.compile(r'^[A-Za-z0-9_-]{1,58}$')
# folder names of the maps that came before this tool; a new map is just bw_own_<name>_*
OLD = {'zm_factory': dict(prefix=('bw_own_factory_',), floor='bw_own_factory_floor', off=('bw_own_factory_coll',)),
       'zm_theater': dict(prefix=('bw_own_theater_',), floor='bw_own_theater_coll2d', off=('bw_own_theater_coll',)),
       'zm_prototype': dict(prefix=('bw_own_prototype_', 'bw_own_nacht_'), floor='bw_own_nacht_coll106c', off=('bw_own_prototype_coll', 'bw_own_nacht_tex_m01163')),
       'zm_harvest_feast': dict(prefix=('bw_own_harvest_',), floor='bw_own_harvest_coll_slabs', off=())}
EXTRA = {'zm_prototype': ('bw_nacht_tex',)}      # packs with another kind of name that belong to one map only
WALKERS = {'zm_theater': 'bw_walk_der', 'zm_prototype': 'bw_walk_der'}


def short(name):
    return re.sub('^zm_', '', name)


def coll_folder(name):
    return (OLD.get(name) or {}).get('floor') or 'bw_own_%s_coll' % short(name)


def pack(folder):
    """facts of one zone folder, or None"""
    ff = os.path.join(folder, 'mod.ff')
    j = jread(os.path.join(folder, 'mod.json'))
    if not os.path.isfile(ff) or not isinstance(j, dict):
        return None
    b = jread(os.path.join(folder, 'bw_models.json'), {}) or {}
    ms = b.get('models') if isinstance(b.get('models'), list) else []
    return {'folder': os.path.basename(folder), 'path': folder, 'bytes': os.path.getsize(ff), 'maps': j.get('zone_maps') or [],
            'load': j.get('zone_load'), 'needs': j.get('requires') or [], 'tiles_off': j.get('collision_tiles_off') or [],
            'zone': b.get('zone'), 'models': [m['name'] for m in ms], 'points': sum(int(m.get('verts') or 0) for m in ms),
            'counted': bool(ms) or bool(j.get('collision_tiles_off'))}


def on_host(mods, enabled, host=HOST):
    """packs that will be in the host map's zone list with these switches (a folder without an entry counts as on)"""
    out = []
    for f in sorted(os.listdir(mods)) if os.path.isdir(mods) else []:
        p = os.path.join(mods, f)
        if enabled.get(f, True) and os.path.isfile(os.path.join(p, 'mod.ff')):
            q = pack(p)
            if q and (host in q['maps'] or not q['maps']):
                out.append(q)
    return out


def installed_for(mods, name):
    """all installed folders that belong to one map"""
    pre = (OLD.get(name) or {}).get('prefix') or ('bw_own_%s_' % short(name),)
    return sorted(f for f in (os.listdir(mods) if os.path.isdir(mods) else []) if f.startswith(pre) and os.path.isfile(os.path.join(mods, f, 'mod.ff')))


def all_map_packs(mods):
    """folders that belong to a map (rooms, floor); character and gun packs are not in here"""
    keep = ('bw_own_chars', 'bw_own_theater_guns')
    return sorted(f for f in (os.listdir(mods) if os.path.isdir(mods) else [])
                  if f.startswith('bw_own_') and not f.startswith(keep) and os.path.isfile(os.path.join(mods, f, 'mod.ff')))


def switch_plan(mods, enabled, name, folders, host=None):
    """{folder: on/off}: this map's packs on, those of every other map on the same BO7 map off (two maps at once on one BO7 map
    crashed). A map on another BO7 map or on a level of its own is not in the way (12-25). Characters, guns and menus stay as they are."""
    maps = lambda f: (jread(os.path.join(mods, f, 'mod.json')) or {}).get('zone_maps') or []
    hosts = {host} if host else {m for f in folders for m in maps(f)} or {HOST}
    want = {f: False for f in all_map_packs(mods) if not maps(f) or hosts & set(maps(f))}
    want.update({f: True for f in folders})
    walk = WALKERS.get(name)
    for f in {w for w in WALKERS.values() if os.path.isdir(os.path.join(mods, w))}:
        want[f] = f == walk
    for n, fs in EXTRA.items():
        want.update({f: n == name for f in fs if os.path.isfile(os.path.join(mods, f, 'mod.ff'))})
    return {k: v for k, v in want.items() if enabled.get(k, None) is not v}


def room(packs):
    """problems and numbers for packs that would be loaded together"""
    n, pts = len(packs), sum(p['points'] for p in packs)
    bad, warn = [], []
    if HOST_ZONES + n > LIST_ROOM:
        bad.append('%d zone packs would be on, BO7 has room for %d: parts of the map would be missing' % (n, LIST_ROOM - HOST_ZONES))
    elif n > PROVEN:
        warn.append('%d zone packs would be on; %d is the most that has worked in the game so far' % (n, PROVEN))
    if pts > POINTS:
        (bad if pts >= TOO_MANY else warn).append('%s model points would be loaded; %s is the most that has worked, %s threw the players out' % (
            f'{pts:,}', f'{POINTS:,}', f'{TOO_MANY:,}'))
    blind = [p['folder'] for p in packs if not p['counted']]
    if blind:
        warn.append('the model points of %s are not known, so they are not in the sum' % ', '.join(blind))
    tiles = {}
    for p in packs:
        for t in p['tiles_off']:
            tiles.setdefault(t, []).append(p['folder'])
    for t, fs in tiles.items():
        if len(fs) > 1:
            bad.append('two floors want the same place: %s' % ' and '.join(fs))
    return {'packs': n, 'points': pts, 'mb': round(sum(p['bytes'] for p in packs) / 1e6, 1), 'bad': bad, 'warn': warn}


def built(out):
    return sorted(os.path.basename(os.path.dirname(p)) for p in glob.glob(os.path.join(out, 'bw_own_*', 'mod.ff')))
