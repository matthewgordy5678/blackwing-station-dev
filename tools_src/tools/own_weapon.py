r"""own_weapon.py (12-04): copy any Black Ops 3 gun into BO7 (Kronos, offline / private). One front door, no other work needed.

  py -3.12 tools\own_weapon.py list [--source stock|mods|all] [text]   every gun in the owner's BO3, his mods and usermaps (Workshop too)
  py -3.12 tools\own_weapon.py add "E-11 BLASTER"                      a gun by its name, its weapon file name, or a folder with its models and sounds
  py -3.12 tools\own_weapon.py make                                    the zones, the scripts, the sounds and the class page, ready to install
  py -3.12 tools\own_weapon.py copy "E-11 BLASTER" "AK47"              add + make
  py -3.12 tools\own_weapon.py drop sw_e11 | status | scan [--again]
  py -3.12 tools\own_weapon.py move sw_e11 smg                         another tab of the class page (none = not shown)
  py -3.12 tools\own_weapon.py install | remove [--kronos DIR]         into / out of BO7 (only while BO7 is closed; what was there is backed up and comes back)
  py -3.12 tools\own_weapon.py coverage [--try]                        data\weapons_one_button_coverage.json + .md (--try = really make every gun first)

Nothing is made by hand: the name, the ammo, the models, where the magazine sits, the hidden parts, the sounds and the moment each reload sound comes are
read out of BO3's own weapon files, sound lists and reload moves (GrayWolf). A custom gun of a mod works the same way as a gun of the game.
What fails says why and is left out. No gun is ever replaced by another one. Only reads BO3. Never starts a game."""
import argparse, collections, csv, ctypes, glob, hashlib, json, math, os, re, shutil, struct, subprocess, sys, time
for _v in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS'):      # little memory: the owner may have other things open
    os.environ.setdefault(_v, '1')
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bw_paths
import custom_ff_core as C
import bo3_gun_to_ff as G
import bo3_weapon_pack as W
import bo3_gun_stats as S
import bo3_gun_icons as I
import bo3_gun_sounds as GS
import bo3_sound_names as N
import bo3_view_pose as V
import bo3_zone_merge as Z
import class_page_core as CP

FF = os.environ.get('BW_OWN_GUNS_FF', 'E:/zm_bo7_custom_ff')
HUD = 'D:/zm_bo7_staging/mods/bw_guns_hud'
DATA = os.path.join(os.path.dirname(HERE), 'data')
B, NOWIN = chr(92), 0x08000000 if os.name == 'nt' else 0
CAP = 512                                # largest picture side in the zone
ZONE_MPX = 300.0                         # million pixels of pictures in one zone (the linker stops somewhere above what the old packs have)
OWNER = 'own_guns'                       # who has the borrowed sound names
FORMAT = 'blackwing_own_weapon/1'
SCAN = 4                                 # 12-23: 4 = with the idle moves and the shell by shell reload (3 = without: still good for the list)
MADE = 5                                 # 12-23: 5 = with BO3's hands and the first-person model
PACKED = 2                               # 12-23: 2 = packs with hands and their own light; packs without this number count as old


class Bad(ValueError):
    """one clear sentence for the owner"""


def say(*a):
    print(*a, flush=True)


def low_priority():
    if os.name == 'nt':
        ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)


def load(p, d=None):
    try:
        with open(p, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return d


def save(p, j):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + '.new', 'w', encoding='utf-8', newline='\n') as f:
        json.dump(j, f, indent=1, ensure_ascii=False)
    os.replace(p + '.new', p)


# ------------------------------------------------------------------------------------------------ where things are
class Place:
    def __init__(self, ff=None):
        self.ff = (ff or FF).replace(B, '/')
        self.root = self.ff + '/_own_guns'
        self.scan, self.guns, self.ready, self.picked = self.root + '/scan', self.root + '/guns', self.root + '/ready', self.root + '/picked.json'

    def gun(self, key):
        return self.guns + '/' + key


def game():
    g = bw_paths.bo3_root()
    if not g or not os.path.isdir(g):
        raise Bad('Black Ops 3 was not found. Set its folder in Paths (bo3_root).')
    return g


def graywolf(zone, out, *args):
    """one zone file, read by GrayWolf's command line (it also reads files outside the game folder: Workshop items)"""
    import prop_match as P
    exe = P.GW_EXE
    if not exe or not os.path.isfile(exe):
        raise Bad('GrayWolf was not found. Set it in Paths (graywolf).')
    r = subprocess.run([exe, 'disk-export', zone, '--install', game(), '--game', 'bo3', '--out', out] + list(args), capture_output=True, text=True, errors='replace', creationflags=NOWIN)
    if r.returncode:
        raise Bad('GrayWolf could not read %s (%s)' % (os.path.basename(zone), (r.stderr or r.stdout or 'code %d' % r.returncode).strip()[-160:]))
    return os.path.join(out, 'bo3')


# ------------------------------------------------------------------------------------------------ what BO3 has
LANG = re.compile(r'^(en|fr|ge|it|es|po|ru|ja|bp|as|ms|pt|ea|bb|fj|sc|tc|ko|ar)_')
COPY = re.compile(r'(_test)?_\d{4}_\d{4}$')


def libraries():
    g = os.path.normpath(game())
    out = [os.path.dirname(os.path.dirname(g))]                         # ...\steamapps
    return out + [p for d in 'CDEFGH' for p in (d + ':/SteamLibrary/steamapps', d + ':/Program Files (x86)/Steam/steamapps') if os.path.isdir(p)]


def zones():
    """[{id, path, source, group, title}]: the game's own zones, then every mod and usermap; the newest copy of the same item only"""
    g, out, mods = game(), [], {}
    for p in sorted(glob.glob(os.path.join(g, 'zone', '*.ff'))):
        n = os.path.splitext(os.path.basename(p))[0]
        if not LANG.match(n):
            out.append({'id': 'stock_' + n, 'path': p, 'source': 'stock', 'group': n, 'title': 'Black Ops 3'})
    dirs = [d for k in ('mods', 'usermaps', 'mods_parked', 'usermaps_parked') for d in glob.glob(os.path.join(g, k, '*', 'zone'))]
    dirs += [d for lib in libraries() for d in glob.glob(os.path.join(lib, 'workshop', 'content', '311210', '*'))]
    seen = set()
    for d in dirs:
        r = os.path.normcase(os.path.realpath(d))
        if r in seen:
            continue
        seen.add(r)
        w = load(os.path.join(d, 'workshop.json'), {}) or {}
        name = COPY.sub('', w.get('FolderName') or (os.path.basename(os.path.dirname(d)) if os.path.basename(d).lower() == 'zone' else os.path.basename(d)))
        for p in glob.glob(os.path.join(d, '*.ff')):
            n = os.path.splitext(os.path.basename(p))[0]
            if LANG.match(n):
                continue
            k = (name.lower(), n.lower())
            if k not in mods or os.path.getmtime(p) > os.path.getmtime(mods[k]['path']):
                mods[k] = {'id': re.sub(r'[^a-z0-9_]+', '_', ('mod_%s_%s' % (name, n)).lower()), 'path': p, 'source': 'mods', 'group': name, 'title': (w.get('Title') or name).strip()}
    return out + sorted(mods.values(), key=lambda z: (z['group'], z['id']))


KEEP = re.compile(r'(?i)^(_gdf|displayName|weaponClass|weaponType|inventoryType|fireType|fireTime|burstCount|burstDelayTime|rechamberTime|boltAction|clipSize|maxAmmo|startAmmo|'
                  r'ammoCountClipRelative|damage|minDamage|explosionInnerDamage|shotCount|reloadTime|reloadEmptyTime|reloadAnim|reloadEmptyAnim|reloadStartAnim|reloadAnimRight|hipSpreadStandMin|'
                  r'idleAnim|adsUpAnim|segmentedReload|reloadStartTime|reloadEndTime|reloadStartAdd|reloadAmmoAdd|'
                  r'adsSpread|isSniperWeapon|adsOverlayReticle|gunModel|worldModel|hideTags|sharedWeaponSounds|dualWield|DualWieldWeapon|meleeDamage|projectileModel|'
                  r'attach(View|World)Model\w*|\w*(fire|shot)\w*SoundPlayer|fireSound|loopFireSound|meleeWhooshPlayer|meleeSwipeSoundPlayer)$')


def gdt(path, want=lambda g: g.endswith('weapon.gdf') or g == 'sharedweaponsounds.gdf'):
    out, cur = {}, None
    with open(path, encoding='utf-8', errors='replace') as f:
        for l in f:
            if l.startswith('\t"') or (l[:1] in ' \t' and '" ( "' in l):
                m = re.match(r'\s+"([^"]+)" \( "([^"]+)" \)', l)
                cur = None
                if m and want(m[2].lower()):
                    cur = out[m[1]] = {'_gdf': m[2].lower()}
            elif cur is not None:
                m = re.match(r'\s+"([^"]+)" "(.*)"\s*$', l)
                if m and m[2] not in ('', '0') and KEEP.match(m[1]):
                    cur[m[1]] = m[2]
    return out


def texts(path):
    r = {}
    for p in glob.glob(os.path.join(path, 'localize', '**', '*.csv'), recursive=True):
        with open(p, encoding='utf-8-sig', newline='', errors='replace') as f:
            for x in csv.DictReader(f):
                if x.get('key'):
                    r[x['key'].upper()] = ' '.join((x.get('text') or '').split())
    return r


def scan_zone(z, pl, again=False, whole=False):
    """weapons of one zone file; kept until the file changes. A scan from before 12-23 is good enough for the list; whole = with everything a gun needs"""
    st = os.stat(z['path'])
    p, stamp = '%s/%s.json' % (pl.scan, z['id']), [os.path.normcase(z['path']), st.st_size, int(st.st_mtime), SCAN]
    j = None if again else load(p)
    if j and (j.get('stamp') == stamp or not whole and j.get('stamp') == stamp[:3] + [3]):
        return j
    tmp = pl.scan + '/_tmp_' + z['id']
    shutil.rmtree(tmp, ignore_errors=True)
    try:
        d = graywolf(z['path'], tmp, '--type', 'gdt')
        w = {}
        for q in glob.glob(os.path.join(d, 'gdt', '*.gdt')):
            w.update(gdt(q))
        t = {}
        en = os.path.join(os.path.dirname(z['path']), 'en_' + os.path.basename(z['path']))
        if w and os.path.isfile(en):
            t = texts(graywolf(en, tmp, '--type', 'localize'))
            t = {k: v for k, v in t.items() if 'WEAPON' in k or any(k == (e.get('displayName') or '').upper() for e in w.values())}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    j = {'stamp': stamp, 'weapons': w, 'texts': t}
    save(p, j)
    return j


def stock_texts(pl):
    """the words of the game itself (names such as WEAPON_AR_GALIL)"""
    p = pl.scan + '/_texts.json'
    t = load(p)
    if t is None:
        t, tmp = {}, pl.scan + '/_tmp_texts'
        for n in ('core_common', 'core_patch', 'mp_common', 'mp_patch', 'zm_common', 'zm_patch', 'cp_common', 'cp_patch', 'zm_levelcommon', 'core_ui', 'core_frontend'):
            q = os.path.join(game(), 'zone', 'en_' + n + '.ff')
            if os.path.isfile(q):
                shutil.rmtree(tmp, ignore_errors=True)
                t.update(texts(graywolf(q, tmp, '--type', 'localize')))
        shutil.rmtree(tmp, ignore_errors=True)
        save(p, {k: v for k, v in t.items() if re.search('WEAPON|^DLC|^ZOMBIE', k)})
    return t


GUN = ('rifle', 'mg', 'smg', 'spread', 'pistol', 'pistol spread', 'rocketlauncher', 'grenade', 'gas', 'melee', 'item', 'non-player')
NOGUN = re.compile(r'_ai_|defaultmelee|perk_bottle|perk_can|_mod_punch|turret|_bottle_|syrette|knuckle|zombie_fists|death_self|_drone|vehicle|^none$|killstreak|_flourish|quadrotor|briefcase|'
                   r'ballistic_knife_proj|dogtag|perkbottle|riotshield|shield|_craft|_build|equip_|gadget|civ_|placeable|remote_|_ai$|^baseweapon|^bare_hands|_marker(_|$)|^ball$|one_inch_punch|^knife$|^robot_gun|^warlord_melee|bouncingbetty|satchel|hunter_missile|^cp_|minigun_warlord')
EMPTY = {'', 'tag_origin', 'defaultweapon', 'viewmodel_default', 'viewmodel_usa_no_model', 'viewmodel_hands_no_model', 'weapon_usa_kimber_silver', 'tag_weapon'}
UP = re.compile(r'_(upgraded|up)(?=_|$)')


def plain(t):
    t = re.sub(r'\^\d|\[\{.*?\}\]', '', t or '')
    return S.plain(t)


def base_of(name):
    return re.sub(r'_(zm|mp|sp|cp|wz)$', '', name)


KNOWN = {}                               # BO3's weapon -> our short name of the guns that are made already (bo3_weapon_pack.py)
KNOWN_MODEL = {}


def known():
    if not KNOWN:
        for p in W.PACKS.values():
            for k, g in p.items():
                w = S.WEAPON.get(k)
                for x in (w if isinstance(w, tuple) else (w,)):
                    if x:
                        KNOWN[base_of(x)] = k
                KNOWN_MODEL['wpn_%s_world' % g[0]] = k
    return KNOWN


