r"""relic_icons.py - draws one 3D picture for every relic of BO7's own maps (66 different ones). Our own art, no game files.
    blender -b --factory-startup -P tools\relic_icons.py -- [out folder] [id id ...]      -> bw_rel_<id>.png (256 x 256, clear background)
Every object is a function in ICONS below, named by the relic id in data\relics\hunt.json.
"""
import math
import os
import random
import sys

import bpy
from mathutils import Vector

pi, sin, cos = math.pi, math.sin, math.cos
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(os.path.dirname(HERE), "data", "relics", "art")
V = Vector


# ------------------------------------------------------------------------------------------------ materials
def mat(name, a, b, metal=0.0, rough=0.5, bump=0.25, scale=5.0, glow=None, power=0.0, cracks=0.0, glass=0.0, crack_scale=2.6):
    """a / b = the two colours the noise mixes. cracks > 0: glowing cracks of that width in the colour `glow`"""
    if name in bpy.data.materials:
        return bpy.data.materials[name]
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    n, l = m.node_tree.nodes, m.node_tree.links
    p = next(x for x in n if x.type == "BSDF_PRINCIPLED")
    tc = n.new("ShaderNodeTexCoord")
    noise = n.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = scale
    noise.inputs["Detail"].default_value = 8
    l.new(tc.outputs["Object"], noise.inputs["Vector"])
    ramp = n.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[1].position = 0.36, 0.64
    ramp.color_ramp.elements[0].color, ramp.color_ramp.elements[1].color = (*a, 1), (*b, 1)
    l.new(noise.outputs[0], ramp.inputs[0])
    ao = n.new("ShaderNodeAmbientOcclusion")
    ao.inputs["Distance"].default_value = 0.25
    l.new(ramp.outputs[0], ao.inputs["Color"])
    l.new(ao.outputs["Color"], p.inputs["Base Color"])
    p.inputs["Metallic"].default_value = metal
    p.inputs["Roughness"].default_value = rough
    if glass:
        p.inputs["Transmission Weight"].default_value = glass
    if bump:
        bn = n.new("ShaderNodeBump")
        bn.inputs["Strength"].default_value = bump
        bn.inputs["Distance"].default_value = 0.06
        l.new(noise.outputs[0], bn.inputs["Height"])
        l.new(bn.outputs[0], p.inputs["Normal"])
    if glow and not cracks:
        p.inputs["Emission Color"].default_value = (*glow, 1)
        p.inputs["Emission Strength"].default_value = power
    if cracks:
        vo = n.new("ShaderNodeTexVoronoi")
        vo.feature = "DISTANCE_TO_EDGE"
        vo.inputs["Scale"].default_value = crack_scale
        l.new(tc.outputs["Object"], vo.inputs["Vector"])
        r2 = n.new("ShaderNodeValToRGB")
        r2.color_ramp.elements[0].position, r2.color_ramp.elements[1].position = cracks * .35, cracks
        r2.color_ramp.elements[0].color, r2.color_ramp.elements[1].color = (*[c * power for c in glow], 1), (0, 0, 0, 1)
        l.new(vo.outputs[0], r2.inputs[0])
        l.new(r2.outputs[0], p.inputs["Emission Color"])
        p.inputs["Emission Strength"].default_value = 1.0
    return m


def M(k):
    t = {
        "iron": dict(a=(.09, .09, .10), b=(.28, .28, .30), metal=1, rough=.42),
        "dark": dict(a=(.018, .019, .023), b=(.07, .07, .08), metal=.8, rough=.38),
        "rust": dict(a=(.20, .065, .022), b=(.12, .10, .09), metal=.55, rough=.72, bump=.6, scale=6),
        "steel": dict(a=(.45, .47, .50), b=(.66, .68, .72), metal=1, rough=.24, bump=.06),
        "brass": dict(a=(.34, .19, .05), b=(.68, .44, .15), metal=1, rough=.33),
        "gold": dict(a=(.72, .40, .07), b=(1.0, .68, .20), metal=1, rough=.24, bump=.14),
        "copper": dict(a=(.45, .17, .08), b=(.78, .34, .17), metal=1, rough=.32),
        "green": dict(a=(.05, .22, .17), b=(.28, .20, .08), metal=.6, rough=.6, bump=.5),
        "bone": dict(a=(.40, .31, .19), b=(.78, .69, .50), rough=.62, bump=.4),
        "wood": dict(a=(.085, .038, .016), b=(.24, .115, .045), rough=.62, bump=.5, scale=7),
        "pale": dict(a=(.42, .27, .13), b=(.60, .42, .22), rough=.65, bump=.2, scale=7),
        "leather": dict(a=(.10, .042, .018), b=(.22, .10, .042), rough=.6, bump=.5, scale=12),
        "canvas": dict(a=(.13, .14, .065), b=(.26, .26, .13), rough=.9, bump=.4, scale=20),
        "paper": dict(a=(.52, .40, .22), b=(.80, .70, .49), rough=.85, bump=.15, scale=3),
        "white": dict(a=(.70, .68, .63), b=(.90, .88, .84), rough=.45, bump=.06),
        "burnt": dict(a=(.008, .007, .006), b=(.05, .032, .02), rough=.9, bump=.5),
        "stone": dict(a=(.13, .13, .13), b=(.34, .33, .31), rough=.85, bump=.8, scale=6),
        "sand": dict(a=(.45, .30, .13), b=(.72, .52, .27), rough=.85, bump=.6, scale=6),
        "moss": dict(a=(.05, .15, .12), b=(.24, .30, .25), rough=.8, bump=.8, scale=4),
        "red": dict(a=(.30, .012, .012), b=(.58, .035, .025), rough=.35, bump=.12),
        "blue": dict(a=(.01, .05, .22), b=(.03, .16, .50), rough=.28, bump=.1),
        "black": dict(a=(.010, .010, .012), b=(.03, .03, .035), rough=.28, bump=.05),
        "yellow": dict(a=(.62, .37, .02), b=(.85, .56, .04), rough=.45, bump=.15),
        "rope": dict(a=(.30, .20, .10), b=(.50, .37, .20), rough=.9, bump=.6, scale=24),
        "teal": dict(a=(.02, .20, .20), b=(.06, .40, .37), rough=.25, bump=.1),
        "glass": dict(a=(.75, .86, .92), b=(.90, .95, .98), rough=.04, bump=0, glass=.85),
        "fire": dict(a=(1, .25, .03), b=(1, .45, .06), glow=(1, .20, .02), power=1.5, bump=0),
        "flame": dict(a=(1, .6, .2), b=(1, .8, .4), glow=(1, .50, .08), power=1.7, bump=0),
        "redglow": dict(a=(.7, .02, .02), b=(1, .04, .04), glow=(1, .02, .015), power=1.1, bump=0),
        "cyan": dict(a=(.1, .7, 1), b=(.2, .8, 1), glow=(.06, .50, 1), power=1.2, bump=0),
        "purple": dict(a=(.3, .05, .8), b=(.5, .1, 1), glow=(.34, .06, 1), power=1.4, bump=0),
        "lime": dict(a=(.2, .9, .2), b=(.3, 1, .2), glow=(.14, 1, .08), power=1.0, bump=0),
        "ember": dict(a=(.012, .010, .010), b=(.05, .035, .03), rough=.85, bump=.6, glow=(1, .17, .012), power=1.9, cracks=.05),
        "lava": dict(a=(.10, .010, .008), b=(.22, .03, .02), rough=.5, bump=.5, glow=(1, .22, .015), power=1.8, cracks=.04),
        "hell": dict(a=(.012, .011, .014), b=(.05, .045, .055), rough=.35, bump=.4, glow=(1, .015, .02), power=1.6, cracks=.045),
        "voidm": dict(a=(.012, .010, .03), b=(.05, .04, .10), rough=.3, bump=.2, glow=(.35, .06, 1), power=1.6, cracks=.04),
    }[k]
    return mat(k, **t)


# ------------------------------------------------------------------------------------------------ shapes
def fin(o, m, bevel=0.0, smooth=True, rot=None, seg=3):
    if m:
        o.data.materials.clear()
        o.data.materials.append(M(m))
    if rot:
        o.rotation_euler = rot
    if bevel:
        b = o.modifiers.new("b", "BEVEL")
        b.width, b.segments, b.limit_method = bevel, seg, "ANGLE"
    if smooth:
        for f in o.data.polygons:
            f.use_smooth = True
        e = o.modifiers.new("e", "EDGE_SPLIT")
        e.split_angle = math.radians(40)
    return o


def obj(verts, faces, m, bevel=0.0, smooth=True, loc=(0, 0, 0), rot=None):
    me = bpy.data.meshes.new("m")
    me.from_pydata([tuple(v) for v in verts], [], faces)
    me.update()
    import bmesh
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    o = bpy.data.objects.new("o", me)
    bpy.context.collection.objects.link(o)
    o.location = loc
    return fin(o, m, bevel, smooth, rot)


def box(c, s, m, bevel=.03, rot=None):
    x, y, z = (k / 2 for k in s)
    vs = [(i * x, j * y, k * z) for i in (-1, 1) for j in (-1, 1) for k in (-1, 1)]
    return obj(vs, [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)], m, bevel, True, c, rot)


def lathe(prof, m, c=(0, 0, 0), rot=None, n=48, bevel=0.0, arc=2 * pi, wob=None):
    """prof = [(radius, z)...] turned round the z axis"""
    vs, fs, full = [], [], arc >= 2 * pi - 1e-6
    k = n if full else n + 1
    for i in range(k):
        a = arc * i / n
        for j, (r, z) in enumerate(prof):
            q = r * (wob(a, z) if wob else 1)
            vs.append((q * cos(a), q * sin(a), z))
    h = len(prof)
    for i in range(n):
        for j in range(h - 1):
            a, b = i * h + j, ((i + 1) % k) * h + j
            fs.append((a, b, b + 1, a + 1))
    o = obj(vs, fs, m, 0, True, c, rot)
    import bmesh
    bm = bmesh.new()
    bm.from_mesh(o.data)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(o.data)
    bm.free()
    for f in o.data.polygons:
        f.use_smooth = True
    return o


def cyl(a, b, r, m, r2=None, n=32, bevel=.012):
    """a rod from a to b"""
    a, b = V(a), V(b)
    d = b - a
    h = d.length
    r2 = r if r2 is None else r2
    e = min(bevel, r * .4, h * .2)
    prof = [(0, 0), (max(r - e, 0), 0), (r, e), (r2, h - e), (max(r2 - e, 0), h), (0, h)]
    o = lathe(prof, m, a, None, n)
    o.rotation_mode = "QUATERNION"
    o.rotation_quaternion = d.to_track_quat("Z", "Y")
    return o


def ball(c, r, m, rot=None, n=40):
    r = (r, r, r) if not hasattr(r, "__len__") else r
    o = lathe([(sin(pi * i / 24), -cos(pi * i / 24)) for i in range(25)], m, c, rot, n)
    o.scale = r
    return o


def ring(c, R, r, m, rot=None, n=64, sx=1.0, sz=1.0):
    o = lathe([(R + r * cos(2 * pi * i / 16), r * sin(2 * pi * i / 16)) for i in range(17)], m, c, rot, n)
    o.scale = (sx, 1, sz)
    return o


def tube(pts, r, m, closed=False, res=10):
    """a bent rod through pts; r = a number or one for every point"""
    cu = bpy.data.curves.new("c", "CURVE")
    cu.dimensions, cu.bevel_depth, cu.bevel_resolution, cu.use_fill_caps, cu.resolution_u = "3D", 1.0, 6, True, res
    s = cu.splines.new("NURBS" if len(pts) > 3 else "POLY")
    s.points.add(len(pts) - 1)
    for i, p in enumerate(pts):
        s.points[i].co = (*p, 1)
        s.points[i].radius = r[i] if hasattr(r, "__len__") else r
    if len(pts) > 3:
        s.order_u, s.use_endpoint_u, s.use_cyclic_u = 4, not closed, closed
    o = bpy.data.objects.new("t", cu)
    bpy.context.collection.objects.link(o)
    cu.materials.append(M(m))
    return o


