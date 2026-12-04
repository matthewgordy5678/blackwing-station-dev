r"""bo3_gun_sounds.py - the ORIGINAL BO3 sounds of the guns (shot, hit, reload) as files Kronos can play.

  py -3.12 bo3_gun_sounds.py list                 which BO3 sounds belong to which gun
  py -3.12 bo3_gun_sounds.py make [--only a,b]    get them out of the owner's BO3 (GrayWolf) and write <out>\bw_guns\bw_gs_<gun>_<f|i|r>.ogg
  py -3.12 bo3_gun_sounds.py install | remove     into / out of Kronos Assets\Audio (only while BO7 is closed, the old folder is backed up)

f = shot (the player's own shot + its mechanical layer mixed), i = where it hits (wonder weapons), r = reload (the parts one after the other).
Kronos gives every file an alias with the file's name. zm_blackwing_bo3guns.gsc plays them. Only reads BO3.
"""
import argparse, glob, json, os, re, shutil, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
B = chr(92)
OUT = "E:/zm_bo7_custom_ff/_gun_sounds"
INDEX = "E:/zm_bo7_custom_ff/_bo3_wpn_sounds.json"
AUDIO = "C:/BO7 Kronos/cod25/kronos/Assets/Audio"
BACKUPS = "D:/zm_bo7_work/backups"
NOWIN = 0x08000000 if os.name == "nt" else 0

# gun: the BO3 sound folder under all\wpn (several = the first that has a shot)
WHERE = {
    'raygun': 'energy/raygun', 'raygun2': 'energy/raygun_mk2', 'raygun3': 'energy/raygun_mark_3', 'thundergun': 'energy/thundergun', 'dg2': 'energy/dg2',
    'shrinkray': 'energy/shrink|shrink', 'mirg': 'hero/mirg_2k', 'idg': 'idgun/shot|idgun', 'wavegun': 'microwave/rifle|microwave', 'bow_base': 'elemental_bow/base',
    'bow_storm': 'elemental_bow/storm|elemental_bow/base', 'bow_demon': 'elemental_bow/base', 'bow_rune': 'elemental_bow/rune', 'bow_wolf': 'elemental_bow/base',
    'staff': 'energy/staff', 'arm': 'hero/annihilator', 'reaper': 'hero/robot_minigun|lmg/minigun', 'flamer': 'hero/flame_thrower', 'zodsword': 'melee/sword|hero/arm_blade',
    'bowie': 'bowie/bowie_swing|melee/knife', 'crossbow': 'crossbow/shot|crossbow', 'mg08': 'lmg/mg08|turret/mg42|lmg/m208', 'mc96': 'pistol/c96', 'thompson': 'smg/thompson',
    'mp40': 'smg/mp40', 'stg44': 'assault/stg44', 'revolver38': 'pistol/revolver|pistol/mr6',
    'kn44': 'assault/ar_standard', 'icr1': 'assault/accurate', 'hvk30': 'assault/cqb', 'm8a7': 'assault/long_burst', 'manowar': 'assault/damage', 'sheiva': 'assault/marksman',
    'xr2': 'assault/xr2', 'garand': 'assault/m1garand', 'galil': 'assault/galil', 'an94': 'assault/an94', 'famas': 'assault/famas', 'm14': 'assault/m14b|assault/m14',
    'm16': 'assault/m16', 'peacekeeper': 'assault/peace_keeper', 'pulse': 'assault/pulse', 'drakon': 'sniper/sniper_semi_fast', 'svg100': 'sniper/sniper_power_bolt',
    'locus': 'sniper/sniper_fast_bolt', 'xpr50': 'sniper/xpr50', 'quickscope': 'sniper/sniper_short', 'mosin': 'sniper/mosin',
    'kuda': 'smg/standard', 'vmp': 'smg/versatile', 'weevil': 'smg/capacity', 'vesper': 'smg/qcw', 'pharo': 'smg/burst', 'razorback': 'smg/long_range', 'ppsh': 'smg/ppsh',
    'sten': 'smg/sten', 'ak74u': 'smg/ak74u', 'mp400': 'smg/sten2', 'msmc': 'smg/msmc', 'nailgun': 'smg/nailgun', 'quad': 'smg/rechamber',
    'brm': 'lmg/lmg_light', 'dingo': 'lmg/lmg_cqb', 'gorgon': 'lmg/lmg_slowfire', 'dredge': 'lmg/heavy', 'rpk': 'lmg/lmg_rpk', 'infinite': 'lmg/lmg_inf',
    'krm262': 'shotgun/870mcs', 'brecci': 'shotgun/srm1216|shotgun/juiced_shotgun', 'haymaker': 'shotgun/shotgun_full_auto', 'argus': 'shotgun/precision',
    'olympia': 'shotgun/olympia', 'banshii': 'energy/energy_shotgun', 'm1911': 'pistol/m1911', 'mr6': 'pistol/mr6', 'rk5': 'pistol/pistol_burst', 'lcar9': 'pistol/automatic',
    'rift': 'energy/energy_pistol', 'marshal': 'pistol/shotgun', 'xm53': 'rpg/shot|rocket/rpg', 'blackcell': 'rpg/multi', 'chinalake': 'grenade_launcher/china_lake',
    'warmachine': 'hero/pineapple', 'spartan_bat': 'melee/bat', 'katana': 'melee/katana|melee/sword', 'sword': 'melee/sword|melee/boneglass', 'axe': 'melee/fireaxe'}
