"""The part of bw_model_in.py that runs inside Blender: reads ONE model file (glb gltf fbx blend) and writes what is in it as plain numbers and pictures.
   blender -b --factory-startup --disable-autoexec --python bw_model_in_blender.py -- <model file> <empty folder> <most triangles> [pose]
-> raw.npz (every mesh in the world's axes, without a pose (or, with "pose", as the file shows it): corners, faces, vertex groups; every bone's place), raw.json (names, parents, surfaces), pics/*.png
The file is a stranger's: nothing in it is run, pictures from the network are not opened, nothing is written outside the folder."""
import json, os, re, struct, sys, traceback, zlib
import bpy
import numpy as np
SRC, OUT, MOST = sys.argv[sys.argv.index('--') + 1:][:3]; POSED = 'pose' in sys.argv[sys.argv.index('--') + 4:]
MOST, SIDE, notes = int(MOST), 1024, []
PIC_EXT = ('.png', '.jpg', '.jpeg', '.tga', '.dds', '.tif', '.tiff', '.bmp', '.webp', '.psd', '.exr')
KIND = (('n', r'normal|nrm|nmap|_n$|_nor$|_norm$|bump'), ('o', r'(^|[_ .-])(ao|occ|occlusion|ambient_?occlusion)([_ .-]|$)|occlusion'), ('g', r'rough|_r$|_rgh$'), ('x', r'metal|spec|gloss|emis|glow|opacity|height|disp|mask|_m$|_s$|_e$|orm$|mrao|roughness_?met|mixed'),
        ('a', r'albedo|base_?col|diffuse|diff|colou?r|_d$|_c$|_bc$|_col$|_a$|_alb$'))


def png(path, a):
    h, w = a.shape[:2]; raw = np.concatenate([np.zeros((h, 1), 'u1'), a.reshape(h, -1)], 1).tobytes(); block = lambda t, d: struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d))
    with open(path, 'wb') as f:
        f.write(bytes([137, 80, 78, 71, 13, 10, 26, 10]) + block(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 6, 0, 0, 0)) + block(b'IDAT', zlib.compress(raw, 1)) + block(b'IEND', b''))


def norm(s):
    return re.sub(r'[^a-z0-9]+', '', re.sub(r'\.\d{3}$', '', s.lower()))


def core(s):
    """a name without the words for the kind of picture: Hands_Base_Color and hands_d are both hands"""
    return norm(re.sub(r'(?i)[_ .-]*(internal_ground.*|(basecolou?r|base_colou?r|albedo|diffuse|diff|colou?r|normal(map)?|nrm|roughness|metallic|metalness|occlusion|ao|opengl|directx|material|mat|mtl|def|lp|low|d|c|n|r|m|bc|col|a|1001|\d+k))$', '', re.sub(r'\.\d{3}$', '', re.sub(r'(?i)[_ .-]*(base_?colou?r|albedo|diffuse|normal(map)?|roughness)([_ .-].*)?$', '', s))))


def kind(stem):
    s = re.sub(r'\.\d{3}$', '', stem.lower())
    for k, pat in KIND:
        if re.search(pat, s):
            return k
    return ''


def beside():
    """pictures in the folder of the model (Sketchfab puts them next to its "source" folder): {file name without ending: path}"""
    top = os.path.dirname(os.path.abspath(SRC)); up = 0
    while up < 2 and re.fullmatch(r'source|unzipped|unpacked.*|.*_unpacked|fbx|model|mesh(es)?', os.path.basename(top).lower()):
        top = os.path.dirname(top); up += 1
    got, n = {}, 0
    for r, dirs, files in os.walk(top):
        if r[len(top):].count(os.sep) >= 4:
            dirs[:] = []
        for f in files:
            n += 1
            if f.lower().endswith(PIC_EXT):
                got.setdefault(os.path.splitext(f)[0].lower(), os.path.join(r, f))
        if n > 6000:
            break
    return got


for _n in ('exists', 'isfile', 'isdir', 'lexists'):                             # a path to another computer in a stranger's file is not looked at (os.path.exists alone would knock there)
    setattr(os.path, _n, lambda p, f=getattr(os.path, _n): not str(p).replace('\\', '/').startswith('//') and f(p))
