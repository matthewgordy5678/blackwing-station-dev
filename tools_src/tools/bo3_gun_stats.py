r"""bo3_gun_stats.py (12-04): the REAL numbers and names of the BO3 guns (clip, reserve, damage, Pack-a-Punch name / clip / reserve), read out of
the owner's own BO3 by GrayWolf, for tools/bo3_weapon_pack.py.

  py -3.12 tools\bo3_gun_stats.py            -> data\bo3_gun_stats.json (and a table on the screen)

Needs the GrayWolf exports (kinds weaponstats and localize; only the command line has them):
  GrayWolf.exe disk-export zone\zm_theater.ff ... --install "<BO3>" --game bo3 --out E:\zm_bo7_propmatch\gw\bo3_wpn_stats_theater --type weaponstats
Every field has a source: "bo3" = out of BO3's weapon file, "owner picture", "bo3 text" = the name is in BO3's texts but no exported weapon uses it,
"unverified" = not found there, set by hand. Never starts a game, never installs."""
import collections, csv, glob, json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(os.path.dirname(HERE), 'data', 'bo3_gun_stats.json')
GW = r'E:\zm_bo7_propmatch\gw'
# our short name -> BO3's weapon (without _zm / _upgraded_zm). A pair = (normal, upgraded) when the names are not built that way
WEAPON = {
    'raygun': 'ray_gun', 'raygun2': 'raygun_mark2', 'raygun3': 'raygun_mark3', 'thundergun': 'thundergun', 'dg2': 'tesla_gun', 'shrinkray': 'shrink_ray',
    'mirg': 'hero_mirg2000', 'idg': ('idgun_0_zm', 'idgun_upgraded_0_zm'), 'wavegun': 'microwavegun', 'bow_base': 'elemental_bow', 'bow_storm': 'elemental_bow_storm',
    'bow_demon': 'elemental_bow_demongate', 'bow_rune': 'elemental_bow_rune_prison', 'bow_wolf': 'elemental_bow_wolf_howl', 'staff': 'staff_fire',
    'arm': 'hero_annihilator', 'reaper': 'minigun', 'flamer': 'hero_flamethrower', 'zodsword': 'glaive_apothicon_0', 'bowie': 'bowie_knife',
    'crossbow': 'special_crossbow_dw', 'mg08': 'lmg_mg08', 'mc96': 'pistol_c96', 'thompson': 'smg_thompson', 'mp40': 'smg_mp40_1940', 'stg44': 'ar_stg44',
    'revolver38': 'pistol_revolver38',
    'kn44': 'ar_standard', 'icr1': 'ar_accurate', 'hvk30': 'ar_cqb', 'm8a7': 'ar_longburst', 'manowar': 'ar_damage', 'sheiva': 'ar_marksman',
    'xr2': 'ar_fastburst', 'garand': 'ar_garand', 'galil': 'ar_galil', 'an94': 'ar_an94', 'famas': 'ar_famas', 'm14': 'ar_m14', 'm16': 'ar_m16',
    'peacekeeper': 'ar_peacekeeper', 'pulse': 'ar_pulse', 'drakon': 'sniper_fastsemi', 'svg100': 'sniper_powerbolt', 'locus': 'sniper_fastbolt',
    'xpr50': 'sniper_xpr50', 'quickscope': 'sniper_quickscope', 'mosin': 'sniper_mosin',
    'kuda': 'smg_standard', 'vmp': 'smg_versatile', 'weevil': 'smg_capacity', 'vesper': 'smg_fastfire', 'pharo': 'smg_burst', 'razorback': 'smg_longrange',
    'ppsh': 'smg_ppsh', 'sten': 'smg_sten', 'ak74u': 'smg_ak74u', 'mp400': 'smg_mp40', 'msmc': 'smg_msmc', 'nailgun': 'smg_nailgun', 'quad': 'smg_rechamber',
    'brm': 'lmg_light', 'dingo': 'lmg_cqb', 'gorgon': 'lmg_slowfire', 'dredge': 'lmg_heavy', 'rpk': 'lmg_rpk', 'infinite': 'lmg_infinite',
    'krm262': 'shotgun_pump', 'brecci': 'shotgun_semiauto', 'haymaker': 'shotgun_fullauto', 'argus': 'shotgun_precision', 'olympia': 'shotgun_olympia',
    'banshii': 'shotgun_energy', 'm1911': 'pistol_m1911', 'mr6': 'pistol_standard', 'rk5': 'pistol_burst', 'lcar9': 'pistol_fullauto', 'rift': 'pistol_energy',
    'marshal': 'pistol_shotgun_dw', 'xm53': 'launcher_standard', 'blackcell': 'launcher_lockonly', 'chinalake': 'launcher_ex41', 'warmachine': 'hero_pineapplegun',
    'spartan_bat': 'melee_bat', 'katana': 'melee_katana', 'sword': 'melee_sword', 'axe': 'melee_fireaxe'}
