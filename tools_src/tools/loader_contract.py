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
    if (receipt['output_kind'], receipt['requested_model_name']) != ('maintainer_input_not_a_bo7_package', 'bw_barrel'):
        raise ValueError('Expected the offline Harvest barrel handoff')
    src = receipt['input']
    if src['file'] != 'bw_barrel.source.glb' or src['triangles'] != 512 or src['materials'].keys() != EXPECTED.keys():
        raise ValueError('Unexpected Harvest input inventory')
    data = (folder / 'bw_barrel.source.glb').read_bytes()
    if hashlib.sha256(data).hexdigest() != src['sha256']:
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


if __name__ == '__main__':
    main()
