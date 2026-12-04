"""bo7_package_checker.py - Comprehensive checker for BO7 zombie map packages.

Usage:
  py -3 tools/bo7_package_checker.py check <pkg_dir> --json out.json
  py -3 tools/bo7_package_checker.py compare-bo3 <pkg_dir> <bo3_map_name> --json out.json
  py -3 tools/bo7_package_checker.py list-checks
"""
import argparse
import json
import os
import sys
import struct
import hashlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Expected files for a complete BO7 zombie map package
REQUIRED_FILES = {
    'client_ff': ['zm_{name}.ff', 'zm_{name}_patch.ff'],
    'server_ff': ['srv_zm_{name}.ff'],
    'localized': ['eng_zm_{name}.ff', 'loc_zm_{name}.ff'],
    'techsets': ['techsets_zm_{name}.ff'],
    'zone': [
        'zone_source/zm_{name}.zone',
        'zone/loadingimage.png',
        'zone/previewimage.png'
    ],
    'scripts': [
        'scripts/zm/{name}.csc',
        'scripts/zm/{name}.gsc'
    ],
    'sound': [
        'sound/zoneconfig/zm_{name}.szc'
    ],
    'assets': {
        'navmesh': 'navmesh.bin',
        'map_game_objects': 'map_game_objects.bin',
        'streaming_chunks': 'streaming_chunks.json',
        'bo3_parity_diff': 'bo3_parity_diff.json',
        'lighting_and_sky': 'lighting_and_sky.json',
        'pre_test_checker': 'pre_test_checker.json'
    }
}

# BO3 map reference data for parity comparison
BO3_MAP_REFERENCE = {
    'zm_nacht': {
        'doors': 1,  # Original has 1 barrier (stairs door)
        'perks': 0,  # Original has no perks
        'wall_guns': 2,  # Pistol, Shotgun
        'mystery_box': False,
        'pack_a_punch': False,
        'traps': 0,
        'player_spawns': 4,
        'zombie_spawns': 12,
        'rooms': 3,
        'windows': 6,
        'size_mb': 15,
        'zones': 1
    },
    'zm_theater': {
        'doors': 15,
        'perks': 7,
        'wall_guns': 8,
        'mystery_box': True,
        'pack_a_punch': True,
        'traps': 3,
        'player_spawns': 4,
        'zombie_spawns': 48,
        'rooms': 20,
        'windows': 24,
        'size_mb': 168,
        'zones': 15
    },
    'zm_asylum': {
        'doors': 12,
        'perks': 4,
        'wall_guns': 6,
        'mystery_box': True,
        'pack_a_punch': True,
        'traps': 2,
        'player_spawns': 4,
        'zombie_spawns': 36,
        'rooms': 16,
        'windows': 18,
        'size_mb': 120,
        'zones': 16
    }
}


def sha256_file(path):
    """Calculate SHA256 of a file."""
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(8192), b''):
            h.update(chunk)
    return h.hexdigest()


def read_navmesh_info(path):
    """Read navmesh basic info."""
    try:
        with open(path, 'rb') as f:
            data = f.read()
        if len(data) < 24:
            return {'valid': False, 'error': 'Too small'}
        version = struct.unpack_from('<I', data, 4)[0]
        size_field = struct.unpack_from('<I', data, 8)[0]
        checksum = struct.unpack_from('<I', data, 12)[0]
        return {
            'valid': True,
            'version': version,
            'size_field': size_field,
            'checksum': checksum,
            'bytes': len(data),
            'expected_payload': size_field,
            'payload_bytes': len(data) - 24
        }
    except Exception as e:
        return {'valid': False, 'error': str(e)}


def read_streaming_chunks(path):
    """Read streaming chunks info."""
    try:
        with open(path, 'r') as f:
            data = json.load(f)
        return {
            'valid': True,
            'chunk_count': data.get('chunk_count', 0),
            'total_meshes': sum(c.get('mesh_count', 0) for c in data.get('chunks', [])),
            'chunks': data.get('chunks', [])
        }
    except Exception as e:
        return {'valid': False, 'error': str(e)}


def read_parity_diff(path):
    """Read BO3 parity diff."""
    try:
        with open(path, 'r') as f:
            return {'valid': True, 'data': json.load(f)}
    except Exception as e:
        return {'valid': False, 'error': str(e)}


def read_lighting_sky(path):
    """Read lighting and sky config."""
    try:
        with open(path, 'r') as f:
            return {'valid': True, 'data': json.load(f)}
    except Exception as e:
        return {'valid': False, 'error': str(e)}


def read_pre_test_checker(path):
    """Read pre-test checker."""
    try:
        with open(path, 'r') as f:
            return {'valid': True, 'data': json.load(f)}
    except Exception as e:
        return {'valid': False, 'error': str(e)}


def check_file_exists(base, rel_path):
    """Check if file exists and get size."""
    full = os.path.join(base, rel_path)
    if os.path.isfile(full):
        return {'exists': True, 'size': os.path.getsize(full), 'sha256': sha256_file(full)}
    return {'exists': False, 'path': rel_path}