def plate(poly, t, m, c=(0, 0, 0), rot=None, bevel=.02, bend=None, sub=0):
    """a flat shape (x, z points) with thickness t along y. bend(x, z) -> y moves it"""
    n = len(poly)
    if bend or sub:                                  # needs inner points: a fan of rings
        k = max(sub, 8)
        cx, cz = sum(p[0] for p in poly) / n, sum(p[1] for p in poly) / n
        dense = []
        for i in range(n):
            a, b = poly[i], poly[(i + 1) % n]
            s = max(1, int(math.dist(a, b) / .06))
            dense += [(a[0] + (b[0] - a[0]) * j / s, a[1] + (b[1] - a[1]) * j / s) for j in range(s)]
        vs, fs, N = [], [], len(dense)
        f = bend or (lambda x, z: 0)
        for side in (-t / 2, t / 2):
            for q in range(1, k + 1):
                for x, z in dense:
                    X, Z = cx + (x - cx) * q / k, cz + (z - cz) * q / k
                    vs.append((X, f(X, Z) + side, Z))
            vs.append((cx, f(cx, cz) + side, cz))
        H = k * N + 1
        for s in (0, 1):
            for q in range(k - 1):
                for i in range(N):
                    a, b = s * H + q * N + i, s * H + q * N + (i + 1) % N
                    fs.append((a, b, b + N, a + N))
            for i in range(N):
                fs.append((s * H + k * N, s * H + i, s * H + (i + 1) % N))
        for i in range(N):
            a, b = (k - 1) * N + i, (k - 1) * N + (i + 1) % N
            fs.append((a, b, b + H, a + H))
        return obj(vs, fs, m, 0, True, c, rot)
    vs = [(x, -t / 2, z) for x, z in poly] + [(x, t / 2, z) for x, z in poly]
    fs = [tuple(range(n)), tuple(range(2 * n - 1, n - 1, -1))] + [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)]
    return obj(vs, fs, m, bevel, True, c, rot)


def disc(c, r, t, m, rot=None, bevel=.02, n=64):
    """a coin that faces the viewer (round the y axis)"""
    e = min(bevel, t * .4)
    o = lathe([(0, -t / 2), (r - e, -t / 2), (r, -t / 2 + e), (r, t / 2 - e), (r - e, t / 2), (0, t / 2)], m, (0, 0, 0), None, n)
    o.data.transform(__import__("mathutils").Matrix.Rotation(pi / 2, 4, "X"))
    o.location = c
    if rot:
        o.rotation_euler = rot
    return o


def cut(a, b):
    """a minus b"""
    for x in (a, b):
        x.data.update()
    k = a.modifiers.new("cut", "BOOLEAN")
    k.operation, k.object = "DIFFERENCE", b
    for i, q in enumerate(a.modifiers):
        if q.name == "cut":
            a.modifiers.move(i, 0)
    b.hide_render = True
    b["helper"] = 1
    return a


def star(n, R, r, off=pi / 2):
    return [((R if i % 2 == 0 else r) * cos(off + pi * i / n), (R if i % 2 == 0 else r) * sin(off + pi * i / n)) for i in range(2 * n)]


def ngon(n, R, off=pi / 2, sx=1.0, sz=1.0):
    return [(sx * R * cos(off + 2 * pi * i / n), sz * R * sin(off + 2 * pi * i / n)) for i in range(n)]


def crystal(a, b, r, m, n=6):
    """a pointed crystal"""
    a, b = V(a), V(b)
    d = b - a
    h = d.length
    vs = [(r * .8 * cos(2 * pi * i / n), r * .8 * sin(2 * pi * i / n), 0) for i in range(n)]
    vs += [(r * cos(2 * pi * i / n), r * sin(2 * pi * i / n), h * .68) for i in range(n)] + [(r * .12, 0, h)]
    fs = [tuple(range(n - 1, -1, -1))] + [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)] + [(n + i, n + (i + 1) % n, 2 * n) for i in range(n)]
    o = obj(vs, fs, m, .008, False, a)
    o.rotation_mode = "QUATERNION"
    o.rotation_quaternion = d.to_track_quat("Z", "Y")
    return o


def chain(pts, m, r=.032, size=.10):
    """links along a line of points"""
    P = [V(p) for p in pts]
    L, out = 0.0, []
    for a, b in zip(P, P[1:]):
        d = (b - a).length
        while L < d:
            out.append((a + (b - a) * (L / d), (b - a).normalized()))
            L += size * 1.45
        L -= d
    for i, (p, d) in enumerate(out):
        o = ring((0, 0, 0), size * .62, r, m, None, 20)
        o.data.transform(__import__("mathutils").Matrix.Diagonal((1.45, 1, 1, 1)))
        o.location = p
        o.rotation_mode = "QUATERNION"
        q = d.to_track_quat("X", "Z")
        o.rotation_quaternion = q @ __import__("mathutils").Quaternion((1, 0, 0), pi / 2 * (i % 2) + .3)


def flame(c, h, w, m1="fire", m2="flame"):
    def one(s, mm, y):
        pr = [(0, 0), (.55, .06), (.92, .20), (1.0, .34), (.80, .52), (.50, .70), (.24, .86), (0, 1.0)]
        o = lathe([(r * w * s, z * h * s) for r, z in pr], mm, (c[0], c[1] + y, c[2]), None, 24)
        for v in o.data.vertices:
            k = v.co.z / (h * s)
            v.co.x += w * .34 * sin(k * 5.0) * k
        return o
    one(1.0, m1, 0)
    one(.58, m2, -w * .62)


def skull(c, s, m="bone", eyes=None, jaw=True):
    x, y, z = c
    head = ball((x, y, z + .18 * s), (.52 * s, .58 * s, .50 * s), m)
    face = box((x, y - .30 * s, z - .18 * s), (.58 * s, .46 * s, .42 * s), m, .13 * s)
    for k in (-1, 1):
        e = ball((x + k * .20 * s, y - .56 * s, z + .03 * s), (.145 * s, .16 * s, .13 * s), "black")
        e2 = ball((x + k * .20 * s, y - .56 * s, z + .03 * s), (.14 * s, .22 * s, .125 * s), "black")
        cut(head, e2)
        e.location.y += .09 * s
        ball((x + k * .33 * s, y - .34 * s, z - .13 * s), (.13 * s, .18 * s, .08 * s), m, (0, k * .3, 0))
        if eyes:
            ball((x + k * .20 * s, y - .60 * s, z + .03 * s), .055 * s, eyes)
    plate([(0, .10 * s), (-.07 * s, -.05 * s), (.07 * s, -.05 * s)], .05 * s, "black", (x, y - .535 * s, z - .14 * s), None, .01)
    for i in range(-3, 4):
        box((x + i * .075 * s, y - .52 * s, z - .40 * s), (.066 * s, .07 * s, .12 * s), m, .02 * s)
        if jaw:
            box((x + i * .070 * s, y - .48 * s, z - .55 * s), (.060 * s, .07 * s, .10 * s), m, .02 * s)
    if jaw:
        box((x, y - .30 * s, z - .67 * s), (.46 * s, .40 * s, .15 * s), m, .06 * s)


def crown(m, n=8, h=.55, R=.8, tip=None, gem=None, sharp=.0, base="", lean=.12, w=.5, balls=None):
    """a standing crown: a band and n points"""
    lathe([(R, 0), (R + .03, .03), (R + .03, .22), (R, .25), (R - .06, .25), (R - .06, 0), (R, 0)], base or m)
    for z in (.02, .23):
        ring((0, 0, z), R + .02, .035, base or m)
    for i in range(n):
        a = 2 * pi * (i + .5) / n - pi / 2
        W = 2 * pi * R / n * w
        o = plate([(-W, .20), (-W * (.30 - sharp), .20 + h * .42), (0, .20 + h), (W * (.30 - sharp), .20 + h * .42), (W, .20)], .06, m, (R * cos(a), R * sin(a), 0), None, .012)
        o.rotation_euler = (-lean, 0, a + pi / 2)
        tp = (R * cos(a) * (1 + lean * .9 * h), R * sin(a) * (1 + lean * .9 * h), .20 + h + .02)
        if balls:
            ball(tp, .065, balls)
        if gem:
            ball((cos(a) * (R + .05), sin(a) * (R + .05), .125), (.07, .07, .08), gem if i % 2 else (tip or gem))


# ------------------------------------------------------------------------------------------------ ASHES OF THE DAMNED
def ash_1():      # Cinder Plate: a burned chest plate
    plate([(-.55, .95), (-.28, .80), (.28, .80), (.55, .95), (.82, .70), (.72, .1), (.62, -.55), (.30, -.90), (-.30, -.90), (-.62, -.55), (-.72, .1), (-.82, .70)],
          .09, "ember", bend=lambda x, z: -.55 * cos(x * 1.3) + .08 * z * z)
    for k in (-1, 1):
        for z in (.55, -.35):
            ball((k * .60, -.45, z), .06, "iron")
        tube([(k * .52, -.38, .86), (k * .60, -.1, 1.05), (k * .58, .2, 1.02), (k * .52, .35, .8)], .055, "leather")


def lantern(m, light, light2):
    lathe([(0, -.95), (.50, -.95), (.52, -.88), (.50, -.70), (.36, -.62), (0, -.62)], m)
    lathe([(.30, -.62), (.40, -.35), (.42, -.05), (.34, .25), (.26, .38)], "glass")
    lathe([(.30, .34), (.33, .40), (.30, .48), (.22, .56), (.24, .64), (.14, .72), (0, .74)], m)
    flame((0, 0, -.52), .62, .17, light, light2)
    for k in (-1, 1):
        tube([(k * .44, 0, -.82), (k * .56, 0, -.6), (k * .55, 0, .1), (k * .48, 0, .5), (k * .20, 0, .58)], .035, m)
    tube([(-.50, 0, .30), (-.52, 0, .8), (-.2, 0, 1.18), (.2, 0, 1.18), (.52, 0, .8), (.50, 0, .30)], .022, "iron")
    for a in range(4):
        tube([(.44 * cos(a * pi / 2 + .78), .44 * sin(a * pi / 2 + .78), z) for z in (-.65, -.3, .0, .3)], .014, "iron")
    cyl((.50, 0, -.80), (.64, 0, -.80), .03, "iron")
    ball((.66, 0, -.80), .06, "iron")


def ash_2():      # Farmhand's Lantern
    lantern("rust", "fire", "flame")


def ash_3():      # Dry Canteen
    o = lathe([(0, -.17), (.55, -.17), (.72, -.10), (.75, 0), (.72, .10), (.55, .17), (0, .17)], "canvas", (0, 0, -.12), (pi / 2, 0, 0))
    o.scale = (1, 1, 1.35)
    ring((0, 0, -.12), .75, .045, "leather", (pi / 2, 0, 0))
    cyl((0, 0, .60), (0, 0, .80), .15, "iron")
    cyl((0, 0, .78), (0, 0, .98), .19, "dark")
    chain([(.18, -.05, .88), (.42, -.1, .72), (.50, -.12, .55)], "iron", .012, .05)
    tube([(-.70, 0, .05), (-.95, 0, .6), (-.6, 0, 1.15), (.1, .1, 1.3), (.7, .1, 1.1), (.95, 0, .6), (.70, 0, .05)], .04, "leather")
    plate(star(5, .26, .11), .05, "steel", (0, -.26, -.12))
    tube([(.2, -.26, .42), (.28, -.25, .22), (.2, -.26, .12), (.34, -.25, -.05)], .016, "black")


def ash_4():      # Rusted Trailer Hitch
    box((.10, 0, -.40), (1.35, .34, .30), "rust", .05)
    box((-.72, 0, -.44), (.50, .48, .16), "rust", .05)
    cyl((-.72, 0, -.36), (-.72, 0, -.05), .13, "iron")
    cyl((-.72, 0, -.10), (-.72, 0, -.02), .24, "iron")
    ball((-.72, 0, .26), .33, "steel")
    cyl((.35, -.26, -.40), (.35, .26, -.40), .07, "iron")
    ring((.35, -.30, -.50), .13, .025, "iron", (pi / 2, 0, 0))
    chain([(.70, -.1, -.30), (.85, -.2, .1), (.60, -.2, .35), (.20, -.2, .25), (.05, -.2, -.15)], "rust", .035, .12)


def ash_5():      # Scorched Map
    random.seed(4)
    p = [(-.95, -.65), (-.5, -.70), (0, -.64), (.45, -.72), (.80, -.60), (.72, -.35), (.95, -.1), (.82, .2), (.97, .45), (.75, .72), (.3, .66), (-.2, .73), (-.6, .66), (-.97, .70), (-.93, .2), (-.98, -.2)]
    b = lambda x, z: .10 * abs(((x * 1.5 + 10) % 1) - .5) * 2 + .04 * z
    plate([(x * 1.03 + random.uniform(-.02, .02), z * 1.05) for x, z in p], .02, "burnt", bend=lambda x, z: b(x, z) + .03)
    plate([(x * .92, z * .90) for x, z in p], .02, "paper", bend=b)
    for pts in ([(-.7, .35), (-.4, .2), (-.2, .35), (.1, .15), (.3, -.1), (.55, -.05)], [(-.6, -.4), (-.3, -.3), (-.1, -.05), (.1, .15)], [(.1, .5), (.15, .3), (.1, .15)]):
        tube([(x, b(x, z) - .02, z) for x, z in pts], .014, "wood")
    for k in (-1, 1):
        box((.55, -.02, -.07), (.28, .02, .05), "red", .0, (0, k * .78, 0))
    for x, z in ((.82, -.5), (.86, .1), (.88, .56), (-.2, -.64)):
        ball((x, .02, z), (.05, .03, .05), "fire")