# what the owner's own pictures show (it wins over the file)
OWNER = {'thundergun': {'name': 'Thundergun', 'clip': 2, 'reserve': 14, 'pap_name': 'Zeus Cannon'}}
# upgraded names that are in BO3's texts, but no exported Zombies weapon uses them
TEXT = {'an94': None, 'm14': 'Mnesia', 'ak74u': 'AK74fu2', 'rpk': 'R115 Resonator', 'olympia': 'Hades', 'm1911': 'Mustang & Sally', 'chinalake': 'China Beach',
        'xr2': 'The Not-Named', 'katana': 'Path of Sorrows', 'axe': "Slash N' Burn", 'sword': "Fury's Song"}
NO_PAP = {'bow_base', 'bow_storm', 'bow_demon', 'bow_rune', 'bow_wolf', 'arm', 'reaper', 'flamer', 'zodsword', 'bowie', 'warmachine'}   # BO3 has no upgrade for them


def load(gw=GW):
    """-> (weapon -> its rows, weapon -> shown name)"""
    text, rows, name = {}, collections.defaultdict(list), {}
    for p in glob.glob(os.path.join(gw, 'bo3_wpn_names', 'bo3', 'localize', '*.csv')):
        with open(p, encoding='utf-8-sig', newline='') as f:
            text.update((r['key'], ' '.join(r['text'].split())) for r in csv.DictReader(f))
    for d in sorted(glob.glob(os.path.join(gw, 'bo3_wpn_stats*', 'bo3', 'weaponstats'))):
        with open(os.path.join(d, 'weapon_stats.csv'), encoding='utf-8-sig', newline='') as f:
            for r in csv.DictReader(f):
                rows[r['weapon']].append(r)
        for p in glob.glob(os.path.join(d, 'facts', '*.json')):
            with open(p, encoding='utf-8') as f:
                for w in json.load(f)['weapons']:
                    t = text.get(w['fields'].get('displayName') or '')
                    if t:
                        name.setdefault(w['name'], plain(t))
    return rows, name


def num(x):
    return float(x or 0)


def plain(t):
    """the script and the dvar take plain letters only"""
    return ' '.join(''.join({'’': "'", '‘': "'", 'ʼ': "'", '�': "'", '': "'"}.get(c, c) for c in t).encode('ascii', 'ignore').decode().replace('"', '').replace('|', ' ').split())


def numbers(rows):
    """the row most maps agree on -> {clip, reserve, damage, rpm, reload_ms, zones, others}"""
    def one(r):
        c, m = int(num(r['clip_size'])), int(num(r['max_ammo']))
        return (c, c * m if r['ammo_count_clip_relative'] == '1' else m, max(int(num(r['damage_1'])), int(num(r['explosion_inner_damage']))),
                round(num(r['rpm'])), int(num(r['reload_ms'])))
    n = collections.Counter(one(r) for r in rows)
    best = n.most_common(1)[0][0]
    return dict(zip(('clip', 'reserve', 'damage', 'rpm', 'reload_ms'), best), zones=sorted({z for r in rows for z in r['zones'].split(';')})[:6],
                other_maps=[list(k[:2]) for k in n if k[:2] != best[:2]])


def shot(rows, g, k):
    """what one shot does in BO3 -> {damage, pellets, rpm, reload, head}; only what the file really says, the rest stays as in PACKS"""
    z = collections.Counter((int(num(r['damage_1'])), max(1, int(num(r['shot_count']))), round(num(r['rpm'])), int(num(r['reload_ms'])), num(r['hit_head']),
                             int(num(r['burst_count'])), r['segmented_reload']) for r in rows).most_common(1)[0][0]
    dmg, n, rpm, rel, head, burst, seg = z
    e = {}
    if g[2] in 'as' and dmg >= 60:
        e['damage'], e['pellets'] = (dmg, n) if n > 1 or g[7] == 1 else (round(dmg / g[7]), g[7])
    if g[2] in 'as' and 1 < head <= 12:
        e['head'] = head
    if g[2] == 'a' and 300 <= rpm <= 1200 and burst < 2:                # a pump or a bolt needs longer than the file's shot time: by hand
        e['rpm'] = rpm
    if rel >= 1000 and seg not in ('1', 'true', 'True') and g[2] != 'm':
        e['reload_ms'] = rel
    return e


