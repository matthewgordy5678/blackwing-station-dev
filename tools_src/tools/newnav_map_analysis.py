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
    """Find door entities."""
    doors = []
    
    for i, ent in enumerate(entities):
        classname = ent.get('classname', '')
        targetname = ent.get('targetname', '')
        model = ent.get('model', '')
        origin = ent.get('origin', [0, 0, 0])
        angles = ent.get('angles', [0, 0, 0])
        
        # Doors are typically script_brushmodel with door-like targetnames
        if classname in ('script_brushmodel', 'brushmodel'):
            if any(kw in targetname.lower() for kw in ('door', 'gate', 'portal')):
                doors.append({
                    'index': i,
                    'classname': classname,
                    'targetname': targetname,
                    'model': model,
                    'origin': origin,
                    'angles': angles,
                    'state': ent.get('start_state', 'closed'),
                    'speed': ent.get('speed', 100),
                    'wait': ent.get('wait', -1),
                    'lip': ent.get('lip', 0),
                    'dmg': ent.get('dmg', 0)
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


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd', choices=['read', 'bounds', 'floors', 'spawns', 'doors', 'triggers', 'stuck-spots', 'holes', 'draw'])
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
    
    return 1


if __name__ == '__main__':
    sys.exit(main())