def gun_rows(scans, words):
    """all guns: [{key, name, weapon, ...}]. scans = [(zone, its scan)]. Every weapon that is not listed has its reason in .why"""
    known()
    rows, why, have = [], collections.Counter(), {}
    for z, j in scans:
        w, t = j['weapons'], {**words, **j['texts']}
        for n, e in w.items():
            cls, kind = (e.get('weaponClass') or '').lower(), e['_gdf']
            models = [e.get(k, '') for k in ('worldModel', 'gunModel')]
            if kind == 'sharedweaponsounds.gdf':
                continue
            if kind == 'grenadeweapon.gdf' or (e.get('weaponType') or '').lower() in ('grenade', 'bomb', 'mine') or NOGUN.search(n.lower()):
                why['not a gun (grenade, drink, tool, shield, vehicle)'] += 1
                continue
            if all(m.lower() in EMPTY for m in models) or cls == 'turret':
                why['no model to hold (hands, turret)'] += 1
                continue
            if cls == 'item' and not e.get('fireSoundPlayer'):
                why['not a gun (grenade, drink, tool, shield, vehicle)'] += 1
                continue
            if UP.search(n):
                continue
            name = e.get('displayName') or ''
            named = t.get(name.upper())
            shown = plain(named if named is not None else name if not re.fullmatch(r'[A-Z0-9_]+_[A-Z0-9_]+', name) else '')
            b = base_of(n)
            dual = bool(re.search(r'_(ldw|rdw|lh|rh)(_|$)|(lh|_?dw)$|_dw(_|$)|^dual', b)) or (e.get('inventoryType') or '') == 'dwlefthand'
            short = KNOWN.get(b) or next((KNOWN_MODEL[m] for m in models if m in KNOWN_MODEL), None)
            rows.append({'weapon': n, 'zone': z['id'], 'path': z['path'], 'source': z['source'], 'group': z['group'], 'title': z['title'], 'shown': shown, 'base': b, 'dual': dual,
                         'class': cls, 'models': models, 'pack': short, 'exact': KNOWN.get(b) is not None, 'e': e, 'shared': w.get(e.get('sharedWeaponSounds') or '', {}),
                         'scan': (j.get('stamp') or [SCAN])[-1]})
            ups = [x for x in w if UP.search(x) and base_of(UP.sub('', x)) == b and x != n]
            if ups:
                u = w[ups[0]]
                un = u.get('displayName') or ''
                rows[-1]['up'] = {**{k: v for k, v in u.items() if k in ('clipSize', 'maxAmmo', 'ammoCountClipRelative', 'damage', 'explosionInnerDamage')}, 'weapon': ups[0],
                                  'shown': plain(t.get(un.upper(), un if not re.fullmatch(r'[A-Z0-9_]+_[A-Z0-9_]+', un) else ''))}

    def rank(r):                         # a Zombies weapon before the multiplayer one, one with an upgrade, one gun before a pair, then the newest map
        return (r['dual'], not r['weapon'].endswith('_zm') if r['source'] == 'stock' else False, 'up' not in r, not r['shown'], r['source'] == 'stock' and not r['group'].startswith('zm_'))
    out, used = [], set(x for p in W.PACKS.values() for x in p)
    for r in sorted(rows, key=rank):
        same = (r['pack'],) if r['pack'] else (r['source'], r['base']) if not r['dual'] else (r['source'], r['models'][0] or r['models'][1])
        model = (r['source'], r['models'][0] or r['models'][1], r['shown'])
        if same in have or model in have:
            o = have.get(same) or have[model]
            if r['group'] not in o['also'] and r['group'] != o['group']:
                o['also'].append(r['group'])
            continue
        one = re.sub(r'_?(ldw|rdw|lh|rh|dw)$', '', r['base'])
        if r['dual'] and any(o['source'] == r['source'] and (o['models'][0] == r['models'][0] or o['base'] == one) for o in out):
            why['the second gun of a pair (the single gun is in the list)'] += 1
            continue
        if r['pack']:
            r['key'] = r['pack']
        else:
            k = re.sub(r'[^a-z0-9]+', '_', re.sub(r'^bo3_', '', r['base'].lower())).strip('_')[:28]
            r['key'] = k if k not in used else 'c_' + k
            i = 2
            while r['key'] in used:
                r['key'], i = '%s_%d' % (k[:25], i), i + 1
        used.add(r['key'])
        r['also'] = []
        have[same] = have[model] = r
        out.append(r)
    return out, why


class Library:
    def __init__(self, pl=None, log=say, again=False):
        self.pl, self.log = pl or Place(), log
        self.zones = zones()
        self.by_id = {z['id']: z for z in self.zones}
        words, scans, new, self.unread = stock_texts(self.pl), [], 0, []
        for z in self.zones:
            try:
                scans.append((z, scan_zone(z, self.pl, again)))
            except Bad as e:
                self.unread.append(str(e))
        self.guns, self.why = gun_rows(scans, words)
        self.guns.sort(key=lambda r: (r['source'] != 'mods', r['group'].lower(), (r['shown'] or r['weapon']).lower()))
        self.by_key = {r['key']: r for r in self.guns}

    def find(self, text):
        """the one gun that is meant, or Bad with what is near"""
        t = text.strip().lower()
        f = [lambda r: t in (r['key'], r['weapon'].lower(), r['base'].lower()), lambda r: t == r['shown'].lower(),
             lambda r: t in r['shown'].lower() or t in r['weapon'].lower()]
        squash = re.sub(r'[^a-z0-9]', '', t)
        f.insert(2, lambda r: squash and squash == re.sub(r'[^a-z0-9]', '', r['shown'].lower()))
        for i, ok in enumerate(f):
            l = [r for r in self.guns if ok(r)]
            if len(l) == 1:
                return l[0]
            if len(l) > 1:
                raise Bad('"%s" fits %d guns. Say which one by its short name: %s' % (text, len(l), ', '.join('%s (%s, %s)' % (r['key'], r['shown'] or '?', r['title'][:24]) for r in l[:10])))
        import difflib
        names = {r['shown'].lower(): r for r in self.guns if r['shown']}
        near = [names[x] for x in difflib.get_close_matches(t, names, 5, .5)]
        raise Bad('No gun "%s" was found in BO3 or the mods.%s' % (text, ' Near: ' + ', '.join('%s (%s)' % (r['shown'], r['key']) for r in near) if near else ' See "list".'))


# ------------------------------------------------------------------------------------------------ the numbers
def num(e, k, d=0.0):
    try:
        return float(e.get(k, d))
    except ValueError:
        return d


def ammo(e):
    c, m = int(num(e, 'clipSize')), int(num(e, 'maxAmmo'))
    return c, c * m if e.get('ammoCountClipRelative') == '1' else m


def kind_of(e, name=''):
    """how the gun script shoots: a s r w f m t (bo3_weapon_pack.py)"""
    n, c, t = name.lower(), (e.get('weaponClass') or '').lower(), (e.get('weaponType') or '').lower()
    if 'thundergun' in n or 'thunder_gun' in n:
        return 't'
    if re.search(r'tesla|wunderwaffe|(^|_)dg2', n):
        return 'w'
    if c == 'melee' or t == 'melee' or e['_gdf'].startswith('melee'):
        return 'm'
    if c == 'gas' or t == 'gas' or 'flamethrower' in n:
        return 'f'
    if t == 'projectile' or 'projectile' in e['_gdf']:
        return 'r'
    return 's' if (e.get('fireType') or '').lower() in ('single shot', 'stacked fire') or e.get('boltAction') == '1' else 'a'


def tab_of(e, name='', kind='a'):
    c, n = (e.get('weaponClass') or '').lower(), name.lower()
    if kind in 'twf' or re.search(r'ray_?gun|blundergat|staff_|wonder|idgun|shrink|microwave|freeze', n):
        return 'wonder'
    if kind == 'm':
        return 'melee'
    if e.get('isSniperWeapon') == '1' or re.search(r'sniper|(^|_)snp', n) or (e.get('adsOverlayReticle') or 'none') not in ('none', '') or any('scope' in e.get('attach%sModel%d' % (v, i), '') for v in ('View', 'World') for i in range(1, 9)):
        return 'sniper'
    if c in ('spread', 'pistol spread'):
        return 'shotgun'
    if c in ('mg', 'smg', 'pistol'):
        return {'mg': 'lmg'}.get(c, c)
    if c in ('rocketlauncher', 'grenade') or kind == 'r':
        return 'launcher'
    return 'dmr' if kind == 's' else 'ar'


def reload_of(e, clip):
    """the whole reload in 1/10 s. Shell by shell: the start (often with the first shell in it), one round for each shell, the end"""
    t = num(e, 'reloadTime') or 2.4
    if clip > 1 and (e.get('segmentedReload') == '1' or e.get('reloadStartAnim') or (e.get('reloadAnim') or '').endswith('_loop')):
        add = max(1, int(num(e, 'reloadAmmoAdd', 1)))
        t = t * math.ceil(max(0, clip - int(num(e, 'reloadStartAdd'))) / add) + (num(e, 'reloadStartTime') + num(e, 'reloadEndTime') or 1.0)
    return int(round(min(60, max(8, t * 10))))


def numbers(r):
    """-> (facts, notes). facts as data/bo3_gun_stats.json has them + the numbers of a pack row"""
    e, notes = r['e'], []
    kind = kind_of(e, r['weapon'] + ' ' + r['shown'])
    clip, res = ammo(e)
    if kind == 'm':
        clip, res = 1, 1
    elif clip < 1:
        clip, res = 1, max(res, 20)
        notes.append('BO3 gives no magazine size: 1')
    elif res < 1:
        res = clip * 6
        notes.append('BO3 gives no spare ammo: 6 magazines')
    ft = num(e, 'fireTime', .1) + (num(e, 'rechamberTime') if e.get('boltAction') == '1' else 0)
    burst = int(num(e, 'burstCount', 1))
    if 'burst' in (e.get('fireType') or '').lower() and burst > 1:
        ft = (ft * burst + num(e, 'burstDelayTime')) / burst
    rpm = int(round(min(1200, max(30, 60 / max(ft, .02)))))
    shots = min(12, max(1, int(num(e, 'shotCount', 1)))) if (e.get('weaponClass') or '').lower() in ('spread', 'pistol spread') else 1
    deg = num(e, 'hipSpreadStandMin', 2) or num(e, 'adsSpread', 2)
    spread = math.tan(math.radians(min(20, deg))) * 1000 * (1.0 if shots > 1 else .35)
    dmg = max(num(e, 'damage'), num(e, 'explosionInnerDamage'))
    f = {'kind': kind, 'tab': tab_of(e, r['weapon'] + ' ' + r['shown'], kind), 'rpm': rpm, 'clip': clip, 'reserve': res, 'reload': reload_of(e, clip),
         'pellets': shots, 'spread': int(min(75, max(25 if shots > 1 else 1, spread))), 'damage': int(min(20000, max({'r': 500, 'm': 400}.get(kind, 30), dmg)))}
    f['name'] = r['shown'] or ' '.join(x.upper() if len(x) < 4 else x.capitalize() for x in r['key'].split('_'))
    if not r['shown']:
        notes.append('BO3 has no shown name for it: made out of the file name')
    f['name'] = f['name'][:40]
    u = r.get('up')
    if u and kind != 'm':
        c, m = ammo(u)
        f.update(pap_name=(u['shown'] or f['name'] + ' +')[:40], pap_clip=c or clip, pap_reserve=m or res, can_pap=True)
        d = max(num(u, 'damage'), num(u, 'explosionInnerDamage'))
        f['pap_damage_x10'] = int(round(min(40, max(15, d / dmg * 10)))) if dmg > 0 and d > 0 else 20
    else:
        f.update(pap_name=f['name'], pap_clip=clip, pap_reserve=res, can_pap=False, pap_damage_x10=10)
        if kind != 'm':
            notes.append('BO3 has no Pack-a-Punch version')
    f['cost'] = {'wonder': 5000, 'launcher': 3000, 'lmg': 2500, 'sniper': 2000, 'ar': 1500, 'dmr': 1250, 'shotgun': 1250, 'smg': 1200, 'melee': 1500, 'pistol': 750}[f['tab']]
    return f, notes


# ------------------------------------------------------------------------------------------------ the model
def euler(p, y, r):
    """CoD angles (pitch, yaw, roll) -> matrix, x forward y left z up"""
    p, y, r = (math.radians(x) for x in (p, y, r))
    cp, sp, cy, sy, cr, sr = math.cos(p), math.sin(p), math.cos(y), math.sin(y), math.cos(r), math.sin(r)
    return np.array([[cp * cy, sr * sp * cy - cr * sy, cr * sp * cy + sr * sy], [cp * sy, sr * sp * sy + cr * cy, cr * sp * sy - sr * cy], [-sp, sr * cp, cr * cp]])


def attachments(e, view):
    v, out = 'View' if view else 'World', []
    for i in range(1, 9):
        m = e.get('attach%sModel%d' % (v, i))
        if m and m.lower() not in EMPTY and '_ads_' not in m:
            o = [num(e, 'attach%sModelOffset%s%d' % (v, k, i)) for k in ('X', 'Y', 'Z', 'Pitch', 'Yaw', 'Roll')]
            out.append((m, e.get('attach%sModelTag%d' % (v, i), '').lower(), o))
    return out


def hidden(bones, tags):
    """numbers of the bones whose parts BO3 does not show"""
    bad = {i for i, b in enumerate(bones) if b[0] in tags}
    for i, b in enumerate(bones):
        if b[1] in bad:
            bad.add(i)
    return bad


def model_parts(cast, tags):
    """-> (meshes with the hidden faces taken out, tag -> matrix in inches)"""
    import bo3_character_to_ff as CH
    bones, meshes = CH.read(cast)
    bad, out = hidden(bones, tags), []
    for m in meshes:
        f = m['f']
        if bad and 'wb' in m:
            n = len(m['vp'])
            wb = np.asarray(m['wb']).reshape(n, -1)
            wv = np.asarray(m['wv']).reshape(n, -1) if 'wv' in m else np.ones((n, wb.shape[1]))
            top = wb[np.arange(n), wv.argmax(1)]
            f = f[~np.isin(top, list(bad))[f].any(1)]
        if len(f):
            u, inv = np.unique(f, return_inverse=True)
            out.append({'vp': m['vp'][u] / 2.54, 'vn': m['vn'][u] if m.get('vn') is not None else np.zeros((len(u), 3)), 'u0': m['u0'][u], 'f': np.asarray(inv).reshape(-1, 3), 'm': m['m']})
    T = {}
    for b in bones:
        M = b[5].copy()
        M[:3, 3] /= 2.54
        T.setdefault(b[0], M)
    return out, T


def tris(meshes):
    return sum(len(m['f']) for m in meshes)