NEAR, SAVED = beside(), {}


def picture(im):
    """a picture of the file (packed, or a file on this PC) -> pics/<n>.png, at most 1024 wide, or None"""
    if im is None:
        return None
    key = im.name
    if key in SAVED:
        return SAVED[key]
    SAVED[key] = None; path = bpy.path.abspath(im.filepath_raw or im.filepath or '')
    if not im.packed_file and im.source in ('FILE', 'TILED') and (path.replace('/', '\\').startswith('\\\\') or not os.path.isfile(path)):
        stem = os.path.splitext(os.path.basename(path.replace('\\', '/')) or im.name)[0].lower(); q = NEAR.get(stem) or NEAR.get(os.path.splitext(im.name)[0].lower()) or next((v for k, v in NEAR.items() if norm(k) == norm(stem)), None)
        if not q:
            notes.append('picture not found: ' + os.path.basename(path.replace('\\', '/')) or im.name)
            return None
        im = bpy.data.images.load(q)
    try:
        w, h = im.size
        if not w or not h or w * h > 300e6:
            return None
        c = im.copy(); k = min(1, SIDE / max(w, h))
        if k < 1:
            c.scale(max(1, round(w * k)), max(1, round(h * k)))
        n = np.empty(len(c.pixels), 'f4'); c.pixels.foreach_get(n); n = n.reshape(c.size[1], c.size[0], -1)
        if n.shape[2] < 4:
            n = np.concatenate([n[..., :3] if n.shape[2] == 3 else np.repeat(n[..., :1], 3, 2), np.ones(n.shape[:2] + (1,), 'f4')], 2)
        if im.is_float:                                                        # numbers of light -> the numbers a picture file holds
            n = n.copy(); n[..., :3] = np.where(n[..., :3] < .0031308, n[..., :3] * 12.92, 1.055 * np.maximum(n[..., :3], 0) ** (1 / 2.4) - .055)
        name = 'pics/%03d.png' % len(SAVED); png(os.path.join(OUT, name), (np.clip(n[::-1], 0, 1) * 255 + .5).astype('u1')); SAVED[key] = name; bpy.data.images.remove(c)
        return name
    except Exception as e:                                                     # a broken picture never stops the model
        notes.append('picture not readable: %s' % im.name)
        return None


def feeds(sock, want=None, seen=None):
    """the picture that feeds this input, however many nodes lie between: (image node, output used)"""
    seen = set() if seen is None else seen
    for l in sock.links:
        n = l.from_node
        if n in seen:
            continue
        seen.add(n)
        if n.type == 'TEX_IMAGE' and n.image:
            return n, l.from_socket.name, None
        order = list(n.inputs)
        if n.type == 'GROUP' and n.node_tree:
            out = next((x for x in n.node_tree.nodes if x.type == 'GROUP_OUTPUT'), None); q = out and out.inputs.get(l.from_socket.name); got = q and feeds(q, want, seen)
            if got:
                return got
        if n.type in ('MIX', 'MIX_RGB'):                                       # the picture under the mix, not the factor
            order = [s for s in n.inputs if not s.name.lower().startswith('fac')]
        for s in order:
            got = feeds(s, want, seen)
            if got:
                return got[0], got[1], (l.from_socket.name if n.type in ('SEPARATE_COLOR', 'SEPRGB') else got[2])
    return None


def flat(sock):
    v = sock.default_value
    return [float(x) for x in v] if hasattr(v, '__len__') else float(v)


