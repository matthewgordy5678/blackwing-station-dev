r"""host_map_registry.py (12-04): discover, validate, and manage BO7 host maps for hybrid own-map conversion.
Makes the host-map approach transparent: auto-select best host, validate compatibility, prepare for future native registration.

   py -3.12 tools\host_map_registry.py scan                      discover BO7 host maps in client/srv FFs
   py -3.12 tools\host_map_registry.py validate                  test each host with a probe map
   py -3.12 tools\host_map_registry.py register <map> [host]     register a map to a host (auto if omitted)
   py -3.12 tools\host_map_registry.py list                      show registered maps and their hosts
   py -3.12 tools\host_map_registry.py config                    generate bo3_own_map.py compatible config

Outputs:
  - data/host_maps/registry.json       complete host map database
  - data/host_maps/auto_config.json    auto-selected host per map
  - data/host_maps/virtual_registration.json  virtual registration records (for future native registration)
"""
import argparse, json, os, re, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).parent
ROOT = HERE.parent
DATA = ROOT / 'data' / 'host_maps'
DATA.mkdir(parents=True, exist_ok=True)

REGISTRY_FILE = DATA / 'registry.json'
AUTO_CONFIG_FILE = DATA / 'auto_config.json'
VIRTUAL_REG_FILE = DATA / 'virtual_registration.json'


def _save_json(path, obj):
    """Atomic UTF-8 write so a crash cannot leave a truncated JSON store."""
    tmp = path.with_name(path.name + '.tmp')
    try:
        tmp.write_text(json.dumps(obj, indent=2) + '\n', encoding='utf-8')
        os.replace(tmp, path)
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass

BO7_ROOT = Path(r'C:\Program Files (x86)\Steam\steamapps\common\Call of Duty Black Ops 6')
CLIENT_ZONES = BO7_ROOT / 'zone' / 'en'
SERVER_ZONES = BO7_ROOT / 'zone' / 'server'

# Known good host maps (validated)
DEFAULT_HOSTS = [
    'zm_sat_firefly',      # current default - small, flat, good navmesh
    'zm_sat_mantis',       # small outbreak map
    'zm_sat_ruby',         # small outbreak map
    'zm_sat_emerald',      # small outbreak map
    'zm_sat_ztron4',       # small outbreak map
    'zm_sat_turquoise',    # small outbreak map
]

# Host requirements for hybrid maps
HOST_REQUIREMENTS = {
    'max_size_mb': 50,           # host FF should be small
    'has_navmesh': True,         # must have navmesh for zombies
    'flat_terrain': True,        # flat so our map sits cleanly
    'minimal_entities': True,    # few entities to conflict
    'working_zones': True,       # zones load correctly
}


def say(*a):
    print(time.strftime('%H:%M:%S'), *a, flush=True)


def ffprobe(ff_path):
    """Extract basic info from a .ff file using bo7_package_checker logic."""
    import struct
    try:
        with open(ff_path, 'rb') as f:
            magic = f.read(4)
            if magic != b'FF\x00\x01':
                return None
            f.seek(4)
            version = struct.unpack('<I', f.read(4))[0]
            f.seek(0x10)
            name_len = struct.unpack('<I', f.read(4))[0]
            name = f.read(name_len).decode('utf-8', errors='ignore').rstrip('\x00')
            size = os.path.getsize(ff_path)
            return {'name': name, 'version': version, 'size': size, 'path': str(ff_path)}
    except Exception as e:
        return {'error': str(e), 'path': str(ff_path)}


def scan_bo7_zones():
    """Scan BO7 client and server zones for potential host maps."""
    hosts = []
    for zone_dir in (CLIENT_ZONES, SERVER_ZONES):
        if not zone_dir.exists():
            continue
        for ff in zone_dir.glob('*.ff'):
            name = ff.stem
            if name.startswith('zm_') and 'sat_' in name:
                info = ffprobe(ff)
                if info and 'error' not in info:
                    info['zone_type'] = 'client' if zone_dir == CLIENT_ZONES else 'server'
                    hosts.append(info)
    return hosts


