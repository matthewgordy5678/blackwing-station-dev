r"""bo3_weapon_pack.py (12-04): many ORIGINAL BO3 guns in ONE BO7 zone, with their magazines, and one script that holds and fires any of them.

  py -3.12 tools\bo3_weapon_pack.py list                         the packs and their guns
  py -3.12 tools\bo3_weapon_pack.py build wonder --out E:\zm_bo7_custom_ff
  py -3.12 tools\bo3_weapon_pack.py script --out DIR             only the script (all packs)

A loaded zone costs the same memory with one gun or with thirty, so guns go together. The models come out of the owner's own BO3
(bo3_fetch.py, GrayWolf). The guns have no hands and no own reload move: the model is held in front of the player by the script, the shots are
real BO7 bullets. The numbers (speed, ammo, reload) are close to BO3's, set by hand. Never starts the game, never installs."""
import argparse, glob, json, os, re, shutil, sys
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import custom_ff_core as C
import bo3_gun_to_ff as G

# short name: (BO3 model without wpn_ and _world, shown name, kind, rounds a minute, in the gun, spare, reload in 1/10 s, bullets a shot, spread, damage)
# kind: a = keeps firing, s = one shot a press, r = ray gun (blast), w = lightning jumps on, f = flames, m = hit with it, t = thunder
PACKS = {
    'wonder': {
        'raygun': ('t7_zmb_raygun', 'Ray Gun', 'r', 180, 20, 160, 30, 1, 5, 1500),
        'raygun2': ('t7_zmb_hd_raygun_mk2', 'Ray Gun Mark II', 'r', 220, 21, 162, 30, 1, 5, 1800),
        'raygun3': ('t7_zmb_dlc3_raygun_mk3', 'GKZ-45 Mk3', 'r', 200, 20, 100, 30, 1, 5, 1500),
        'thundergun': ('t7_zmb_thundergun', 'Thunder Gun', 't', 60, 2, 12, 26, 1, 1, 1),
        'dg2': ('t7_zmb_dg2', 'Wunderwaffe DG-2', 'w', 70, 3, 15, 40, 1, 1, 1),
        'shrinkray': ('t7_zmb_hd_shrinkray', '31-79 JGb215', 'r', 60, 5, 25, 35, 1, 1, 2500),
        'mirg': ('t7_zmb_dlc2_mirg', 'KT-4', 'r', 90, 6, 30, 35, 1, 1, 2500),
        'idg': ('t7_zmb_zod_idg', 'Apothicon Servant', 'r', 50, 1, 15, 40, 1, 1, 9000),
        'wavegun': ('t7_zm_hd_wavegun_combined', 'Wave Gun', 'r', 60, 2, 20, 40, 1, 1, 4000),
        'bow_base': ('t7_zmb_bow_base', 'Wrath of the Ancients', 'r', 70, 1, 60, 10, 1, 1, 1500),
        'bow_storm': ('t7_zmb_bow_storm', 'Storm Bow', 'w', 70, 1, 60, 10, 1, 1, 1),
        'bow_demon': ('t7_zmb_bow_demon', 'Void Bow', 'r', 70, 1, 60, 10, 1, 1, 3000),
        'bow_rune': ('t7_zmb_bow_rune', 'Fire Bow', 'r', 70, 1, 60, 10, 1, 1, 3000),
        'bow_wolf': ('t7_zmb_bow_wolf', 'Wolf Bow', 'r', 70, 1, 60, 10, 1, 1, 3000),
        'staff': ('t7_zmb_hd_staff', 'Staff', 'r', 120, 9, 81, 30, 1, 1, 2000),
        'arm': ('t7_hero_annihilator', 'Annihilator', 's', 120, 8, 32, 25, 1, 1, 3000),
        'reaper': ('t7_hero_reaper_minigun', 'Death Machine', 'a', 1100, 300, 300, 30, 1, 40, 250),
        'flamer': ('t7_hero_flamethrower', 'Purifier', 'f', 600, 100, 200, 30, 1, 1, 200),
        'zodsword': ('t7_zmb_zod_sword2_box', 'Apothicon Sword', 'm', 90, 1, 1, 10, 1, 1, 5000),
        'bowie': ('t7_zmb_knife_bowie', 'Bowie Knife', 'm', 90, 1, 1, 10, 1, 1, 1000),
        'crossbow': ('t7_special_crossbow', 'NX ShadowClaw', 's', 200, 6, 60, 25, 1, 1, 1200),
        'mg08': ('t7_zmb_hd_mg08', 'MG-08/15', 'a', 600, 50, 250, 50, 1, 30, 180),
        'mc96': ('t7_zmb_hd_mc96', 'Mauser C96', 's', 400, 10, 60, 20, 1, 5, 110),
        'thompson': ('t7_zmb_hd_thompson', 'M1927', 'a', 720, 20, 200, 25, 1, 25, 110),
        'mp40': ('t7_zmb_hd_mp40', 'MP40', 'a', 540, 32, 192, 22, 1, 22, 120),
        'stg44': ('t7_zmb_hd_stg44', 'STG-44', 'a', 560, 30, 180, 23, 1, 15, 130),
        'revolver38': ('t7_zmb_zod_revolver38', 'Bloodhound', 's', 250, 6, 60, 28, 1, 5, 200),
    },
    'rifles': {
        'kn44': ('t7_arak', 'KN-44', 'a', 600, 30, 240, 24, 1, 14, 130),
        'icr1': ('t7_ar_isr27', 'ICR-1', 'a', 600, 30, 240, 24, 1, 8, 110),
        'hvk30': ('t7_ar_talon', 'HVK-30', 'a', 750, 30, 240, 22, 1, 14, 100),
        'm8a7': ('t7_ar_m8a7', 'M8A7', 'a', 650, 32, 256, 24, 1, 8, 130),
        'manowar': ('t7_ar_mnwr', 'Man-O-War', 'a', 500, 30, 240, 30, 1, 14, 170),
        'sheiva': ('t7_ar_shva', 'Sheiva', 's', 450, 15, 150, 24, 1, 5, 250),
        'xr2': ('t7_xr2', 'XR-2', 'a', 800, 30, 240, 24, 1, 12, 130),
        'garand': ('t7_ar_garand', 'MX Garand', 's', 350, 8, 128, 22, 1, 4, 300),
        'galil': ('t7_loot_ar_galil', 'Galil', 'a', 750, 35, 315, 24, 1, 12, 150),
        'an94': ('t7_loot_ar_an94', 'KVK 99m', 'a', 650, 30, 240, 26, 1, 10, 140),
        'famas': ('t7_loot_ar_famas', 'FFAR', 'a', 900, 25, 225, 24, 1, 16, 115),
        'm14': ('t7_loot_ar_m14', 'M14', 's', 500, 8, 96, 22, 1, 4, 180),
        'm16': ('t7_loot_ar_m16', 'M16', 'a', 750, 30, 240, 22, 1, 10, 130),
        'peacekeeper': ('t7_loot_ar_peacekeeper', 'Peacekeeper MK2', 'a', 750, 30, 240, 22, 1, 10, 130),
        'pulse': ('t7_loot_ar_pulse', 'LV8 Basilisk', 'a', 650, 30, 240, 26, 1, 10, 140),
        'drakon': ('t7_snp_drakon', 'Drakon', 's', 300, 10, 90, 28, 1, 1, 600),
        'svg100': ('t7_sniper_svg100', 'SVG-100', 's', 50, 5, 45, 34, 1, 1, 2500),
        'locus': ('t7_sniper_locus', 'Locus', 's', 60, 6, 48, 32, 1, 1, 2000),
        'xpr50': ('t7_snp_xpr50', 'XPR-50', 's', 250, 8, 72, 30, 1, 1, 900),
        'quickscope': ('t7_loot_sniper_quickscope', 'RSA Interdiction', 's', 80, 6, 48, 28, 1, 1, 1800),
        'mosin': ('t7_loot_snp_mosin', 'Mosin Nagant', 's', 60, 5, 60, 34, 1, 1, 1800),
    },
    'smgs': {
        'kuda': ('t7_smg_cqw', 'Kuda', 'a', 700, 30, 240, 20, 1, 22, 100),
        'vmp': ('t7_smg_vmp', 'VMP', 'a', 900, 35, 315, 24, 1, 26, 95),
        'weevil': ('t7_smg_ap9', 'Weevil', 'a', 780, 50, 350, 28, 1, 26, 90),
        'vesper': ('t7_smg_rzrbk', 'Vesper', 'a', 1050, 40, 320, 24, 1, 30, 80),
        'pharo': ('t7_smg_pharaoh', 'Pharo', 'a', 800, 32, 288, 22, 1, 22, 110),
        'razorback': ('t7_smg_wvl', 'Razorback', 'a', 650, 40, 320, 24, 1, 18, 105),
        'ppsh': ('t7_loot_smg_ppsh', 'PPSh-41', 'a', 1000, 71, 355, 30, 1, 30, 100),
        'sten': ('t7_loot_smg_sten', 'Bootlegger', 'a', 550, 32, 256, 24, 1, 20, 120),
        'ak74u': ('t7_loot_smg_ak74', 'AK-74u', 'a', 700, 30, 240, 24, 1, 20, 125),
        'mp400': ('t7_loot_smg_mp400', 'HG 40', 'a', 550, 32, 224, 24, 1, 20, 120),
        'msmc': ('t7_loot_smg_msmc', 'DIY 11 Renovator', 'a', 750, 30, 240, 24, 1, 20, 110),
        'nailgun': ('t7_loot_smg_nailgun', 'Nail Gun', 'a', 600, 40, 280, 24, 1, 18, 130),
        'quad': ('t7_loot_smg_quad', 'XMC', 'a', 900, 40, 320, 26, 1, 28, 95),
    },
    'heavy': {
        'brm': ('t7_lmg_brm', 'BRM', 'a', 560, 75, 375, 55, 1, 18, 160),
        'dingo': ('t7_lmg_dingo', 'Dingo', 'a', 780, 60, 360, 50, 1, 22, 130),
        'gorgon': ('t7_lmg_slowfire', 'Gorgon', 'a', 400, 50, 250, 55, 1, 12, 260),
        'dredge': ('t7_lmg_ares', '48 Dredge', 'a', 800, 60, 360, 55, 1, 14, 160),
        'rpk': ('t7_loot_lmg_rpk', 'RPK', 'a', 650, 75, 375, 45, 1, 18, 150),
        'infinite': ('t7_loot_lmg_infinite', 'R70 Ajax', 'a', 600, 80, 400, 50, 1, 18, 140),
        'krm262': ('t7_shotty_gator', 'KRM-262', 's', 85, 8, 80, 35, 8, 55, 110),
        'brecci': ('t7_shotgun_tc12', '205 Brecci', 's', 240, 12, 96, 35, 7, 65, 80),
        'haymaker': ('t7_shotty_prec', 'Haymaker 12', 'a', 280, 20, 160, 35, 7, 75, 70),
        'argus': ('t7_shotgun_spartan', 'Argus', 's', 90, 6, 72, 35, 8, 25, 160),
        'olympia': ('t7_loot_shotgun_olympia', 'Olympia', 's', 180, 2, 60, 30, 8, 45, 160),
        'banshii': ('t7_loot_shotgun_energy', 'Banshii', 's', 80, 5, 60, 30, 1, 5, 900),
        'm1911': ('t7_loot_pistol_m1911', 'M1911', 's', 500, 8, 80, 18, 1, 8, 80),
        'mr6': ('t7_mr6', 'MR6', 's', 500, 14, 112, 18, 1, 8, 70),
        'rk5': ('t7_pistol_triton', 'RK5', 's', 600, 15, 135, 18, 1, 10, 75),
        'lcar9': ('t7_pis_spyder', 'L-CAR 9', 'a', 900, 20, 180, 20, 1, 24, 65),
        'rift': ('t7_loot_pistol_energy', 'Rift E9', 's', 400, 12, 96, 20, 1, 6, 130),
        'marshal': ('t7_pistol_shotgun', 'Marshal 16', 's', 250, 2, 60, 24, 8, 70, 110),
        'xm53': ('t7_launch_xm53', 'XM-53', 'r', 40, 1, 20, 35, 1, 1, 2500),
        'blackcell': ('t7_launch_blackcell', 'BlackCell', 'r', 50, 2, 20, 35, 1, 1, 2000),
        'chinalake': ('t7_loot_launch_china_lake', 'China Lake', 'r', 90, 3, 30, 35, 1, 1, 1800),
        'warmachine': ('t7_hero_mgl', 'War Machine', 'r', 180, 6, 36, 40, 1, 1, 1800),
        'spartan_bat': ('t7_loot_bat', 'Cha-Ching Bat', 'm', 90, 1, 1, 10, 1, 1, 1200),
        'katana': ('t7_loot_melee_katana', 'Katana', 'm', 110, 1, 1, 10, 1, 1, 1500),
        'sword': ('t7_loot_sword', "Fury's Song", 'm', 90, 1, 1, 10, 1, 1, 1500),
        'axe': ('t7_loot_axe', 'Skull Splitter', 'm', 80, 1, 1, 10, 1, 1, 1500),
    }}


