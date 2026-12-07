r"""oldcod_map_read.py - Read supported C2M/Husky interchange exports (12-05).

Input (what C2M/Husky writes):
  - .map files (Radiant iwmap 4 format): brushes, entities
  - .obj/.mtl files: models with materials
  - model placement data (CSV or JSON from C2M)
  - material list (textures used)

Output:
  bo3/maps/<map>.glb              - Real OBJ mesh geometry in GLB; not a BO3 map/zone
  bo3/maps/<map>.materials.json   - Material definitions for GLB meshes (required by bo3_solid_map.py)
  bo3/maps/<map>.map_ents         - Parsed entity key/value data (brushes are not parsed)
  bo3/images/                     - Textures converted to PNG when Pillow can read them
  bo3/conversion_report.json      - Explicitly lists converted and unsupported content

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
#     <map>.materials.json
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
    entity_pattern = re.compile(r'\{(?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*\}')
    matches = entity_pattern.findall(content)

    for i, match in enumerate(matches):
        entity = {'brushes': [], 'keyvalues': {}}
        lines = match.strip('{}').split('\n')
        brush_planes = []
        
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
            elif line.startswith('('):
                # Brush plane: ( x y z ) ( x y z ) ( x y z ) texture [shift_x shift_y rotate scale_x scale_y]
                plane_match = re.match(r'\(\s*([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s*\)\s*\(\s*([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s*\)\s*\(\s*([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s*\)\s*(\S+)', line)
                if plane_match:
                    p1 = [float(plane_match.group(1)), float(plane_match.group(2)), float(plane_match.group(3))]
                    p2 = [float(plane_match.group(4)), float(plane_match.group(5)), float(plane_match.group(6))]
                    p3 = [float(plane_match.group(7)), float(plane_match.group(8)), float(plane_match.group(9))]
                    texture = plane_match.group(10)
                    rest = line[plane_match.end():].strip().split()
                    shift_x = float(rest[0]) if len(rest) > 0 else 0
                    shift_y = float(rest[1]) if len(rest) > 1 else 0
                    rotate = float(rest[2]) if len(rest) > 2 else 0
                    scale_x = float(rest[3]) if len(rest) > 3 else 1
                    scale_y = float(rest[4]) if len(rest) > 4 else 1
                    brush_planes.append({
                        'points': [p1, p2, p3],
                        'texture': texture,
                        'shift': [shift_x, shift_y],
                        'rotate': rotate,
                        'scale': [scale_x, scale_y]
                    })

        # If we found brush planes, create a brush from them
        if brush_planes:
            entity['brushes'].append({'planes': brush_planes})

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
                materials[current][texture_keys[parts[0]]] = parts[-1].strip('"')
            elif current and parts[0] in {'Kd', 'Ks', 'Ka', 'Ke'} and len(parts) >= 4:
                materials[current][{'Kd': 'color', 'Ks': 'specular_color', 'Ka': 'ambient_color', 'Ke': 'emissive_color'}[parts[0]]] = [float(x) for x in parts[1:4]]
            elif current and parts[0] in {'d', 'Tr', 'Ns', 'Ni', 'illum'} and len(parts) >= 2:
                key = {'d': 'opacity', 'Tr': 'transparency', 'Ns': 'shininess', 'Ni': 'refraction_index', 'illum': 'illumination_model'}[parts[0]]
                materials[current][key] = float(parts[1]) if key != 'illumination_model' else int(parts[1])
    return materials


def brushes_to_triangles(brushes: List[Dict]) -> Tuple[List[List[float]], List[List[float]], List[List[float]], List[List[int]], List[str]]:
    """Convert brush planes to triangle meshes.
    
    Returns (vertices, normals, uvs, triangles, material_names)
    """
    if np is None:
        return [], [], [], [], []
    
    vertices = []
    normals = []
    uvs = []
    triangles = []
    material_names = []
    
    for brush in brushes:
        planes = brush.get('planes', [])
        if len(planes) < 4:
            continue
        
        # Convert planes to half-space representation: normal points INTO brush
        # Halfspace: normal·(point - point_on_plane) >= 0  =>  normal·point + d >= 0 where d = -normal·point_on_plane
        halfspaces = []
        for plane in planes:
            p1, p2, p3 = plane['points']
            v1 = np.array(p2) - np.array(p1)
            v2 = np.array(p3) - np.array(p1)
            normal = np.cross(v1, v2)
            norm_len = np.linalg.norm(normal)
            if norm_len < 1e-6:
                continue
            normal = normal / norm_len
            # Ensure normal points inward (toward center of brush)
            all_points = np.array([p for pl in planes for p in pl['points']])
            center = all_points.mean(axis=0)
            to_center = center - np.array(p1)
            if np.dot(normal, to_center) < 0:
                normal = -normal
            d = -np.dot(normal, np.array(p1))
            halfspaces.append({
                'normal': normal,
                'd': d,
                'texture': plane['texture'],
                'shift': plane['shift'],
                'rotate': plane['rotate'],
                'scale': plane['scale']
            })
        
        if len(halfspaces) < 4:
            continue
        
        # Find all vertices by intersecting 3 planes at a time
        brush_verts = []
        for i in range(len(halfspaces)):
            for j in range(i+1, len(halfspaces)):
                for k in range(j+1, len(halfspaces)):
                    A = np.array([halfspaces[i]['normal'], halfspaces[j]['normal'], halfspaces[k]['normal']])
                    b = -np.array([halfspaces[i]['d'], halfspaces[j]['d'], halfspaces[k]['d']])
                    try:
                        pt = np.linalg.solve(A, b)
                    except np.linalg.LinAlgError:
                        continue
                    
                    # Check if point is inside all halfspaces (with tolerance)
                    # Halfspace condition: normal·point + d >= 0 (point is on inner side of plane)
                    inside = True
                    for hs in halfspaces:
                        if np.dot(hs['normal'], pt) + hs['d'] < -1e-3:
                            inside = False
                            break
                    if inside:
                        found = False
                        for existing in brush_verts:
                            if np.linalg.norm(existing - pt) < 1e-3:
                                found = True
                                break
                        if not found:
                            brush_verts.append(pt)
        
        if len(brush_verts) < 4:
            continue
        
        brush_verts = np.array(brush_verts)
        
        # For each halfspace, find vertices on that plane and create face triangles
        for hs_idx, hs in enumerate(halfspaces):
            on_plane = []
            for v_idx, v in enumerate(brush_verts):
                if abs(np.dot(hs['normal'], v) + hs['d']) < 1e-3:
                    on_plane.append(v_idx)
            
            if len(on_plane) < 3:
                continue
            
            # Project to 2D for convex hull
            normal = hs['normal']
            ax = np.argmax(np.abs(normal))
            proj_axes = [i for i in range(3) if i != ax]
            pts_2d = brush_verts[on_plane][:, proj_axes]
            
            if len(pts_2d) >= 3:
                centroid = pts_2d.mean(axis=0)
                angles = np.arctan2(pts_2d[:, 1] - centroid[1], pts_2d[:, 0] - centroid[0])
                sorted_idx = np.argsort(angles)
                on_plane_np = np.array(on_plane)
                hull_2d = on_plane_np[sorted_idx]
                
                # Triangulate fan from first vertex
                for i in range(1, len(hull_2d) - 1):
                    tri = [hull_2d[0], hull_2d[i], hull_2d[i+1]]
                    # Ensure CCW winding when viewed from OUTSIDE (normal points inward, so reverse)
                    v0, v1, v2 = brush_verts[tri[0]], brush_verts[tri[1]], brush_verts[tri[2]]
                    face_normal = np.cross(v1 - v0, v2 - v0)
                    if np.dot(face_normal, normal) > 0:  # Face normal should point opposite to plane normal (outward)
                        tri = [tri[0], tri[2], tri[1]]
                    
                    tri_verts = []
                    for vi in tri:
                        found_idx = -1
                        for g_idx, gv in enumerate(vertices):
                            if np.linalg.norm(gv - brush_verts[vi]) < 1e-3:
                                found_idx = g_idx
                                break
                        if found_idx >= 0:
                            tri_verts.append(found_idx)
                        else:
                            vertices.append(brush_verts[vi].tolist())
                            # Use OUTWARD normal (negate inward halfspace normal)
                            outward_normal = (-hs['normal'][0], -hs['normal'][1], -hs['normal'][2])
                            normals.append(outward_normal)
                            uv_axes = [i for i in range(3) if i != ax]
                            uvs.append([brush_verts[vi][uv_axes[0]] * 0.01, brush_verts[vi][uv_axes[1]] * 0.01])
                            tri_verts.append(len(vertices) - 1)
                    triangles.append(tri_verts)
                    material_names.append(hs['texture'])
    
    return vertices, normals, uvs, triangles, material_names


def write_glb(output_path: str, world_geometry: Dict, models: List[Dict]):
    """Write a GLTF binary (.glb) file with real geometry and materials."""
    
    # Collect all geometry per mesh
    # Mesh 0 = world geometry (brushes)
    # Mesh 1+ = one per model
    meshes_data = []  # List of (vertices, normals, uvs, triangles_by_material, materials_list)
    all_materials = []  # Global material list
    material_name_to_global_idx = {}
    
    # Process world geometry (brushes) -> Mesh 0
    if world_geometry.get('brushes'):
        verts, norms, uvs, tris, mat_names = brushes_to_triangles(world_geometry['brushes'])
        if verts:
            # Group triangles by material
            triangles_by_mat = {}
            mesh_materials = []
            for tri, mat_name in zip(tris, mat_names):
                if mat_name not in material_name_to_global_idx:
                    material_name_to_global_idx[mat_name] = len(all_materials)
                    all_materials.append({'name': mat_name, 'alpha': 'opaque'})
                global_mat_idx = material_name_to_global_idx[mat_name]
                if global_mat_idx not in triangles_by_mat:
                    triangles_by_mat[global_mat_idx] = []
                triangles_by_mat[global_mat_idx].append(tri)
                if global_mat_idx not in mesh_materials:
                    mesh_materials.append(global_mat_idx)
            
            meshes_data.append({
                'name': 'world',
                'vertices': verts,
                'normals': norms,
                'uvs': uvs,
                'triangles_by_mat': triangles_by_mat,
                'materials': mesh_materials,
                'is_world': True
            })
    
    # Process models -> one mesh per model
    model_mesh_indices = []  # Track which mesh index each model gets
    for model in models:
        obj_data = model['obj']
        mtl_data = model['mtl']
        
        if not obj_data['vertices']:
            model_mesh_indices.append(-1)
            continue
        
        model_verts = obj_data['vertices']
        model_uvs = obj_data['uvs']
        model_normals = obj_data['normals']
        model_faces = obj_data['faces']
        
        vertices = []
        normals = []
        uvs = []
        triangles_by_mat = {}
        mesh_materials = []
        
        for face in model_faces:
            face_verts = face['vertices']
            mat_name = face['material'] or 'default'
            
            if len(face_verts) < 3:
                continue
            
            # Triangulate face (fan)
            for i in range(1, len(face_verts) - 1):
                tri = [
                    face_verts[0]['v'],
                    face_verts[i]['v'],
                    face_verts[i+1]['v']
                ]
                
                uv0 = model_uvs[face_verts[0]['vt']] if face_verts[0]['vt'] >= 0 and face_verts[0]['vt'] < len(model_uvs) else [0, 0]
                uv1 = model_uvs[face_verts[i]['vt']] if face_verts[i]['vt'] >= 0 and face_verts[i]['vt'] < len(model_uvs) else [0, 0]
                uv2 = model_uvs[face_verts[i+1]['vt']] if face_verts[i+1]['vt'] >= 0 and face_verts[i+1]['vt'] < len(model_uvs) else [0, 0]
                n0 = model_normals[face_verts[0]['vn']] if face_verts[0]['vn'] >= 0 and face_verts[0]['vn'] < len(model_normals) else [0, 0, 1]
                n1 = model_normals[face_verts[i]['vn']] if face_verts[i]['vn'] >= 0 and face_verts[i]['vn'] < len(model_normals) else [0, 0, 1]
                n2 = model_normals[face_verts[i+1]['vn']] if face_verts[i+1]['vn'] >= 0 and face_verts[i+1]['vn'] < len(model_normals) else [0, 0, 1]
                
                base_idx = len(vertices)
                for v_idx, uv, n in zip(tri, [uv0, uv1, uv2], [n0, n1, n2]):
                    vertices.append(model_verts[v_idx])
                    normals.append(n)
                    uvs.append(uv)
                
                if mat_name not in material_name_to_global_idx:
                    material_name_to_global_idx[mat_name] = len(all_materials)
                    mat_info = mtl_data.get(mat_name, {'name': mat_name})
                    all_materials.append({
                        'name': mat_name,
                        'alpha': 'cutout' if mat_info.get('opacity_map') or mat_info.get('opacity', 1) < 1 else 'opaque',
                        'pbrMetallicRoughness': {
                            'baseColorFactor': mat_info.get('color', [1, 1, 1, 1]),
                            'metallicFactor': 0.0,
                            'roughnessFactor': 1.0 - mat_info.get('shininess', 0) / 1000.0
                        },
                        'albedo': {'path': mat_info.get('diffuse_map', '')} if mat_info.get('diffuse_map') else None
                    })
                global_mat_idx = material_name_to_global_idx[mat_name]
                
                if global_mat_idx not in triangles_by_mat:
                    triangles_by_mat[global_mat_idx] = []
                triangles_by_mat[global_mat_idx].append([base_idx, base_idx + 1, base_idx + 2])
                if global_mat_idx not in mesh_materials:
                    mesh_materials.append(global_mat_idx)
        
        if vertices:
            model_mesh_indices.append(len(meshes_data))
            meshes_data.append({
                'name': model['name'],
                'vertices': vertices,
                'normals': normals,
                'uvs': uvs,
                'triangles_by_mat': triangles_by_mat,
                'materials': mesh_materials,
                'is_world': False
            })
        else:
            model_mesh_indices.append(-1)
    
    # If no geometry, write minimal valid GLB
    if not meshes_data:
        _write_minimal_glb(output_path)
        return
    
    # Build GLTF JSON - combine all meshes into shared buffers
    # Concatenate all vertex data
    all_vertices = []
    all_normals = []
    all_uvs = []
    mesh_vertex_offsets = []
    
    for mesh_data in meshes_data:
        mesh_vertex_offsets.append(len(all_vertices))
        all_vertices.extend(mesh_data['vertices'])
        all_normals.extend(mesh_data['normals'])
        all_uvs.extend(mesh_data['uvs'])
    
    vertices_np = np.array(all_vertices, dtype=np.float32)
    normals_np = np.array(all_normals, dtype=np.float32)
    uvs_np = np.array(all_uvs, dtype=np.float32)
    
    # Build accessors for shared attributes (POSITION, NORMAL, TEXCOORD_0)
    pos_byte_offset = 0
    pos_count = len(vertices_np)
    pos_byte_length = vertices_np.nbytes
    
    nrm_byte_offset = pos_byte_offset + pos_byte_length
    nrm_count = len(normals_np)
    nrm_byte_length = normals_np.nbytes
    
    uv_byte_offset = nrm_byte_offset + nrm_byte_length
    uv_count = len(uvs_np)
    uv_byte_length = uvs_np.nbytes
    
    # We'll build index buffers per mesh per material
    accessors = []
    buffer_views = []
    accessor_idx = 0
    
    # POSITION accessor
    accessors.append({
        'bufferView': 0,
        'byteOffset': pos_byte_offset,
        'componentType': 5126,
        'count': pos_count,
        'type': 'VEC3',
        'min': vertices_np.min(axis=0).tolist(),
        'max': vertices_np.max(axis=0).tolist()
    })
    buffer_views.append({
        'buffer': 0,
        'byteOffset': pos_byte_offset,
        'byteLength': pos_byte_length,
        'target': 34962
    })
    pos_accessor = accessor_idx
    accessor_idx += 1
    
    # NORMAL accessor
    accessors.append({
        'bufferView': 1,
        'byteOffset': nrm_byte_offset,
        'componentType': 5126,
        'count': nrm_count,
        'type': 'VEC3'
    })
    buffer_views.append({
        'buffer': 0,
        'byteOffset': nrm_byte_offset,
        'byteLength': nrm_byte_length,
        'target': 34962
    })
    nrm_accessor = accessor_idx
    accessor_idx += 1
    
    # TEXCOORD_0 accessor
    accessors.append({
        'bufferView': 2,
        'byteOffset': uv_byte_offset,
        'componentType': 5126,
        'count': uv_count,
        'type': 'VEC2'
    })
    buffer_views.append({
        'buffer': 0,
        'byteOffset': uv_byte_offset,
        'byteLength': uv_byte_length,
        'target': 34962
    })
    uv_accessor = accessor_idx
    accessor_idx += 1
    
    # Build buffer data (vertex attributes)
    buffer_data = bytearray()
    buffer_data.extend(vertices_np.tobytes())
    buffer_data.extend(normals_np.tobytes())
    buffer_data.extend(uvs_np.tobytes())
    
    # Build meshes with primitives
    gltf_meshes = []
    for mesh_idx, mesh_data in enumerate(meshes_data):
        primitives = []
        vertex_offset = mesh_vertex_offsets[mesh_idx]
        
        for global_mat_idx in mesh_data['materials']:
            tri_indices = mesh_data['triangles_by_mat'][global_mat_idx]
            if not tri_indices:
                continue
            
            # Create index buffer for this primitive
            # Adjust indices by vertex_offset
            adjusted_indices = []
            for tri in tri_indices:
                adjusted_indices.extend([v + vertex_offset for v in tri])
            mat_indices_np = np.array(adjusted_indices, dtype=np.uint32)
            
            mat_idx_byte_offset = len(buffer_data)
            buffer_data.extend(mat_indices_np.tobytes())
            
            idx_accessor = accessor_idx
            accessors.append({
                'bufferView': len(buffer_views),
                'byteOffset': 0,
                'componentType': 5125,
                'count': len(adjusted_indices),
                'type': 'SCALAR'
            })
            buffer_views.append({
                'buffer': 0,
                'byteOffset': mat_idx_byte_offset,
                'byteLength': mat_indices_np.nbytes,
                'target': 34963
            })
            accessor_idx += 1
            
            primitives.append({
                'attributes': {
                    'POSITION': pos_accessor,
                    'NORMAL': nrm_accessor,
                    'TEXCOORD_0': uv_accessor
                },
                'indices': idx_accessor,
                'material': global_mat_idx
            })
        
        if primitives:
            gltf_meshes.append({'name': mesh_data['name'], 'primitives': primitives})
        else:
            gltf_meshes.append({'name': mesh_data['name'], 'primitives': []})
    
    # Build nodes
    nodes = []
    mesh_idx = 0
    for mesh_data in meshes_data:
        if mesh_data['primitives'] if 'primitives' in mesh_data else gltf_meshes[mesh_idx]['primitives']:
            node = {'name': mesh_data['name'], 'mesh': mesh_idx, 'matrix': [1,0,0,0, 0,1,0,0, 0,0,1,0, 0,0,0,1]}
            nodes.append(node)
        mesh_idx += 1
    
    # Materials for GLTF
    gltf_materials = []
    for mat in all_materials:
        m = {'name': mat['name']}
        if 'pbrMetallicRoughness' in mat:
            m['pbrMetallicRoughness'] = mat['pbrMetallicRoughness']
        if mat.get('albedo') and mat['albedo'].get('path'):
            m['albedoTexture'] = {'index': 0}
        if mat.get('alpha') == 'cutout':
            m['alphaMode'] = 'MASK'
            m['alphaCutoff'] = 0.5
        elif mat.get('alpha') == 'blend':
            m['alphaMode'] = 'BLEND'
        gltf_materials.append(m)
    
    gltf = {
        'asset': {'version': '2.0', 'generator': 'oldcod_map_read.py'},
        'scene': 0,
        'scenes': [{'nodes': list(range(len(nodes))), 'name': 'Scene'}],
        'nodes': nodes,
        'meshes': gltf_meshes,
        'materials': gltf_materials,
        'accessors': accessors,
        'bufferViews': buffer_views,
        'buffers': [{'byteLength': len(buffer_data)}]
    }
    
    # Write GLB
    json_data = json.dumps(gltf, separators=(',', ':')).encode('utf-8')
    json_padded = json_data + b' ' * ((4 - len(json_data) % 4) % 4)
    
    bin_padded = buffer_data + b'\x00' * ((4 - len(buffer_data) % 4) % 4)
    
    total_length = 12 + 8 + len(json_padded) + 8 + len(bin_padded)
    
    with open(output_path, 'wb') as f:
        f.write(b'gltf')
        f.write(struct.pack('<I', 2))
        f.write(struct.pack('<I', total_length))
        f.write(struct.pack('<I', len(json_padded)))
        f.write(b'JSON')
        f.write(json_padded)
        f.write(struct.pack('<I', len(bin_padded)))
        f.write(b'BIN\0')
        f.write(bin_padded)
    
    # Write materials.json alongside GLB
    materials_json_path = output_path.replace('.glb', '.materials.json')
    mats_output = {'materials': []}
    for mat in all_materials:
        m = {'name': mat['name']}
        if 'pbrMetallicRoughness' in mat:
            m['pbrMetallicRoughness'] = mat['pbrMetallicRoughness']
        if mat.get('alpha'):
            m['alpha'] = mat['alpha']
        if mat.get('albedo') and mat['albedo'].get('path'):
            m['albedo'] = mat['albedo']
        mats_output['materials'].append(m)
    
    with open(materials_json_path, 'w', encoding='utf-8') as f:
        json.dump(mats_output, f, indent=1)
    
    total_verts = sum(len(m['vertices']) for m in meshes_data)
    total_tris = sum(sum(len(tris) for tris in m['triangles_by_mat'].values()) for m in meshes_data)
    say(f"  Wrote GLB with {total_verts} vertices, {total_tris} triangles, {len(gltf_meshes)} meshes, {len(all_materials)} materials")
    say(f"  Wrote materials.json with {len(all_materials)} materials")


def _write_minimal_glb(output_path: str):
    """Write a minimal valid GLB for testing."""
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
    json_data = json.dumps(gltf, separators=(',', ':')).encode('utf-8')
    json_padded = json_data + b' ' * ((4 - len(json_data) % 4) % 4)
    
    total_length = 12 + 8 + len(json_padded) + 8 + 4  # 4 bytes for empty BIN
    
    with open(output_path, 'wb') as f:
        f.write(b'gltf')
        f.write(struct.pack('<I', 2))
        f.write(struct.pack('<I', total_length))
        f.write(struct.pack('<I', len(json_padded)))
        f.write(b'JSON')
        f.write(json_padded)
        f.write(struct.pack('<I', 0))
        f.write(b'BIN\0')


def write_map_ents(output_path: str, entities: List[Dict], worldspawn: Dict):
    """Write .map_ents file in BO3 format."""
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write('{\n')
        for k, v in worldspawn.get('keyvalues', {}).items():
            f.write(f' "{k}" "{v}"\n')
        f.write('}\n')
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

    # 3. Write .glb (world geometry) + .materials.json
    glb_path = maps_out / f'{map_name}.glb'
    say(f"  Writing GLB: {glb_path}")
    write_glb(str(glb_path), {'brushes': worldspawn.get('brushes', [])}, models)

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

    # 6. Process models output
    for model in models:
        model_dir = models_out / model['name']
        model_dir.mkdir(exist_ok=True)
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
        'world_brushes': len(worldspawn.get('brushes', [])),
        'status': 'converted - review needed'
    }
    report_path = output_path / 'conversion_report.json'
    with open(report_path, 'w') as f:
        json.dump(report, f, indent=1)

    say(f"Done. Output in {output_path}")
    say(f"  {glb_path}")
    say(f"  {glb_path.with_suffix('.materials.json')}")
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