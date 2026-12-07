"""newnav_map_analysis.py - Analyze map geometry from parsed entity JSON.

Usage:
  py -3 tools/newnav_map_analysis.py read <entities_json> --json out.json
  py -3 tools/newnav_map_analysis.py floors <entities_json> --json out.json
  py -3 tools/newnav_map_analysis.py spawns <entities_json> --json out.json
  py -3 tools/newnav_map_analysis.py doors <entities_json> --json out.json
  py -3 tools/newnav_map_analysis.py stuck-spots <entities_json> --json out.json [--grid 64]
  py -3 tools/newnav_map_analysis.py holes <entities_json> --json out.json
  py -3 tools/newnav_map_analysis.py draw <entities_json> --out floor.png [--grid 64]
  py -3 tools/newnav_map_analysis.py bounds <entities_json> --json out.json
  py -3 tools/newnav_map_analysis.py navmesh <entities_json> --json out.json [--grid 64]
  py -3 tools/newnav_map_analysis.py stairs <entities_json> --json out.json
  py -3 tools/newnav_map_analysis.py bridges <entities_json> --json out.json
  py -3 tools/newnav_map_analysis.py railings <entities_json> --json out.json
"""
import argparse
import json
import os
import sys
import math
from collections import defaultdict

try:
    from PIL import Image, ImageDraw
    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False


def load_entities(json_path):
    """Load entities from JSON file."""
    with open(json_path, 'r') as fh:
        return json.load(fh)


def get_world_bounds(entities):
    """Calculate world bounds from entity origins and models."""
    min_x = min_y = min_z = float('inf')
    max_x = max_y = max_z = float('-inf')
    
    for ent in entities:
        origin = ent.get('origin')
        if origin and len(origin) >= 3:
            x, y, z = origin[0], origin[1], origin[2]
            min_x = min(min_x, x)
            min_y = min(min_y, y)
            min_z = min(min_z, z)
            max_x = max(max_x, x)
            max_y = max(max_y, y)
            max_z = max(max_z, z)
        
        # Also check model bounds if available
        # (would need model collision data)
    
    if min_x == float('inf'):
        return None
    
    return {
        'min': [min_x, min_y, min_z],
        'max': [max_x, max_y, max_z],
        'size': [max_x - min_x, max_y - min_y, max_z - min_z]
    }


def find_floors_walls(entities):
    """Find floor and wall entities."""
    floors = []
    walls = []
    brushmodels = []
    
    for i, ent in enumerate(entities):
        classname = ent.get('classname', '')
        targetname = ent.get('targetname', '')
        model = ent.get('model', '')
        origin = ent.get('origin', [0, 0, 0])
        angles = ent.get('angles', [0, 0, 0])
        
        if classname in ('script_brushmodel', 'brushmodel', 'script_model'):
            brushmodels.append({
                'index': i,
                'classname': classname,
                'targetname': targetname,
                'model': model,
                'origin': origin,
                'angles': angles
            })
            
            # Heuristic: horizontal brushes are floors, vertical are walls
            # Check angles - if pitch/roll near 0, likely floor/ceiling
            pitch, yaw, roll = angles[0], angles[1], angles[2]
            if abs(pitch) < 10 and abs(roll) < 10:
                floors.append({
                    'index': i,
                    'targetname': targetname,
                    'model': model,
                    'origin': origin,
                    'angles': angles
                })
            else:
                walls.append({
                    'index': i,
                    'targetname': targetname,
                    'model': model,
                    'origin': origin,
                    'angles': angles
                })
    
    return {'floors': floors, 'walls': walls, 'brushmodels': brushmodels}