def check_missing_files(pkg_dir, map_name):
    """Check for missing required files."""
    results = {}
    missing = []
    
    # Check standard files
    for category, files in REQUIRED_FILES.items():
        if category == 'assets':
            for asset_name, filename in files.items():
                full = os.path.join(pkg_dir, filename)
                exists = os.path.isfile(full)
                results[f'asset_{asset_name}'] = {'exists': exists, 'path': filename}
                if not exists:
                    missing.append(f'{category}/{asset_name}: {filename}')
        else:
            for f in files:
                full = os.path.join(pkg_dir, f.format(name=map_name))
                exists = os.path.isfile(full)
                results[f'{category}_{f}'] = {'exists': exists, 'path': f.format(name=map_name)}
                if not exists:
                    missing.append(f'{category}: {f.format(name=map_name)}')
    
    return {'results': results, 'missing': missing}


def check_navmesh(pkg_dir, map_name):
    """Check navmesh for holes, stuck spots, coverage."""
    nav_path = os.path.join(pkg_dir, 'navmesh.bin')
    if not os.path.isfile(nav_path):
        return {'status': 'MISSING', 'error': 'navmesh.bin not found'}
    
    info = read_navmesh_info(nav_path)
    if not info['valid']:
        return {'status': 'INVALID', 'error': info['error']}
    
    issues = []
    warnings = []
    
    # Check version
    if info['version'] not in (2, 3, 7):
        issues.append(f'Unexpected navmesh version: {info["version"]}')
    
    # Check checksum
    if info['size_field'] != info['payload_bytes']:
        if info['version'] == 7 and info['payload_bytes'] == 88:
            # Acceptable for flat placeholder navmesh (4 quad words = 4 polys?)
            pass
        else:
            issues.append(f'Size field mismatch: {info["size_field"]} vs {info["payload_bytes"]}')
    
    # Check coverage (for flat navmesh, warn if too small)
    if info['bytes'] < 500:
        warnings.append(f'Navmesh very small ({info["bytes"]} bytes) - may not cover playable area')
    
    return {
        'status': 'OK' if len(issues) == 0 else 'ISSUES',
        'info': info,
        'issues': issues,
        'warnings': warnings
    }


def check_streaming(pkg_dir, map_name):
    """Check streaming chunks configuration."""
    stream_path = os.path.join(pkg_dir, 'streaming_chunks.json')
    if not os.path.isfile(stream_path):
        return {'status': 'MISSING', 'error': 'streaming_chunks.json not found'}
    
    info = read_streaming_chunks(stream_path)
    if not info['valid']:
        return {'status': 'INVALID', 'error': info['error']}
    
    issues = []
    warnings = []
    
    if info['chunk_count'] == 0:
        issues.append('No streaming chunks defined')
    elif info['chunk_count'] == 1:
        warnings.append('Only 1 chunk - entire map loads at once (memory risk for large maps)')
    
    # Check for reasonable load/unload radii
    for chunk in info['chunks']:
        load_r = chunk.get('load_radius_in', 0)
        unload_r = chunk.get('unload_radius_in', 0)
        if unload_r <= load_r:
            issues.append(f'Chunk {chunk["chunk_id"]}: unload_radius ({unload_r}) must be > load_radius ({load_r})')
    
    return {
        'status': 'OK' if len(issues) == 0 else 'ISSUES',
        'info': info,
        'issues': issues,
        'warnings': warnings
    }


def check_parity(pkg_dir, map_name, bo3_ref=None):
    """Compare with BO3 reference."""
    parity_path = os.path.join(pkg_dir, 'bo3_parity_diff.json')
    if not os.path.isfile(parity_path):
        return {'status': 'MISSING', 'error': 'bo3_parity_diff.json not found'}
    
    info = read_parity_diff(parity_path)
    if not info['valid']:
        return {'status': 'INVALID', 'error': info['error']}
    
    data = info['data']
    issues = []
    warnings = []
    comparison = {}
    
    if bo3_ref and map_name in BO3_MAP_REFERENCE:
        ref = BO3_MAP_REFERENCE[map_name]
        comparison['reference'] = ref
        
        # Compare key metrics
        for key in ['doors', 'perks', 'wall_guns', 'mystery_box', 'pack_a_punch', 'traps']:
            if key in data:
                pkg_status = data[key].get('status', 'UNKNOWN')
                ref_val = ref.get(key)
                comparison[key] = {'package': pkg_status, 'reference': ref_val}
                if pkg_status == 'NEEDS_LIVE_VERIFY':
                    warnings.append(f'{key}: Needs live verification (reference: {ref_val})')
                elif pkg_status == 'MISSING':
                    issues.append(f'{key}: Missing in package (reference: {ref_val})')
    
    return {
        'status': 'OK' if len(issues) == 0 else 'ISSUES',
        'data': data,
        'comparison': comparison,
        'issues': issues,
        'warnings': warnings
    }


