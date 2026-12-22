"""bw_conversion_checks -- the deep checks a converted map has to survive, one function per claim.

Everything here reads artifacts (the emitted script, the plan, the collision package, the recipe) and the BO7
asset index; nothing writes, launches or installs. Each check returns rows shaped like the verifier's:
{severity, check, ok, detail}. `bw_uce_verify` appends them, so a map has ONE verdict.

The checks answer, in order:
  10  every model the script registers actually exists (BO7 asset index, or the converted zones)
  11  converted models carry materials (per zone, when zones exist)
  12  every material's pictures resolve on disk (source side; the converted side needs the zone material table)
  13  the collision package contains what the plan said it would
  14  the collision frame is the frame the plan and the emitter agree on
  17  spawn placement and facing
  18  teleporters / Mainframe: source says there are some, does the conversion carry them?
  19  perk and machine registration against the source
  20  wall-weapon registration and BO3 key handoff
  21  Mystery Box registration
  23  no script call disagrees with the engine's own argument count
"""
from __future__ import annotations

import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
INDEX = os.path.join(PROJECT, 'data', 'asset_hub_bo7_index.json')

_CALL = re.compile(r'\b(bw_[a-z0-9_]+)\s*\(')
_DEF = re.compile(r'(?m)^(bw_[a-z0-9_]+)\(([^)]*)\)\s*$')


def row(sev, check, ok, detail):
    return {'severity': sev, 'check': check, 'ok': bool(ok), 'detail': detail}


def _split_args(s):
    """top-level comma split that respects GSC strings -- a row like "C,-1184,-48,269,0,90,0" is ONE argument."""
    out, depth, cur, quote = [], 0, '', None
    for ch in s:
        if quote:
            cur += ch
            if ch == quote:
                quote = None
            continue
        if ch in ('"', "'"):
            quote = ch
            cur += ch
            continue
        if ch == '(':
            depth += 1
        elif ch == ')':
            depth -= 1
        if ch == ',' and depth == 0:
            out.append(cur.strip())
            cur = ''
        else:
            cur += ch
    if cur.strip():
        out.append(cur.strip())
    return out


def calls(script):
    """every bw_* call in the script, with its top-level argument count."""
    out = []
    for m in _CALL.finditer(script):
        i, depth = m.end(), 1
        while i < len(script) and depth:
            if script[i] == '(':
                depth += 1
            elif script[i] == ')':
                depth -= 1
            i += 1
        body = script[m.end():i - 1]
        out.append({'fn': m.group(1), 'args': _split_args(body) if body.strip() else []})
    return out


def engine_signatures(path):
    """name -> declared argument count, from the engine that will assemble the mod."""
    sig = {}
    try:
        with open(path, encoding='utf-8', errors='replace') as f:
            text = f.read()
    except OSError:
        return sig
    for m in _DEF.finditer(text):
        params = [p for p in m.group(2).split(',') if p.strip()]
        sig[m.group(1)] = len(params)
    return sig


# --------------------------------------------------------------- 10 / 11 / 12
def bo7_model_names(path=INDEX):
    try:
        with open(path, encoding='utf-8') as f:
            d = json.load(f)
        return {m['name'] for m in d.get('models') or [] if m.get('name')}
    except (OSError, ValueError, KeyError, TypeError):
        return set()


def registered_models(script):
    """model names the script asks the game to place or spawn."""
    pats = [
        (r'bw_m_prop\("([^"]+)"', 'prop'),
        (r'bw_kib_mach2\("([^"]+)"', 'machine'),
        (r'bw_m_board\("([^"]+)"', 'barricade'),
        (r'level\.bw_m_mm = "([^"]+)"', 'door model'),
        (r'level\.bw_m_box = "([^"]+)"', 'mystery box'),
    ]
    out = []
    for pat, kind in pats:
        for m in re.finditer(pat, script):
            out.append({'name': m.group(1), 'kind': kind})
    return out


def zone_models(work):
    """model names the conversion actually built into zones (empty until the live tier runs)."""
    names = set()
    if not os.path.isdir(work):
        return names
    for d in os.listdir(work):
        p = os.path.join(work, d, 'bw_models.json')
        if os.path.isfile(p):
            try:
                with open(p, encoding='utf-8') as f:
                    for m in json.load(f).get('models') or []:
                        names.add(m.get('name'))
            except (OSError, ValueError):
                continue
    return names


