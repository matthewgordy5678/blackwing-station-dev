r"""bo3_weapon_pack.py (12-04): many ORIGINAL BO3 guns in ONE BO7 zone, with their magazines, and one script that holds and fires any of them.

  py -3.12 tools\bo3_weapon_pack.py list                         the packs and their guns
  py -3.12 tools\bo3_weapon_pack.py build wonder --out E:\zm_bo7_custom_ff
  py -3.12 tools\bo3_weapon_pack.py script --out DIR             only the script (all packs)

A loaded zone costs the same memory with one gun or with thirty, so guns go together. The models come out of the owner's own BO3
(bo3_fetch.py, GrayWolf). Each gun is held by BO3's own hands in BO3's own pose (bo3_view_pose.py: still models the script puts in front of the
eye: hold, aim, for the wonder weapons also shot and reload), the shots are real BO7 bullets. The speed and reload are close to BO3's, set by hand; names, ammo and Pack-a-Punch
are BO3's own (bo3_gun_stats.py). The upgraded look: bo3_gun_pap.py. Never starts the game, never installs."""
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
        'arm': ('t7_hero_annihilator', 'Annihilator', 'r', 120, 8, 32, 25, 1, 1, 3000),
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


# the first-person move of each gun in BO3 (vm_<this>_idle, _fire, _ads_up ...), looked at one by one 12-04. Not in here: no hands (world model as before)
MOVE = {'raygun': 'raygun_t7', 'raygun2': 'zom_raygun_mk2', 'raygun3': 'zom_raygun_mk3_dw_rh', 'thundergun': 'thunder_gun', 'dg2': 'dg2', 'shrinkray':
        'zom_shrinkray', 'mirg': 'mirg', 'idg': 'zod_id_gun', 'wavegun': 'zom_wavegun_dw_right', 'bow_base': 'zom_bow', 'bow_storm': 'zom_bow', 'bow_demon':
        'zom_bow', 'bow_rune': 'zom_bow', 'bow_wolf': 'zom_bow', 'staff': 'zom_staff', 'arm': 'annihilator', 'reaper': 'reaper_cannon', 'flamer':
        'flamethrower', 'zodsword': 'sword_zod', 'bowie': 'knife_bowie', 'crossbow': 'mini_crossbow', 'mg08': 'mg08', 'mc96': 'mauser', 'thompson':
        'thompson', 'mp40': 'mp40', 'stg44': 'zom_stg44', 'revolver38': '38_special', 'kn44': 'arak', 'icr1': 'irs27', 'hvk30': 'talon', 'm8a7': 'm8a4',
        'manowar': 'mow', 'sheiva': 'shieva', 'xr2': 'xr2', 'garand': 'garand', 'galil': 'galil_t7', 'an94': 'an94_t7', 'famas': 'famas', 'm14': 'm14', 'm16':
        'm16_t7', 'peacekeeper': 'peacekeeper', 'pulse': 'pulse_rifle', 'drakon': 'drakon', 'svg100': 'svg100', 'locus': 'locus', 'xpr50': 'xpr50',
        'quickscope': 'sniper_quickscope', 'mosin': 'mosin', 'kuda': 'cqw', 'vmp': 'vmp', 'weevil': 'ap9', 'vesper': 'razorback', 'pharo': 'pharaoh',
        'razorback': 'weevil', 'ppsh': 'ppsh_zm', 'sten': 'sten', 'ak74u': 'ak74_t7', 'mp400': 'mp400', 'msmc': 'msmc_t7', 'nailgun': 'nailgun', 'quad':
        'smg_rechamber', 'brm': 'brm', 'dingo': 'dingo', 'gorgon': 'chaser', 'dredge': 'ares', 'rpk': 'rpk', 'infinite': 'lmg_infinite', 'krm262': 'gator',
        'brecci': 'tc12', 'haymaker': 'argus', 'argus': 'spartan', 'olympia': 'olympia_t7', 'banshii': 'shotgun_energy', 'm1911': 'm1911', 'mr6': 'mr6',
        'rk5': 'triton', 'lcar9': 'spyder', 'rift': 'pistol_energy', 'marshal': 'pistol_shotty', 'xm53': 'xm53', 'blackcell': 'blackcell', 'chinalake':
        'china_lake', 'warmachine': 'mgl', 'spartan_bat': 'bat', 'katana': 'katana', 'sword': 'sword_loot', 'axe': 'fireaxe'}
