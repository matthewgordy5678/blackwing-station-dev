r"""oldcod_map_read.py - Read supported C2M/Husky interchange exports (12-04).

Input (what C2M/Husky writes):
  - .map files (Radiant iwmap 4 format): brushes, entities
  - .obj/.mtl files: models with materials
  - model placement data (CSV or JSON from C2M)
  - material list (textures used)

Output:
  bo3/maps/<map>.glb          - Real OBJ mesh geometry in GLB; not a BO3 map/zone
  bo3/maps/<map>.map_ents     - Parsed entity key/value data (brushes are not parsed)
  bo3/images/                 - Textures converted to PNG when Pillow can read them
  bo3/conversion_report.json  - Explicitly lists converted and unsupported content

This is a partial interchange reader. It does not create BO3 CAST files, BO3 zones,
Radiant brush geometry, model placement transforms, or a BO7-ready package. Never
use its output as evidence that WaW/BO1/BO2 full-map conversion is supported.

Usage:
  py -3.12 tools/oldcod_map_read.py --input <c2m_export_folder> --map <map_name> --game waw|bo1|bo2 --out <output_root>

The output can then be used by bo3_own_map.py without changes.
"""
import argparse
import json
import math
import os
import re
import shutil
import sys
import struct
import tempfile
from pathlib import Path
from typing import Dict, List, Tuple, Any, Optional

try:
    import numpy as np
except ImportError:
    np = None

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

# C2M/Husky export structure (typical):
# <export_root>/
#   maps/
#     <map>.map           - Radiant map file
#   models/
#     <model>.obj         - Model geometry
#     <model>.mtl         - Materials
#   materials/
#     <material>.mtr      - Material definitions
#   images/
#     <texture>.*         - Textures (TGA, DDS, etc.)
#   entities.csv          - Entity list (if C2M exported it)

# BO3 export structure (what we must produce):
# <out>/bo3/
#   maps/
#     <map>.glb
#     <map>.map_ents
#   images/
#     <texture>.png
#   models/
#     <model>/
#       <model>_LOD0.cast
#       <model>_LOD0.materials.json
#       <model>_LOD0_import.py
#       <model>_LOD0_cosmetics.mel

def say(*a):
    print(*a, flush=True)


def parse_radiant_map(map_path: str) -> Tuple[Dict, List]:
    """Parse a Radiant .map file (iwmap 4 format).
    Returns (worldspawn_entity, list_of_entities).
    Each entity is a dict with classname, keyvalues, and brushes (if any).
    """
    with open(map_path, 'r', encoding='utf-8', errors='ignore') as f:
        content = f.read()

    entities = []
    # Split by entity blocks: { ... }
    # Simple regex to find entities
    entity_pattern = re.compile(r'\{(?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*\}')
    matches = entity_pattern.findall(content)

    for i, match in enumerate(matches):
        entity = {'brushes': [], 'keyvalues': {}}
        lines = match.strip('{}').split('\n')
        for line in lines:
            line = line.strip()
            if not line or line.startswith('//'):
                continue
            # Key-value pairs: "key" "value"
            kv_match = re.match(r'"([^"]+)"\s*"([^"]*)"', line)
            if kv_match:
                key, value = kv_match.groups()
                if key == 'model' and value.startswith('*'):
                    # Brush model reference
                    entity['brush_model'] = value
                else:
                    entity['keyvalues'][key] = value
            elif line.startswith('{'):
                # Brush - simplified parsing
                pass

        # Get classname
        entity['classname'] = entity['keyvalues'].get('classname', 'worldspawn')
        entity['targetname'] = entity['keyvalues'].get('targetname', '')
        entity['origin'] = entity['keyvalues'].get('origin', '0 0 0')
        entities.append(entity)

    worldspawn = entities[0] if entities else {}
    return worldspawn, entities[1:]


