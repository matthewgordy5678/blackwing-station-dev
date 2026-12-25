"""bw_extinction.py: relics, teeth / Armory and the four classes for the Extinction mode of mp_alien_town. Files only; no game script reads them yet, nothing here is proof from a live match.

    py -3.12 tools\\bw_extinction.py            dry run: a PASS/FAIL table (also the 738 class selections)

load(source_game, source_map, mode)   the three files, only for the line of data/host_map_registry.json that names them; every other mode gets Refused
rules(cfg, relics, class_id, level)   the numbers of a match; finish(), buy()   change the save and nothing else"""
from __future__ import annotations
import json, re, sys
from pathlib import Path
P = Path(__file__).resolve().parents[1]; REG = P / 'data/host_map_registry.json'
sys.path.insert(0, str(P / 'tools'))
import bw_host_registry as R
KEY = ('iw6', 'mp_alien_town', 'extinction_preservation'); KINDS = ('relics', 'profile', 'loadouts')
RELICS = {'two_is_company', 'take_more_damage', 'smaller_wallet', 'pistols_only', 'mortal', 'no_class', 'no_strike_packages', 'earned_your_keep'}
UPS = {'double_class', 'hypno_knife', 'stronger_sentry', 'faster_revive', 'cryptid_slayer', 'longer_booster'}
CLASSES = {'weapon_specialist', 'tank', 'engineer', 'medic'}
SLOTS = {'starting_pistol': None, 'ammo_type': {'standard', 'stun', 'incendiary', 'explosive', 'armor_piercing'}, 'team_support': {'armor', 'boosters', 'feral_instincts'}, 'strike_package': {'ims', 'sentry_gun', 'vulture'}, 'equalizer': {'death_machine', 'mk32'}}
class Refused(ValueError): pass
def _read(p): return json.loads(Path(p).read_text(encoding='utf-8'))
def load(source_game, source_map, mode, reg=REG, root=P):
    e = next((e for e in R.read(reg)['entries'] if R.key_of(e) == (source_game, source_map, mode)), None)
    if (source_game, source_map, mode) != KEY or not e or set(e.get('extinction_configs') or {}) != set(KINDS): raise Refused('no Extinction files for %s / %s / %s' % (source_game, source_map, mode))
    out = {k: _read(Path(root) / e['extinction_configs'][k]) for k in KINDS}
    for k, d in out.items():
        if (d.get('source_game'), d.get('source_map'), d.get('mode')) != KEY: raise Refused('%s belongs to another map or mode' % k)
    return out
def rules(cfg, relics=(), class_id=None, level=1):
    """numbers multiply, max_* takes the smallest, yes/no joins; no_class takes the class away"""
    rows = {r['relic_id']: r for r in cfg['relics']['relics']}
    if len(set(relics)) != len(relics) or len(relics) > cfg['relics']['stacking']['max_active'] or not set(relics) <= set(rows): raise ValueError('unknown relic, one relic twice, or too many')
    out, teeth, score = {}, 0, 1.0
    def put(flags):
        for k, v in flags.items(): out[k] = v if k not in out else (out[k] or v) if isinstance(v, bool) else min(out[k], v) if k.startswith('max_weapons') else out[k] * v if k.endswith('_mult') else out[k] + v
    for i in relics: put(rows[i]['modifier_flags']); teeth += rows[i]['teeth_bonus_pct']; score *= rows[i]['score_mult']
    if class_id is not None and not out.get('class_disabled'):
        c = next((c for c in cfg['loadouts']['classes'] if c['class_id'] == class_id), None); l = next((l for l in (c or {}).get('levels', []) if l['level'] == level), None)
        if not l: raise ValueError('no such class or level')
        put(l['passive_flags'])
    for u in cfg['profile']['armory']:
        if u['upgrade_id'] in cfg['profile']['save']['unlocked_upgrades']: put(u['stat_override'])
    return {'flags': out, 'teeth_bonus_pct': teeth, 'score_mult': round(score, 4)}
def buy(profile, upgrade_id):
    u, s = next((u for u in profile['armory'] if u['upgrade_id'] == upgrade_id), None), profile['save']
    if not u: raise ValueError('no such upgrade')
    if upgrade_id in s['unlocked_upgrades']: raise ValueError('already yours')
    if not set(u['requires']) <= set(s['unlocked_upgrades']): raise ValueError('needs ' + ', '.join(u['requires']))
    if s['teeth_balance'] < u['cost_teeth']: raise ValueError('not enough teeth')
    s['teeth_balance'] -= u['cost_teeth']; s['unlocked_upgrades'].append(upgrade_id); return s
def finish(cfg, relics=()):
    t = cfg['profile']['teeth_per_match']['completed']; got = t + t * rules(cfg, relics)['teeth_bonus_pct'] // 100; s = cfg['profile']['save']; s['teeth_balance'] += got; s['matches_completed'] += 1; return got
