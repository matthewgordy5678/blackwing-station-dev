"""Inspect Blackwing source art and BO7 host-nav coverage without editing either."""
if __name__ == "__main__":  # the shared Blackwing look (tools/bw_ui.py); off with --classic or BW_UI=0
    try:
        import bw_paths
        __file__ = bw_paths.real_file(__file__)     # in an EXE: the project's folder, not the temporary one
        import bw_ui
        bw_ui.install()
    except Exception:  # noqa: BLE001 - the tool also works without it
        pass
import argparse
from collections import Counter
import json
from pathlib import Path
import sys


def read_json(path):
    return Path(path).read_text(encoding='utf-8-sig')


def local_file(root, name):
    if not isinstance(name, str) or not name:
        return False
    root = root.resolve()
    candidate = (root / name).resolve()
    return candidate.is_relative_to(root) and candidate.is_file()


def script_budget(kronos=None, candidate=None):
    """12-01 (Muse's port_readiness_budgets idea): the REAL 64-script slot count (map_script_budget.real_count = what
    map_import's bundle prints). Never raises: a meter that can't run is SKIPPED, never a pass."""
    try:
        import map_script_budget as msb
        r = msb.real_count(kronos, candidate)
    except Exception as exc:  # noqa: BLE001
        return {'status': 'SKIPPED', 'failures': [], 'warnings': [], 'note': f'script budget not checked: {exc}'}
    fails = [f"{r['total']} scripts would load, over the {r['cap']}-script cap; dropped: {', '.join(r['dropped'][:8])}"] \
        if r['status'] == 'OVER' else []
    warns = [f"script slots {r['total']}/{r['cap']}: only {r['headroom']} free; one more bundle part drops a script"] \
        if not fails and r['headroom'] <= 2 else []
    return dict(r, failures=fails, warnings=warns, note=r['source'])


def entity_budget(project, cell=128.0):
    """12-01: per-cell live entity load (budget_heatmap.compute). Peak over the work cap, or a room that alone exceeds
    it next to the fixed load (never streams in), = readiness failure. SKIPPED when the meter can't run."""
    try:
        import budget_heatmap as bh
        res = bh.compute(project, cell=cell)
    except Exception as exc:  # noqa: BLE001
        return {'status': 'SKIPPED', 'failures': [], 'warnings': [], 'note': f'entity budget not checked: {exc}'}
    lim = res['limits']
    fails, warns = [], []
    if res['peak'] > lim['work_cap']:
        fails.append(f"entity peak {res['peak']} over the work cap {lim['work_cap']} (hard cap {lim['hard_cap']}) "
                     f"at {res['worst'][0]['room'] if res['worst'] else '?'}")
    fails += [n for n in res.get('notes', []) if 'alone exceed' in n]
    if res['counts'].get('yellow'):
        warns.append(f"{res['counts']['yellow']} cell(s) yellow (over the green max {lim['green_max']}: zombie margin eaten)")
    return {'status': 'OVER' if fails else 'OK', 'peak': res['peak'], 'work_cap': lim['work_cap'],
            'hard_cap': lim['hard_cap'], 'fixed': res['fixed']['total'], 'counts': res['counts'],
            'worst': [{'room': w['room'], 'live': w['live']} for w in res['worst'][:5]],
            'failures': fails, 'warnings': warns, 'note': 'budget_heatmap.compute (fixed + streamed tiles + look-alike)'}