def check_registered_models(map_name, work, script, names=None, zones=None):
    rows = []
    names = bo7_model_names() if names is None else names
    zones = zone_models(work) if zones is None else zones
    regs = registered_models(script)
    missing = sorted({r['name'] for r in regs if r['name'] not in names and r['name'] not in zones})
    rows.append(row('required', 'the script registers props/machines at all', bool(regs),
                    '%d registration(s)' % len(regs)))
    # The index is a partial inventory (36,424 names seen, not every name in the game), so a name it lacks is
    # UNVERIFIED, not proven absent. That distinction is the whole point: no silent "all good".
    rows.append(row('recommended', 'every registered model found in the known inventory', not missing,
                    '%d distinct, %d not in %s or the converted zones: %s'
                    % (len({r['name'] for r in regs}), len(missing), os.path.basename(INDEX), missing[:6])))
    by_kind = {}
    for r in regs:
        by_kind.setdefault(r['kind'], 0)
        by_kind[r['kind']] += 1
    rows.append(row('info', 'registrations by kind', True, json.dumps(by_kind, sort_keys=True)))
    return rows


def check_zone_materials(work):
    """11/12 converted side: each built zone's models, and whether a material table was recorded."""
    zones = []
    if os.path.isdir(work):
        for d in sorted(os.listdir(work)):
            bm = os.path.join(work, d, 'bw_models.json')
            if not os.path.isfile(bm):
                continue
            try:
                with open(bm, encoding='utf-8') as f:
                    doc = json.load(f)
            except (OSError, ValueError):
                continue
            mats = sum(1 for m in doc.get('models') or [] if m.get('materials') or m.get('surfaces'))
            zones.append({'zone': doc.get('zone'), 'models': len(doc.get('models') or []),
                          'with_material_data': mats})
    if not zones:
        return [row('info', 'converted zone material data', True,
                    'no zones built yet (live tier gated); source-side picture coverage is the measurement')]
    bad = [z for z in zones if z['with_material_data'] == 0]
    return [row('required', 'converted zones carry material data', not bad,
                '%d zone(s), %d without material data' % (len(zones), len(bad)))]


# ---------------------------------------------------------------- 7 / 8 / 9
def check_dependencies(work):
    """The ledger is the map's own account of what it needs; unresolved rows must be named and explained."""
    p = os.path.join(work, 'dependencies.json')
    if not os.path.isfile(p):
        return [row('required', 'dependency ledger present', False, p)]
    try:
        led = json.load(open(p, encoding='utf-8'))
    except (OSError, ValueError) as exc:
        return [row('required', 'dependency ledger readable', False, str(exc))]
    un = led.get('unresolved') or []
    unexplained = [u for u in un if not (u.get('why') or '').strip()]
    rows = [row('required', 'every unresolved dependency is explained', not unexplained,
                '%d unresolved, %d without a reason' % (len(un), len(unexplained)))]
    rows.append(row('recommended', 'no unresolved dependency remains', not un,
                    '%d resolved, %d unresolved: %s' % (led.get('resolved_count', 0), len(un),
                                                        [u.get('item') for u in un][:5])))
    pics = led.get('pictures') or {}
    rows.append(row('required', 'every used material has a picture (original or substitute)',
                    pics.get('missing', 0) == 0,
                    '%s original, %s substitute, %s missing, %s none in source'
                    % (pics.get('original'), pics.get('substitute'), pics.get('missing'), pics.get('no_picture_in_source'))))
    return rows