def ash_6():      # Wrecker's Toll: a tow hook with a coin
    chain([(0, 0, 1.15), (0, 0, .55)], "iron", .045, .14)
    ring((0, 0, .42), .15, .06, "rust", (pi / 2, 0, 0))
    tube([(0, 0, .30), (0, 0, .1), (.05, 0, -.10), (.42, 0, -.30), (.42, 0, -.75), (0, 0, -.98), (-.45, 0, -.80), (-.56, 0, -.42), (-.50, 0, -.28)],
         [.12, .12, .13, .15, .16, .16, .13, .07, .015], "rust")
    disc((-.04, -.26, -.46), .30, .06, "gold", (.1, 0, .25))
    ring((-.04, -.29, -.46), .24, .015, "gold", (pi / 2 + .1, 0, .25))
    plate(star(4, .17, .07), .03, "gold", (-.04, -.30, -.46), (.1, 0, .25))


def heart_poly(s=1.0, n=48):
    out = []
    for i in range(n):
        t = 2 * pi * i / n
        out.append((s * .058 * 16 * sin(t) ** 3, s * .058 * (13 * cos(t) - 5 * cos(2 * t) - 2 * cos(3 * t) - cos(4 * t))))
    return out


def puffy(poly, depth, m, c=(0, 0, 0), k=14, rot=None):
    """a flat outline blown up like a pillow"""
    n = len(poly)
    cx, cz = sum(p[0] for p in poly) / n, sum(p[1] for p in poly) / n
    vs, fs = [], []
    for s in (-1, 1):
        for q in range(1, k + 1):
            f = q / k
            for x, z in poly:
                vs.append((cx + (x - cx) * f, s * depth * math.sqrt(max(0, 1 - f ** 2.4)), cz + (z - cz) * f))
        vs.append((cx, s * depth, cz))
    H = k * n + 1
    for s in (0, 1):
        for q in range(k - 1):
            for i in range(n):
                a, b = s * H + q * n + i, s * H + q * n + (i + 1) % n
                fs.append((a, b, b + n, a + n))
        for i in range(n):
            fs.append((s * H + k * n, s * H + i, s * H + (i + 1) % n))
    for i in range(n):
        a, b = (k - 1) * n + i, (k - 1) * n + (i + 1) % n
        fs.append((a, b, b + H, a + H))
    return obj(vs, fs, m, 0, True, c, rot)


def ash_7():      # Ember Heart
    puffy(heart_poly(.95), .46, "lava")
    ring((0, 0, .85), .12, .035, "iron", (pi / 2, 0, 0))


def ash_8():      # Burned Dog Tags
    def tag(c, rot, m):
        p = [(.36 * cos(a) * 1, .62 + .30 * sin(a)) for a in [pi * i / 14 for i in range(15)]] + [(-.36 * cos(a), -.45 - .30 * sin(a)) for a in [pi * i / 14 for i in range(15)]]
        o = plate(p, .05, m, c, rot, .02)
        for i, w in enumerate((.42, .50, .34, .46)):
            b = box((0, -.035, .28 - i * .20), (w, .02, .06), "iron" if m != "iron" else "dark", .008)
            b.parent = o
        h = disc((0, -.03, .78), .06, .03, "black")
        h.parent = o
    tag((.26, .12, -.18), (0, .30, 0), "burnt")
    tag((-.16, -.06, -.14), (0, -.16, 0), "steel")
    chain([(-.06, -.1, .62), (-.55, 0, 1.0), (-.35, .05, 1.35), (.25, .05, 1.35), (.65, 0, 1.0), (.46, .05, .60)], "steel", .016, .05)
    plate([(-.40, -.75), (-.10, -.62), (.02, -.40), (.12, -.60), (.30, -.50), (.22, -.80), (-.10, -.92)], .02, "ember", (-.20, -.12, .06), (0, -.16, 0))


def ash_9():      # Last Match
    a, b = V((-.62, 0, -.95)), V((.28, 0, .30))
    box((a + b) / 2, (.12, .12, (b - a).length), "pale", .015, (0, math.atan2(b.x - a.x, b.z - a.z), 0))
    cyl((.05, 0, -.02), (.29, 0, .31), .075, "burnt")
    ball((.33, 0, .37), (.13, .13, .17), "burnt", (0, .62, 0))
    flame((.34, 0, .26), 1.0, .28)


def ash_10():     # Crown of Ashes
    crown("ember", 7, .70, .80, sharp=.1, w=.48)
    for i in range(10):
        a = i * 2.4
        ball((.9 * cos(a), .9 * sin(a), .05 * (i % 3)), .05, "fire" if i % 3 == 0 else "burnt")


def ash_11():     # Heart of the Damned: a heart in an iron cage
    puffy(heart_poly(.62), .42, "lava", (0, 0, -.05))
    tube([(.08, 0, .40), (.10, 0, .62), (.28, 0, .72), (.42, 0, .62)], .085, "red")
    tube([(-.10, 0, .40), (-.14, 0, .58), (-.22, .05, .70)], .07, "red")
    for i in range(8):
        a = i * pi / 4 + .2
        tube([(.10 * cos(a), .10 * sin(a), 1.02), (.62 * cos(a), .62 * sin(a), .80), (.88 * cos(a), .88 * sin(a), .0), (.62 * cos(a), .62 * sin(a), -.80), (.10 * cos(a), .10 * sin(a), -1.02)], .035, "dark")
        cyl((.74 * cos(a), .74 * sin(a), 0), (1.12 * cos(a), 1.12 * sin(a), 0), .07, "iron", .004)
    ring((0, 0, 0), .78, .045, "iron")
    for z in (-1, 1):
        ball((0, 0, z * 1.02), .14, "iron")
    cyl((0, 0, 1.05), (0, 0, 1.35), .09, "iron", .004)
    cyl((0, 0, -1.05), (0, 0, -1.35), .09, "iron", .004)


# ------------------------------------------------------------------------------------------------ ASTRA MALORUM
def ast_1():      # Cracked Lens
    ring((0, 0, .15), .78, .11, "brass", (pi / 2, 0, 0))
    ring((0, -.06, .15), .66, .03, "dark", (pi / 2, 0, 0))
    disc((0, .02, .15), .70, .05, "blue")
    c = (.15, .28)
    random.seed(3)
    for i in range(8):
        a = i * pi / 4 + random.uniform(-.2, .2)
        pts = [(c[0], -.03, c[1])]
        for k in (1, 2, 3):
            x, z = c[0] + cos(a) * k * .26 + random.uniform(-.04, .04), c[1] + sin(a) * k * .26 + random.uniform(-.04, .04)
            if math.hypot(x, z - .15) < .68:
                pts.append((x, -.03, z))
        if len(pts) > 1:
            for p, q in zip(pts, pts[1:]):
                tube([p, q], .011, "white")
    for i in range(8):
        a = i * pi / 4
        ball((.78 * cos(a), -.10, .15 + .78 * sin(a)), .035, "gold")
    cyl((0, 0, -.72), (0, 0, -1.2), .085, "wood", .10)
    cyl((0, 0, -.64), (0, 0, -.76), .12, "brass")


def ast_2():      # Star Chart
    disc((0, 0, 0), .98, .07, "brass")
    disc((0, -.03, 0), .88, .05, "blue")
    for R in (.84, .60, .34):
        ring((0, -.06, 0), R, .012, "gold", (pi / 2, 0, 0))
    S = [(-.55, .35), (-.25, .52), (.05, .30), (.12, -.05), (-.22, -.18), (.45, -.28), (.62, .12), (-.10, -.60), (-.58, -.25), (.40, .55)]
    for a, b in ((0, 1), (1, 2), (2, 3), (3, 4), (3, 5), (5, 6), (4, 8), (4, 7), (2, 9)):
        tube([(S[a][0], -.07, S[a][1]), (S[b][0], -.07, S[b][1])], .010, "white")
    for i, (x, z) in enumerate(S):
        plate(star(4, .10 if i % 3 else .14, .03), .02, "flame" if i % 3 == 0 else "gold", (x, -.085, z), None, 0)
    for i in range(24):
        a = i * pi / 12
        box((.93 * cos(a), -.05, .93 * sin(a)), (.07, .02, .015), "dark", 0, (0, -a, 0))


def boot(x, y, rz):
    objs = [cyl((0, 0, -.35), (0, .02, .75), .27, "iron", .30), box((0, -.28, -.58), (.50, 1.0, .36), "iron", .15), box((0, -.28, -.84), (.60, 1.16, .20), "dark", .05),
            ring((0, .02, .75), .30, .06, "dark"), ring((0, 0, .25), .29, .04, "leather"), ring((0, 0, -.12), .29, .04, "leather"), box((0, -.30, .25), (.14, .06, .13), "brass", .02),
            box((0, -.29, -.12), (.14, .06, .13), "brass", .02), ball((0, -.66, -.42), (.24, .20, .12), "steel")]
    e = bpy.data.objects.new("e", None)
    bpy.context.collection.objects.link(e)
    for o in objs:
        o.parent = e
    e.location, e.rotation_euler = (x, y, 0), (0, 0, rz)


def ast_3():      # Lead Boots
    boot(-.36, -.05, -.55)
    boot(.38, .25, -.35)


def ast_4():      # Dead Orrery
    lathe([(0, -1.0), (.45, -1.0), (.45, -.93), (.18, -.85), (.08, -.7), (.06, -.2), (0, -.2)], "brass")
    ball((0, 0, 0), .24, "stone")
    for R, t, m, r, a in ((.50, .25, "copper", .08, .6), (.76, -.18, "teal", .11, 3.6), (1.0, .10, "bone", .095, 5.6)):
        ring((0, 0, 0), R, .018, "brass", (t, t * .7, 0))
        o = ball((0, 0, 0), r, m)
        import mathutils
        p = mathutils.Euler((t, t * .7, 0)).to_matrix() @ V((R * cos(a), R * sin(a), 0))
        o.location = p
    ring((0, 0, 0), .78, .03, "dark", (pi / 2 + .1, 0, .5))


def ast_5():      # Thin Air: an empty oxygen bottle
    lathe([(0, -1.0), (.30, -1.0), (.36, -.92), (.36, .30), (.30, .50), (.14, .62), (.12, .70), (0, .70)], "white")
    for z in (-.60, .05):
        lathe([(.365, z - .06), (.375, z - .05), (.375, z + .05), (.365, z + .06)], "teal")
    cyl((0, 0, .66), (0, 0, .92), .10, "brass")
    cyl((0, 0, .92), (0, 0, 1.0), .20, "red")
    cyl((0, 0, .80), (.36, -.05, .80), .05, "brass")
    disc((.50, -.12, .80), .22, .10, "steel")
    disc((.50, -.18, .80), .18, .02, "white")
    tube([(.50, -.20, .80), (.39, -.20, .69)], .016, "red")
    for i in range(7):
        a = -pi * .25 + i * pi / 4
        ball((.50 + .14 * cos(a), -.195, .80 + .14 * sin(a)), .013, "black")
    tube([(-.08, 0, .80), (-.45, 0, .85), (-.65, -.1, .4), (-.55, -.2, -.3), (-.70, -.25, -.75), (-.95, -.2, -.95)], .05, "black")
    plate([(-.16, .12), (.16, .12), (.12, -.14), (0, -.20), (-.12, -.14)], .10, "dark", (-.95, -.2, -.98), None, .03)


def coin(R=.95, m="gold"):
    disc((0, 0, 0), R, .16, m, None, .04)
    ring((0, -.08, 0), R * .90, .045, m, (pi / 2, 0, 0))


def ast_6():      # Void Coin
    coin(.95, "dark")
    ball((0, -.04, 0), (.34, .16, .34), "black")
    ring((0, -.12, 0), .40, .035, "purple", (pi / 2, 0, 0))
    for k in range(3):
        a0 = k * 2 * pi / 3
        tube([((.44 + .09 * i / 2) * cos(a0 + i * .32), -.11, (.44 + .09 * i / 2) * sin(a0 + i * .32)) for i in range(6)], [.05, .045, .04, .03, .02, .008], "purple")
    for i in range(16):
        a = i * pi / 8
        ball((.84 * cos(a), -.13, .84 * sin(a)), .028, "steel")


def ast_7():      # Black Telescope
    d = V((.80, -.35, .42)).normalized()
    p = lambda t: tuple(V((0, 0, .25)) + d * t)
    cyl(p(-.95), p(-.35), .12, "black")
    cyl(p(-.40), p(.20), .17, "black")
    cyl(p(.15), p(.95), .24, "black", .27)
    for t, r in ((-.95, .14), (-.38, .18), (.17, .245), (.92, .29)):
        cyl(p(t - .04), p(t + .05), r, "brass")
    cyl(p(.965), p(.985), .23, "blue")
    for a in (.4, 2.4, 4.4):
        cyl((0, 0, .12), (.62 * cos(a), .62 * sin(a), -1.0), .05, "wood", .035)
        ball((.62 * cos(a), .62 * sin(a), -1.0), .05, "brass")
    ball((0, 0, .10), .12, "brass")