def inspect(project, manifest, folder, fit, budgets=None):
    """budgets: {'script': script_budget(), 'entity': entity_budget(project)} or None (reported as NOT checked)."""
    if manifest.get('format') != 'blackwing_visual_bundle' or manifest.get('version') != 1:
        raise ValueError('Choose a version 1 Map Maker visual bundle manifest.')
    if manifest.get('project') != project['map'] or manifest.get('host') != project['bo7map']:
        raise ValueError('Visual bundle belongs to a different project or host map.')
    for field in ('anchor_bo3', 'anchor_bo7', 'yaw'):
        if project.get(field) != manifest.get(field):
            raise ValueError(f'The project and bundle disagree on {field}. Export a fresh visual bundle.')
    rooms = manifest['rooms']
    pm = Counter(r['id'] for r in project['rooms'])
    bm = Counter(r['room'] for r in rooms)
    room_warnings = []
    for label, counts in (('Project', pm), ('Bundle', bm)):
        room_warnings.extend(f'{label} repeats room ID {rid} ({count} entries).'
                             for rid, count in counts.items() if count > 1)
    for label, ids in (('Project only', pm.keys() - bm.keys()), ('Bundle only', bm.keys() - pm.keys())):
        if ids:
            room_warnings.append(f'{label} room IDs: {", ".join(sorted(ids))}.')
    missing_meshes = []
    missing_colours = []
    declared = set()
    normals = 0
    uses = 0
    triangles = 0
    for room in rooms:
        rid = room['room']
        mesh = room.get('mesh') or {}
        if not local_file(folder, mesh.get('file')):
            missing_meshes.append({'room': rid, 'file': mesh.get('file')})
        if not local_file(folder, mesh.get('mtl')):
            missing_meshes.append({'room': rid, 'file': mesh.get('mtl'), 'kind': 'material library'})
        triangles += room['triangles']
        for m in room['materials']:
            uses += 1
            ref = m.get('colour_map')
            if ref:
                declared.add(ref)
            if not local_file(folder / 'textures', ref):
                missing_colours.append({'room': rid, 'material': m['name'], 'file': ref})
            if local_file(folder / 'textures', m.get('normal_map')):
                normals += 1
    sb, eb = (budgets or {}).get('script'), (budgets or {}).get('entity')
    fails = [f for b in (sb, eb) if b for f in b.get('failures') or []]
    warns = [w for b in (sb, eb) if b for w in b.get('warnings') or []]
    return {
        'project': project['map'], 'title': project.get('title', project['map']), 'host': project['bo7map'],
        'script_budget': sb, 'entity_budget': eb, 'readiness_failures': fails, 'readiness_warnings': warns,
        'ready': not fails and bool(sb) and bool(eb) and 'SKIPPED' not in (sb.get('status'), eb.get('status')),
        'source_art': {'rooms': len(rooms), 'triangles_reported_by_bundle': triangles,
                       'material_bindings': uses, 'distinct_base_colour_refs': len(declared),
                       'missing_room_meshes': missing_meshes, 'missing_base_colour_bindings': missing_colours,
                       'normal_maps_present_bindings': normals,
                       'scope': 'File presence only. No separate prop-placement or collision audit; no native asset registration.'},
        'terrain': 'The room mesh may contain ground art. Dedicated terrain layers and collision are not verified.',
        'lighting_fog_skybox': 'Not verified by the visual bundle. Requires separate source-world data and a supported runtime path.',
        'host_navmesh_fit': fit, 'room_warnings': room_warnings,
        'navmesh_scope': 'Sampled fit against the existing BO7 host probe, not new walkable terrain or proof of zombie traversal.',
        'bo7_runtime': 'Not tested. Native world art and new navigation need a verified loading workflow.'
    }


def report(project_path, bundle_path, workbench):
    tools = Path(workbench).resolve() / 'tools'
    sys.path.insert(0, str(tools))
    try:
        import map_maker_core as core
        project = core.load_project(str(Path(project_path).resolve()))
        bundle = Path(bundle_path).resolve()
        manifest = json.loads(read_json(bundle))
        # Check alignment before spending time scoring the host probe.
        budgets = {'script': script_budget(), 'entity': entity_budget(project)}
        result = inspect(project, manifest, bundle.parent, None, budgets=budgets)
        result['host_navmesh_fit'] = core.fit_score(project, project['anchor_bo7'], project.get('yaw', 0))
        return result
    finally:
        sys.path.remove(str(tools))


