"""newnav_zombie_needs.py - Extract minimal zone/spawn/volume entries for zombie rounds.

Usage:
  py -3 tools/newnav_zombie_needs.py extract <entities_json> --json out.json
  py -3 tools/newnav_zombie_needs.py validate <entities_json> --json out.json
  py -3 tools/newnav_zombie_needs.py template --out zombie_template.json
"""
import argparse
import json
import os
import sys


def _entity_key(item, fields):
    values = []
    for field in fields:
        value = item.get(field)
        if isinstance(value, list):
            value = tuple(value)
        values.append(value)
    return tuple(values)


def _dedupe(items, fields):
    seen = set()
    result = []
    for item in items:
        key = _entity_key(item, fields)
        if key in seen:
            continue
        seen.add(key)
        result.append(item)
    return result


def load_entities(json_path):
    """Load entities from JSON file."""
    with open(json_path, 'r') as fh:
        return json.load(fh)


def extract_zombie_requirements(entities):
    """Extract minimal zone/spawn/volume entries needed for zombie rounds."""
    
    # Zombie spawn points
    spawn_points = []
    for ent in entities:
        cn = ent.get('classname', '')
        tn = ent.get('targetname', '')
        origin = ent.get('origin', [0, 0, 0])
        angles = ent.get('angles', [0, 0, 0])
        
        if cn == 'info_player_start' or 'zombie_spawn' in tn.lower() or 'spawn_zombie' in tn.lower():
            spawn_points.append({
                'targetname': tn,
                'origin': origin,
                'angles': angles,
                'spawntype': ent.get('spawntype', 'zombie'),
                'team': ent.get('team', 'axis'),
                'required': True
            })
    
    # Player spawn points
    player_spawns = []
    for ent in entities:
        cn = ent.get('classname', '')
        tn = ent.get('targetname', '')
        origin = ent.get('origin', [0, 0, 0])
        angles = ent.get('angles', [0, 0, 0])
        
        if cn == 'info_player_start' or 'player_spawn' in tn.lower():
            player_spawns.append({
                'targetname': tn,
                'origin': origin,
                'angles': angles,
                'required': True
            })
    
    # Zones (for spawn zone assignment)
    zones = []
    for ent in entities:
        cn = ent.get('classname', '')
        tn = ent.get('targetname', '')
        
        if cn in ('script_struct_zone_def', 'trigger_zone', 'zone') or 'zone' in tn.lower():
            zones.append({
                'targetname': tn,
                'classname': cn,
                'origin': ent.get('origin', [0, 0, 0]),
                'volume': ent.get('volume', ''),
                'required': True
            })
    
    # Volumes (trigger volumes for gameplay)
    volumes = []
    for ent in entities:
        cn = ent.get('classname', '')
        tn = ent.get('targetname', '')
        
        if cn in ('trigger_multiple', 'trigger_once', 'trigger_hurt', 'trigger_use', 
                  'trigger_use_touch', 'trigger_damage', 'info_volume'):
            volumes.append({
                'targetname': tn,
                'classname': cn,
                'origin': ent.get('origin', [0, 0, 0]),
                'spawnflags': ent.get('spawnflags', 0),
                'wait': ent.get('wait', -1),
                'dmg': ent.get('dmg', 0),
                'required': 'required' in tn.lower() or 'main' in tn.lower()
            })
    
    # Door entities (for door-based progression)
    doors = []
    for ent in entities:
        cn = ent.get('classname', '')
        tn = ent.get('targetname', '')
        
        if cn in ('script_brushmodel', 'brushmodel') and any(kw in tn.lower() for kw in ('door', 'gate', 'buy', 'barrier')):
            doors.append({
                'targetname': tn,
                'model': ent.get('model', ''),
                'origin': ent.get('origin', [0, 0, 0]),
                'angles': ent.get('angles', [0, 0, 0]),
                'cost': ent.get('cost', 0),
                'required': True
            })
    
    # Power switches / generators
    power = []
    for ent in entities:
        cn = ent.get('classname', '')
        tn = ent.get('targetname', '')
        
        if 'power' in tn.lower() or 'generator' in tn.lower() or cn in ('script_model', 'script_brushmodel'):
            if any(kw in tn.lower() for kw in ('power', 'generator', 'switch', 'electric')):
                power.append({
                    'targetname': tn,
                    'classname': cn,
                    'origin': ent.get('origin', [0, 0, 0]),
                    'model': ent.get('model', ''),
                    'required': True
                })
    
    # Perk machines
    perks = []
    for ent in entities:
        cn = ent.get('classname', '')
        tn = ent.get('targetname', '')
        
        if 'perk' in tn.lower() or 'vending' in tn.lower() or 'machine' in tn.lower():
            perks.append({
                'targetname': tn,
                'classname': cn,
                'origin': ent.get('origin', [0, 0, 0]),
                'model': ent.get('model', ''),
                'perk_type': ent.get('perk_type', ''),
                'cost': ent.get('cost', 0),
                'required': False
            })
    
    # Mystery box
    mystery_box = []
    for ent in entities:
        tn = ent.get('targetname', '')
        if 'box' in tn.lower() or 'mystery' in tn.lower() or 'random' in tn.lower():
            mystery_box.append({
                'targetname': tn,
                'classname': ent.get('classname', ''),
                'origin': ent.get('origin', [0, 0, 0]),
                'model': ent.get('model', ''),
                'required': True
            })
    
    # Pack-a-Punch
    pap = []
    for ent in entities:
        tn = ent.get('targetname', '')
        if 'pap' in tn.lower() or 'pack' in tn.lower() or 'punch' in tn.lower():
            pap.append({
                'targetname': tn,
                'classname': ent.get('classname', ''),
                'origin': ent.get('origin', [0, 0, 0]),
                'model': ent.get('model', ''),
                'required': True
            })
    
    return {
        'zombie_spawns': _dedupe(spawn_points, ('targetname', 'origin', 'angles', 'spawntype', 'team')),
        'player_spawns': _dedupe(player_spawns, ('targetname', 'origin', 'angles')),
        'zones': _dedupe(zones, ('targetname', 'classname', 'origin', 'volume')),
        'volumes': _dedupe(volumes, ('targetname', 'classname', 'origin', 'spawnflags', 'wait', 'dmg')),
        'doors': _dedupe(doors, ('targetname', 'model', 'origin', 'angles', 'cost')),
        'power': _dedupe(power, ('targetname', 'classname', 'origin', 'model')),
        'perks': _dedupe(perks, ('targetname', 'classname', 'origin', 'model', 'perk_type', 'cost')),
        'mystery_box': _dedupe(mystery_box, ('targetname', 'classname', 'origin', 'model')),
        'pack_a_punch': _dedupe(pap, ('targetname', 'classname', 'origin', 'model')),
        'summary': {
            'zombie_spawns': len(spawn_points),
            'player_spawns': len(player_spawns),
            'zones': len(zones),
            'volumes': len(volumes),
            'doors': len(doors),
            'power_switches': len(power),
            'perks': len(perks),
            'mystery_box': len(mystery_box),
            'pack_a_punch': len(pap)
        }
    }