def ast_8():      # Red Comet
    ball((-.45, -.1, -.42), (.42, .42, .42), "lava")
    random.seed(5)
    for i in range(16):
        a = random.uniform(0, 2 * pi)
        r = random.uniform(.05, .36)
        s = V((-.45 + r * cos(a) * .9, .0 + .2 * sin(a), -.42 - r * cos(a) * .9))
        L = random.uniform(.8, 1.75) * (1.1 - r)
        crystal(s, s + V((L * .82, .1, L * .80)), random.uniform(.05, .11), "redglow" if i % 3 else "fire", 5)


def ast_9():      # Silent Observatory
    cyl((0, 0, -.95), (0, 0, -.25), .80, "stone", n=48)
    for z in (-.95, -.25):
        ring((0, 0, z), .82, .06, "stone")
    o = lathe([(.78 * cos(pi / 2 * i / 16), .78 * sin(pi / 2 * i / 16)) for i in range(17)], "green", (0, 0, -.22))
    s = box((.12, -.5, .25), (.26, 1.2, 1.1), None, 0)
    cut(o, s)
    ball((0, 0, -.22), .70, "black")
    cyl((.10, -.1, .05), (.20, -.88, .62), .10, "brass", .13)
    for i in range(7):
        a = -pi / 2 + (i - 3) * .48
        box((.80 * cos(a), .80 * sin(a), -.58), (.14, .06, .28), "flame" if i == 4 else "black", .02, (0, 0, a + pi / 2))
    box((0, -.85, -.80), (.30, .10, .34), "wood", .03)


def ast_10():     # Crown of Stars
    lathe([(.80, 0), (.83, .03), (.83, .20), (.80, .23), (.74, .23), (.74, 0), (.80, 0)], "steel")
    for i in range(7):
        a = 2 * pi * i / 7 - pi / 2
        h = .82 if i == 0 else .62
        tube([(.80 * cos(a), .80 * sin(a), .15), (.90 * cos(a), .90 * sin(a), h)], .03, "steel")
        o = plate(star(5 if i else 8, .23 if i else .32, .09 if i else .12), .07, "gold", (.93 * cos(a), .93 * sin(a), h + .08), (0, 0, a + pi / 2))
        ball((.97 * cos(a), .97 * sin(a), h + .08), .05, "cyan")
        ball((.84 * cos(a + .45), .84 * sin(a + .45), .115), .06, "blue")


def ast_11():     # The Evil Star
    for i in range(12):
        a = 2 * pi * i / 12 + pi / 2
        L = 1.15 if i % 2 == 0 else .74
        crystal((.25 * cos(a), .05, .25 * sin(a)), (L * cos(a), .05, L * sin(a)), .15 if i % 2 == 0 else .11, "hell", 4)
    ball((0, 0, 0), (.46, .40, .46), "hell")
    ball((0, -.34, 0), (.30, .12, .19), "redglow")
    ball((0, -.44, 0), (.05, .04, .16), "black")
    ring((0, -.28, 0), .40, .035, "gold", (pi / 2, 0, 0))


# ------------------------------------------------------------------------------------------------ PARADOX JUNCTION
def clock_face(c, R, hands, num=12, m="white", y=-.0):
    x, yy, z = c
    disc((x, yy, z), R, .03, m)
    for i in range(num):
        a = 2 * pi * i / num + pi / 2
        box((x + R * .82 * cos(a), yy - .02, z + R * .82 * sin(a)), (R * (.20 if i % 3 == 0 else .10), .02, R * .045), "black", 0, (0, -a, 0))
    for a, L, w, mm in hands:
        tube([(x - .12 * R * cos(a), yy - .035, z - .12 * R * sin(a)), (x + L * R * cos(a), yy - .035, z + L * R * sin(a))], w * R, mm)
    ball((x, yy - .04, z), R * .07, "gold")


def par_1():      # Stopped Watch: an old pocket watch
    lathe([(0, -.12), (.70, -.12), (.78, -.05), (.78, .05), (.70, .12), (0, .12)], "gold", (0, 0, -.18), (pi / 2, 0, 0))
    ring((0, -.10, -.18), .70, .05, "gold", (pi / 2, 0, 0))
    clock_face((0, -.125, -.18), .66, ((2.2, .50, .045, "black"), (1.25, .74, .03, "black")))
    cyl((0, 0, .58), (0, 0, .74), .09, "gold")
    cyl((0, 0, .72), (0, 0, .84), .13, "gold")
    ring((0, 0, .94), .17, .03, "gold", (pi / 2, 0, 0))
    chain([(.12, 0, 1.05), (.55, 0, 1.15), (.95, 0, .85), (1.02, 0, .3), (.90, 0, -.2)], "gold", .022, .07)
    tube([(-.35, -.16, .22), (-.1, -.16, .02), (-.18, -.16, -.2), (.2, -.16, -.42), (.15, -.16, -.65)], .010, "dark")


def par_2():      # Torn Ticket
    L = [(-1.0, .42), (-1.0, .12), (-.90, .05), (-.90, -.05), (-1.0, -.12), (-1.0, -.42), (.02, -.42), (-.06, -.28), (.06, -.14), (-.05, .0), (.07, .15), (-.03, .28), (.05, .42)]
    R = [(.05, .42), (-.03, .28), (.07, .15), (-.05, 0), (.06, -.14), (-.06, -.28), (.02, -.42), (.95, -.42), (.95, -.12), (.85, -.05), (.85, .05), (.95, .12), (.95, .42)]
    a = plate(L, .03, "red", (-.08, 0, .12), (0, -.22, 0), .004)
    b = plate(R, .03, "red", (.14, -.04, -.16), (0, -.42, 0), .004)
    for o, x0, x1 in ((a, -.84, -.12), (b, .14, .80)):
        for z in (.32, -.32):
            q = box(((x0 + x1) / 2, -.02, z), (x1 - x0, .012, .02), "gold", 0)
            q.parent = o
        q = plate(star(5, .20, .085), .02, "gold", ((x0 + x1) / 2, -.025, .02), None, 0)
        q.parent = o


def par_3():      # Test Dummy Hand
    m = "yellow"
    cyl((0, 0, -1.15), (0, 0, -.72), .20, m, .22)
    ball((0, 0, -.66), .20, "black")
    box((0, 0, -.28), (.70, .26, .66), m, .10)
    for i, (x, h, t) in enumerate(((-.27, .40, -.12), (-.09, .50, -.04), (.09, .47, .05), (.27, .34, .14))):
        b = V((x, 0, .06))
        d = V((sin(t), 0, cos(t)))
        ball(b, .10, "black")
        cyl(b + d * .05, b + d * (.05 + h * .5), .085, m)
        ball(b + d * (.10 + h * .5), .085, "black")
        cyl(b + d * (.14 + h * .5), b + d * (.14 + h), .080, m, .07)
        ball(b + d * (.14 + h), .072, m)
    ball((.36, -.04, -.32), .11, "black")
    cyl((.38, -.05, -.30), (.62, -.12, -.06), .09, m)
    ball((.64, -.12, -.03), .09, "black")
    cyl((.66, -.13, 0), (.76, -.15, .20), .08, m)
    ball((.76, -.15, .20), .08, m)
    for q in range(4):                                             # the crash test mark
        o = lathe([(0, 0), (.17, 0)], "black" if q % 2 else "white", (0, -.14, -.28), (pi / 2, 0, 0), 12, 0, pi / 2)
        o.rotation_euler = (pi / 2, q * pi / 2, 0)


def par_4():      # Yesterday's Paper
    for i in range(5):
        box((-.02 * i, .035 * i, -.03 * i), (1.50, .03, 1.70), "paper" if i % 2 == 0 else "white", .008, (0, -.12 + .015 * i, 0))
    e = bpy.data.objects.new("e", None)
    bpy.context.collection.objects.link(e)
    L = [box((0, -.025, .66), (1.30, .012, .20), "black", 0), box((0, -.025, .48), (1.30, .012, .02), "black", 0), box((-.30, -.025, .13), (.68, .012, .52), "dark", 0),
         ball((-.30, -.035, .10), (.20, .02, .12), "flame"), box((-.30, -.04, -.02), (.06, .02, .2), "flame", .01)]
    for i in range(8):
        L.append(box((.37, -.025, .36 - i * .075), (.50 if i % 3 else .40, .010, .028), "dark", 0))
    for i in range(7):
        for x in (-.42, 0.0, .42):
            L.append(box((x, -.025, -.26 - i * .075), (.36 if (i + int(x * 10)) % 4 else .25, .010, .028), "dark", 0))
    for o in L:
        o.parent = e
    e.rotation_euler = (0, -.12, 0)


def par_5():      # Broken Crosswalk: the walk light
    box((0, .05, 0), (1.25, .40, 1.45), "yellow", .07)
    box((0, -.14, 0), (1.08, .06, 1.28), "black", .03)
    box((0, -.30, .74), (1.25, .50, .06), "yellow", .02)
    m = "redglow"
    disc((.0, -.19, .42), .12, .03, m)
    for a, b, r in (((0, .26), (.02, -.08), .085), ((0, .20), (-.22, -.02), .04), ((-.22, -.02), (-.16, -.16), .035), ((0, .20), (.24, .04), .04), ((.24, .04), (.34, -.06), .035),
                    ((.02, -.08), (-.14, -.30), .05), ((-.14, -.30), (-.26, -.50), .045), ((.02, -.08), (.16, -.28), .05), ((.16, -.28), (.18, -.52), .045)):
        tube([(a[0], -.19, a[1]), (b[0], -.19, b[1])], r, m)
    for p in ([(-.50, .50), (-.25, .28), (-.30, .05), (-.02, -.18), (.10, -.48)], [(-.25, .28), (.10, .33), (.48, .55)], [(-.02, -.18), (.30, -.12), (.50, -.32)]):
        for a, b in zip(p, p[1:]):
            tube([(a[0], -.23, a[1]), (b[0], -.23, b[1])], .014, "white")
    cyl((0, .1, -.72), (0, .1, -1.25), .10, "iron")


def par_6():      # Echo Coil
    lathe([(0, -1.0), (.60, -1.0), (.62, -.92), (.55, -.78), (.30, -.74), (0, -.74)], "dark")
    cyl((0, 0, -.75), (0, 0, .48), .16, "white")
    n = 13
    tube([(.24 * cos(t * .5), .24 * sin(t * .5), -.68 + 1.08 * t / (n * 12.5)) for t in range(int(n * 12.5))], .032, "copper", res=3)
    lathe([(.22 + .16 * cos(2 * pi * i / 20), .16 * sin(2 * pi * i / 20)) for i in range(21)], "steel", (0, 0, .62))
    ball((0, 0, .74), .16, "steel")
    random.seed(8)
    for a in (.1, 1.4, 2.9, 4.0, 5.2):
        p = V((.36 * cos(a), .36 * sin(a), .66))
        d = V((cos(a), sin(a) * .5, random.uniform(-.2, .8))).normalized()
        for _ in range(5):
            q = p + d * .16 + V((random.uniform(-.10, .10), 0, random.uniform(-.10, .10)))
            tube([p, q], .018, "cyan")
            p = q


def par_7():      # Split Second: a stopwatch cut in two
    for s in (-1, 1):
        a0 = pi / 2 + .25 if s < 0 else -pi / 2 + .25
        c = V((s * .17, 0, s * -.12 - .1))
        arc = [(.80 * cos(a0 + pi * i / 28), .80 * sin(a0 + pi * i / 28)) for i in range(29)]
        plate(arc, .28, "steel", c, None, .05)
        plate([(x * .84 + .01 * s, z * .84) for x, z in arc], .02, "white", c + V((0, -.15, 0)), None, 0)
        for i in range(1, 12):
            a = a0 + pi * i / 12
            box(c + V((.60 * cos(a), -.165, .60 * sin(a))), (.12 if i % 3 == 0 else .07, .01, .03), "black", 0, (0, -a, 0))
        o = bpy.data.objects.new("e", None)
        bpy.context.collection.objects.link(o)
    tube([(.17, -.19, -.22), (.62, -.19, .10)], .025, "red")
    tube([(-.17, -.19, .02), (-.42, -.19, .34)], .035, "black")
    cyl((-.28, 0, .78), (-.34, 0, 1.02), .10, "steel")
    cyl((-.33, 0, 1.0), (-.36, 0, 1.12), .16, "dark")
    for i in range(7):
        t = -.75 + i * .25
        x, z = t * -.26 + .02 * (-1) ** i, t
        ball((x, -.05, z - .1), .035 + .015 * (i % 2), "cyan")
    tube([((-.26 * t) + .05 * (-1) ** k, -.02, t - .1) for k, t in enumerate([-.8, -.55, -.3, -.05, .2, .45, .8])], .022, "cyan")


def par_8():      # Wrong Timeline: an arrow that loops back
    n = 40
    pts = []
    for i in range(n):
        t = -.3 + (2 * pi - .45) * i / (n - 1)
        pts.append((1.0 * sin(t), .16 * cos(t), .62 * sin(2 * t)))
    tube(pts, .105, "steel")
    for i in range(6, n - 2, 5):
        ball(V(pts[i]) + V((0, -.09, 0)), .05, "cyan")
    d = (V(pts[-1]) - V(pts[-3])).normalized()
    cyl(V(pts[-1]) - d * .02, V(pts[-1]) + d * .42, .27, "redglow", .004)
    ball(pts[0], .16, "dark")