class Models:
    """gets model folders out of BO3's files: first the gun's own zone, then any other zone that has the model whole"""

    def __init__(self, out, zone, log=say, extra=()):
        self.out, self.zone, self.log, self.extra = out, zone, log, list(extra)

    def at(self, name):
        d = os.path.join(self.out, 'bo3', 'models', name)
        return d if glob.glob(os.path.join(d, '*.cast')) else None

    def get(self, names):
        names = [n for n in dict.fromkeys(names) if n]
        miss = [n for n in names if not self.at(n)]
        for z in [self.zone] + self.extra:
            if miss and z:
                graywolf(z, self.out, '--type', 'model', '--assets', ','.join('model:' + n for n in miss), '--model-format', 'cast', '--image-format', 'png')
                miss = [n for n in miss if not self.at(n)]
        if miss:
            import bo3_fetch as F
            s = F.Source()
            try:
                for n, z in s.zones(miss).items():
                    graywolf(z if os.path.isabs(z) else os.path.join(game(), z), self.out, '--type', 'model', '--assets', 'model:' + n, '--model-format', 'cast', '--image-format', 'png')
            finally:
                s.close()
        return {n: self.at(n) for n in names}


PIC = {'col': ('c', 'col', 'color', 'colour', 'd', 'diff', 'diffuse', 'albedo', 'basecolor', 'base_color', 'a'), 'nrm': ('n', 'nrm', 'normal', 'nml'), 'gloss': ('g', 'gloss', 'gls'),
       'occ': ('o', 'ao', 'occ', 'occlusion'), 'spec': ('s', 'spec', 'specular'), 'glow': ('e', 'glow', 'emissive')}


def loose_pictures(folder, mat):
    """pictures of a material in a folder that did not come from GrayWolf: the name has the material's name and ends with what it is"""
    mat = re.sub(r'^(mtl|mc|mat)_', '', mat.lower())
    out, files = {}, [p for p in glob.glob(os.path.join(folder, '**', '*.*'), recursive=True) if p.lower().endswith(('.png', '.tga', '.jpg', '.jpeg', '.bmp', '.tif', '.tiff'))]
    for p in sorted(files, key=len):
        n, up = os.path.splitext(os.path.basename(p))[0].lower(), os.path.basename(os.path.dirname(p)).lower()
        if mat not in n and mat != re.sub(r'^(mtl|mc|mat)_', '', up):
            continue
        for k, ends in PIC.items():
            if k not in out and any(re.search(r'[_\-.]%s$' % e, n) for e in ends):
                out[k] = p
        if n == mat and 'col' not in out:
            out['col'] = p
    return out


def material(src_dir, side, mat, own, tex, loose=None):
    """-> (row, refs, note) or None = see-through"""
    if loose and mat not in side.mats:
        m = loose_pictures(loose, mat)
        if not m and not G.maps(os.path.join(src_dir, 'images'), mat):
            raise Bad('no picture for the material "%s"' % mat)
        if m:
            return G.material(mat, m, own, tex)
    return G.best_material(side, mat, own, tex, CAP)


FLASH = ('tag_flash', 'tag_flash1', 'tag_muzzle')
MOVES = ('_idle', '_ads_up')                                                  # how the moves of a gun end
SCOPE = re.compile(r'scope|optic|reflex|acog|sight|holo')
FINE = 8000, 6000                                                             # a gun is never made simpler than this many triangles: (in the hands, on the wall and in the box)


def part_keep(n, part, least):
    """how much of n triangles stays: `part`, but never under `least` (the guns of mods are often simple already)"""
    return max(part, min(1.0, least / max(n, 1)))


def as_placed(mv, hands):
    """a move of a mod says "relative" to its places, but they are whole places like those of the game's own moves (12-23: the arms were twice as long and nothing was held).
    The elbow tells: in a place that is only a small change it would be near zero"""
    bind = next((b[3] for b in V.lighter(hands, 1)[0] if b[0] == 'j_elbow_ri'), None)
    c = mv[0].get('j_elbow_ri', {}).get('tx')
    if c is None or c[2] != 'relative' or bind is None or abs(c[1][0]) < abs(bind[0]) / 2:
        return mv
    return {b: {k: (x[0], x[1], 'absolute') for k, x in v.items()} for b, v in mv[0].items()}, mv[1]


def at_hip(mv, ads):
    """BO3 always shows a gun with its aiming move on top; that one only moves the whole body (tag_torso): its first picture is the place from the hip, its last one the place while aiming.
    Without it guns from other games stand too high or too far left (12-23: AMP63 and Krig 6 above the eye, PPSh left of the middle).
    -> (the idle move at the hip, [left, up] in inches from there to the aim or None)"""
    c = (ads or ({}, 0))[0].get('tag_torso')
    if not c or not all(k in c for k in ('tx', 'ty', 'tz')):
        return mv, None
    was, new = mv[0].get('tag_torso', {}), {}
    for k in ('tx', 'ty', 'tz'):
        new[k] = np.zeros(1), np.array([float(c[k][1][0]) + (float(was[k][1][0]) if k in was else 0)]), 'absolute'
    q = c.get('rq')
    if 'rq' in was or q:
        new['rq'] = was.get('rq') or (np.zeros(1), q[1][:1], 'absolute')
    go = [(float(c[k][1][-1]) - float(c[k][1][0])) / 2.54 for k in ('ty', 'tz')]
    turns = q and abs(float(np.dot(q[1][0], q[1][-1]))) < .9995                 # the script can only shift the picture, not turn it (1911): then the sight is looked for
    return ({**mv[0], 'tag_torso': new}, mv[1]), go if ads[1] and not turns and max(map(abs, go)) < 14 and any(go) else None


SPARE = 3                                                                     # inches of air around a magazine: then it is the spare one of the reload, waiting next to the picture


def no_spare(held, meshes, bones, hands):
    """the gun without a spare magazine and its bullets that hang in the air (T9's 1911). It stays when it is close to the gun or a hand, or to a piece that is.
    held = [(places, normals, uv, faces, ...)] of these meshes, hands = the same of the hands"""
    there, loose = [x[0][np.unique(x[3])] for x in hands if len(x[3])], []
    for i, (x, m) in enumerate(zip(held, meshes)):
        p, f = x[0], x[3]
        if not len(f):
            continue
        n, on = len(p), np.isin(np.arange(len(x[0])), f)
        top = np.zeros(n, int)
        if 'wb' in m:
            wb = np.asarray(m['wb']).reshape(n, -1)
            top = wb[np.arange(n), (np.asarray(m['wv']).reshape(n, -1) if 'wv' in m else np.ones(wb.shape)).argmax(1)]
        for b in np.unique(top[on]):
            q = p[(top == b) & on]
            if 'wb' in m and re.search(r'clip|mag|bullet', bones[int(b)][0]):
                loose.append((i, b, top, q))
            else:
                there.append(q)
    more = bool(there)
    while loose and more:
        near = [y for y in loose if any(((q > y[3].min(0) - SPARE) & (q < y[3].max(0) + SPARE)).all(1).any() for q in there)]
        there, more = [y[3] for y in near], bool(near)
        loose = [y for y in loose if not any(y is z for z in near)]
    out = list(held)
    for i, b, top, _q in loose:
        x = out[i]
        out[i] = x[:3] + (x[3][~(top[x[3]] == b).any(1)],) + x[4:]
    return out


def in_hands(gun, att, have, hide, mv, hands, ads=None):
    """the gun with its first-person parts in BO3's own hands, one still picture of its idle move -> ([(places in front of the eye, normals, uv, faces, material, folder)], facts).
    The same rules as bo3_weapon_pack.hands. ads = its aiming move, for its true place"""
    G0, (mv, go) = V.lighter(gun, 1), at_hip(as_placed(mv, hands), ads)
    bad = hidden(G0[0], hide)
    keep = Z.THIN[1][0][0], part_keep(sum(len(m['f']) for m in G0[1]), Z.THIN[1][0][1], FINE[0])
    ms, where = V.hold(hands, gun, mv, 0, None, keep)
    first = len(ms) - len(V.lighter(gun, keep[1])[1])

    def seen(got, bones, meshes, bad):                                          # without the parts BO3 hides
        out = []
        for x, m in zip(got, meshes):
            f = x[3]
            if bad and 'wb' in m and len(f):
                n = len(m['vp'].reshape(-1, 3))
                wb = np.asarray(m['wb']).reshape(n, -1)
                wv = np.asarray(m['wv']).reshape(n, -1) if 'wv' in m else np.ones(wb.shape)
                f = f[~np.isin(wb[np.arange(n), wv.argmax(1)], list(bad))[f].any(1)]
            out.append(x[:3] + (f,) + x[4:])
        return out
    gb, gm = V.lighter(gun, keep[1])
    held = seen(ms[first:], gb, gm, bad)
    root = where['tag_weapon_right']
    A = V.posed(gb, mv[0], 0, root, skip=(gb[0][0],) if gb[0][0] in ('tag_weapon', 'tag_weapon_right') else ())
    T = {}
    for b, M in zip(gb, A):
        T.setdefault(b[0], M)
    held = no_spare(held, gm, gb, ms[:first])
    body = A[0] @ np.linalg.inv(gb[0][5])                                       # the gun's own middle
    for m, tag, o in att:
        M = np.eye(4)
        M[:3, :3], M[:3, 3] = euler(*o[3:]), np.array(o[:3]) * 2.54
        M = (T[tag] if tag in T else body) @ M
        ab, _m = V.lighter(have[m], 1)
        k = part_keep(sum(len(x['f']) for x in _m), Z.THIN[1][0][1], FINE[0] / 4)
        ab, am = V.lighter(have[m], k)
        P = V.posed(ab, {}, 0, M)
        held += seen([(p / 2.54, n, u, f, mat, have[m]) for p, n, u, f, mat in V.bent(ab, am, P)], ab, am, hidden(ab, hide))
        for b, Q in zip(ab, P):
            T.setdefault(b[0], Q)
    hand = root[:3, 3] / 2.54                                                    # shells and spare parts BO3 puts far out of sight (Blundergat: 79 inches up) are not part of the picture
    held = [x[:3] + (x[3][(np.linalg.norm(x[0][x[3]] - hand, axis=-1) < 60).all(1)],) + x[4:] if len(x[3]) else x for x in held]
    if not sum(len(x[3]) for x in held):
        raise C.BadInput('nothing of the gun is left')
    fl = next((T[n][:3, 3] / 2.54 for n in FLASH if n in T), None)
    aim = None
    if go and not any(SCOPE.search(a[0]) for a in att):                         # BO3's own way to the aim
        aim = [round(float(x * W.WIDE), 1) for x in go]
    elif root[0, 0] >= .97:                                                     # held straight forward: over its middle line the highest point is the sight (bo3_weapon_pack.aim_of). A scope has no view
        # of its own in BO7: over it, not into it
        p = np.concatenate([x[0][np.unique(x[3])] for x in held if len(x[3])])
        d = abs(p[:, 1] - hand[1])
        if (d < .35).any():                                                     # a broad gun (Z-6) goes lower: not more than an inch of it may stand next to the middle of the screen
            aim = [round(float(-hand[1] * W.WIDE), 1), round(float(-max(p[d < .35, 2].max(), p[d < 2.5, 2].max() - 1) * W.WIDE), 1)]
    out = []
    for p, n, u, f, mat, d in ms[:first] + held:
        p = p * (1, W.WIDE, W.WIDE)
        f = f[(p[f][..., 0] > W.NEAR).any(1)] if len(f) else f                  # what is nearer to the eye is never seen
        if len(f):
            q, inv = np.unique(f, return_inverse=True)
            out.append((p[q], n[q], u[q], np.asarray(inv).reshape(-1, 3), mat, d))
    return out, {'view_muzzle': [round(float(x), 1) for x in fl * (1, W.WIDE, W.WIDE)] if fl is not None else None, 'aim': aim}


def view_text(key, kind, x):
    """what bw_rg_view gets after the short name: no extra pictures, the muzzle (forward, right, down), the colour of its light, how far it goes while aiming (left, up in 1/10)"""
    q, am = x.get('view_muzzle') or [24, -4, -5], [0, 0] if kind == 'm' else x.get('aim') or [0, 0]
    return '- - - %d %d %d %s %d %d' % (round(q[0]), round(-q[1]), round(-q[2]), W.LIGHT.get(key, 'y'), round(am[0] * 10), round(am[1] * 10))


def hands_model(pl):
    """BO3's own hands; exported once"""
    import prop_match as P
    d = os.path.join(P.GW_OUT, 'bo3_models', 'bo3', 'models', V.HANDS)
    return d if glob.glob(os.path.join(d, '*.cast')) else Models(pl.root + '/models_src/_hands', None).get([V.HANDS])[V.HANDS]


def moves(r, pl):
    """-> [the .cast of the gun's own idle move or None, the one of its aiming move or None]"""
    want = [r['e'].get('idleAnim'), r['e'].get('adsUpAnim')]
    if r.get('folder'):
        l = sorted(glob.glob(os.path.join(r['folder'], '**', '*.cast'), recursive=True), key=len)
        n = [os.path.splitext(os.path.basename(p))[0].lower() for p in l]
        return [next((p for p, x in zip(l, n) if a and x == a.lower()), None) or next((p for p, x in zip(l, n) if x.endswith(end)), None) for a, end in zip(want, MOVES)]
    if not want[0]:
        return [None, None]
    out, src = pl.root + '/anims_src/' + r['zone'], None
    at = lambda a: os.path.join(out, 'bo3', 'anims', a + '.cast')
    miss = [a for a in want if a and not os.path.isfile(at(a))]
    if miss:
        graywolf(r['path'], out, '--assets', ','.join('anim:' + a for a in miss), '--anim-format', 'cast')
    got = []
    try:
        for a in want:
            p = at(a) if a and os.path.isfile(at(a)) else None
            if a and not p:                                                     # a mod may use a move of the game itself
                import bo3_fetch as F
                src = src or F.Source()
                try:
                    p = src.move(a)
                except F.NotFound:
                    pass
            got.append(p)
    finally:
        if src:
            src.close()
    return got


