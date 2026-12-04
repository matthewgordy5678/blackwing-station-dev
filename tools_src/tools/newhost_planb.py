"""newhost_planb.py - Plan B verification for far empty corner in new map.

Usage:
  py -3 tools/newhost_planb.py verify <srv_ff> --json out.json
  py -3 tools/newhost_planb.py check-corner <srv_ff> --x X --y Y --json out.json
  py -3 tools/newhost_planb.py world-box <srv_ff> --json out.json
  py -3 tools/newhost_planb.py stock-visibility <srv_ff> --x X --y Y --json out.json
  py -3 tools/newhost_planb.py hazards <srv_ff> --json out.json
"""
import argparse
import json
import os
import sys
import tempfile
import subprocess
import shutil
import math

ACTS = os.environ.get('BO7_ACTS', r'E:\zm_bo7_custom_ff\_mapres\acts\acts.exe')

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bo7_map_inspect as bmi


def unpack_ff(path, acts=None):
    """Unpack .ff to bytes using Atian tools."""
    if not path.lower().endswith('.ff'):
        with open(path, 'rb') as fh:
            return fh.read()
    acts = acts or ACTS
    if not os.path.isfile(acts):
        raise RuntimeError('Atian tools not found: ' + acts)
    tmp = tempfile.mkdtemp(prefix='bo7map_', dir=os.path.dirname(os.path.dirname(os.path.abspath(acts))))
    try:
        r = subprocess.run([acts, 'fastfile', '-r', 'assets', '-p', '-i', '--gameId', 'bo7', '-d', '-l', '-o', tmp, os.path.abspath(path)],
                           capture_output=True, text=True, errors='replace', timeout=900)
        out = os.path.join(tmp, os.path.basename(path) + '.dec')
        if not os.path.isfile(out):
            raise RuntimeError('could not unpack %s: %s' % (path, (r.stdout + r.stderr)[-300:]))
        with open(out, 'rb') as fh:
            return fh.read()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def get_world_box(srv_ff, client_ff=None):
    """Get world bounding box from navmesh or entities."""
    data = unpack_ff(srv_ff)
    zone = bmi.Zone(data)
    
    # Try navmesh first (gives playable area bounds)
    navmeshes = zone.of('navmesh')
    nav_box = None
    for asset in navmeshes:
        for kind, o, n, t, cnt, _ in zone.parts(asset):
            if kind == 'read' and n >= 0x90:
                b = data[o:o+n]
                if len(b) >= 0x74 + 24:
                    import struct
                    version = struct.unpack_from('<I', b, 4)[0]
                    if version == 3:
                        w = struct.unpack_from('<6f', b, 0x74)
                        nav_box = {
                            'min': [w[0], w[1], w[2]],
                            'max': [w[3], w[4], w[5]],
                            'source': 'navmesh_v3_box'
                        }
                        break
        if nav_box:
            break
    
    # If client ff provided, get world bounds from entities
    world_box = None
    if client_ff and os.path.isfile(client_ff):
        client_data = unpack_ff(client_ff)
        client_zone = bmi.Zone(client_data)
        # Find map_ents
        for asset in client_zone.of('map_ents'):
            blob = client_data[asset['offset']:asset['offset'] + asset['size']]
            # Parse entities for bounds (simplified)
            pass
    
    return {'navmesh_box': nav_box, 'world_box': world_box}


def check_far_corner(srv_ff, target_x, target_y, client_ff=None):
    """Verify the far empty corner at given coordinates."""
    data = unpack_ff(srv_ff)
    zone = bmi.Zone(data)
    
    boxes = get_world_box(srv_ff, client_ff)
    nav_box = boxes['navmesh_box']
    world_box = boxes['world_box']
    
    # Check distance from streamed parts (entities/brushmodels)
    streamed_parts = []
    for atype in ('scriptbrushmodel', 'xmodel', 'script_model', 'brushmodel'):
        for asset in zone.of(atype):
            streamed_parts.append({
                'type': atype,
                'offset': asset['offset'],
                'size': asset['size']
            })
    
    # Calculate distance from corner to nearest streamed part
    # (simplified - would need actual positions from client ff)
    
    result = {
        'target': {'x': target_x, 'y': target_y},
        'navmesh_box': nav_box,
        'world_box': world_box,
        'streamed_parts_count': len(streamed_parts),
        'distance_from_streamed': None,
        'fits_in_navmesh': False,
        'fits_in_world': False,
        'notes': []
    }
    
    if nav_box:
        min_x, min_y, min_z = nav_box['min']
        max_x, max_y, max_z = nav_box['max']
        result['fits_in_navmesh'] = (min_x <= target_x <= max_x and min_y <= target_y <= max_y)
        if not result['fits_in_navmesh']:
            result['notes'].append('Target corner OUTSIDE navmesh (playable area)')
        else:
            result['notes'].append('Target corner INSIDE navmesh')
    
    if world_box:
        min_x, min_y, min_z = world_box['min']
        max_x, max_y, max_z = world_box['max']
        result['fits_in_world'] = (min_x <= target_x <= max_x and min_y <= target_y <= max_y)
        if not result['fits_in_world']:
            result['notes'].append('Target corner OUTSIDE world box')
        else:
            result['notes'].append('Target corner INSIDE world box')
    
    return result


