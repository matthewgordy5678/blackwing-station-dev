"""Prototype the import/register boundary without opening or modifying BO7."""
import argparse
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from typing import Protocol

from prepare_handoff import EXPECTED, inspect_glb


@dataclass(frozen=True)
class WorldProp:
    name: str
    glb: bytes
    # (material slot, source PNG name, SHA-256)
    materials: tuple[tuple[str, str, str], ...]


class WorldRegistry(Protocol):
    def register_new(self, prop: WorldProp) -> None:
        """Publish mesh and materials together, or raise; never replace an existing name."""


class OfflineRegistry:
    def __init__(self):
        self.props: dict[str, WorldProp] = {}

    def register_new(self, prop: WorldProp) -> None:
        if prop.name in self.props:
            raise ValueError(f'Asset name already registered: {prop.name}')
        self.props[prop.name] = prop


def load_handoff(folder: Path, registry: WorldRegistry) -> WorldProp:
    receipt = json.loads((folder / 'loader-handoff.json').read_text(encoding='utf-8'))
    if not isinstance(receipt, dict):
        raise ValueError('Handoff receipt must be a JSON object')
    if (receipt.get('output_kind'), receipt.get('requested_model_name')) != ('maintainer_input_not_a_bo7_package', 'bw_barrel'):
        raise ValueError('Expected the offline Harvest barrel handoff')
    src = receipt.get('input')
    if not isinstance(src, dict):
        raise ValueError('Handoff receipt has no input inventory')
    materials = src.get('materials')
    if not isinstance(materials, dict):
        raise ValueError('Handoff receipt has no material inventory')
    if src.get('file') != 'bw_barrel.source.glb' or src.get('triangles') != 512 or set(materials) != set(EXPECTED):
        raise ValueError('Unexpected Harvest input inventory')
    data = (folder / 'bw_barrel.source.glb').read_bytes()
    if hashlib.sha256(data).hexdigest() != src.get('sha256'):
        raise ValueError('GLB checksum mismatch')
    # Re-derive the image hashes from the GLB; do not trust editable receipt bindings.
    slots = inspect_glb(data)
    if slots != src['materials']:
        raise ValueError('Material bindings in receipt do not match GLB')
    prop = WorldProp('bw_barrel', data, tuple((name, slot['base_colour'], slot['png_sha256']) for name, slot in slots.items()))
    registry.register_new(prop)
    return prop


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('handoff', type=Path)
    args = p.parse_args()
    registry = OfflineRegistry()
    prop = load_handoff(args.handoff, registry)
    print(json.dumps({'status': 'registered_offline_only', 'name': prop.name, 'materials': prop.materials,
                      'bo7_backend': 'not implemented; no verified runtime registration interface'}, indent=2))



# Shared offline asset registry. Existing barrel trial API remains unchanged.
ASSET_KINDS = frozenset({'map', 'model', 'material', 'texture', 'collision',
    'navigation', 'character', 'skeleton', 'animation', 'weapon', 'zombie',
    'audio', 'effect', 'ui', 'script', 'vehicle', 'perk', 'prop'})


def validate_asset_package(folder: Path, manifest: dict | None = None) -> dict:
    """Validate a portable manifest; never register assets in the game."""
    import re
    folder = Path(folder).resolve()
    if manifest is None:
        manifest = json.loads((folder / 'asset-package.json').read_text(encoding='utf-8'))
    if manifest.get('schema') != 'blackwing_asset_package/1':
        raise ValueError('Unsupported asset package schema')
    assets = manifest.get('assets')
    if not isinstance(assets, list) or not assets:
        raise ValueError('Empty asset inventory')
    inventory = {}
    for asset in assets:
        name = asset['id']
        if not isinstance(name, str) or not re.fullmatch(r'[a-zA-Z0-9_.:-]+', name) or name in inventory:
            raise ValueError(f'Invalid or duplicate asset ID: {name}')
        if asset['kind'] not in ASSET_KINDS:
            raise ValueError(f'Unsupported asset kind: {asset["kind"]}')
        files = asset['files']
        if not isinstance(files, list) or not files:
            raise ValueError(f'No source files: {name}')
        for entry in files:
            relative = entry['path']
            if not isinstance(relative, str) or '\\' in relative or ':' in relative or any(p in ('', '.', '..') for p in relative.split('/')):
                raise ValueError(f'Unsafe asset path: {relative}')
            path = (folder / relative).resolve()
            if not path.is_relative_to(folder) or not path.is_file():
                raise ValueError(f'Missing or unsafe asset file: {relative}')
            digest = hashlib.sha256()
            with path.open('rb') as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                    digest.update(chunk)
            if digest.hexdigest() != entry['sha256'] or path.stat().st_size != entry['bytes']:
                raise ValueError(f'Asset integrity mismatch: {relative}')
        deps = asset.get('dependencies', [])
        if not isinstance(deps, list) or any(not isinstance(d, str) for d in deps):
            raise ValueError(f'Invalid dependencies: {name}')
        inventory[name] = asset
    from graphlib import TopologicalSorter
    graph = {name: asset.get('dependencies', []) for name, asset in inventory.items()}
    for name, deps in graph.items():
        if set(deps) - inventory.keys():
            raise ValueError(f'Missing dependencies for {name}: {set(deps) - inventory.keys()}')
    order = list(TopologicalSorter(graph).static_order())
    return {'status': 'validated_offline_only', 'registration_order': order,
            'asset_count': len(order), 'runtime_ready': False,
            'runtime_blocker': 'No verified supported BO7 asset registration interface'}