def surface(m):
    """what a material looks like: pictures by kind, else its plain colour"""
    r = {'name': m.name, 'pic': {}, 'channel': {}, 'color': None, 'rough': None, 'alpha': 1., 'cut': False, 'metal': 0., 'clamp': [False, 0.5]}; t = m.node_tree if m.node_tree else None
    if not t:
        r['color'] = list(m.diffuse_color)
        return r
    out = next((n for n in t.nodes if n.type == 'OUTPUT_MATERIAL' and n.is_active_output), None) or next((n for n in t.nodes if n.type == 'OUTPUT_MATERIAL'), None)
    todo, sh, seen = [out.inputs['Surface']] if out else [], [], set()          # the shaders that reach the surface
    while todo:
        for l in todo.pop(0).links:
            n = l.from_node
            if n in seen:
                continue
            seen.add(n); sh.append(n)
            todo += [s for s in n.inputs if s.type == 'SHADER']
            if n.type == 'GROUP' and n.node_tree:
                sh += [x for x in n.node_tree.nodes if x.type.startswith(('BSDF', 'EMISSION'))]
    sh = [n for n in sh if n.type.startswith(('BSDF', 'EMISSION', 'EEVEE', 'SUBSURFACE'))]; main = next((n for n in sh if n.type == 'BSDF_PRINCIPLED'), None) or next((n for n in sh if n.type not in ('BSDF_TRANSPARENT', 'EMISSION')), None) or (sh[0] if sh else None)
    r['clear'] = bool(sh) and all(n.type in ('BSDF_TRANSPARENT', 'BSDF_REFRACTION', 'BSDF_GLASS') for n in sh)
    if main is None:
        im = next((n for n in t.nodes if n.type == 'TEX_IMAGE' and n.image and kind(n.image.name) in ('a', '')), None)
        r['color'] = list(m.diffuse_color)
        if im:
            r['pic']['a'] = picture(im.image)
        return r
    get = lambda *names: next((main.inputs[x] for x in names if x in main.inputs), None); c = get('Base Color', 'Color', 'Diffuse Color'); got = c and feeds(c)
    if got:
        r['pic']['a'] = picture(got[0].image); r['uv'] = next((l.from_node.uv_map for l in got[0].inputs['Vector'].links if l.from_node.type == 'UVMAP'), '')
    if c and not c.links:
        r['color'] = flat(c)
    e = get('Emission Color', 'Emission'); s = get('Emission Strength')
    if e and (s is None or s.links or flat(s) > 0):
        got = feeds(e); lit = not e.links and max(flat(e)[:3]) > .05
        if got and not r['pic'].get('a') and (not r['color'] or max(r['color'][:3]) < .02):   # only its light has a picture
            r['pic']['a'] = picture(got[0].image)
        elif lit and not r['pic'].get('a') and max((r['color'] or [0])[:3]) < .05:
            r['color'] = flat(e)
    for k, names in (('n', ('Normal',)), ('g', ('Roughness',)), ('al', ('Alpha',))):
        q = get(*names)
        if q is None:
            continue
        got = feeds(q)
        if got:
            r['pic'][k] = picture(got[0].image); r['channel'][k] = got[2] or got[1]
        elif k == 'g' and not q.links:
            r['rough'] = flat(q)
        elif k == 'al' and not q.links:
            r['alpha'] = flat(q)
    for n in t.nodes:                                                          # glTF keeps occlusion in a group of its own
        if n.type == 'GROUP' and 'Occlusion' in n.inputs:
            got = feeds(n.inputs['Occlusion'])
            if got:
                r['pic']['o'] = picture(got[0].image); r['channel']['o'] = got[2] or got[1]
    if main.type in ('BSDF_PRINCIPLED',) and get('Metallic') is not None and not get('Metallic').links:
        r['metal'] = flat(get('Metallic'))
    r['cut'] = bool(r['pic'].get('al'))
    if any(n.type in ('BSDF_TRANSPARENT',) for n in sh) and r['pic'].get('a') and len(sh) > 1:   # colour mixed with nothing by the picture's own alpha
        r['cut'] = True; r['pic'].setdefault('al', r['pic']['a']); r['channel'].setdefault('al', 'Alpha')
    if not r['pic'].get('a'):
        loose = [n for n in t.nodes if n.type == 'TEX_IMAGE' and n.image and kind(n.image.name) == 'a']
        if loose:
            r['pic']['a'] = picture(loose[0].image)
    return r