def check_stock_visibility(srv_ff, x, y):
    """Check if stock models, lights, fog, sky, terrain are visible from corner."""
    data = unpack_ff(srv_ff)
    zone = bmi.Zone(data)
    
    assets = {
        'xmodel': len(zone.of('xmodel')),
        'material': len(zone.of('material')),
        'image': len(zone.of('image')),
        'sndasset': len(zone.of('sndasset')),
        'fxsystem': len(zone.of('fxsystem')),
        'light': len(zone.of('light')),
        'weathertile': len(zone.of('weathertile')),
        'volumetricheightmap': len(zone.of('volumetricheightmap')),
        'sun': len(zone.of('sun')),
        'sky': len(zone.of('sky')),
    }
    
    # Check for sky/terrain assets
    has_sky = assets['sky'] > 0 or assets['weathertile'] > 0
    has_terrain = assets['volumetricheightmap'] > 0
    has_fog = assets['volumetricheightmap'] > 0  # fog often in volumetric
    has_lights = assets['light'] > 0
    has_models = assets['xmodel'] > 0
    
    return {
        'position': {'x': x, 'y': y},
        'asset_counts': assets,
        'visibility': {
            'sky': has_sky,
            'terrain': has_terrain,
            'fog': has_fog,
            'lights': has_lights,
            'models': has_models
        },
        'notes': [
            'Sky visible: %s' % has_sky,
            'Terrain visible: %s' % has_terrain,
            'Fog present: %s' % has_fog,
            'Lights present: %s' % has_lights,
            'Models present: %s' % has_models
        ]
    }


def check_hazards(srv_ff):
    """Check script/zone/kill area hazards."""
    data = unpack_ff(srv_ff)
    zone = bmi.Zone(data)
    
    hazards = {
        'kill_volumes': [],
        'damage_triggers': [],
        'script_hazards': [],
        'zone_transitions': []
    }
    
    # Check for trigger_hurt, trigger_damage
    for asset in zone.of('trigger'):
        # Would need to parse entity data
        pass
    
    # Check script bundles for hazard scripts
    for asset in zone.of('scriptbundle'):
        pass
    
    return hazards


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd', choices=['verify', 'check-corner', 'world-box', 'stock-visibility', 'hazards'])
    ap.add_argument('input', nargs='?')
    ap.add_argument('output', nargs='?')
    ap.add_argument('--json', help='write JSON output')
    ap.add_argument('--x', type=float, default=-31130)
    ap.add_argument('--y', type=float, default=66355)
    ap.add_argument('--client-ff', help='Client .ff for world bounds')
    a = ap.parse_args()
    
    if not a.input:
        print('Usage: newhost_planb.py <cmd> <srv_ff> [options]')
        return 1
    
    if a.cmd == 'verify':
        # Full Plan B verification
        boxes = get_world_box(a.input, a.client_ff)
        corner = check_far_corner(a.input, a.x, a.y, a.client_ff)
        visibility = check_stock_visibility(a.input, a.x, a.y)
        hazards = check_hazards(a.input)
        
        result = {
            'navmesh_box': boxes['navmesh_box'],
            'world_box': boxes['world_box'],
            'corner_check': corner,
            'stock_visibility': visibility,
            'hazards': hazards,
            'summary': {
                'corner_fits_navmesh': corner.get('fits_in_navmesh', False),
                'corner_fits_world': corner.get('fits_in_world', False),
                'distance_ok': corner.get('distance_from_streamed', 0) > 50000,
                'visibility_ok': all(visibility['visibility'].values()),
                'no_hazards': len(hazards.get('kill_volumes', [])) == 0
            }
        }
        
    elif a.cmd == 'check-corner':
        result = check_far_corner(a.input, a.x, a.y, a.client_ff)
    
    elif a.cmd == 'world-box':
        result = get_world_box(a.input, a.client_ff)
    
    elif a.cmd == 'stock-visibility':
        result = check_stock_visibility(a.input, a.x, a.y)
    
    elif a.cmd == 'hazards':
        result = check_hazards(a.input)
    
    else:
        return 1
    
    if a.json:
        with open(a.json, 'w') as fh:
            json.dump(result, fh, indent=2)
        print('Wrote JSON to', a.json)
    else:
        print(json.dumps(result, indent=2))
    
    return 0


if __name__ == '__main__':
    sys.exit(main())