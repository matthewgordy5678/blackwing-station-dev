r"""bo3_gun_pap.py (12-04): the Pack-a-Punch look for the original BO3 guns: a second model per gun, bw_g_<gun>_up, and the same gun in BO3's hands, bw_v_<gun>_up
(12-23: only the still hold; a gun with hands never shows bw_g_, so without it the upgrade was not to be seen), in its own pack.

  py -3.12 tools\bo3_gun_pap.py pictures thundergun --out E:\zm_bo7_custom_ff     only the pictures, normal next to upgraded
  py -3.12 tools\bo3_gun_pap.py build wonder --out E:\zm_bo7_custom_ff            the pack bw_gunup_wonder (mod.ff) and the pictures

Needs the work folder of the normal pack (_work_bw_guns_<pack>, made by bo3_weapon_pack.py build); that pack is only read. The gun's own texture stays
under a green-gold coat with engraved lines (BO3's own "scribe" and "etching" camo pictures) and purple lines that shine (the linker's emissive map; if the
game does not light them they are still purple in the colour). Lamps, glass and sights stay as they are. Never starts the game, never installs."""
import argparse, glob, json, os, re, shutil, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import custom_ff_core as C
import bo3_weapon_pack as W
import bo3_gun_stats as S

CAMO = r'E:\zm_bo7_propmatch\gw\bo3_pap_camo\bo3\images'      # GrayWolf's export of BO3's camo pictures
KEEP = re.compile(r'glow|_glo$|bulb|glass|lens|reticle|eyes|power|meter|crystal|gem|orb|shell|dot|led|light|wildfire|revive', re.I)
TILE = 11.0                                                    # inches of gun for one time the pattern
PURPLE = np.array([.46, .12, 1.0], np.float32)


def noise(n, wave, seed):
    """soft random hills, the picture tiles; wave = hills a side -> 0..1"""
    r = np.random.default_rng(seed)
    f = np.fft.fft2(r.standard_normal((n, n)))
    k = np.hypot(*np.meshgrid(np.fft.fftfreq(n) * n, np.fft.fftfreq(n) * n))
    a = np.real(np.fft.ifft2(f * np.exp(-((k - wave) / (wave * .35)) ** 2)))
    a = (a - a.mean()) / a.std()
    return a


def lines(h, step, width):
    """the height lines of hills: closed swirls. width in pixels of the picture -> 0..1"""
    gx, gy = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) / 2, (np.roll(h, -1, 0) - np.roll(h, 1, 0)) / 2
    d = np.abs((h / step + .5) % 1 - .5) * step / (np.hypot(gx, gy) + 1e-4)
    return np.clip(width - d + .5, 0, 1).astype(np.float32)


def pattern(n=1024, camo=CAMO):
    """-> (engraved lines, shining lines), both 0..1 and tiling"""
    def pic(name):
        p = os.path.join(camo, name + '.png')
        return np.asarray(Image.open(p).convert('RGB').resize((n, n), Image.LANCZOS), np.float32) / 255 if os.path.isfile(p) else None
    cut = lines(noise(n, 6, 7), 1.15, 3.0) * .85
    s, e = pic('i_t7_camo_scribe_c'), pic('i_wpn_t7_camo_etching_n')
    if s is not None:
        cut = np.maximum(cut, np.clip(1.25 - s.max(2) / np.median(s.max(2)) * 1.6, 0, 1))
    if e is not None:
        cut = np.maximum(cut, np.clip(np.hypot(e[..., 0] - .5, e[..., 1] - .5) * 3 - .25, 0, 1) * .55)
    shine = lines(noise(n, 7, 21), 1.2, 4.2)
    where = np.clip((noise(n, 3, 5) - .45) * 5, 0, 1)
    return cut.astype(np.float32), (shine * where).astype(np.float32)


def spread(a, n, reps):
    """the pattern reps times over a picture of n pixels"""
    m = max(16, int(round(n / reps)))
    t = np.asarray(Image.fromarray((a * 255).astype(np.uint8)).resize((m, m), Image.LANCZOS), np.float32) / 255
    k = -(-n // m)
    return np.tile(t, (k, k))[:n, :n]


def inches(meshes):
    """material -> (inches of gun across the whole picture, does the picture repeat)"""
    r = {}
    for m in meshes:
        f = np.asarray(m['f']).reshape(-1, 3)
        p, u = m['vp'][f], m['u0'][f]
        a = np.linalg.norm(np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]), axis=1).sum()
        d1, d2 = u[:, 1] - u[:, 0], u[:, 2] - u[:, 0]
        b = np.abs(d1[:, 0] * d2[:, 1] - d1[:, 1] * d2[:, 0]).sum()
        x = r.setdefault(m['m'], [0., 0., False])
        x[0] += a; x[1] += b; x[2] |= bool(np.ptp(m['u0'], 0).max() > 1.05)
    return {k: (float(np.sqrt(a / max(b, 1e-6))), w) for k, (a, b, w) in r.items()}


