"""bw_uce_resolve -- turn a map's unresolved dependencies into decided ones, with the evidence attached.

A dependency is only "resolved" when something real stands in for it and that something is recorded where the
build will find it. This module does that for the two kinds a map actually has:

  pictures  a colour picture GrayWolf never exported -> a REAL BO3 picture of the same map, recorded in
            data/own_map_texture_subs.json (the table `bo3_map_room_to_ff.substitute()` already consults), so
            every build of that materials file uses it. The entry says it is a substitute, never the original.
  models    a BO3 xmodel that is not in the export -> a BO7 model whose name shares its distinguishing tokens,
            recorded in data/own_map_model_subs.json. That file is an input for the `things` step (which owns
            prop placement); it changes no existing build on its own.

Nothing is resolved by silence: a dependency with no candidate stays `no_candidate` with the reason, and the
ledger keeps it visible.

    py -3.12 tools\\bw_uce_resolve.py zm_asylum [--dry]
    py -3.12 tools\\bw_uce_resolve.py zm_asylum --report-out <path>
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import bw_uce_deps as DEPS          # noqa: E402

SUBS = os.path.join(PROJECT, 'data', 'own_map_texture_subs.json')
MODEL_SUBS = os.path.join(PROJECT, 'data', 'own_map_model_subs.json')
INDEX = os.path.join(PROJECT, 'data', 'asset_hub_bo7_index.json')
BACKUP = os.path.join(PROJECT, 'data', 'backups')
DECISIONS = os.path.join(PROJECT, 'data', 'own_map_substitution_decisions.json')


def explicit_decisions():
    """Human-made decisions that outrank the matcher. A decision still never shadows an exact picture."""
    try:
        with open(DECISIONS, encoding='utf-8') as f:
            d = json.load(f)
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in d.items() if isinstance(v, dict) and v.get('use')}

# prefixes that say nothing about what a model IS
BO3_PREFIX = ('p7_zm_ver_', 'p7_zm_nac_', 'p7_zm_der_', 'p7_zm_', 'p7_', 't7_zm_', 't7_', 'c_zom_', 'zombie_', 'wpn_',
              'zbarrier_', 'script_', 'decal_')
STOP = {'the', 'and', 'world', 'view', 'prop', 'props', 'decor', 'model', 'static', 'lod', 'lod0',
        '01', '02', '03', '04', '05', '1', '2', '3', 'a', 'b', 'c', 'on', 'off', 'base'}
# A BO3 asset name carries its MAP CODE in the middle (p7_zm_sha_wheel_hydro). It says where the thing is, not what
# it is, so it must never be mistaken for the head noun -- that is what made every Shangri-La name unmatched.
MAP_CODES = {'sha', 'ver', 'nac', 'der', 'the', 'cas', 'isl', 'sta', 'gen', 'zod', 'tom', 'cos', 'sum', 'asy',
             'tem', 'fac', 'mo', 'zns', 'de', 'gk', 'rev', 'soe', 'gi', 'kino', 'temple', 'moon', 'origins'}

FAMILY = {  # what a BO3 thing is called in BO7 when the words do not overlap
    'vending': 'machine', 'jugg': 'juggernog', 'revive': 'revive', 'sleight': 'speed_cola',
    'three_gun': 'phd_flopper', 'doubletap2': 'd_mod', 'fountain': 'fountain', 'couch': 'couch',
    'shelf': 'shelf', 'generator': 'generator', 'radio': 'radio', 'chair': 'chair', 'saw': 'saw',
    'case': 'case', 'figure': 'figure', 'cagelight': 'lamp', 'zapper': 'zapper',
}

# A substitute is only proposed when the BO3 name's head is a CONCRETE object noun. Without this, "pap" (Pack-a-Punch)
# matched a wonder-weapon skin, and a wrong model in a doorway is worse than an honest gap.
OBJECT_NOUNS = {
    'door', 'light', 'lamp', 'shade', 'mount', 'machine', 'couch', 'chair', 'shelf', 'fountain', 'case', 'saw',
    'radio', 'generator', 'figure', 'glass', 'box', 'handle', 'wheel', 'stair', 'stairs', 'window', 'barrel',
    'crate', 'table', 'desk', 'bed', 'locker', 'cabinet', 'sign', 'poster', 'rug', 'carpet', 'pipe', 'vent',
    'wall', 'floor', 'ceiling', 'roof', 'tree', 'plant', 'rock', 'cart', 'ladder', 'railing', 'fence', 'gate',
    'truck', 'car', 'tank', 'pump', 'boiler', 'fan', 'clock', 'phone', 'board', 'bucket', 'bottle', 'jar', 'can',
    'lantern', 'candle', 'skull', 'corpse', 'blood', 'wire', 'cable', 'unit', 'frame', 'panel', 'screen', 'speaker',
    'highlight', 'debris', 'rubble', 'statue', 'sconce', 'chandelier', 'crane', 'railcar', 'moon', 'brick',
}


def _tokens(name, drop_prefix=True):
    n = name.lower()
    if drop_prefix:
        for p in BO3_PREFIX:
            if n.startswith(p):
                n = n[len(p):]
                break
    raw = [t for t in re.split(r'[_\-.]', n) if t]
    out = []
    for t in raw:
        out.append(FAMILY.get(t, t))
    return [t for t in out if t not in STOP and t not in MAP_CODES and not t.isdigit() and len(t) > 1]


def _score(bo3, bo7):
    """Head-noun-first match: a door may not be replaced by a power-up that happens to share the word 'double'.

    The head is the first meaningful token of the BO3 name (door, light, generator, machine, couch, ...). A
    candidate that does not carry the head is not a candidate at all.
    """
    ta = _tokens(bo3)
    tb = set(_tokens(bo7))
    if not ta or not tb:
        return 0.0
    head = ta[0]
    if head not in tb:
        return 0.0
    rest = (set(ta[1:]) & tb)
    return round(2.0 + sum(min(len(t), 8) for t in rest) / 4.0, 2)


def load_index(path=INDEX):
    try:
        with open(path, encoding='utf-8') as f:
            return [m['name'] for m in json.load(f).get('models') or [] if m.get('name')]
    except (OSError, ValueError):
        return []


def best_model(bo3_name, names):
    toks = _tokens(bo3_name)
    if not toks or toks[0] not in OBJECT_NOUNS:
        return None, 0.0                       # head is not a thing that can be substituted honestly
    scored = sorted(((_score(bo3_name, n), n) for n in set(names)), reverse=True)
    if not scored or scored[0][0] < 2.0:
        return None, 0.0
    if len(scored) > 1 and scored[0][0] == scored[1][0]:
        return None, scored[0][0]
    return scored[0][1], scored[0][0]


# ------------------------------------------------------------------ pictures
def picture_candidates(map_name, missing):
    """A real picture of the same map.

    A picture's name says what it is good for only at the end (`..._door_double_lt_glass_01_c`): the channel
    suffix and the material noun matter, the object words before them do not. So: if the name says glass, use the
    glass colour picture the SAME map already uses elsewhere (a real BO3 picture), otherwise fall back to the
    token match.
    """
    sp = DEPS.source_paths(map_name)
    images = os.path.join(sp['export_dir'], 'images') if sp['export_dir'] else None
    have = []
    if images and os.path.isdir(images):
        # colour maps only: a normal/roughness map standing in for albedo would be a wrong picture, not a
        # substitute. GrayWolf names the channel in the suffix (_c, _n, _g, _o, _s).
        have = [n for n in os.listdir(images)
                if n.lower().endswith('_c.png') and not n.startswith('$')]
    glass = [n for n in have if 'glass' in n.lower() and n.lower().endswith('_c.png')]
    glass_pick = None
    if glass:                                     # the one the map's own glass materials already use
        known = []
        try:
            with open(sp['materials'], encoding='utf-8-sig') as f:
                for m in json.load(f)['materials']:
                    p = (m.get('albedo') or {}).get('path') or ''
                    if 'glass' in p.lower() and os.path.basename(p) in have:
                        known.append(os.path.basename(p))
        except (OSError, ValueError):
            pass
        glass_pick = max(set(known), key=known.count) if known else sorted(glass)[0]
    out = []
    for item in missing:
        base = item['albedo'].split('/')[-1] if item.get('albedo') else ''
        toks = _tokens(base.replace('i_', '').replace('_c.png', ''))
        cand, score, how = None, 0.0, None
        if 'glass' in toks and glass_pick:
            cand, score, how = glass_pick, 2.5, 'the same map\'s glass colour picture (used by its own glass materials)'
        else:
            ranked = sorted(((_score('_'.join(toks), n.replace('i_', '').replace('_c.png', '')), n) for n in have),
                            reverse=True)
            if ranked and ranked[0][0] >= 2.0:
                score, cand = ranked[0]
                how = 'closest real picture by name in the same export'
        out.append({'material': item['material'], 'missing_picture': base, 'candidate': cand,
                    'candidate_score': round(score, 2), 'basis': how,
                    'state': 'substitute_found' if cand else 'no_candidate'})
    return out


def apply_picture_subs(rows, dry=False, why='', source_maps_dir=None):
    """Add the chosen substitutes to the table every build reads. The original stays untouched on disk.

    A substitution is refused when the exact picture exists: shadowing a real source asset with a stand-in is
    the one failure this table must never cause, so it is checked here rather than trusted from the caller.
    """
    doc = {}
    if os.path.isfile(SUBS):
        with open(SUBS, encoding='utf-8') as f:
            doc = json.load(f)
    added, kept, refused = [], [], []
    for r in rows:
        if r['state'] != 'substitute_found':
            continue
        key = r['missing_picture']
        if source_maps_dir and os.path.isfile(os.path.join(source_maps_dir, '..', 'images', key)):
            refused.append({'picture': key, 'why': 'the exact source picture EXISTS; a substitute would reduce fidelity'})
            continue
        if key in doc:
            kept.append(key)
            continue
        doc[key] = {'use': r['candidate'], 'why': why or ('%s: GrayWolf exported no colour picture; this is a REAL '
                                                          'BO3 picture of the same map standing in' % r['material'])}
        added.append(key)
    if added and not dry:
        os.makedirs(os.path.dirname(os.path.abspath(SUBS)), exist_ok=True)
        if os.path.isfile(SUBS):
            os.makedirs(BACKUP, exist_ok=True)
            shutil.copy2(SUBS, os.path.join(BACKUP, 'own_map_texture_subs.%s.%d.json' %
                                           (time.strftime('%Y%m%d_%H%M%S'), time.time_ns())))
        tmp = SUBS + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(doc, f, indent=1)
        os.replace(tmp, SUBS)
    return {'added': added, 'already_present': kept, 'refused_exact_exists': refused, 'dry': dry}


# -------------------------------------------------------------------- models
def revalidate_models(doc, map_name, names):
    """Keep prior automatic decisions only while they remain unique. Preserve the original in review."""
    if not names:
        return {}
    entry = doc.get('maps', {}).get(map_name, {})
    automatic = {key: value for key, value in entry.items()
                 if isinstance(value, dict) and set(value) == {'bo7_model', 'score', 'evidence'}
                 and value['evidence'] == 'asset_hub_bo7_index.json'}
    if not automatic:
        return {}
    # _score requires the head token. Index only these heads to avoid rescoring every model.
    heads = {key: (_tokens(key) or [None])[0] for key in automatic}
    choices = {head: set() for head in heads.values()}
    for name in names:
        for token in _tokens(name):
            if token in choices:
                choices[token].add(name)
    quarantined = {}
    for key, value in automatic.items():
        match, score = best_model(key, choices[heads[key]])
        if match and match == value['bo7_model']:
            continue
        reason = 'changed winner' if match else ('tied' if score else 'no qualifying match')
        history = doc.setdefault('review', {}).setdefault(map_name, {}).setdefault(key, [])
        history.append({'previous': value, 'reason': reason})
        quarantined[key] = reason
        del entry[key]
    return quarantined


def apply_model_subs(map_name, rows, dry=False, names=None):
    doc = {}
    if os.path.isfile(MODEL_SUBS):
        with open(MODEL_SUBS, encoding='utf-8') as f:
            doc = json.load(f)
    doc.setdefault('_about', ('UCE-1213: BO3 xmodels GrayWolf did not export -> the BO7 model proposed for them. '
                              'Input for the `things` step (prop placement); it changes no build by itself. '
                              '"state": substitute_found means the BO7 name was found in asset_hub_bo7_index.json.'))
    maps = doc.setdefault('maps', {})
    entry = maps.setdefault(map_name, {})
    names = load_index() if names is None else names
    quarantined = revalidate_models(doc, map_name, names)
    added = []
    for r in rows:
        if r['state'] != 'substitute_found':
            continue
        if r['bo3_model'] not in entry:
            entry[r['bo3_model']] = {'bo7_model': r['candidate'], 'score': r['candidate_score'],
                                     'evidence': 'asset_hub_bo7_index.json'}
            added.append(r['bo3_model'])
    if (added or quarantined) and not dry:
        os.makedirs(os.path.dirname(os.path.abspath(MODEL_SUBS)), exist_ok=True)
        if os.path.isfile(MODEL_SUBS):
            os.makedirs(BACKUP, exist_ok=True)
            shutil.copy2(MODEL_SUBS, os.path.join(BACKUP, 'own_map_model_subs.%d.json' % time.time_ns()))
        tmp = MODEL_SUBS + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(doc, f, indent=1)
        os.replace(tmp, MODEL_SUBS)
    return {'added': added, 'quarantined': quarantined, 'index_available': bool(names), 'file': MODEL_SUBS, 'dry': dry}


CHANNELS = ('albedo', 'normal', 'roughness', 'occlusion', 'emissive', 'metallic', 'gloss')


def channel_gaps(map_name, images, have):
    """Every picture a USED material's channel names and the export does not contain.

    The albedo path is handled by picture_candidates; this covers the other channels, which matter just as much:
    a door glass with no gloss picture renders flat, and nothing in the report would say why. A candidate must
    carry the SAME channel suffix (`_g` for gloss, `_n` for normal) -- a colour picture in a normal slot is not a
    substitute, it is a different map.
    """
    import json as _json
    sp = DEPS.source_paths(map_name)
    try:
        with open(sp['materials'], encoding='utf-8-sig') as f:
            rows = _json.load(f)['materials']
    except (OSError, ValueError):
        return []
    used = set()
    try:
        j = DEPS.glb_json(sp['glb'])
        used = set(DEPS.used_material_names(j))
    except Exception:
        pass
    by_suffix = {}
    for n in have:
        if '_' in n and n.lower().endswith('.png'):
            by_suffix.setdefault(n.rsplit('_', 1)[-1][:-4], []).append(n)
    out = []
    for m in rows:
        if used and m.get('name') not in used:
            continue
        for ch in CHANNELS:
            slot = m.get(ch)
            rel = (slot or {}).get('path') if isinstance(slot, dict) else None
            if not rel or os.path.basename(rel).startswith('$'):
                continue
            base = os.path.basename(rel)
            if os.path.isfile(os.path.join(sp['export_dir'], 'images', base)):
                continue
            suffix = base.rsplit('_', 1)[-1][:-4] if '_' in base else ''
            pool = by_suffix.get(suffix) or []
            ranked = sorted(((_score('_'.join(_tokens(base)), n.replace('i_', '')), n) for n in pool), reverse=True)
            score, cand = (ranked[0] if ranked else (0.0, None))
            out.append({'material': m.get('name'), 'channel': ch, 'missing_picture': base,
                        'candidate': cand if score >= 2.0 else None, 'candidate_score': round(score, 2),
                        'basis': 'same channel suffix (%s) and closest name' % suffix,
                        'state': 'substitute_found' if cand and score >= 2.0 else 'no_candidate'})
    return out


def covered_by_registration(map_name, model):
    """Is this BO3 model already replaced by something the script registers itself?

    A BO3 vending machine does not need a model substitute: the conversion registers the perk machine with a BO7
    machine model (`bw_kib_mach2`, chosen by the perk itself). The same goes for a BO3 world weapon: the wall-buy
    is registered with a BO7 gun id. Saying "no candidate" for those would be wrong, and inventing a nearby model
    would put a power-up where a door should be. Returns (True, what_covers_it) or (False, None).
    """
    try:
        import bo3_own_map as O
        import bo3_own_map_script as X
    except Exception:
        return False, None
    own = os.path.join(r'E:\zm_bo7_custom_ff\_own', map_name, 'recipe.json')
    try:
        with open(own, encoding='utf-8') as f:
            rec = json.load(f)
    except (OSError, ValueError):
        return False, None
    for p in rec.get('props') or []:
        names = {p.get('model'), p.get('gun')}
        if model not in names:
            continue
        if p.get('kind') == 'perk':
            pk = X.PERK.get(p.get('bo3'))
            if pk:
                return True, 'bw_kib_mach2 registers %s for %s' % (pk[0], model)
        if model.startswith('wpn_'):
            return True, 'bw_kib_wallgun registers a BO7 gun for %s' % model
    if model.startswith(('c_zom_', 'zombie_')):
        return True, 'BO7 supplies its own zombie models; the BO3 zombie model is not converted'
    return False, None


def entity_usage(map_name, model):
    """Which entity classes reference this model. A `script_struct` is script data, not a placed prop."""
    import collections
    try:
        import bo3_whole_map_to_ff as W
        sp = DEPS.source_paths(map_name)
        ents = W.entities(sp['ents'])
    except Exception:
        return collections.Counter()
    return collections.Counter(e.get('classname') for e in ents if e.get('model') == model)


def resolve(map_name, dry=False):
    led = DEPS.dependency_ledger(map_name)
    audit = DEPS.material_audit(map_name)
    rows_p = audit.get('unresolved') or []                 # {'material', 'albedo', 'why'}
    rows_m = [u for u in led['unresolved'] if u['kind'] == 'model']
    pics = picture_candidates(map_name, rows_p)
    sp0 = DEPS.source_paths(map_name)
    images0 = os.path.join(sp0['export_dir'], 'images') if sp0.get('export_dir') else ''
    have0 = [n for n in os.listdir(images0) if n.lower().endswith('.png')] if images0 and os.path.isdir(images0) else []
    for g in channel_gaps(map_name, images0, have0):
        pics.append(g)
    # An entry already in the table IS the decision: report it, never a fresh proposal that the build would ignore.
    try:
        with open(SUBS, encoding='utf-8') as f:
            table = json.load(f)
    except (OSError, ValueError):
        table = {}
    decided = explicit_decisions()
    for p in pics:
        dec = decided.get(p.get('missing_picture') or '')
        if dec:
            p['candidate'] = dec['use']
            p['state'] = 'substitute_found'
            p['basis'] = 'explicit decision by %s: %s' % (dec.get('decided_by', '?'), dec.get('why', ''))
    for p in pics:
        ent = table.get(p.get('missing_picture') or '')
        if isinstance(ent, dict) and ent.get('use'):
            p['candidate'] = ent['use']
            p['state'] = 'substitute_found'
            p['basis'] = 'the substitution table already decides this picture'
    # pictures that are ALREADY substituted are still decisions, and a report must carry them: otherwise the
    # audit counts a stand-in that no record explains.
    have = {r['material'] for r in pics}
    for sub in (audit.get('substitutes') or []):
        if sub['material'] not in have:
            pics.append({'material': sub['material'], 'missing_picture': os.path.basename(sub.get('albedo') or ''),
                         'candidate': sub.get('use'), 'candidate_score': None,
                         'basis': 'an entry already in data/own_map_texture_subs.json',
                         'state': 'substitute_found'})
    names = load_index()
    models = []
    for u in rows_m:
        covered, how = covered_by_registration(map_name, u['item'])
        if not covered:
            use = entity_usage(map_name, u['item'])
            placed = [k for k in use if k in ('script_model', 'script_brushmodel', 'misc_model', 'glass')]
            if use and not placed:
                models.append({'bo3_model': u['item'], 'refs': u.get('refs'), 'candidate': None,
                               'candidate_score': 0.0, 'state': 'not_placed',
                               'basis': 'referenced only by %s (script data); the conversion places no prop for it'
                                        % ', '.join(sorted(use))})
                continue
        if covered:
            models.append({'bo3_model': u['item'], 'refs': u.get('refs'), 'candidate': None, 'candidate_score': 0.0,
                           'state': 'covered_by_registration', 'basis': how})
            continue
        cand, score = best_model(u['item'], names)
        models.append({'bo3_model': u['item'], 'refs': u.get('refs'), 'candidate': cand, 'candidate_score': score,
                       'basis': 'head-noun match in asset_hub_bo7_index.json' if cand else
                                ('ambiguous top score' if score else 'no BO7 name carries its head noun'),
                       'state': 'substitute_found' if cand else 'no_candidate'})
    sp = DEPS.source_paths(map_name)
    maps_dir = os.path.join(sp['export_dir'], 'maps') if sp.get('export_dir') else None
    p_applied = apply_picture_subs(pics, dry=dry, why='UCE-1213 %s' % map_name, source_maps_dir=maps_dir)
    m_applied = apply_model_subs(map_name, models, dry=dry, names=names)
    report = {'schema': 'blackwing.uce.dependency_resolution/1', 'map': map_name,
              'generated': time.strftime('%Y-%m-%dT%H:%M:%S'),
              'pictures': pics, 'models': models,
              'applied': {'pictures': p_applied, 'models': m_applied},
              'counts': {'pictures': len(pics), 'pictures_resolved': sum(r['state'] == 'substitute_found' for r in pics),
                         'models': len(models), 'models_resolved': sum(r['state'] == 'substitute_found' for r in models),
                         'models_covered': sum(r['state'] == 'covered_by_registration' for r in models),
                         'decided': sum(r['state'] != 'no_candidate' for r in pics + models),
                         'no_candidate': sum(r['state'] == 'no_candidate' for r in pics + models)},
              'dry': dry}
    return report


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('map')
    ap.add_argument('--dry', action='store_true')
    ap.add_argument('--out', default=None)
    a = ap.parse_args(argv)
    rep = resolve(a.map, a.dry)
    print(json.dumps(rep['counts'], indent=1))
    for r in rep['pictures']:
        print('  picture %-46s -> %-44s %s (%s)' % (r['material'][:46], r['candidate'], r['candidate_score'], r['state']))
    for r in rep['models']:
        print('  model   %-46s -> %-44s %s (%s)' % (r['bo3_model'][:46], r['candidate'], r['candidate_score'], r['state']))
    if a.out:
        os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
        with open(a.out, 'w', encoding='utf-8') as f:
            json.dump(rep, f, indent=1)
    return 0


if __name__ == '__main__':
    sys.exit(main())