SHOT = ('raygun', 'raygun2', 'raygun3', 'thundergun', 'dg2', 'shrinkray', 'mirg', 'idg')       # these also get pictures of their shot and reload
WIDE = 1.16                                                                    # BO3 draws hands with its 65 (4:3) view, a BO7 player with 90: a little wider, so it looks as big as in BO3
NEAR = 2.5                                                                     # inches: what is nearer to the eye is never seen in BO3 either


KEEP = (.35, 1), (.25, .5)                                                      # 12-04 live: 9 million points in the gun packs and BO7 crashed at the start. (hands, gun) while still, (hands, gun) in the shot and the reload


def view_name(short, pose=''):
    return 'bw_v_' + short + pose


def poses(short, src):
    """-> [(pose, move, frame)]: '' = the hold, _a = aiming, _f1.. = the shot, _r1.. = the reload"""
    import bo3_fetch as F
    import bo3_view_pose as V
    m, out = MOVE.get(short), []

    def move(n):
        try:
            return V.curves(src.move('vm_%s_%s' % (m, n)))
        except F.NotFound:
            return None
    if not m:
        return out
    i = move('idle')
    if i is None:
        return out
    out.append(('', i, 0))
    a = move('ads_up') if short in SHOT else None                              # the others: aim_of()
    if a and short not in ('bow_base', 'bow_storm', 'bow_demon', 'bow_rune', 'bow_wolf'):
        out.append(('_a', a, a[1]))
    if short in SHOT:
        f, r = move('fire'), move('reload') or move('reload_empty')
        if f:
            out += [('_f%d' % (k + 1), f, x) for k, x in enumerate((1, 3, 6))]
        if r and r[1] > 12:
            out += [('_r%d' % (k + 1), r, r[1] * (k + 1) / 13) for k in range(12)]
    return out


def aim_of(short, base, src):
    """how far the gun in the hands has to go so that its sight stands in the middle of the screen: [left, up] in inches. First BO3's own aiming move (12-23: its last picture is
    the place itself, measured for 69 guns); a gun without one, or one that is turned while aiming: the highest point over its middle line is taken for the sight"""
    import bo3_fetch as F
    import bo3_view_pose as V
    for n in ('ads_base_up', 'ads_up'):
        try:
            c = V.curves(src.move('vm_%s_%s' % (MOVE[short], n)))[0].get('tag_torso') or {}
        except (KeyError, ValueError, F.NotFound, C.BadInput):
            continue
        if all(k in c and abs(c[k][1][0] - c[k][1][-1]) < .05 for k in ('tx', 'ty', 'tz')):            # it stays at the hip (bows, Reaper cannon)
            return [0, 0]
        if 'ty' in c and 'tz' in c and ('rq' not in c or abs(c['rq'][1][-1][3]) > .999) and abs(c['ty'][1][-1]) / 2.54 > .5:
            return [round(float(c[k][1][-1]) / 2.54 * WIDE, 1) for k in ('ty', 'tz')]
    try:
        mv = V.curves(src.move('vm_%s_idle' % MOVE[short]))
        hs, gun = src.model(V.HANDS), src.model('wpn_%s_view' % base)
        ms, where = V.hold(hs, gun, mv, 0)
    except (KeyError, ValueError, F.NotFound, C.BadInput):
        return None
    at = where['tag_weapon_right'][:3, 3] / 2.54
    if where['tag_weapon_right'][0, 0] < .97:                                   # held across the body: there is nothing to look along
        return None
    p = np.concatenate([m[0] for m in ms if m[5] == gun])
    p = p[abs(p[:, 1] - at[1]) < .35]
    return [round(float(-at[1] * WIDE), 1), round(float(-p[:, 2].max() * WIDE), 1)] if len(p) else None


def aims(out, log=print):
    """puts the aiming place of every gun that is already built into its guns.json, the zones stay as they are"""
    import bo3_fetch as F
    src = F.Source()
    try:
        for pack, g in PACKS.items():
            q = os.path.join(out, 'bw_guns_' + pack, 'guns.json')
            if not os.path.isfile(q):
                continue
            with open(q, encoding='utf-8') as f:
                j = json.load(f)
            for k in j:
                j[k]['aim'] = aim_of(k, g[k][0], src) if k in g and k in MOVE and g[k][2] != 'm' else None
                log('%-12s %s' % (k, j[k]['aim']))
            with open(q, 'w', encoding='utf-8') as f:
                json.dump(j, f, indent=1)
    finally:
        src.close()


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