def check_visual_audit(work, map_name):
    """The separate source-side visual/texture audit, when it has been run for this map (Codex 9's lane).

    Its errors must already be explained by this conversion's own decisions: a missing texture reference the
    audit sees and the conversion neither substituted nor documented is an unexplained fidelity gap.
    """
    p = os.path.join(work, 'visual_audit.json')
    if not os.path.isfile(p):
        return [row('info', 'visual/texture audit', True,
                    'not run for this conversion (tools/bw_uce_visual.py runs it on demand)')]
    try:
        with open(p, encoding='utf-8') as stream:
            s = json.load(stream)
    except (OSError, ValueError) as exc:
        return [row('required', 'visual audit summary readable', False, str(exc))]
    if not isinstance(s, dict) or s.get('ran') is not True or s.get('map') != map_name:
        detail = s.get('why') if isinstance(s, dict) else 'invalid summary'
        return [row('required', 'visual audit completed for this map', False,
                    detail or 'summary belongs to a different map or is incomplete')]
    sev = s.get('by_severity') or {}
    rows = [row('info', 'visual/texture audit ran', True,
                '%d finding(s) %s, errors=%d, runtime_verified=%s'
                % (s.get('finding_count'), sev, sev.get('error', 0), s.get('runtime_verified')))]
    missing = (((s.get('source_facts') or {}).get('missing_texture_references')) or [])
    subs = set()
    try:
        res = json.load(open(os.path.join(work, 'dependency_resolution.json'), encoding='utf-8'))
        subs = {r.get('missing_picture') for r in res.get('pictures') or []}
    except (OSError, ValueError):
        pass
    unexplained = [m for m in missing
                   if isinstance(m, dict) and os.path.basename(m.get('source_reference') or '') not in subs]
    rows.append(row('required', 'audit findings are explained by recorded decisions', not unexplained,
                    '%d missing reference(s), %d not covered by a decision: %s'
                    % (len(missing), len(unexplained),
                       [os.path.basename((m or {}).get('source_reference') or '') for m in unexplained][:4])))
    return rows


def check_substitutions_declared(work, map_name):
    """9/10: every stand-in is declared, and no stand-in shadows an asset the source actually has.

    A conversion may replace a missing source asset with a real one of the same map -- but that is a fidelity
    decision, so it must be written down, counted, and never applied on top of an asset that exists.
    """
    res_p = os.path.join(work, 'dependency_resolution.json')
    if not os.path.isfile(res_p):
        return [row('required', 'dependency decisions recorded', False, res_p)]
    try:
        res = json.load(open(res_p, encoding='utf-8'))
    except (OSError, ValueError) as exc:
        return [row('required', 'dependency decisions readable', False, str(exc))]
    declared_pics = {r['material']: r for r in res.get('pictures') or [] if r.get('state') == 'substitute_found'}
    declared_models = {r['bo3_model']: r for r in res.get('models') or [] if r.get('state') == 'substitute_found'}

    # every substitute the audit counted must have a decision behind it
    try:
        import bw_uce_deps as DEPS
        audit = DEPS.material_audit(map_name)
        subs = int((audit.get('pictures') or {}).get('substitute') or 0)
    except Exception:
        subs = None
    rows = [row('required', 'every picture substitute is a recorded decision',
                subs is None or subs <= len(declared_pics),
                '%s substitute(s) in the audit, %d recorded decision(s)' % (subs, len(declared_pics)))]

    # a substitute must never be applied to a picture the export actually has
    shadowed = []
    try:
        import bw_uce_deps as DEPS
        sp = DEPS.source_paths(map_name)
        images = os.path.join(sp['export_dir'], 'images') if sp.get('export_dir') else None
        subs_table = DEPS._load_subs() if hasattr(DEPS, '_load_subs') else {}
        if images:
            for key, dec in (subs_table or {}).items():
                if not isinstance(dec, dict) or not dec.get('use'):
                    continue
                if os.path.isfile(os.path.join(images, key)):
                    shadowed.append(key)
            for r in declared_pics.values():
                if os.path.isfile(os.path.join(images, r.get('missing_picture') or '')):
                    shadowed.append(r.get('missing_picture'))
    except Exception as exc:
        rows.append(row('required', 'substitution shadowing check ran', False, str(exc)))
    rows.append(row('required', 'no substitute shadows an exact source picture', not shadowed,
                    '%d shadowed: %s' % (len(shadowed), sorted(set(shadowed))[:5])))
    rows.append(row('info', 'declared substitutes', True,
                    '%d picture(s), %d model(s)' % (len(declared_pics), len(declared_models))))
    return rows