def par_9():      # Fallout Badge
    disc((0, 0, 0), .95, .12, "black", None, .04)
    disc((0, -.05, 0), .86, .06, "yellow")
    ring((0, -.06, 0), .90, .05, "steel", (pi / 2, 0, 0))
    disc((0, -.10, 0), .13, .03, "black")
    for k in range(3):
        a0 = pi / 2 + k * 2 * pi / 3 - pi / 6
        p = [(.72 * cos(a0 + pi / 3 * i / 10), .72 * sin(a0 + pi / 3 * i / 10)) for i in range(11)] + [(.22 * cos(a0 + pi / 3 * i / 10), .22 * sin(a0 + pi / 3 * i / 10)) for i in range(10, -1, -1)]
        plate(p, .03, "black", (0, -.10, 0), None, 0)
    for x, z in ((.5, .6), (-.62, .35), (.3, -.7)):
        ball((x, -.08, z), (.07, .02, .05), "rust")


def gear(c, R, r, n, t, m, rot=None):
    p = []
    for i in range(n):
        for da, q in ((-.30, r), (-.18, R), (.18, R), (.30, r)):
            a = 2 * pi * (i + da) / n
            p.append((q * cos(a), q * sin(a)))
    return plate(p, t, m, c, rot, .01)


def par_10():     # Crown of Hours
    lathe([(.80, 0), (.83, .03), (.83, .22), (.80, .25), (.74, .25), (.74, 0), (.80, 0)], "brass")
    for i in range(9):
        a = 2 * pi * i / 9 - pi / 2
        if i == 0:
            continue
        gear((.84 * cos(a), .84 * sin(a), .42), .27, .21, 12, .07, "copper" if i % 2 else "gold", (0, 0, a + pi / 2))
        cyl((.80 * cos(a), .80 * sin(a), .42), (.91 * cos(a), .91 * sin(a), .42), .06, "dark")
        cyl((.84 * cos(a), .84 * sin(a), .62), (.90 * cos(a), .90 * sin(a), .98), .05, "gold", .004)
    disc((0, -.86, .52), .42, .12, "gold")
    clock_face((0, -.93, .52), .36, ((pi / 2, .55, .06, "black"), (pi / 2 + .5, .80, .045, "red")))
    cyl((0, -.86, .92), (0, -.88, 1.28), .08, "gold", .004)


def par_11():     # The Paradox: the triangle that cannot be, with a clock heart
    R, w = 1.12, .26
    A = [V((R * cos(pi / 2 + k * 2 * pi / 3), 0, R * sin(pi / 2 + k * 2 * pi / 3) - .12)) for k in range(3)]
    # each side runs in front of one neighbour and behind the other
    for k in range(3):
        a, b = A[k], A[(k + 1) % 3]
        d = (b - a).normalized()
        nrm = V((-d.z, 0, d.x))
        p, q = a - d * .30, b + d * .06
        vs = []
        for (pt, y) in ((p, -.22), (q, .22)):
            for s, yy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                vs.append(pt + nrm * (s * w / 2) + V((0, y + yy * .12, 0)))
        obj(vs, [(0, 1, 2, 3), (4, 7, 6, 5), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)], ("steel", "brass", "voidm")[k], .03)
    ball((0, 0, -.12), .24, "purple")
    ring((0, 0, -.12), .34, .022, "gold", (pi / 2 + .5, .3, 0))
    ring((0, 0, -.12), .36, .022, "gold", (pi / 2 - .6, -.4, 0))


# ------------------------------------------------------------------------------------------------ TOTENREICH
def tot_1():      # Grave Nail
    d = V((.42, 0, .90)).normalized()
    b = V((-.48, 0, -1.02))
    crystal(b + d * 1.85, b, .13, "rust", 4)
    cyl(b + d * 1.80, b + d * 1.95, .20, "rust", .30, 8)
    cyl(b + d * 1.95, b + d * 2.06, .30, "iron", .20, 8)
    tube([b + d * 1.2 + V((.18 * cos(t), .18 * sin(t), .05 * t)) for t in [i * .7 for i in range(14)]], .032, "rope")
    ball(b + d * .05, (.05, .05, .09), "red")


def tot_2():      # Bone Whistle
    a, b = V((-.85, 0, -.45)), V((.75, 0, .45))
    d = (b - a).normalized()
    o = cyl(a, b, .17, "bone", .15)
    for k in (.14, -.14):
        ball(a + V((k * .4, 0, k)), .17, "bone")
        ball(b + V((-k * .4 + .03, 0, k)), .15, "bone")
    for t in (.60, .85, 1.10):
        ball(a + d * t + V((.035, -.155, -.03)), (.06, .035, .06), "black")
    box(a + d * .34 + V((.02, -.15, 0)), (.18, .06, .10), "black", .01, (0, -.5, 0))
    for t in (.48, 1.32):
        for k in range(3):
            r = ring(a + d * (t + k * .04), .175, .022, "leather")
            r.rotation_mode, r.rotation_quaternion = "QUATERNION", d.to_track_quat("Z", "Y")
    tube([a + d * 1.4, V((.6, -.1, -.2)), V((.35, -.15, -.6)), V((.0, -.1, -.75)), V((-.2, 0, -.95))], .022, "leather")
    crystal((-.2, 0, -.92), (-.26, 0, -1.25), .07, "bone", 5)


def tot_3():      # Wet Powder: a powder horn
    P = [(-.78, 0, .35), (-.70, 0, -.15), (-.35, 0, -.52), (.15, 0, -.50), (.55, 0, -.15), (.75, 0, .35), (.80, 0, .70)]
    tube(P, [.34, .34, .30, .23, .16, .10, .07], "bone")
    cyl((-.80, 0, .30), (-.78, 0, .44), .37, "brass")
    cyl((.79, 0, .60), (.81, 0, .76), .09, "brass")
    cyl((.81, 0, .75), (.82, 0, .92), .05, "wood")
    tube([(-.75, 0, .42), (-.45, .1, .95), (.1, .1, 1.1), (.55, 0, .95), (.74, 0, .55)], .032, "leather")
    for x, z, r in ((.02, -.86, .09), (.10, -1.08, .06), (-.22, -.98, .07)):
        ball((x, -.1, z), (r, r, r * 1.35), "blue")
    tube([(-.1, -.28, -.45), (-.3, -.31, -.35), (-.45, -.31, -.15)], .02, "dark")


def tot_4():      # Iron Muzzle
    for i in range(7):
        a = -pi / 2 + (i - 3) * .42
        tube([(.50 * cos(a), .50 * sin(a), .40), (.56 * cos(a), .62 * sin(a), .0), (.36 * cos(a), .50 * sin(a), -.55), (.1 * cos(a), .25 * sin(a), -.72)], .042, "iron")
    for z, R, s in ((.42, .52, 1), (.02, .57, 1.05), (-.36, .46, 1)):
        tube([(R * cos(a), R * s * sin(a), z) for a in [pi * .95 + pi * 1.10 * i / 14 for i in range(15)]], .05, "rust")
    for k in (-1, 1):
        tube([(k * .50, .0, .42), (k * .66, .25, .62), (k * .62, .50, .85), (k * .3, .62, 1.0), (0, .62, 1.04)], .065, "leather")
        ball((k * .52, -.04, .42), .08, "brass")
    box((0, -.56, .45), (.20, .10, .24), "brass", .04)
    disc((0, -.62, .47), .045, .03, "black")
    box((0, -.62, .41), (.03, .03, .09), "black", 0)


def tot_5():      # Undertaker's Fee: two coins and a purse
    lathe([(0, -.75), (.45, -.72), (.66, -.45), (.62, -.10), (.36, .18), (.22, .30), (.36, .50), (.42, .58), (.36, .56), (.18, .32), (0, .30)], "leather",
          wob=lambda a, z: 1 + (.07 * sin(a * 9) if z > .0 else .02 * sin(a * 5)))
    ring((0, 0, .28), .25, .04, "rope")
    tube([(.2, -.2, .28), (.42, -.35, .10), (.35, -.45, -.15), (.45, -.5, -.3)], .028, "rope")
    for c, r in (((-.62, -.55, -.52), (.25, 0, -.25)), ((.30, -.75, -.66), (-.75, 0, .3))):
        disc(c, .30, .06, "steel", r)
        skull_c = V(c) + V((0, -.05, 0))
        ball(skull_c, (.11, .03, .10), "dark", r)
    disc((-.15, -.80, -.80), .28, .06, "brass", (-1.2, 0, 0))


COFFIN = [(-.28, 1.0), (.28, 1.0), (.52, .45), (.30, -1.0), (-.30, -1.0), (-.52, .45)]


def tot_6():      # Empty Coffin
    e = bpy.data.objects.new("e", None)
    bpy.context.collection.objects.link(e)
    L = [plate(COFFIN, .10, "wood", (0, .22, 0), None, .02), plate([(x * .84, z * .91) for x, z in COFFIN], .03, "red", (0, .15, 0), None, .0)]
    for i in range(6):
        a, b = COFFIN[i], COFFIN[(i + 1) % 6]
        mx, mz = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        L.append(box((mx, .02, mz), (math.dist(a, b) + .05, .42, .07), "wood", .015, (0, -math.atan2(b[1] - a[1], b[0] - a[0]), 0)))
    lid = plate(COFFIN, .09, "wood", (.62, -.05, -.10), (0, .22, -.75), .02)
    c1, c2 = box((0, -.07, .30), (.09, .04, .80), "brass", .01), box((0, -.07, .42), (.40, .04, .09), "brass", .01)
    c1.parent = c2.parent = lid
    for o in L:
        o.parent = e
    e.location, e.rotation_euler = (-.25, 0, 0), (0, -.10, .25)


def mask_mesh(m, fn, w=.62, h=.90, dep=.48, c=(0, 0, 0)):
    """half an egg that faces you; fn(u, v) pushes the surface to you (u, v = -1..1)"""
    N = 72
    vs, fs, idx = [], [], {}
    for i in range(N + 1):
        for j in range(N + 1):
            a, b = -1 + 2 * i / N, -1 + 2 * j / N
            u, v = a * math.sqrt(1 - b * b / 2), b * math.sqrt(1 - a * a / 2)      # square -> disc
            r = min(1.0, math.hypot(u, v))
            y = -dep * math.sqrt(max(0, 1 - r * r)) - fn(u, v) * (1 - r ** 8)
            wid = w * (1 + .16 * v if v < 0 else 1)
            idx[i, j] = len(vs)
            vs.append((u * wid, y, v * h))
    for i in range(N):
        for j in range(N):
            fs.append((idx[i, j], idx[i + 1, j], idx[i + 1, j + 1], idx[i, j + 1]))
    o = obj(vs, fs, m, 0, True, c)
    s = o.modifiers.new("s", "SOLIDIFY")
    s.thickness, s.offset = .05, 0
    return o


def gs(x, s):
    return math.exp(-(x / s) ** 2)


def tot_7():      # Death Mask
    def f(u, v):
        a = abs(u)
        return (.17 * gs(a, .13) * gs(v + .05, .24) + .06 * gs(v - .28, .10) * gs(a - .3, .30) - .13 * gs(a - .34, .17) * gs(v - .10, .11) + .07 * gs(a - .32, .13) * gs(v - .08, .07)
                + .07 * gs(a, .24) * gs(v + .46, .05) + .06 * gs(a, .20) * gs(v + .60, .05) - .03 * gs(v + .53, .02) * gs(a, .24) - .06 * gs(a - .50, .16) * gs(v + .35, .22) + .06 * gs(a, .20) * gs(v + .80, .12))
    mask_mesh("bone", f)
    for k in (-1, 1):
        tube([(k * .10, -.47, .07), (k * .20, -.50, .04), (k * .30, -.43, .07)], .010, "dark")
    tube([(.15, -.55, .72), (.20, -.52, .50), (.12, -.60, .35), (.24, -.50, .18)], .012, "dark")
    ball((-.28, -.43, -.10), (.035, .02, .10), "red")


def bell(m, c=(0, 0, 0), s=1.0):
    return lathe([(r * s, z * s) for r, z in ((0, .60), (.22, .58), (.34, .45), (.40, .10), (.50, -.25), (.70, -.52), (.72, -.60), (.64, -.60), (.46, -.28), (.34, .1), (0, .45))], m, c)


def tot_8():      # Restless Bell: a grave bell on its post
    cyl((-.75, .1, -1.1), (-.75, .1, 1.05), .09, "wood")
    box((-.15, .1, .95), (1.5, .16, .15), "wood", .03)
    tube([(-.72, .1, .45), (-.5, .1, .7), (-.25, .1, .92)], .05, "wood")
    e = bpy.data.objects.new("e", None)
    bpy.context.collection.objects.link(e)
    for o in (bell("green", (0, 0, -.75), .85), ball((.14, 0, -1.30), .13, "iron"), cyl((0, 0, -.25), (0, 0, 0), .06, "iron"), ring((0, 0, -.62), .345, .025, "brass"), ring((0, 0, -1.20), .58, .03, "brass")):
        o.parent = e
    e.location, e.rotation_euler = (.28, .1, .85), (0, -.38, 0)
    for k, (R, a0) in enumerate(((.55, -.2), (.72, -.2))):
        tube([(.62 + R * .5 * cos(a0 + i * .14), -.1, -.35 + R * sin(a0 + i * .14)) for i in range(6)], .022, "cyan")


