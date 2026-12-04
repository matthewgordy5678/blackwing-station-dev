r"""bo3_sky_dome.py (12-04): the ORIGINAL sky of a BO3 map as a closed shell around a map we put into BO7. Inside it nothing of the BO7 map below can
be seen, and BO7's own sun does not get in: the BO3 map stands on a clean stage of its own.

  py -3.12 tools\bo3_sky_dome.py <images\skybox_xxx.png (round-the-world picture)> --folder bw_kino_sky [--radius 6000] [--glow 1] [--maps zm_sat_firefly]

The picture has its horizon in the middle. Below it is ground: --ground r g b. Place the model in the middle of the map, 10-80 units under the lowest
floor does not matter: the shell is round. Writes only into --out. Never starts the game, never installs."""
import argparse, json, os, shutil, sys
import numpy as np
from PIL import Image
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import custom_ff_core as C
import bo3_map_room_to_ff as R
Image.MAX_IMAGE_PIXELS = None


def shell(radius, a0, a1, e0, e1, n=16, m=12):
    """a piece of the inside of a ball: from angle a0 to a1 (degrees, round) and e0 to e1 (up), uv 0..1 over the piece"""
    a, e = np.radians(np.linspace(a0, a1, n + 1)), np.radians(np.linspace(e1, e0, m + 1))
    A, E = np.meshgrid(a, e)
    d = np.stack([np.cos(E) * np.cos(A), np.cos(E) * np.sin(A), np.sin(E)], 2).reshape(-1, 3)
    u, v = np.meshgrid(np.linspace(0, 1, n + 1), np.linspace(0, 1, m + 1))
    i = np.arange(m)[:, None] * (n + 1) + np.arange(n)
    t = np.concatenate([np.stack([i, i + 1, i + n + 1], 2).reshape(-1, 3), np.stack([i + 1, i + n + 2, i + n + 1], 2).reshape(-1, 3)])
    P, N = (d * radius).astype('f4'), (-d).astype('f4')
    t, _n = C.orient_faces(P, N, t)
    return P, N, np.stack([u, v], 2).reshape(-1, 2).astype('f4'), t


def build(sky, folder, out, radius=6000.0, glow=1.0, ground=(6, 6, 7), panels=4, px=2048, turn=0.0, shown=None, maps=(), log=print):
    """turn = degrees the picture is turned. -> mod folder"""
    C.check_folder_name(folder)
    work = os.path.join(out, '_work_' + folder)
    shutil.rmtree(work, ignore_errors=True)
    tex = os.path.join(work, 'textures')
    os.makedirs(tex)
    im = Image.open(sky).convert('RGB')
    w, h = im.size
    im = im.crop((0, 0, w, h // 2))
    rows, refs, S = [], {}, []

    def mat(name, pic):
        own = C.material_name(folder, name)
        f = {k: os.path.join(tex, own + '_%s.png' % k) for k in 'aengo'}
        s = pic.size
        a = (np.asarray(pic, np.float32) / 255) ** 2.2 * glow
        Image.fromarray((np.clip(a, 0, 1) ** (1 / 2.2) * 255).astype(np.uint8)).convert('RGBA').save(f['e'])
        for k, c in (('a', (0, 0, 0, 255)), ('n', (128, 128, 255, 255)), ('g', (0, 0, 0, 255)), ('o', (255, 255, 255, 255))):
            Image.new('RGBA', s, c).save(f[k])
        rows.append({'name': own, 'alpha': 'opaque', 'techset': C.TECHSET, 'albedo': {'path': f['a']}, 'normal': {'path': f['n'], 'encoding': 'xy'},
                     'roughness': {'path': f['g'], 'channel': 'r', 'invert': True}, 'occlusion': {'path': f['o'], 'channel': 'r'}, 'emissive': {'path': f['e']}})
        refs[own] = {'albedo': f['a'], 'normal': f['n']}
        return own
    for i in range(panels):
        own = mat('sky%d' % i, im.crop((w * i // panels, 0, w * (i + 1) // panels, h // 2)).resize((px, px), Image.LANCZOS))
        # BO3 looks at the picture from inside: to the right in the picture = clockwise seen from above
        S.append((*shell(radius, turn - 360 * i / panels, turn - 360 * (i + 1) / panels, 0, 90, 64 // panels, 16), own))
    S.append((*shell(radius, 0, 360, -90, 0, 32, 10), mat('ground', Image.new('RGB', (64, 64), tuple(ground)))))
    return R.finish(S, rows, refs, [], work, out, folder, sky, shown or folder, maps, log=log)


if __name__ == '__main__':
    a = argparse.ArgumentParser()
    a.add_argument('sky'); a.add_argument('--folder', required=True); a.add_argument('--out', default=r'E:\zm_bo7_custom_ff'); a.add_argument('--name')
    a.add_argument('--radius', type=float, default=6000); a.add_argument('--glow', type=float, default=1); a.add_argument('--turn', type=float, default=0)
    a.add_argument('--ground', type=int, nargs=3, default=[6, 6, 7]); a.add_argument('--px', type=int, default=2048); a.add_argument('--maps', nargs='*', default=[])
    o = a.parse_args()
    print(build(o.sky, o.folder, o.out, o.radius, o.glow, o.ground, px=o.px, turn=o.turn, shown=o.name, maps=o.maps))