def lighter(rows, gamma=.72, shade=.45):
    """a held gun is seen from its dark back side and BO7 gives script models no view light: lighter colours, softer dark corners"""
    from PIL import Image
    done = set()
    for r in rows:
        for k in ('albedo', 'occlusion'):
            q = (r.get(k) or {}).get('path')
            if not q or q in done or not os.path.isfile(q):
                continue
            done.add(q)
            im = Image.open(q)
            mode, a = im.mode, np.asarray(im.convert('RGBA'), np.float32) / 255
            a[..., :3] = a[..., :3] ** gamma if k == 'albedo' else 1 - (1 - a[..., :3]) * shade
            im.close()
            Image.fromarray((np.clip(a, 0, 1) * 255 + .5).astype(np.uint8), 'RGBA').convert(mode).save(q)
    return len(done)


def build(pack, out, folder=None, cap=512, only=None, src=None, author='Blackwing', log=print, thin=None):
    """thin = (part of the triangles of the guns on walls and in the box, like KEEP for the hands): for guns that share BO7's memory with a big map"""
    import bo3_fetch as F
    keep = thin[1] if thin else KEEP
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
    sides = {}

    def surfaces(meshes):
        """[(places, normals, uv, faces, material, folder)] -> surfaces for the linker, with our materials"""
        surfs, v, f_, lo, hi = [], 0, 0, np.full(3, 1e9), np.full(3, -1e9)
        for pos, nrm, uv, fa, mat, pd in meshes:
            if not len(fa):
                continue
            own = C.material_name(folder, mat)
            if own not in rows:
                if pd not in sides:
                    sides[pd] = G.Side(pd)
                b = G.best_material(sides[pd], mat, own, tex, cap)
                rows[own] = None if b is None else b[0]
                if b is not None:
                    refs[own] = b[1]
                notes.append('%s: see-through, left out' % mat if b is None else b[2]) if b is None or b[2] else None
            if rows[own] is None:
                continue
            pos, nrm = np.asarray(pos, np.float32), np.asarray(nrm, np.float32)
            faces, _n = C.orient_faces(pos, nrm, fa)
            lo, hi = np.minimum(lo, pos.min(0)), np.maximum(hi, pos.max(0))
            for old, f in C.split_surface(len(pos), faces):
                surfs.append((pos[old], nrm[old], np.asarray(uv)[old].astype(np.float32), f, own))
                v, f_ = v + len(old), f_ + len(f)
        return surfs, v, f_, lo, hi

    def add(model, source, surfs, v, f_, lo, hi):
        cast = os.path.join(work, model + '.cast')
        C.write_cast(cast, model, surfs, {k: refs[k] for k in {s[4] for s in surfs}})
        infos.append({'name': model, 'source': source, 'cast': cast, 'radius': float(np.linalg.norm(np.maximum(abs(lo), abs(hi)))),
                      'placement': None, 'surfaces': len(surfs), 'verts': v, 'tris': f_, 'turned': 0})

    def hands(short, base):
        """the gun in BO3's own hands, one still model for each pose -> {'poses': [...], 'muzzle': place in front of the eye}"""
        import bo3_view_pose as V
        vn = next((n for n in ('wpn_%s_view' % base, 'wpn_%s_world' % base) if n in zones), None)      # the Apothicon Sword only has the _world model
        if not vn:
            return {}
        mag = next((src.model(n) for n in ('wpn_%s_mag_view' % base, 'wpn_%s_mag_world' % base) if n in zones), None)
        done, out = [], {}
        for pose, mv, fr in poses(short, src):
            try:
                ms, where = V.hold(src.model(V.HANDS), src.model(vn), mv, fr, mag, keep[pose[:2] in ('_f', '_r')])
            except (KeyError, ValueError, C.BadInput) as e:
                log('  %s%s: no hands (%s)' % (short, pose, e))
                break
            cut = []
            for p_, n_, u_, fa, m_, d_ in ms:
                p_ = p_ * (1, WIDE, WIDE)
                cut.append((p_, n_, u_, fa[(p_[fa][..., 0] > NEAR).any(1)], m_, d_))
            s_ = surfaces(cut)
            if not s_[0]:
                break
            add(view_name(short, pose), vn, *s_)
            done.append(pose)
            if not pose:
                q = where.get('tag_flash')
                out['view_muzzle'] = [round(float(x), 1) for x in q[:3, 3] / 2.54 * (1, WIDE, WIDE)] if q is not None else None
                out['view_tris'] = s_[2]
        return dict(out, poses=done) if done else {}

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
            meshes = []
            for pd, at in parts:
                ms = C.read_cast(cast_of(pd))['meshes']
                if thin:
                    import bo3_view_pose as V
                    ms = [V.fewer(m, thin[0]) for m in ms]
                meshes += [(np.reshape(m['vp'], (-1, 3)) / 2.54 + at, np.reshape(m['vn'], (-1, 3)), np.reshape(m['u0'], (-1, 2)), np.reshape(m['f'], (-1, 3)), m['m'], pd) for m in ms]
            surfs, v, f_, lo, hi = surfaces(meshes)
            if not surfs:
                notes.append(short + ': nothing solid')
                continue
            add(model_name(short), name, surfs, v, f_, lo, hi)
            fl = t.get('tag_flash', np.array([hi[0], 0, hi[2]]))
            facts[short] = {'model': model_name(short), 'bo3': name, 'shown': g[1], 'magazine': mag[2] if mag else None, 'muzzle': [round(float(x), 1) for x in fl],
                            'sight': round(float(t.get('tag_sights_on', t.get('tag_sights_up', np.array([0, 0, hi[2]])))[2]), 1),
                            'size': [round(float(x), 1) for x in hi - lo], 'back': round(float(lo[0]), 1), 'tris': f_}
            facts[short].update(hands(short, g[0]))
            facts[short]['aim'] = aim_of(short, g[0], src) if short in MOVE and g[2] != 'm' else None
            log('  %-12s %-22s %6d tris, %d surfaces, magazine %s' % (short, g[1], f_, len(surfs), facts[short]['magazine']) + (', hands: %d poses' % len(facts[short]['poses']) if facts[short].get('poses') else ''))
    finally:
        if own_src:
            src.close()
    if not infos:
        raise C.BadInput('no gun of this pack was found')
    used = sorted({s for s in rows if rows[s]})
    lighter([rows[k] for k in used])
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