def find_spawns(entities):
    """Find all spawn point entities."""
    spawns = []
    spawn_classes = (
        'info_player_start', 'info_player_deathmatch', 'info_player_coop',
        'info_player_intermission', 'info_player_axe', 'info_player_spawn',
        'script_origin', 'script_struct'
    )
    
    for i, ent in enumerate(entities):
        classname = ent.get('classname', '')
        targetname = ent.get('targetname', '')
        origin = ent.get('origin', [0, 0, 0])
        angles = ent.get('angles', [0, 0, 0])
        
        if classname in spawn_classes or 'spawn' in targetname.lower() or 'player' in classname.lower():
            spawns.append({
                'index': i,
                'classname': classname,
                'targetname': targetname,
                'origin': origin,
                'angles': angles,
                'spawntype': ent.get('spawntype', ''),
                'team': ent.get('team', '')
            })
    
    return spawns


def find_doors(entities):
    """Find door entities with improved detection using purpose field."""
    doors = []
    
    for i, ent in enumerate(entities):
        classname = ent.get('classname', '')
        targetname = ent.get('targetname', '')
        model = ent.get('model', '')
        origin = ent.get('origin', [0, 0, 0])
        angles = ent.get('angles', [0, 0, 0])
        purpose = ent.get('purpose', '')
        kind = ent.get('kind', '')
        half = ent.get('half', [0, 0, 0])
        
        # Improved detection: check purpose, kind, classname, and targetname
        is_door = (purpose == 'door' or 
                   'door' in kind.lower() or 
                   'door' in classname.lower() or
                   'door' in targetname.lower() or
                   'gate' in targetname.lower() or
                   'portal' in targetname.lower())
        
        if is_door:
            # Determine door orientation from half dimensions
            hx, hy, hz = half[0] * 2, half[1] * 2, half[2] * 2
            
            if hx < hy:
                orientation = 'x'
                width = hy
            else:
                orientation = 'y'
                width = hx
            
            doors.append({
                'index': i,
                'classname': classname,
                'targetname': targetname,
                'model': model,
                'origin': origin,
                'angles': angles,
                'half': half,
                'purpose': purpose,
                'kind': kind,
                'state': ent.get('start_state', 'closed'),
                'speed': ent.get('speed', 100),
                'wait': ent.get('wait', -1),
                'lip': ent.get('lip', 0),
                'dmg': ent.get('dmg', 0),
                'orientation': orientation,
                'width': width,
                'height': hz,
                'thickness': min(hx, hy)
            })
    
    return doors


def find_triggers(entities):
    """Find trigger volumes."""
    triggers = []
    trigger_classes = ('trigger_multiple', 'trigger_once', 'trigger_hurt', 'trigger_use', 
                       'trigger_look', 'trigger_push', 'trigger_teleport', 'trigger_gravity',
                       'trigger_ff_script')
    
    for i, ent in enumerate(entities):
        classname = ent.get('classname', '')
        targetname = ent.get('targetname', '')
        origin = ent.get('origin', [0, 0, 0])
        
        if classname in trigger_classes:
            triggers.append({
                'index': i,
                'classname': classname,
                'targetname': targetname,
                'origin': origin,
                'spawnflags': ent.get('spawnflags', 0),
                'wait': ent.get('wait', -1),
                'dmg': ent.get('dmg', 0)
            })
    
    return triggers


def find_stuck_spots(entities, grid=64):
    """Find potential stuck spots from brush geometry."""
    bounds = get_world_bounds(entities)
    if not bounds:
        return []
    
    # Get all brushmodels
    brushes = []
    for ent in entities:
        if ent.get('classname') in ('script_brushmodel', 'brushmodel'):
            origin = ent.get('origin', [0, 0, 0])
            angles = ent.get('angles', [0, 0, 0])
            model = ent.get('model', '')
            brushes.append({
                'origin': origin,
                'angles': angles,
                'model': model
            })
    
    # For now, return empty - would need brush collision parsing
    # Real implementation would:
    # 1. Load brush collision for each model
    # 2. Voxelize the world
    # 3. Find acute angles, narrow gaps, etc.
    return []