def build_asset_package(folder: Path, specification: dict) -> dict:
    """Build a manifest from explicit converter output paths, atomically on success."""
    import tempfile
    import os
    folder = Path(folder).resolve()
    if not isinstance(specification, dict) or not isinstance(specification.get('assets'), list) or not specification['assets']:
        raise ValueError('Asset specification must contain a non-empty assets list')
    assets = []
    for item in specification['assets']:
        if not isinstance(item, dict) or not isinstance(item.get('files'), list) or not item['files']:
            raise ValueError('Each asset specification needs a non-empty files list')
        asset = dict(item)
        entries = []
        for relative in item['files']:
            if not isinstance(relative, str) or '\\' in relative or ':' in relative or any(p in ('', '.', '..') for p in relative.split('/')) or relative == 'asset-package.json':
                raise ValueError(f'Unsafe source path: {relative}')
            path = (folder / relative).resolve()
            if not path.is_relative_to(folder) or not path.is_file():
                raise ValueError(f'Missing or unsafe source: {relative}')
            digest = hashlib.sha256()
            size = 0
            with path.open('rb') as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                    digest.update(chunk)
                    size += len(chunk)
            entries.append({'path': relative, 'bytes': size, 'sha256': digest.hexdigest()})
        asset['files'] = entries
        assets.append(asset)
    manifest = {'schema': 'blackwing_asset_package/1', 'assets': assets}
    report = validate_asset_package(folder, manifest)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=folder, delete=False) as stream:
            temp = Path(stream.name)
            json.dump(manifest, stream, indent=2)
        os.replace(temp, folder / 'asset-package.json')
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
    return report


def package_port_export(folder: Path, report: dict) -> dict:
    """Adapt Cross-Game Porter output; mapped exports are never native assets."""
    folder = Path(folder)
    source = json.loads((folder / 'asset_manifest.json').read_text(encoding='utf-8'))
    if source.get('format') != 'blackwing_asset_manifest' or source.get('version') != 1:
        raise ValueError('Unsupported exporter manifest')
    kind = source['kind']
    if kind not in ('character', 'weapon', 'map'):
        raise ValueError('Unsupported port kind')
    paths = [entry['file'].replace('\\', '/') for entry in source['outputs']]
    paths = list(dict.fromkeys(paths + ['asset_manifest.json', 'port_report.json']))
    mode = report.get('target_mode')
    fidelity = 'stock_substitution' if report.get('result') == 'mapped' else 'unverified_export'
    result = build_asset_package(folder, {'assets': [{'id': 'port.root', 'kind': kind,
        'files': paths, 'dependencies': [], 'fidelity': fidelity,
        'target_mode': mode, 'local_only': source.get('local_only', True),
        'publish': source.get('publish', 'block')}]})
    return dict(result, fidelity=fidelity, original_asset_verified=False)


if __name__ == '__main__':
    import sys
    if len(sys.argv) > 1 and sys.argv[1] in ('build-package', 'validate-package'):
        parser = argparse.ArgumentParser(description='Offline Blackwing package tools')
        parser.add_argument('command', choices=['build-package', 'validate-package'])
        parser.add_argument('folder', type=Path)
        parser.add_argument('--spec', type=Path)
        args = parser.parse_args()
        if args.command == 'build-package':
            if args.spec is None:
                parser.error('--spec is required for build-package')
            result = build_asset_package(args.folder, json.loads(args.spec.read_text(encoding='utf-8')))
        else:
            result = validate_asset_package(args.folder)
        print(json.dumps(result, indent=2))
    else:
        main()
