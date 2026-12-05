r"""own_map_pictures.py (12-04): every ORIGINAL BO3 map gets its OWN map card (1280x720) and its OWN loading screen (1920x1080) in BO7.

  py -3.12 tools\own_map_pictures.py zm_prototype                              into E:\zm_bo7_custom_ff\_own\<map>\images
  py -3.12 tools\own_map_pictures.py zm_sumpf --title "Shi No Numa" --render   a view of the map itself, no BO3 art
  py -3.12 tools\own_map_pictures.py zm_sumpf --eye x y z --look x y z         the same from a place you choose (--views: show the best places, no picture)
  py -3.12 tools\own_map_pictures.py --lua out.lua --maps zm_prototype,zm_factory   the loading-screen Lua for a mod with these pictures

Where the pictures come from (best first):
  bo3_art   the map's picture in BO3's menu and a still of its loading movie (video\zm_*loadingmovie.mkv). Only read out of the owner's own BO3,
            for this PC only: never publish or share them; friends make them out of their own BO3 with this tool.
  render    a view of the original map with its own lamps, textures and sky (bo3_map_light.py).
What was used is in <out>\..\pictures_<map>.json. Never starts a game, never installs."""
import argparse, ctypes, json, os, re, shutil, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
OUT, GW = r'E:\zm_bo7_custom_ff\_own', r'E:\zm_bo7_propmatch\gw'
ART = 'bo3_own_map_art'
CARD, LOADING = (1280, 720), (1920, 1080)
LINE = 'ORIGINAL BLACK OPS III MAP'
BAR = 990                                             # loading screen: nothing of ours under this line (the loading bar is there)
DARK, RED, SAND = (7, 7, 9), (176, 22, 18), (222, 212, 190)
NAME = re.compile(r'^[a-z0-9_]{1,40}$')
MENU = 't7_menu_zombies_icon_'
# map: (pictures of the menu, big ones first), (loading movie, second, what: 'fill' or 'whole'), second for the card or None = the menu picture
BO3 = {'zm_prototype': ([MENU + 'prototype'], ('zm_prototype_loadingmovie', 8.5, 'fill'), 16.1),
       'zm_asylum': ([MENU + 'asylum'], None, None), 'zm_sumpf': ([MENU + 'swamp'], None, None),
       'zm_factory': (['img_mapvote_zm_factory', MENU + 'giant'], ('zm_factory_load_factoryloadingmovie', 3.5, 'fill'), None),
       'zm_theater': ([MENU + 'theater'], ('zm_theater_fs_loadingmovie', 15, 'whole'), None),
       'zm_cosmodrome': ([MENU + 'cosmodrome'], None, None), 'zm_temple': ([MENU + 'temple'], None, None), 'zm_moon': ([MENU + 'moon'], None, None),
       'zm_tomb': ([MENU + 'tomb'], ('zm_tomb_loadingmovie', 8.6, 'fill'), None),
       'zm_zod': (['img_t7_menu_zm_preview_zod', MENU + 'shadowsofevil'], None, None),
       'zm_castle': (['img_mapvote_zm_castle', MENU + 'castle'], None, None),
       'zm_island': ([MENU + 'island'], ('zm_island_loadingmovie', 5.8, 'fill'), None),
       'zm_stalingrad': ([MENU + 'stalingrad'], ('zm_stalingrad_loadingmovie', 163.2, 'fill'), None),
       'zm_genesis': ([MENU + 'genesis'], ('zm_genesis_loadingmovie', 186.4, 'fill'), None)}


def gentle():
    """below-normal priority: big light jobs may run beside us"""
    if os.name == 'nt':
        k = ctypes.windll.kernel32
        k.GetCurrentProcess.restype = ctypes.c_void_p
        k.SetPriorityClass(ctypes.c_void_p(k.GetCurrentProcess()), 0x4000)