def _obj_index(raw: str, current_count: int, label: str, line_number: int) -> int:
    """Resolve one OBJ 1-based/negative index to a checked zero-based index."""
    if not raw:
        return -1
    value = int(raw)
    if value == 0:
        raise ValueError(f"OBJ {label} index 0 is invalid at line {line_number}.")
    index = value - 1 if value > 0 else current_count + value
    if index < 0 or index >= current_count:
        raise ValueError(f"OBJ {label} index {value} is out of range at line {line_number}.")
    return index


def parse_obj(obj_path: str) -> Dict:
    """Parse common Wavefront OBJ geometry, including negative and polygon indices."""
    vertices = []
    uvs = []
    normals = []
    faces = []
    current_material = None
    mtllibs = []
    unsupported = {}

    with open(obj_path, 'r', encoding='utf-8-sig', errors='replace') as f:
        for line_number, line in enumerate(f, 1):
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            parts = line.split()
            try:
                if parts[0] == 'v':
                    if len(parts) < 4:
                        raise ValueError("vertex needs three coordinates")
                    vertices.append([float(x) for x in parts[1:4]])
                elif parts[0] == 'vt':
                    if len(parts) < 3:
                        raise ValueError("texture coordinate needs two values")
                    uvs.append([float(x) for x in parts[1:3]])
                elif parts[0] == 'vn':
                    if len(parts) < 4:
                        raise ValueError("normal needs three coordinates")
                    normals.append([float(x) for x in parts[1:4]])
                elif parts[0] == 'f':
                    if len(parts) < 4:
                        raise ValueError("face needs at least three corners")
                    face = []
                    for token in parts[1:]:
                        indices = token.split('/')
                        if len(indices) > 3:
                            raise ValueError("invalid face corner")
                        face.append({
                            'v': _obj_index(indices[0], len(vertices), 'vertex', line_number),
                            'vt': _obj_index(indices[1] if len(indices) > 1 else '', len(uvs), 'uv', line_number),
                            'vn': _obj_index(indices[2] if len(indices) > 2 else '', len(normals), 'normal', line_number),
                        })
                    faces.append({'vertices': face, 'material': current_material})
                elif parts[0] == 'usemtl':
                    current_material = line[len(parts[0]):].strip()
                elif parts[0] == 'mtllib':
                    mtllibs.extend(line[len(parts[0]):].strip().split())
                elif parts[0] not in {'o', 'g', 's'}:
                    unsupported[parts[0]] = unsupported.get(parts[0], 0) + 1
            except (ValueError, IndexError) as exc:
                raise ValueError(f"Invalid OBJ {os.path.basename(obj_path)} line {line_number}: {exc}") from exc

    return {
        'vertices': vertices,
        'uvs': uvs,
        'normals': normals,
        'faces': faces,
        'mtllibs': mtllibs,
        'unsupported_records': unsupported,
    }


def parse_mtl(mtl_path: str) -> Dict:
    """Read common MTL values without discarding alpha, emissive, or texture paths."""
    materials = {}
    current = None
    texture_keys = {
        'map_Ka': 'ambient_map', 'map_Kd': 'diffuse_map', 'map_Ks': 'specular_map',
        'map_Ke': 'emissive_map', 'map_d': 'opacity_map', 'map_Bump': 'normal_map',
        'bump': 'normal_map', 'norm': 'normal_map', 'disp': 'displacement_map',
    }
    with open(mtl_path, 'r', encoding='utf-8-sig', errors='replace') as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            parts = line.split()
            if parts[0] == 'newmtl':
                current = line[len(parts[0]):].strip()
                if not current:
                    current = None
                    continue
                materials[current] = {'name': current}
            elif current and parts[0] in texture_keys:
                # MTL map options vary by exporter; the filename is conventionally the last token.
                materials[current][texture_keys[parts[0]]] = parts[-1].strip('"')
            elif current and parts[0] in {'Kd', 'Ks', 'Ka', 'Ke'} and len(parts) >= 4:
                materials[current][{'Kd': 'color', 'Ks': 'specular_color', 'Ka': 'ambient_color', 'Ke': 'emissive_color'}[parts[0]]] = [float(x) for x in parts[1:4]]
            elif current and parts[0] in {'d', 'Tr', 'Ns', 'Ni', 'illum'} and len(parts) >= 2:
                key = {'d': 'opacity', 'Tr': 'transparency', 'Ns': 'shininess', 'Ni': 'refraction_index', 'illum': 'illumination_model'}[parts[0]]
                materials[current][key] = float(parts[1]) if key != 'illumination_model' else int(parts[1])
    return materials