def validate_zombie_setup(entities):
    """Validate that minimum requirements for zombie rounds are met."""
    reqs = extract_zombie_requirements(entities)
    
    issues = []
    warnings = []
    
    # Must have at least 1 player spawn
    if reqs['summary']['player_spawns'] == 0:
        issues.append('No player spawn points found (info_player_start)')
    
    # Must have at least 1 zombie spawn
    if reqs['summary']['zombie_spawns'] == 0:
        issues.append('No zombie spawn points found')
    
    # Must have at least 1 zone
    if reqs['summary']['zones'] == 0:
        warnings.append('No zones defined - zombies may not spawn correctly')
    
    # Must have power switch
    if reqs['summary']['power_switches'] == 0:
        warnings.append('No power switch found - power progression unavailable')
    
    # Must have mystery box
    if reqs['summary']['mystery_box'] == 0:
        warnings.append('No mystery box found')
    
    # Must have Pack-a-Punch
    if reqs['summary']['pack_a_punch'] == 0:
        warnings.append('No Pack-a-Punch found')
    
    # Should have at least 4 perks
    if reqs['summary']['perks'] < 4:
        warnings.append('Fewer than 4 perks found (%d)' % reqs['summary']['perks'])
    
    # Should have doors for progression
    if reqs['summary']['doors'] == 0:
        warnings.append('No doors/barriers found for room progression')
    
    return {
        'valid': len(issues) == 0,
        'issues': issues,
        'warnings': warnings,
        'requirements': reqs
    }


