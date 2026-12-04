r"""map_look_preview.py (12-04): a picture of a new Map Maker map with its own look, BEFORE it goes into BO7 (Blender, offline).

  py -3.12 tools\map_look_preview.py data\maps\<map>.json --theme castle --room spawn --out preview.png

NOT a BO7 picture: the light is Blender's. It shows shapes, pictures and doors as map_look_to_ff.py builds them."""
import argparse, glob, json, os, subprocess, sys, tempfile
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
BL = r'''
import bpy, sys, json, math
from mathutils import Vector
a = json.load(open(sys.argv[sys.argv.index('--') + 1]))
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.wm.obj_import(filepath=a['obj'], forward_axis='Y', up_axis='Z')
for m in bpy.data.materials:
    t = a['tex'].get(m.name)
    if not t: continue
    m.use_nodes = True; nt = m.node_tree; nt.nodes.clear()
    o, b = nt.nodes.new('ShaderNodeOutputMaterial'), nt.nodes.new('ShaderNodeBsdfPrincipled')
    nt.links.new(b.outputs[0], o.inputs[0])
    def im(k, cs):
        n = nt.nodes.new('ShaderNodeTexImage'); n.image = bpy.data.images.load(t[k]); n.image.colorspace_settings.name = cs; return n
    nt.links.new(im('col', 'sRGB').outputs[0], b.inputs['Base Color'])
    v = nt.nodes.new('ShaderNodeInvert'); nt.links.new(im('gls', 'Non-Color').outputs[0], v.inputs['Color']); nt.links.new(v.outputs[0], b.inputs['Roughness'])
    q = nt.nodes.new('ShaderNodeNormalMap'); nt.links.new(im('nrm', 'Non-Color').outputs[0], q.inputs['Color']); nt.links.new(q.outputs[0], b.inputs['Normal'])
s = bpy.context.scene
w = bpy.data.worlds.new('w'); s.world = w; w.use_nodes = True; w.node_tree.nodes['Background'].inputs[0].default_value = (.5, .6, .8, 1); w.node_tree.nodes['Background'].inputs[1].default_value = .5
for p in a['lamps']:
    l = bpy.data.lights.new('l', 'POINT'); l.energy = p[3]; l.color = (1, .82, .6); l.shadow_soft_size = 12; o = bpy.data.objects.new('l', l); o.location = p[:3]; s.collection.objects.link(o)
c = bpy.data.cameras.new('c'); c.angle = math.radians(80); c.clip_end = 20000; co = bpy.data.objects.new('c', c); s.collection.objects.link(co); s.camera = co
co.location = a['eye']; co.rotation_euler = (Vector(a['at']) - Vector(a['eye'])).to_track_quat('-Z', 'Y').to_euler()
s.render.engine = 'CYCLES'; s.cycles.samples = 48; s.cycles.use_denoising = True
s.render.resolution_x, s.render.resolution_y = a['size']; s.render.filepath = a['out']; s.view_settings.view_transform = 'AgX'
bpy.ops.render.render(write_still=True)
'''


def blender():
    import bw_paths
    f = bw_paths.get('blender_exe') if hasattr(bw_paths, 'get') else None
    c = [f] if f else []
    c += sorted(glob.glob(r'C:\Program Files\Blender Foundation\Blender*\blender.exe'), reverse=True)
    return next((x for x in c if x and os.path.isfile(x)), None)


def render(proj, out, theme='station', room=None, size=(810, 1080), pics=None, eye=None, at=None):
    import map_look_to_ff as L
    exe = blender()
    if not exe:
        raise RuntimeError('Blender was not found')
    d = tempfile.mkdtemp(prefix='bw_look_')
    names, tex = {}, {}
    for i, p in enumerate(L.PARTS):
        names[p] = 'm_' + p
        L.save_material('m_' + p, p, L.THEMES[theme][p], (pics or {}).get(p), d, 100 + i)
        tex['m_' + p] = {k: os.path.join(d, 'm_%s_%s.png' % (p, k)) for k in ('col', 'nrm', 'gls')}
    obj, k, lamps = os.path.join(d, 'm.obj'), 1, []
    with open(obj, 'w') as f:
        ms = [L.room_mesh(proj, r) for r in proj['rooms']] + [L.door_mesh(w) for w in proj['walls'] if w.get('purpose') == 'door']
        for i, m in enumerate(ms):
            for P, N, U, F, n in m.surfaces(names):
                f.write('o o%d_%s\nusemtl %s\n' % (i, n, n))
                f.writelines('v %.3f %.3f %.3f\n' % tuple(p) for p in P)
                f.writelines('vt %.5f %.5f\n' % (u[0], 1 - u[1]) for u in U)
                f.writelines('vn %.4f %.4f %.4f\n' % tuple(q) for q in N)
                f.writelines('f %s\n' % ' '.join('%d/%d/%d' % (x + k, x + k, x + k) for x in t) for t in F)
                k += len(P)
    for r in proj['rooms']:
        b = r['bounds']
        lamps.append([(b['x0'] + b['x1']) / 2, (b['y0'] + b['y1']) / 2, min(b['ceiling_z'], b['floor_z'] + 640) - 60, 9e5 if not r['id'].startswith('way_') else 2e5])
    r = next((x for x in proj['rooms'] if x['id'] == room), proj['rooms'][0])
    b = r['bounds']
    eye = eye or [b['x0'] + 60, b['y0'] + 60, b['floor_z'] + 64]
    at = at or [b['x1'] - 100, b['y1'] - 140, b['floor_z'] + 90]
    a = {'obj': obj, 'tex': tex, 'lamps': lamps, 'eye': eye, 'at': at, 'size': list(size), 'out': os.path.abspath(out)}
    for n, t in (('a.json', json.dumps(a)), ('b.py', BL)):
        with open(os.path.join(d, n), 'w', encoding='utf-8') as f:
            f.write(t)
    r = subprocess.run([exe, '-b', '--factory-startup', '-P', os.path.join(d, 'b.py'), '--', os.path.join(d, 'a.json')], capture_output=True, text=True, errors='replace')
    if not os.path.isfile(out):
        raise RuntimeError((r.stdout + r.stderr)[-800:])
    return out


def main(a=None):
    import map_look_to_ff as L
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('project')
    ap.add_argument('--theme', default='station', choices=list(L.THEMES))
    ap.add_argument('--room')
    ap.add_argument('--out', default='map_look.png')
    o = ap.parse_args(a)
    with open(o.project, encoding='utf-8') as f:
        print(render(json.load(f), o.out, o.theme, o.room))
    return 0


if __name__ == '__main__':
    sys.exit(main())