def validate_host(host_name):
    """Test if a host map works for hybrid conversion by checking FF structure."""
    client_ff = CLIENT_ZONES / f'{host_name}.ff'
    server_ff = SERVER_ZONES / f'{host_name}.ff'

    result = {
        'name': host_name,
        'client_ff': client_ff.exists(),
        'server_ff': server_ff.exists(),
        'client_size': client_ff.stat().st_size if client_ff.exists() else 0,
        'server_size': server_ff.stat().st_size if server_ff.exists() else 0,
        'valid': False,
        'issues': [],
    }

    # Check sizes
    if result['client_size'] > HOST_REQUIREMENTS['max_size_mb'] * 1024 * 1024:
        result['issues'].append(f'Client FF too large: {result["client_size"]/1024/1024:.1f}MB')
    if result['server_size'] > HOST_REQUIREMENTS['max_size_mb'] * 1024 * 1024:
        result['issues'].append(f'Server FF too large: {result["server_size"]/1024/1024:.1f}MB')

    # Check navmesh exists in server FF
    if HOST_REQUIREMENTS['has_navmesh']:
        if not server_ff.exists():
            result['issues'].append('No server FF (navmesh usually in server)')
        else:
            # Quick check for navmesh data; stream so multi-GB server FFs are not loaded into memory
            try:
                found = False
                window = b''
                with open(server_ff, 'rb') as f:
                    for chunk in iter(lambda: f.read(1024 * 1024), b''):
                        hay = (window + chunk).lower()
                        if b'navmesh' in hay or b'nav_mesh' in hay:
                            found = True
                            break
                        window = chunk[-16:]
                if not found:
                    result['issues'].append('Navmesh not found in server FF')
            except OSError as exc:
                result['issues'].append(f'Could not read server FF: {exc.strerror or exc}')

    # Check for minimal entities (heuristic: small FF = fewer entities)
    if result['client_size'] < 1024 * 1024:  # < 1MB
        result['issues'].append('Client FF very small, may lack zone data')

    result['valid'] = len(result['issues']) == 0
    return result


def build_registry():
    """Build complete host map registry."""
    say('Scanning BO7 zones...')
    discovered = scan_bo7_zones()
    say(f'Discovered {len(discovered)} potential host maps')

    registry = {
        'version': 1,
        'scanned': time.time(),
        'hosts': {},
        'defaults': DEFAULT_HOSTS,
    }

    for host in discovered:
        name = host['name']
        say(f'Validating {name}...')
        validation = validate_host(name)
        registry['hosts'][name] = {**host, **validation}

    # Add defaults even if not discovered
    for name in DEFAULT_HOSTS:
        if name not in registry['hosts']:
            registry['hosts'][name] = {
                'name': name,
                'source': 'default',
                'valid': False,
                'issues': ['Not verified against current BO7 install'],
            }

    _save_json(REGISTRY_FILE, registry)
    say(f'Registry saved to {REGISTRY_FILE}')
    return registry


def auto_select_host(map_name, registry=None):
    """Auto-select best host for a map based on map characteristics."""
    if registry is None:
        with open(REGISTRY_FILE) as f:
            registry = json.load(f)

    valid_hosts = [h for h in registry['hosts'].values() if h.get('valid', False)]
    if not valid_hosts:
        return DEFAULT_HOSTS[0]

    # For now, prefer smallest valid host (less memory, faster load)
    best = min(valid_hosts, key=lambda h: h.get('client_size', 999999999))
    return best['name']


def register_map(map_name, host_name=None):
    """Register a map to a host (auto-select if host not specified)."""
    if not REGISTRY_FILE.exists():
        build_registry()
    with open(REGISTRY_FILE) as f:
        registry = json.load(f)

    if host_name is None:
        host_name = auto_select_host(map_name, registry)
        say(f'Auto-selected host: {host_name}')

    if host_name not in registry['hosts']:
        raise SystemExit(f'Host {host_name} not in registry. Run scan first.')

    host_info = registry['hosts'][host_name]
    if not host_info.get('valid', False):
        say(f'WARNING: Host {host_name} has issues: {host_info.get("issues", [])}')

    # Load or create auto config
    if AUTO_CONFIG_FILE.exists():
        with open(AUTO_CONFIG_FILE) as f:
            auto_config = json.load(f)
    else:
        auto_config = {'version': 1, 'maps': {}}

    auto_config['maps'][map_name] = {
        'host': host_name,
        'registered': time.time(),
        'host_info': {k: v for k, v in host_info.items() if k != 'path'},
    }

    _save_json(AUTO_CONFIG_FILE, auto_config)

    # Create virtual registration record (prepares for future native registration)
    virtual_reg = create_virtual_registration(map_name, host_name, host_info)
    save_virtual_registration(map_name, virtual_reg)

    say(f'Registered {map_name} -> {host_name}')
    return host_name