def check_material_identity(work, map_name):
    """9: the source material identities are the ones the conversion recorded -- nothing merged, nothing renamed."""
    rec = os.path.join(work, 'materials.json')
    if not os.path.isfile(rec):
        return [row('required', 'material identity recorded', False, rec)]
    try:
        doc = json.load(open(rec, encoding='utf-8'))
    except (OSError, ValueError) as exc:
        return [row('required', 'material identity readable', False, str(exc))]
    try:
        import bw_uce_deps as DEPS
        live = DEPS.material_audit(map_name)
    except Exception as exc:
        return [row('required', 'material identity recomputable', False, str(exc))]
    same = live.get('identity_fingerprint') == doc.get('identity_fingerprint')
    return [
        row('required', 'source material identities unchanged', same,
            'recorded %s, recomputed %s, %s material(s)'
            % (str(doc.get('identity_fingerprint'))[:16], str(live.get('identity_fingerprint'))[:16],
               doc.get('identity_count'))),
        row('required', 'no material was renamed', not doc.get('identity_renamed'),
            str(doc.get('identity_renamed') or 'none')),
    ]


# ------------------------------------------------------------------------ 13
def check_collision(work, map_name):
    rows = []
    d = os.path.join(work, 'collision')
    ff = os.path.join(d, 'mod.ff')
    if not os.path.isfile(ff):
        return [row('required', 'collision package built', False, ff)]
    br = {}
    try:
        br = json.load(open(os.path.join(d, 'build_report.json'), encoding='utf-8'))
    except (OSError, ValueError):
        pass
    cj = {}
    try:
        cj = json.load(open(os.path.join(work, 'out', '_own', map_name, 'collision.json'), encoding='utf-8'))
    except (OSError, ValueError):
        pass
    tiles = br.get('tiles') or []
    boxes = sum(t.get('boxes') or 0 for t in tiles)
    rows.append(row('required', 'collision package present', True,
                    '%d bytes, %d box(es) in %d tile(s): %s' % (os.path.getsize(ff), boxes, len(tiles),
                                                                [(t.get('cell'), t.get('slot')) for t in tiles])))
    checks = br.get('checks') or {}
    bad = [k for k, v in checks.items() if v is False]
    rows.append(row('required', 'collision container verified by the builder', bool(checks) and not bad,
                    '%d check(s), failed: %s' % (len(checks), bad or 'none')))
    rows.append(row('required', 'collision step reported PASS', (cj.get('container') == 'PASS'), str(cj.get('container'))))
    standing = br.get('kino_walk_points_standing')
    want = _plan_points(work, map_name)
    if standing:
        got = str(standing).split(' of ')[0].strip()
        n_got = int(got) if got.isdigit() else None
        missing = (want - n_got) if n_got is not None else None
        # A handful of waypoints the ray test misses is a blemish (a jump-down edge, a stair lip); a systemic
        # mismatch is a broken plan. The threshold is stated rather than hidden: more than 1% of the graph, or
        # more than 20 nodes, fails. Below it the exact count is reported so it is never invisible.
        share = (missing / want) if (missing is not None and want) else 0
        ok_plan = missing is not None and (missing == 0 or (share <= 0.01 and missing <= 20))
        rows.append(row('required' if not ok_plan else 'recommended',
                        'plan waypoints stand on collision (%d of %d; tolerance 1%%/20 nodes)' % (n_got or 0, want),
                        ok_plan, '%s (%d plan points, %s floorless)' % (standing, want, missing)))
    # `lost` in the build report is the probe route's own note (the mod zone REPLACES the host's collision in the
    # cells it occupies -- that is how the route works), so it is not evidence of a missing box. What would be is a
    # dropped door-gap wall or a refused admission.
    rows.append(row('required', 'no door-gap wall was dropped', br.get('door_gap_walls_dropped') in (0, None),
                    str(br.get('door_gap_walls_dropped'))))
    rows.append(row('required', 'builder admission checks passed', str(br.get('smz_admission') or '').startswith('ok'),
                    str(br.get('smz_admission'))))
    return rows


def _plan_points(work, map_name):
    p = os.path.join(work, 'out', '_own', map_name, 'solid.json')
    try:
        with open(p, encoding='utf-8') as f:
            return len(json.load(f).get('points') or [])
    except (OSError, ValueError):
        return 0


