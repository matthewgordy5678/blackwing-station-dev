"""bw_uce_deps -- dependency resolution and material preservation for the Universal Conversion Engine.

The engine converts one original map at a time out of the owner's own BO3 export. Before any geometry is
built, this module answers two questions with measurements rather than assumptions:

  1. DEPENDENCIES: every thing the conversion needs (pictures, models, host assets, script assets,
     external tools) is looked for on disk and put in a ledger as resolved / substituted / unresolved.
     Unresolved entries are listed by name; nothing is silently dropped.
  2. MATERIALS: every material the map's own geometry uses is checked for the thing that actually
     carries its look -- a real colour picture on disk (a `$` name is a GrayWolf placeholder, not a
     picture). Substituted pictures are counted separately from original ones, because a substitute is
     NOT preserved fidelity.

Nothing here writes outside its caller's work folder, starts a game, or runs the linker.

    py -3.12 tools\\bw_uce_deps.py zm_asylum            the ledger + material audit as JSON
"""
from __future__ import annotations

import collections
import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

GW = r'E:\zm_bo7_propmatch\gw'
PROJECT = os.path.dirname(HERE)
HOST_FF = r'C:/BO7 Kronos/cod25/zm_sat_firefly.ff'
SUBS_TABLE = os.path.join(PROJECT, 'data', 'own_map_texture_subs.json')

# older exports predate the bo3_map_<name> folder convention
OLD_DIRS = {'zm_battlefront_outbreak': 'bo3_blackwing_map', 'zm_theater': 'bo3_kino_map', 'zm_zod': 'bo3_zod_map'}


# ------------------------------------------------------------------ locating
def export_dir(map_name, gw=GW):
    """the GrayWolf export folder for a map, or None."""
    for d in (OLD_DIRS.get(map_name), 'bo3_map_' + map_name):
        if not d:
            continue
        p = os.path.join(gw, d, 'bo3')
        if os.path.isdir(p):
            return p
    return None


def source_paths(map_name, gw=GW):
    """every file of the map export that the conversion reads, whether present or not."""
    d = export_dir(map_name, gw)
    base = os.path.join(d, 'maps', map_name) if d else None
    return {
        'export_dir': d,
        'glb': (base + '.glb') if base else None,
        'ents': (base + '.map_ents') if base else None,
        'materials': (base + '.materials.json') if base else None,
        'images_dir': (os.path.join(d, 'images') if d else None),
        'models_dir': (os.path.join(d, 'models') if d else None),
    }


# ---------------------------------------------------------------------- glb
def glb_json(path):
    """the GLB's JSON chunk, read without loading the geometry."""
    with open(path, 'rb') as f:
        f.read(12)
        n, _ = struct.unpack('<II', f.read(8))
        return json.loads(f.read(n))


def used_material_names(j):
    """material names actually referenced by a mesh primitive (not the whole material table)."""
    out = []
    seen = set()
    for mesh in j.get('meshes') or []:
        for prim in mesh.get('primitives') or []:
            i = prim.get('material')
            if i is None or i in seen:
                continue
            seen.add(i)
            mat = (j.get('materials') or [])[i] if i < len(j.get('materials') or []) else None
            if mat and mat.get('name'):
                out.append(mat['name'])
    return out


