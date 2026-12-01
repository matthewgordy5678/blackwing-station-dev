"""Offline map-port inventory. No files are modified and BO7 is not opened."""
from collections import Counter, defaultdict
import json
from math import isfinite
from pathlib import Path


GROUPS = ('props', 'perks', 'buys', 'doors', 'zombie_spawns', 'player_spawns', 'pads')
MODEL_KEYS = ('bo3_model', 'source_model')
GATES = (
    ('Native world assets', 'BLOCKED', 'No verified BO7 package writer and supported world-model/material loader.'),
    ('Terrain / collision', 'UNVERIFIED', 'Room mesh can contain ground art; native terrain and collision are separate. Test one floor and wall.'),
    ('Lighting / fog / skybox', 'UNVERIFIED', 'Source settings and BO7 reproduction are not covered by this export.'),
    ('Zombie navigation', 'HOST ONLY', 'Any nav fit below describes host probe samples, not imported navmesh or zombie traversal.'),
)


def audit(project, bundle=None, asset_lookup=None):
    counts = Counter(r['id'] for r in project.get('rooms', []))
    duplicate_rooms = {r: n for r, n in sorted(counts.items()) if n > 1}
    models = defaultdict(list)
    missing_links, room_issues, invalid_positions, fallback_models = [], [], [], []
    groups = {}
    for group in GROUPS:
        entries = project.get(group, [])
        groups[group] = len(entries)
        for i, p in enumerate(entries, 1):
            label = f"{group}/{p.get('id') or '#' + str(i)}"
            room = p.get('room')
            if room and counts[room] != 1:
                room_issues.append((label, room, 'ambiguous room ID' if counts[room] else 'unknown room ID'))
            pos = p.get('pos')
            if group in ('props', 'perks', 'buys') and not (isinstance(pos, (tuple, list)) and len(pos) == 3
                    and all(type(v) in (int, float) and isfinite(v) for v in pos)):
                invalid_positions.append(label)
            name = next((p[k].strip() for k in MODEL_KEYS if isinstance(p.get(k), str) and p[k].strip()), '')
            if name:
                models[name].append(label)
                if group == 'props' and not p.get('bo7_model'):
                    fallback_models.append(label)
            elif group in ('props', 'perks', 'buys'):
                missing_links.append((label, 'no explicit source model in project (may be stock or gameplay-only)'))
    sources = {}
    for name, labels in sorted(models.items()):
        files = [p for p in asset_lookup(name) if p.get('kind') == 'model' and p.get('path') and Path(p['path']).is_file()] if asset_lookup else []
        candidates = sorted({str(Path(p['path']).resolve()) for p in files})
        sources[name] = {'placements': labels, 'candidates': candidates,
                         'status': 'not scanned' if asset_lookup is None else 'file not found in scanned folder' if not candidates
                         else 'filename candidate only' if len(candidates) == 1 else 'multiple filename candidates'}
    return {'project': project.get('map'), 'host': project.get('bo7map'), 'rooms': sum(counts.values()),
            'duplicate_rooms': duplicate_rooms, 'placements': groups, 'room_issues': room_issues,
            'invalid_positions': invalid_positions, 'no_explicit_source_models': missing_links,
            'props_without_explicit_bo7_model': fallback_models,
            'source_models': sources, 'bundle_check': bundle, 'runtime_gates': GATES}


def text(result):
    r = result
    lines = ['FULL MAP PORT PREFLIGHT (OFFLINE)', f"Project: {r['project']} | Host: {r['host']}",
             f"{r['rooms']} room entries | " + ' | '.join(f'{k}: {v}' for k, v in r['placements'].items()), '',
             'PLACEMENTS AND SOURCE MODELS',
             f"Duplicate room IDs: {len(r['duplicate_rooms'])} | Room reference warnings: {len(r['room_issues'])} | Invalid positions: {len(r['invalid_positions'])}",
             f"Distinct explicit source models: {len(r['source_models'])} | Placements without explicit source model: {len(r['no_explicit_source_models'])}",
             f"Source props without an explicit BO7 model: {len(r['props_without_explicit_bo7_model'])} (may resolve through stand-in rules).",
             'A filename match does not verify a model’s materials or prove it is present in the combined room mesh.']
    lines += [f'WARNING duplicate room: {name} ({n} entries)' for name, n in r['duplicate_rooms'].items()]
    lines += [f'WARNING {label}: {room} ({why})' for label, room, why in r['room_issues']]
    lines += [f'WARNING invalid position: {label}' for label in r['invalid_positions']]
    lines += [f'REVIEW {label}: {why}' for label, why in r['no_explicit_source_models']]
    for name, info in r['source_models'].items():
        lines.append(f"{name}: {info['status']} · {', '.join(info['placements'])}")
        lines.extend(f'  {path}' for path in info['candidates'])
    lines += ['', 'ROOM MESHES AND MATERIALS']
    if r['bundle_check'] is None:
        lines.append('No visual bundle checked. Run 3D Export or select a matching manifest to validate room textures.')
    else:
        art = r['bundle_check']['source_art']
        lines.append(f"{art['rooms']} exported rooms | {art['distinct_base_colour_refs']} distinct base-color references | "
                     f"{len(art['missing_room_meshes'])} missing mesh/MTL files | {len(art['missing_base_colour_bindings'])} missing base-color links/files")
        for k in ('missing_room_meshes', 'missing_base_colour_bindings'):
            lines.extend(f"WARNING {row['room']} / {row.get('material',row.get('kind','mesh'))}: {row.get('file') or 'no reference'}" for row in art[k])
        lines.extend(f'WARNING {w}' for w in r['bundle_check']['room_warnings'])
        fit = r['bundle_check']['host_navmesh_fit']
        lines.append(f"Host probe sampled fit: {fit['total']:.1%} overall; {fit['start']:.1%} in start room" if fit else 'Host probe fit unavailable.')
    lines += ['', 'IN-GAME GATES (NOT PASSED BY THIS CHECK)']
    lines += [f'{state} — {name}: {reason}' for name, state, reason in r['runtime_gates']]
    return '\n'.join(lines)


def audit_manifest(project, path, fit=None, asset_lookup=None):
    # Reuse the Studio readiness checker rather than inventing a second bundle schema.
    from runpy import run_path
    path = Path(path)
    inspect = run_path(str(Path(__file__).with_name('map_port_readiness.pyw')))['inspect']
    bundle = inspect(project, json.loads(path.read_text(encoding='utf-8-sig')), path.parent, fit)
    return audit(project, bundle, asset_lookup)
