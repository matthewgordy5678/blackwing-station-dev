"""newhost_anti_check.py - Independent reader for Anti's writers, report differences.

Usage:
  py -3 tools/newhost_anti_check.py compare <anti_json> <our_json> --json out.json
  py -3 tools/newhost_anti_check.py validate <anti_json> --json out.json
"""
import argparse
import json
import os
import sys


def load_json(path):
    with open(path, 'r') as fh:
        return json.load(fh)


def compare_structure(anti_data, our_data, path=''):
    """Recursively compare two JSON structures."""
    diffs = []
    
    if type(anti_data) != type(our_data):
        diffs.append({'path': path, 'type': 'type_mismatch', 'anti': type(anti_data).__name__, 'our': type(our_data).__name__})
        return diffs
    
    if isinstance(anti_data, dict):
        all_keys = set(anti_data.keys()) | set(our_data.keys())
        for key in all_keys:
            new_path = '%s.%s' % (path, key) if path else key
            if key not in anti_data:
                diffs.append({'path': new_path, 'type': 'missing_in_anti', 'our': our_data[key]})
            elif key not in our_data:
                diffs.append({'path': new_path, 'type': 'missing_in_our', 'anti': anti_data[key]})
            else:
                diffs.extend(compare_structure(anti_data[key], our_data[key], new_path))
    
    elif isinstance(anti_data, list):
        if len(anti_data) != len(our_data):
            diffs.append({'path': path, 'type': 'list_length_mismatch', 'anti_len': len(anti_data), 'our_len': len(our_data)})
        for i, (a, o) in enumerate(zip(anti_data, our_data)):
            diffs.extend(compare_structure(a, o, '%s[%d]' % (path, i)))
    
    else:
        # Primitive values
        if anti_data != our_data:
            diffs.append({'path': path, 'type': 'value_mismatch', 'anti': anti_data, 'our': our_data})
    
    return diffs


def validate_anti_output(anti_data):
    """Validate Anti's output structure."""
    issues = []
    
    # Check required top-level keys
    required_keys = ['zombie_spawns', 'player_spawns', 'zones', 'volumes', 'doors', 'power', 'perks', 'mystery_box', 'pack_a_punch']
    for key in required_keys:
        if key not in anti_data:
            issues.append('Missing required key: %s' % key)
    
    # Validate each section
    if 'zombie_spawns' in anti_data:
        for i, spawn in enumerate(anti_data['zombie_spawns']):
            if 'origin' not in spawn or len(spawn['origin']) != 3:
                issues.append('zombie_spawns[%d] missing valid origin' % i)
            if 'targetname' not in spawn:
                issues.append('zombie_spawns[%d] missing targetname' % i)
    
    if 'player_spawns' in anti_data:
        for i, spawn in enumerate(anti_data['player_spawns']):
            if 'origin' not in spawn or len(spawn['origin']) != 3:
                issues.append('player_spawns[%d] missing valid origin' % i)
    
    if 'zones' in anti_data:
        for i, zone in enumerate(anti_data['zones']):
            if 'targetname' not in zone:
                issues.append('zones[%d] missing targetname' % i)
            if 'origin' not in zone or len(zone['origin']) != 3:
                issues.append('zones[%d] missing valid origin' % i)
    
    if 'doors' in anti_data:
        for i, door in enumerate(anti_data['doors']):
            if 'targetname' not in door:
                issues.append('doors[%d] missing targetname' % i)
            if 'cost' not in door:
                issues.append('doors[%d] missing cost' % i)
    
    return issues


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd', choices=['compare', 'validate'])
    ap.add_argument('input1', nargs='?')
    ap.add_argument('input2', nargs='?')
    ap.add_argument('--json', help='write JSON output')
    a = ap.parse_args()
    
    if a.cmd == 'compare':
        if not a.input1 or not a.input2:
            print('Usage: newhost_anti_check.py compare <anti_json> <our_json> [--json out.json]')
            return 1
        anti = load_json(a.input1)
        our = load_json(a.input2)
        diffs = compare_structure(anti, our)
        result = {
            'total_differences': len(diffs),
            'differences': diffs[:100]  # Limit output
        }
    elif a.cmd == 'validate':
        if not a.input1:
            print('Usage: newhost_anti_check.py validate <anti_json> [--json out.json]')
            return 1
        anti = load_json(a.input1)
        issues = validate_anti_output(anti)
        result = {
            'valid': len(issues) == 0,
            'issues': issues
        }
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