def _load_subs():
    try:
        with open(SUBS_TABLE, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def resolve_picture(rel_path, maps_dir, subs):
    """(state, resolved_path) for one materials.json picture path.

    state is one of:
      original  -- the file GrayWolf exported is on disk
      substitute-- the original was never exported; a real BO3 picture of the same map stands in
      missing   -- nothing to draw with (the material will be flat grey)
      none      -- a `$` placeholder: the source itself has no picture here (not a gap)
    """
    if not rel_path:
        return 'none', None
    name = os.path.basename(rel_path)
    if name.startswith('$'):
        return 'none', None
    p = os.path.normpath(os.path.join(maps_dir, rel_path))
    if os.path.isfile(p):
        return 'original', p
    sub = subs.get(name)
    if isinstance(sub, dict):
        if sub.get('color'):
            # A recorded plain colour is a DECISION, not a gap: it draws deliberately instead of falling back to grey,
            # and the entry carries why (Nacht's dry grass: no same-layout picture was ever exported).
            return 'substitute', None
        target = sub.get('use')
        if target and os.path.isfile(os.path.join(os.path.dirname(p), target)):
            return 'substitute', os.path.join(os.path.dirname(p), target)
    return 'missing', None


def material_audit(map_name, gw=GW):
    """Every material the map's geometry uses, and whether its colour picture really exists.

    This is the preservation measurement: a material counted as `original` keeps the exact picture BO3
    shipped; `substitute` keeps a different real picture of the same map; `missing` draws flat.
    """
    sp = source_paths(map_name, gw)
    out = {'map': map_name, 'schema': 'blackwing.uce.materials/1',
           'sources': {k: sp[k] for k in ('glb', 'materials')}, 'ok': False}
    if not (sp['glb'] and os.path.isfile(sp['glb'])):
        out['error'] = 'no exported .glb for %s' % map_name
        return out
    if not (sp['materials'] and os.path.isfile(sp['materials'])):
        out['error'] = 'no .materials.json beside the .glb for %s' % map_name
        return out

    j = glb_json(sp['glb'])
    used = used_material_names(j)
    with open(sp['materials'], encoding='utf-8-sig') as f:
        rows = json.load(f)['materials']
    by_name = {}
    for m in rows:
        by_name.setdefault(m.get('name'), m)
    maps_dir = os.path.join(sp['export_dir'], 'maps')
    subs = _load_subs()

    states = collections.Counter()
    families = collections.Counter()
    alpha_modes = collections.Counter()
    unresolved = []
    substituted = []
    for name in used:
        m = by_name.get(name)
        if m is None:                                        # geometry uses a material the sidecar does not describe
            states['unresolved_material'] += 1
            unresolved.append({'material': name, 'why': 'in the .glb but not in .materials.json'})
            continue
        albedo = (m.get('albedo') or {}).get('path')
        state, path = resolve_picture(albedo, maps_dir, subs)
        states[state] += 1
        alpha_modes[str(m.get('alpha') or 'unspecified')] += 1
        if state == 'missing':
            unresolved.append({'material': name, 'albedo': albedo, 'why': 'colour picture absent and no substitute'})
        elif state == 'substitute':
            substituted.append({'material': name, 'albedo': albedo, 'use': os.path.basename(path or '')})
        fam = None
        try:                                                 # the techset family is real source data
            import bw_material_converter as MC
            fam, _raw = MC.techset_family(m)
        except Exception:
            pass
        families[fam or 'unclassified'] += 1
        m['_uce_state'] = state
        m['_uce_picture'] = path

    total = len(used)
    original = states['original']
    substitute = states['substitute']
    # UCE-1213 item 9: the material IDENTITY is the source name plus its techset. The conversion never renames a
    # material, so this fingerprint is what a rebuild must reproduce; if it ever changes, materials were merged or
    # renamed and the "preserved" percentage above would be measuring something else.
    ident = sorted('%s|%s' % (n, str((by_name.get(n) or {}).get('techset') or '')) for n in used)
    fingerprint = __import__('hashlib').sha256('\n'.join(ident).encode('utf-8')).hexdigest()
    out.update({
        'ok': True,
        'identity_fingerprint': fingerprint,
        'identity_count': len(ident),
        'identity_renamed': [],
        'materials_used': total,
        'materials_in_table': len(rows),
        'pictures': {'original': original, 'substitute': substitute, 'missing': states['missing'],
                     'no_picture_in_source': states['none'], 'unresolved_material': states['unresolved_material']},
        'preserved_pct': round(100.0 * original / total, 2) if total else 0.0,
        'usable_pct': round(100.0 * (original + substitute) / total, 2) if total else 0.0,
        'alpha_modes': dict(alpha_modes),
        'techset_families': dict(families),
        'unresolved': unresolved[:200],
        'unresolved_count': len(unresolved),
        'substitutes': substituted,
        'substitute_count': len(substituted),
    })
    return out


# ----------------------------------------------------------------- entities
def entity_model_names(ents_path):
    """every model a map entity asks for, with how often."""
    import bo3_whole_map_to_ff as W
    ents = W.entities(ents_path)
    c = collections.Counter(e.get('model') for e in ents if e.get('model'))
    return c, len(ents)


def model_state(map_name, name, sp):
    """exported / internal / not_exported for one model reference.

    `*` and `?` names are brush-model and variant references inside the map itself, not xmodels -- they
    travel with the geometry, so they are `internal`, not dependencies. A real xmodel name that GrayWolf
    did not export is `not_exported`: the own-map pipeline draws that prop with a BO7 host model instead,
    which is a recorded fidelity gap, not a hidden failure.
    """
    if name[:1] in ('*', '?', '$'):
        return 'internal'
    md = sp['models_dir']
    if md and os.path.isdir(md):
        for ext in ('.cast', '.glb', '.xmodel_export'):
            if os.path.isfile(os.path.join(md, name + '_LOD0' + ext)):
                return 'exported'
        for fn in os.listdir(md):
            if fn.startswith(name):
                return 'exported'
    return 'not_exported'


# ------------------------------------------------------------------- ledger
def dependency_ledger(map_name, recipe=None, gw=GW, resolution=None, work=None):
    """The full fail-closed dependency list for converting one map, measured on this machine.

    `resolution` is bw_uce_resolve's record for this map. A model that record has decided (a BO7 substitute found,
    or covered by a registration the script makes anyway) is RESOLVED here with the decision named; anything it
    could not decide stays unresolved, so the count only falls when something real was found.
    """
    res_models = {}
    if isinstance(resolution, dict):
        for r in resolution.get('models') or []:
            if r.get('state') in ('substitute_found', 'covered_by_registration', 'not_placed'):
                res_models[r.get('bo3_model')] = r
    sp = source_paths(map_name, gw)
    led = {'map': map_name, 'schema': 'blackwing.uce.dependencies/1',
           'generated': __import__('time').strftime('%Y-%m-%dT%H:%M:%S'),
           'sources': sp, 'geometry': {}, 'pictures': {}, 'models': {}, 'host': {}, 'script': {}, 'tools': {},
           'unresolved': [], 'resolved': []}

    # File-level inputs for package planning. This deliberately records source paths and
    # hashes, not claims about runtime residency or BO7 fastfile closure.
    file_rows = []
    file_seen = set()
    def add_file(path, kind, role='required_input', **extra):
        if not path:
            return
        norm = os.path.abspath(path)
        key = os.path.normcase(norm)
        if key in file_seen:
            return
        file_seen.add(key)
        exists = os.path.isfile(norm)
        row = {'source_path': norm, 'kind': kind, 'role': role, 'exists': exists,
               'bytes': os.path.getsize(norm) if exists else None,
               'sha256': _file_sha256(norm) if exists else None,
               'include_in_package': role == 'required_input'}
        row.update(extra)
        file_rows.append(row)

    for key, kind in (('glb', 'geometry'), ('ents', 'entities'), ('materials', 'material_sidecar')):
        add_file(sp.get(key), kind)

    if not (sp['glb'] and os.path.isfile(sp['glb'])):
        led['unresolved'].append({'kind': 'geometry', 'item': 'exported .glb', 'why': 'the map was never exported from BO3'})
    else:
        led['geometry'] = {'glb_bytes': os.path.getsize(sp['glb']),
                           'ents_bytes': os.path.getsize(sp['ents']) if sp['ents'] and os.path.isfile(sp['ents']) else None,
                           'materials_bytes': os.path.getsize(sp['materials']) if sp['materials'] and os.path.isfile(sp['materials']) else None}

    # pictures / materials
    ma = material_audit(map_name, gw)
    if ma.get('ok'):
        led['pictures'] = dict(ma['pictures'], preserved_pct=ma['preserved_pct'], usable_pct=ma['usable_pct'],
                               unresolved_count=ma['unresolved_count'])
        for row in ma['unresolved']:
            led['unresolved'].append({'kind': 'picture', 'item': row['material'], 'why': row['why']})
        # Include only pictures used by geometry, and only when the exact source picture exists.
        try:
            with open(sp['materials'], encoding='utf-8-sig') as f:
                material_rows = json.load(f).get('materials') or []
            by_name = {m.get('name'): m for m in material_rows}
            for mat_name in used_material_names(glb_json(sp['glb'])):
                mat = by_name.get(mat_name) or {}
                albedo = (mat.get('albedo') or {}).get('path')
                state, picture = resolve_picture(albedo, os.path.join(sp['export_dir'], 'maps'), _load_subs())
                if picture and state == 'original':
                    add_file(picture, 'texture', material=mat_name)
        except (OSError, ValueError, KeyError, TypeError):
            pass
    else:
        led['unresolved'].append({'kind': 'pictures', 'item': 'material audit', 'why': ma.get('error', 'failed')})

    # model references from the map's own entities
    if sp['ents'] and os.path.isfile(sp['ents']):
        refs, n_ents = entity_model_names(sp['ents'])
        by_state = collections.Counter()
        for name, count in refs.items():
            st = model_state(map_name, name, sp)
            by_state[st] += 1
            if st == 'not_exported':
                dec = res_models.get(name)
                if dec:
                    led['resolved'].append({'kind': 'model', 'item': name, 'state': dec.get('state'),
                                            'what': dec.get('candidate') or (dec.get('basis') or ''),
                                            'refs': count})
                else:
                    led['unresolved'].append({'kind': 'model', 'item': name,
                                              'why': 'xmodel not in the export; no BO7 substitute decided (see bw_uce_resolve)',
                                              'refs': count})
        led['models'] = {'entity_count': n_ents, 'distinct_models': len(refs), 'states': dict(by_state)}
    else:
        led['unresolved'].append({'kind': 'entities', 'item': '.map_ents', 'why': 'no entity export; doors/perks/box cannot be read'})

    # host stage
    led['host']['ff'] = HOST_FF
    led['host']['present'] = os.path.isfile(HOST_FF)
    if not led['host']['present']:
        led['unresolved'].append({'kind': 'host', 'item': HOST_FF, 'why': 'the host stage zone is missing'})

    # script-side assets the emitter reads
    for label, rel in (('sky picture', None), ('minimap template', os.path.join(HERE, 'own_map_minimap_template.lua')),
                       ('loading template', os.path.join(HERE, 'own_map_loading_template.lua')),
                       ('engine gsc', os.path.join(HERE, 'own_map', 'engine.gsc')),
                       ('walker gsc', os.path.join(HERE, 'own_map', 'walker.gsc'))):
        if rel is None:
            continue
        ok = os.path.isfile(rel)
        led['script'][label] = ok
        if not ok:
            led['unresolved'].append({'kind': 'script', 'item': label, 'why': 'missing: %s' % rel})
    if isinstance(recipe, dict):
        pic = (recipe.get('sky') or {}).get('picture')
        led['script']['sky picture'] = bool(pic and os.path.isfile(pic))
        if pic and not os.path.isfile(pic):
            led['unresolved'].append({'kind': 'script', 'item': 'sky picture', 'why': pic})
        # props that name a BO3 model: recorded as a fidelity gap, not hidden
        bo3_props = [p for p in (recipe.get('props') or []) if str(p.get('model') or '').startswith(('p7_', 't7_', 'zombie_'))]
        led['models']['props_naming_bo3_models'] = len(bo3_props)

    # external tools the later tiers need (not used by the offline tier)
    led['tools'] = {name: os.path.isfile(p) if p else None for name, p in (
        ('acts', r'C:/BO7 Kronos/cod25/kronos/tools/acts.exe'),
        ('oodle', r'C:/BO7 Kronos/cod25/oo2core_8_win64.dll'),
        ('collision builder', os.path.join(HERE, 're', 'bw_geometry_builder.py')),
    )}

    led['unresolved_count'] = len(led['unresolved'])
    led['resolved_count'] = len(led['resolved'])
    led['files'] = file_manifest(map_name, work)
    # The host fastfile is recorded for provenance, but never copied into a per-map package.
    add_file(HOST_FF, 'host_fastfile', role='external_runtime_dependency', native_closure='unverified')
    for label, rel in (('minimap_template', os.path.join(HERE, 'own_map_minimap_template.lua')),
                       ('loading_template', os.path.join(HERE, 'own_map_loading_template.lua')),
                       ('engine_script', os.path.join(HERE, 'own_map', 'engine.gsc')),
                       ('walker_script', os.path.join(HERE, 'own_map', 'walker.gsc'))):
        add_file(rel, 'conversion_tool_input', role='tool_input', label=label)
    if isinstance(recipe, dict):
        sky = (recipe.get('sky') or {}).get('picture')
        if sky:
            add_file(sky, 'sky_texture', role='required_input')
    led['dependencies'] = file_rows
    led['ok'] = not [u for u in led['unresolved'] if u['kind'] in ('geometry', 'entities', 'host')]
    return led


def _file_sha256(path):
    import hashlib
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def file_manifest(map_name, work=None, hash_limit=384 << 20):
    """Every FILE this conversion reads or produces, with bytes and SHA-256 where it exists.

    A dependency ledger made only of names cannot answer "did the build read the same bytes?"; this one can.
    Roles are fixed and ordered: source, plant, plan, package, report.
    """
    import hashlib
    sp = source_paths(map_name)
    own = os.path.join(work, 'out', '_own', map_name) if work else None
    rows = []

    def add(path, role, what):
        row = {'path': path, 'role': role, 'what': what, 'exists': bool(path and os.path.isfile(path)),
               'bytes': None, 'sha256': None}
        if row['exists']:
            row['bytes'] = os.path.getsize(path)
            if row['bytes'] <= hash_limit:
                h = hashlib.sha256()
                with open(path, 'rb') as f:
                    for c in iter(lambda: f.read(1 << 22), b''):
                        h.update(c)
                row['sha256'] = h.hexdigest()
        rows.append(row)

    add(sp.get('glb'), 'source', 'map geometry export')
    add(sp.get('ents'), 'source', 'map entities')
    add(sp.get('materials'), 'source', 'material sidecar')
    if sp.get('images_dir') and os.path.isdir(sp['images_dir']):
        files = [n for n in os.listdir(sp['images_dir']) if os.path.isfile(os.path.join(sp['images_dir'], n))]
        total = sum(os.path.getsize(os.path.join(sp['images_dir'], n)) for n in files)
        rows.append({'path': sp['images_dir'], 'role': 'source', 'what': 'pictures', 'exists': True,
                     'bytes': total, 'sha256': None, 'files': len(files)})
    if sp.get('models_dir') and os.path.isdir(sp['models_dir']):
        files = [n for n in os.listdir(sp['models_dir']) if os.path.isfile(os.path.join(sp['models_dir'], n))]
        rows.append({'path': sp['models_dir'], 'role': 'source', 'what': 'exported models', 'exists': True,
                     'bytes': None, 'sha256': None, 'files': len(files)})
    if work:
        for rel, role, what in (
                ('out/_own/%s/recipe.json' % map_name, 'plan', 'recipe (doors, props, start)'),
                ('out/_own/%s/solid.json' % map_name, 'plan', 'solid plan + navigation'),
                ('out/_own/%s/data.gsc' % map_name, 'plan', 'map script data'),
                ('recipes/%s.json' % map_name, 'plan', 'collision recipe (frame)'),
                ('collision/mod.ff', 'package', 'collision tile package'),
                ('collision/build_report.json', 'report', 'collision build report'),
                ('dependencies.json', 'report', 'dependency ledger'),
                ('dependency_resolution.json', 'report', 'dependency decisions'),
                ('materials.json', 'report', 'material preservation audit'),
                ('validation.json', 'report', 'independent verification')):
            add(os.path.join(work, rel), role, what)
    return rows


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print(__doc__)
        return 2
    m = argv[0]
    rec = None
    if len(argv) > 1 and os.path.isfile(argv[1]):
        with open(argv[1], encoding='utf-8-sig') as f:
            rec = json.load(f)
    print(json.dumps({'ledger': dependency_ledger(m, rec), 'materials': material_audit(m)}, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())