def create_template(out_path):
    """Create zombie requirements template JSON."""
    template = {
        'zombie_spawns': [
            {
                'targetname': 'zombie_spawn_zone1',
                'origin': [0, 0, 0],
                'angles': [0, 0, 0],
                'spawntype': 'zombie',
                'team': 'axis',
                'required': True
            }
        ],
        'player_spawns': [
            {
                'targetname': 'player_spawn_main',
                'origin': [0, 0, 0],
                'angles': [0, 0, 0],
                'required': True
            }
        ],
        'zones': [
            {
                'targetname': 'zone_start',
                'classname': 'script_struct_zone_def',
                'origin': [0, 0, 0],
                'volume': 'zone_start_volume',
                'required': True
            }
        ],
        'volumes': [
            {
                'targetname': 'zone_start_volume',
                'classname': 'trigger_multiple',
                'origin': [0, 0, 0],
                'spawnflags': 1,
                'wait': -1,
                'dmg': 0,
                'required': True
            }
        ],
        'doors': [
            {
                'targetname': 'door_buy_zone1',
                'model': 'door_model',
                'origin': [0, 0, 0],
                'angles': [0, 0, 0],
                'cost': 500,
                'required': True
            }
        ],
        'power': [
            {
                'targetname': 'power_switch_main',
                'classname': 'script_model',
                'origin': [0, 0, 0],
                'model': 'power_switch_model',
                'required': True
            }
        ],
        'perks': [
            {
                'targetname': 'perk_juggernog',
                'classname': 'script_model',
                'origin': [0, 0, 0],
                'model': 'perk_jugg_model',
                'perk_type': 'juggernog',
                'cost': 2500,
                'required': False
            }
        ],
        'mystery_box': [
            {
                'targetname': 'mystery_box_spawn',
                'classname': 'script_model',
                'origin': [0, 0, 0],
                'model': 'mystery_box_model',
                'required': True
            }
        ],
        'pack_a_punch': [
            {
                'targetname': 'pap_machine',
                'classname': 'script_model',
                'origin': [0, 0, 0],
                'model': 'pap_model',
                'required': True
            }
        ]
    }
    
    with open(out_path, 'w') as fh:
        json.dump(template, fh, indent=2)
    print('Wrote zombie template to', out_path)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd', choices=['extract', 'validate', 'template'])
    ap.add_argument('input', nargs='?')
    ap.add_argument('output', nargs='?')
    ap.add_argument('--json', help='write JSON output')
    ap.add_argument('--out', help='output file for template')
    a = ap.parse_args()
    
    if a.cmd == 'template':
        out = a.out or 'zombie_template.json'
        create_template(out)
        return 0
    
    if not a.input:
        print('Usage: newnav_zombie_needs.py <cmd> <entities_json> [options]')
        return 1
    
    entities = load_entities(a.input)
    print('Loaded %d entities from %s' % (len(entities), a.input))
    
    if a.cmd == 'extract':
        result = extract_zombie_requirements(entities)
    elif a.cmd == 'validate':
        result = validate_zombie_setup(entities)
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