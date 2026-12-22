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


# ---- the window ------------------------------------------------------------------------------------------------------
TILES = (('rooms', 'Rooms'), ('art', 'Textures'), ('nav', 'Zombie floor'), ('script', 'Script slots'), ('entity', 'Live objects'))
WAITING = {'rooms': 'Is every shape file there?', 'art': 'Does every surface have one?', 'nav': 'Does it fit the BO7 paths?',
           'script': 'Do all scripts still fit in?', 'entity': 'Can BO7 hold them all?'}


def facts(r):
    """the five tiles of the window: {key: (kind, large words, small words)}"""
    art, nav, sb, eb = r['source_art'], r['host_navmesh_fit'], r.get('script_budget'), r.get('entity_budget')
    gone, bare = len(art['missing_room_meshes']), len(art['missing_base_colour_bindings'])
    out = {'rooms': ('bad' if gone else 'good', str(art['rooms']), f'{gone} files missing' if gone else 'all shape files are there'),
           'art': ('warn' if bare else 'good', str(art['distinct_base_colour_refs']), f'{bare} surfaces without one' if bare else 'every surface has one')}
    if nav is None:
        out['nav'] = ('warn', '?', 'no BO7 path data for this host')
    else:
        out['nav'] = ('good' if nav['rooms_on'] == nav['rooms'] else 'warn', f"{nav['total']:.0%}", f"{nav['rooms_on']} of {nav['rooms']} rooms fit")
    for key, b, now, cap in (('script', sb, 'total', 'cap'), ('entity', eb, 'peak', 'work_cap')):
        if not b or b.get('status') == 'SKIPPED':
            out[key] = ('warn', '?', 'could not be checked')
        else:
            kind = 'bad' if b['failures'] else 'warn' if b['warnings'] else 'good'
            out[key] = (kind, f'{b[now]} / {b[cap]}', {'bad': 'too many', 'warn': 'nearly full', 'good': 'fits'}[kind])
    return out


def verdict(r):
    """(kind, head, line): one honest sentence about the whole check"""
    fails, art = r.get('readiness_failures') or [], r['source_art']
    gone, bare = len(art['missing_room_meshes']), len(art['missing_base_colour_bindings'])
    if fails:
        return 'bad', 'Not ready: %d %s to fix' % (len(fails), 'thing' if len(fails) == 1 else 'things'), fails[0]
    if gone:
        return 'bad', '%d room %s missing' % (gone, 'file is' if gone == 1 else 'files are'), 'Export the visual bundle again. The report below names every file.'
    if not r['ready']:
        return 'warn', 'Not fully checked', 'One of the limits could not be read, so this is not a pass. The report says why.'
    if bare or r['room_warnings'] or r.get('readiness_warnings'):
        return 'warn', 'It fits, but look at the notes', 'The limits are fine. The report names what is still open. Not tested in BO7.'
    return 'good', 'Ready to build and link', 'Files and limits are fine. How it plays, its light and its walls are only seen in BO7.'


def line_kind(s):
    q = s.strip()
    if q.startswith(('READINESS FAIL', 'Missing room', 'Missing mesh', 'Missing material')) and not q.endswith(': 0') or q.startswith('READY TO BUILD') and q.endswith('NO'):
        return 'bad'
    if q.lower().startswith(('warning', 'readiness warning', 'missing')) and not q.endswith(': 0') or 'SKIPPED' in q:
        return 'warn'
    if q.startswith('READY TO BUILD'):
        return 'good'
    return 'head' if q and q.split('·')[0].isupper() else ''        # the headlines of text() are in capitals