# ---------------------------------------------------------------- BO3's own art
def art(name, log=print):
    """a picture of BO3's menu -> file, None if this BO3 does not have it"""
    p = os.path.join(GW, ART, 'bo3', 'images', name + '.png')
    if os.path.isfile(p):
        return p
    import bo3_fetch as F
    s = None
    try:
        s = F.Source()
        z = sorted({i['zone'] for i in s.rows('graywolf_find_assets', kinds=['image'], names=[name]) if i['zone'].lower().startswith('zone' + chr(92))})
        if z:
            s.call('graywolf_export', zones=[z[0]], assets=['image:' + name], out_name=ART, image_format='png')
    except Exception as e:                            # no BO3, no GrayWolf: the map is rendered
        log('BO3 art %s can not be read: %s' % (name, e))
    finally:
        if s:
            s.close()
    return p if os.path.isfile(p) else None


def still(movie, second, log=print):
    """one picture of a loading movie of BO3 -> Image or None"""
    import bw_paths
    g, ff = bw_paths.bo3_root(), shutil.which('ffmpeg')
    p = os.path.join(g or '', 'video', movie + '.mkv')
    if not g or not ff or not os.path.isfile(p):
        log('loading movie %s: %s' % (movie, 'no ffmpeg' if g and os.path.isfile(p) else 'not there'))
        return None
    r = subprocess.run([ff, '-v', 'error', '-threads', '2', '-ss', str(second), '-i', p, '-frames:v', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', '1920x1080', '-'],
                       capture_output=True, creationflags=getattr(subprocess, 'BELOW_NORMAL_PRIORITY_CLASS', 0))
    if len(r.stdout) != 1920 * 1080 * 3:
        log('loading movie %s: %s' % (movie, r.stderr.decode(errors='replace')[:200]))
        return None
    im = Image.frombytes('RGB', (1920, 1080), r.stdout)
    return im if np.asarray(im.convert('L')).std() > 8 else None               # black or one colour


# ---------------------------------------------------------------- the map itself
def ray_dirs(eye, look, size, fov):
    """the same camera as bo3_map_light.picture"""
    W, H = size
    f = np.array(look, float) - np.array(eye, float); f /= np.linalg.norm(f)
    s = np.cross(f, [0, 0, 1]); s /= np.linalg.norm(s); u = np.cross(s, f)
    x, y = np.meshgrid((np.arange(W) + .5) / W * 2 - 1, 1 - (np.arange(H) + .5) / H * 2)
    w = np.tan(np.radians(fov / 2))
    d = f + s * (x[..., None] * w) + u * (y[..., None] * w * H / W)
    return (d / np.linalg.norm(d, axis=2)[..., None]).reshape(-1, 3)


def score(far, light, size):
    """how good a view is: far = how far each ray goes (inf = sky), light = brightness (0..1) of each ray"""
    W, H = size
    sky = ~np.isfinite(far)
    f = np.where(sky, 2500, np.minimum(far, 2500))
    mid = f.reshape(H, W)[H // 4:H * 3 // 4, W // 5:W * 4 // 5]
    open_ = np.log2(np.median(mid) / 60 + 1) / 5.4                             # 0 .. 1
    depth = np.std(np.log2(f + 20)) / 1.5                                      # things near and far
    close = (f < 70).mean()                                                    # a wall or a box in the face
    lit = light[~sky] if (~sky).any() else np.zeros(1)
    bright, contrast = min(lit.mean() / .22, 1), min(lit.std() / .18, 1)
    return float(open_ + .7 * min(depth, 1) + .9 * bright + .9 * contrast - 2.5 * close - 2.0 * max(sky.mean() - .35, 0))


def views(li, starts, yaws=24, size=(64, 27), fov=80, gain=4.0):
    """small quick looks from every start, all around -> [(score, eye, look)], the best first"""
    out = []
    for p in starts:
        eye = np.array(p, float)
        t, far = li.sc.hit(eye[None], np.array([[0, 0, -1.]]))
        if t[0] >= 0 and far[0] < 200:
            eye[2] += 62 - far[0]                                              # stand on the floor under the point
        t, up = li.sc.hit(eye[None], np.array([[0, 0, 1.]]))
        if t[0] >= 0 and up[0] < 12:
            continue
        for k in range(yaws):
            a = 2 * np.pi * k / yaws
            look = eye + [np.cos(a) * 400, np.sin(a) * 400, 12]
            d = ray_dirs(eye, look, size, fov)
            t, far = li.sc.hit(np.repeat(eye[None], len(d), 0), d)
            i = t >= 0
            e = np.zeros((len(d), 3))
            if i.any():
                q, n = eye + d[i] * far[i][:, None], li.N[t[i]]
                n = np.where(((n * d[i]).sum(1) > 0)[:, None], -n, n)
                e[i] = (li.first(q, n) + .04) * gain * li.C[t[i]] * 1.6
            y = np.clip(e.max(1) / (1 + e.max(1)), 0, 1) ** (1 / 2.2)
            out.append((score(np.where(i, far, np.inf), y, size), [float(v) for v in eye], [float(v) for v in look]))
    return sorted(out, key=lambda v: -v[0])


def sky_behind(im, hole, eye, look, pano, fov):
    """the sky picture of the map where the render has only sky"""
    Image.MAX_IMAGE_PIXELS = None
    with Image.open(pano) as s:
        s = np.asarray(s.convert('RGB').resize((4096, 2048), Image.LANCZOS))
    d = ray_dirs(eye, look, im.size, fov)[hole.reshape(-1)]
    u = (-np.degrees(np.arctan2(d[:, 1], d[:, 0])) / 360 % 1 * 4096).astype(int) % 4096
    v = np.clip((.5 - np.arcsin(np.clip(d[:, 2], -1, 1)) / np.pi) * 2048, 0, 1023).astype(int)
    a = np.asarray(im).copy()
    a[hole] = s[v, u]
    return Image.fromarray(a)


def expose(im):
    """dark rooms readable, bright ones not burnt"""
    a = np.asarray(im, np.float32) / 255
    hi = np.percentile(a.max(2), 98.5)
    a = np.clip(a / max(hi, .25) * .96, 0, 1)
    m = np.median(a.max(2))
    g = np.clip(np.log(.30) / np.log(np.clip(m, .03, .9)), .6, 1.25)
    return Image.fromarray((a ** g * 255).astype(np.uint8))


def keep_near_lamps(li, eye, look, fov, log=print):
    """lamps that can not reach what is seen (or 500 units around it) only cost time"""
    d = ray_dirs(eye, look, (160, 68), fov)
    t, far = li.sc.hit(np.repeat(np.array(eye, float)[None], len(d), 0), d)
    if len(li.L) and (t >= 0).any():
        q = np.array(eye, float) + d[t >= 0] * far[t >= 0][:, None]
        near = np.clip(li.L[:, :3], q.min(0) - 500, q.max(0) + 500) - li.L[:, :3]
        n, li.L = len(li.L), li.L[(near ** 2).sum(1) < li.L[:, 9] ** 2]
        log('%d of %d lamps reach this view' % (len(li.L), n))


def map_files(name):
    import bo3_own_map as M
    import bo3_whole_map_to_ff as W
    glb = M.glb_of(name)
    return (glb, W.entities(os.path.splitext(glb)[0] + '.map_ents')) if glb else (None, [])


def start_points(recipe, ents, most=14):
    """where players start or come back: the real starts first, the others far from each other"""
    S = [[float(v) for v in p] for p in recipe.get('starts') or ([recipe['start']] if recipe.get('start') else [])]
    more = []
    for e in ents:
        t = e.get('targetname', '') + ' ' + e.get('script_noteworthy', '') + ' ' + e.get('classname', '')
        if 'origin' in e and re.search('initial_spawn|player_respawn_point|info_player_start', t):
            p = [float(v) for v in e['origin'].split()]
            (S if 'initial_spawn' in t or 'info_player_start' in t else more).append(p)
    out = []
    for p in S + more:
        if all(np.linalg.norm(np.subtract(p, q)) > (60 if p in S else 250) for q in out):
            out.append(p)
    return out[:most]


def render(recipe, size=(1280, 544), eye=None, look=None, rays=8, gain=4.0, fov=80, only_views=False, log=print):
    """a view of the original map -> (Image, eye, look)"""
    import tempfile
    import bo3_map_light as L
    glb, ents = map_files(recipe['map'])
    if not glb:
        raise FileNotFoundError('%s is not exported: py -3.12 tools\\bo3_all_maps.py export %s' % (recipe['map'], recipe['map']))
    pts = [eye] if eye else start_points(recipe, ents)
    if not pts:
        raise ValueError('%s has no player start: use --eye and --look' % recipe['map'])
    c, box = np.array(pts, float), recipe.get('box') or [-1e9] * 3 + [1e9] * 3
    lo, hi = np.maximum(c.min(0) - (2600, 2600, 700), box[:3]), np.minimum(c.max(0) + (2600, 2600, 1200), box[3:])
    sky = recipe.get('sky') or {}
    pano = sky.get('picture')
    if not pano or not os.path.isfile(pano):
        d = os.path.join(os.path.dirname(os.path.dirname(glb)), 'images')
        s = [os.path.join(d, n) for n in os.listdir(d) if n.lower().startswith('skybox') and n.lower().endswith('.png')] if os.path.isdir(d) else []
        pano = max(s, key=os.path.getsize) if s else None
    li = L.Light(glb, lo, hi, rays, [pano, 12.0] if pano else (.55, .62, .75), log=log)
    if not eye or not look:
        v = views(li, pts, fov=fov, gain=gain)
        if not v:
            raise ValueError('no place to stand: use --eye and --look')
        if only_views:
            return v
        _s, eye, look = v[0]
        log('best of %d views: --eye %s --look %s' % (len(v), ' '.join('%.0f' % x for x in eye), ' '.join('%.0f' % x for x in look)))
    keep_near_lamps(li, eye, look, fov, log)
    with tempfile.TemporaryDirectory() as t:
        p = os.path.join(t, 'view.png')
        L.picture(li, L.R.Map(glb), eye, look, p, size, fov, gain)
        with Image.open(p) as im:
            im = im.convert('RGB')
    hole = (np.asarray(im) == int(.9 ** (1 / 2.2) * 255)).all(2)               # picture() makes the sky one plain colour
    im = expose_around(im, hole)
    if pano:
        im = sky_behind(im, hole, eye, look, pano, fov)
    return im, eye, look


def expose_around(im, hole):
    """the sky must not decide how bright the map is"""
    if hole.mean() > .9 or not hole.any():
        return expose(im)
    a = np.asarray(im).copy()
    a[~hole] = np.asarray(expose(Image.fromarray(a[~hole][None])))[0]
    return Image.fromarray(a)


# ---------------------------------------------------------------- how the pictures look
def font(size, title=True):
    for n, var in (('bahnschrift.ttf', b'Bold Condensed' if title else b'SemiBold'), ('impact.ttf' if title else 'segoeuib.ttf', None), ('arialbd.ttf', None)):
        try:
            f = ImageFont.truetype(n, size)
            if var:
                f.set_variation_by_name(var)
            return f
        except (OSError, ValueError):
            continue
    return ImageFont.load_default(size)


def spaced(d, mid, y, text, f, fill, gap):
    """a line of text with air between the letters, centred at mid, its top at y"""
    w = sum(d.textlength(c, font=f) for c in text) + gap * (len(text) - 1)
    x, top = mid - w / 2, d.textbbox((0, 0), text, font=f)[1]
    for c in text:
        d.text((x, y - top), c, font=f, fill=fill)
        x += d.textlength(c, font=f) + gap
    return w


def width(text, f, gap):
    d = ImageDraw.Draw(Image.new('L', (8, 8)))
    return sum(d.textlength(c, font=f) for c in text) + gap * (len(text) - 1)


def enlarge(im, w, h):
    """fill w x h (cut what is too much); small menu pictures get a little sharpness back"""
    k = max(w / im.width, h / im.height)
    big = im.resize((max(w, round(im.width * k)), max(h, round(im.height * k))), Image.LANCZOS)
    if k > 1.25:
        big = big.filter(ImageFilter.UnsharpMask(1.2 * k, 60 if k < 2 else 22, 2))
        g = np.random.default_rng(7).normal(0, 2.2, (big.height, big.width, 1))
        big = Image.fromarray(np.clip(np.asarray(big, np.float32) + g, 0, 255).astype(np.uint8))
    x, y = (big.width - w) // 2, int((big.height - h) * .42)
    return big.crop((x, y, x + w, y + h))


def paper(im):
    """a comic page: without the dark table around it"""
    b = np.asarray(im.convert('L').filter(ImageFilter.GaussianBlur(8)), np.float32)
    b = b > (b.min() + b.max()) * .32
    x, y = np.flatnonzero(b.mean(0) > .4), np.flatnonzero(b.mean(1) > .4)
    if len(x) < im.width * .3 or len(y) < im.height * .3:
        return im
    return im.crop((max(0, x[0] - 24), max(0, y[0] - 24), min(im.width, x[-1] + 25), min(im.height, y[-1] + 25)))


def compose(im, size, title, whole=False):
    """picture above, fading into the dark; map name and the small line under it"""
    W, H = size
    k, im = H / 1080, im.convert('RGB')
    top = round(H * (.75 if whole else .78))
    out = Image.new('RGB', size, DARK)
    if whole:                                                                  # all of it must be seen: over its own blurred colours
        p = paper(im)
        back = enlarge(im, W, top).filter(ImageFilter.GaussianBlur(40 * k))
        out.paste(Image.blend(back, Image.new('RGB', back.size, DARK), .72), (0, 0))
        s = min((top - 34 * k) / p.height, (W * .9) / p.width)
        p = p.resize((round(p.width * s), round(p.height * s)), Image.LANCZOS)
    else:
        out.paste(enlarge(im, W, top), (0, 0))
    y = np.arange(H) / H
    f0, f1 = (.6, .75) if whole else (.52, .775)
    a = np.clip((y - f0) / (f1 - f0), 0, 1)
    a = (a * a * (3 - 2 * a))[:, None, None]
    arr = np.asarray(out, np.float32) * (1 - a) + np.array(DARK, np.float32) * a
    out = Image.fromarray(arr.round().astype(np.uint8))
    if whole:
        e = round(22 * k)
        m = Image.new('L', p.size, 0)
        m.paste(255, (e, e, p.width - e, p.height - e))
        out.paste(p, ((W - p.width) // 2, round(16 * k)), m.filter(ImageFilter.GaussianBlur(e / 2.5)))
    if size == LOADING:
        # BO7 draws its own loading text over this background.
        return out
    d = ImageDraw.Draw(out)
    title = ' '.join(title.split()).upper()
    n = round(118 * k)
    while n > 20 and width(title, font(n), n * .05) > W * .86:
        n -= 2
    y0 = round(H * .775)
    spaced(d, W / 2, y0, title, font(n), SAND, n * .05)
    y1 = y0 + round(n * .74) + round(20 * k)
    d.rectangle((W / 2 - 60 * k, y1, W / 2 + 60 * k, y1 + max(2, round(4 * k))), fill=RED)
    spaced(d, W / 2, y1 + round(20 * k), LINE, font(round(26 * k), False), (150, 144, 132), 26 * k * .22)
    return out


# ---------------------------------------------------------------- all together
def names(name):
    return {'card': 'bw_own_%s_card' % name, 'loading': 'bw_own_%s_loading' % name}


def title_of(name):
    import bo3_own_map as M
    return M.NAMES.get(name, (None,))[0] or re.sub('^zm_', '', name).replace('_', ' ').title()


def make(recipe, out_dir, eye=None, look=None, rendered=False, rays=8, gain=4.0, log=print):
    """recipe (blackwing_own_map/1, at least 'map') -> {'card': name, 'loading': name} without .png, as the menu and the Lua use them"""
    name = str(recipe.get('map') or '')
    if not NAME.match(name):
        raise ValueError('bad map name %r' % name)
    if (eye is None) != (look is None):
        raise ValueError('--eye and --look go together')
    title = recipe.get('title') or title_of(name)
    menu, movie, card_at = BO3.get(name, ([], None, None))
    view, used, pic = [], {}, {}

    def seen():
        if not view:
            im, e, l = render(recipe, eye=eye, look=look, rays=rays, gain=gain, log=log)
            view.extend([im, {'source': 'render', 'eye': [round(v, 1) for v in e], 'look': [round(v, 1) for v in l]}])
        return view[0], view[1], False

    def menu_picture(least):
        for n in menu:
            p = art(n, log)
            if p:
                with Image.open(p) as im:
                    if im.width >= least:
                        return im.convert('RGB'), {'source': 'bo3_art', 'from': 'image ' + n}, False

    def movie_picture(at):
        im = still(movie[0], at, log) if movie and at is not None else None
        return (im, {'source': 'bo3_art', 'from': 'video %s at %s s' % (movie[0], at)}, movie[2] == 'whole') if im else None

    if eye is not None or rendered:
        pic['loading'] = pic['card'] = seen()
    else:
        pic['card'] = movie_picture(card_at) or menu_picture(300) or seen()
        pic['loading'] = menu_picture(1000) or movie_picture(movie[1] if movie else None)
        if not pic['loading']:
            try:
                pic['loading'] = seen()
            except Exception as e:                                             # not exported or no embreex: better the small menu picture than none
                pic['loading'] = menu_picture(300)
                if not pic['loading']:
                    raise
                log('%s: the map can not be rendered (%s), its small menu picture is used' % (name, e))
    os.makedirs(out_dir, exist_ok=True)
    r = names(name)
    for k, size in (('card', CARD), ('loading', LOADING)):
        im, u, whole = pic[k]
        used[k] = dict(u, file=r[k] + '.png')
        im = compose(im, size, title, whole)
        im.save(os.path.join(out_dir, r[k] + '.png'), optimize=True)
        if name == 'zm_theater':                                               # the names blackwing_kino_v2 and the menu already know
            im.save(os.path.join(out_dir, 'blackwing_kino_real_%s.png' % k), optimize=True)
        log('%s %s: %s' % (name, k, used[k]))
    if any(u['source'] == 'bo3_art' for u in used.values()):
        used['note'] = 'BO3 art out of the owner\'s own game, only for this PC: do not publish or share these pictures'
    d = os.path.abspath(out_dir)
    with open(os.path.join(os.path.dirname(d) if os.path.basename(d).lower() == 'images' else d, 'pictures_%s.json' % name), 'w', encoding='utf-8') as f:
        json.dump(dict(used, map=name, title=title), f, indent=1)
    return r


def loading_lua(maps):
    """the loading-screen Lua for a mod that has the pictures of these maps"""
    maps = sorted(set(maps))
    bad = [m for m in maps if not NAME.match(m)]
    if bad or not maps:
        raise ValueError('bad map names: %s' % (bad or 'none given'))
    with open(os.path.join(HERE, 'own_map_loading_template.lua'), encoding='utf-8') as f:
        t = f.read()
    if t.count('--MAPS') != 1:
        raise ValueError('the template needs --MAPS once')
    return t.replace('--MAPS', '\n    '.join('["%s"] = true,' % m for m in maps))


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument('map', nargs='?'); a.add_argument('--title'); a.add_argument('--out', help='folder for the pictures')
    a.add_argument('--eye', type=float, nargs=3); a.add_argument('--look', type=float, nargs=3)
    a.add_argument('--render', action='store_true', help='no BO3 art, a view of the map'); a.add_argument('--views', action='store_true', help='only list the best places to look from')
    a.add_argument('--rays', type=int, default=8); a.add_argument('--gain', type=float, default=4.0)
    a.add_argument('--lua', help='write the loading-screen Lua here'); a.add_argument('--maps', default='', help='maps for --lua, with commas')
    o = a.parse_args(argv)
    gentle()
    if o.lua:
        t = loading_lua([m.strip() for m in o.maps.split(',') if m.strip()] or [o.map or ''])
        with open(o.lua, 'w', encoding='utf-8', newline='\n') as f:
            f.write(t)
        print(o.lua)
    if not o.map:
        return 0 if o.lua else a.error('which map?')
    p, r = os.path.join(OUT, o.map, 'recipe.json'), {'map': o.map}
    if os.path.isfile(p):
        with open(p, encoding='utf-8') as f:
            r = json.load(f)
    if o.title:
        r['title'] = o.title
    if o.views:
        for s, e, l in render(r, only_views=True)[:12]:
            print('%.2f  --eye %s --look %s' % (s, ' '.join('%.0f' % v for v in e), ' '.join('%.0f' % v for v in l)))
        return 0
    out = o.out or os.path.join(OUT, o.map, 'images')
    print(json.dumps(make(r, out, o.eye, o.look, o.render, o.rays, o.gain)), out)
    return 0


if __name__ == '__main__':
    sys.exit(main())