# how the hit looks: BO7's nearest effect. 1/2 = BO7's own Ray Gun / Mark II shot flies, e electric, i ice, f fire, v dark, y yellow, p purple blast
LOOK = {'raygun': '1', 'raygun2': '2', 'raygun3': 'p', 'shrinkray': 'e', 'mirg': 'i', 'idg': 'v', 'wavegun': 'e', 'bow_demon': 'v', 'bow_rune': 'f', 'bow_wolf': 'i',
        'bow_base': 'y', 'staff': 'f', 'arm': 'f', 'xm53': 'f', 'blackcell': 'f', 'chinalake': 'f', 'warmachine': 'f'}


LIGHT = {'raygun': 'g', 'raygun2': 'g', 'raygun3': 'r', 'thundergun': 'w', 'dg2': 'b', 'shrinkray': 'b', 'wavegun': 'b', 'mirg': 'g', 'idg': 'b', 'bow_storm': 'b', 'staff': 'r'}   # the light at the muzzle, the others y


def sounds_of(out):
    """gun -> 'f', 'fr', 'fir' ...: the sounds bo3_gun_sounds.py made"""
    try:
        with open(os.path.join(out, '_gun_sounds', 'sounds.json'), encoding='utf-8') as f:
            return {k: ''.join(sorted(v)) for k, v in json.load(f).items()}
    except OSError:
        return {}


def names_of(out):
    """'raygun_f' -> the BO7 sound name it borrows (BO7 plays no new names)"""
    import bo3_sound_names as N
    kept = fixed()['aka']                                                       # what the script in the game uses already keeps its name
    new = N.give('guns', list(kept) + sorted((k + '_' + p for k, v in sounds_of(out).items() for p in v if k + '_' + p not in kept), key=N.order))
    return {**kept, **{k: n for k, n in new.items() if k not in kept}}