# by hand: the folder has no file the rules below can find. part: what the name ends with
HAND = {'shrinkray': {'f': ['wpn_shrink_plr_f', 'wpn_shrink_plr_lfe'], 'r': ['wpn_shrink_mag_out', 'wpn_shrink_mag_in', 'wpn_shrink_fins']},
        'bow_storm': {'f': ['bow_fire_full_00']}, 'reaper': {'f': ['plr/wpn_robot_minigun_start']}, 'flamer': {'f': ['plr/wpn_flm_ignite']},
        'katana': {'f': ['knife_whoosh_00'], 'i': ['sword_imp_00']}, 'sword': {'f': ['knife_whoosh_00'], 'i': ['sword_imp_01']}, 'zodsword': {'i': ['sword_imp_02']},
        'spartan_bat': {'f': ['knife_whoosh_00']}, 'wavegun': {'r': ['wpn_micro_rld_rifle_mag_out', 'wpn_micro_rld_rifle_mag_in', 'wpn_micro_rld_rifle_power_up']},
        'mg08': {'f': ['wpn_mg42_mn_firstshot']}}
RELOAD = {'a': 'assault/reload', 'smg': 'smg/reload|assault/reload', 'p': 'pistol/reloads', 's': 'shotgun/foley|shotgun/reload', 'l': 'grenade_launcher/reload'}
NOT = re.compile(r'suppress|silenc|_sil_|_sup_|[\\/]sup[p]?[\\/]|underwater|uwater|rapid|[\\/]pap[\\/]|dry_fire|dist|_rear|_sr$|flux|npc|_ads|empty|last|decay|charge|chrg|_lfe_|ring')
SHOT = [r'fire_plr$', r'ray_shot_f$', r'shot_00_f$', r'[\\/]plr[\\/].*(fire|shot)(_00)?$', r'[\\/]plr[\\/].*burst(_fire)?$', r'[\\/]plr[\\/].*(fire_)?start$', r'[\\/]plr[\\/].*fire_start_act$',
        r'[\\/]plr[\\/].*start_act$', r'[\\/]plr[\\/].*(burst_act|precision)$', r'[\\/]plr[\\/].*(fire|shot|start|burst)[^\\/]*$', r'(swing|whoosh)[^\\/]*$', r'(fire|shot|start)[^\\/]*_0?\d$',
        r'(fire|shot|start)[^\\/]*$', r'mirg2k_\d+$', r'loop[^\\/]*$', r'(hit|impact)[^\\/]*$']