def tot_9():      # Sealed Crypt
    arch = [(-.75, -1.0), (.75, -1.0), (.75, .35)] + [(.75 * cos(pi * i / 16), .35 + .65 * sin(pi * i / 16)) for i in range(1, 16)] + [(-.75, .35)]
    plate(arch, .36, "stone", (0, .12, 0), None, .05)
    plate([(x * .78, z * .86 - .06) for x, z in arch], .12, "dark", (0, -.06, 0), None, .03)
    for x in (-.30, .30):
        plate([(x - .25, -.86), (x + .25, -.86), (x + .25, .60 - .25 * (x > 0) * 0), (x - .25, .60)], .10, "moss", (0, -.12, -.03), None, .03)
    box((0, .05, -1.05), (1.8, .70, .14), "stone", .04)
    for k in (-1, 1):
        chain([(k * .72, -.24, .48), (0, -.30, -.15), (-k * .72, -.24, -.72)], "iron", .035, .11)
    box((0, -.38, -.15), (.32, .14, .28), "brass", .04)
    tube([(-.10, -.38, -.03), (-.10, -.38, .14), (.10, -.38, .14), (.10, -.38, -.03)], .032, "steel")
    ball((0, -.46, -.16), (.04, .02, .05), "black")


def tot_10():     # Crown of Bone
    lathe([(.80, 0), (.84, .04), (.82, .20), (.78, .22), (.72, .20), (.72, 0), (.80, 0)], "bone", wob=lambda a, z: 1 + .02 * sin(a * 11))
    for i in range(11):
        a = 2 * pi * i / 11 - pi / 2
        c, s = cos(a), sin(a)
        h = 1.02 if i == 0 else .80 if i % 2 else .62
        tube([(.80 * c, .80 * s, .10), (.92 * c, .92 * s, .35), (.98 * c, .98 * s, h * .75), (.86 * c, .86 * s, h)], [.085, .075, .05, .008], "bone")
    for i in range(4):
        a = -pi / 2 + (i - 1.5) * .48
        ball((.88 * cos(a), .88 * sin(a), .11), .055, "dark")
    skull((0, -.82, .34), .34, "bone", "redglow")


def tot_11():     # Lord of the Dead: hooded skull with a scythe
    skull((0, -.10, .10), .92, "bone", "lime")
    lathe([(.86, -1.05), (.80, -.60), (.70, .0), (.68, .35), (.56, .72), (.30, .98), (0, 1.12)], "black", (0, .12, .0), (0, 0, -pi / 2 + .95), 40, 0, 2 * pi - 1.9)
    tube([(.56, -.55, -1.0), (.62, -.50, -.3), (.60, -.45, .3), (.42, -.42, .75), (.0, -.36, 1.02), (-.42, -.42, .75), (-.60, -.45, .3), (-.62, -.50, -.3), (-.56, -.55, -1.0)], .075, "dark")
    cyl((.98, -.30, -1.15), (.82, -.30, 1.25), .045, "wood")
    plate([(.85, 1.22), (.40, 1.36), (-.10, 1.28), (-.50, 1.02), (-.75, .70), (-.40, .92), (.05, 1.06), (.45, 1.10), (.84, 1.06)], .05, "steel", (0, -.34, 0), None, .02)


# ------------------------------------------------------------------------------------------------ KOWAKUJO
def kow_1():      # Paper Talisman
    b = lambda x, z: .10 * sin(z * 2.2) + .05 * x
    plate([(-.38, 1.02), (.38, 1.02), (.38, -.90), (.20, -1.02), (.05, -.92), (-.15, -1.05), (-.38, -.95)], .02, "paper", bend=b)
    y = lambda x, z: b(x, z) - .025
    for p, r in (([(-.22, .72), (.22, .72)], .045), ([(0, .85), (0, .30)], .05), ([(-.25, .48), (0, .52), (.25, .46)], .04), ([(-.2, .26), (.0, .12), (-.22, -.06)], .045), ([(.05, .22), (.22, .05), (.20, -.10)], .04),
                 ([(-.24, -.22), (.24, -.18)], .045), ([(0, -.10), (.02, -.45), (-.16, -.66)], .05), ([(.02, -.40), (.22, -.62)], .045)):
        for a, c in zip(p, p[1:]):
            tube([(a[0], y(*a), a[1]), (c[0], y(*c), c[1])], r, "black")
    disc((.18, y(.18, -.74), -.74), .13, .02, "red")
    tube([(-.02, 0, 1.00), (-.2, 0, 1.2), (0, 0, 1.36), (.2, 0, 1.2), (.02, 0, 1.00)], .025, "red")


def kow_2():      # Cracked Tea Bowl, mended with gold
    lathe([(0, -.62), (.30, -.62), (.32, -.50), (.60, -.30), (.82, .10), (.86, .50), (.82, .54), (.78, .48), (.74, .12), (.52, -.22), (0, -.38)], "black", (0, 0, 0))
    lathe([(0, .16), (.75, .16)], "moss")
    P = [(.86, .50), (.84, .20), (.80, .05), (.68, -.18), (.58, -.32)]
    for A in ([(-1.7, .50), (-1.55, .28), (-1.75, .05), (-1.60, -.18), (-1.75, -.36)], [(-1.75, .05), (-1.35, .0), (-1.10, .18), (-.85, .10), (-.6, .3)], [(-1.60, -.18), (-1.95, -.10), (-2.3, .10), (-2.6, .40)]):
        q = []
        for a, z in A:
            r = next((r0 + (r1 - r0) * (z0 - z) / (z0 - z1) for (r0, z0), (r1, z1) in zip(P, P[1:]) if z1 <= z <= z0), .60)
            q.append((r * cos(a) * 1.01, r * sin(a) * 1.01, z))
        for a, b in zip(q, q[1:]):
            tube([a, b], .026, "gold")


def kow_3():      # Dull Blade
    d = V((.70, 0, .72)).normalized()
    n = V((-d.z, 0, d.x))
    o = V((-.95, 0, -.95))
    P = lambda t, s=0, y=0: o + d * t + n * s + V((0, y, 0))
    k = lambda t: .16 * ((t - .7) / 2) ** 2
    ts = [.72 + i * .10 for i in range(20)]
    top = [(P(t, k(t) + .075).x, P(t, k(t) + .075).z) for t in ts]
    bot = [(P(t, k(t) - .075).x, P(t, k(t) - .075).z) for t in ts[:-2]]
    plate(top + [(P(2.72, k(2.72) + .03).x, P(2.72, k(2.72) + .03).z)] + bot[::-1], .05, "steel", (0, 0, 0), None, .012)
    for t in (1.1, 1.45, 1.9, 2.3):
        ball(P(t, k(t) - .085), (.045, .05, .045), "dark")
    cyl(P(0), P(.66), .075, "red")
    for i in range(6):
        box(P(.08 + i * .105, 0, -.07), (.09, .03, .09), "black", .01, (0, -.80 + pi / 4, 0))
    cyl(P(.66), P(.72), .21, "gold")
    cyl(P(-.05), P(.03), .09, "gold")


def kow_4():      # Fox Mask
    def f(u, v):
        a = abs(u)
        return .42 * gs(a, .20) * gs(v + .42, .30) + .08 * gs(a - .3, .2) * gs(v - .2, .12) - .08 * gs(a - .38, .15) * gs(v - .06, .08)
    mask_mesh("white", f, .70, .78, .36, (0, 0, -.15))
    for k in (-1, 1):
        plate([(-.20, -.16), (.20, -.10), (.10, .55)], .12, "white", (k * .38, -.10, .62), (0, k * .10, 0), .03) if k > 0 else plate([(.20, -.16), (-.20, -.10), (-.10, .55)], .12, "white", (k * .38, -.10, .62), (0, k * .10, 0), .03)
        plate([(-.10, -.06), (.11, -.02), (.05, .36)] if k > 0 else [(.10, -.06), (-.11, -.02), (-.05, .36)], .03, "red", (k * .38, -.18, .62), (0, k * .10, 0), .01)
        tube([(k * .13, -.48, -.14), (k * .25, -.47, -.08), (k * .42, -.36, .02)], [.02, .045, .008], "black")
        tube([(k * .12, -.50, -.06), (k * .26, -.49, .01), (k * .48, -.33, .14)], [.01, .028, .006], "red")
        for i in range(3):
            tube([(k * .30, -.50, -.40 - i * .07), (k * .56, -.32, -.34 - i * .10)], [.018, .005], "red")
    ball((0, -.80, -.50), (.08, .06, .055), "black")
    plate(star(4, .13, .05), .02, "red", (0, -.43, .28), (-.35, 0, 0), 0)
    tube([(-.18, -.62, -.70), (0, -.70, -.66), (.18, -.62, -.70)], .014, "red")
    for k in (-1, 1):
        ball((k * .68, -.05, -.05), .05, "gold")
        tube([(k * .68, -.05, -.05), (k * .82, -.05, -.4), (k * .74, -.05, -.8), (k * .80, -.05, -1.05)], .028, "red")


def kow_5():      # Temple Debt: square-holed coins on a red cord
    def c5(c, r):
        o = lathe([(.14, -.04), (.40, -.04), (.42, 0), (.40, .04), (.14, .04), (.14, -.04)], "brass", (0, 0, 0), None, 40)
        o.data.transform(__import__("mathutils").Matrix.Rotation(pi / 2, 4, "X"))
        o.location, o.rotation_euler = c, r
        for R in (.37,):
            g = ring((0, -.045, 0), R, .022, "brass", (pi / 2, 0, 0))
            g.parent = o
        for i in range(4):
            a = i * pi / 2
            q = box((.16 * cos(a), -.045, .16 * sin(a)), (.03, .03, .30), "brass", .005, (0, -a, 0))
            q.parent = o
            w = box((.27 * cos(a + .78), -.045, .27 * sin(a + .78)), (.07, .02, .07), "dark", .0, (0, .3 * i, 0))
            w.parent = o
    tube([(0, 0, 1.25), (-.16, 0, 1.05), (0, 0, .85), (.05, .05, .3), (-.05, .05, -.3), (0, 0, -.85)], .035, "red")
    ring((0, 0, 1.12), .13, .035, "red", (pi / 2, 0, 0))
    for i, (x, z, r) in enumerate(((-.06, .62, .12), (.12, .22, -.18), (-.12, -.18, .20), (.06, -.58, -.10))):
        c5((x, -.10 * i, z), (.25, r, r * 1.5))
    for x in (-.10, 0, .10):
        tube([(0, -.1, -.92), (x * .8, -.1, -1.1), (x * 1.5, -.1, -1.35)], .028, "red")
    ball((0, -.1, -.94), .08, "red")


def kow_6():      # Broken Bow
    up = [(.18, 0, .12), (.36, 0, .45), (.30, 0, .85), (.02, 0, 1.15), (-.18, 0, 1.22)]
    dn = [(.06, 0, -.08), (.28, 0, -.45), (.36, 0, -.85), (.10, 0, -1.15), (-.10, 0, -1.25)]
    tube(up, [.075, .07, .055, .04, .03], "black")
    tube(dn, [.075, .07, .055, .04, .03], "black")
    for p, q in (((.18, 0, .12), (.02, 0, -.02)), ((.20, .02, .14), (.12, 0, -.06)), ((.06, 0, -.08), (.20, 0, .02)), ((.05, 0, -.10), (.08, -.04, .06))):
        crystal(p, q, .035, "pale", 4)
    for P in (up, dn):
        for i in (1, 2, 3):
            ring(P[i], .075 - i * .008, .022, "red", (0, .4 if P is up else -.4, 0))
    tube([(-.18, 0, 1.22), (-.40, 0, .8), (-.36, 0, .4), (-.60, -.1, .1), (-.50, -.1, -.1)], .014, "white")
    tube([(-.10, 0, -1.25), (-.35, 0, -.9), (-.25, -.1, -.6), (-.45, -.1, -.45)], .014, "white")
    cyl((-.85, -.15, -.35), (.80, -.15, .28), .022, "pale")
    crystal((.78, -.15, .27), (1.0, -.15, .36), .06, "steel", 4)
    for k in (-1, 1):
        plate([(0, 0), (.30, .11), (.10, .13), (-.14, .10)] if k > 0 else [(0, 0), (.30, -.03), (.10, -.13), (-.14, -.12)], .012, "red", (-.82, -.15, -.34), (0, -.36, 0), 0)