def text(r):
    art = r['source_art']
    nav = r['host_navmesh_fit']
    lines = [r['title'], f"BO7 host: {r['host']}", '', 'SOURCE ART · offline only',
             f"{art['rooms']} rooms · {art['triangles_reported_by_bundle']:,} triangles (bundle count)",
             f"{art['material_bindings']} bindings · {art['distinct_base_colour_refs']} distinct base-colour references",
             f"Missing room geometry or material-library files: {len(art['missing_room_meshes'])}",
             f"Missing base-colour bindings: {len(art['missing_base_colour_bindings'])}",
             f"Bindings with an exported normal map: {art['normal_maps_present_bindings']}", art['scope']]
    for row in art['missing_room_meshes']:
        lines.append(f"  Missing {row.get('kind', 'mesh')}: {row['room']} · {row['file'] or 'no reference'}")
    for row in art['missing_base_colour_bindings']:
        lines.append(f"  Missing colour: {row['room']} · {row['material']} · {row['file'] or 'no reference'}")
    lines += ['', 'TERRAIN / WORLD SETTINGS', r['terrain'], r['lighting_fog_skybox'], '', 'ZOMBIE NAVIGATION', r['navmesh_scope']]
    lines.extend(f'Warning: {warning}' for warning in r['room_warnings'])
    if nav is None:
        lines.append('No host probe available; coverage is unknown.')
    else:
        lines.append(f"Overall sampled fit: {nav['total']:.1%} · start room: {nav['start']:.1%}")
        if any(w.startswith('Project repeats') for w in r['room_warnings']):
            lines.append('Per-room breakdown withheld: the host checker merges duplicate room IDs.')
        else:
            lines.append(f"Rooms at or above 50% fit: {nav['rooms_on']}/{nav['rooms']}")
            lines += [f'  {room}: {score:.1%} fit' for room, score in sorted(nav['per_room'].items(), key=lambda t: (t[1], t[0]))]
    lines += ['', 'SCRIPT + ENTITY BUDGETS']
    sb, eb = r.get('script_budget'), r.get('entity_budget')
    if sb is None and eb is None:
        lines.append('Not checked (no budgets given) - this is NOT a pass.')
    if sb is not None:
        lines.append('Script slots: SKIPPED - ' + sb['note'] if sb['status'] == 'SKIPPED' else
                     f"Script slots: {sb['total']} of {sb['cap']} (real slot count, headroom {sb['headroom']:+d}) [{sb['status']}]")
    if eb is not None:
        lines.append('Entity budget: SKIPPED - ' + eb['note'] if eb['status'] == 'SKIPPED' else
                     f"Entity budget: peak {eb['peak']} / work cap {eb['work_cap']} / hard cap {eb['hard_cap']}, "
                     f"fixed {eb['fixed']}, cells {eb['counts']} [{eb['status']}]")
    lines += ['READINESS FAIL: ' + f for f in r.get('readiness_failures') or []]
    lines += ['readiness warning: ' + w for w in r.get('readiness_warnings') or []]
    if 'ready' in r:
        lines.append('READY TO BUILD + LINK: ' + ('yes' if r['ready'] else 'NO'))
    return '\n'.join(lines + ['', 'BO7 RUNTIME', r['bo7_runtime']])


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('project', nargs='?')
    ap.add_argument('bundle_manifest', nargs='?')
    ap.add_argument('--workbench', type=Path, default=Path(__file__).resolve().parent.parent)
    ap.add_argument('--json', action='store_true')
    args = ap.parse_args()
    if args.project and args.bundle_manifest:
        result = report(args.project, args.bundle_manifest, args.workbench)
        print(json.dumps(result, indent=2) if args.json else text(result))
        return
    if args.project or args.bundle_manifest:
        ap.error('Provide both the project and bundle manifest, or neither for the GUI.')
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
    from tkinter.scrolledtext import ScrolledText
    root = tk.Tk()
    root.title('Map Port Readiness')
    root.geometry('800x590')
    frame = ttk.Frame(root, padding=16)
    frame.pack(fill='both', expand=True)
    ttk.Label(frame, text='Check source assets and host navmesh without loading BO7.').pack(anchor='w')
    output = ScrolledText(frame, wrap='word', state='disabled', padx=12, pady=12)
    def choose():
        project = filedialog.askopenfilename(parent=root, title='Select a Map Maker project',
                                            initialdir=args.workbench / 'data' / 'maps', filetypes=[('JSON', '*.json')])
        if not project:
            return
        bundle = filedialog.askopenfilename(parent=root, title='Select the visual bundle manifest.json',
                                           filetypes=[('JSON', '*.json')])
        if not bundle:
            return
        try:
            content = text(report(project, bundle, args.workbench))
        except (OSError, ValueError, KeyError, TypeError, ImportError) as exc:
            messagebox.showerror('Map Port Readiness', str(exc), parent=root)
            return
        output.configure(state='normal')
        output.delete('1.0', 'end')
        output.insert('1.0', content)
        output.configure(state='disabled')
    ttk.Button(frame, text='Check project and visual bundle…', command=choose).pack(anchor='w', pady=12)
    output.pack(fill='both', expand=True)
    root.mainloop()


if __name__ == '__main__':
    main()