def from_folder(r, meshes, alone):
    """a material without a picture of its colour: the picture beside the file that carries its name (or the name of its mesh), or the only one there is"""
    names = [norm(x) for x in [r['name']] + meshes if len(norm(x)) > 2]; own = core(r['name']); best = {}; whole = norm(re.sub(r'(?i)(\.(dds|tga|png|jpe?g|tif|bmp))+$', '', r['name']))
    for stem, p in sorted(NEAR.items()):
        k, s = kind(stem), norm(stem)
        if k == 'x' or stem.startswith('internal_ground'):
            continue
        if len(whole) > 4 and s.startswith(whole):
            best.setdefault(k or 'a', []).append((-2, len(s), p)); continue
        if own and core(stem) == own:
            best.setdefault(k or 'a', []).append((-1, len(s), p)); continue
        for i, n in enumerate(names):
            if n in s or (len(s) > 4 and s in n):
                best.setdefault(k or 'a', []).append((i, len(s), p)); break
    if 'a' not in best and alone:
        col = [p for s, p in sorted(NEAR.items()) if kind(s) == 'a']
        if len(col) == 1:
            best['a'] = [(9, 0, col[0])]
    for k in ('a', 'n', 'g', 'o'):
        if k in best and not r['pic'].get(k) and (k == 'a' or 'a' in best):
            r['pic'][k] = picture(bpy.data.images.load(min(best[k])[2])); r['guess'] = r.get('guess') or k == 'a'


def gltf():
    """-> (what a glTF file says about itself, its block of numbers)"""
    with open(SRC, 'rb') as f:
        d = f.read()
    if d[:4] == b'glTF':
        n = struct.unpack_from('<I', d, 12)[0]
        return json.loads(d[20:20 + n]), d[20 + n:][8:]
    return json.loads(d.decode('utf-8-sig')), b''


def specular_gloss(rows):
    """glTF files of 2018 to 2021 keep the colour in an extra block Blender does not read"""
    j, blob = gltf()
    def image(t):
        t = j['textures'][t['index']]; src = t.get('source'); src = next((e['source'] for e in (t.get('extensions') or {}).values() if 'source' in e), None) if src is None else src; i = j['images'][src]
        if 'uri' in i and not i['uri'].startswith(('data:', 'http', '//', '\\\\')):
            from urllib.parse import unquote
            p = os.path.normpath(os.path.join(os.path.dirname(SRC), unquote(i['uri'])))
            return picture(bpy.data.images.load(p)) if os.path.isfile(p) else None
        if 'bufferView' in i and blob:
            v = j['bufferViews'][i['bufferView']]; p = os.path.join(OUT, 'pics', 'in%d.bin' % src); open(p, 'wb').write(blob[v.get('byteOffset', 0):][:v['byteLength']])
            return picture(bpy.data.images.load(p))
    for m in j.get('materials', []):
        e = (m.get('extensions') or {}).get('KHR_materials_pbrSpecularGlossiness'); r = next((x for x in rows if x['name'] == m.get('name')), None)
        if e and r and not r['pic'].get('a'):
            if 'diffuseTexture' in e:
                r['pic']['a'] = image(e['diffuseTexture'])
                if m.get('alphaMode', 'OPAQUE') != 'OPAQUE':
                    r['cut'] = True; r['pic']['al'] = r['pic']['a']; r['channel']['al'] = 'Alpha'
            r['color'] = e.get('diffuseFactor', [1, 1, 1, 1])
    for m in j.get('materials', []):
        r = next((x for x in rows if x['name'] == m.get('name')), None)
        if r:
            r['mode'] = m.get('alphaMode', 'OPAQUE'); r['cut'] = r['cut'] and r['mode'] != 'OPAQUE'


def bring_in():
    e = os.path.splitext(SRC)[1].lower()
    if e == '.blend':
        bpy.ops.wm.open_mainfile(filepath=SRC, use_scripts=False, load_ui=False)
        return
    bpy.ops.wm.read_factory_settings(use_empty=True)
    if e == '.fbx':
        bad = 0
        for op in (lambda: bpy.ops.import_scene.fbx(filepath=SRC, use_anim=False), lambda: bpy.ops.wm.fbx_import(filepath=SRC, use_anim=False)):
            try:
                op()
            except Exception as x:
                bad += 1
                notes.append('fbx reader: ' + str(x).strip().split('\n')[-1][:120])
            if any(o.type == 'MESH' for o in bpy.data.objects):
                return
        if bad == 2:
            raise ValueError('both fbx readers failed')
    else:
        bpy.ops.import_scene.gltf(filepath=SRC)


