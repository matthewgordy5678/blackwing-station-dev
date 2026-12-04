r"""newmap_gate.py (CLAUDE, do not edit): does a BO7 map writer really work? Offline, read-only.

  py -3.12 tools\newmap_gate.py stock <type> [zone.ff ...] [--max N]     every stock asset of that type: apart, together again, same bytes?
  py -3.12 tools\newmap_gate.py own <type> file.bin                      is our own asset readable by the independent reader?
  py -3.12 tools\newmap_gate.py all                                      every type in ORDER, one line each, writes the score file

The writer is tools\newmap_codec_<type>.py with   decode(data: bytes) -> dict   and   encode(d: dict) -> bytes
The dict goes through JSON into a NEW process for encode, so nothing can be carried over. A type passes when
  1. every stock asset comes back byte-identical, and
  2. at most 5 % of the bytes are 'raw' (hex, base64 or bytes the writer does not understand; put them under keys starting with raw).
     Bytes packed as 32-bit numbers ('words', 'u32' ...) are raw too: every field needs its own name, floats are written as floats."""
import argparse, json, os, re, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bo7_map_inspect as M

GAME = r'C:\BO7 Kronos\cod25'
CACHE = r'E:\zm_bo7_custom_ff\_newmap\dec'
SCORE = r'E:\zm_bo7_custom_ff\_newmap\gate_score.json'
MAPS = ('zm_sat_ruby', 'zm_sat_hornet', 'zm_sat_scarab')
ORDER = 'map_game_objects navmesh glass_map com_map streaminginfo col_map map_ents map_fx_objects fx_map gfx_map_trzone aipaths collisiontile tacgraph gfx_map'.split()
SRV = ('navmesh', 'aipaths', 'tacgraph', 'aimarkup_generated')
RAW = 0.05
HEX = re.compile(r'^[0-9a-fA-F\s]{17,}$')
B64 = re.compile(r'^[A-Za-z0-9+/=]{65,}$')
NAMELESS = re.compile(r'^(raw|unk|hex|blob|data$|bytes|rem$|items_u|u(8|16|32|64)$)|words|lights_u32|tail')
RUN = "import sys,json,importlib;sys.path.insert(0,sys.argv[1]);m=importlib.import_module(sys.argv[2]);d=json.load(open(sys.argv[3],encoding='utf-8'));open(sys.argv[4],'wb').write(m.encode(d))"


def raw_bytes(v, raw=False):
    """how many bytes of the dict are not understood"""
    if isinstance(v, dict):
        return sum(raw_bytes(x, raw or bool(NAMELESS.search(str(k).lower()))) for k, x in v.items())
    if isinstance(v, list):
        if not raw and len(v) > 64 and all(isinstance(x, int) and 0 <= x < 256 for x in v) and len(set(v)) > 16:
            return len(v)                                       # a list of plain bytes is raw too
        if not raw and len(v) >= 12 and all(type(x) is int for x in v) and sum(2 ** 24 < x < 2 ** 32 for x in v) > len(v) / 5:
            return 4 * len(v)                                   # so are bytes packed as 32-bit numbers: floats and fields without a name
        return sum(raw_bytes(x, raw) for x in v)
    if isinstance(v, str):
        return len(v) // 2 if raw or HEX.match(v) else len(v) * 3 // 4 if B64.match(v) else 0
    return (4 if raw and not isinstance(v, bool) and v is not None else 0)


def zone(path):
    p = path if os.path.isfile(path) else os.path.join(GAME, path if path.endswith('.ff') else path + '.ff')
    c = os.path.join(CACHE, os.path.basename(p) + '.dec')
    if not os.path.isfile(c) and p.endswith('.ff'):
        b = M.unpack(p)
        os.makedirs(CACHE, exist_ok=True)
        with open(c + '.tmp', 'wb') as f:
            f.write(b)
        os.replace(c + '.tmp', c)
    return M.Zone(M.unpack(c if p.endswith('.ff') else p))