def kow_7():      # Oni Horn
    pts, rr = [], []
    for i in range(16):
        t = i / 15
        pts.append((-.45 + .95 * t ** 1.6 + .0 * t, 0, -.75 + 1.75 * t - .25 * t * t))
        rr.append(.40 * (1 - t) ** .8 + .006)
    tube(pts, rr, "red")
    for i in (1, 3, 5, 7, 9):
        d = (V(pts[i + 1]) - V(pts[i])).normalized()
        g = ring(pts[i], rr[i] * 1.0, .028, "black")
        g.rotation_mode, g.rotation_quaternion = "QUATERNION", d.to_track_quat("Z", "Y")
    cyl((-.46, 0, -.96), (-.45, 0, -.70), .47, "gold", .44)
    for i in range(10):
        a = i * 2 * pi / 10
        ball((-.455 + .46 * cos(a), .46 * sin(a), -.83), .05, "red")
    tube([(-.15, -.40, -.75), (.1, -.5, -.95), (.4, -.45, -.85), (.65, -.4, -1.05)], .03, "rope")


def kow_8():      # Silent Gong
    for x in (-.95, .95):
        cyl((x, 0, -1.1), (x, 0, .95), .075, "red")
        box((x, 0, -1.08), (.18, .70, .12), "black", .03)
        ball((x, 0, .98), .09, "gold")
    box((0, 0, .85), (2.3, .16, .14), "red", .04)
    box((0, 0, 1.02), (1.9, .12, .08), "black", .03)
    lathe([(0, -.06), (.18, -.10), (.22, -.02), (.62, .0), (.68, .06), (.68, .20), (.63, .20), (.60, .06), (0, .06)], "brass", (0, -.02, -.10), (pi / 2, 0, 0)).scale = (1, 1, 1)
    ball((0, -.04, -.10), (.20, .10, .20), "gold")
    ring((0, -.02, -.10), .45, .015, "gold", (pi / 2, 0, 0))
    for k in (-1, 1):
        tube([(k * .42, 0, .42), (k * .50, 0, .78)], .022, "rope")
    for k in (-1, 1):
        box((0, -.22, -.10), (1.35, .03, .16), "paper", .0, (0, k * .62, 0))
    plate(ngon(20, .16), .02, "red", (0, -.26, -.10), None, 0)


def petal(a, tilt, L, w, m, c=(0, 0, 0)):
    n = 10
    vs, fs = [], []
    for i in range(n + 1):
        t = i / n
        ww = w * math.sin(pi * min(1, t * .94 + .06)) ** .75
        for j in range(7):
            s = -1 + j / 3
            vs.append((ww * s, L * t * cos(tilt + t * .7) - .0, L * t * sin(tilt + t * .7) + .20 * ww * s * s * 2.2))
    for i in range(n):
        for j in range(6):
            q = i * 7 + j
            fs.append((q, q + 1, q + 8, q + 7))
    o = obj(vs, fs, m, 0, True, c, (0, 0, a))
    s = o.modifiers.new("s", "SOLIDIFY")
    s.thickness = .025
    return o


def kow_9():      # Blood Lotus
    mat("lotus", (.28, .004, .010), (.80, .06, .07), rough=.35, bump=.1, scale=2.5)
    for k in range(9):
        petal(2 * pi * k / 9, .05, 1.05, .28, "green", (0, 0, -.18)) if k % 3 == 0 else None
    for k in range(9):
        petal(2 * pi * k / 9 + .2, .22, 1.0, .27, "red", (0, 0, -.12))
    for k in range(8):
        petal(2 * pi * k / 8, .62, .85, .25, "red", (0, 0, -.06))
    for k in range(6):
        petal(2 * pi * k / 6 + .3, 1.0, .65, .20, "red", (0, 0, 0))
    ball((0, 0, .14), (.17, .17, .20), "gold")
    for x, z in ((.40, -.30), (-.32, -.34), (.05, -.42)):
        ball((x, -.55, z), (.05, .05, .08), "redglow")


def kow_10():     # Crown of the Shogun: the helmet crest
    lathe([(.82 * cos(pi / 2 * i / 14), .72 * sin(pi / 2 * i / 14)) for i in range(15)], "black", (0, 0, -.25))
    for i in range(14):
        a = 2 * pi * i / 14
        tube([(.83 * cos(a) * cos(t), .83 * sin(a) * cos(t), -.25 + .73 * sin(t)) for t in [pi / 2 * k / 6 for k in range(7)]], .014, "gold")
    lathe([(.80, -.25), (1.02, -.42), (1.06, -.48), (1.0, -.48), (.78, -.30)], "black")
    for i in range(3):
        lathe([(.86 + i * .10, -.46 - i * .18), (.96 + i * .10, -.66 - i * .18), (.93 + i * .10, -.66 - i * .18), (.83 + i * .10, -.46 - i * .18)], "red", (0, 0, 0), (0, 0, -pi / 2 + .95), 40, 0, 2 * pi - 1.9)
        ring((0, 0, 0), .001, .0005, "red")
    for k in (-1, 1):
        plate([(k * x, z) for x, z in ((.04, .0), (.30, .18), (.62, .60), (.74, 1.15), (.48, .72), (.22, .42), (.04, .32))], .06, "gold", (0, -.88, -.10), (.12, 0, 0), .015)
        puffy([(k * .95 + .16 * cos(t), -.18 + .20 * sin(t)) for t in [2 * pi * i / 20 for i in range(20)]], .05, "gold", (0, -.35, -.10))
    disc((0, -.92, .05), .19, .07, "red")
    ring((0, -.95, .05), .19, .03, "gold", (pi / 2, 0, 0))


def roof(z, s, m="teal"):
    """a pagoda roof with turned-up corners"""
    N = 12
    vs, fs = [], []
    for k in range(N + 1):
        t = k / N
        r = s * (.42 + .58 * t)
        h = .34 * s * (1 - t) ** 1.7
        for i in range(48):
            a = 2 * pi * i / 48
            q = 1 / max(abs(cos(a)), abs(sin(a)))
            cor = ((q - 1) / .4142) ** 2
            vs.append((r * q * cos(a), r * q * sin(a), z + h + .16 * s * cor * t ** 3))
    for k in range(N):
        for i in range(48):
            a, b = k * 48 + i, k * 48 + (i + 1) % 48
            fs.append((a, b, b + 48, a + 48))
    o = obj(vs, fs, m, 0, True)
    q = o.modifiers.new("s", "SOLIDIFY")
    q.thickness = .05
    return o


def kow_11():     # Castle of Fear
    box((0, 0, -1.02), (1.75, 1.75, .30), "stone", .05)
    for z, w, h, r in ((-.70, 1.20, .36, 1.02), (-.18, .92, .32, .80), (.28, .66, .28, .60)):
        box((0, 0, z), (w, w, h), "white", .015)
        for k in (-1, 0, 1):
            m = "redglow" if z > -.5 or k else "black"
            box((k * w * .30, -w / 2 - .005, z), (w * .16, .03, h * .50), m, .0)
            box((w / 2 + .005, k * w * .30, z), (.03, w * .16, h * .50), "redglow", .0)
        for a in (-1, 1):
            for b in (-1, 1):
                box((a * w / 2, b * w / 2, z), (.07, .07, h), "red", .01)
        roof(z + h / 2, r, "dark")
    cyl((0, 0, .56), (0, 0, 1.15), .04, "gold", .006)
    for z in (.72, .84, .95):
        ring((0, 0, z), .07, .018, "gold")


# ------------------------------------------------------------------------------------------------ INFERNAL REX
def rex_1():      # Scarab Shell
    e = (.62, .34, .80)
    b = ball((0, 0, -.18), e, "blue")
    tube([(0, -.345 * math.sqrt(max(0, 1 - ((z + .18) / .80) ** 2)) - .005, z) for z in [-.90 + i * .14 for i in range(9)]], .020, "gold")
    ball((0, -.04, .48), (.50, .28, .26), "teal")
    ball((0, -.04, .76), (.30, .20, .18), "gold")
    tube([(.50 * cos(t), -.29 * abs(sin(t)) - .06, .34 + .10 * cos(2 * t)) for t in [pi * i / 10 for i in range(11)]], .03, "gold")
    for k in (-1, 1):
        for z0, dx, dz in ((.50, .48, .42), (.0, .60, .05), (-.40, .50, -.42)):
            tube([(k * .48, 0, z0), (k * (.48 + dx * .55), 0, z0 + dz * .25 + .12), (k * (.48 + dx), 0, z0 + dz), (k * (.44 + dx), 0, z0 + dz * 1.5)], [.06, .055, .045, .02], "gold")
        tube([(k * .12, -.05, .88), (k * .22, -.05, 1.05), (k * .10, -.05, 1.18)], .03, "gold")
        for i in range(3):
            tube([(k * (.16 + i * .13), -.36 + .05 * i, .10 - i * .05), (k * (.18 + i * .13), -.34 + .05 * i, -.30), (k * (.12 + i * .10), -.25 + .03 * i, -.68)], .010, "gold")


def rex_2():      # Sand Glass
    for z in (-.95, .95):
        cyl((0, 0, z - .08), (0, 0, z + .08), .62, "gold", n=8)
    for i in range(4):
        a = i * pi / 2 + .5
        cyl((.50 * cos(a), .50 * sin(a), -.9), (.50 * cos(a), .50 * sin(a), .9), .045, "wood")
        ball((.50 * cos(a), .50 * sin(a), 0), .07, "gold")
    P = [(.40, -.86), (.42, -.60), (.30, -.28), (.05, 0), (.30, .28), (.42, .60), (.40, .86)]
    lathe(P, "glass")
    lathe([(0, -.86), (.37, -.86), (.36, -.66), (.12, -.38), (0, -.34)], "sand")
    lathe([(0, .02), (.05, .06), (.26, .30), (.33, .46), (0, .40)], "sand")
    cyl((0, 0, -.4), (0, 0, .05), .016, "sand")


def rex_3():      # Beggar's Cup
    lathe([(0, -.70), (.46, -.70), (.48, -.62), (.52, .0), (.60, .62), (.55, .64), (.48, .0), (.43, -.58), (0, -.58)], "green", wob=lambda a, z: 1 + .05 * sin(a * 3 + z * 2) + .03 * sin(a * 7))
    ring((0, 0, .62), .58, .035, "rust")
    ring((0, 0, -.35), .51, .025, "rust")
    disc((.12, -.05, .62), .20, .04, "gold", (-.5, 0, .3))
    disc((-.25, -.72, -.78), .20, .05, "brass", (-1.25, 0, 0))
    tube([(-.2, -.53, .55), (-.12, -.52, .3), (-.22, -.50, .1), (-.10, -.49, -.1)], .016, "black")
    tube([(.55, 0, .35), (.92, 0, .35), (.92, 0, -.25), (.50, 0, -.25)], .05, "rust")


def rex_4():      # Sunken Idol
    box((0, 0, -.95), (1.1, .80, .25), "moss", .05)
    box((0, 0, -.42), (.78, .52, .85), "moss", .14)
    box((0, -.06, .42), (.86, .62, .80), "moss", .16)
    for k in (-1, 1):
        ring((k * .20, -.38, .50), .12, .045, "moss", (pi / 2, 0, 0))
        ball((k * .20, -.38, .50), (.09, .05, .09), "cyan")
        tube([(k * .42, 0, -.15), (k * .56, -.2, -.45), (k * .30, -.36, -.50), (k * .08, -.36, -.42)], .10, "moss")
        box((k * .50, 0, .40), (.14, .30, .40), "moss", .05)
        box((k * .22, -.36, -.82), (.24, .30, .14), "moss", .05)
    box((0, -.42, .30), (.16, .18, .26), "moss", .05)
    box((0, -.37, .12), (.44, .08, .09), "black", .02)
    for i in range(4):
        box((-.15 + i * .10, -.40, .13), (.07, .05, .07), "bone", .015)
    box((0, 0, .92), (1.05, .60, .18), "moss", .05)
    for i in (-1, 0, 1):
        plate([(-.13, 0), (.13, 0), (0, .34)], .12, "moss", (i * .30, -.1, .98), None, .03)
    tube([(-.5, -.2, .95), (-.55, -.32, .5), (-.40, -.36, .1), (-.50, -.35, -.3)], .035, "green")


def rex_5():      # Cold Torch
    d = V((.36, 0, .93)).normalized()
    o = V((-.42, 0, -1.10))
    P = lambda t: o + d * t
    cyl(P(0), P(1.45), .07, "wood", .11)
    for i in range(5):
        g = ring(P(.35 + i * .07), .095, .028, "leather")
        g.rotation_mode, g.rotation_quaternion = "QUATERNION", d.to_track_quat("Z", "Y")
    for k in range(7):
        g = ring(P(1.40 + k * .085), .19 + .04 * sin(k * .9), .055, "burnt", None, 32)
        g.rotation_mode, g.rotation_quaternion = "QUATERNION", (d + V((.12 * (-1) ** k, .1, 0))).to_track_quat("Z", "Y")
    cyl(P(1.35), P(1.95), .18, "burnt", .20)
    for a in range(4):
        tube([P(1.30) + V((.14 * cos(a * 1.57), .14 * sin(a * 1.57), 0)), P(1.6) + V((.30 * cos(a * 1.57), .30 * sin(a * 1.57), 0)), P(1.95) + V((.26 * cos(a * 1.57), .26 * sin(a * 1.57), 0)), P(2.1) + V((.30 * cos(a * 1.57), .30 * sin(a * 1.57), 0))], .026, "iron")
    mat("smoke", (.35, .38, .42), (.55, .58, .62), rough=1, bump=0)
    tube([P(1.95), P(2.1) + V((.10, 0, .05)), P(2.2) + V((-.12, 0, .12)), P(2.3) + V((.02, 0, .25)), P(2.35) + V((-.10, 0, .40))], [.06, .05, .045, .03, .006], "white")