def main():
    os.makedirs(os.path.join(OUT, 'pics'), exist_ok=True)
    bring_in()
    if bpy.context.object and bpy.context.object.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    shapes = {pb.custom_shape.name for o in bpy.data.objects if o.type == 'ARMATURE' and o.pose for pb in o.pose.bones if pb.custom_shape}
    for o in bpy.data.objects:
        if o.type == 'ARMATURE':
            o.data.pose_position = 'POSE' if POSED else 'REST'
        for m in getattr(o, 'modifiers', ()):
            if m.type in ('SUBSURF', 'MULTIRES'):
                m.show_viewport = False
            elif m.type not in ('ARMATURE', 'MIRROR', 'SOLIDIFY', 'ARRAY', 'SHRINKWRAP', 'BEVEL', 'TRIANGULATE', 'WELD', 'EDGE_SPLIT', 'DISPLACE', 'WEIGHTED_NORMAL', 'DECIMATE'):
                m.show_viewport = False
    scene = set(bpy.context.scene.objects); names, wear = {o.name for o in scene}, []
    for o in bpy.context.scene.objects:
        if o.type != 'MESH' or not len(o.data.polygons) or o.name in shapes or o.name.startswith(('WGT', 'UCX_', 'UBX_', 'USP_', 'UCP_')) or o.hide_render or o.display_type in ('WIRE', 'BOUNDS'):
            continue
        q = re.search(r'(.*)lod_?([1-9])(.*)', o.name, re.I)
        if q and any(re.fullmatch(re.escape(q[1]) + 'lod_?0' + re.escape(q[3]), x, re.I) for x in names):
            continue
        wear.append(o)
    bpy.context.view_layer.update(); dg = bpy.context.evaluated_depsgraph_get()
    def tris(o):
        e = o.evaluated_get(dg); me = e.to_mesh(); n = sum(max(0, p.loop_total - 2) for p in me.polygons); e.to_mesh_clear(); return n
    count = {o.name: tris(o) for o in wear}; total = sum(count.values())
    if total > 6_000_000:
        json.dump({'error': 'points', 'total': total}, open(os.path.join(OUT, 'raw.json'), 'w')); return
    if total > MOST:                                                           # dense meshes get thinner, small ones stay as they are
        small = sum(n for n in count.values() if n < 1500); k = max(.01, (MOST - small) / max(1, total - small))
        for o in wear:
            if count[o.name] >= 1500:
                x = o.modifiers.new('bw_thin', 'DECIMATE'); x.ratio = max(k, 700 / count[o.name])
        notes.append('it had %d triangles and was thinned to about %d' % (total, MOST)); bpy.context.view_layer.update(); dg = bpy.context.evaluated_depsgraph_get()
    J = {'arm': [], 'mesh': [], 'notes': notes, 'version': bpy.app.version_string}; d, mats = {}, {}
    for o in scene:
        if o.type == 'ARMATURE':
            W = np.array(o.evaluated_get(dg).matrix_world); b = list(o.data.bones); at = {x.name: i for i, x in enumerate(b)}
            J['arm'].append({'name': o.name, 'bones': [x.name for x in b], 'parent': [at[x.parent.name] if x.parent else -1 for x in b], 'deform': [bool(x.use_deform) for x in b]})
            for k in ('head', 'tail'):
                d['%s%d' % (k, len(J['arm']) - 1)] = np.array([getattr(o.pose.bones[x.name], k)[:] if POSED else getattr(x, k + '_local')[:] for x in b], float).reshape(-1, 3) @ W[:3, :3].T + W[:3, 3]
    arms = [a['name'] for a in J['arm']]
    for o in wear:
        ev = o.evaluated_get(dg); me = bpy.data.meshes.new_from_object(ev, preserve_all_data_layers=True, depsgraph=dg)
        if not len(me.polygons):
            continue
        me.calc_loop_triangles(); W = np.array(ev.matrix_world); k = len(J['mesh'])
        v = np.empty(len(me.vertices) * 3, 'f8'); me.vertices.foreach_get('co', v); v = v.reshape(-1, 3) @ W[:3, :3].T + W[:3, 3]
        t = np.empty(len(me.loop_triangles) * 3, 'i4'); me.loop_triangles.foreach_get('loops', t)
        mi = np.empty(len(me.loop_triangles), 'i4'); me.loop_triangles.foreach_get('material_index', mi)
        lv = np.empty(len(me.loops), 'i4'); me.loops.foreach_get('vertex_index', lv)
        n = np.empty(len(me.loops) * 3, 'f4'); me.corner_normals.foreach_get('vector', n); n = n.reshape(-1, 3) @ np.linalg.pinv(W[:3, :3]); n /= np.linalg.norm(n, axis=1)[:, None] + 1e-9
        slots = [s.material for s in ev.material_slots] or [None]; mi = np.clip(mi, 0, len(slots) - 1); row = []
        for m in slots:
            m = m.original if m else None
            if m and m.name not in mats:
                mats[m.name] = surface(m)
            row.append(m.name if m else '')
        layers = {x.name: x for x in me.uv_layers}; act = next((x for x in me.uv_layers if x.active_render), me.uv_layers.active)
        def read_uv(x):
            u = np.zeros(len(me.loops) * 2, 'f4')
            if x:
                x.uv.foreach_get('vector', u)
            return np.nan_to_num(u.reshape(-1, 2) * (1, -1) + (0, 1))
        uv = read_uv(act); loop_m = np.zeros(len(me.loops), 'i4'); loop_m[t] = np.repeat(mi, 3)
        for i, nm in enumerate(row):                                           # a picture that names its own layer
            q = (mats.get(nm) or {}).get('uv')
            if q and q in layers and act and q != act.name:
                uv[loop_m == i] = read_uv(layers[q])[loop_m == i]
        g = [x.name for x in o.vertex_groups]; wt = np.array([(i, x.group, x.weight) for i, q in enumerate(me.vertices) for x in q.groups if x.weight > 1e-4 and x.group < len(g)], 'f8').reshape(-1, 3)
        rig, hang, p, c = next((m.object.name for m in o.modifiers if m.type == 'ARMATURE' and m.object and m.object.name in arms), None), None, o.parent, o
        while p is not None:                                                   # helmets and weapons are often fixed on a bone instead of having weights
            if p.type == 'ARMATURE':
                rig = rig or p.name
                hang = hang or (c.parent_bone if c.parent_type == 'BONE' else None); break
            c, p = p, p.parent
        d.update({'v%d' % k: v, 'n%d' % k: n, 'uv%d' % k: uv.astype('f4'), 'lv%d' % k: lv, 't%d' % k: t.reshape(-1, 3), 'mi%d' % k: mi, 'w%d' % k: wt})
        J['mesh'].append({'name': o.name, 'groups': g, 'mats': row, 'arm': arms.index(rig) if rig in arms else -1, 'hang': hang, 'collection': [x.name for x in o.users_collection][:3]})
        bpy.data.meshes.remove(me)
    rows = list(mats.values())
    if SRC.lower().endswith(('.gltf', '.glb')):
        specular_gloss(rows)
    bare = [r for r in rows if not r['pic'].get('a')]
    for r in bare:
        from_folder(r, [m['name'] for m in J['mesh'] if m['mats'] == [r['name']]], len(rows) == 1)
    J['mats'] = rows; np.savez_compressed(os.path.join(OUT, 'raw.npz'), **d)
    with open(os.path.join(OUT, 'raw.json'), 'w', encoding='utf-8') as f:
        json.dump(J, f)
    print('BW READ', len(J['mesh']), 'meshes', len(J['arm']), 'skeletons', len(rows), 'materials')


try:
    main()
except Exception:
    traceback.print_exc()
    with open(os.path.join(OUT, 'error.txt'), 'w', encoding='utf-8') as f:
        f.write(traceback.format_exc()[-1500:])