def find_holes(entities):
    """Find map holes: floor holes, wall-floor gaps, spawns in walls, doors to nowhere, OOB exits."""
    bounds = get_world_bounds(entities)
    spawns = find_spawns(entities)
    doors = find_doors(entities)
    brushes = find_floors_walls(entities)
    triggers = find_triggers(entities)
    
    holes = {
        'floor_holes': [],
        'wall_floor_gaps': [],
        'spawns_in_walls': [],
        'doors_to_nowhere': [],
        'oob_exits': []
    }
    
    # Check spawns inside walls (would need collision test)
    for spawn in spawns:
        holes['spawns_in_walls'].append({
            'spawn': spawn,
            'note': 'Requires collision test to verify'
        })
    
    # Check doors to nowhere - doors that don't connect two rooms
    for door in doors:
        holes['doors_to_nowhere'].append({
            'door': door,
            'note': 'Requires room graph analysis to verify'
        })
    
    # Check OOB exits - triggers/volumes leading outside world bounds
    if bounds:
        min_x, min_y, min_z = bounds['min']
        max_x, max_y, max_z = bounds['max']
        for trigger in triggers:
            ox, oy, oz = trigger['origin']
            if ox < min_x or ox > max_x or oy < min_y or oy > max_y or oz < min_z or oz > max_z:
                holes['oob_exits'].append({
                    'trigger': trigger,
                    'note': 'Trigger origin outside world bounds'
                })
    
    return holes


def draw_topdown(entities, out_path, grid=64):
    """Draw top-down floor plan as PNG."""
    if not PIL_AVAILABLE:
        print('PIL not available, cannot draw')
        return False
    
    bounds = get_world_bounds(entities)
    if not bounds:
        print('Could not determine world bounds')
        return False
    
    min_x, min_y, min_z = bounds['min']
    max_x, max_y, max_z = bounds['max']
    
    width = int((max_x - min_x) / grid) + 1
    height = int((max_y - min_y) / grid) + 1
    
    # Limit image size
    max_dim = 4096
    if width > max_dim or height > max_dim:
        scale = max_dim / max(width, height)
        width = int(width * scale)
        height = int(height * scale)
        grid = grid / scale
    
    img = Image.new('RGB', (width, height), (20, 20, 30))
    draw = ImageDraw.Draw(img)
    
    # Draw brushmodels
    for ent in entities:
        classname = ent.get('classname', '')
        if classname in ('script_brushmodel', 'brushmodel', 'script_model'):
            origin = ent.get('origin')
            if origin:
                x = int((origin[0] - min_x) / grid)
                y = int((origin[1] - min_y) / grid)
                if 0 <= x < width and 0 <= y < height:
                    # Draw as small square
                    color = (100, 180, 100) if classname == 'script_brushmodel' else (100, 100, 180)
                    draw.rectangle([x-2, y-2, x+2, y+2], fill=color)
    
    # Draw spawns
    for spawn in find_spawns(entities):
        origin = spawn['origin']
        x = int((origin[0] - min_x) / grid)
        y = int((origin[1] - min_y) / grid)
        if 0 <= x < width and 0 <= y < height:
            draw.ellipse([x-4, y-4, x+4, y+4], fill=(255, 255, 0), outline=(255, 200, 0))
    
    # Draw doors
    for door in find_doors(entities):
        origin = door['origin']
        x = int((origin[0] - min_x) / grid)
        y = int((origin[1] - min_y) / grid)
        if 0 <= x < width and 0 <= y < height:
            draw.rectangle([x-6, y-2, x+6, y+2], fill=(200, 100, 200))
    
    img.save(out_path)
    print('Saved top-down to', out_path, '(%dx%d)' % (width, height))
    return True


# =====================================================================================================
# BLOCKER 5 IMPROVEMENTS: Navmesh/Stairs/Bridges/Railings (12-05)
# =====================================================================================================