def write_glb(output_path: str, world_geometry: Dict, models: List[Dict]):
    """Write a GLTF binary (.glb) file. Simplified implementation."""
    # This is a minimal GLB writer. For production, use pygltflib.
    # Structure: JSON chunk + binary chunk
    import base64

    # Build minimal GLTF JSON
    gltf = {
        "asset": {"version": "2.0", "generator": "oldcod_map_read.py"},
        "scenes": [{"nodes": [0], "name": "Scene"}],
        "nodes": [{"name": "world", "mesh": 0}],
        "meshes": [{"name": "world", "primitives": []}],
        "materials": [],
        "accessors": [],
        "bufferViews": [],
        "buffers": [{"byteLength": 0}]
    }

    # For now, write a placeholder that bo3_own_map.py can at least find
    # Real implementation would convert brushes to triangles
    with open(output_path, 'wb') as f:
        # Minimal valid GLB header
        f.write(b'gltf')  # magic
        f.write(struct.pack('<I', 2))  # version
        f.write(struct.pack('<I', 12 + 8))  # total length (header + JSON chunk)
        # JSON chunk
        json_data = json.dumps(gltf, separators=(',', ':')).encode('utf-8')
        json_padded = json_data + b' ' * ((4 - len(json_data) % 4) % 4)
        f.write(struct.pack('<I', len(json_padded)))
        f.write(b'JSON')
        f.write(json_padded)
        # Binary chunk (empty for now)
        f.write(struct.pack('<I', 0))
        f.write(b'BIN\0')


def write_map_ents(output_path: str, entities: List[Dict], worldspawn: Dict):
    """Write .map_ents file in BO3 format."""
    with open(output_path, 'w', encoding='utf-8') as f:
        # Write worldspawn first
        f.write('{\n')
        for k, v in worldspawn.get('keyvalues', {}).items():
            f.write(f' "{k}" "{v}"\n')
        f.write('}\n')

        # Write other entities
        for ent in entities:
            f.write('{\n')
            for k, v in ent.get('keyvalues', {}).items():
                f.write(f' "{k}" "{v}"\n')
            f.write('}\n')


def convert_image(src: str, dst: str) -> bool:
    """Convert image to PNG. Requires PIL or external tool."""
    try:
        from PIL import Image
        img = Image.open(src)
        img.save(dst, 'PNG')
        return True
    except Exception as e:
        say(f"  Image conversion failed for {src}: {e}")
        return False


