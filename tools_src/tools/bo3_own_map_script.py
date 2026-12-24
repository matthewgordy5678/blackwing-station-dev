"""bo3_own_map_script.py (12-04): the game script of bo3_own_map.py. engine(...) = own_map/engine.gsc (how it plays, the same for all maps) + the data of each map.
One script for ALL own maps, because Kronos has only 64 script places. GSC rules of Kronos: no plain 0, texts up to 255 letters, no array literals."""
import json, os, re
import numpy as np
import bo3_own_map_extras as X
HERE = os.path.dirname(os.path.abspath(__file__))
Z, N = 'level.bw_kia_z', '\n'
BASE = {'zm_sat_firefly': (14159, -5989, 2700)}                              # the stage: free air high over the BO7 map, tried live with Kino
HIGH = 1800                                                                  # a map wider than Kino would touch BO7's towers (Harvest, live 12-04): it stands this much higher
B, BZ = 128, 192
# NACHT-006 (Claude 6, 12-07): a door whose opening catches no waypoint never shuts the zombie path (engine bw_a_sh).
# Nacht's upstairs_blocker (32 wide) sits between waypoint columns: widen its catch to 40 (catches waypoint 92 only).
# Per map on purpose: Kino has 3 such doors too, but its generated script must stay byte-identical until its own review.
DOOR_CATCH_MIN = {'zm_prototype': 40}
# KINO-PATH-007 (Claude 6, 12-07): Kino's backstage_door x2, alley_door2 and theater_to_foyer_door (1st opening) sit between
# waypoints. Rule: every waypoint link that crosses the door plane within 64 of the opening (z within 120) is cut by shutting
# its end nearest the opening. Checked: on Kino/Giant doors that already have shut points it picks exactly the same ones.
DOOR_LINK_CROSS = {'zm_theater', 'zm_factory'}   # zm_factory: GIANT-008 wnuen_inside_stair
# UCE-1213: the link-cross repair was an allow-list, so a map outside it (Verruckt: 5 of 10 doors) shipped doors that
# shut no waypoint at all -- and a door that shuts nothing does not stop a zombie, it is decoration with a price.
# The geometric rule is conservative (it only cuts a link that actually crosses the door plane, within 64 units along
# the opening and 120 in z), it reproduced the hand-found Giant and Kino points exactly, so it now runs for every map.
# Set False only to reproduce the pre-1213 output in a test.
DOOR_LINK_CROSS_ALL = True


def strips(d):
    """the openings of a door, or, for a door that was made as a box (converted maps), strips that fill the drawn box: [x, y, z, width, along]"""
    if not d.get('strips'):
        return d['openings']
    return [{'along': q[4], 'pos': [q[0], q[1]], 'z': q[2], 'width': q[3], 'hold': q[3], 'quiet': i > 0} for i, q in enumerate(d['strips'])]


def door_cross_for(r, P, links, x, y, z, width, al):
    """Which waypoints a door shuts: the emitter's own catch, else the per-map widening, else the link-cross rule.

    One function so the nav audit and the emitter cannot disagree. `width` is the door opening; `al` is True when the
    opening runs along x. Returns a list of waypoint ids (possibly empty when nothing crosses the doorway).
    """
    w = width / 2 + 8
    ins = [j for j, q in enumerate(P) if abs(q[2] - z) < 120 and abs(q[0] - x) < (w if al else 60) and abs(q[1] - y) < (60 if al else w)]
    if not ins and r.get('map') in DOOR_CATCH_MIN:                       # NACHT-006: narrow opening between waypoint columns
        w = max(w, DOOR_CATCH_MIN[r['map']])
        ins = [j for j, q in enumerate(P) if abs(q[2] - z) < 120 and abs(q[0] - x) < (w if al else 60) and abs(q[1] - y) < (60 if al else w)]
    if not ins and (r.get('map') in DOOR_LINK_CROSS or DOOR_LINK_CROSS_ALL):   # KINO-PATH-007 / UCE-1213
        ins = door_link_cross(P, links, x, y, z, al)
    return ins