def generate_navmesh(entities, grid=64, height_tolerance=16):
    """Generate navmesh cells from floor brushmodels.
    
    Returns dict with cells, connections, and metadata for BO7 navmesh."""
    bounds = get_world_bounds(entities)
    if not bounds:
        return {'error': 'Could not determine world bounds'}
    
    min_x, min_y, min_z = bounds['min']
    max_x, max_y, max_z = bounds['max']
    
    # Collect floor brushmodels
    floors = []
    for ent in entities:
        classname = ent.get('classname', '')
        if classname in ('script_brushmodel', 'brushmodel', 'script_model'):
            origin = ent.get('origin')
            angles = ent.get('angles', [0, 0, 0])
            if origin and len(origin) >= 3:
                pitch = abs(angles[0]) if angles else 0
                roll = abs(angles[2]) if len(angles) > 2 else 0
                # Heuristic: horizontal surfaces (pitch/roll near 0) are floors
                if pitch < 15 and roll < 15:
                    floors.append({
                        'origin': origin,
                        'angles': angles,
                        'model': ent.get('model', ''),
                        'targetname': ent.get('targetname', '')
                    })
    
    # Voxelize floors into grid cells
    width = int((max_x - min_x) / grid) + 1
    height = int((max_y - min_y) / grid) + 1
    
    cells = {}
    for floor in floors:
        ox, oy, oz = floor['origin']
        # Simple approximation: treat as flat rectangle
        # Real implementation would use brush collision data
        cell_x = int((ox - min_x) / grid)
        cell_y = int((oy - min_y) / grid)
        cell_z = int((oz - min_z) / (height_tolerance))
        
        if 0 <= cell_x < width and 0 <= cell_y < height:
            key = f"{cell_x},{cell_y},{cell_z}"
            if key not in cells or oz > cells[key]['world_z']:
                cells[key] = {
                    'x': cell_x,
                    'y': cell_y,
                    'z': cell_z,
                    'world_z': oz,
                    'model': floor['model']
                }
    
    # Generate connections (4-way + diagonals)
    connections = {}
    for cell_key, cell in cells.items():
        cx, cy, cz = map(int, cell_key.split(','))
        neighbors = []
        for dx, dy in [(1,0), (-1,0), (0,1), (0,-1), (1,1), (1,-1), (-1,1), (-1,-1)]:
            nx, ny = cx + dx, cy + dy
            # Check same level
            neighbor_key = f"{nx},{ny},{cz}"
            if neighbor_key in cells:
                neighbors.append({'cell': [nx, ny, cz], 'type': 'walk'})
            # Check level transitions (stairs/ramps)
            for dz in [-1, 1]:
                neighbor_key_up = f"{nx},{ny},{cz + dz}"
                if neighbor_key_up in cells:
                    neighbors.append({'cell': [nx, ny, cz + dz], 'type': 'climb' if dz > 0 else 'drop'})
        
        if neighbors:
            connections[cell_key] = neighbors
    
    # Find connected components
    visited = set()
    components = []
    for cell_key in cells:
        if cell_key in visited:
            continue
        component = []
        stack = [cell_key]
        while stack:
            current = stack.pop()
            if current in visited:
                continue
            visited.add(current)
            component.append(current)
            for conn in connections.get(current, []):
                conn_key = f"{conn['cell'][0]},{conn['cell'][1]},{conn['cell'][2]}"
                if conn_key not in visited:
                    stack.append(conn_key)
        components.append(component)
    
    return {
        'grid_size': grid,
        'height_tolerance': height_tolerance,
        'bounds': bounds,
        'cells': list(cells.values()),
        'connections': connections,
        'components': components,
        'cell_count': len(cells),
        'component_count': len(components)
    }