def build_model(r, out, get, hide, loose=None, log=say, move=None, hands=None):
    """the gun with everything that is on it -> facts. Writes <out>/gun.cast, materials.json, textures. With its moves (see moves()) and the folder of BO3's hands also
    <out>/view.cast = the gun in the hands"""
    e, notes = r['e'], []
    wm, vm = (e.get('worldModel') or ''), (e.get('gunModel') or '')
    world, view = attachments(e, False), attachments(e, True)
    have = get([m for m in (wm, vm) if m.lower() not in EMPTY] + [a[0] for a in world + view])
    opt = {}
    for k, m, att in (('world', wm, world), ('view', vm, view)):
        if have.get(m):
            parts, T = model_parts(W.cast_of(have[m]), hide)
            opt[k] = [(m, parts, np.eye(4))], T, att
    if not opt:
        raise Bad('its model (%s) is in none of the files on this PC' % (wm or vm))
    use = 'world' if 'world' in opt else 'view'
    if use == 'world' and 'view' in opt:                                       # the one seen from near is the finer one, when all that belongs on it is there
        a, b = (tris(opt[k][0][0][1]) for k in ('world', 'view'))
        if a < 12 or (b > a * 1.2 and all(have.get(x[0]) for x in view)):
            use = 'view'
    parts, T, att = opt[use]
    T = dict(T)
    scope, missing = None, []
    for m, tag, o in att:
        d = have.get(m)
        if not d:
            missing.append(m)
            continue
        sub, t2 = model_parts(W.cast_of(d), hide)
        M = np.eye(4)
        M[:3, :3], M[:3, 3] = euler(*o[3:]), o[:3]
        if tag and tag in T:
            M = T[tag] @ M
        elif tag and tag not in ('tag_weapon', 'tag_origin', 'j_gun'):
            notes.append('%s: its place %s is not on the model, put at the middle' % (m, tag))
        parts.append((m, sub, M))
        for k, v in t2.items():
            T.setdefault(k, M @ v)
        if SCOPE.search(m):
            q = [(M[:3, :3] @ x['vp'].T).T + M[:3, 3] for x in sub]
            if q:
                q = np.concatenate(q)
                scope = float((q[:, 2].min() + q[:, 2].max()) / 2)
    if missing:
        notes.append('not found, left out: ' + ', '.join(missing))
    tex = os.path.join(out, 'textures')
    os.makedirs(tex, exist_ok=True)
    rows, refs, sides = {}, {}, {}

    def surfaces(meshes):
        """[(places, normals, uv, faces, material, folder)] -> (surfaces for the linker with our materials, lowest corner, highest corner)"""
        surfs, lo, hi = [], np.full(3, 1e9), np.full(3, -1e9)
        for pos, nrm, uv, fa, mat, d in meshes:
            side, mat = sides.setdefault(d, G.Side(d)), mat or 'none'
            own = 'bwog_' + hashlib.sha1((mat + '|' + ((side.mats.get(mat) or {}).get('albedo') or {}).get('path', '')).encode()).hexdigest()[:6] + '_' + re.sub(r'[^a-z0-9_]+', '_', mat.lower())[-34:]
            if own not in rows:
                q = material(d, side, mat, own, tex, loose if d != hands else None)
                rows[own] = None if q is None else q[0]
                if q is None:
                    notes.append(mat + ': see-through, left out')
                else:
                    refs[own] = q[1]
                    if q[2]:
                        notes.append(q[2])
            if rows[own] is None:
                continue
            pos, nrm = np.asarray(pos, np.float32), np.asarray(nrm, np.float32)
            faces, _n = C.orient_faces(pos, nrm, fa)
            lo, hi = np.minimum(lo, pos.min(0)), np.maximum(hi, pos.max(0))
            for old, f in C.split_surface(len(pos), faces):
                surfs.append((pos[old], nrm[old], np.asarray(uv)[old].astype(np.float32), f, own))
        return surfs, lo, hi
    body = [((M[:3, :3] @ x['vp'].T).T + M[:3, 3], (M[:3, :3] @ x['vn'].T).T, x['u0'], x['f'], x['m'], have[m]) for m, meshes, M in parts for x in meshes]
    surfs, lo, hi = surfaces(body)
    if not surfs:
        raise Bad('its model has nothing solid to show')
    size = hi - lo
    if size.max() > 120 or size.max() < 2:
        raise Bad('its model is %.0f inches long: that is not a gun' % size.max())
    if size[0] < size[1] * .9 and size[0] < size[2] * .9:
        notes.append('the model does not lie along its barrel line, check the picture')
    held, hold, why = [], None, ''
    if not move or not move[0] or not hands:
        why = 'its first-person move is not there'
    elif not have.get(vm):
        why = 'its first-person model is not there'
    else:
        try:
            ms, hold = in_hands(have[vm], [a for a in view if have.get(a[0])], have, hide, V.curves(move[0]), hands, V.curves(move[1]) if move[1] else None)
            held, a, b = surfaces(ms)
            if not held:
                hold, why = None, 'nothing solid to show'
            else:
                hold.update(size_of(held), radius=float(np.linalg.norm(np.maximum(abs(a), abs(b)))))
                lost = [a[0] for a in view if not have.get(a[0])]
                if lost:
                    notes.append('in the hands without: ' + ', '.join(lost))
        except (KeyError, ValueError, IndexError, np.linalg.LinAlgError) as x:
            held, hold, why = [], None, 'its hold could not be read, %s' % (str(x)[:120] or type(x).__name__)
    if not hold:
        notes.append('no hands (%s)' % why)
    used = sorted({s[4] for s in surfs + held})
    W.lighter([rows[k] for k in used])
    name = W.model_name(r['key'])
    C.write_cast(os.path.join(out, 'gun.cast'), name, surfs, {k: refs[k] for k in sorted({s[4] for s in surfs})})
    if hold:
        C.write_cast(os.path.join(out, 'view.cast'), W.view_name(r['key']), held, {k: refs[k] for k in sorted({s[4] for s in held})})
    keep = {os.path.normcase(os.path.abspath(v['path'])) for k in used for v in rows[k].values() if isinstance(v, dict) and 'path' in v}
    for p in glob.glob(os.path.join(tex, '*')):
        if os.path.normcase(os.path.abspath(p)) not in keep:
            os.remove(p)
    for k in used:                                                            # the folder may move: names only
        for v in rows[k].values():
            if isinstance(v, dict) and 'path' in v:
                v['path'] = 'textures/' + os.path.basename(v['path'])
    save(os.path.join(out, 'materials.json'), {'materials': [rows[k] for k in used]})

    def tag(*names):
        return next((T[n][:3, 3] for n in names if n in T), None)
    fl = tag(*FLASH)
    si = tag('tag_sights_on', 'tag_sights_up', 'tag_ads', 'tag_aim')
    return {**({'hold': hold, 'poses': [''], 'view_muzzle': hold['view_muzzle'], 'aim': None if r.get('kind') == 'm' else hold['aim'], 'view_tris': hold['tris']} if hold else {}),
            'model': name, 'bo3': wm if use == 'world' else vm, 'which': use, 'shown': None, 'parts': [m for m, _x, _M in parts], 'magazine': None,
            'muzzle': [round(float(x), 1) for x in (fl if fl is not None else (hi[0], 0, hi[2] - 1))], 'sight': round(float(scope if scope is not None else si[2] if si is not None else hi[2]), 1),
            'size': [round(float(x), 1) for x in size], 'back': round(float(lo[0]), 1), 'mid': round(float((lo[0] + hi[0]) / 2), 1), **size_of(surfs),
            'radius': float(np.linalg.norm(np.maximum(abs(lo), abs(hi))))}, notes


def size_of(surfs):
    return {'tris': int(sum(len(s[3]) for s in surfs)), 'surfaces': len(surfs), 'verts': int(sum(len(s[0]) for s in surfs))}


def thinner(out, model):
    """a gun with hands is seen as bw_g_ only on walls and in the box: fewer triangles there, as the guns of the maps (bo3_zone_merge.THIN)"""
    keep = part_keep(model['tris'], Z.THIN[0], FINE[1])
    if keep >= 1:
        return
    c, mats = out + '/gun.cast', {m['name']: m for m in load(out + '/materials.json')['materials']}
    ms = [V.fewer({**m, 'u0': np.asarray(m['u0'])}, keep) for m in C.read_cast(c)['meshes']]
    surfs = [(np.reshape(m['vp'], (-1, 3)), np.reshape(m['vn'], (-1, 3)), np.reshape(m['u0'], (-1, 2)), np.reshape(m['f'], (-1, 3)), m['m']) for m in ms]
    C.write_cast(c, model['model'], surfs, {s[4]: {k: mats[s[4]][k]['path'] for k in ('albedo', 'normal') if k in mats[s[4]]} for s in surfs})
    model.update(size_of(surfs))


# ------------------------------------------------------------------------------------------------ the sounds
COMMON = ('zm_common', 'zm_levelcommon', 'mp_common', 'core_common', 'cp_common')
QUIET = re.compile(r'tail|decay|reverb|dist|flux|futz|trig_?pull|rattle|low_ammo|silenc|suppress|_rear|underwater|empty|dry_?fire|_npc|_ads$|pap_first')


def alias_table(path, zid, pl):
    """sound name -> [[files], next name], of one zone"""
    st = os.stat(path)
    p, stamp = '%s/_snd_%s.json' % (pl.scan, zid), [st.st_size, int(st.st_mtime)]
    j = load(p)
    if j and j['stamp'] == stamp:
        return j['t']
    tmp, t = pl.scan + '/_tmp_snd_' + zid, {}
    shutil.rmtree(tmp, ignore_errors=True)
    try:
        d = graywolf(path, tmp, '--type', 'sound', '--name-filter', 'zz_no_such_sound', '--audio-format', 'wav', '--sound-aliases', 'on')
        for q in glob.glob(os.path.join(d, 'sounds', '*.csv')):
            with open(q, encoding='utf-8', errors='replace', newline='') as f:
                for x in csv.DictReader(f):
                    if x.get('Name') and x.get('FileSpec'):
                        a = t.setdefault(x['Name'].lower(), [[], (x.get('Secondary') or '').lower()])
                        s = os.path.splitext(x['FileSpec'].lower().replace('/', B))[0]
                        if s not in a[0] and len(a[0]) < 6:
                            a[0].append(s)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    save(p, {'stamp': stamp, 't': t})
    return t


class Sounds:
    def __init__(self, r, lib, pl):
        self.pl, self.lib = pl, lib
        ids = [r['zone']] + ['stock_' + c for c in COMMON]
        self.z = [lib.by_id[i] for i in dict.fromkeys(ids) if i in lib.by_id]
        self.t = [(z, alias_table(z['path'], z['id'], pl)) for z in self.z]

    def row(self, name):
        for z, t in self.t:
            if name and name.lower() in t:
                return z, t[name.lower()]

    def shot(self, names):
        """the files of one shot: the first sound that exists and the layers behind it (not the echo far away)"""
        for n in names:
            x, out, seen = self.row(n), [], set()
            nm = (n or '').lower()
            while x and nm not in seen and len(out) < 4:
                seen.add(nm)
                z, (files, nxt) = x
                f = files[0]
                if (not out or not (QUIET.search(nm) or QUIET.search(f))) and (z, f) not in out:
                    out.append((z, f))
                nm = nxt
                x = self.row(nxt)
            if out:
                return out
        return []

    def files(self, want):
        """[(zone, file)] -> paths of the wav files (or None), kept and used again"""
        base = self.pl.root + '/sounds_src'

        def at(f, ids):
            for z in ids:
                for x in (f, 'all' + B + f, re.sub(r'^all\\', '', f)):
                    for p in glob.glob(glob.escape('%s/%s/bo3/sounds/%s' % (base, z, x.replace(B, '/'))) + '.*'):
                        return p
        want = [(z['id'], f) for z, f in want]
        order = list(dict.fromkeys([z for z, _f in want] + [z['id'] for z in self.z]))
        for i, z in enumerate(order):                                     # the zone that names the sound first; a mod may use a sound file of the game
            l = [f for a, f in dict.fromkeys(want) if not at(f, order) and (a == z or i)]
            if l:
                graywolf(self.lib.by_id[z]['path'], base + '/' + z, '--type', 'sound', '--name-filter', ','.join({f.rsplit(B, 1)[-1]: 1 for f in l}), '--audio-format', 'wav')
        return [at(f, [z] + order) for z, f in want]


def notes_of(cast):
    """the sound marks of a move: [(seconds, name)]"""
    with open(cast, 'rb') as f:
        d = f.read()
    sz = {'b': 1, 'h': 2, 'i': 4, 'l': 8, 'f': 4, 'd': 8, '2v': 8, '3v': 12, '4v': 16}
    out, fps = [], [30.0]

    def node(p):
        _id, size, _h, np_, nk = struct.unpack_from('<IIQII', d, p)
        q, pr = p + 24, {}
        for _ in range(np_):
            t, nl, c = struct.unpack_from('<2sHI', d, q)
            t = t.rstrip(b'\0').decode()
            q += 8
            n = d[q:q + nl].decode('utf-8', 'replace')
            q += nl
            if t == 's':
                e = d.index(b'\0', q)
                pr[n], q = d[q:e].decode('utf-8', 'replace'), e + 1
            else:
                if t in 'bhi' and n == 'kb':
                    pr[n] = np.frombuffer(d, {'b': 'u1', 'h': '<u2', 'i': '<u4'}[t], c, q)
                elif n == 'fr' and t == 'f':
                    fps[0] = struct.unpack_from('<f', d, q)[0] or 30.0
                q += sz[t] * c
        if 'n' in pr and 'kb' in pr and 'nn' not in pr:
            out.extend((int(k), pr['n']) for k in pr['kb'])
        for _ in range(nk):
            q = node(q)
        return p + size
    node(16)
    return sorted((k / fps[0], n) for k, n in out)


def reload_sounds(r, snd, zone, log=say):
    """[(seconds, zone, file)]: every sound of BO3's own reload move at its own moment"""
    e = r['e']
    anims = [e[k] for k in ('reloadAnim', 'reloadAnimRight', 'reloadEmptyAnim', 'reloadStartAnim') if e.get(k)]
    if not anims:
        return []
    out = snd.pl.root + '/anims_src/' + r['zone']
    for a in anims:
        p = os.path.join(out, 'bo3', 'anims', a + '.cast')
        for z in [zone] + [x['path'] for x in snd.z[1:]]:
            if not os.path.isfile(p):
                graywolf(z, out, '--assets', 'anim:' + a, '--anim-format', 'cast')
        if not os.path.isfile(p):
            continue
        l, last = [], {}
        for t, n in notes_of(p):
            n = re.sub(r'^(sndnt|sound|snd)[#:= ]+', '', n.strip(), flags=re.I)
            x = snd.row(n)
            if x and t < 4.2 and t - last.get(n, -1) > .05:
                last[n] = t
                l.append((t, x[0], x[1][0][0]))
        if l:
            return l[:16]
    return []