def coat(col, size_in, wraps, pat, big=1024):
    """the colour picture of one material -> (new colour, engraved lines, shine), same shape"""
    reps = size_in / TILE
    if wraps:
        reps = max(1, round(reps))
    n = max(col.size) if size_in < 6 else max(512, *col.size)
    if size_in > 12 and n >= 256:
        n = min(big, n * 2)
    im = col.convert('RGB').resize((n, n), Image.LANCZOS)
    a = np.asarray(im, np.float32) / 255
    cut, shine = (spread(p, n, max(.25, reps)) for p in pat)
    lum = a @ np.array([.3, .59, .11], np.float32)
    soft = np.asarray(im.convert('L').filter(ImageFilter.GaussianBlur(n / 24)), np.float32) / 255
    t = np.clip(.46 + (lum - soft) * 1.5 + (soft - soft.mean()) * .55, 0, 1)            # the gun's own edges and scratches, evenly lit
    ramp = np.array([[.05, .05, .02], [.24, .29, .17], [.42, .51, .36], [.76, .77, .50]], np.float32)
    x = t * 3
    i = np.minimum(x.astype(int), 2)
    f = (x - i)[..., None]
    new = ramp[i] * (1 - f) + ramp[i + 1] * f
    new = new * .85 + a * .15
    rim = np.clip(np.asarray(Image.fromarray((cut * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(max(1, n / 500))), np.float32) / 255 * 2 - cut, 0, 1)
    new = new * (1 - rim[..., None] * .5) + np.array([.78, .62, .22], np.float32) * rim[..., None] * .5        # gold along the lines
    new = new * (1 - cut[..., None] * .85) + np.array([.05, .045, .02], np.float32) * cut[..., None] * .85
    sat = a.max(2) - a.min(2)
    lamp = (sat > .6) & (a.max(2) > .75)                                               # small bright coloured spots = lamps
    if lamp.mean() < .06:
        lamp = np.asarray(Image.fromarray((lamp * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1)), np.float32) / 255
        new = new * (1 - lamp[..., None]) + a * lamp[..., None]
        shine = shine * (1 - lamp)
    new = new * (1 - shine[..., None]) + (PURPLE * .95) * shine[..., None]
    return np.clip(new, 0, 1), cut * (1 - shine), shine


def make_pictures(row, own, size_in, wraps, pat, tex, src_tex, plain=False):
    """one material of the normal pack -> the row of the upgraded one. plain = it stays as it is (the hands)"""
    def src(k):
        return os.path.join(src_tex, os.path.basename(row[k]['path'].replace('\\', '/')))
    out = json.loads(json.dumps(row))
    out['name'] = own
    for k in ('albedo', 'normal', 'roughness', 'occlusion'):
        if k in out:
            out[k]['path'] = os.path.join(tex, own + os.path.basename(src(k))[len(row['name']):])
            shutil.copyfile(src(k), out[k]['path'])
    if plain:
        return out, False
    col = Image.open(src('albedo'))
    if KEEP.search(row['name'].split('_', 3)[-1]) or (max(col.size) <= 64 and size_in < 6):   # tiny pictures are lamps and plain spots; on a whole gun body they are not
        return out, False
    new, cut, shine = coat(col, size_in, wraps, pat)
    n = new.shape[0]
    Image.fromarray((new * 255 + .5).astype(np.uint8)).convert(col.mode if col.mode in ('RGB', 'RGBA') else 'RGB').save(out['albedo']['path'])
    if 'normal' in out:                                                                 # the lines are cut into the metal
        im = Image.open(src('normal'))
        a = np.asarray(im.convert('RGB').resize((n, n), Image.BICUBIC), np.float32) / 255
        h = np.maximum(cut, shine)
        h = np.asarray(Image.fromarray((h * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(.8)), np.float32) / 255
        a = a.copy()
        a[..., 0] += (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * .30
        a[..., 1] += (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * .30
        Image.fromarray((np.clip(a, 0, 1) * 255 + .5).astype(np.uint8)).convert(im.mode).save(out['normal']['path'])
    if 'roughness' in out:
        im = Image.open(src('roughness'))
        g = np.asarray(im.convert('L').resize((n, n), Image.BICUBIC), np.float32) / 255
        g = np.clip(np.maximum(g, .42) + .12 - cut * .35, 0, 1)
        Image.fromarray((g * 255).astype(np.uint8)).convert(im.mode).save(out['roughness']['path'])
    e = os.path.join(tex, own + '_emi.png')
    wide = np.asarray(Image.fromarray((shine * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(n / 400)), np.float32) / 255
    s = np.clip(shine + wide * .35, 0, 1)
    Image.fromarray((s[..., None] * PURPLE * 255).astype(np.uint8)).convert('RGBA').save(e)
    out['emissive'] = {'path': e}
    return out, True


def hands_materials():
    """the names of what the hands themselves are made of: skin and sleeves get no coat"""
    import bo3_view_pose as V
    import prop_match as P
    d = os.path.join(P.GW_OUT, 'bo3_models', 'bo3', 'models', V.HANDS)
    return {m['m'] for m in C.read_cast(W.cast_of(d))['meshes'] if m['m']}


def prepare(pack, out, only=None, log=print, hands=None):
    """pictures and casts of the upgraded models -> (folder, work, infos, rows)"""
    work0, folder = os.path.join(out, '_work_bw_guns_' + pack), 'bw_gunup_' + pack
    C.check_folder_name(folder)
    if not os.path.isdir(work0):
        raise C.BadInput('build the normal pack first (bo3_weapon_pack.py build %s)' % pack)
    facts = S.read()
    work = os.path.join(out, '_work_' + folder + ('_try' if only else ''))
    shutil.rmtree(work, ignore_errors=True)
    tex = os.path.join(work, 'textures')
    os.makedirs(tex)
    with open(os.path.join(work0, 'materials.json'), encoding='utf-8') as f:
        rows0 = {m['name']: m for m in json.load(f)['materials']}
    pat, rows, infos, sizes, casts, skin = pattern(), {}, [], {}, {}, None
    for k in W.PACKS[pack]:
        if (only and k not in only) or not facts.get(k, {}).get('can_pap'):
            continue
        for name in (W.model_name(k), W.view_name(k)):                         # the gun for walls and box, then the same gun in the hands
            c = os.path.join(work0, name + '.cast')
            if not os.path.isfile(c):
                continue
            if name == W.view_name(k) and skin is None:
                skin = {C.material_name('bw_guns_' + pack, m) for m in (hands_materials() if hands is None else hands)}
            casts[k, name] = C.read_cast(c)['meshes']
            sizes.update({m: v for m, v in inches(casts[k, name]).items() if m not in sizes})
    for (k, base), meshes in casts.items():
        surfs, refs = [], {}
        for m in meshes:
            if 'decal' in m['m']:                                   # plain plates over the coat
                continue
            own = folder + m['m'][len('bw_guns_' + pack):]
            if own not in rows:
                rows[own], yes = make_pictures(rows0[m['m']], own, *sizes[m['m']], pat, tex, os.path.join(work0, 'textures'), m['m'] in (skin or ()))
                rows[own]['_coated'] = yes
            refs[own] = {s: rows[own][s]['path'] for s in ('albedo', 'normal') if s in rows[own]}
            surfs.append((m['vp'], m['vn'], m['u0'], np.asarray(m['f']).reshape(-1, 3), own))
        name = base + '_up'
        cast = os.path.join(work, name + '.cast')
        C.write_cast(cast, name, surfs, refs)
        v = np.vstack([m['vp'] for m in meshes])
        infos.append({'name': name, 'source': base, 'cast': cast, 'radius': float(np.linalg.norm(np.abs(v).max(0))), 'placement': None,
                      'surfaces': len(surfs), 'verts': len(v), 'tris': sum(len(s[3]) for s in surfs), 'turned': 0})
        log('  %-12s %s%s: %d materials, %d with the coat' % (k, facts[k]['pap_name'], ' in the hands' if base == W.view_name(k) else '', len(refs), sum(rows[r]['_coated'] for r in refs)))
    if not infos:
        raise C.BadInput('no gun to upgrade here')
    for r in rows.values():
        r.pop('_coated')
    with open(os.path.join(work, 'materials.json'), 'w', encoding='utf-8') as f:
        json.dump({'materials': [rows[k] for k in sorted(rows)]}, f, indent=1)
    return folder, work, infos, rows


def previews(pack, out, work, infos, log=print):
    """normal next to upgraded (drawn here from the models, not in the game) -> folder"""
    import bo3_gun_icons as I
    d = os.path.join(out, '_gunup_pictures')
    os.makedirs(d, exist_ok=True)
    facts, w0 = S.read(), os.path.join(out, '_work_bw_guns_' + pack)

    def tex_of(work, key='albedo'):
        r = {}
        with open(os.path.join(work, 'materials.json'), encoding='utf-8') as f:
            for m in json.load(f)['materials']:
                if key in m:
                    r[m['name']] = np.asarray(Image.open(os.path.join(work, 'textures', os.path.basename(m[key]['path'].replace('\\', '/')))).convert('RGB'), np.float32) / 255
        return r
    t0, t1 = tex_of(w0), tex_of(work)
    em = tex_of(work, 'emissive')
    font = None
    for p in (r'C:\Windows\Fonts\bahnschrift.ttf', r'C:\Windows\Fonts\arial.ttf'):
        if os.path.isfile(p):
            from PIL import ImageFont
            font = ImageFont.truetype(p, 26)
            break
    made = []
    for i in infos:
        if not i['source'].startswith('bw_g_'):
            continue
        k = i['source'][len('bw_g_'):]
        a, b = I.render(os.path.join(w0, i['source'] + '.cast'), t0, 900, 450), I.render(i['cast'], t1, 900, 450)
        black = {n: np.zeros((1, 1, 3), np.float32) for n in t1}
        sh = np.asarray(I.render(i['cast'], {**black, **em}, 900, 450).convert('RGB'), np.float32)
        sheet = Image.new('RGB', (1840, 540), (24, 27, 32))
        sheet.paste(a, (10, 70), a)
        sheet.paste(b, (930, 70), b)
        glow = np.asarray(Image.fromarray(sh.astype(np.uint8)).filter(ImageFilter.GaussianBlur(5)), np.float32) * .7 + sh * .25
        z = np.asarray(sheet, np.float32).copy()
        z[70:520, 930:1830] += glow
        sheet = Image.fromarray(np.clip(z, 0, 255).astype(np.uint8))
        dr, e = ImageDraw.Draw(sheet), facts[k]
        dr.text((24, 18), '%s   %d / %d' % (e['name'], e['clip'], e['reserve']), (235, 235, 235), font)
        dr.text((944, 18), '%s   %d / %d' % (e['pap_name'], e['pap_clip'], e['pap_reserve']), (196, 140, 255), font)
        p = os.path.join(d, '%s.png' % k)
        sheet.save(p)
        made.append(p)
        log('  picture ' + p)
    return made


def build(pack, out, pictures=True, log=print):
    folder, work, infos, rows = prepare(pack, out, None, log)
    if pictures:
        previews(pack, out, work, infos, log)
    log('%d upgraded guns, %d of them in hands, %d materials -> the linker' % (sum(i['name'].startswith('bw_g_') for i in infos), sum(i['name'].startswith('bw_v_') for i in infos), len(rows)))
    zone, lk = 'kmod_' + folder, C.linker_exe()
    ff, _p = C.linker_build(lk, C.linker_profile(lk), zone, os.path.join(work, 'materials.json'), infos, os.path.join(work, 'build'), log)
    notes = ['Upgraded look: BO3 camo lines over the own texture, purple lines in the emissive map. Not live tested.']
    mod, _g = C.write_mod(out, folder, ff, zone, infos, {'gsc': 'none', 'name': 'Real BO3 guns, Pack-a-Punched: ' + pack, 'author': 'Blackwing',
                                                         'source_label': "the owner's BO3 install (GrayWolf)"}, notes, log=log)
    shutil.copyfile(os.path.join(work, 'build', 'linker.log'), os.path.join(out, folder + '.linker.log'))
    shutil.rmtree(os.path.join(work, 'build'), ignore_errors=True)
    return mod


def main(a=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('what', choices=('pictures', 'build'))
    ap.add_argument('which', help='build: a pack; pictures: gun,gun')
    ap.add_argument('--out', default=r'E:\zm_bo7_custom_ff')
    o = ap.parse_args(a)
    if o.what == 'build':
        print(build(o.which, o.out))
        return 0
    want = o.which.split(',')
    for p, g in W.PACKS.items():
        mine = [k for k in want if k in g]
        if mine:
            _f, work, infos, _r = prepare(p, o.out, mine)
            previews(p, o.out, work, infos)
    return 0


if __name__ == '__main__':
    sys.exit(main())