def detect_stairs(entities, min_rise=12, max_rise=28):
    """Detect stair entities from brushmodels with slope."""
    stairs = []
    
    for ent in entities:
        classname = ent.get('classname', '')
        if classname in ('script_brushmodel', 'brushmodel', 'script_model'):
            origin = ent.get('origin')
            angles = ent.get('angles', [0, 0, 0])
            targetname = ent.get('targetname', '')
            model = ent.get('model', '')
            
            if origin and len(origin) >= 3:
                pitch = angles[0] if angles else 0
                roll = angles[2] if len(angles) > 2 else 0
                
                # Check for explicit slope angles
                has_slope = (abs(pitch) > 5 or abs(roll) > 5) and (abs(pitch) < 60 and abs(roll) < 60)
                
                # Check for stair/step/railing in model or targetname (for imp_* props without pitch)
                is_stair_model = any(kw in model.lower() for kw in ('stair', 'step', 'railing'))
                is_stair_name = any(kw in targetname.lower() for kw in ('stair', 'step', 'railing', 'ramp'))
                is_stair_prop = ent.get('is_stair_prop', False)
                
                if has_slope or is_stair_model or is_stair_name or is_stair_prop:
                    # Estimate rise from model name or targetname
                    rise = min_rise
                    if any(kw in targetname.lower() for kw in ('stair', 'step')) or is_stair_model or is_stair_prop:
                        rise = 16
                    elif 'ramp' in targetname.lower():
                        rise = 12
                    
                    stair_type = 'stairs'
                    if has_slope:
                        stair_type = 'stairs' if abs(pitch) > abs(roll) else 'ramp'
                    elif 'ramp' in targetname.lower():
                        stair_type = 'ramp'
                    
                    stairs.append({
                        'origin': origin,
                        'angles': angles,
                        'targetname': targetname,
                        'model': model,
                        'pitch': pitch,
                        'roll': roll,
                        'estimated_rise': rise,
                        'type': stair_type
                    })
    
    return stairs


def detect_bridges(entities, max_width=128, min_length=256):
    """Detect narrow platforms/bridges from floor brushmodels.
    
    A bridge is a narrow platform (one dimension <= max_width) that spans
    a gap between two larger floor areas."""
    bounds = get_world_bounds(entities)
    if not bounds:
        return []
    
    # Collect horizontal surfaces with dimensions
    floors = []
    for ent in entities:
        classname = ent.get('classname', '')
        if classname in ('script_brushmodel', 'brushmodel', 'script_model'):
            origin = ent.get('origin')
            angles = ent.get('angles', [0, 0, 0])
            half = ent.get('half', [0, 0, 0])
            if origin and len(origin) >= 3:
                pitch = abs(angles[0]) if angles else 0
                roll = abs(angles[2]) if len(angles) > 2 else 0
                if pitch < 10 and roll < 10:
                    # Calculate full dimensions
                    width = half[0] * 2
                    depth = half[1] * 2
                    height = half[2] * 2
                    
                    # Check if this is a narrow platform (bridge candidate)
                    is_narrow = min(width, depth) <= max_width
                    is_long = max(width, depth) >= min_length
                    
                    floors.append({
                        'origin': origin,
                        'angles': angles,
                        'half': half,
                        'width': width,
                        'depth': depth,
                        'height': height,
                        'is_narrow': is_narrow,
                        'is_long': is_long,
                        'model': ent.get('model', ''),
                        'targetname': ent.get('targetname', ''),
                        'kind': ent.get('kind', ''),
                        'purpose': ent.get('purpose', '')
                    })
    
    if len(floors) < 2:
        return []
    
    # Separate narrow platforms (bridge candidates) from regular floors
    narrow_platforms = [f for f in floors if f['is_narrow'] and f['is_long']]
    regular_floors = [f for f in floors if not f['is_narrow'] or not f['is_long']]
    
    if not narrow_platforms:
        return []
    
    # Group by similar Z height
    from collections import defaultdict
    height_groups = defaultdict(list)
    for platform in narrow_platforms:
        oz = platform['origin'][2]
        group_key = round(oz / 32) * 32
        height_groups[group_key].append(platform)
    
    bridges = []
    for height, group in height_groups.items():
        if len(group) < 1:
            continue
        
        # For each narrow platform, check if it connects two regular floor areas
        for platform in group:
            ox, oy, oz = platform['origin']
            px, py = platform['width'] / 2, platform['depth'] / 2
            
            # Determine platform orientation and endpoints
            # The long axis is the bridge direction
            if platform['width'] > platform['depth']:
                # Long along X
                end1 = [ox - px, oy, oz]
                end2 = [ox + px, oy, oz]
            else:
                # Long along Y
                end1 = [ox, oy - py, oz]
                end2 = [ox, oy + py, oz]
            
            # Check if both ends are near regular floors (connection points)
            connected_floors = 0
            for end in [end1, end2]:
                for rf in regular_floors:
                    rx, ry, rz = rf['origin']
                    rhx, rhy = rf['width'] / 2, rf['depth'] / 2
                    # Check if end point is within the regular floor bounds
                    if (abs(end[0] - rx) <= rhx + 32 and 
                        abs(end[1] - ry) <= rhy + 32 and
                        abs(end[2] - rz) <= 32):
                        connected_floors += 1
                        break
            
            # Must connect at least 2 distinct floor areas (or span a gap)
            if connected_floors >= 1:
                dist = ((end2[0] - end1[0])**2 + (end2[1] - end1[1])**2)**0.5
                if dist >= min_length:
                    mid_x = (end1[0] + end2[0]) / 2
                    mid_y = (end1[1] + end2[1]) / 2
                    mid_z = (end1[2] + end2[2]) / 2
                    
                    bridges.append({
                        'start': end1,
                        'end': end2,
                        'midpoint': [mid_x, mid_y, mid_z],
                        'length': dist,
                        'height': height,
                        'width': min(platform['width'], platform['depth']),
                        'platform_origin': platform['origin'],
                        'platform_half': platform['half'],
                        'start_model': platform['model'],
                        'end_model': platform['model']
                    })
    
    return bridges