def mix(exe, parts, to, length):
    """[(seconds, wav)] -> one ogg as Kronos reads it"""
    a = [exe, '-v', 'error', '-y']
    for _t, p in parts:
        a += ['-i', p]
    f = ''.join('[%d:a]aresample=48000,aformat=channel_layouts=mono,adelay=%d:all=1[a%d];' % (i, int(t * 1000), i) for i, (t, _p) in enumerate(parts))
    f += ''.join('[a%d]' % i for i in range(len(parts))) + 'amix=inputs=%d:normalize=0:duration=longest' % len(parts)
    f += ',loudnorm=I=-15:TP=-1.5:LRA=11,atrim=0:%.2f,afade=t=out:st=%.2f:d=0.2,aresample=48000[o]' % (length, length - .2)
    subprocess.run(a + ['-filter_complex', f, '-map', '[o]', '-c:a', 'libopus', '-b:a', '96k', '-frame_duration', '20', to], check=True, creationflags=NOWIN)


SHOT = ('fireSoundPlayer', 'fireBurstSoundPlayer', 'startFireSoundPlayer', 'loopFireSoundPlayer', 'killcamStartFireSoundPlayer', 'holdFireSoundPlayer', 'fireSound', 'loopFireSound')


def build_sounds(r, facts, lib, pl, out, log=say):
    """-> {'f': [files], 'r': [...]}, notes. Writes f.ogg and r.ogg"""
    e, done, notes, exe = r['e'], {}, [], GS.ffmpeg()
    snd = Sounds(r, lib, pl)
    names = [e.get(k) for k in SHOT if e.get(k)]
    if facts['kind'] == 'm':
        names += [x.get(k) for x in (e, r['shared']) for k in ('meleeSwipeSoundPlayer', 'meleeWhooshPlayer') if x.get(k)]
    want = snd.shot(names)
    src = [p for p in snd.files(want) if p] if want else []
    if src:
        short = facts['kind'] in 'af' and facts['rpm'] > 350
        GS.ogg(exe, src, os.path.join(out, 'f.ogg'), False, .45 if short else 2.0)
        done['f'] = [f for _z, f in want]
    else:
        notes.append('no shot sound was found (%s)' % (names[0] if names else 'its weapon file names none'))
    if facts['kind'] != 'm':
        l = reload_sounds(r, snd, r['path'])
        w = [(t, p) for (t, _z, _f), p in zip(l, snd.files([(z, f) for _t, z, f in l])) if p] if l else []
        if w:
            mix(exe, w, os.path.join(out, 'r.ogg'), min(4.5, w[-1][0] + 1.0))
            done['r'] = [f for _t, _z, f in l]
        else:
            notes.append('no reload sound was found')
    return done, notes


# ------------------------------------------------------------------------------------------------ one gun
def hide_tags(e):
    return {x.lower() for x in re.split(r'(?:\\r|\\n|[\r\n\s])+', e.get('hideTags', '')) if x}


def whole(r, pl):
    """the row with everything of its weapon file, also when the list was made from an old scan"""
    if r.get('folder') or r.get('scan', SCAN) >= SCAN:
        return r
    j = scan_zone({'id': r['zone'], 'path': r['path']}, pl, whole=True)
    e = j['weapons'].get(r['weapon'])
    return {**r, 'e': e, 'shared': j['weapons'].get(e.get('sharedWeaponSounds') or '', {}), 'scan': SCAN} if e else r


def make_gun(r, lib, pl, log=say, again=False):
    """everything of one gun -> its folder. Bad = why not; what was there before stays then"""
    done = pl.gun(r['key'])
    old = load(done + '/gun.json')
    st = [r['weapon'], os.path.normcase(r['path']), os.path.getmtime(r['path']) if os.path.isfile(r['path']) else 0, MADE]
    if old and old.get('stamp') == st and not again and os.path.isfile(done + '/gun.cast'):
        return old
    out = done + '.new'
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out)
    try:
        r = whole(r, pl)
        facts, notes = numbers(r)
        src, r, lost = r.get('folder'), {**r, 'kind': facts['kind']}, ''
        try:
            move = moves(r, pl)
            hands = hands_model(pl) if move[0] else None
        except (Bad, RuntimeError, OSError, ValueError) as x:
            move, hands, lost = None, None, str(x)[:160]
            log('  %s: no hands (%s)' % (r['key'], lost))
        if src:
            model, n = build_model(r, out, lambda names: {m: folder_model(src, m) for m in names}, hide_tags(r['e']), src, log, move, hands)
        else:
            m = Models(pl.root + '/models_src/' + r['zone'], r['path'], log)
            model, n = build_model(r, out, m.get, hide_tags(r['e']), None, log, move, hands)
        notes += ['no hands (%s)' % lost if lost and x.startswith('no hands (') else x for x in n]
        model['shown'] = facts['name']
        tex = {m['name']: np.asarray(I.Image.open(os.path.join(out, m['albedo']['path'])).convert('RGB'), np.float32) / 255 for m in load(out + '/materials.json')['materials']}
        I.render(out + '/gun.cast', tex).save(out + '/icon.png')
        hold = model.pop('hold', None)
        if hold:
            thinner(out, model)
        snd, n = folder_sounds(r, facts, out) if src else build_sounds(r, facts, lib, pl, out, log)
        notes += n
    except Bad:
        shutil.rmtree(out, ignore_errors=True)
        raise
    except (C.BadInput, OSError, RuntimeError, subprocess.SubprocessError, ValueError, KeyError, IndexError, struct.error) as x:
        shutil.rmtree(out, ignore_errors=True)
        raise Bad('its files could not be read (%s: %s)' % (type(x).__name__, str(x)[:160]))
    j = {'format': FORMAT, 'stamp': st, 'key': r['key'], 'weapon': r['weapon'], 'from': r['title'], 'source': r['source'], 'group': r['group'], 'facts': facts, 'model': model, 'sounds': snd, 'notes': notes}
    if old and (old.get('facts') or {}).get('view'):                          # the pack that is there has its hands still: its line stays until build_zone makes a new pack
        facts['view'] = old['facts']['view']
    if hold:                                                                  # facts['view'] comes when the hands are really in a pack (build_zone)
        j['hold'] = {**hold, 'view': view_text(r['key'], facts['kind'], model)}
    save(out + '/gun.json', j)
    try:
        shutil.rmtree(done + '.old', ignore_errors=True)
        if os.path.isdir(done):
            os.rename(done, done + '.old')
        os.rename(out, done)
    except OSError as x:
        if not os.path.isdir(done) and os.path.isdir(done + '.old'):
            os.rename(done + '.old', done)
        shutil.rmtree(out, ignore_errors=True)
        raise Bad('its folder is in use (%s)' % str(x)[:120])
    shutil.rmtree(done + '.old', ignore_errors=True)
    return j


def renew(key, pl, log=say, again=False):
    """a gun that was converted before the hands came (12-23) -> made again from the same file, with its old short name. again = also a new one. Bad = it stays as it is"""
    j = load(pl.gun(key) + '/gun.json')
    if not j:
        raise Bad('The files of %s are gone. Convert it again.' % key)
    if (j.get('stamp') or [0])[-1] == MADE and not again:
        return j
    weapon, path = j['stamp'][0], j['stamp'][1]
    if j.get('source') == 'folder':
        if not os.path.isdir(path):
            raise Bad('the folder it came from is not there any more')
        r, lib = folder_gun(path), None
    else:
        import types
        l = zones()
        z = next((z for z in l if os.path.normcase(z['path']) == path), None)
        if not z:
            raise Bad('the file it came from is not there any more')
        lib = types.SimpleNamespace(by_id={x['id']: x for x in l})
        r = next((r for r in gun_rows([(z, scan_zone(z, pl, whole=True))], stock_texts(pl))[0] if r['weapon'] == weapon), None)
        if not r:
            raise Bad('it is not in its file any more')
    log('%s is made again%s' % (j['facts']['name'], '' if again else ', now with hands'))
    return make_gun({**r, 'key': key}, lib, pl, log, again)


# ------------------------------------------------------------------------------------------------ a folder with the gun's files
MAG = re.compile(r'(_|^)(mag|clip|magazine|ammo)(_|$|\d)')
PART = re.compile(r'(_|^)(scope|optic|stock|barrel|sight|grip|bolt|mag|clip|magazine)(_|$|\d)')


def folder_model(folder, name):
    for p in sorted(glob.glob(os.path.join(folder, '**', '*.cast'), recursive=True), key=lambda p: ('_LOD0' not in p, len(p))):
        if re.sub(r'(_LOD\d+)?\.cast$', '', os.path.basename(p), flags=re.I).lower() == name.lower():
            return os.path.dirname(p) if len(glob.glob(os.path.join(os.path.dirname(p), '*.cast'))) == 1 else one_model(p)
    return None


def one_model(p):
    """several models in one folder: this one gets a folder of its own (the pictures stay found by name)"""
    import tempfile
    d = os.path.join(tempfile.gettempdir(), 'bw_own_gun', hashlib.sha1(os.path.abspath(p).encode()).hexdigest()[:10])
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    shutil.copy2(p, d)
    for q in glob.glob(glob.escape(os.path.splitext(p)[0]) + '.materials.json'):
        j = load(q, {'materials': []})
        s = json.dumps(j)
        for rel in set(re.findall(r'"path": "([^"]+)"', s)):
            a = os.path.normpath(os.path.join(os.path.dirname(p), json.loads('"%s"' % rel)))
            s = s.replace('"path": "%s"' % rel, '"path": %s' % json.dumps(os.path.relpath(a, d) if a[:1].lower() == d[:1].lower() else a))
        save(os.path.join(d, os.path.basename(q)), json.loads(s))
    return d


def folder_gun(folder):
    """a row for a folder with models (.cast), pictures, sounds and, if it is there, the weapon file (.gdt) or gun.json"""
    folder = os.path.abspath(folder)
    casts = sorted(p for p in glob.glob(os.path.join(folder, '**', '*.cast'), recursive=True) if not p.lower().endswith(tuple(m + '.cast' for m in MOVES)))       # those are moves, not models
    if not casts:
        other = {os.path.splitext(p)[1].lower() for p in glob.glob(os.path.join(folder, '**', '*.*'), recursive=True)} & {'.obj', '.fbx', '.glb', '.semodel', '.xmodel_bin', '.xmodel_export', '.blend', '.ma'}
        raise Bad('This folder has no .cast model%s. Export the gun as Cast (GrayWolf, Greyhound or Blender with the Cast add-on) and try again.' % (' (only %s)' % ', '.join(sorted(other)) if other else ''))
    title = os.path.basename(folder)
    key = re.sub(r'[^a-z0-9]+', '_', title.lower()).strip('_')[:28] or 'gun'
    if key in {k for p in W.PACKS.values() for k in p}:
        key = 'c_' + key
    w = {}
    for p in glob.glob(os.path.join(folder, '**', '*.gdt'), recursive=True):
        w.update({n: e for n, e in gdt(p).items() if e['_gdf'] != 'sharedweaponsounds.gdf'})
    names = [re.sub(r'(_LOD\d+)?\.cast$', '', os.path.basename(p), flags=re.I) for p in casts]
    main = [n for n in w if not UP.search(n) and (w[n].get('worldModel') in names or w[n].get('gunModel') in names)]
    row = {'weapon': title, 'zone': 'folder', 'path': folder, 'folder': folder, 'source': 'folder', 'group': title, 'title': title, 'key': key, 'base': key, 'dual': False, 'pack': None, 'also': [], 'shared': {},
           'class': '', 'models': []}
    if main:
        n = main[0]
        e = w[n]
        row.update(weapon=n, shown=plain(e.get('displayName', '')), e=e)
        up = [x for x in w if UP.search(x) and base_of(UP.sub('', x)) == base_of(n)]
        if up:
            row['up'] = {**w[up[0]], 'weapon': up[0], 'shown': plain(w[up[0]].get('displayName', ''))}
    else:
        j = load(os.path.join(folder, 'gun.json'), {}) or {}
        body = [(os.path.getsize(p), n) for p, n in zip(casts, names) if not PART.search(n.lower())] or [(os.path.getsize(p), n) for p, n in zip(casts, names)]
        m = next((n for _s, n in sorted(body, reverse=True) if re.search(r'_world|^wm_', n.lower())), max(body)[1])
        t = (title + ' ' + m).lower()
        cls = j.get('class') or next((c for c, p in (('smg', r'smg|mp5|mp40|uzi|mac'), ('pistol', r'pistol|revolver|magnum|1911'), ('spread', r'shotgun|spas|ksg'), ('mg', r'lmg|_mg|minigun'), ('melee', r'sword|knife|saber|axe|bat\b'),
                                                     ('rocketlauncher', r'rocket|launcher|rpg')) if re.search(p, t)), 'rifle')
        base = {'rifle': (30, .1, 130), 'smg': (30, .08, 100), 'pistol': (12, .13, 90), 'spread': (8, .4, 120), 'mg': (100, .1, 150), 'melee': (1, .6, 1000), 'rocketlauncher': (1, 1.5, 2000)}.get(cls, (30, .1, 130))
        e = {'_gdf': 'bulletweapon.gdf', 'weaponClass': cls, 'weaponType': 'melee' if cls == 'melee' else 'projectile' if cls == 'rocketlauncher' else 'bullet', 'worldModel': m, 'fireType': j.get('fire', 'Single Shot' if cls in ('pistol', 'spread') else 'Full Auto'),
             'fireTime': str(60 / float(j['rpm']) if j.get('rpm') else base[1]), 'clipSize': str(j.get('clip', base[0])), 'maxAmmo': str(j.get('reserve', base[0] * 8)), 'damage': str(j.get('damage', base[2])),
             'shotCount': '8' if cls == 'spread' else '1', 'reloadTime': str(j.get('reload', 2.4)), 'hipSpreadStandMin': '2'}
        mag = next((n for n in names if MAG.search(n.lower()) and n != m), None)
        if mag:
            e.update(attachWorldModel5=mag, attachWorldModelTag5=j.get('magazine_tag', 'tag_clip'))
        row.update(shown=plain(j.get('name') or title.replace('_', ' ')), e=e, guessed=not j)
    return row