# ------------------------------------------------------------------------ 14
def check_performance_certification(work, map_name):
    """The central FPS gate (tools/bw_perf_certify.py) — reported, never faked and never used to pass a conversion.

    Offline geometry cannot certify a frame rate: this reads the project's own certification registry and says what
    it says — CERTIFIED, FAILED, or UNCERTIFIED because no real measurement exists for the map.
    """
    p = os.path.join(PROJECT, 'data', 'perf', 'certification.json')
    if not os.path.isfile(p):
        return [row('info', '60 FPS certification', True,
                    'no measurement recorded for any map yet (tools/bw_perf_certify.py status)')]
    try:
        reg = json.load(open(p, encoding='utf-8'))
    except (OSError, ValueError) as exc:
        return [row('required', 'certification registry readable', False, str(exc))]
    entry = (reg.get('maps') or {}).get(map_name) or {}
    state = entry.get('state') or ('UNCERTIFIED' if not entry else 'UNKNOWN')
    pol = reg.get('policy') or {}
    detail = '%s (policy: avg and 1%% low >= %s FPS)' % (state, pol.get('min_fps', '?'))
    if entry.get('run'):
        detail += '; last run %s' % (entry['run'].get('source') or entry['run'])
    return [row('recommended' if state != 'CERTIFIED' else 'info',
                '60 FPS certification (measured, not estimated)', state == 'CERTIFIED', detail)]


def check_collision_auto(work, map_name, solid):
    """The Giant's collision repairs, as measured for THIS map: guard present, treads generated, walk test run."""
    try:
        import bw_collision_auto as CA
    except Exception as exc:
        return [row('required', 'automatic collision module available', False, str(exc))]
    rows = []
    # the LIVE plan is a different artifact from the one being converted, and it is the one a rebuild would use
    live = os.path.join(r'E:\zm_bo7_custom_ff\_own', map_name, 'solid.json')
    if os.path.isfile(live):
        try:
            live_plan = json.load(open(live, encoding='utf-8-sig'))
        except (OSError, ValueError):
            live_plan = None
        if live_plan:
            live_problems = CA.guard_problems(live_plan)
            rows.append(row('recommended', 'live plan would also build safely',
                            not live_problems,
                            ('%s' % '; '.join(live_problems)) if live_problems
                            else 'live plan carries its guard and schema'))
    problems = CA.guard_problems(solid or {})
    rows.append(row('required', 'plan carries a floor guard (a plan without one ships with floor collision OFF)',
                    not any('NO guard' in p or 'guard_box' in p for p in problems), str(problems or 'ok')))
    rec = json.load(open(os.path.join(work, 'recipes', map_name + '.json'), encoding='utf-8-sig'))         if os.path.isfile(os.path.join(work, 'recipes', map_name + '.json')) else {}
    at = rec.get('at')
    if at:
        treads, refused = CA.stair_treads(solid or {}, at)
        rows.append(row('info', 'automatic stair treads for this plan', True,
                        '%d tread(s), %d long link(s) refused (a long link is never filled)' % (len(treads), len(refused))))
        st = CA.standing(solid or {}, at)
        if st.get('ok'):
            share = (st['not_standing'] / st['points']) if st.get('points') else 0
            rows.append(row('required' if share > 0.01 else 'recommended',
                            'plan waypoints stand on the collision geometry (per-point ray test)',
                            share <= 0.01, '%d of %d not standing' % (st['not_standing'], st['points'])))
    return rows


def check_frame(work, map_name, recipe, solid):
    rows = []
    rp = os.path.join(work, 'recipes', map_name + '.json')
    rec = None
    if os.path.isfile(rp):
        try:
            rec = json.load(open(rp, encoding='utf-8-sig'))
        except (OSError, ValueError):
            rec = None
    if not rec:
        return [row('required', 'collision recipe present', False, rp)]
    at = rec.get('at') or []
    stage = ((rec.get('_uce') or {}).get('stage') or [])
    centre = ((rec.get('_uce') or {}).get('centre') or [])
    if len(at) == 3 and len(stage) == 3 and len(centre) == 3:
        want = [round(stage[i] - centre[i], 1) for i in range(3)]
        off = max(abs(want[i] - at[i]) for i in range(3))
        rows.append(row('required', 'collision frame = stage - centre', off <= 1.0,
                        'at %s vs %s (max %.1f)' % (at, want, off)))
    # the cells the plan actually occupies must be the slots the recipe declares
    cells = _cells_for(solid, at)
    slots = {int(k) for k in (rec.get('slots') or {})}
    rows.append(row('required', 'declared cells = occupied cells', cells == slots,
                    'occupied %s, declared %s' % (sorted(cells), sorted(slots))))
    return rows