def index():
    with open(INDEX, encoding='utf-8') as f:
        return json.load(f)


def first(names, folder):
    for f in folder.split('|'):
        r = [n for n in names if B + f.replace('/', B) + B in n]
        if r:
            yield r


def shot(names):
    ok = [n for n in names if not NOT.search(n)]
    for p in SHOT:
        r = sorted(n for n in ok if re.search(p, n))
        if r:
            return r[0]


def parts(gun, names, kind='a'):
    """-> {'f': [files to mix], 'i': [...], 'r': [files one after the other]}"""
    out = {}
    for group in first(names, WHERE.get(gun, '-')):
        s = shot(group)
        if not s:
            continue
        mix = [s]
        act = re.sub(r'(_start|_fire|_shot|_burst)?(_00)?$', '', s)
        for n in group:
            if n != s and n.startswith(act) and re.search(r'_act(_00)?$', n) and not NOT.search(n) and not s.endswith('_act') and ('loop' not in n and 'stop' not in n):
                mix.append(n)
                break
        for n in group:
            if n.endswith('fire_lfe') or n.endswith('_lfe') and 'loop' not in n and B + 'lfe' + B in n:
                if not re.search(r'npc|suppress|' + B * 2 + 'lh' + B * 2, n):
                    mix.append(n)
                    break
        out['f'] = mix
        hit = sorted(n for n in group if re.search(r'(impact|explo|_exp)', n) and not re.search(r'water|_cl$|human|orb|sup', n))
        if hit:
            out['i'] = hit[:1]
        r = sorted(n for n in group if re.search(r'reload|mag_(in|out)|charge_?bolt', n) and not re.search(r'npc|futz|start$', n))
        if r:
            key = ('open', 'out', 'up', 'back', 'in', 'replace', 'on', 'close', 'release')
            out['r'] = sorted(r, key=lambda n: next((i for i, w in enumerate(key) if re.search('_' + w + '(_|$)', n)), 4))[:4]
        break
    for part, ends in HAND.get(gun, {}).items():
        l = [next((n for n in sorted(names) if n.endswith(B + e.replace('/', B))), None) for e in ends]
        if l[0]:
            out[part] = [n for n in l if n]
    if 'r' not in out:
        for r in first(names, RELOAD.get(kind, RELOAD['a'])):
            out['r'] = [n for w in ('mag_out', 'mag_in', 'bf|back|open|load_00', 'close|forward') for n in sorted(r) if re.search(w, n)][:3]
            break
    return out


def kind_of(gun):
    import class_page_core as CP
    c = CP.cats().get(gun)
    return {'smg': 'smg', 'pistol': 'p', 'shotgun': 's', 'launcher': 'l'}.get(c, 'a')


def ffmpeg():
    import voice_maker_core as V
    return V.ffmpeg_exe()


def export(files, idx, work):
    """GrayWolf writes the files; kept and used again -> {name: path}"""
    import bo3_fetch as F
    have, zones = {}, {}

    def seek():
        for p in glob.glob(os.path.join(work, '**', '*.*'), recursive=True):
            q = os.path.splitext(p)[0].replace('/', B).lower()
            for n in files:
                if n not in have and q.endswith(B + n.lower()):
                    have[n] = p
    seek()
    for n in files:
        if n not in have:
            zones.setdefault(idx[n][0], []).append(n)
    if zones:
        s = F.Source()
        try:
            for z, l in sorted(zones.items(), key=lambda x: -len(x[1])):
                r = s.call('graywolf_export', zones=[z], assets=['sound:' + n for n in l], out_name='bw_gun_sounds', audio_format='wav', wait=True)
                print('  %-40s %3d sounds  %s' % (z, len(l), str({k: r.get(k) for k in ('state', 'counts', 'failures', 'out_dir', 'output')})[:300]), flush=True)
        finally:
            s.close()
        seek()
    return have


