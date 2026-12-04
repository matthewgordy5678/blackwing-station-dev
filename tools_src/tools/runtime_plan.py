"""Generate a non-executable registration request for a supported runtime maintainer."""
import argparse
import hashlib
import json
from pathlib import Path
from asset_readiness import audit
from loader_contract import validate_asset_package


def build_plan(folder):
    folder = Path(folder)
    raw = (folder / 'asset-package.json').read_bytes()
    manifest = json.loads(raw)
    report = validate_asset_package(folder, manifest)
    readiness = audit(folder)
    if (folder / 'asset-package.json').read_bytes() != raw:
        raise ValueError('Manifest changed during inspection')
    assets = {a['id']: a for a in manifest['assets']}
    steps = []
    for name in report['registration_order']:
        a = assets[name]
        steps.append({'id': name, 'requested_capability': 'register_' + a['kind'],
                      'dependencies': a.get('dependencies', []), 'files': a['files'],
                      'fidelity': a.get('fidelity', 'unverified_export')})
    return {'schema': 'blackwing_runtime_request/1', 'manifest_sha256': hashlib.sha256(raw).hexdigest(),
            'runtime_ready': False, 'executable': False, 'steps': steps,
            'required_capabilities': sorted({s['requested_capability'] for s in steps}),
            'map_candidates': [s['id'] for s in steps if s['requested_capability'] == 'register_map'],
            'blockers': readiness['blockers'] + [{'reason': 'no_verified_runtime_interface'}],
            'note': 'Requested capabilities are abstract labels, not Kronos API names. Revalidate files before any future runtime use.'}





def verify_plan(folder, saved_plan):
    """Rebuild the offline request and reject stale or edited plans."""
    if not isinstance(saved_plan, dict):
        raise ValueError('Expected a runtime request object')
    current = build_plan(folder)
    if saved_plan != current:
        raise ValueError('Runtime request is stale or modified; regenerate it')
    return {'status': 'verified_offline_only', 'manifest_sha256': current['manifest_sha256'],
            'asset_count': len(current['steps']), 'runtime_ready': False, 'executable': False}


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('folder', type=Path)
    p.add_argument('--verify', type=Path, help='Verify a previously saved runtime request')
    args = p.parse_args()
    result = verify_plan(args.folder, json.loads(args.verify.read_text(encoding='utf-8'))) if args.verify else build_plan(args.folder)
    print(json.dumps(result, indent=2))