def check(t, data, codec=None):
    """(same bytes, raw share, message)"""
    n = codec or 'newmap_codec_' + t
    m = __import__(n)
    js = json.dumps(m.decode(bytes(data)), allow_nan=True)
    with tempfile.TemporaryDirectory() as d:
        a, b = os.path.join(d, 'a.json'), os.path.join(d, 'b.bin')
        with open(a, 'w', encoding='utf-8') as f:
            f.write(js)
        path = os.path.dirname(os.path.abspath(m.__file__))
        r = subprocess.run([sys.executable, '-c', RUN, path, n, a, b], capture_output=True, text=True, errors='replace')
        if r.returncode:
            return False, 1.0, 'encode failed: ' + r.stderr.strip()[-200:]
        with open(b, 'rb') as f:
            out = f.read()
    share = min(1.0, raw_bytes(json.loads(js)) / max(1, len(data)))
    if out == data:
        return True, share, 'same'
    i = next((i for i, (x, y) in enumerate(zip(out, data)) if x != y), min(len(out), len(data)))
    return False, share, 'first difference at 0x%x, %d bytes instead of %d' % (i, len(out), len(data))


def stock(t, zones=(), most=0, log=print):
    zones = zones or [('srv_' if t in SRV else '') + m for m in MAPS]
    n = ok = size = 0
    raw, bad = 0.0, ''
    for p in zones:
        z = zone(p)
        for a in z.of(t)[:most or None]:
            b = z.b[a['offset']:a['offset'] + a['size']]
            if not b:
                continue
            try:
                same, s, msg = check(t, b)
            except Exception as e:
                same, s, msg = False, 1.0, '%s: %s' % (type(e).__name__, e)
            n, ok, size, raw = n + 1, ok + same, size + len(b), raw + s * len(b)
            if not same:
                bad = bad or '%s asset %d: %s' % (os.path.basename(p), a['i'], msg)
    share = raw / size if size else 1.0
    good = bool(n) and ok == n and share <= RAW
    log('%s %-18s %d of %d the same, %.1f %% raw%s%s' % ('PASS' if good else 'FAIL', t, ok, n, share * 100, ' (only part was tested)' if most else '', '  ' + bad if bad else ''))
    return dict(type=t, passed=good and not most, same=ok, assets=n, bytes=size, raw_share=round(share, 4), first_problem=bad)


def own(t, path):
    with open(path, 'rb') as f:
        b = f.read()
    if t == 'navmesh':
        g = b[b.find(b'\0\0\0\0\3\0\0\0'):] if b'\0\0\0\0\3\0\0\0' in b else b''
        assert g, 'no BO7 walking mesh in there (0, version 3)'
        n = int.from_bytes(g[8:12], 'little') + 24                # the size field does not count the 24-byte header
        assert 24 < n <= len(g), 'wrong size'
        assert M.nav_checksum(g[:n]) == int.from_bytes(g[12:16], 'little'), 'wrong checksum'
        return 'PASS one walking mesh, %d bytes' % n
    tables, types = M.load_profile()                            # the game's own loader rules must end on the last byte
    h = M.fnv32(t)
    z = bytearray(0x30) + h.to_bytes(4, 'little') + b'\0' * 4 + M.HERE.to_bytes(8, 'little') + b
    z[0x24] = 1
    q = M.Zone(bytes(z), (tables, types))
    return 'PASS the loader rules read it to the last byte' + (', %d entities' % len(M.entities(q)) if t == 'map_game_objects' else '')


def main(a=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('do', choices=('stock', 'own', 'all'))
    p.add_argument('rest', nargs='*')
    p.add_argument('--max', type=int, default=0)
    o = p.parse_args(a)
    if o.do == 'own':
        try:
            print(own(*o.rest))
            return 0
        except Exception as e:
            print('FAIL', type(e).__name__, e)
            return 1
    if o.do == 'stock':
        return 0 if stock(o.rest[0], o.rest[1:], o.max)['passed'] else 1
    r = []
    for t in ORDER:
        if os.path.isfile(os.path.join(HERE, 'newmap_codec_%s.py' % t)):
            r.append(stock(t))
        else:
            r.append(dict(type=t, passed=False, first_problem='no writer yet'))
            print('---- %-18s no writer yet' % t)
    print('%d of %d types pass' % (sum(x['passed'] for x in r), len(r)))
    with open(SCORE, 'w', encoding='utf-8') as f:
        json.dump(r, f, indent=1)
    return 0


if __name__ == '__main__':
    sys.exit(main())