def ogg(exe, src, to, seq=False, length=None):
    a = [exe, '-v', 'error', '-y']
    for s in src:
        a += ['-i', s]
    n = len(src)
    one = ''.join('[%d:a]aresample=48000,aformat=channel_layouts=mono%s[a%d];' % (i, ',atrim=0:1.0' if seq else '', i) for i in range(n))
    ins = ''.join('[a%d]' % i for i in range(n))
    f = one + ins + ('concat=n=%d:v=0:a=1' % n if seq else 'amix=inputs=%d:normalize=0:duration=longest' % n)
    f += ',loudnorm=I=-14:TP=-1.5:LRA=11' if seq else ',alimiter=limit=0.89'
    if length:
        f += ',atrim=0:%.2f,afade=t=out:st=%.2f:d=%.2f' % (length, length * .5, length * .5)
    f += ',aresample=48000[o]'
    subprocess.run(a + ['-filter_complex', f, '-map', '[o]', '-c:a', 'libopus', '-b:a', '96k', '-frame_duration', '20', to], check=True, creationflags=NOWIN)


def make(out=OUT, only=None, log=print):
    import bo3_weapon_pack as P
    idx = index()
    guns = {k: g for pack in P.PACKS.values() for k, g in pack.items() if not only or k in only}
    plan = {k: parts(k, idx, kind_of(k)) for k in guns}
    need = sorted({n for p in plan.values() for l in p.values() for n in l})
    have = export(need, idx, graywolf_out())
    to, exe, done = os.path.join(out, 'bw_guns'), ffmpeg(), {}
    os.makedirs(to, exist_ok=True)
    for k, p in plan.items():
        for part, l in p.items():
            src = [have[n] for n in l if n in have]
            if src:
                quick = part == 'f' and guns[k][2] in 'af' and guns[k][3] > 350          # automatic guns: short, so the shots do not pile up
                ogg(exe, src, os.path.join(to, 'bw_gs_%s_%s.ogg' % (k, part)), part == 'r', .45 if quick else 2.5 if part == 'r' else 3.0)
                done.setdefault(k, {})[part] = l
        if 'f' not in done.get(k, {}):
            log('  %s: no shot sound' % k)
    with open(os.path.join(out, 'sounds.json'), 'w', encoding='utf-8') as f:
        json.dump(done, f, indent=1)
    return done


def graywolf_out():
    import prop_match
    return os.path.join(prop_match.GW_OUT, 'bw_gun_sounds')


def put(out=OUT, audio=AUDIO):
    import class_page_core as CP
    old = CP.BACKUPS
    return CP.put(os.path.join(out, 'bw_guns'), audio, old)


def take_out(audio=AUDIO, backups=BACKUPS):
    import class_page_core as CP
    if CP.bo7_running():
        raise RuntimeError('BO7 is running. Close it first.')
    d = os.path.join(audio, 'bw_guns')
    if os.path.isdir(d):
        b = os.path.join(backups, 'gun_sounds_removed_' + time.strftime('%Y%m%d_%H%M%S'))
        shutil.move(d, b)
        return b


def main(a=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('what', choices=('list', 'make', 'install', 'remove'))
    ap.add_argument('--only', default='')
    o = ap.parse_args(a)
    only = set(o.only.split(',')) if o.only else None
    if o.what == 'list':
        idx = index()
        for k in WHERE:
            if not only or k in only:
                p = parts(k, idx, kind_of(k))
                print('%-11s f %s | i %s | r %s' % (k, [x.split(B)[-1] for x in p.get('f', [])], [x.split(B)[-1] for x in p.get('i', [])], [x.split(B)[-1] for x in p.get('r', [])]))
    elif o.what == 'make':
        d = make(only=only)
        print('%d guns with sounds' % len(d))
    else:
        print(put() if o.what == 'install' else take_out())


if __name__ == '__main__':
    main()
