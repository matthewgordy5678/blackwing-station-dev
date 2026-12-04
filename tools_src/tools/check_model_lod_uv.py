"""Measure UV collapse directly from serialized Blackwing model buffers."""
import argparse
import os
import sys
from collections import Counter
import json
from pathlib import Path
import numpy as np


def check(bundled, converted):
    rooms = [r['room'] for r in json.loads(bundled.read_text(encoding='utf-8'))['rooms']]
    assert len(set(rooms)) == len(rooms), 'Duplicate input room IDs'
    totals = []  # deep-check patch: sized to each room's LOD count; any count is valid (was hardcoded 4)
    issues = []
    for room in rooms:
        folder = converted / room
        lods = json.loads((folder / 'mesh.json').read_text(encoding='utf-8'))['lods']
        assert [r['lod'] for r in lods] == list(range(len(lods))), room  # deep-check patch: was range(4)
        for l in lods:
            n = l['lod']; data = (folder / l['buffer']).read_bytes()
            while len(totals) <= n:  # deep-check patch: grow the per-LOD totals to fit
                totals.append(Counter())
            c = totals[n]
            c['rooms'] += 1
            views = {(v['surface'], v['attr']): v for v in l['views']}
            for i, surface in enumerate(l['surfaces']):
                def view(attr, count, comp, typ):
                    v = views[i, attr]; dt = np.dtype(typ)
                    assert v['components'] == comp and v['bytes'] == count * comp * dt.itemsize
                    return np.frombuffer(data, dtype=dt, count=count * comp, offset=v['offset']).reshape(count, comp)
                p = view('position', surface['verts'], 3, '<f4').astype('f8')
                uv = view('uv0', surface['verts'], 2, '<f4').astype('f8')
                idx = view('index', surface['tris'] * 3, 1, {'u16': '<u2', 'u32': '<u4'}[surface['index_type']]).reshape(-1, 3)
                assert np.isfinite(p).all() and (not idx.size or idx.max() < len(p))
                xyz, tex = p[idx], uv[idx]
                area3 = np.linalg.norm(np.cross(xyz[:, 1] - xyz[:, 0], xyz[:, 2] - xyz[:, 0]), axis=1) / 2
                ab, ac = tex[:, 1] - tex[:, 0], tex[:, 2] - tex[:, 0]
                area2 = np.abs(ab[:, 0] * ac[:, 1] - ab[:, 1] * ac[:, 0]) / 2
                flat = int(np.count_nonzero((area3 > 1e-6) & (area2 < 1e-10)))
                bad = int(np.count_nonzero(~np.isfinite(uv).all(axis=1)))
                tiled = bool((np.abs(uv) > 16).any())
                c.update(surfaces=1, triangles=len(idx), collapsed_uv_triangles=flat, nonfinite_uv_vertices=bad,
                         surfaces_with_uv_outside_pm16=int(tiled))
                if flat or bad:
                    issues.append(dict(room=room, lod=n, material=surface['material'], surface=i, collapsed=flat, nonfinite=bad))
            assert l['tris'] == sum(s['tris'] for s in l['surfaces'])
    return {'bundle': str(bundled), 'converted': str(converted), 'room_count': len(rooms),
            'method': 'Decode f32 positions and UVs and stored indices; flag 3D area > 1e-6 square inches with UV area < 1e-10, or nonfinite UVs. UVs outside +/-16 are advisory only. Does not test UV flips/distortion or BO7 rendering.',
            'lods': [dict(lod=i, **c) for i, c in enumerate(totals)], 'flagged_surfaces': issues}


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('manifest', type=Path); p.add_argument('converted', type=Path)
    p.add_argument('--summary', action='store_true')
    p.add_argument('--target', choices=['bo7', 'bo3'], default='bo7',
                   help='validation target: bo7 (default) or bo3 (same LOD/UV checks plus '
                        'BO3 emitter-consistency checks)')
    p.add_argument('--bo3-root', default=None,
                   help='BO3 Mod Tools root holding *.gdt files; enables the BO3 GDT check '
                        '(needs --target bo3)')
    p.add_argument('--bo3-xmodel-dir', default=None,
                   help='directory holding <model>.xmodel_export files; without it the BO3 '
                        'xmodel check is skipped, not passed')
    p.add_argument('--fix', action='store_true',
                   help='repair collapsed/non-finite UVs in the converted folder first '
                        '(model_convert_fix.repair_bundle), then re-check')
    a = p.parse_args()
    if a.fix:
        # model_convert_fix (upgrade #5): repair first, then check
        # what is left. Unrepairable triangles are still reported.
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import model_convert_fix as _MCF
        _rep = _MCF.repair_bundle(a.converted)
        print('UV repair: %d tris repaired, %d unrepairable (see uv_repair.json)' % (
            _rep['repaired'], _rep['unrepairable']))
    try:
        result = check(a.manifest, a.converted)
        if not result['room_count']:
            raise ValueError('No room meshes to check')
    except (OSError, ValueError, TypeError, KeyError, IndexError, AssertionError) as exc:
        print(f'LOD UV check: INCOMPLETE ({type(exc).__name__}: {exc})')
        raise SystemExit(2)
    bo3 = None
    if a.target == 'bo3':  # dual-target patch (BO3 dual-target piece 2)
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        try:
            import dual_target_check as _DUAL
        except ImportError:
            print('BO3 check: INCOMPLETE (dual_target_check.py is missing next to check_model_lod_uv.py)')
            raise SystemExit(2)
        if not a.bo3_root and not a.bo3_xmodel_dir:
            print('BO3 check: INCOMPLETE (--target bo3 needs --bo3-root and/or --bo3-xmodel-dir)')
            raise SystemExit(2)
        bo3 = _DUAL.check_lod_uv_bo3(a.manifest, a.converted, a.bo3_root, xmodel_dir=a.bo3_xmodel_dir)
    if a.summary:
        for row in result['lods']:
            print(f"LOD{row['lod']}: {row['triangles']:,} triangles; {row['collapsed_uv_triangles']} collapsed UV triangles; "
                  f"{row['nonfinite_uv_vertices']} non-finite UV vertices; {row['surfaces_with_uv_outside_pm16']} tiled surfaces beyond +/-16 (advisory)")
        for row in result['flagged_surfaces']:
            print(f"WARNING {row['room']} / LOD{row['lod']} / {row['material']} (surface {row['surface']}): "
                  f"{row['collapsed']} collapsed UV triangles, {row['nonfinite']} non-finite UV vertices")
        count = len(result['flagged_surfaces'])
        verdict = f'REVIEW ({count} flagged surfaces)' if count else 'PASS (no collapse or non-finite UVs)'
        print(f"LOD UV check: {verdict}; {result['room_count']} rooms, {len(result['lods'])} LOD(s). Offline only.")
        if bo3 is not None:
            for line in bo3['problems']:
                print(f'BO3 X {line}')
            for line in bo3['warnings']:
                print(f'BO3 ! {line}')
            for line in bo3['notes']:
                print(f'BO3 i {line}')
            bverdict = 'FAIL (%d problem(s))' % len(bo3['problems']) if bo3['problems'] else 'PASS'
            print(f"BO3 check: {bverdict}; GDT {bo3['gdt']['status']}. Offline only.")
    else:
        if bo3 is not None:
            result['bo3'] = bo3
        print(json.dumps(result, indent=2))
    raise SystemExit(1 if result['flagged_surfaces'] or (bo3 and bo3['problems']) else 0)