def folder_sounds(r, facts, out):
    files = {p: os.path.splitext(os.path.relpath(p, r['folder']))[0].replace('/', B).lower() for p in glob.glob(os.path.join(r['folder'], '**', '*.*'), recursive=True) if p.lower().endswith(('.wav', '.ogg', '.flac', '.mp3', '.opus'))}
    done, notes, exe = {}, [], GS.ffmpeg() if files else None
    by = {B + n: p for p, n in files.items()}
    s = GS.shot(list(by))
    if s:
        GS.ogg(exe, [by[s]], out + '/f.ogg', False, .45 if facts['kind'] in 'af' and facts['rpm'] > 350 else 2.0)
        done['f'] = [s]
    else:
        notes.append('no shot sound in the folder (its name must have fire or shot in it)')
    l = [n for w in ('mag_?out', 'mag_?in', 'bolt|charge|slide|cock') for n in sorted(by) if re.search(w, n)][:4] or [n for n in sorted(by) if 'reload' in n][:1]
    if l and facts['kind'] != 'm':
        mix(exe, [(i * .7, by[n]) for i, n in enumerate(l)], out + '/r.ogg', min(4.5, len(l) * .7 + .8 if len(l) > 1 else 3.0))
        done['r'] = l
    elif facts['kind'] != 'm':
        notes.append('no reload sound in the folder')
    if r.get('guessed'):
        notes.append('no weapon file in the folder: ammo, speed and damage are usual ones for its kind (write gun.json to change them)')
    return done, notes


# ------------------------------------------------------------------------------------------------ the picked guns
def picks(pl):
    j = load(pl.picked) or {}
    return {'format': FORMAT, 'guns': j.get('guns', {}), 'zones': j.get('zones', {}), 'tabs': j.get('tabs', {})}


def add(what, pl=None, lib=None, log=say, again=False):
    """-> the gun's row in picked.json"""
    pl = pl or Place()
    if os.path.isdir(what):
        r = folder_gun(what)
    else:
        lib = lib or Library(pl, log)
        r = lib.find(what)
    p = picks(pl)
    if r['pack']:
        pack = next(k for k, g in W.PACKS.items() if r['pack'] in g)
        if r['pack'] not in W.facts_of(pl.ff):
            raise Bad('%s is one of the 87 guns of the old packs, but its pack is not built here. Run: py -3.12 tools\\bo3_weapon_pack.py build %s' % (r['shown'] or r['key'], pack))
        p['guns'][r['key']] = {'weapon': r['weapon'], 'from': r['title'], 'name': W.PACKS[pack][r['pack']][1], 'pack': pack}
        save(pl.picked, p)
        log('%s: already made, it comes with the pack "%s" (%d guns)' % (p['guns'][r['key']]['name'], pack, len(W.PACKS[pack])))
        return p['guns'][r['key']]
    try:
        j = make_gun(r, lib, pl, log, again)
    except Bad as e:
        raise Bad('%s is not added: %s.' % (r['shown'] or r['weapon'], str(e).rstrip('.')))
    p = picks(pl)
    p['guns'][r['key']] = {'weapon': r['weapon'], 'from': r['title'], 'name': j['facts']['name'], 'notes': j['notes']}
    save(pl.picked, p)
    log('%s (%s) from %s: %s, %d / %d, %d triangles, sounds: %s%s' % (j['facts']['name'], r['key'], r['title'], dict(CP.CATS)[j['facts']['tab']].lower(), j['facts']['clip'], j['facts']['reserve'], j['model']['tris'],
                                                                   ' + '.join({'f': 'shot', 'r': 'reload'}[k] for k in j['sounds']) or 'none', '' if not j['notes'] else '\n    ' + '\n    '.join(j['notes'])))
    return p['guns'][r['key']]


def drop(key, pl=None):
    pl = pl or Place()
    p = picks(pl)
    k = key if key in p['guns'] else next((k for k, g in p['guns'].items() if g['name'].lower() == key.lower()), None)
    if not k:
        raise Bad('"%s" is not one of your guns. You have: %s' % (key, ', '.join(p['guns']) or 'none'))
    del p['guns'][k]
    save(pl.picked, p)
    return k


def move(key, tab, pl=None):
    pl = pl or Place()
    p = picks(pl)
    if key not in p['guns']:
        raise Bad('"%s" is not one of your guns. You have: %s' % (key, ', '.join(p['guns']) or 'none'))
    if tab != 'none' and tab not in dict(CP.CATS):
        raise Bad('No such tab: %s. Tabs: %s none' % (tab, ' '.join(c for c, _n in CP.CATS)))
    p['tabs'][key] = tab
    save(pl.picked, p)


# ------------------------------------------------------------------------------------------------ zones
def gun_mpx(d):
    r = {}
    for m in load(d + '/materials.json')['materials']:
        for v in m.values():
            if isinstance(v, dict) and 'path' in v:
                p = os.path.join(d, v['path'])
                with I.Image.open(p) as im:
                    im.load()                                                   # half a picture shows only here
                    r[(os.path.basename(p), os.path.getsize(p))] = im.size[0] * im.size[1] / 1e6
    return r


def gun_files(d):
    """the pictures of a gun, see gun_mpx(). Bad = a file of it is missing or broken"""
    try:
        if not load(d + '/gun.json')['model']:
            raise KeyError('model')
        C.read_cast(d + '/gun.cast')
        return gun_mpx(d)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError, SyntaxError, struct.error) as e:       # SyntaxError: Pillow's word for a broken PNG
        raise Bad('its files are not whole (%s)' % (os.path.basename(getattr(e, 'filename', None) or '') or str(e)[:80] or type(e).__name__))


class NotTaken(RuntimeError):
    """BO7's linker said no. full = the pack is too full, guns = whose fault it is (empty: it does not say), why = its own sentence, log = the file with all its words,
    part = what it does not take: 'gun', 'hands' (only the model in the hands, the gun itself may be fine) or '' (it does not say)"""

    def __init__(self, text, guns=(), full=False, log='', part=''):
        super().__init__(text)
        self.guns, self.full, self.log, self.part, self.why = list(guns), full, log, part, words(text)


def words(text):
    """the linker's own sentence out of everything it wrote"""
    m = re.findall(r'\[([A-Z0-9_]{4,})\]\s*([^\r\n]*)', str(text))
    if m:
        return ('%s (%s)' % (m[-1][1].strip(), m[-1][0]) if m[-1][1].strip() else m[-1][0])[:240]
    l = [x.strip() for x in str(text).splitlines() if x.strip()]
    return l[-1][-240:] if l else 'it gave no reason'


def build_zone(no, keys, pl, log=say, light=Z.LIGHT, bare=()):
    """the guns' folders -> <ff>/bw_own_guns_<no> (mod.ff + guns.json): bw_g_<gun> and, where its hold is known, bw_v_<gun> = the gun in BO3's hands. NotTaken = the linker said no.
    light = how much every material shines by itself (bo3_zone_merge.shines: without it guns are dark in our maps). bo3_zone_merge.merge makes the light itself: give it light=0. bare = guns that go in without their hands"""
    folder = 'bw_own_guns_' + no
    C.check_folder_name(folder)
    work = os.path.join(pl.ff, '_work_' + folder)
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work)
    rows, infos, facts, same, notes, whose, views, parts, now = {}, [], {}, {}, [], {}, {}, {}, ['gun']

    def one(k):
        d = pl.gun(k)
        j = load(d + '/gun.json')
        names, now[0] = {}, 'gun'
        body = {m['m'] for m in C.read_cast(d + '/gun.cast')['meshes']}
        for m in load(d + '/materials.json')['materials']:
            if k in bare and m['name'] not in body:                             # only the hands have it
                continue
            with open(os.path.join(d, m['albedo']['path']), 'rb') as f:
                h = m['name'] + hashlib.sha1(f.read()).hexdigest()
            if h not in same:
                own = folder + '_' + m['name'][5:]
                while own in rows:
                    own += 'x'
                same[h] = own
                rows[own] = {**{a: ({**v, 'path': os.path.abspath(os.path.join(d, v['path']))} if isinstance(v, dict) and 'path' in v else v) for a, v in m.items()}, 'name': own}
            names[m['name']] = same[h]
            whose.setdefault(same[h], set()).add(k)
            parts.setdefault(same[h], set()).add('gun' if m['name'] in body else 'hands')

        def put(cast_in, name, source, x):
            cast = os.path.join(work, name + '.cast')
            ms = C.read_cast(cast_in)['meshes']
            C.write_cast(cast, name, [(m['vp'], m['vn'], m['u0'], m['f'], names[m['m']]) for m in ms],
                         {names[m['m']]: {s: rows[names[m['m']]][s]['path'] for s in ('albedo', 'normal') if s in rows[names[m['m']]]} for m in ms})
            infos.append({'name': name, 'source': source, 'cast': cast, 'radius': x['radius'], 'placement': None, 'surfaces': x['surfaces'], 'verts': x['verts'], 'tris': x['tris'], 'turned': 0})
        x = j['model']
        put(d + '/gun.cast', W.model_name(k), x['bo3'], x)
        if k not in bare and j.get('hold') and os.path.isfile(d + '/view.cast'):
            now[0] = 'hands'
            put(d + '/view.cast', W.view_name(k), x['bo3'] + ' in the hands', j['hold'])
            views[k] = j['hold']['view']
        facts[k] = x if k in views else {a: v for a, v in x.items() if a not in ('poses', 'view_muzzle', 'view_tris', 'aim')}
        notes.extend('%s: %s' % (k, n) for n in j['notes'])
    for k in keys:
        try:
            one(k)
        except (C.BadInput, OSError, ValueError, KeyError, TypeError, IndexError) as e:
            shutil.rmtree(work, ignore_errors=True)
            raise NotTaken('its files are not whole (%s: %s)' % (type(e).__name__, str(e)[:160]), [k], part=now[0])
    side, lit = os.path.join(work, 'materials.json'), set()
    l = [rows[k] for k in sorted(rows)]
    if light:
        lit = Z.shines(l, work, light)
    with open(side, 'w', encoding='utf-8') as f:
        json.dump({'materials': l}, f, indent=1)
    log('%s: %d guns, %d of them in hands, %d materials -> the linker' % (folder, len(keys), len(views), len(rows)))
    zone, lk, build, was = 'kmod_' + folder, C.linker_exe(), os.path.join(work, 'build'), C.MATERIAL_PATCH
    if lit:
        C.MATERIAL_PATCH = C.glow_strength(.01, lambda n: n in lit)              # the same strength as bo3_zone_merge.merge
    try:
        ff, _p = C.linker_build(lk, C.linker_profile(lk), zone, side, infos, build, log)
    except RuntimeError as e:
        kept = keep_log(build + '/linker.log', folder, pl)
        at = re.match(r'p0[1-9]_[a-z]+(?:_(\d{3}))? failed \(exit', str(e))
        if not at or re.search(r'IO_ERROR|out ?of ?memory|not enough (space|memory)|access .{0,40}denied', str(e), re.I):
            raise                                                               # not a word about the guns: the build is not allowed now, the lock, the disk
        who, part = set(), ''
        if at[1] and 0 < int(at[1]) <= len(infos):
            n = infos[int(at[1]) - 1]['name']
            who, part = {n[5:]}, 'hands' if n.startswith('bw_v_') else 'gun'
        else:
            n = next((n for n in sorted(whose, key=len, reverse=True) if n in str(e)), None)
            if n:
                who, part = whose[n], 'gun' if 'gun' in parts[n] else 'hands'
        shutil.rmtree(build, ignore_errors=True)
        raise NotTaken(str(e), sorted(who) if len(who) == 1 or part == 'hands' else keys if len(keys) == 1 else (), too_big(e), kept, part) from e
    finally:
        C.MATERIAL_PATCH = was
    mod, _g = C.write_mod(pl.ff, folder, ff, zone, infos, {'gsc': 'none', 'name': 'Own BO3 guns %s' % no, 'author': 'Blackwing', 'source_label': "the owner's BO3 install and mods (GrayWolf)"}, notes, log=log)
    save(os.path.join(mod, 'guns.json'), facts)
    j = load(os.path.join(mod, 'custom_ff_maker.json'), {}) or {}
    save(os.path.join(mod, 'custom_ff_maker.json'), {**j, 'light': light, 'hands': sorted(views)})
    for k in keys:                                                            # the Armory writes the bw_rg_view line from this
        g = pl.gun(k) + '/gun.json'
        j = load(g)
        j['facts'].pop('view', None)
        if k in views:
            j['facts']['view'] = views[k]
        save(g, j)
    shutil.copyfile(os.path.join(build, 'linker.log'), os.path.join(pl.ff, folder + '.linker.log'))
    shutil.rmtree(work, ignore_errors=True)
    return mod


def keep_log(p, folder, pl):
    """the linker's words of a try that failed, kept in _own_guns/failed_builds -> the file ('' = it wrote nothing)"""
    if not os.path.isfile(p):
        return ''
    d, i = pl.root + '/failed_builds', 1
    os.makedirs(d, exist_ok=True)
    while True:
        to = '%s/%s_%s_%02d.log' % (d, time.strftime('%Y%m%d_%H%M%S'), folder, i)
        if not os.path.exists(to):
            shutil.copyfile(p, to)
            return to
        i += 1


def stamp_of(keys, pl):
    h = hashlib.sha1(b'packed %d;' % PACKED)
    for k in sorted(keys):
        for p in sorted(glob.glob(pl.gun(k) + '/textures/*')) + [pl.gun(k) + '/' + n for n in ('gun.cast', 'materials.json', 'view.cast') if n != 'view.cast' or os.path.isfile(pl.gun(k) + '/' + n)]:
            try:
                s = os.stat(p)
                h.update(('%s %d %d;' % (os.path.basename(p), s.st_size, int(s.st_mtime))).encode())
            except OSError:                                                     # a gun with a file that is gone has a stamp too: another one than before
                h.update(('%s gone;' % os.path.basename(p)).encode())
    return h.hexdigest()


def too_big(e):
    """the pack is full. Only the linker's own word for that: its other "exceeds" and "size" errors are about one bad gun"""
    return 'ZONE_SIZE_INVALID' in str(e) or 'Zone size is inconsistent or exceeds the limit' in str(e)