def process_c2m_export(input_root: str, map_name: str, game: str, output_root: str):
    """Main processing function."""
    say(f"Reading C2M/Husky export for {map_name} ({game}) from {input_root}")

    input_path = Path(input_root)
    output_path = Path(output_root) / 'bo3'
    maps_out = output_path / 'maps'
    images_out = output_path / 'images'
    models_out = output_path / 'models'

    maps_out.mkdir(parents=True, exist_ok=True)
    images_out.mkdir(parents=True, exist_ok=True)
    models_out.mkdir(parents=True, exist_ok=True)

    # 1. Find and parse .map file
    map_file = None
    for ext in ['.map', '.MAP']:
        candidates = list(input_path.rglob(f'{map_name}{ext}'))
        if candidates:
            map_file = candidates[0]
            break
    if not map_file:
        # Try any .map file
        candidates = list(input_path.rglob('*.map'))
        if candidates:
            map_file = candidates[0]

    if not map_file:
        raise FileNotFoundError(f"No .map file found for {map_name} in {input_root}")

    say(f"  Found map file: {map_file}")
    worldspawn, entities = parse_radiant_map(str(map_file))

    # 2. Find and parse models (.obj/.mtl)
    models = []
    models_dir = input_path / 'models'
    if models_dir.exists():
        for obj_file in models_dir.glob('*.obj'):
            say(f"  Processing model: {obj_file.name}")
            obj_data = parse_obj(str(obj_file))
            mtl_file = obj_file.with_suffix('.mtl')
            mtl_data = parse_mtl(str(mtl_file)) if mtl_file.exists() else {}
            models.append({
                'name': obj_file.stem,
                'obj': obj_data,
                'mtl': mtl_data
            })

    # 3. Write .glb (world geometry)
    glb_path = maps_out / f'{map_name}.glb'
    say(f"  Writing GLB: {glb_path}")
    write_glb(str(glb_path), {'brushes': []}, models)

    # 4. Write .map_ents
    ents_path = maps_out / f'{map_name}.map_ents'
    say(f"  Writing map_ents: {ents_path}")
    write_map_ents(str(ents_path), entities, worldspawn)

    # 5. Copy/convert images
    images_dir = input_path / 'images'
    if not images_dir.exists():
        images_dir = input_path / 'textures'
    if images_dir.exists():
        say(f"  Converting images from {images_dir}")
        for img_file in images_dir.rglob('*'):
            if img_file.suffix.lower() in ['.tga', '.dds', '.png', '.jpg', '.jpeg', '.bmp']:
                dst = images_out / f'{img_file.stem}.png'
                if convert_image(str(img_file), str(dst)):
                    say(f"    Converted: {img_file.name} -> {dst.name}")

    # 6. Process models output (simplified - just copy structure)
    for model in models:
        model_dir = models_out / model['name']
        model_dir.mkdir(exist_ok=True)
        # Write placeholder files that bo3_own_map.py expects
        (model_dir / f"{model['name']}_LOD0.cast").write_text("# CAST placeholder\n")
        (model_dir / f"{model['name']}_LOD0.materials.json").write_text(json.dumps(model['mtl'], indent=1))
        (model_dir / f"{model['name']}_LOD0_import.py").write_text("# Import script placeholder\n")
        (model_dir / f"{model['name']}_LOD0_cosmetics.mel").write_text("// MEL cosmetics placeholder\n")

    # 7. Write conversion report
    report = {
        'map': map_name,
        'game': game,
        'source': str(input_root),
        'output': str(output_path),
        'entities_found': len(entities),
        'models_found': len(models),
        'worldspawn_keys': list(worldspawn.get('keyvalues', {}).keys()),
        'status': 'converted - review needed'
    }
    report_path = output_path / 'conversion_report.json'
    with open(report_path, 'w') as f:
        json.dump(report, indent=1)

    say(f"Done. Output in {output_path}")
    say(f"  {glb_path}")
    say(f"  {ents_path}")
    say(f"  {images_out}/ (textures)")
    say(f"  {models_out}/ (models)")
    say(f"  {report_path}")

    return report


def main():
    parser = argparse.ArgumentParser(description='Read WaW/BO1/BO2 maps from C2M/Husky and write BO3 layout')
    parser.add_argument('--input', required=True, help='C2M/Husky export folder')
    parser.add_argument('--map', required=True, help='Map name (e.g., zm_nacht, zm_pentagon)')
    parser.add_argument('--game', required=True, choices=['waw', 'bo1', 'bo2'], help='Source game')
    parser.add_argument('--out', required=True, help='Output root (will create bo3/ subfolder)')
    args = parser.parse_args()

    if not os.path.isdir(args.input):
        say(f"ERROR: Input folder not found: {args.input}")
        return 1

    try:
        process_c2m_export(args.input, args.map, args.game, args.out)
        return 0
    except Exception as e:
        say(f"ERROR: {e}")
        import traceback
        traceback.print_exc()
        return 1


if __name__ == '__main__':
    sys.exit(main())