def door_link_cross(P, links, x, y, z, along_x, lateral=64):
    out = set()
    for a, row in enumerate(links):
        for b in row:
            if b < a:
                continue
            pa, pb = P[a], P[b]
            if abs(pa[2] - z) >= 120 and abs(pb[2] - z) >= 120:
                continue
            i, k = (1, 0) if along_x else (0, 1)                             # i: across the plane, k: along the opening
            c = (y, x) if along_x else (x, y)
            if (pa[i] - c[0]) * (pb[i] - c[0]) > 0:
                continue
            t = (c[0] - pa[i]) / ((pb[i] - pa[i]) or 1e-9)
            if abs(pa[k] + t * (pb[k] - pa[k]) - c[1]) > lateral:
                continue
            out.add(min((a, b), key=lambda j: (P[j][0] - x) ** 2 + (P[j][1] - y) ** 2))
    return sorted(out)
# BO3 perk -> BO7 machine, perk and name. Perks that BO7 has not stand as the nearest one
PERK = {'specialty_quickrevive': ('t10_zm_machine_quick_revive', 'specialty_quickrevive', 'Quick Revive'), 'specialty_armorvest': ('t10_zm_machine_juggernog', 'specialty_juggernog', 'Juggernog'),
        'specialty_fastreload': ('t10_zm_machine_speed_cola', 'specialty_speedcola', 'Speed Cola'), 'specialty_doubletap2': ('t10_zm_machine_d_mod', 'specialty_d_mod', 'Double Tap'),   # GIANT-PARITY-009: BO7 has Double Tap (zm_bwb_test.gsc l.288, model in asset_hub_bo7_index)
        'specialty_staminup': ('t10_zm_machine_staminup', 'specialty_staminup', 'Stamin-Up'), 'specialty_deadshot': ('t10_zm_machine_deadshot', 'specialty_deadshot', 'Deadshot'),
        'specialty_phdflopper': ('t10_zm_machine_phd_flopper', 'specialty_phd_flopper', 'PhD Flopper'),
        # NACHT-004 (owner decision via Claude 1, 2026-12-07): Mule Kick is BO7 specialty_z_mod (staged zm_bwb_test.gsc l.290
        # 'Mule Kick', zm_bwb_makers.gsc third-gun check + stock price 4000). No BO7 Mule machine model is known: the base model
        # stays PhD's (it is replaced by the recipe's three_gun model and the perk's own scriptable in engine bw_kib_mach2/perkskin).
        'specialty_additionalprimaryweapon': ('t10_zm_machine_phd_flopper', 'specialty_z_mod', 'Mule Kick'),
        'specialty_widowswine': ('t10_zm_machine_death_perception', 'specialty_death_perception', 'Death Perception'),
        'specialty_electriccherry': ('t10_zm_machine_elemental_pop', 'specialty_elemental_pop', 'Elemental Pop')}
KIND = {'smg': ('sat_sm_otter_mp', 1000), 'ar': ('sat_ar_eagle_mp', 1200), 'shotgun': ('sat_sh_husky_mp', 1100), 'lmg': ('sat_lm_typhon_mp', 1500), 'sniper': ('sat_sn_caspian_mp', 1500),
        'pistol': ('sat_sm_gecko_mp', 750)}
# wall guns of add-on packs: their BO3 file name has no class in front -> the same gun under BO3's own name
ADDON = {'t4_ppsh': 'smg_ppsh'}


def gun(what, recipe=None):
    """the BO3 name whose first word is the class of the gun. A recipe that places the gun by hand (bw_script "wallguns", Harvest) keeps doing it"""
    if any(w.get('bo3') == what for w in ((recipe or {}).get('bw_script') or {}).get('wallguns') or []):
        return what
    return ADDON.get(what, what)


COST = {'smg_fastfire': 1000, 'smg_standard': 1000, 'ar_standard': 1200, 'ar_accurate': 1200, 'smg_versatile': 1250, 'pistol_fullauto': 750, 'smg_burst': 1000, 'shotgun_precision': 1100,
        'ar_marksman': 500, 'ar_longburst': 1500, 'shotgun_pump': 500, 'pistol_burst': 500, 'ar_cqb': 1000, 'sniper_fastbolt': 1500}
PRICES = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data', 'own_map_wallbuy_prices.json')