def model_name(short):
    return 'bw_g_' + short


def tags(path):
    """{bone: place in inches}"""
    import bo3_character_to_ff as CH
    return {b[0]: b[5][:3, 3] / 2.54 for b in CH.read(path)[0]}


def cast_of(d):
    f = sorted(glob.glob(os.path.join(d, '*_LOD0.cast'))) or sorted(glob.glob(os.path.join(d, '*.cast')))
    if not f:
        raise C.BadInput('no .cast in ' + d)
    return f[0]


def magazine(src, zones, base, log):
    """-> (folder of the magazine, where it sits) or None. The first-person model knows the place (tag_clip)"""
    own = {'t7_loot_smg_ppsh': 't7_loot_smg_ppsh'}.get(base, base)
    m = 'wpn_%s_mag_world' % own
    if m not in zones:
        return None
    T = [tags(cast_of(src.model(n))) for n in ('wpn_%s_world' % base, 'wpn_%s_view' % base) if n in zones]
    for k in ('tag_clip', 'tag_mag', 'tag_clip_animate', 'tag_mag_animate', 'tag_fastmag'):
        for x in T:
            if k in x:
                return src.model(m), x[k], k
    for x in T:                                                   # from here on: close, not exact
        if 'tag_magwell_left' in x and 'tag_magwell_right' in x:
            return src.model(m), (x['tag_magwell_left'] + x['tag_magwell_right']) / 2, 'tag_magwell (close)'
        for k in ('tag_mag_release_animate', 'tag_mag_release'):
            if k in x:
                return src.model(m), np.array([x[k][0] + 1.8, 0, x[k][2] - 1.0]), k + ' (close)'
        if x.get('tag_brass', np.zeros(3))[0] > 2.5:              # the magazine is under the place where the shells come out
            return src.model(m), np.array([x['tag_brass'][0] - 0.2, 0, x['tag_brass'][2] - 3.2]), 'tag_brass (close)'
    log('  %s: magazine place not known, left out' % base)
    return None