def window(workbench):
    import glob
    import os
    os.environ.pop('BW_UI', None)       # this window exists only in the shared look
    import tkinter as tk
    import bw_ui as U
    U.install('Map Port Readiness')
    import bw_paths
    import bw_port_ui as P

    class Tiles(tk.Canvas):
        """what was looked at: a light, a number, a few words each"""

        def __init__(self, parent):
            super().__init__(parent, height=92, bg=U.BG, highlightthickness=0, bd=0)
            self.look, self.now = U.look_of(self), {}
            self.bind('<Configure>', lambda e: self._bw_draw())

        def set(self, now):
            self.now = now
            self._bw_draw()

        def _bw_draw(self):
            self.delete('all')
            w, L = self.winfo_width(), self.look
            if w < 100:
                return
            pw = (w - 8 * (len(TILES) - 1)) // len(TILES)
            for i, (key, name) in enumerate(TILES):
                kind, big, small = self.now.get(key, ('', '', WAITING[key]))
                x, col = i * (pw + 8), P.COL[kind] if kind else U.FAINT
                self.create_image(x, 0, anchor='nw', image=L.box(pw, 90, 12, U.CARD, U.mix(U.CARD_LINE, col, .5) if kind else U.CARD_LINE))
                self.create_image(x + 18, 18, image=L.ball(9, col))
                self.create_text(x + 32, 18, anchor='w', text=name, fill=U.GOLD_SOFT, font=L.font(9, semi=True))
                if big:
                    self.create_text(x + 14, 44, anchor='w', text=U.fit(big, L.font(16, semi=True), pw - 24), fill='#ffffff', font=L.font(16, semi=True))
                    self.create_text(x + 14, 71, anchor='w', text=U.fit(small, L.font(9), pw - 22), fill=U.DIM, font=L.font(9))
                else:
                    self.create_text(x + 14, 56, anchor='w', text=small, fill=U.DIM, font=L.font(9), width=pw - 24)

    class App:
        def __init__(self, root):
            self.root = root
            root._bw_framed = True      # the page head is the header; no second one above it
            root.title('Map Port Readiness')
            root.geometry('1180x820')
            root.minsize(900, 620)
            self.project, self.bundle, self.result, self.found = tk.StringVar(root), tk.StringVar(root), None, None
            self.f = f = tk.Frame(root, bg=U.BG)
            f.pack(fill='both', expand=True)
            U.PageHead(f, 'Port Readiness', 'Is anything missing before you build the map? This only reads files. BO7 is not started and nothing is changed.').pack(fill='x')
            b = tk.Frame(f, bg=U.BG)
            b.pack(fill='both', expand=True, padx=26, pady=(2, 14))
            self.steps = P.Steps(b, [('project', '1  Pick the map'), ('bundle', '2  Pick its bundle'), ('check', '3  Check it')])
            self.steps.pack(fill='x')
            row = tk.Frame(b, bg=U.BG)
            row.pack(fill='x', pady=(8, 10))
            js = [('JSON', '*.json')]
            self.p_slot = P.Slot(row, 'Map Maker project', self.project, 'The map as Map Maker saved it', types=js, need=True, on_change=self.picked,
                                 start=str(Path(workbench) / 'data' / 'maps'))
            self.b_slot = P.Slot(row, 'Visual bundle', self.bundle, 'Its manifest.json', types=js, need=True, on_change=lambda: setattr(self, 'found', None),
                                 start=bw_paths.map_export())
            for i, s in enumerate((self.p_slot, self.b_slot)):
                s.grid(row=0, column=i, sticky='ew', padx=(0, 5) if i == 0 else (5, 0))
                row.columnconfigure(i, weight=1, uniform='s')
            self.hero = U.Hero(b, 'Check the map', '', self.check, on=False)
            self.hero.pack(fill='x')
            self.said = P.Verdict(b)
            self.said.pack(fill='x', pady=(8, 0))
            self.tiles = Tiles(b)
            self.tiles.pack(fill='x', pady=(8, 8))
            self.out = P.Out(b, 'Report', 'Every missing file, every room and both limits will stand here after the check.', height=5)
            self.out.pack(fill='both', expand=True)
            f.out = self.out
            for v in (self.project, self.bundle):
                v.trace_add('write', lambda *a: self.fresh())
            self.fresh()

        def picked(self):
            """a new project finds its own bundle when it lies where Map Maker puts it"""
            p, b = self.project.get(), self.bundle.get()
            if os.path.isfile(p):
                hit = glob.glob(os.path.join(glob.escape(bw_paths.map_export()), '*', 'visual_bundle', glob.escape(Path(p).stem), 'manifest.json'))
                if hit and (not b or b == self.found):
                    self.found = os.path.normpath(hit[0])
                    self.bundle.set(self.found)
                elif b and b == self.found:       # found for the map before, wrong for this one
                    self.bundle.set('')

        def fresh(self):
            """other files: what was said about the last ones no longer counts"""
            ok = [os.path.isfile(v.get()) for v in (self.project, self.bundle)]
            self.steps.done('project', ok[0])
            self.steps.done('bundle', ok[1])
            self.steps.done('check', False)
            self.steps.at('project' if not ok[0] else 'bundle' if not ok[1] else 'check')
            busy = getattr(self.f, '_bw_job', False)
            self.hero.set('Check the map', 'one moment, the check of the other files ends first' if busy else
                          'reads the files and counts, takes a few seconds' if all(ok) else 'pick both files first', on=all(ok) and not busy)
            self.said.show('')
            self.tiles.set({})
            if self.result or not self.out.clean:
                self.result = None
                self.out.clear()

        def check(self):
            files = self.project.get(), self.bundle.get()
            if not all(files) or getattr(self.f, '_bw_job', False):
                return
            self.fresh()
            self.hero.set('Checking ...', os.path.basename(files[0]), on=False)
            self.said.show('run', 'Reading the map', 'Rooms, textures, the BO7 paths and both limits')
            P.run(self.f, lambda say: report(*files, workbench), lambda r, e: self.finished(files, r, e))

        def finished(self, files, r, e):
            self.hero.set('Check again', 'reads the files and counts, takes a few seconds', on=True)
            if files != (self.project.get(), self.bundle.get()):        # other files were picked meanwhile
                return self.fresh()
            if e is not None:
                known = isinstance(e, (OSError, ValueError, KeyError, TypeError, ImportError))
                self.said.show('bad', 'These files could not be checked', 'One of them is empty, damaged or not a JSON file.' if isinstance(e, (json.JSONDecodeError, UnicodeError)) else
                               str(e) if known and not isinstance(e, KeyError) else 'One of them is not the kind of file that belongs here. The report has the details.')
                return self.out.say('%s: %s\nNothing was changed. The project and the bundle must be of the same map.' % (type(e).__name__, e), 'bad')
            self.result = r
            self.steps.done('check')
            self.said.show(*verdict(r))
            self.tiles.set(facts(r))
            for ln in text(r).split('\n'):
                self.out.say(ln, line_kind(ln))
            self.out.see('1.0')

    root = tk.Tk()
    root.app = App(root)
    root.mainloop()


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
    window(args.workbench)


if __name__ == '__main__':
    main()