def _has_table(m, prices=None):
    prices = prices or wall_price.__defaults__[0]
    if not prices or not os.path.isfile(prices):
        return False
    with open(prices, encoding='utf-8') as fh:
        return bool(json.load(fh)['maps'].get(m or ''))


def wall_price(m, what, prices=PRICES):
    """G4-REGEN-086: BO3 wall-buy cost (x1 base) of map m from the per-map table (Claude 5, 083); COST/KIND only if the map has no table"""
    t = {}
    if prices and os.path.isfile(prices):
        with open(prices, encoding='utf-8') as fh:
            t = json.load(fh)['maps'].get(m or '', {})
    if t:
        if what not in t:
            raise ValueError('G4: no price for %s on %s' % (what, m))
        return t[what]
    what = gun(what)
    k = KIND.get(what.split('_')[0])
    return COST.get(what, k[1] if k else 0)


# the BO3 zombies (bo3_walker.py) of a map; without their zone the map plays with BO7's zombies
WALK = {'zm_prototype': ('der1', 'der2'), 'zm_theater': ('der1', 'der2')}
ZONES = r'E:\zm_bo7_custom_ff'


def walk_zones(m, zones=ZONES):
    """their zones; one for all of them when bo3_zone_merge.py put them together"""
    ks = [k for k, _t in walkers(m, zones)]
    one = {k.rstrip('0123456789') for k in ks}
    q = os.path.join(zones, 'bw_walk_' + ''.join(one))
    if len(one) == 1 and os.path.isfile(os.path.join(q, 'walkers.json')) and os.path.isfile(os.path.join(q, 'mod.ff')):
        return [os.path.basename(q)]
    return ['bw_walk_' + k for k in ks]


def walkers(m, zones=ZONES):
    """-> [(short, text for bw_wk_kind)] of the zones that are ready"""
    L = []
    for k in WALK.get(m, ()):
        d = os.path.join(zones, 'bw_walk_' + k)
        if os.path.isfile(os.path.join(d, 'mod.ff')) and os.path.isfile(os.path.join(d, 'walker.json')):
            with open(os.path.join(d, 'walker.json'), encoding='utf-8') as f:
                v = json.load(f)['moves']
            L.append((k, ' '.join('%d %g' % (v[q]['steps'], v[q]['way' if q in 'wr' else 'seconds']) for q in 'wrad')))
    return L


def num(q):
    q = round(float(q), 1)
    q = int(q) if q == int(q) else q
    return '%s - %s' % (Z, -q) if q < 0 else Z if q == 0 else str(q)


def vec(v):
    return ', '.join(num(q) for q in v)