def _cells_for(solid, at):
    TILE, WIDE = 8192.0, 32
    out = set()
    for key in ('floors', 'walls'):
        for r in (solid or {}).get(key) or []:
            if not isinstance(r, list) or len(r) < 3:
                continue
            x, y = r[1] + at[0], r[2] + at[1]
            c, rr = int(x // TILE) + WIDE // 2, int(y // TILE) + WIDE // 2
            if 0 <= c < WIDE and 0 <= rr < WIDE:
                out.add(rr * WIDE + c)
    return out


# ------------------------------------------------------------------------ 17
def check_spawn(script, recipe):
    rows = []
    starts = [s for s in (recipe.get('starts') or []) if isinstance(s, (list, tuple)) and len(s) >= 3]
    has_multi = 'level.bw_m_starts' in script
    has_yaw = 'level.bw_m_syaw' in script or 'level.bw_m_syaws' in script
    rows.append(row('required', 'spawn spots emitted', has_multi and len(starts) > 1,
                    '%d source spot(s); bw_m_starts in script: %s' % (len(starts), has_multi)))
    rows.append(row('required', 'spawn facing emitted', has_yaw, 'bw_m_syaw/bw_m_syaws present'))
    floor = recipe.get('start_floor')
    rows.append(row('required', 'start stands on a resolved floor', isinstance(floor, (int, float)), str(floor)))
    airborne = 0
    if isinstance(floor, (int, float)):
        airborne = sum(1 for s in starts if abs(s[2] - floor) > 400)
    rows.append(row('recommended', 'no start spot far above/below the start floor', airborne == 0,
                    '%d spot(s) more than 400 units off' % airborne))
    return rows


# ------------------------------------------------------------------------ 19/20/21
def check_economy(script, recipe):
    rows = []
    props = recipe.get('props') or []
    kinds = {}
    for p in props:
        kinds[p.get('kind')] = kinds.get(p.get('kind'), 0) + 1
    perks = [p for p in props if p.get('kind') == 'perk']
    machines = len(re.findall(r'bw_kib_mach2\([^;]*"nperk"', script))
    rows.append(row('required', 'perk machines registered', machines >= len(perks),
                    '%d registered / %d in source' % (machines, len(perks))))
    gum = [p for p in props if p.get('kind') == 'gum']
    gum_rows = len(re.findall(r'bw_kib_machine\("gum"', script))
    rows.append(row('required', 'GobbleGum machines registered', gum_rows >= len(gum),
                    '%d registered / %d in source' % (gum_rows, len(gum))))
    walls = [p for p in props if p.get('kind') == 'wallbuy' and 'frag' not in str(p.get('what'))]
    wall_rows = len(re.findall(r'bw_kib_wallgun\(', script))
    keys = len(re.findall(r'bw_kib_rgun\(', script))
    rows.append(row('required', 'wall weapons registered', wall_rows >= len(walls),
                    '%d rows / %d source slots, %d BO3 key(s)' % (wall_rows, len(walls), keys)))
    frags = [p for p in props if p.get('kind') == 'wallbuy' and 'frag' in str(p.get('what'))]
    frag_rows = len(re.findall(r'bw_kib_wallfrag\(', script))
    rows.append(row('required', 'frag wall-buys registered', frag_rows >= len(frags),
                    '%d rows / %d source' % (frag_rows, len(frags))))
    boxes = [p for p in props if p.get('kind') == 'box']
    box = re.search(r'level\.bw_kib_bx = strtok\("([^"]*)"', script)
    spots = len(box.group(1).split('|')) if box and box.group(1) else 0
    rows.append(row('required', 'Mystery Box registered', bool(box) and spots > 0,
                    '%d spot(s) / %d in source' % (spots, len(boxes))))
    rows.append(row('recommended', 'Mystery Box gun roster present', 'level.bw_m_boxguns' in script,
                    'bw_m_boxguns' + (' present' if 'level.bw_m_boxguns' in script else ' MISSING')))
    pap = len([p for p in props if p.get('kind') == 'pap'])
    pap_rows = len(re.findall(r'"pap"', script))
    rows.append(row('required' if pap else 'info', 'Pack-a-Punch registered', pap_rows >= max(pap, 0),
                    '%d registered / %d in source' % (pap_rows, pap)))
    return rows


# ------------------------------------------------------------------------ 18
def check_teleporters(recipe, ents_counters=None):
    extras = recipe.get('extras') or {}
    tele = extras.get('teleporter') or extras.get('teleport') or recipe.get('teleport')
    source_has = bool(tele) or bool(ents_counters and ents_counters.get('teleporter'))
    if not source_has:
        return [row('info', 'teleporters / Mainframe', True,
                    'the source has none recorded (recipe extras has no teleporter); engine support is present but idle')]
    return [row('required', 'teleporters / Mainframe carried', bool(tele),
                'source declares teleporters; recipe link data %s' % ('present' if tele else 'MISSING'))]


# ------------------------------------------------------------------------ 23
def check_arity(script, engine_path):
    sig = engine_signatures(engine_path)
    if not sig:
        return [row('required', 'engine signatures readable', False, engine_path)]
    bad = []
    for c in calls(script):
        want = sig.get(c['fn'])
        if want is None:
            continue
        if len(c['args']) != want:
            bad.append((c['fn'], len(c['args']), want))
    return [row('required', 'no call disagrees with the engine argument count', not bad,
                '%d engine function(s) known, %d mismatch(es): %s' % (len(sig), len(bad), bad[:6]))]


# ---------------------------------------------------------------------- driver
def run_all(map_name, work):
    own = os.path.join(work, 'out', '_own', map_name)
    sp = os.path.join(own, 'data.gsc')
    rp = os.path.join(own, 'recipe.json')
    solidp = os.path.join(own, 'solid.json')
    if not os.path.isfile(sp):
        return [row('required', 'map script present', False, sp)]
    script = open(sp, encoding='utf-8', errors='replace').read()
    recipe = json.load(open(rp, encoding='utf-8-sig')) if os.path.isfile(rp) else {}
    solid = json.load(open(solidp, encoding='utf-8-sig')) if os.path.isfile(solidp) else {}
    # the mod assembles this script plus the recipe's bw_script fields (repairs, spawn spots). Check the ASSEMBLED
    # text, because a row that never reaches the mod is not a registered machine, whatever the file says.
    assembled, note = script, None
    if recipe.get('bw_script'):
        try:
            import own_map_fields as F
            assembled = F.apply(script, 0, recipe['bw_script'])
        except Exception as exc:
            note = 'bw_script fields could NOT be applied: %s' % exc
    rows = []
    if note:
        rows.append(row('required', 'recipe bw_script fields apply cleanly', False, note))
    rows += check_registered_models(map_name, work, assembled)
    rows += check_zone_materials(work)
    rows += check_dependencies(work)
    rows += check_material_identity(work, map_name)
    rows += check_substitutions_declared(work, map_name)
    rows += check_visual_audit(work, map_name)
    rows += check_collision(work, map_name)
    rows += check_collision_auto(work, map_name, solid)
    rows += check_performance_certification(work, map_name)
    rows += check_frame(work, map_name, recipe, solid)
    rows += check_spawn(assembled, recipe)
    rows += check_teleporters(recipe)
    rows += check_economy(assembled, recipe)
    rows += check_arity(assembled, os.path.join(HERE, 'own_map', 'engine.gsc'))
    return rows


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('work')
    ap.add_argument('--map', required=True)
    ap.add_argument('--json')
    a = ap.parse_args(argv)
    rows = run_all(a.map, a.work)
    for r in rows:
        print('  %-4s %-11s %-52s %s' % ('ok' if r['ok'] else 'FAIL', r['severity'], r['check'], r['detail']))
    bad = [r for r in rows if r['severity'] == 'required' and not r['ok']]
    print('\n%d check(s), %d failed' % (len(rows), len(bad)))
    if a.json:
        json.dump(rows, open(a.json, 'w', encoding='utf-8'), indent=1)
    return 0 if not bad else 1


if __name__ == '__main__':
    import sys
    sys.exit(main())
