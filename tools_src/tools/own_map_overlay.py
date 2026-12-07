"""own_map_overlay.py (GEN-OVERLAY-HOOK-082, Claude 6): last step of bo3_own_map_script.engine().
Applies data/own_map_overlays/<map>.json (format blackwing_own_map_overlay/1) to the per-map bw_m<i>_* functions.
Deterministic (map order of engine(), ops in file order applied bottom-up per function). Fail-closed: if the
touched functions do not hash to the overlay's base_sha, or an anchor/old line is missing, OverlayError is raised."""
import os, re, json, hashlib

FORMAT = 'blackwing_own_map_overlay/1'


class OverlayError(Exception):
    pass


def _func_re(name):
    return re.compile(r'\n' + re.escape(name) + r'\(\)\n\{\n(.*?)\n\}\n', re.S)


def base_sha(t, i, funcs):
    """sha256 over the touched function bodies, in sorted bw_m0_ name order, as bw_m0_ text."""
    h = hashlib.sha256()
    for fn in sorted(funcs):
        m = _func_re(fn.replace('bw_m0_', 'bw_m%d_' % i)).search(t)
        h.update(fn.encode() + b'\0' + (m.group(1).encode() if m else b'<missing>') + b'\0')
    return h.hexdigest()


def _apply_func(body, ops, where):
    a = body.split('\n')
    pos = []
    for o in ops:
        p = 0
        if o['anchor'] is not None:
            c, p = 0, None
            for k, line in enumerate(a):
                if line == o['anchor']:
                    c += 1
                    if c == o['anchor_occ']:
                        p = k + 1
                        break
            if p is None:
                raise OverlayError('%s: anchor not found: %r' % (where, o['anchor']))
        if a[p:p + len(o['old'])] != o['old']:
            raise OverlayError('%s: old lines differ at %d' % (where, p))
        pos.append((p, o))
    for p, o in sorted(pos, key=lambda x: -x[0]):
        a[p:p + len(o['old'])] = o['new']
    return '\n'.join(a)


def apply(t, names, folder):
    """t = generated script, names = map names in engine order. Maps with no overlay file are left alone."""
    if not folder or not os.path.isdir(folder):
        return t
    for i, n in enumerate(names):
        path = os.path.join(folder, n + '.json')
        if not os.path.isfile(path):
            continue
        with open(path, encoding='utf-8') as f:
            ov = json.load(f)
        if ov.get('format') != FORMAT or ov.get('map') != n:
            raise OverlayError('%s: wrong format/map' % path)
        funcs = sorted({o['func'] for o in ov['ops']})
        got = base_sha(t, i, funcs)
        if got != ov.get('base_sha'):
            raise OverlayError('%s: base mismatch (generated %s, overlay expects %s); regenerate or update the overlay'
                               % (path, got[:12], str(ov.get('base_sha'))[:12]))
        for fn in funcs:
            real = fn.replace('bw_m0_', 'bw_m%d_' % i)
            m = _func_re(real).search(t)
            if not m:
                raise OverlayError('%s: function %s not generated' % (path, real))
            body = _apply_func(m.group(1), [o for o in ov['ops'] if o['func'] == fn], '%s %s' % (n, real))
            t = t[:m.start(1)] + body + t[m.end(1):]
    return t