def build(pack, out, folder=None, cap=512, only=None, src=None, author='Blackwing', log=print):
    import bo3_fetch as F
    guns = {k: v for k, v in PACKS[pack].items() if not only or k in only}
    folder = folder or 'bw_guns_' + pack
    C.check_folder_name(folder)
    work = os.path.join(out, '_work_' + folder)
    shutil.rmtree(work, ignore_errors=True)
    tex = os.path.join(work, 'textures')
    os.makedirs(tex)
    own_src = src is None
    src = src or F.Source()
    rows, refs, infos, notes, facts = {}, {}, [], [], {}
    try:
        zones = src.zones(contains='wpn_')
        for short, g in guns.items():
            name = 'wpn_%s_world' % g[0]
            if name not in zones:
                notes.append('%s: BO3 has no %s' % (short, name))
                log('  MISSING ' + notes[-1])
                continue
            d = src.model(name)
            parts, t = [(d, np.zeros(3))], tags(cast_of(d))
            mag = magazine(src, zones, g[0], log)
            if mag:
                parts.append((mag[0], mag[1]))
            surfs, v, f_, lo, hi = [], 0, 0, np.full(3, 1e9), np.full(3, -1e9)
            for pd, at in parts:
                r, side = C.read_cast(cast_of(pd)), G.Side(pd)
                for m in r['meshes']:
                    own = C.material_name(folder, m['m'])
                    if own not in rows:
                        b = G.best_material(side, m['m'], own, tex, cap)
                        rows[own] = None if b is None else b[0]
                        if b is not None:
                            refs[own] = b[1]
                        notes.append('%s: see-through, left out' % m['m'] if b is None else b[2]) if b is None or b[2] else None
                    if rows[own] is None:
                        continue
                    pos, nrm = (m['vp'] / 2.54 + at).astype(np.float32), m['vn'].astype(np.float32)
                    faces, _n = C.orient_faces(pos, nrm, m['f'])
                    lo, hi = np.minimum(lo, pos.min(0)), np.maximum(hi, pos.max(0))
                    for old, f in C.split_surface(len(pos), faces):
                        surfs.append((pos[old], nrm[old], m['u0'][old].astype(np.float32), f, own))
                        v, f_ = v + len(old), f_ + len(f)
            if not surfs:
                notes.append(short + ': nothing solid')
                continue
            cast = os.path.join(work, model_name(short) + '.cast')
            C.write_cast(cast, model_name(short), surfs, {k: refs[k] for k in {s[4] for s in surfs}})
            infos.append({'name': model_name(short), 'source': name, 'cast': cast, 'radius': float(np.linalg.norm(np.maximum(abs(lo), abs(hi)))),
                          'placement': None, 'surfaces': len(surfs), 'verts': v, 'tris': f_, 'turned': 0})
            fl = t.get('tag_flash', np.array([hi[0], 0, hi[2]]))
            facts[short] = {'model': model_name(short), 'bo3': name, 'shown': g[1], 'magazine': mag[2] if mag else None, 'muzzle': [round(float(x), 1) for x in fl],
                            'sight': round(float(t.get('tag_sights_on', t.get('tag_sights_up', np.array([0, 0, hi[2]])))[2]), 1),
                            'size': [round(float(x), 1) for x in hi - lo], 'back': round(float(lo[0]), 1), 'tris': f_}
            log('  %-12s %-22s %6d tris, %d surfaces, magazine %s' % (short, g[1], f_, len(surfs), facts[short]['magazine']))
    finally:
        if own_src:
            src.close()
    if not infos:
        raise C.BadInput('no gun of this pack was found')
    used = sorted({s for s in rows if rows[s]})
    side = os.path.join(work, 'materials.json')
    with open(side, 'w', encoding='utf-8') as f:
        json.dump({'materials': [rows[k] for k in used]}, f, indent=1)
    log('%d guns, %d materials -> the linker' % (len(infos), len(used)))
    zone = 'kmod_' + folder
    lk = C.linker_exe()
    ff, _p = C.linker_build(lk, C.linker_profile(lk), zone, side, infos, os.path.join(work, 'build'), log)
    mod, _g = C.write_mod(out, folder, ff, zone, infos, {'gsc': 'none', 'name': 'Real BO3 guns: ' + pack, 'author': author,
                                                         'source_label': "the owner's BO3 install (GrayWolf)"}, [n for n in notes if n], log=log)
    with open(os.path.join(mod, 'guns.json'), 'w', encoding='utf-8') as f:
        json.dump(facts, f, indent=1)
    shutil.copyfile(os.path.join(work, 'build', 'linker.log'), os.path.join(out, folder + '.linker.log'))
    shutil.rmtree(os.path.join(work, 'build'), ignore_errors=True)
    return mod