num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
def errors(cfg):
    """what is wrong in the three files"""
    x = []; no = lambda ok, t: ok or x.append(t); r, p, l = (cfg[k] for k in KINDS)
    ids = [q.get('relic_id') for q in r['relics']]; no(len(ids) == len(set(ids)) and RELICS <= set(ids), 'relics: one is missing or twice')
    for q in r['relics']:
        i = q.get('icon_dds') or {}; no(all(isinstance(q.get(k), str) and q[k] for k in ('display_name', 'description')) and isinstance(q.get('modifier_flags'), dict) and q['modifier_flags'] and num(q.get('teeth_bonus_pct')) and q['teeth_bonus_pct'] >= 0 and num(q.get('score_mult')) and q['score_mult'] >= 1, 'relic %s: a field is wrong' % q.get('relic_id'))
        no(str(i.get('path', '')).endswith('.dds') and re.match('BC[37]', i.get('format', '')) and i.get('alpha') is True and isinstance(i.get('present'), bool), 'relic %s: icon' % q.get('relic_id'))
    a = {u.get('upgrade_id'): u for u in p['armory']}; no(len(a) == len(p['armory']) and UPS <= set(a), 'armory: one is missing or twice')
    for k, u in a.items(): no(type(u.get('cost_teeth')) is int and u['cost_teeth'] > 0 and type(u.get('tier')) is int and u['tier'] > 0 and isinstance(u.get('stat_override'), dict) and u['stat_override'] and all(n in a and a[n]['tier'] <= u['tier'] for n in u['requires']), 'upgrade %s: a field is wrong' % k)
    have = set()
    while True:
        new = {k for k, u in a.items() if k not in have and set(u['requires']) <= have}
        if not new: break
        have |= new
    no(have == set(a), 'armory: something can never be bought')
    s = p['save']; no(set(s) == {'teeth_balance', 'unlocked_upgrades', 'matches_completed'} and all(type(s[k]) is int and s[k] >= 0 for k in ('teeth_balance', 'matches_completed')) and set(s['unlocked_upgrades']) <= set(a), 'save: wrong')
    no({c['class_id'] for c in l['classes']} == CLASSES and all([v['level'] for v in c['levels']] == [1, 2, 3, 4] and all(v['passive_flags'] for v in c['levels']) for c in l['classes']), 'classes: four with levels 1 to 4')
    for k, want in SLOTS.items():
        got = [o['id'] for o in l['slots'].get(k, [])]; no(got and len(got) == len(set(got)) and (want is None or set(got) == want), 'slot %s' % k)
        for o in l['slots'].get(k, []):
            no(isinstance(o.get('stub'), bool), '%s: no stub flag' % o['id'])
            if 'weapon_manifest_entry' in o: m = o['weapon_manifest_entry']; no((m is None) == o['stub'] and (m is None or (P / m).is_file()), '%s: weapon_manifest entry' % o['id'])
    for q in l['presets']: no(q['class_id'] in CLASSES and all(q[k] in [o['id'] for o in l['slots'][k]] for k in SLOTS), 'preset %s' % q['preset_id'])
    no({q['class_id'] for q in l['presets']} == CLASSES, 'every class has a preset'); return x
def bleed(reg=REG):
    """lines of the list that carry Extinction files and may not, plus every other mode that is let in"""
    x = []
    for e in R.read(reg)['entries']:
        k = R.key_of(e)
        if k != KEY and ('extinction_configs' in e or 'data/extinction' in json.dumps(e)): x.append('%s carries Extinction files' % (k,))
        try: load(*k, reg=reg)
        except Refused: k == KEY and x.append('the slot itself is refused')
        else: k != KEY and x.append('%s gets the files' % (k,))
    return x
def main():
    import subprocess
    rows = []; row = lambda n, ok, t: rows.append((n, 'PASS' if ok else 'FAIL', t)); cfg = None
    try: cfg = load(*KEY); e = errors(cfg); row('3 files parse, all required fields', not e, '; '.join(e) or '8 relics, 6 upgrades, 4 classes x 4 levels, 5 slots')
    except (OSError, ValueError, KeyError, TypeError) as z: row('3 files parse, all required fields', False, repr(z)[:120])
    e = R.validate_registry(REG); row('host_map_registry.json', not e, '; '.join(e) or '%d lines, every one its own place' % len(R.read(REG)['entries']))
    b = bleed(); others = len(R.read(REG)['entries']) - 1; row('only extinction_preservation of mp_alien_town', not b, '; '.join(b) or 'the other %d lines are refused' % others)
    q = subprocess.run([sys.executable, '-B', str(P / 'staged/quad_grievous_1224/selection738.py')], capture_output=True, text=True); m = re.search(r"'classes': (\d+), 'different': (\d+)", q.stdout); row('class selections', q.returncode == 0 and bool(m) and m.groups() == ('738', '738'), '%s/738' % (m[1] if m else '?'))
    if cfg:
        o = [o for s in cfg['loadouts']['slots'].values() for o in s if 'weapon_manifest_entry' in o]; print('weapon references: %d, in a weapon_manifest.json: %d, stubs: %d (model exported: %d)\n' % (len(o), sum(not z['stub'] for z in o), sum(z['stub'] for z in o), sum(bool(z['source_model']) for z in o)))
    for n, s, t in rows: print('%-46s %s  %s' % (n, s, t))
    return int(any(s == 'FAIL' for _, s, _ in rows))
if __name__ == '__main__': sys.exit(main())