def facts(packs, gw=GW):
    rows, name = load(gw)
    out = {}
    for k, g in ((k, g) for p in packs.values() for k, g in p.items()):
        w = WEAPON[k]
        a, b = w if isinstance(w, tuple) else (w + '_zm', w + '_upgraded_zm')
        a = next((x for x in (a, w if isinstance(w, str) else a, (w if isinstance(w, str) else a) + '_mp') if x in rows), None)
        b = b if b in rows else None
        e = {'bo3_weapon': a, 'bo3_upgraded': b, 'name': g[1], 'clip': g[4], 'reserve': g[5], 'source': {'name': 'unverified', 'clip': 'unverified', 'reserve': 'unverified'}}
        s = e['source']
        base = numbers(rows[a]) if a else None
        if a and name.get(a):
            e['name'], s['name'] = name[a], 'bo3'
        ammo = g[2] != 'm'
        if base and ammo and base['clip'] > 0 and (base['reserve'] > 0 or k in NO_PAP) and base['clip'] < 1000:
            e.update(clip=base['clip'], reserve=base['reserve'])
            s['clip'] = s['reserve'] = 'bo3' if a.endswith('_zm') or not a.endswith('_mp') else 'bo3 multiplayer'
            if not base['reserve'] and k in ('arm', 'flamer', 'warmachine'):
                e['reserve'], s['reserve'] = g[5], 'by hand (BO3 refills it with its power meter)'
        if k in OWNER:
            file_says = [e['clip'], e['reserve']]
            for f, v in OWNER[k].items():
                e[f] = v
                s[f] = 'owner picture'
            e['bo3_file_says'] = file_says
        up = numbers(rows[b]) if b else None
        if up and ammo:
            e.update(pap_clip=up['clip'], pap_reserve=up['reserve'])
            s['pap_clip'] = s['pap_reserve'] = 'bo3'
        else:                                                   # a fair guess: half as much again
            e.update(pap_clip=max(e['clip'] + 1, round(e['clip'] * 1.5)) if ammo else 1, pap_reserve=round(e['reserve'] * 1.5) if ammo else 1)
            s['pap_clip'] = s['pap_reserve'] = 'unverified'
        if 'pap_name' not in e:
            if b and name.get(b):
                e['pap_name'], s['pap_name'] = name[b], 'bo3'
            elif TEXT.get(k):
                e['pap_name'], s['pap_name'] = TEXT[k], 'bo3 text'
            else:
                e['pap_name'], s['pap_name'] = e['name'] + ' +', 'unverified'
        e.update(shot(rows[a], g, k) if base else {})
        e['pap_in_bo3'] = bool(b) and k not in NO_PAP
        e['can_pap'] = ammo and k not in NO_PAP
        if not e['can_pap']:                                    # BO3 does not upgrade it, so neither do we
            e.update(pap_name=e['name'], pap_clip=e['clip'], pap_reserve=e['reserve'])
            s['pap_name'] = s['pap_clip'] = s['pap_reserve'] = 'no upgrade in BO3'
        ratio = up['damage'] / base['damage'] if up and base and base['damage'] > 0 else 0
        e['pap_damage_x10'] = int(round(min(40, max(15, ratio * 10)))) if ratio else 20
        s['pap_damage'] = 'bo3 (upgraded / normal, kept between 1.5 and 4)' if ratio else 'unverified (x2)'
        if base and base['other_maps']:
            e['other_maps'] = base['other_maps']
        if not e['can_pap']:
            e['pap_damage_x10'], s['pap_damage'] = 10, 'no upgrade in BO3'
        out[k] = e
    return out


def read(path=DATA):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)['guns']
    except OSError:
        return {}


def main():
    sys.path.insert(0, HERE)
    import bo3_weapon_pack as W
    g = facts(W.PACKS)
    with open(DATA, 'w', encoding='utf-8', newline='\n') as f:
        json.dump({'made_by': 'tools/bo3_gun_stats.py', 'sources': "GrayWolf weaponstats + localize of the owner's BO3 install", 'guns': g}, f, indent=1, ensure_ascii=False)
    for k, e in g.items():
        print('%-12s %-24s %-22s %3d/%-4d -> %-28s %3d/%-4d x%.1f  %s' % (k, e['bo3_weapon'], e['name'], e['clip'], e['reserve'], e['pap_name'], e['pap_clip'], e['pap_reserve'],
              e['pap_damage_x10'] / 10, ','.join(a for a, b in e['source'].items() if b.startswith('unver'))))
    print(DATA, len(g))


if __name__ == '__main__':
    main()
