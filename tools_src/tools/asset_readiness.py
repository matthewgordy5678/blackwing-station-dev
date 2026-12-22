"""Offline dependency and capability audit; never invokes a game loader."""
import json
from pathlib import Path
from loader_contract import validate_asset_package
from asset_inventory import summarize

REQUIREMENTS = {
 'character': {'model','skeleton','material','texture','animation'},
 'zombie': {'model','skeleton','animation','script'},
 'weapon': {'model','material','texture','animation','audio'},
 'map': {'model','material','texture','collision','navigation'},
 'vehicle': {'model','collision','animation','script'},
 'perk': {'model','script','ui'},
}

def inspect_models(folder, manifest):
    """Inspect declared Blackwing model bundles; unknown formats remain unverified."""
    from model_bundle_deep_check import check_dir
    results = []
    for a in manifest['assets']:
        if a['kind'] != 'model':
            continue
        indexes = [folder / f['path'] for f in a['files'] if Path(f['path']).name == 'index.json']
        if not indexes:
            results.append({'id': a['id'], 'status': 'unverified_format'})
            continue
        for index in indexes:
            try:
                doc = json.loads(index.read_text(encoding='utf-8'))
                if doc.get('format') != 'bw_model_index':
                    results.append({'id': a['id'], 'status': 'unverified_format'})
                    continue
                root = index.parent.resolve()
                # Validate every reference before the existing decoder opens files.
                declared = {(folder / f['path']).resolve() for asset in manifest['assets'] for f in asset['files']}
                def checked(base, ref):
                    if not isinstance(ref, str) or not ref or '\\' in ref or ':' in ref or Path(ref).is_absolute() or '..' in Path(ref).parts:
                        raise ValueError('Unsafe bundle reference')
                    path = (base / ref).resolve()
                    if not path.is_relative_to(root) or path not in declared:
                        raise ValueError('Undeclared or unsafe bundle reference: ' + ref)
                    return path
                for row in doc.get('models', []):
                    room = row['room']
                    mesh_path = checked(root, room + '/mesh.json')
                    mat_path = checked(root, room + '/material.json')
                    checked(root, room + '/collision.json')
                    mesh = json.loads(mesh_path.read_text(encoding='utf-8'))
                    for i, lod in enumerate(mesh.get('lods', [])):
                        checked(mesh_path.parent, lod.get('buffer') or f'lod{i}.bin')
                    mat = json.loads(mat_path.read_text(encoding='utf-8'))
                    for m in mat.get('materials', []):
                        for t in list((m.get('textures') or {}).values()) + list((m.get('extra_slots') or {}).values()):
                            if isinstance(t, str):
                                checked(root, t)
                            elif isinstance(t, dict):
                                for key in ('png', 'dds'):
                                    if t.get(key): checked(root, t[key])
                report = check_dir(str(root))
                status = 'failed' if report['bad'] or not report['summary']['models_total'] else 'passed_offline'
                results.append({'id': a['id'], 'status': status, 'report': report})
            except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError, OverflowError) as exc:
                results.append({'id': a['id'], 'status': 'failed', 'error': str(exc)})
    return results


def audit(folder, contract=None):
    folder = Path(folder)
    manifest = json.loads((folder/'asset-package.json').read_text(encoding='utf-8'))
    report = validate_asset_package(folder, manifest)
    assets = {a['id']:a for a in manifest['assets']}
    closure = {}
    for name in report['registration_order']:
        a = assets[name]
        deps = set(a.get('dependencies', []))
        for dep in a.get('dependencies', []):
            deps.update(closure[dep])
        closure[name] = deps
    features = set((contract or {}).get('features', []))
    rows = []
    blockers = []
    for name,a in assets.items():
        kinds = {assets[d]['kind'] for d in closure[name]}
        missing = sorted(REQUIREMENTS.get(a['kind'],set()) - kinds)
        substituted = sorted(d for d in closure[name] | {name} if assets[d].get('fidelity') == 'stock_substitution')
        if missing: blockers.append({'id': name, 'reason': 'missing_dependency_categories', 'details': missing})
        if a['kind'] not in REQUIREMENTS: blockers.append({'id': name, 'reason': 'unknown_asset_kind', 'details': [a['kind']]})
        if substituted: blockers.append({'id': name, 'reason': 'stock_substitution', 'details': substituted})
        rows.append({'id':name,'kind':a['kind'],'missing_dependency_categories':missing,
                     'fidelity':a.get('fidelity','unverified_export'),
                     'declared_runtime_capability': 'register_'+a['kind'] in features,
                     'native_format_verified':False, 'stock_substitutions':substituted,
                     'dependency_categories_complete':not missing})
    quality = inspect_models(folder, manifest)
    quality_blockers = [dict(id=r['id'], reason='model_quality_'+r['status']) for r in quality if r['status'] != 'passed_offline']
    return dict(report, assets=rows, blockers=blockers + quality_blockers,
                inventory=summarize(manifest),
                model_quality=quality, model_quality_passed=bool(quality) and not quality_blockers,
                dependency_audit_passed=not blockers, declaration_verified=False,
                runtime_ready=False, original_asset_verified=False,
                note='Dependency categories are conservative review hints, not proof of conversion. Capability declarations are not executable interfaces.')