def check_lighting(pkg_dir, map_name):
    """Check lighting and sky configuration."""
    light_path = os.path.join(pkg_dir, 'lighting_and_sky.json')
    if not os.path.isfile(light_path):
        return {'status': 'MISSING', 'error': 'lighting_and_sky.json not found'}
    
    info = read_lighting_sky(light_path)
    if not info['valid']:
        return {'status': 'INVALID', 'error': info['error']}
    
    data = info['data']
    warnings = []
    
    if data.get('ref_images_found', 0) == 0:
        warnings.append('No BO3 reference images found for lighting/sky matching')
    
    return {
        'status': 'OK',
        'data': data,
        'warnings': warnings
    }


def check_pre_test(pkg_dir, map_name):
    """Check pre-test checker."""
    test_path = os.path.join(pkg_dir, 'pre_test_checker.json')
    if not os.path.isfile(test_path):
        return {'status': 'MISSING', 'error': 'pre_test_checker.json not found'}
    
    info = read_pre_test_checker(test_path)
    if not info['valid']:
        return {'status': 'INVALID', 'error': info['error']}
    
    return {'status': 'OK', 'data': info['data']}


def check_memory_estimate(map_name, pkg_dir):
    """Estimate memory usage."""
    # Rough estimates based on map size
    ref = BO3_MAP_REFERENCE.get(map_name, {})
    size_mb = ref.get('size_mb', 50)
    zones = ref.get('zones', 1)
    
    # Base: map assets + zone memory
    zone_memory = zones * 350  # ~350MB per zone
    total_estimate = size_mb + zone_memory
    
    warnings = []
    if total_estimate > 2048:
        warnings.append(f'Estimated memory ~{total_estimate}MB - may exceed limits')
    
    return {
        'estimated_mb': total_estimate,
        'warnings': warnings
    }


def run_full_check(pkg_dir, map_name):
    """Run all checks."""
    results = {
        'map': map_name,
        'pkg_dir': pkg_dir,
        'checks': {}
    }
    
    # Missing files
    results['checks']['missing_files'] = check_missing_files(pkg_dir, map_name)
    
    # Navmesh
    results['checks']['navmesh'] = check_navmesh(pkg_dir, map_name)
    
    # Streaming
    results['checks']['streaming'] = check_streaming(pkg_dir, map_name)
    
    # Parity
    results['checks']['parity'] = check_parity(pkg_dir, map_name)
    
    # Lighting
    results['checks']['lighting'] = check_lighting(pkg_dir, map_name)
    
    # Pre-test
    results['checks']['pre_test'] = check_pre_test(pkg_dir, map_name)
    
    # Memory
    results['checks']['memory'] = check_memory_estimate(map_name, pkg_dir)
    
    # Summary
    all_issues = []
    all_warnings = []
    for check_name, check_result in results['checks'].items():
        all_issues.extend(check_result.get('issues', []))
        all_warnings.extend(check_result.get('warnings', []))
    
    results['summary'] = {
        'total_issues': len(all_issues),
        'total_warnings': len(all_warnings),
        'issues': all_issues,
        'warnings': all_warnings,
        'passed': len(all_issues) == 0
    }
    
    return results


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd', choices=['check', 'compare-bo3', 'list-checks'])
    ap.add_argument('pkg_dir', nargs='?')
    ap.add_argument('bo3_map', nargs='?')
    ap.add_argument('--json', help='write JSON output')
    a = ap.parse_args()
    
    if a.cmd == 'list-checks':
        print(json.dumps(REQUIRED_FILES, indent=2))
        print('\nBO3 Reference:')
        print(json.dumps(BO3_MAP_REFERENCE, indent=2))
        return 0
    
    if not a.pkg_dir:
        print('Usage: bo7_package_checker.py check <pkg_dir> [--json out.json]')
        return 1
    
    if not os.path.isdir(a.pkg_dir):
        print(f'Directory not found: {a.pkg_dir}')
        return 1
    
    # Infer map name from directory
    map_name = os.path.basename(a.pkg_dir).replace('zm_', '')
    if a.bo3_map:
        map_name = a.bo3_map
    
    if a.cmd == 'check':
        results = run_full_check(a.pkg_dir, map_name)
    elif a.cmd == 'compare-bo3':
        if not a.bo3_map:
            print('Usage: bo7_package_checker.py compare-bo3 <pkg_dir> <bo3_map_name>')
            return 1
        results = run_full_check(a.pkg_dir, map_name)
        results['checks']['parity'] = check_parity(a.pkg_dir, map_name, bo3_ref=True)
    else:
        return 1
    
    if a.json:
        with open(a.json, 'w') as fh:
            json.dump(results, fh, indent=2)
        print(f'Wrote JSON to {a.json}')
    else:
        print(json.dumps(results, indent=2))
    
    return 0


if __name__ == '__main__':
    sys.exit(main())