def finished(no, p, pl):
    """is this pack there, whole and from this version of the tool with exactly these guns?"""
    x = p['zones'].get(no) or {}
    return bool(x.get('guns')) and x.get('stamp') == stamp_of(x['guns'], pl) and on_disk(no, pl)


def on_disk(no, pl):
    return os.path.isfile('%s/bw_own_guns_%s/mod.ff' % (pl.ff, no))


def linker_ready():
    """stops before the long work when the build may not run at all (its own words)"""
    lk = C.linker_exe()
    C._require_linker_authorization(lk, C.linker_profile(lk))


def build_packs(key=None, pl=None, log=say):
    """converted guns -> finished packs. key = the gun that was asked for: only its pack is built (other waiting guns come along while there is room); None = all that are not in a finished pack.
    A finished pack is never opened again for a new gun. A gun the linker does not take or whose files are broken is named, left out and remembered; the others go on.
    When the linker does not take only its hands, it goes in without them.
    -> {'pack': folder of the asked gun, 'built': [folders], 'left_out': {gun: why}, 'waiting': [guns in no pack at all], 'old': [guns in an older pack that is still there: Build makes it new],
        'no_hands': {gun that was built without hands: why}}
    Bad = the asked gun is in no finished pack, with the reason. Other errors (build not allowed now, the lock) come out as they are"""
    pl = pl or Place()
    p = picks(pl)
    if key and p['guns'].get(key, {}).get('pack'):
        raise Bad('%s is one of the 87 guns, it comes with the pack "%s".' % (p['guns'][key]['name'], p['guns'][key]['pack']))
    if key:
        j = load(pl.gun(key) + '/gun.json')
        if not j or not os.path.isfile(pl.gun(key) + '/gun.cast'):
            raise Bad('The files of %s are gone. Convert it again.' % p['guns'].get(key, {}).get('name', key))
        if key not in p['guns']:
            p['guns'][key] = {'weapon': j['weapon'], 'from': j['from'], 'name': j['facts']['name'], 'notes': j['notes']}
    own = [k for k, g in p['guns'].items() if not g.get('pack') and os.path.isfile(pl.gun(k) + '/gun.json')]
    if not own:
        raise Bad('You have no converted gun yet. Pick one in Convert first.')
    r, name = {'pack': None, 'built': [], 'left_out': {}, 'waiting': [], 'old': [], 'no_hands': {}}, lambda k: p['guns'][k]['name']
    pics, stale, bare = {}, {}, {}                                              # gun -> its pictures (None: broken) / why it is still the old one / why it goes in without hands

    def ready(no):
        return finished(no, p, pl) and all(k in own for k in p['zones'][no]['guns'])

    def bad(k, why, kept=''):
        r['left_out'][k] = why
        p['guns'][k]['bad'] = {'why': why, 'stamp': stamp_of([k], pl), 'log': kept}
        save(pl.picked, p)
        log('%s is left out: %s' % (name(k), why))

    def fresh(k):
        """a gun from before the hands came is made again first, and one with broken files too -> its pictures, None = it cannot go into a pack"""
        if k in pics:
            return pics[k]
        why = ''
        try:
            pics[k] = gun_files(pl.gun(k))
        except Bad as e:
            pics[k], why = None, str(e)
        try:
            j = renew(k, pl, log, pics[k] is None)
            p['guns'][k].update(name=j['facts']['name'], notes=j['notes'])
            pics[k] = gun_files(pl.gun(k))
        except (RuntimeError, OSError, ValueError, KeyError, TypeError, IndexError) as e:       # Bad is a ValueError
            stale[k] = str(e)[:200].rstrip('.')
            if pics[k] is None:
                bad(k, '%s, and making it again did not work: %s' % (why, stale[k]) if why else stale[k])
            else:
                log('%s stays as it was converted: %s' % (name(k), stale[k]))
        return pics[k]

    def no_hands(k):
        """why this gun is in the pack without hands, '' = it has them"""
        j = load(pl.gun(k) + '/gun.json') or {}
        if k in bare:
            return bare[k]
        if j.get('hold') and os.path.isfile(pl.gun(k) + '/view.cast'):
            return ''
        if k in stale:
            return 'it could not be made again with hands: ' + stale[k]
        if j.get('hold'):
            return 'the file with its hands is gone, convert it again'
        return next((n[10:-1] for n in j.get('notes') or [] if n.startswith('no hands (')), 'its files have no hold for the hands')

    def pack(no, want):
        """tries until the linker takes what is left -> the folder or None. The first gun is the one that matters, the others come along while there is room"""
        keys, size = [], {}
        for k in want:
            q = fresh(k)
            if q is None:
                if k == key:
                    return None
            elif not keys or sum({**size, **q}.values()) <= ZONE_MPX:
                keys, size = keys + [k], {**size, **q}
        while keys:
            log('Building pack %s: %s' % (no, ', '.join(map(name, keys))))
            s = stamp_of(keys, pl)
            try:
                build_zone(no, keys, pl, log, bare=[k for k in keys if k in bare])
            except NotTaken as e:
                out = e.guns or keys
                off = [k for k in out if e.part != 'gun' and not no_hands(k)]
                if e.full and len(keys) > 1:
                    out, keys = keys[len(keys) * 3 // 4:], keys[:len(keys) * 3 // 4]
                    log('Pack %s is too full: %s have to wait for another one' % (no, ', '.join(map(name, out))))
                elif not e.guns and len(keys) > 1:
                    log('The linker does not say which gun it is (%s). Next try: only %s' % (e.why, name(keys[0])))
                    keys = keys[:1]
                elif off:                                                       # the gun itself may be fine
                    for k in off:
                        bare[k] = 'with hands it is too big for a pack' if e.full else ("BO7's linker does not take %s: " % ('its hands' if e.part else 'it with hands') if e.log else 'its hands: ') + e.why
                        log('%s goes in without hands: %s' % (name(k), bare[k]))
                else:
                    for k in out:
                        bad(k, 'it is too big for a pack of its own' if e.full else "BO7's linker does not take it: " + e.why if e.log else e.why, e.log)
                    if key and key in out:
                        return None
                    keys = [k for k in keys if k not in out]
                continue
            p['zones'][no] = {'guns': keys, 'stamp': s}
            for k in keys:
                p['guns'][k].pop('bad', None)
            save(pl.picked, p)
            r['built'].append('bw_own_guns_' + no)
            r['no_hands'].update({k: w for k in keys for w in [no_hands(k)] if w})
            return 'bw_own_guns_' + no

    def waiting():
        inn = {k for no in p['zones'] if on_disk(no, pl) for k in p['zones'][no]['guns']}
        return [k for k in own if k not in inn and k not in r['left_out']]

    def answer():
        r['waiting'] = waiting()
        r['old'] = [k for no in sorted(p['zones'], key=int) if on_disk(no, pl) and not finished(no, p, pl) for k in p['zones'][no]['guns'] if k in own and k not in r['left_out']]
        return r

    def good(k):                                                                # a gun that failed before only tries again when it was asked for or converted anew
        return p['guns'][k].get('bad', {}).get('stamp') != stamp_of([k], pl)

    def new_no():
        disk = [int(m[1]) for m in (re.fullmatch(r'bw_own_guns_(\d+)', os.path.basename(d)) for d in glob.glob(pl.ff + '/bw_own_guns_*')) if m]
        return str(max([int(x) for x in p['zones']] + disk + [0]) + 1)

    def home(k):
        return next((no for no in sorted(p['zones'], key=int) if k in p['zones'][no]['guns']), None)
    if key:
        no = home(key)
        if no and ready(no):
            save(pl.picked, p)
            r['pack'] = 'bw_own_guns_' + no
        else:
            linker_ready()
            old = {k for x in p['zones'].values() for k in x['guns']}           # guns of an old pack stay with it until that one is built again
            mates = [k for k in p['zones'][no]['guns'] if k in own and k != key] if no else []
            r['pack'] = pack(no or new_no(), [key] + (mates if no else [k for k in waiting() if k != key and k not in old and good(k)]))
        if not r['pack']:
            raise Bad('%s is not built: %s%s' % (name(key), r['left_out'].get(key, 'it did not fit').rstrip('.') + '.', ' All its words: ' + p['guns'][key]['bad']['log'] if p['guns'][key].get('bad', {}).get('log') else ''))
        return answer()
    for no in sorted(p['zones'], key=int):
        if not ready(no):
            if not pics:
                linker_ready()
            l = [k for k in p['zones'][no]['guns'] if k in own]
            if not l or not pack(no, l):
                p['zones'].pop(no)
                save(pl.picked, p)
    while True:
        l = [k for k in waiting() if good(k)]
        if not l:
            break
        if not pics:
            linker_ready()
        pack(new_no(), l)
    return answer()


# ------------------------------------------------------------------------------------------------ scripts, sounds, class page
class Joined:
    """the pack, stats and class page modules see the own guns as one more pack, for as long as this is open"""

    def __init__(self, pl, own, packs, names):
        self.pl, self.own, self.packs, self.names = pl, own, packs, names

    def __enter__(self):
        self.old = dict(W.PACKS), W.facts_of, W.sounds_of, W.names_of, S.read, dict(CP.START)
        facts, real, snd = {}, dict(self.old[4]()), {}
        for p in self.packs:
            facts.update(load('%s/bw_guns_%s/guns.json' % (self.pl.ff, p), {}))
        old_snd = {k: v for k, v in self.old[2](self.pl.ff).items() if k in facts}
        W.PACKS['own'] = {}
        for k, j in self.own.items():
            f = j['facts']
            W.PACKS['own'][k] = (j['model']['bo3'], f['name'], f['kind'], f['rpm'], f['clip'], f['reserve'], f['reload'], f['pellets'], f['spread'], f['damage'])
            facts[k], real[k], snd[k] = j['model'], f, ''.join(sorted(j['sounds']))
            CP.START[f['tab']] = CP.START[f['tab']] + ' ' + k
        W.facts_of = lambda out: facts
        W.sounds_of = lambda out: {k: v for k, v in ((k, ''.join(c for c in v if k + '_' + c in self.names)) for k, v in {**old_snd, **snd}.items()) if v}
        W.names_of = lambda out: self.names
        S.read = lambda *a: real
        return facts

    def __exit__(self, *a):
        packs, W.facts_of, W.sounds_of, W.names_of, S.read, start = self.old
        W.PACKS.clear(); W.PACKS.update(packs)
        CP.START.clear(); CP.START.update(start)


def sound_set(pl, own, packs, data=None, log=say):
    """every sound under a name BO7 has. -> ({'sw_e11_f': name}, silent guns). Two guns with the same sound share one name"""
    data = data or N.DATA
    src, seen = {}, {}
    for k, j in own.items():
        for part in j['sounds']:
            src['%s_%s' % (k, part)] = '%s/%s.ogg' % (pl.gun(k), part)
    for k, p in src.items():
        with open(p, 'rb') as f:
            seen.setdefault(hashlib.sha1(f.read()).hexdigest(), []).append(k)
    heads = {l[0]: l for l in seen.values()}
    mine = N.give(OWNER, sorted(heads, key=N.order), data)
    names = {k: mine[h] for h, l in heads.items() if h in mine for k in l}
    files = {mine[h]: src[h] for h in heads if h in mine}
    stock = {}
    for p in packs:                                                       # the guns of the old packs get what is left
        for k in load('%s/bw_guns_%s/guns.json' % (pl.ff, p), {}):
            for q in glob.glob('%s/_gun_sounds/bw_guns/bw_gs_%s_?.ogg' % (pl.ff, k)):
                stock['%s_%s' % (k, q[-5])] = q
    g = N.give('guns', sorted(stock, key=N.order), data) if stock else {}
    names.update(g)
    files.update({n: stock[k] for k, n in g.items()})
    d = pl.ready + '/bw_guns'
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    for n, p in files.items():
        shutil.copyfile(p, '%s/%s.ogg' % (d, n))
    return names, sorted({k[:-2] for k in src if k not in names and k.endswith('_f')} | {k for k, j in own.items() if 'f' not in j['sounds']})


def box_script(own, to):
    with open(os.path.join(HERE, 'own_weapon_template.gsc'), encoding='utf-8') as f:
        t = f.read()
    assert t.count('//GUNS') == 1
    rows = ['    bw_og_add("%s", "%s", %d, %s);' % (k, j['facts']['name'], j['facts']['cost'], ('%d' % round(j['model']['mid'])) if round(j['model']['mid']) > 0 else 'level.bw_og_z - %d' % -round(j['model']['mid']) if round(j['model']['mid']) < 0 else 'level.bw_og_z')
            for k, j in own.items()]
    with open(to, 'w', encoding='utf-8', newline='\n') as f:
        f.write(t.replace('//GUNS', '\n'.join(rows)))


def check_script(p):
    """-> the checker's verdict; Bad when BO7 would refuse the script"""
    import gsc_port_core as P
    r = P.check(p)
    v = P.verdict(r)
    if not v.startswith('SHOULD LINK'):
        raise Bad('the script %s is not right (%s): %s' % (os.path.basename(p), v, P.report(r)[:400]))
    return v


def make(pl=None, log=say, data=None, zones_too=True):
    """the picked guns -> everything that goes into BO7, in <ff>/_own_guns/ready"""
    pl = pl or Place()
    p = picks(pl)
    own = {k: load(pl.gun(k) + '/gun.json') for k, g in p['guns'].items() if not g.get('pack')}
    lost = [k for k, j in own.items() if not j]
    if lost:
        raise Bad('These guns have no files any more, add them again: ' + ', '.join(lost))
    packs = sorted({g['pack'] for g in p['guns'].values() if g.get('pack')})
    if not own and not packs:
        raise Bad('No gun is picked. First: add "<gun>"')
    for k, t in p['tabs'].items():
        if k in own and t != 'none':
            own[k]['facts']['tab'] = t
    left = {}
    if own and zones_too:
        gone = [z for z, x in p['zones'].items() if not any(k in own for k in x['guns'])]      # packs of guns that were dropped
        try:
            left = build_packs(None, pl, log)['left_out']
        except Bad:
            raise
        except (RuntimeError, OSError, C.BadInput) as e:                        # no permission, the lock, the disk
            raise Bad('Building stopped: %s' % e)
        p = picks(pl)
        for z in gone:
            shutil.rmtree('%s/bw_own_guns_%s' % (pl.ff, z), ignore_errors=True)
        inn = {k for z in p['zones'] if finished(z, p, pl) for k in p['zones'][z]['guns']}
        for k in [k for k in own if k not in inn]:                             # never in the script or the class page without its model
            left.setdefault(k, (p['guns'][k].get('bad') or {}).get('why', 'it is in no pack'))
        own = {k: load(pl.gun(k) + '/gun.json') for k in own if k in inn}
        for k, t in p['tabs'].items():
            if k in own and t != 'none':
                own[k]['facts']['tab'] = t
        if not own and not packs:
            raise Bad('No gun could be built. ' + ' '.join('%s: %s.' % (p['guns'][k]['name'], str(w).rstrip('.')) for k, w in left.items()))
    plan = p['zones']
    names, silent = sound_set(pl, own, packs, data, log)
    icons = pl.ready + '/_icons'
    shutil.rmtree(icons, ignore_errors=True)
    os.makedirs(icons)
    for k in own:
        if p['tabs'].get(k) != 'none':
            shutil.copyfile(pl.gun(k) + '/icon.png', '%s/bw_gi_%s.png' % (icons, k))
    for q in packs:
        for k in W.PACKS[q]:
            if os.path.isfile('%s/bw_gi_%s.png' % (CP.ICONS, k)):
                shutil.copyfile('%s/bw_gi_%s.png' % (CP.ICONS, k), '%s/bw_gi_%s.png' % (icons, k))
    with Joined(pl, own, packs, names):
        page, rs = CP.make(pl.ready, icons, pl.ff)
        script = CP.make_script(pl.ready, pl.ff)
    if own:
        box_script(own, script + '/scripts/zm_blackwing_ownguns.gsc')
    for q in sorted(glob.glob(script + '/scripts/*.gsc')):
        log('%s: %s' % (os.path.basename(q), check_script(q)))
    mods = [page, script] + ['%s/bw_own_guns_%s' % (pl.ff, z) for z in sorted(plan, key=int)] + ['%s/bw_guns_%s' % (pl.ff, q) for q in packs]
    if os.path.isdir(HUD):
        mods.append(HUD)
    r = {'format': FORMAT, 'made': time.strftime('%Y-%m-%d %H:%M'), 'mods': mods, 'sounds': pl.ready + '/bw_guns', 'guns': {k: {'name': j['facts']['name'], 'tab': j['facts']['tab'] if p['tabs'].get(k) != 'none' else 'none',
         'sounds': ''.join(c for c in 'fr' if '%s_%s' % (k, c) in names)} for k, j in own.items()}, 'packs': packs, 'class_page': len(rs), 'silent': silent, 'left_out': left, 'tested_in_game': False}
    save(pl.ready + '/ready.json', r)
    log('%d own guns in %d zone(s)%s. Ready for the live test.' % (len(own), len(plan), ' + packs ' + ', '.join(packs) if packs else ''))
    if left:
        log('Left out: ' + '; '.join('%s (%s)' % (p['guns'][k]['name'], w) for k, w in left.items()))
    if silent:
        log('No shot sound in BO7 (no file in BO3, or BO7\'s borrowed sound names are used up): ' + ', '.join(silent))
    return r


# ------------------------------------------------------------------------------------------------ into BO7
def targets(kronos=None):
    mods = (kronos.replace(B, '/').rstrip('/') + '/mods') if kronos else CP.MODS
    return mods, os.path.dirname(mods) + '/Assets/Audio'


def closed():
    if CP.bo7_running():
        raise Bad('BO7 is running. Close it first, then try again.')


def same(a, b):
    f = lambda d: sorted((os.path.relpath(p, d), os.path.getsize(p), C.sha256_file(p)) for p in glob.glob(d + '/**/*', recursive=True) if os.path.isfile(p))
    return os.path.isdir(b) and f(a) == f(b)


def install(pl=None, kronos=None, backups=None, log=say):
    """everything of `make` into BO7 (kronos = ...\\cod25\\kronos). What was there goes to the backups and comes back with remove"""
    pl, backups = pl or Place(), backups or CP.BACKUPS
    r = load(pl.ready + '/ready.json')
    if not r:
        raise Bad('Nothing is made yet. First: make')
    closed()
    mods, audio = targets(kronos)
    if not os.path.isdir(mods):
        raise Bad('No Kronos mods folder at ' + mods)
    if not os.path.isdir(mods + '/stock_mod_zones'):
        raise Bad('The mod "stock_mod_zones" is not installed. Without it BO7 does not load own models.')
    todo = [(d, mods) for d in r['mods']] + ([(r['sounds'], audio)] if os.path.isdir(r['sounds']) and os.listdir(r['sounds']) else [])
    gone = [d for d, _t in todo if not os.path.isdir(d)]
    if gone:
        raise Bad('Missing: %s. Run make again.' % ', '.join(gone))
    need = sum(os.path.getsize(p) for d, _t in todo for p in glob.glob(d + '/**/*', recursive=True) if os.path.isfile(p))
    if shutil.disk_usage(mods).free < need + (200 << 20):
        raise Bad('BO7\'s drive has too little room: %d MB needed, %d MB free.' % ((need >> 20) + 200, shutil.disk_usage(mods).free >> 20))
    rec = load(pl.root + '/installed.json', {}) or {}
    key = os.path.normcase(os.path.abspath(mods))
    now = rec.setdefault(key, {})
    for d in [x for x in now if os.path.basename(x).startswith('bw_own_guns_') and os.path.basename(x) not in {os.path.basename(a) for a, _t in todo}]:
        take_back(d, now, backups)                                         # a zone that is not used any more
    for d, t in todo:
        os.makedirs(t, exist_ok=True)
        to = t + '/' + os.path.basename(d.rstrip('/'))
        if same(d, to):
            now.setdefault(to, {'was': None, 'kept': True})
            continue
        _to, old = CP.put(d, t, backups)
        if to not in now:
            now[to] = {'was': old}
        save(pl.root + '/installed.json', rec)
        log('in: ' + to)
    save(pl.root + '/installed.json', rec)
    for d, _t in todo[:-1]:
        try:
            if not C.mod_enabled(os.path.dirname(os.path.dirname(mods)), os.path.basename(d)):
                log('switched off in the Library, switch it on: ' + os.path.basename(d))
        except (OSError, ValueError, KeyError, AttributeError):
            pass
    return sorted(now)


def take_back(to, now, backups):
    x = now.pop(to)
    if x.get('kept'):                                                      # it was there before us
        return None
    if os.path.isdir(to):
        b = os.path.join(backups, 'own_guns_removed_' + time.strftime('%Y%m%d_%H%M%S'))
        os.makedirs(b, exist_ok=True)
        shutil.move(to, os.path.join(b, os.path.basename(to)))
    if x.get('was') and os.path.isdir(x['was']):
        shutil.copytree(x['was'], to)
    return to


def remove(pl=None, kronos=None, backups=None, log=say):
    pl, backups = pl or Place(), backups or CP.BACKUPS
    closed()
    mods, _a = targets(kronos)
    rec = load(pl.root + '/installed.json', {}) or {}
    now = rec.get(os.path.normcase(os.path.abspath(mods)), {})
    if not now:
        raise Bad('The own guns are not installed there.')
    out = []
    for to in list(now):
        if take_back(to, now, backups):
            out.append(to)
            log('out: ' + to)
        save(pl.root + '/installed.json', rec)
    return out


def status(pl=None, kronos=None):
    pl = pl or Place()
    p, r = picks(pl), load(pl.ready + '/ready.json')
    rec = (load(pl.root + '/installed.json', {}) or {}).get(os.path.normcase(os.path.abspath(targets(kronos)[0])), {})
    made = set(r['guns']) | {k for k, g in p['guns'].items() if g.get('pack') in r['packs']} if r else set()
    return {'picked': p['guns'], 'zones': {'bw_own_guns_' + z: x['guns'] for z, x in p['zones'].items()}, 'made': r['made'] if r else None, 'not_made_yet': sorted(set(p['guns']) - made),
            'silent': r['silent'] if r else [], 'installed': sorted(rec), 'sound_names_free': len(N.load()['good']) - sum(len(m) for m in N.load().get('used', {}).values())}


# ------------------------------------------------------------------------------------------------ table
def coverage(pl=None, lib=None, really=False, log=say, to=DATA):
    pl = pl or Place()
    lib = lib or Library(pl, log)
    built, p, rows = W.facts_of(pl.ff), picks(pl), []
    for i, r in enumerate(lib.guns, 1):
        x = {'key': r['key'], 'name': r['shown'], 'weapon': r['weapon'], 'source': r['source'], 'from': r['title'], 'also_in': sorted(r['also'])}
        if r['pack']:
            x.update(state='ready' if r['pack'] in built else 'needs its pack built', how='one of the 87 guns of the old packs')
            rows.append(x)
            continue
        j = load(pl.gun(r['key']) + '/gun.json')
        err = None
        if really and not (j and j.get('format')):
            try:
                j = make_gun(r, lib, pl, log)
                log('%d/%d %s: made' % (i, len(lib.guns), r['key']))
            except Bad as e:
                err = str(e)
                log('%d/%d %s: %s' % (i, len(lib.guns), r['key'], err))
        if j:
            x.update(name=j['facts']['name'], state='ready', tab=j['facts']['tab'], clip=j['facts']['clip'], reserve=j['facts']['reserve'], pap=j['facts']['can_pap'], triangles=j['model']['tris'], sounds=sorted(j['sounds']), notes=j['notes'],
                     how='in a zone' if r['key'] in p['guns'] else 'model, picture, numbers and sounds are made; "copy" puts it into a zone')
            if 'f' not in j['sounds']:
                x['needs'] = 'a shot sound'
        else:
            x.update(state='needs: ' + (err or 'not tried yet'))
        rows.append(x)
    n = collections.Counter((x['source'], x['state'].split(':')[0]) for x in rows)
    out = {'format': 'blackwing_weapons_one_button/1', 'made': time.strftime('%Y-%m-%d %H:%M'), 'tested_in_game': 'only the 87 old pack guns were live tested before; the others are ready for the live test', 'counts': {'%s, %s' % k: v for k, v in sorted(n.items())},
           'left_out': dict(lib.why), 'unread_files': lib.unread, 'sound_names': {'good': len(N.load()['good']), 'note': 'BO7 plays only names it has: one per different sound; more guns than that are silent'}, 'guns': rows}
    save(os.path.join(to, 'weapons_one_button_coverage.json'), out)
    L = ['# Guns that can be copied into BO7 with one button', '', 'Made %s by `tools/own_weapon.py coverage`. "ready" = model, picture, name, ammo and sounds are made from BO3\'s own files. It does not mean tested in BO7.' % out['made'], '',
         '| Where | State | Guns |', '|---|---|---|'] + ['| %s | %s | %d |' % (a, b, v) for (a, b), v in sorted(n.items())] + ['', 'Left out: ' + '; '.join('%s: %d' % kv for kv in lib.why.items()) + '.', '']
    for src, head in (('mods', 'Mods and usermaps'), ('stock', 'Black Ops 3 itself')):
        L += ['## ' + head, '', '| Gun | Short name | From | Tab | Ammo | State |', '|---|---|---|---|---|---|']
        for x in rows:
            if x['source'] == src:
                L.append('| %s | %s | %s | %s | %s | %s |' % (x['name'] or '-', x['key'], x['from'][:40], x.get('tab', '-'), '%s / %s' % (x['clip'], x['reserve']) if 'clip' in x else '-', x['state'] + (', needs ' + x['needs'] if 'needs' in x else '')))
        L.append('')
    with open(os.path.join(to, 'weapons_one_button_coverage.md'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(L))
    return out


def main(a=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd', choices=('list', 'add', 'make', 'copy', 'drop', 'move', 'status', 'scan', 'install', 'remove', 'coverage'))
    ap.add_argument('what', nargs='*')
    ap.add_argument('--source', choices=('stock', 'mods', 'all'), default='all')
    ap.add_argument('--again', action='store_true', help='make it new, also if it is there')
    ap.add_argument('--try', dest='really', action='store_true')
    ap.add_argument('--kronos', help='another kronos folder (...\\cod25\\kronos)')
    o = ap.parse_args(a)
    low_priority()
    pl = Place()
    try:
        if o.cmd in ('list', 'scan'):
            lib, t = Library(pl, again=o.again), ' '.join(o.what).lower()
            p = picks(pl)['guns']
            for r in lib.guns:
                if (o.source == 'all' or r['source'] == o.source) and (not t or t in (r['shown'] + ' ' + r['weapon'] + ' ' + r['title'] + ' ' + r['key']).lower()):
                    say('%-26s %-28s %-9s %s%s' % (r['key'], r['shown'] or '-', r['class'], r['title'][:40], '   <- yours' if r['key'] in p else ''))
            say('%d guns (%d from the game, %d from mods)' % (len(lib.guns), sum(r['source'] == 'stock' for r in lib.guns), sum(r['source'] == 'mods' for r in lib.guns)))
        elif o.cmd in ('add', 'copy'):
            if not o.what:
                raise Bad('Which gun?')
            lib, bad = None if all(os.path.isdir(w) for w in o.what) else Library(pl), 0
            for w in o.what:
                try:
                    add(w, pl, lib, again=o.again)
                except Bad as e:
                    bad += 1
                    say('NOT DONE: %s' % e)
            if o.cmd == 'copy':
                if bad == len(o.what):
                    return 1
                make(pl)
                say('Put it into BO7 (BO7 closed): py -3.12 tools\\own_weapon.py install')
            return 1 if bad else 0
        elif o.cmd == 'make':
            make(pl)
        elif o.cmd == 'drop':
            say('out of your list:', drop(' '.join(o.what), pl), '- run make')
        elif o.cmd == 'move':
            if len(o.what) != 2:
                raise Bad('move <short name> <tab>')
            move(*o.what, pl)
            say('ok - run make')
        elif o.cmd == 'status':
            say(json.dumps(status(pl, o.kronos), indent=1, ensure_ascii=False))
        elif o.cmd == 'install':
            say('\n'.join(install(pl, o.kronos)))
        elif o.cmd == 'remove':
            say('\n'.join(remove(pl, o.kronos)))
        else:
            say(json.dumps(coverage(pl, really=o.really)['counts'], indent=1))
    except Bad as e:
        say('NOT DONE: %s' % e)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
