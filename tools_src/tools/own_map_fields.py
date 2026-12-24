"""own_map_fields.py (RECIPE-FIELDS-084, Claude 6): recipe.json "bw_script" fields -> lines in the per-map data
(before the overlays of own_map_overlay.py). Only pure data: start spots, box start, gum/fizz machines and wall frags
from their props, perk swaps, wall guns, door cells, extra doors. Unknown keys or missing anchors raise FieldError.
Numbers are written in the nozero form (0 -> level.bw_kia_z, -n -> level.bw_kia_z - n)."""
import re

KEYS = {'starts', 'start_yaws', 'start_yaw', 'starts_comment', 'box0', 'machines_from_props', 'wallfrags_from_props',
        'perk_swaps', 'wallguns', 'door_cells', 'extra_doors', 'wall_barriers'}
KEYS |= {'wallbuy_rgun_off'}   # GEN-DRIFT-142: read by the data step (bo3_own_map_script.data), nothing to do here
# UCE-REPAIRS-1213: the two rows The Giant's conversion proved were being dropped (GobbleGum machines with no BO3
# vending model, and the frag wall-buy). Positions are CENTRE-RELATIVE (already through the data step's R()), the
# same units bw_m_start uses. `wallfrag_arity` follows the engine that will assemble the mod: 6 = the Giant's
# verified (wn, x, y, z, a, cost) form in the frozen candidate, 4 = tools/own_map/engine.gsc today. Guessing an
# arity silently sells nothing, so it is data, not a default.
KEYS |= {'gum_rows', 'wallfrag_rows', 'wallfrag_arity'}
GUM, FIZZ, FRAG = '_zod_bubblegum_machine_with_lion"', '_fxanim_zm_vending_wonder_body_mod"', '_grenade_frag_world"'


class FieldError(Exception):
    pass


def num(v):
    v = int(v) if float(v) == int(v) else v
    if v == 0:
        return 'level.bw_kia_z'
    return 'level.bw_kia_z - %s' % -v if v < 0 else '%s' % v


def vec(p):
    return '(%s)' % ', '.join(num(x) for x in p)


def _sells(model):
    """which of the three a prop is. BO7 takes 63 letters for a name, so a long map name cuts the end off: then what is left of it has to do
    (the Station and Mustafar had gum machines that sold nothing, 12-23)"""
    for q in (GUM, FIZZ, FRAG):
        q = q[:-1]
        if model.endswith(q):
            return q
        k = model.rfind(q[:12])
        if len(model) >= 60 and k >= 0 and q.startswith(re.sub(r'_\d$', '', model[k:])):
            return q


def _func(t, i, f):
    m = re.search(r'\n(bw_m%d_%s\(\)\n\{\n)(.*?)(\n\}\n)' % (i, f), '\n' + t, re.S)
    if not m:
        raise FieldError('bw_m%d_%s missing' % (i, f))
    return m


def _put(t, i, f, fn):
    m = _func(t, i, f)
    a = fn(m.group(2).split('\n'))
    s, e = m.start(2) - 1, m.end(2) - 1
    return t[:s] + '\n'.join(a) + t[e:]


def _find(a, pred, what, start=0):
    for k in range(start, len(a)):
        if pred(a[k]):
            return k
    raise FieldError('anchor not found: ' + what)