def detect_railings(entities, edge_threshold=32):
    """Detect railing positions from floor edges with drop-offs."""
    bounds = get_world_bounds(entities)
    if not bounds:
        return []
    
    # Collect horizontal surfaces
    floors = []
    for ent in entities:
        classname = ent.get('classname', '')
        if classname in ('script_brushmodel', 'brushmodel', 'script_model'):
            origin = ent.get('origin')
            angles = ent.get('angles', [0, 0, 0])
            if origin and len(origin) >= 3:
                pitch = abs(angles[0]) if angles else 0
                roll = abs(angles[2]) if len(angles) > 2 else 0
                if pitch < 10 and roll < 10:
                    floors.append({
                        'origin': origin,
                        'angles': angles,
                        'model': ent.get('model', ''),
                        'targetname': ent.get('targetname', '')
                    })
    
    # Build spatial index
    from collections import defaultdict
    floor_grid = defaultdict(list)
    for floor in floors:
        ox, oy, oz = floor['origin']
        gx, gy = int(ox / 64), int(oy / 64)
        floor_grid[(gx, gy)].append(floor)
    
    railings = []
    for floor in floors:
        ox, oy, oz = floor['origin']
        gx, gy = int(ox / 64), int(oy / 64)
        
        # Check 4 directions for edge
        for dx, dy in [(1,0), (-1,0), (0,1), (0,-1)]:
            neighbor_floors = floor_grid.get((gx + dx, gy + dy), [])
            
            has_support = False
            for nf in neighbor_floors:
                if abs(nf['origin'][2] - oz) < edge_threshold:
                    has_support = True
                    break
            
            if not has_support and neighbor_floors:
                # Has neighbor but significant height difference = railing needed
                railings.append({
                    'position': [ox, oy, oz],
                    'direction': [dx, dy, 0],
                    'height': oz,
                    'model': floor['model']
                })
            elif not neighbor_floors:
                # No neighbor floor = edge of map, may need railing
                railings.append({
                    'position': [ox, oy, oz],
                    'direction': [dx, dy, 0],
                    'height': oz,
                    'model': floor['model'],
                    'edge_type': 'map_boundary'
                })
    
    return railings


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd', choices=['read', 'bounds', 'floors', 'spawns', 'doors', 'triggers', 'stuck-spots', 'holes', 'draw', 'navmesh', 'stairs', 'bridges', 'railings'])
    ap.add_argument('input', nargs='?')
    ap.add_argument('output', nargs='?')
    ap.add_argument('--json', help='write JSON output')
    ap.add_argument('--out', help='output file for draw')
    ap.add_argument('--grid', type=int, default=64)
    a = ap.parse_args()
    
    if not a.input:
        print('Usage: newnav_map_analysis.py <cmd> <entities_json> [options]')
        return 1
    
    entities = load_entities(a.input)
    print('Loaded %d entities from %s' % (len(entities), a.input))
    
    if a.cmd == 'read':
        if a.json:
            with open(a.json, 'w') as fh:
                json.dump(entities, fh, indent=2)
            print('Wrote JSON to', a.json)
        return 0
    
    elif a.cmd == 'bounds':
        bounds = get_world_bounds(entities)
        if a.json:
            with open(a.json, 'w') as fh:
                json.dump(bounds, fh, indent=2)
            print('Wrote JSON to', a.json)
        else:
            print(json.dumps(bounds, indent=2))
        return 0
    
    elif a.cmd == 'floors':
        res = find_floors_walls(entities)
        if a.json:
            with open(a.json, 'w') as fh:
                json.dump(res, fh, indent=2)
            print('Wrote JSON to', a.json)
        else:
            print(json.dumps(res, indent=2))
        return 0
    
    elif a.cmd == 'spawns':
        res = find_spawns(entities)
        if a.json:
            with open(a.json, 'w') as fh:
                json.dump(res, fh, indent=2)
            print('Wrote JSON to', a.json)
        else:
            print(json.dumps(res, indent=2))
        return 0
    
    elif a.cmd == 'doors':
        res = find_doors(entities)
        if a.json:
            with open(a.json, 'w') as fh:
                json.dump(res, fh, indent=2)
            print('Wrote JSON to', a.json)
        else:
            print(json.dumps(res, indent=2))
        return 0
    
    elif a.cmd == 'triggers':
        res = find_triggers(entities)
        if a.json:
            with open(a.json, 'w') as fh:
                json.dump(res, fh, indent=2)
            print('Wrote JSON to', a.json)
        else:
            print(json.dumps(res, indent=2))
        return 0
    
    elif a.cmd == 'stuck-spots':
        res = find_stuck_spots(entities, a.grid)
        if a.json:
            with open(a.json, 'w') as fh:
                json.dump(res, fh, indent=2)
            print('Wrote JSON to', a.json)
        else:
            print(json.dumps(res, indent=2))
        return 0
    
    elif a.cmd == 'holes':
        res = find_holes(entities)
        if a.json:
            with open(a.json, 'w') as fh:
                json.dump(res, fh, indent=2)
            print('Wrote JSON to', a.json)
        else:
            print(json.dumps(res, indent=2))
        return 0
    
    elif a.cmd == 'draw':
        if not a.out:
            print('Usage: newnav_map_analysis.py draw <entities_json> --out floor.png [--grid 64]')
            return 1
        draw_topdown(entities, a.out, a.grid)
        return 0
    
    # Blocker 5: Navmesh/Stairs/Bridges/Railings (12-05)
    elif a.cmd == 'navmesh':
        res = generate_navmesh(entities, a.grid)
        if a.json:
            with open(a.json, 'w') as fh:
                json.dump(res, fh, indent=2)
            print('Wrote JSON to', a.json)
        else:
            print(json.dumps(res, indent=2))
        return 0
    
    elif a.cmd == 'stairs':
        res = detect_stairs(entities)
        if a.json:
            with open(a.json, 'w') as fh:
                json.dump(res, fh, indent=2)
            print('Wrote JSON to', a.json)
        else:
            print(json.dumps(res, indent=2))
        return 0
    
    elif a.cmd == 'bridges':
        res = detect_bridges(entities)
        if a.json:
            with open(a.json, 'w') as fh:
                json.dump(res, fh, indent=2)
            print('Wrote JSON to', a.json)
        else:
            print(json.dumps(res, indent=2))
        return 0
    
    elif a.cmd == 'railings':
        res = detect_railings(entities)
        if a.json:
            with open(a.json, 'w') as fh:
                json.dump(res, fh, indent=2)
            print('Wrote JSON to', a.json)
        else:
            print(json.dumps(res, indent=2))
        return 0
    
    return 1


if __name__ == '__main__':
    sys.exit(main())