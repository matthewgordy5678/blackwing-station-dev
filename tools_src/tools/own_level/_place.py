"""where the shared tools and the game are; first import of every file here. Changes nothing outside of this Python run"""
import os, sys
H = os.path.dirname(os.path.abspath(__file__)); UP = os.path.dirname(H)                    # tools/own_level, tools
TOOLS = next(p for p in (UP, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(UP))), 'tools')) if os.path.isfile(os.path.join(p, 'bo7_map_inspect.py')))
for p in (TOOLS, os.path.join(TOOLS, 're'), os.path.join(UP, 're'), H):
    if p in sys.path: sys.path.remove(p)
    if os.path.isdir(p): sys.path.insert(0, p)
try: import xxhash
except ImportError:
    import bw_xxh3; sys.modules['xxhash'] = bw_xxh3.as_xxhash()


def game():
    if os.environ.get('BW_GAME'): return os.environ['BW_GAME']
    try:
        import map_port.env as V
        return V.Env().game
    except Exception: return 'C:/BO7 Kronos'


COD = os.path.join(game(), 'cod25').replace(os.sep, '/')
REGISTRY = next((p for p in (os.path.join(os.path.dirname(TOOLS), 'data', 'host_map_registry.json'), os.path.join(TOOLS, 'data', 'host_map_registry.json'), os.path.join(os.path.dirname(TOOLS), 'staged', 'standalone_maps_1224', 'host_map_registry.json')) if os.path.isfile(p)), None)