def chunks(name, lines, n=150):
    """long lists as several functions, one frame each"""
    out = ['%s%d()\n{\n%s\n}\n' % (name, i // n, N.join(lines[i:i + n])) for i in range(0, len(lines), n)]
    return out, N.join('    %s%d();\n    waitframe();' % (name, i) for i in range(len(out)))


def joined(parts, most=200, sep='|'):
    out, s = [], ''
    for e in parts:
        if s and len(s) + len(e) + 1 > most:
            out.append(s); s = ''
        s += (sep if s else '') + e
    return out + ([s] if s else [])


def ground(r):
    """12-06 owner 'keep Kino inside Ashes, walk out to Ashes': the map's spot ON the host's ground (data/own_map_ground.json) or None = floating stage"""
    p = os.path.join(os.path.dirname(HERE), 'data', 'own_map_ground.json')
    try:
        with open(p, encoding='utf-8') as fh:
            return json.load(fh).get(r['host'], {}).get(r.get('map') or '')
    except (OSError, ValueError):
        return None


def stage(r, c=None):
    f = r['floor_box']
    if c is not None and r.get('stands_at'):                                 # the collision is built already, perhaps moved to a free spot: the rooms go where it stands
        return tuple(float(a) + float(b) for a, b in zip(r['stands_at'], c))
    g = ground(r)
    if g and c is not None:
        # the lowest floor of the map lands 2 units over the highest host ground of the footprint
        return g['x'], g['y'], g['ground_z'] + 2 - (f[2] - c[2])
    x, y, z = BASE[r['host']]
    return x, y, z + (HIGH if max(f[3] - f[0], f[4] - f[1]) > 4500 else 0)


def ground_lines(r, c=None):
    g = ground(r)
    if not g:
        return ''
    out = '\n    level.bw_m_ground = %s;' % num(int(g['ground_z']))
    if c is not None and g.get('exit_in') and g.get('exit_out'):
        # 12-06 owner "add the ladder so I can leave Kino for Ashes": Hold USE exit. inside = BO3 point of our map, outside = BO7 world point on the host's ground
        st = np.array(stage(r, c), float)
        out += '\n    level.bw_m_exin = (%s);' % vec(np.array(g['exit_in'], float) - np.array(c, float))
        out += '\n    level.bw_m_exout = (%s);' % vec(np.array(g['exit_out'], float) - st)
        # GEN-DRIFT-142 E: Kino collision-tile values that were set by hand in the live bw_m3_set (absent = no lines)
        if g.get('tiles'):
            out += '\n    level.bw_m_tiles = "%s";' % g['tiles']
        if g.get('tcut'):
            out += '\n    level.bw_m_tcut = strtok("%s", " ");' % ' '.join(str(int(v)) for v in g['tcut'])
        if g.get('tiles_exit'):
            out += '\n    level.bw_m_tiles_exit = %d;' % int(g['tiles_exit'])
    dg = g.get('door')
    if c is not None and dg:
        # 12-06 owner "a door I open from Ashes to Kino": door (BO3 units) + ramp down to the host ground (z_end in BO7 world)
        st = np.array(stage(r, c), float)
        cc = np.array(c, float)
        rp = dg['ramp']
        out += '\n    level.bw_m_dat = (%s);' % vec(np.array(dg['at'], float) - cc)
        out += '\n    level.bw_m_dw = %d;\n    level.bw_m_dp = %d;\n    level.bw_m_dc = %d;\n    level.bw_m_dn = "%s";' % (dg['width'], dg['plane'], dg['cost'], dg['name'])
        out += '\n    level.bw_m_rx = %s;\n    level.bw_m_rh = %d;\n    level.bw_m_ry0 = %s;\n    level.bw_m_ry1 = %s;' % (num(rp['x'] - cc[0]), rp['half'], num(rp['y0'] - cc[1]), num(rp['y1'] - cc[1]))
        out += '\n    level.bw_m_rz0 = %s;\n    level.bw_m_rz1 = %s;' % (num(dg['at'][2] - cc[2]), num(rp['z_end_world'] - st[2]))
    return out


def data(i, r, plan, looks, c):
    """GSC functions bw_m<i>_* of one map. r = recipe, looks = [(model, at, how far it is seen)], c = middle of the stage in BO3 units"""
    c, p = np.array(c, float), 'bw_m%d_' % i
    R = lambda *v: vec(np.array(v, float) - c)
    buck = {}
    extra_solid = X.solid(r, plan, c)
    walls = list(plan['walls'])
    dg = (ground(r) or {}).get('door')
    if dg and dg.get('gap'):
        # 12-06 door to the host map: our wall pieces in its gap go, the door's own pieces block it until it is bought
        gx0, gy0, gx1, gy1 = dg['gap']
        walls = [w for w in walls if not (gx0 <= w[1] <= gx1 and gy0 <= w[2] <= gy1)]
    all_solid_rows = list(plan['floors']) + walls + list(extra_solid)
    for k, x, y, z, a, b, g in all_solid_rows:
        q = np.array((x, y, z)) - c
        buck.setdefault((int(q[0] // B), int(q[1] // B), int(q[2] // BZ)), []).append('%s,%g,%g,%g,%g,%g,%g' % (k, round(q[0]), round(q[1]), round(q[2], 1), round(a, 1), round(b, 1), round(g, 1)))
    rows = ['    bw_a_row("%d %d %d", "%s");' % (*k, s) for k, l in sorted(buck.items()) for s in joined(l, 215)]
    P = plan['points']
    pts = ['    bw_a_pt("%s");' % s for s in joined(['%d,%d,%d,%s' % (*(np.array(q) - c).round(), ','.join(map(str, l))) for q, l in zip(P, plan['links'])], 230)]
    r1, c1 = chunks(p + 'rows', rows)
    r2, c2 = chunks(p + 'pts', pts)
    merged_guard = X.guard_rows(r, plan)
    grd = ['    bw_f_row("%d %d", "%s");' % (x, y, s) for x, y, l in merged_guard for s in joined(l, 230)]
    if not grd and plan.get('floors'):
        # 12-13 (P0 collision): a plan with floors and no floor guard emits a map with NO scripted floor collision, and
        # nothing downstream notices -- `bw_f_o` is simply never written, so bw_a_floorz() returns immediately and the
        # fall-catch is the only thing left. That is how The Giant shipped: its live solid.json is a stale 6-key plan
        # (no guard, no guard_box) from 2026-12-04, while Harvest Feast, Nacht and Kino all carry theirs. Say so loudly
        # rather than emit a quiet no-collision map; do not fail closed, because an owner test may be mid-flight.
        import sys as _sys
        print('WARNING %s: this solid plan has %d floor rows but NO floor guard -- the map will ship with scripted floor '
              'collision OFF (level.bw_f_o never set). Regenerate the plan (bo3_own_map.py <map> --step solid) from the '
              'recipe it was built from, or pass the guard through, before using this script for a real build.'
              % (plan.get('map') or '?', len(plan['floors'])), file=_sys.stderr)
        r['guard_missing'] = True
    r3, c3 = chunks(p + 'grd', ['    level.bw_f_o = level.bw_a_o + (%s);' % R(*plan['guard_box'])] + grd) if grd else ([], '')
    L = []
    T = {'door': {}, 'prop': {}}                                              # the map's own models (step things)
    for q in (r.get('things') or {}).values():
        k, w = q['use']
        for j in w if k == 'prop' else [w]:
            T[k][j] = q

    def model(q, at, an):
        if q:
            L.append('    level.bw_m_mm = "%s";\n    level.bw_m_mp = (%s);\n    level.bw_m_ma = (%s);' % (q['model'], R(*at), vec([(a + 180) % 360 - 180 for a in an])))
    for di, d in enumerate(r['doors']):
        for oi, o in enumerate(strips(d)):
            x, y = o['pos']
            z = o['z'] if o['z'] is not None else d['at'][0][2] - 30
            wide = o.get('hold') or o['width']                                # step solid: the whole opening, not only what was measured
            al = o['along'] == 'x'
            ins = door_cross_for(r, P, plan['links'], x, y, z, wide, al)
            el = d['electric'] or d['cost'] >= 10000                          # BO3: these open with the power
            lock = el and r.get('power')                                      # no power switch found = it could never be opened: free, as before
            if oi == 0 and di in T['door']:
                model(T['door'][di], T['door'][di]['at'], (0, 0, 0))
            if o.get('quiet'):
                L.append('    level.bw_m_mm = "tag_origin";\n    level.bw_m_mp = (%s);\n    level.bw_m_ma = (level.bw_kia_z, level.bw_kia_z, level.bw_kia_z);' % R(x, y, z))
            L.append('    bw_kib_door("%s", %s, %s, %s, %d, "%s");' % (d['id'], num(0 if el and not lock else d['cost']), num(1 if al else 0), R(x, y, z), wide, ' '.join(map(str, ins))))
            if el:
                L.append('    level.bw_kib_e.bw_kib_el = 1;')
            if lock:
                L.append('    level.bw_kib_e.bw_kib_epw = 1;')                 # the engine keeps it shut until the power is on
    boxes = []
    for ei, e in enumerate(r['props']):
        x, y, z = e['pos']
        f = e.get('floor')
        if f is None:
            continue
        q = T['prop'].get(ei)
        if q and e['kind'] in ('gum', 'wunderfizz', 'window'):
            L.append('    bw_m_prop("%s", (%s), (%s));' % (q['model'], R(x, y, z), vec((0, (e['yaw'] + 180) % 360 - 180, 0))))
            if e['kind'] == 'window':
                L += X.window(r, e, P, R)
        elif q and e['kind'] == 'box':
            L.append('    level.bw_m_box = "%s";' % q['model'])
        elif q and (e['kind'] != 'wallbuy' or gun(e['what'], r).split('_')[0] in KIND):
            model(q, e.get('gun_at') or e['pos'], e.get('gun_angles') or (0, e['yaw'], 0))
        elif q:
            L.append('    bw_m_prop("%s", (%s), (%s));' % (q['model'], R(*(e.get('gun_at') or e['pos'])), vec([(a + 180) % 360 - 180 for a in e.get('gun_angles') or (0, e['yaw'], 0)])))
        if e['kind'] == 'perk':
            m, pk, nm = PERK[e['bo3']]
            L.append('    bw_kib_mach2("%s", %s, %s, "nperk", %d, "%s", "%s");' % (m, R(x, y, f), num(e['front']), e['cost'], pk, nm))
        elif e['kind'] == 'pap':
            L.append('    bw_kib_mach2("t10_zm_pap_fxanim", %s, %s, "pap", 5000, "", "Pack-a-Punch");' % (R(x, y, z), num(e['front'])))
        elif e['kind'] == 'wallbuy':
            k = KIND.get(gun(e['what'], r).split('_')[0])
            if k:
                L.append('    bw_kib_wallgun("%s", %s, %s, %d, "gun");' % (k[0], R(x, y, f), num((e['front'] + 180) % 360), wall_price(r.get('map'), e['what'])))
                # GEN-DRIFT-142 (Claude 1 decision): recipe bw_script "wallbuy_rgun_off" = no BO3 real-gun rows for the
                # wall-buys (Harvest, until Claude 5 shows the 19 guns belong to the original gameplay); absent = as before
                if real(e['what'], r.get('map')) and not (r.get('bw_script') or {}).get('wallbuy_rgun_off'):
                    L.append('    bw_kib_rgun("%s");' % real(e['what'], r.get('map')))
        elif e['kind'] == 'box':
            boxes.append('%d,%d,%d,%d,%d' % (*(np.array((x, y, z)) - c).round(), e['front'], e['yaw']))
    L += X.lines(r, P, R, num)
    for buy in X.wall_buy_rows(r):
        # Reuse the already-present BO7 wall-buy carrier and the existing BO3
        # gun-key handoff. The required gun pack is collected by guns_of().
        L.append('    bw_kib_wallgun("%s", %s, %s, %d, "%s");' % (
            KIND['ar'][0], R(*buy['pos']), num(buy['yaw']), buy['cost'], buy['display']))
        L.append('    bw_kib_rgun("%s");' % buy['weapon'])
    for barricade in X.barricade_rows(r):
        for height in barricade['board_heights']:
            L.append('    bw_m_board("%s", %s, %s, %d, %g);' % (
                barricade['model'], R(*barricade['pos']), num(barricade['yaw']), height, barricade['scale']))
    w = r['power']
    if w and w.get('floor') is not None:
        L.append('    bw_kib_mach2("t10_zm_power_switch", %s, %s, "npower", %s, "", "Power");' % (R(w['pos'][0], w['pos'][1], w['floor']), num((w['front'] + 90) % 360), Z))
    else:
        L.append('    bw_kib_power();')                                       # this map has no switch: BO3 has the power on from the start
    if boxes:
        L.append('    level.bw_m_boxguns = "%s";' % roster(r['map']))
        L.append('    level.bw_kib_bx = strtok("%s", "|");' % '|'.join(boxes[:9]))
    lamp = [str(j) for j, q in enumerate(P) if (q[0] // 96) % 4 == 0 and (q[1] // 96) % 4 == 0]
    f = r['floor_box']
    far = max(np.linalg.norm(np.array(q) - c[:2]) for q in ((f[0], f[1]), (f[0], f[4]), (f[3], f[1]), (f[3], f[4])))
    st = np.array([r['start'][0], r['start'][1], r['start_floor'] + 14]) - c
    tele = r.get('teleport') or (np.array(r['start'][:2] + [r['start_floor'] + 14]))
    fn = lambda n, body: '%s%s()\n{\n%s\n}\n' % (p, n, body)
    return N.join([
        fn('set', '    level.bw_m_pieces = ' + str(len(all_solid_rows)) + ';\n    level.bw_kib_o = (%s);\n    level.bw_m_start = (%s);\n    level.bw_m_c = (%s);\n    level.bw_m_title = "%s";\n    level.bw_m_low = %s;\n    level.bw_m_far = %d;\n    level.bw_m_tele = (%s);\n    level.bw_m_lamps = "%s";' % (
            vec(stage(r, c)), vec(st), vec(c), re.sub(r'[^A-Za-z0-9 .\'-]', '', r['title']).upper(), num(f[2] - c[2] - 260), far + 900, vec(np.array(tele, float) - c), joined(lamp, 240, ' ')[0] if lamp else '') + mood_lines(r) + ground_lines(r, c)),
        fn('load', N.join(q for q in (c1, c2, c3) if q)), fn('looks', N.join('    bw_a_look("%s", (%s), %s);' % (n, vec(at), num(s)) for n, at, s in looks)), fn('build', N.join(L))] + r1 + r2 + r3)


def mood_lines(r):
    """12-06 lighting overhaul: the map's BO7 sun colour from data/own_map_moods.json (engine bw_x_mood applies it)"""
    p = os.path.join(os.path.dirname(HERE), 'data', 'own_map_moods.json')
    try:
        with open(p, encoding='utf-8') as fh:
            m = json.load(fh).get(r.get('map') or '', {})
    except (OSError, ValueError):
        return ''
    if not m.get('sun'):
        return ''
    a, b, g = (float(x) for x in m['sun'][:3])
    return '\n    level.bw_m_sun = (%g, %g, %g);\n    level.bw_m_suni = %g;' % (a, b, g, float(m.get('intensity', .08)))


_OVR = {}


def _overrides():
    """Owner-assigned wall-buy keys, per map. NOT part of the global BO3 table: a map that needed a weapon the source
    never names gets its own entry here, so no other map can inherit it."""
    global _OVR
    if _OVR:
        return _OVR
    import json as _j
    p = os.path.join(os.path.dirname(HERE), 'data', 'mustafar_wallbuy_assignments.json')
    try:
        d = _j.load(open(p, encoding='utf-8'))
        _OVR = {(d.get('map'), k): v.get('key') for k, v in (d.get('assignments') or {}).items()}
    except (OSError, ValueError):
        _OVR = {}
    return _OVR


def real(what, map_name=None):
    """BO3's weapon file name of a wall gun -> our gun (tools/bo3_gun_stats.py).

    A map-keyed owner assignment is consulted first (see _overrides) so a class label the BO3 source never named still
    resolves for THAT map only.
    """
    import bo3_gun_stats as S
    own = _overrides().get((map_name, what))
    if own:
        return own
    what = gun(what)
    return next((k for k, w in S.WEAPON.items() if w == what), None)


# what the box gives: the guns every BO3 Zombies map has + the ones in the files of the map itself (weapon_stats of zm_theater / zm_prototype)
EVERY = 'kn44 icr1 hvk30 m8a7 manowar sheiva vmp weevil vesper pharo kuda brm dingo gorgon dredge brecci haymaker argus krm262 drakon svg100 locus lcar9 xm53 raygun raygun2 thundergun'
BOX = {'zm_theater': EVERY + ' mp40 ppsh galil m16 famas garand peacekeeper razorback', 'zm_prototype': EVERY + ' mp40 ppsh stg44 thompson famas garand peacekeeper razorback'}


def roster(m):
    """The Mystery Box's guns for a map.

    UCE-1213: this used to be an allow-list, so any map outside it (Verruckt, Harvest, ...) registered box spots and
    then rolled from an EMPTY list -- `bw_kib_rbox` returns before paying when `bw_m_boxguns` is undefined, so the box
    was a prop with a price and no gun. Every BO3 Zombies map has the standard set, so that is the floor for any map
    the table does not name; the two maps measured from their own weapon files keep their extra guns.
    """
    return BOX.get(m) or EVERY


def guns_of(m, r):
    """all BO3 guns of a map: start, walls, box"""
    w = [real(e['what'], r.get('map')) for e in r['props'] if e['kind'] == 'wallbuy']
    authored = [q['weapon'] for q in X.wall_buy_rows(r)]
    return list(dict.fromkeys(['mr6'] + [k for k in w if k] + roster(m).split() + authored))


OVERLAYS = os.path.join(HERE, '..', 'data', 'own_map_overlays')


def engine(maps, host='zm_sat_firefly', zones=ZONES, overlays=OVERLAYS, recipes=None):
    """maps = [(name, data text)] -> the whole script"""
    import own_map_fields   # RECIPE-FIELDS-084: recipe.json "bw_script" fields first, overlays last
    def _fields(n):
        p = os.path.join(recipes or os.path.join(zones, '_own'), n, 'recipe.json')
        if not os.path.isfile(p):
            return None
        with open(p, encoding='utf-8') as f:
            return json.load(f)
    def _price(n):
        return lambda what, default: wall_price(n, what) if _has_table(n) else default
    maps = [(n, own_map_fields.apply(own_map_fields.reprice(d, i, n, _fields(n), KIND, wall_price), i, (_fields(n) or {}).get('bw_script'), _price(n)))
            for i, (n, d) in enumerate(maps)]
    with open(os.path.join(HERE, 'own_map', 'engine.gsc'), encoding='utf-8') as source:
        t = source.read()
    pick = lambda f: 'bw_m_%s()\n{\n%s\n}\n' % (f, N.join('    if (level.bw_own == "%s")\n    {\n        bw_m%d_%s();\n    }' % (n, i, f) for i, (n, _d) in enumerate(maps)))
    t += N + 'bw_m_host()\n{\n    return "%s";\n}\n\nbw_m_is(n)\n{\n    return %s;\n}\n\n' % (host, ' || '.join('n == "%s"' % n for n, _d in maps))
    if any('bw_m_board(' in d for _n, d in maps):
        t += '''
bw_m_board(model, x, y, z, yaw, board_z, scale)
{
    if (!modelexists(model))
    {
        return;
    }
    level.bw_m_ba = (90, yaw, level.bw_kia_z);
    level.bw_m_bc = (x, y, z + board_z);
    level.bw_m_bv = (0, -80.2, 147.35) * scale;
    level.bw_m_bo = AnglesToForward(level.bw_m_ba) * level.bw_m_bv[0] - AnglesToRight(level.bw_m_ba) * level.bw_m_bv[1] + AnglesToUp(level.bw_m_ba) * level.bw_m_bv[2];
    level.bw_kia_e = spawn("script_model", level.bw_kib_o + level.bw_m_bc - level.bw_m_bo);
    if (!isdefined(level.bw_kia_e))
    {
        return;
    }
    level.bw_kia_e dontinterpolate();
    level.bw_kia_e.angles = level.bw_m_ba;
    level.bw_kia_e setmodel(model);
    level.bw_kia_e setscale(scale);
    level.bw_kia_made[level.bw_kia_made.size] = level.bw_kia_e;
    waitframe();
}
'''
    t += N.join(pick(f) for f in ('set', 'load', 'looks', 'build')) + N + N.join(d for _n, d in maps)
    with open(os.path.join(HERE, 'own_map', 'walker.gsc'), encoding='utf-8') as f:
        t += N + f.read()
    walk = [(n, walkers(n, zones)) for n, _d in maps]
    rows = [['    if (level.bw_own == "%s")' % n, '    {'] + ['        bw_wk_kind("%s", "%s");' % w for w in ws] + ['    }'] for n, ws in walk if ws]
    t += N + N.join(['bw_m_walk()', '{'] + sum(rows, []) + ['}', ''])
    tail = os.path.join(HERE, 'own_map', 'tail.gsc')                   # 2AE-RESTACK-086: map systems appended after bw_m_walk (HARVEST-PERKS-2AE)
    if os.path.isfile(tail):
        with open(tail, encoding='utf-8') as f:
            t += N + f.read()
    import nozero
    t, _n = nozero.fix(t, Z)
    bad = [s for s in re.findall(r'"([^"\n]*)"', t) if len(s) > 255]
    assert not bad, bad[:2]
    import own_map_overlay
    t = own_map_overlay.apply(t, [n for n, _d in maps], overlays)   # GEN-OVERLAY-HOOK-082: last step, fail-closed
    return t