def fixed():
    """the rows that were measured or corrected after live tests (aiming, damage, sounds): they win over what this file works out"""
    try:
        with open(os.path.join(HERE, 'bo3_guns_rows.json'), encoding='utf-8') as f:
            return json.load(f)
    except OSError:
        return {'aka': {}, 'guns': {}}


def script(out, where=None):
    """the script for every gun that is built in out -> (path, guns). Names, ammo and Pack-a-Punch come out of BO3 (bo3_gun_stats.py); a gun that is not
    in there keeps the numbers of PACKS and gets no upgrade"""
    import bo3_gun_stats as S
    facts, rows, snd, real, hand = facts_of(out), [], sounds_of(out), S.read(), fixed()['guns']
    for pack in PACKS.values():
        for k, g in pack.items():
            if k in facts and k in hand:
                rows += hand[k]
            elif k in facts:
                x, e = facts[k], real.get(k) or {'name': g[1], 'clip': g[4], 'reserve': g[5]}
                rows.append('    bw_rg_add("%s", "%s", "%s", "%d %d %d %d %d %d %d %d %d %d %d", "%s", "%s");' % (
                    k, e['name'], g[2], e.get('rpm', g[3]), e['clip'], e['reserve'], round(e['reload_ms'] / 100) if 'reload_ms' in e else g[6], e.get('pellets', g[7]), g[8], e.get('damage', g[9]),
                    round(x['muzzle'][0]), round(x['sight'] * 10), round(-x['back']), round(e.get('head', 2) * 10), snd.get(k, '-'), LOOK.get(k, 'p')))
                if x.get('poses'):
                    q, po = x.get('view_muzzle') or [24, -4, -5], x['poses']
                    am = [0, 0] if k.startswith(('bow_', 'staff')) else x.get('aim') or [0, 0]
                    rows.append('    bw_rg_view("%s", "%s %s %s %d %d %d %s %d %d");' % (k, 'a' if '_a' in po and k in SHOT else '-', 'f' if '_f3' in po else '-', 'r' if '_r12' in po else '-',
                                                                                  round(q[0]), round(-q[1]), round(-q[2]), LIGHT.get(k, 'y'), round(am[0] * 10), round(am[1] * 10)))
                if 'pap_name' in e:
                    rows.append('    bw_rg_upg("%s", "%s", "%d %d %d %s");' % (k, e['pap_name'], e['pap_clip'], e['pap_reserve'], e['pap_damage_x10'], 'p' if e['can_pap'] else '-'))
    with open(os.path.join(HERE, 'bo3_guns_template.gsc'), encoding='utf-8') as f:
        t = f.read()
    assert '//GUNS' in t
    p = os.path.join(where or out, 'zm_blackwing_bo3guns.gsc')
    with open(p, 'w', encoding='utf-8', newline='\n') as f:
        names = '\n'.join('    level.bw_rg_aka["%s"] = #"%s";' % x for x in names_of(out).items())
        f.write(t.replace('//GUNS', '    bw_rg_names();\n' + '\n'.join(rows)).replace('//SOUNDS', names))
    return p, sum('bw_rg_add(' in r for r in rows)


def main(a=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('what', choices=('list', 'build', 'script', 'aim'))
    ap.add_argument('pack', nargs='?', choices=list(PACKS) + ['all'])
    ap.add_argument('--out', default=r'E:\zm_bo7_custom_ff')
    ap.add_argument('--only', help='gun,gun')
    ap.add_argument('--script-to', help='folder for the script (default: --out)')
    ap.add_argument('--cap', type=int, default=512, help='largest picture side')
    o = ap.parse_args(a)
    if o.what == 'list':
        for p, g in PACKS.items():
            print('%s (%d): %s' % (p, len(g), ', '.join('%s = %s' % (k, v[1]) for k, v in g.items())))
        return 0
    if o.what == 'aim':
        aims(o.out)
    if o.what == 'build':
        if not o.pack:
            ap.error('which pack?')
        for p in (PACKS if o.pack == 'all' else [o.pack]):
            print(build(p, o.out, cap=o.cap, only=o.only and o.only.split(',')))
    print(*script(o.out, o.script_to))
    return 0


if __name__ == '__main__':
    sys.exit(main())