def apply(t, i, f, price=None):
    """t = data text of map i (bw_m<i>_), f = recipe['bw_script'] or None; price(bo3_weapon, default) -> cost (G4)."""
    if not f:
        return t
    bad = set(f) - KEYS
    if bad:
        raise FieldError('unknown bw_script keys %s' % sorted(bad))

    def build(a):
        for wb in f.get('wall_barriers') or []:
            # a BO3 wall barrier (walltear spawner): zombies still come in there, but it has no boards model
            want = '(%s)' % ', '.join(num(x) for x in wb['pos'])
            k = _find(a, lambda l: l.startswith('    bw_m_prop("') and '_things_boards", %s,' % want in l, 'boards at ' + want)
            a[k] = '    level.bw_m_lp = undefined;   // %s: BO3 wall barrier, not boards' % wb['name']
        if f.get('machines_from_props') or f.get('wallfrags_from_props'):
            out = []
            for line in a:
                out.append(line)
                m = re.match(r'    bw_m_prop\("([^"]*)", \(([^)]*)\)', line)
                what = m and _sells(m.group(1))
                if not what:
                    continue
                pos = m.group(2)
                if what == '_grenade_frag_world' and f.get('wallfrags_from_props'):
                    out.append('    bw_kib_wallfrag(%s, 250);' % pos)
                elif what == '_zod_bubblegum_machine_with_lion' and f.get('machines_from_props'):
                    out.append('    bw_kib_machine("gum", %s, "GobbleGum");' % pos)
                elif what == '_fxanim_zm_vending_wonder_body_mod' and f.get('machines_from_props'):
                    out.append('    bw_kib_machine("fizz", %s, "Der Wunderfizz");' % pos)
            a = out
        for spec, sw in sorted((f.get('perk_swaps') or {}).items()):
            hits = [k for k, l in enumerate(a) if l.startswith('    bw_kib_mach2(') and '"%s"' % spec in l]
            if not hits:
                raise FieldError('perk swap: no machine with ' + spec)
            for k in hits:
                l = a[k]
                if sw.get('model'):
                    l = re.sub(r'^(    bw_kib_mach2\()"[^"]*"', r'\1"%s"' % sw['model'], l)
                l = re.sub(r'"%s", "[^"]*"\);$' % re.escape(spec), '"%s", "%s");' % (sw['specialty'], sw['name']), l)
                a[k] = l
        for key, cells in sorted((f.get('door_cells') or {}).items()):
            name, occ = (key.split('#') + ['1'])[:2]
            hits = [k for k, l in enumerate(a) if l.startswith('    bw_kib_door("%s",' % name)]
            if len(hits) < int(occ):
                raise FieldError('door_cells: no door %s' % key)
            k = hits[int(occ) - 1]
            a[k] = re.sub(r'"[^"]*"\);$', '"%s");' % cells, a[k])
        for d in f.get('extra_doors') or []:
            k = _find(a, lambda l: l.startswith('    bw_kib_door("%s",' % d['after']), 'door ' + d['after'])
            if k + 1 < len(a) and a[k + 1] == '    level.bw_kib_e.bw_kib_el = 1;':
                k += 1
            new = ['    // ' + c for c in ([d['comment']] if d.get('comment') else [])]
            if d.get('model'):
                new += ['    level.bw_m_mm = "%s";' % d['model'], '    level.bw_m_mp = %s;' % vec(d['model_pos']), '    level.bw_m_ma = %s;' % vec(d['model_angles'])]
            for r in d['doors']:
                new.append('    bw_kib_door("%s", %s, %s, %s, %s, "%s");' % (r['name'], num(r['cost']), num(r['flag']), ', '.join(num(x) for x in r['pos']), num(r['width']), r['cells']))
            a[k + 1:k + 1] = new
        for w in f.get('wallguns') or []:
            k = _find(a, lambda l: l.startswith('    bw_m_prop("%s",' % w['after_prop']), 'prop ' + w['after_prop'])
            cost = price(w['bo3'], w['cost']) if price and w.get('bo3') else w['cost']
            a[k + 1:k + 1] = ['    bw_kib_wallgun("%s", %s, %s, %s, "%s");' % (w['weapon'], ', '.join(num(x) for x in w['pos']), num(w['yaw']), num(cost), w['kind'])] + \
                             (['    bw_kib_rgun("%s");' % w['rgun']] if w.get('rgun') else [])
        if 'box0' in f:
            try:
                k = _find(a, lambda l: l.startswith('    level.bw_m_boxguns = '), 'boxguns')
            except FieldError:
                k = _find(a, lambda l: l.startswith('    bw_kib_mach2("t10_zm_power_switch",'), 'power switch')
            a[k + 1:k + 1] = ['    level.bw_m_box0 = %s;' % num(f['box0'])]
        if f.get('gum_rows') or f.get('wallfrag_rows'):
            rows = ['    // UCE-REPAIRS-1213: rows a map prop alone never produced (GobbleGum machine, frag wall-buy)']
            for g in f.get('gum_rows') or []:
                rows.append('    bw_kib_machine("gum", %s, "GobbleGum");' % ', '.join(num(x) for x in g['pos']))
            arity = int(f.get('wallfrag_arity') or 4)
            for w in f.get('wallfrag_rows') or []:
                p = ', '.join(num(x) for x in w['pos'])
                if arity == 6:
                    rows.append('    bw_kib_wallfrag("%s", %s, %s, %s);'
                                % (w.get('weapon') or 'sat_frag_grenade_zm', p, num(w.get('yaw') or 0), num(w.get('cost') or 250)))
                else:
                    rows.append('    bw_kib_wallfrag(%s, %s);' % (p, num(w.get('cost') or 250)))
            a = a + rows
        return a

    def setf(a):
        if not f.get('starts'):
            return a
        k = _find(a, lambda l: l.startswith('    level.bw_m_start = '), 'bw_m_start')
        new = ['    // ' + f['starts_comment']] if f.get('starts_comment') else []
        new += ['    level.bw_m_starts = [];'] + ['    level.bw_m_starts[level.bw_m_starts.size] = %s;' % vec(p) for p in f['starts']]
        if f.get('start_yaws'):
            new += ['    level.bw_m_syaws = [];'] + ['    level.bw_m_syaws[level.bw_m_syaws.size] = %s;' % num(y) for y in f['start_yaws']]
        if 'start_yaw' in f:
            new.append('    level.bw_m_syaw = %s;' % num(f['start_yaw']))
        a[k + 1:k + 1] = new
        return a

    t = _put(t, i, 'build', build)
    return _put(t, i, 'set', setf)


def reprice(t, i, name, recipe, kind, price):
    """G4-REGEN-086: set the cost of each generated bw_kib_wallgun(..., "gun") line of map i from its BO3 wall-buy
    (recipe props in emit order: kind wallbuy, a floor, a KIND weapon). Fail-closed if the count or the BO7 gun differs."""
    if not recipe:
        return t
    from bo3_own_map_script import gun
    wb = [e for e in recipe.get('props') or [] if e.get('kind') == 'wallbuy' and e.get('floor') is not None and gun(e['what'], recipe).split('_')[0] in kind]
    rx = re.compile(r'^(    bw_kib_wallgun\("([^"]+)", .*, )(\d+)(, "gun"\);)$', re.M)
    hits = list(rx.finditer(t))
    if len(hits) != len(wb):
        raise FieldError('%s: %d wall guns vs %d recipe wall-buys' % (name, len(hits), len(wb)))
    out, at = [], 0
    for m, e in zip(hits, wb):
        if m.group(2) != kind[gun(e['what'], recipe).split('_')[0]][0]:
            raise FieldError('%s: wall gun %s does not match %s' % (name, m.group(2), e['what']))
        out += [t[at:m.start(3)], str(price(name, e['what']))]
        at = m.end(3)
    return ''.join(out) + t[at:]