def facts_of(out):
    r = {}
    for p in sorted(glob.glob(os.path.join(out, 'bw_guns_*', 'guns.json'))):
        with open(p, encoding='utf-8') as f:
            r.update(json.load(f))
    return r


def script(out, where=None):
    """the script for every gun that is built in out -> (path, guns)"""
    facts, rows = facts_of(out), []
    for pack in PACKS.values():
        for k, g in pack.items():
            if k in facts:
                x = facts[k]
                rows.append('    bw_rg_add("%s", "%s", "%s", "%d %d %d %d %d %d %d %d %d %d");' % (
                    k, g[1], g[2], g[3], g[4], g[5], g[6], g[7], g[8], g[9], round(x['muzzle'][0]), round(x['sight'] * 10), round(-x['back'])))
    with open(os.path.join(HERE, 'bo3_guns_template.gsc'), encoding='utf-8') as f:
        t = f.read()
    assert '//GUNS' in t
    p = os.path.join(where or out, 'zm_blackwing_bo3guns.gsc')
    with open(p, 'w', encoding='utf-8', newline='\n') as f:
        f.write(t.replace('//GUNS', '\n'.join(rows)))
    return p, len(rows)


def main(a=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('what', choices=('list', 'build', 'script'))
    ap.add_argument('pack', nargs='?', choices=list(PACKS) + ['all'])
    ap.add_argument('--out', default=r'E:\zm_bo7_custom_ff')
    ap.add_argument('--only', help='gun,gun')
    ap.add_argument('--cap', type=int, default=512, help='largest picture side')
    o = ap.parse_args(a)
    if o.what == 'list':
        for p, g in PACKS.items():
            print('%s (%d): %s' % (p, len(g), ', '.join('%s = %s' % (k, v[1]) for k, v in g.items())))
        return 0
    if o.what == 'build':
        if not o.pack:
            ap.error('which pack?')
        for p in (PACKS if o.pack == 'all' else [o.pack]):
            print(build(p, o.out, cap=o.cap, only=o.only and o.only.split(',')))
    print(*script(o.out))
    return 0


if __name__ == '__main__':
    sys.exit(main())