def rex_6():      # King's Tax: a pile of gold
    random.seed(11)
    k = 0
    for R, n, z in ((.72, 12, -.75), (.50, 9, -.58), (.28, 6, -.42), (.05, 2, -.28)):
        for i in range(n):
            a = 2 * pi * i / n + random.random() * .4
            o = disc((R * cos(a), R * sin(a) * .8, z + random.uniform(-.04, .06)), .24, .055, "gold" if k % 4 else "brass", (pi / 2 + random.uniform(-.45, .45), random.uniform(-.45, .45), random.uniform(0, 3)))
            k += 1
    for z in range(7):
        disc((.62, -.55, -.72 + z * .062), .24, .055, "gold", (pi / 2, 0, .1 * z))
    disc((-.08, -.50, .05), .46, .08, "gold", (-.08, .0, .12))
    ring((-.08, -.55, .05), .40, .025, "gold", (pi / 2 - .08, 0, .12))
    plate([(-.22, -.16), (-.26, .16), (-.10, .02), (0, .22), (.10, .02), (.26, .16), (.22, -.16)], .05, "gold", (-.08, -.57, .04), (-.08, 0, .12), .015)
    crystal((.35, -.55, -.35), (.45, -.65, -.02), .10, "redglow", 6)


def rex_7():      # Burning Sceptre
    d = V((.40, 0, .92)).normalized()
    o = V((-.60, 0, -1.25))
    P = lambda t: o + d * t
    cyl(P(0), P(1.75), .06, "gold")
    for t in (.05, .55, .70, 1.50, 1.70):
        ball(P(t), .105, "gold")
    for t in (.12, .62, 1.6):
        g = ring(P(t), .09, .03, "blue")
        g.rotation_mode, g.rotation_quaternion = "QUATERNION", d.to_track_quat("Z", "Y")
    c = P(2.0)
    for i in range(6):
        a = i * pi / 3
        s = V((cos(a), sin(a), 0))
        tube([P(1.72), P(1.78) + s * .24, P(2.0) + s * .30, P(2.22) + s * .22], [.04, .045, .04, .012], "gold")
    ball(c, .20, "redglow")
    flame(c + V((.02, 0, .0)), .95, .26)


def rex_8():      # Royal Guard: shield and crossed spears
    for k in (-1, 1):
        a, b = V((-k * .80, .18, -1.10)), V((k * .72, .18, .92))
        cyl(a, b, .04, "wood")
        d = (b - a).normalized()
        plate([(0, .42), (.11, .08), (.05, -.05), (-.05, -.05), (-.11, .08)], .05, "steel", b, (0, math.atan2(d.x, d.z), 0), .015)
        cyl(b - d * .10, b, .06, "gold")
    sh = [(-.52, .62), (-.30, .74), (0, .80), (.30, .74), (.52, .62), (.58, .15), (.46, -.40), (0, -.92), (-.46, -.40), (-.58, .15)]
    bend = lambda x, z: .45 * x * x
    plate([(x * 1.08, z * 1.07) for x, z in sh], .08, "gold", (0, -.06, 0), bend=bend)
    plate(sh, .08, "blue", (0, -.12, 0), bend=bend)
    for i in range(-2, 3):
        tube([(i * .10, -.20 + .45 * (i * .1) ** 2, -.10), (i * .30, -.18 + .45 * (i * .24) ** 2, .50 - .06 * i * i)], [.03, .05], "gold")
    disc((0, -.20, -.16), .20, .06, "gold")
    ball((0, -.22, -.16), (.11, .06, .11), "redglow")
    for k in (-1, 1):
        ball((k * .43, -.09, .55), .05, "gold")


def mummy(m1, m2, c, rot, s=1.0):
    P = [(-.22, 1.0), (.22, 1.0), (.34, .78), (.36, .52), (.50, .30), (.46, -.25), (.30, -.80), (.28, -1.05), (-.28, -1.05), (-.30, -.80), (-.46, -.25), (-.50, .30), (-.36, .52), (-.34, .78)]
    return [(x * s, z * s) for x, z in P]


def rex_9():      # Open Tomb: a sarcophagus with its lid aside
    P = mummy(0, 0, 0, 0)
    e = bpy.data.objects.new("e", None)
    bpy.context.collection.objects.link(e)
    L = [plate(P, .42, "sand", (0, .16, 0), None, .03), plate([(x * .80, z * .88) for x, z in P], .04, "black", (0, -.06, 0), None, 0),
         plate([(x * .70, z * .82) for x, z in P], .03, "lime", (0, -.065, 0), None, 0), puffy([(x * .50, z * .74) for x, z in P], .16, "paper", (0, -.08, 0))]
    for i in range(8):
        L.append(box((0, -.23, -.62 + i * .16), (.36, .03, .035), "rope", .01, (0, .25 * (-1) ** i, 0)))
    for o in L:
        o.parent = e
    e.location, e.rotation_euler = (-.36, .1, 0), (0, -.06, .2)
    lid = puffy(P, .26, "gold", (.52, -.22, -.08), 14, (0, .20, -.55))
    for x, z, sx, sz, m in ((0, .66, .18, .22, "gold"), (0, .20, .32, .05, "blue"), (0, .05, .34, .05, "red"), (0, -.10, .33, .05, "blue"), (0, -.45, .05, .34, "blue")):
        q = ball((0 + x, -.24, z), (sx, .07, sz), m)
        q.parent = lid
    for k in (-1, 1):
        q = ball((k * .07, -.31, .70), (.04, .02, .022), "black")
        q.parent = lid


def rex_10():     # Crown of the King
    crown("gold", 8, .62, .80, "red", "blue", base="gold", balls="gold")
    lathe([(.74 * cos(pi / 2 * i / 10), .62 * sin(pi / 2 * i / 10)) for i in range(11)], "red", (0, 0, .12))
    for k in (0, 1):
        tube([(.80 * cos(t) * (1 if k else .0), .80 * cos(t) * (0 if k else 1), .22 + .72 * sin(t)) for t in [pi * i / 12 for i in range(13)]], .05, "gold")
    ball((0, 0, 1.02), .13, "gold")
    box((0, 0, 1.28), (.07, .06, .30), "gold", .01)
    box((0, 0, 1.30), (.22, .06, .07), "gold", .01)


def rex_11():     # Infernal Rex: the burning pharaoh
    def f(u, v):
        a = abs(u)
        return (.17 * gs(a, .11) * gs(v + .06, .22) + .05 * gs(v - .30, .09) * gs(a - .3, .28) - .10 * gs(a - .36, .16) * gs(v - .10, .10) + .07 * gs(a, .22) * gs(v + .46, .05) + .06 * gs(a, .18) * gs(v + .60, .05) - .03 * gs(v + .53, .02) * gs(a, .22))
    mask_mesh("gold", f, .48, .66, .40, (0, -.15, .08))
    hood = [(-.50, .62), (-.30, .88), (0, .98), (.30, .88), (.50, .62), (.72, .10), (.98, -.60), (.80, -.98), (.45, -.98), (.40, -.40), (-.40, -.40), (-.45, -.98), (-.80, -.98), (-.98, -.60), (-.72, .10)]
    plate(hood, .30, "blue", (0, .12, 0), None, .07)
    for i in range(8):
        z = .50 - i * .20
        w0 = .50 + .06 * i
        for k in (-1, 1):
            tube([(k * .44, -.07, z - .10), (k * (w0 + .04), -.07, z)], .035, "gold")
    for k in (-1, 1):
        ball((k * .17, -.50, .15), (.10, .05, .050), "fire")
        tube([(k * .06, -.54, .15), (k * .17, -.56, .22), (k * .32, -.46, .16), (k * .42, -.34, .16)], .016, "black")
    tube([(-.50, -.12, .60), (-.28, -.30, .72), (0, -.38, .76), (.28, -.30, .72), (.50, -.12, .60)], .055, "gold")
    cyl((0, -.42, -.52), (0, -.48, -1.02), .085, "blue", .10)
    tube([(0, -.38, .72), (0, -.52, .88), (0, -.42, 1.05), (0, -.54, 1.16)], [.06, .07, .10, .04], "gold")
    for x, h in ((-.62, .65), (-.34, .85), (.34, .85), (.62, .65)):
        flame((x, .20, .52 if abs(x) < .5 else .28), h, .20)


PRE = {"ash": "ash", "astra": "ast", "paradox": "par", "toten": "tot", "kowa": "kow", "rex": "rex"}
ICONS = {"%s_%d" % (k, i): globals()["%s_%d" % (f, i)] for k, f in PRE.items() for i in range(1, 12)}
FRONT = {"paradox_4", "ash_5", "kowa_1", "paradox_2", "toten_7", "kowa_4", "rex_11", "astra_2"}        # flat things: seen more from the front
TOP = {"kowa_9", "rex_6"}


# ------------------------------------------------------------------------------------------------ the photo
def setup():
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    try:
        pr = bpy.context.preferences.addons["cycles"].preferences
        for t in ("OPTIX", "CUDA"):
            try:
                pr.compute_device_type = t
                pr.get_devices()
                if any(d.type == t for d in pr.devices):
                    for d in pr.devices:
                        d.use = d.type == t
                    sc.cycles.device = "GPU"
                    break
            except TypeError:
                pass
    except KeyError:
        pass
    sc.cycles.samples = 160
    sc.cycles.use_denoising = True
    sc.render.film_transparent = True
    sc.render.resolution_x = sc.render.resolution_y = 256
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGBA"
    sc.view_settings.view_transform = "Khronos PBR Neutral"
    try:
        sc.view_settings.look = "AgX - Medium High Contrast"
    except TypeError:
        pass
    sc.view_settings.exposure = .0


def photo(rid, out):
    sc = bpy.context.scene
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    setup()
    w = bpy.data.worlds.new("w")
    sc.world = w
    w.use_nodes = True
    bg = next(n for n in w.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs[0].default_value = (.30, .36, .48, 1)
    bg.inputs[1].default_value = .55
    ICONS[rid]()
    yaw, pitch = (.12, .10) if rid in FRONT else (.30, .95) if rid in TOP else (.38, .30)
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    cam.data.type = "ORTHO"
    d = V((sin(yaw) * cos(pitch), -cos(yaw) * cos(pitch), sin(pitch)))
    cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    R = cam.matrix_world.to_3x3()
    ex, ey = R.col[0], R.col[1]
    xs, ys = [], []
    for o in sc.objects:
        if o.type not in ("MESH", "CURVE") or o.get("helper"):
            continue
        e = o.evaluated_get(dg)
        me = e.to_mesh()
        for v in me.vertices:
            p = e.matrix_world @ v.co
            xs.append(p @ ex)
            ys.append(p @ ey)
        e.to_mesh_clear()
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    size = max(max(xs) - min(xs), max(ys) - min(ys))
    cam.data.ortho_scale = size * 1.06
    cam.location = ex * cx + ey * cy + d * 10
    mid = ex * cx + ey * cy
    for (x, y, z), power, sz, col in (((-2.6, -3.2, 3.4), 330, 1.6, (1, .90, .76)), ((3.4, 1.8, 2.2), 420, 1.2, (.55, .72, 1)), ((2.8, -3.6, -.6), 75, 2.5, (.8, .88, 1)), ((-3.0, 2.2, 1.0), 200, 1.0, (1, .60, .38))):
        la = bpy.data.lights.new("l", "AREA")
        la.energy, la.size, la.color = power, sz, col
        lo = bpy.data.objects.new("l", la)
        sc.collection.objects.link(lo)
        lo.location = mid + V((x, y, z))
        lo.rotation_euler = V((-x, -y, -z)).to_track_quat("-Z", "Y").to_euler()
    sc.render.filepath = os.path.join(out, "bw_rel_%s.png" % rid)
    bpy.ops.render.render(write_still=True)


def main():
    a = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    out = OUT
    if a and a[0] not in ICONS:
        out = a.pop(0)
    os.makedirs(out, exist_ok=True)
    bad = []
    for rid in a or list(ICONS):
        try:
            photo(rid, out)
            print("PIC", rid)
        except Exception as ex:  # noqa: BLE001  one bad object must not stop the rest
            import traceback
            traceback.print_exc()
            bad.append(rid)
    print("DONE, failed:", bad or "none")


if __name__ == "__main__":
    main()
