r"""bw_fast_models.py: linker_build of tools/custom_ff_core.py, but each model is made in a small copy of the project WITHOUT the pictures and without the models before it, and all are put together at the end.
The linker writes the whole zone again after every model; with 214 models that is hours. Every finished model stays in <build>/done, so a build that was ended (BO7 opened) goes on where it was.
use: import bw_fast_models; bw_fast_models.on()   self test: bw_fast_models.py <work folder> (three models, old way and new way, must give the same file)"""
import hashlib, json, os, shutil, sys, time
import custom_ff_core as C
J = lambda p: json.load(open(p, encoding='utf-8')); sha = lambda b: hashlib.sha256(b).hexdigest()


def put(p, j):
    with open(p, 'w', encoding='utf-8') as f: json.dump(j, f, indent=2)


def lite(project, out):
    """the project without its pictures: materials keep their bytes and lose only the list of pictures they need"""
    root = os.path.dirname(project); shutil.rmtree(out, ignore_errors=True); shutil.copytree(root, out, ignore=lambda d, n: [x for x in n if '_image_' in x and os.path.basename(d) == 'assets']); j = J(project); q = os.path.join(out, os.path.basename(project))
    j['assets'] = [dict(a, dependencies=[d for d in a['dependencies'] if not d.startswith('image:')]) for a in j['assets'] if a['type'] != 'image']
    for i, a in enumerate(j['assets']): a['order'] = i
    j['assetCount'] = len(j['assets']); put(q, j); return q


def base_key(sidecar, zone):
    """everything the finished materials depend on: the material list, the zone name and what MATERIAL_PATCH does to every one of them"""
    raw = open(sidecar, 'rb').read(); h = hashlib.sha256(raw + zone.encode())
    if C.MATERIAL_PATCH:
        for m in json.loads(raw)['materials']:
            r = bytearray(512); r[0x174:0x178] = bytes.fromhex('c0031e78'); C.MATERIAL_PATCH(m['name'], r); h.update(m['name'].encode() + bytes(r))
    return h.hexdigest()


KEY = 0x0c0de00000000000
key_of = lambda a: int(a['definitions'][0]['key'], 16)
helper = lambda new, i: {(a['type'], a['id']) for a in new[0][1]['assets']} if i > 1 else set()


def number(small, i, new):
    """every model's points carry a running number (and a check number made with it). The linker gives the first free one, so the first model stands in the small project and holds all the numbers before"""
    if i < 2: return small
    j = J(small); q = small[:-5] + '_n.json'; root = os.path.dirname(small); d, o = new[0]
    for a in o['assets']:
        n = len(j['assets']); b = open(d + '/' + a['type'] + '.bin', 'rb').read(); a = json.loads(json.dumps(a))
        if a['type'] == 'xmodelsurfs':
            b = bytearray(b)
            a['definitions'] += [{'offset': 312 + 8 * k, 'key': '%x' % (KEY + k + 1)} for k in range(1, i - 1)]       # all the numbers that are taken
        f = 'assets/%04d_helper.bin' % n; open(root + '/' + f, 'wb').write(b); a.update(order=n, data=dict(file=f, sha256=sha(bytes(b)))); j['assets'].append(a)
    j['assetCount'] = len(j['assets']); put(q, j); return q


def linker_build(linker, profile, zone, sidecar, models, build, log=print):
    C._require_linker_authorization(linker, profile); os.makedirs(build, exist_ok=True); done = build + '/done'; key = base_key(sidecar, zone); mark = build + '/base.txt'
    if not (os.path.isfile(mark) and open(mark).read() == key):
        shutil.rmtree(done, ignore_errors=True); p = C.run_linker(linker, 'p00_project', ['new-project', '--language', 'english', '--name', zone, '--profile', profile], build, log, profile=profile)
        p = C.run_linker(linker, 'p01_materials', ['compile-bo7-material', '--input', sidecar, '--project', p], build, log, profile=profile)
        if C.MATERIAL_PATCH: C.patch_materials(p, C.MATERIAL_PATCH)
        lite(p, build + '/lite')
        with open(mark, 'w') as f: f.write(key)
    base = C._project_in(build + '/p01_materials'); small = os.path.join(build, 'lite', os.path.basename(base)); have = {(a['type'], a['id']) for a in J(small)['assets']}; os.makedirs(done, exist_ok=True); full, skins, new = J(base), 0, []
    # what the glow table of this pack did to the materials is in the base already; a table that counts its hits gets them again here
    if C.MATERIAL_PATCH:
        for a in full['assets']: pass
    for i, m in enumerate(models, 1):
        skin = C.cast_bones(m['cast']) > 1; skins += skin; h = sha(open(m['cast'], 'rb').read() + (m['name'] + str(skin) + key).encode())[:24]; d = '%s/%s' % (done, h)
        if not os.path.isfile(d + '/ok.json'):
            t = time.time(); p = C.run_linker(linker, 'one', ['compile-bo7-model', '--input', m['cast'], '--project', number(small, i, new), '--name', m['name'], '--scale', '1'] + (['--skinned-radius', 'auto'] if skin else []), build, lambda s: None, profile=profile)
            j = J(p); add = [a for a in j['assets'] if (a['type'], a['id']) not in (have | helper(new, i))]; assert key_of(add[0]) == KEY + i, (m['name'], i, add[0]['definitions']); assert [a['type'] for a in add] == ['xmodelsurfs', 'xmodel'], (m['name'], [a['type'] for a in add]); shutil.rmtree(d, ignore_errors=True); os.makedirs(d)
            for a in add: shutil.copyfile(os.path.join(os.path.dirname(p), a['data']['file']), d + '/' + a['type'] + '.bin')
            put(d + '/ok.json', dict(assets=add, strings=j['scriptStringBytes'], rest={k: v for k, v in j.items() if k not in ('assets', 'assetCount', 'importedZoneSha256')})); log('  model %d/%d %s %.1f s' % (i, len(models), m['name'], time.time() - t))
        new.append((d, J(d + '/ok.json')))
    out = build + '/all'; shutil.rmtree(out, ignore_errors=True); shutil.copytree(os.path.dirname(base), out + '/project'); p = out + '/project/' + os.path.basename(base)
    for d, o in new:
        for a in o['assets']:
            n = len(full['assets']); a = dict(a, order=n, data=dict(a['data'], file='assets/%04d_%s_%s.bin' % (n, a['type'], a['id']))); shutil.copyfile(d + '/' + a['type'] + '.bin', out + '/project/' + a['data']['file']); full['assets'].append(a)
    assert len({(a['type'], a['id']) for a in full['assets']}) == len(full['assets']); rest = new[-1][1]['rest']; full.update({k: v for k, v in rest.items() if k in ('allocationPolicy', 'scriptStringBytes', 'compilerProfile')})
    full['assetCount'] = len(full['assets']); put(p, full)
    if skins:
        k = C.patch_skinned(p); assert len(k) == skins, (skins, len(k)); log('  %d models with a skeleton: bones of every surface written' % skins)
    reg = ['register-bo7-models', '--project', p]
    for m in models: reg += ['--name', m['name']]
    p = C.run_linker(linker, 'p03_register', reg, build, log, profile=profile); C.run_linker(linker, 'p04_build', ['build', '--project', p], build, log, profile=profile)
    for dp, _d, fn in os.walk(build + '/p04_build'):
        if zone + '.ff' in fn: return os.path.join(dp, zone + '.ff'), p
    raise RuntimeError('the linker build wrote no %s.ff' % zone)


OLD = C.linker_build
def on(): C.linker_build = linker_build