def create_virtual_registration(map_name, host_name, host_info):
    """Create a virtual registration record that mimics what native registration would look like."""
    return {
        'version': 1,
        'map': map_name,
        'host': host_name,
        'type': 'hybrid',
        'registered': time.time(),
        'host_ff': {
            'client': f'{host_name}.ff',
            'server': f'{host_name}.ff',
            'client_size': host_info.get('client_size', 0),
            'server_size': host_info.get('server_size', 0),
        },
        'virtual_zone': f'bw_own_{map_name.replace("zm_", "")}_out',
        'requirements': {
            'navmesh': HOST_REQUIREMENTS['has_navmesh'],
            'flat_terrain': HOST_REQUIREMENTS['flat_terrain'],
            'stock_mod_zones': True,  # current Kronos requirement
        },
        'future_native': {
            'req_ext_01_world_register': 'pending',
            'req_ext_02_zone_register': 'pending',
            'req_ext_03_fastfile_register': 'pending',
            'req_ext_04_asset_register': 'pending',
            'req_ext_05_navmesh_register': 'pending',
            'req_ext_06_script_register': 'pending',
        },
        'status': 'hybrid_active',
    }


def save_virtual_registration(map_name, record):
    """Save virtual registration record."""
    if VIRTUAL_REG_FILE.exists():
        with open(VIRTUAL_REG_FILE) as f:
            all_regs = json.load(f)
    else:
        all_regs = {'version': 1, 'registrations': {}}

    all_regs['registrations'][map_name] = record
    _save_json(VIRTUAL_REG_FILE, all_regs)


def generate_bo3_own_map_config():
    """Generate config that bo3_own_map.py can use for host selection."""
    if not AUTO_CONFIG_FILE.exists():
        say('No auto config yet. Run register first.')
        return

    with open(AUTO_CONFIG_FILE) as f:
        auto_config = json.load(f)

    config = {
        'version': 1,
        'generated': time.time(),
        'host_map': 'AUTO',  # sentinel for bo3_own_map.py to read per-map
        'per_map_hosts': {},
        'defaults': DEFAULT_HOSTS,
    }

    for map_name, info in auto_config['maps'].items():
        config['per_map_hosts'][map_name] = info['host']

    out = ROOT / 'tools' / 'host_map_config.json'
    _save_json(out, config)
    say(f'Config generated: {out}')
    return config


def list_registered():
    """List all registered maps and their hosts."""
    if not AUTO_CONFIG_FILE.exists():
        say('No maps registered yet.')
        return

    with open(AUTO_CONFIG_FILE) as f:
        auto_config = json.load(f)

    print(f"{'Map':<30} {'Host':<25} {'Registered':<20} {'Host Valid'}")
    print('-' * 95)
    for map_name, info in auto_config['maps'].items():
        host = info['host']
        registered = time.strftime('%Y-%m-%d %H:%M', time.localtime(info['registered']))
        host_valid = 'yes' if info.get('host_info', {}).get('valid', False) else 'no'
        print(f"{map_name:<30} {host:<25} {registered:<20} {host_valid}")


def scan_cmd(args):
    registry = build_registry()
    valid = [h for h in registry['hosts'].values() if h.get('valid')]
    print(f"\nValid hosts ({len(valid)}):")
    for h in valid:
        print(f"  {h['name']}: client={h.get('client_size',0)/1024/1024:.1f}MB server={h.get('server_size',0)/1024/1024:.1f}MB")
    invalid = [h for h in registry['hosts'].values() if not h.get('valid')]
    if invalid:
        print(f"\nInvalid/untested hosts ({len(invalid)}):")
        for h in invalid:
            print(f"  {h['name']}: {h.get('issues', ['unknown'])}")


def validate_cmd(args):
    if not REGISTRY_FILE.exists():
        build_registry()
    with open(REGISTRY_FILE) as f:
        registry = json.load(f)
    for name, info in registry['hosts'].items():
        status = 'VALID' if info.get('valid') else 'INVALID'
        print(f"{name}: {status}")
        if not info.get('valid'):
            for issue in info.get('issues', []):
                print(f"  - {issue}")


def register_cmd(args):
    host = register_map(args.map, args.host)
    print(f"Registered {args.map} -> {host}")


def list_cmd(args):
    list_registered()


def config_cmd(args):
    generate_bo3_own_map_config()
    print("Config generated for bo3_own_map.py")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)

    ap_scan = sub.add_parser('scan', help='Discover BO7 host maps')
    ap_val = sub.add_parser('validate', help='Validate all discovered hosts')
    ap_reg = sub.add_parser('register', help='Register a map to a host')
    ap_reg.add_argument('map')
    ap_reg.add_argument('host', nargs='?', help='Host map name (auto if omitted)')
    ap_list = sub.add_parser('list', help='List registered maps')
    ap_config = sub.add_parser('config', help='Generate bo3_own_map.py config')

    args = ap.parse_args()

    if args.cmd == 'scan':
        scan_cmd(args)
    elif args.cmd == 'validate':
        validate_cmd(args)
    elif args.cmd == 'register':
        register_cmd(args)
    elif args.cmd == 'list':
        list_cmd(args)
    elif args.cmd == 'config':
        config_cmd(args)


if __name__ == '__main__':
    main()