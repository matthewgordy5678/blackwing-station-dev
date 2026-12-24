"""New characters on a stand-in game folder with a stand-in converter and a stand-in linker: nothing of the real game is touched, acts.exe is never started.
The changes of changes.md are put into copies of the neighbours first (or found in them already), so what is tested is the button as it will be."""
import hashlib, importlib.util, json, os, re, shutil, subprocess, sys, threading, time, types, unittest
from unittest import mock
HERE = os.path.dirname(os.path.abspath(__file__))
STAGED = os.path.basename(HERE) == 'new_characters'
S = os.path.dirname(HERE)
WORK = os.environ.get('BW_TEST_NEW') or 'D:/zm_bo7_work/all_ops_scratch_1223/new_characters/tests'
os.environ.setdefault('BW_TEST_KEEP', WORK + '/rooms')
os.makedirs(os.environ['BW_TEST_KEEP'], exist_ok=True)


def patched():
    """copies of the files changes.md names, with its changes in -> their folder"""
    text = open(os.path.join(HERE, 'changes.md' if STAGED else 'new_characters_changes.md'), encoding='utf-8').read()
    out, files = WORK + '/patched', {}
    for part in text.split('\n## ')[1:]:
        f = part.split('\n', 1)[0].strip()
        old, new = re.search(r'\nold:\n```\n(.*?)\n```\nnew:\n```\n(.*?)\n```', part, re.S).groups()
        at = os.path.join(S, f) if STAGED else os.path.join(HERE if f.startswith('test_') else os.path.dirname(HERE), os.path.basename(f))
        if not STAGED and f == 'install_tools.py':
            continue
        t = files.get(at) or open(at, encoding='utf-8').read()
        if new not in t:
            assert t.count(old) == 1, '%s: the old block was found %d times\n%s' % (f, t.count(old), old)
            t = t.replace(old, new)
        files[at] = t
    os.makedirs(out, exist_ok=True)
    for at, t in files.items():
        compile(t, at, 'exec')
        with open(os.path.join(out, os.path.basename(at)), 'w', encoding='utf-8', newline='') as o:
            o.write(t)
    return out


TOOLS = os.path.join(S, '..', '..', 'tools') if STAGED else os.path.dirname(HERE)
PATCHED = patched()
PATHS = [PATCHED] + ([HERE, os.path.join(S, 'new'), S] if STAGED else [HERE]) + [os.path.abspath(TOOLS)]
sys.path[:0] = PATHS
import bw_my_operator as M
import bw_one_button as O
import bw_characters as C
assert all(os.path.dirname(os.path.abspath(m.__file__)) == os.path.abspath(PATCHED) for m in (M, O, C))
import bw_new_characters as N
N.room, C.HEROES = lambda: WORK + '/no_room', WORK + '/no_heroes/characters/characters.json'                          # a stand-in that is missing never means the real ones
sys.path[:0] = [PATCHED]                                                           # bw_new_characters put its own folders in front
import test_bw_my_operator as Base
import test_bw_one_button as Button
assert os.path.dirname(os.path.abspath(Base.__file__)) == os.path.abspath(PATCHED) and Button.Base is Base
import own_character as OC
import bw_operator_rig as R
import bw_skin_check as SK
import bw_test_scheduler as sch
import bw_build_guard
K, rd, wr, quiet, tree = M.K, Base.rd, Base.wr, Base.quiet, Base.tree
B = O.C.B
LUA = '/blackwing_menu/lua/'
HERO_LUA = ['blackwing_heroes_data_post.lua', 'blackwing_hero_extras_data_post.lua', 'blackwing_hero_bodies_data_post.lua', 'blackwing_hero_sections_data_post.lua']


def model(verts=5000, **k):
    return json.dumps(dict(k, verts=verts))


def picture_file(p, size=16):
    from PIL import Image
    os.makedirs(os.path.dirname(p), exist_ok=True)
    Image.new('RGB', (size, size), (120, 60, 30)).save(p)
    return p


def fake_convert(path, h, out, log=print):
    """the colleague's part: a file with a few numbers becomes a made folder"""
    j = json.loads(rd(path))
    if j.get('bad'):
        raise OC.Missing('%s can not be made: %s' % (h['name'], j['bad']))
    if j.get('full'):
        raise OSError(28, 'No space left on device')
    m, d = 'bw_ch_' + h['slug'], '%s/made/%s' % (out, h['slug'])
    t = picture_file(d + '/textures/a.png')
    wr(d + '/%s.cast' % m, 'cast ' + json.dumps(j, sort_keys=True))
    info = {'idx': h['idx'], 'name': h['name'], 'slug': h['slug'], 'era': h['era'], 'model': m, 'source_kind': 'file', 'source': [os.path.basename(path)], 'surfaces': 1, 'verts': j['verts'], 'tris': 10, 'pixels': j.get('pixels', 256), 'model_in': {'look': j.get('look') or []},
            'height_inches': 72.0, 'radius': 50.0, 'stretch_rest': 0, 'stretch_pose': 0, 'loose_limbs': 0, 'notes': [], 'faults': j.get('faults') or [], 'rows': [{'name': 'm', 'albedo': {'path': t}, 'normal': {'path': t}, 'roughness': {'path': t}, 'occlusion': {'path': t}}]}
    wr(d + '/character.json', json.dumps(info))
    return info


def fake_find(path):
    if os.path.isfile(path):
        return [path] if path.lower().endswith(N.MODELS) else []
    return [os.path.join(d, n) for d, _s, f in os.walk(path) for n in f if n.lower().endswith(N.MODELS)]


FAKE_IN = types.ModuleType('bw_model_in')
FAKE_IN.find, FAKE_IN.convert, FAKE_IN.faults = fake_find, fake_convert, lambda info: info.get('faults') or []
FAKE_IN.picture = lambda info, out: picture_file('%s/pictures/%s.png' % (out, info['slug']))
FAKE_IN.face = lambda info, out: picture_file('%s/pictures/face_%s.png' % (out, info['slug']), 64)


class New(unittest.TestCase):
    for _n in ('switches', 'pick', 'fake_put', 'bundle', 'map_packs', 'game', 'setup_', 'fake_pack', 'fake_build', 'click'):
        locals()[_n] = getattr(Button.One, _n)

    def setUp(s):
        Button.One.setUp(s)
        assert all(os.path.abspath(p).startswith(os.path.abspath(s.root)) for p in (N.room(), C.HEROES, M.store(), s.g.root, s.g.keep))
        for n in HERO_LUA + ['blackwing_perks_data_post.lua']:
            wr(s.mods + LUA + n, rd(Base.SRC + '/lua/' + n))
        os.makedirs(s.mods + '/blackwing_menu/images', exist_ok=True)
        s.zones, s.link, s.child_do, s.disk = [], lambda folder, infos: None, lambda kind, j: None, {'C': 50., 'E': 50.}
        fakes = [(N, 'child', s.child), (OC, 'zone', s.zone), (R, 'append_socket', s.socket), (OC.C, 'check_zone_file', lambda ff, z: (True, {'all': True}, z)), (SK, 'check', s.skin),
                 (sch, 'snapshot', lambda *_a: {'bo7_running': False, 'ram_free_mb': 99999, 'cpu_pct': 1, 'gpu': None, 'disk_free_gb': s.disk}), (bw_build_guard, 'assert_build_allowed', lambda _w: None), (N, '_free', lambda p: 50.)]
        for o, k, v in fakes:
            q = mock.patch.object(o, k, v); q.start(); s.addCleanup(q.stop)
        q = mock.patch.dict(sys.modules, bw_model_in=FAKE_IN); q.start(); s.addCleanup(q.stop)
        s.bad_skin, s.box = {}, N.inbox()
        os.makedirs(s.box)

    # ---------------------------------------------------------------- the stand-ins
    def child(s, kind, j, game, log, stop):
        """as N.child, in this process"""
        box = os.path.join(N.room(), 'work'); os.makedirs(box, exist_ok=True)
        j = dict(json.loads(json.dumps(j)), result=os.path.join(box, kind + '_result.json')); wr(j['result'], '{}')
        s.child_do(kind, j)
        {'take': N.take, 'pack': N.build}[kind](j)
        M.still_closed(game); N._halted(stop)
        return json.loads(rd(j['result']))

    def socket(s, src, dst, skel):
        s.assertEqual((len(skel), skel[-1]['name']), (82, 'tag_weapon_right'))
        wr(str(dst), rd(str(src)) + b' + gun bone')
        return json.loads(rd(os.path.join(os.path.dirname(str(src)), 'character.json')))['verts']

    def zone(s, folder, infos, maps=None, shown=None, log=print, zones=None):
        """the linker"""
        s.link(folder, infos)
        casts = b''.join(rd('%s/made/%s/%s.cast' % (OC.OUT, i['slug'], i['model'])) for i in infos)
        assert casts.count(b'gun bone') == len(infos)
        d = '%s/%s' % (zones, folder); s.zones.append((folder, [i['model'] for i in infos]))
        for n, b in {'mod.ff': b'ZONE ' + casts, 'mod.json': '{}', 'README.md': 'x', 'characters.json': '{}', 'custom_ff_maker.json': '{"tool": "t"}',
                     'bw_models.json': json.dumps({'format': 'f', 'models': [{'name': i['model'], 'verts': i['verts']} for i in infos]})}.items():
            wr(d + '/' + n, b)
        return d

    def skin(s, ff):
        n = rd(ff).count(b'gun bone')
        return {'models': n, 'plain': 0, 'bad': {m: w for m, w in s.bad_skin.items() if any(m in z[1] for z in s.zones[-1:])}}

    # ---------------------------------------------------------------- helpers
    def file(s, name, verts=5000, **k):
        wr(s.box + '/' + name, model(verts, **dict({'n': name}, **k))); return s.box + '/' + name

    def add(s, items=None, **k):
        return N.add(s.g, items, quiet, **k)

    def table(s):
        return json.loads(rd(s.store + '/packs.json'))['packs']

    def heroes(s):
        return json.loads(rd(C.HEROES))['heroes']

    def good(s):
        """what must be true at every moment: each pack of packs.json whole, every number and model once, list and store of one mind"""
        ps = s.table(); M.check_store(ps, s.store, quiet)
        rows = [r for p in ps for r in M.rows_of(s.store + '/' + p)]
        s.assertEqual(len({r[0] for r in rows}), len(rows)); s.assertEqual(len({r[1] for r in rows}), len(rows))
        s.assertEqual([h['idx'] for h in s.heroes()], list(range(len(s.heroes()))))
        return rows

    def old(s):
        return {k: v for k, v in tree(s.store).items() if re.match(r'bw_own_chars_(0\d|1[012])\b', k)}

    # ---------------------------------------------------------------- one new character
    def test_from_the_inbox_to_the_page_and_back_out(s):
        before, store = s.game(), s.old(); n0 = len(s.heroes()); s.assertEqual(n0, 745)
        s.file('darth_talon.glb')
        w = N.waiting(s.g); s.assertEqual([(i['name'], i['idx'], i['why_not'], i['kind']) for i in w if not i['old']], [('Darth Talon', None, '', 'file')])
        steps = []; r = s.add(step=lambda *a: steps.append(a))
        s.assertEqual((r['refused'], r['known']), ({}, {})); s.assertEqual([(m['name'], m['idx'], m['pack'], m['model']) for m in r['made']], [('Darth Talon', 745, 'bw_own_chars_13', 'bw_ch_darth_talon')])
        s.assertTrue(os.path.isfile(r['made'][0]['picture'])); s.assertEqual(steps[-1], ('new', 'ok', '1 new'))
        s.assertEqual(s.game(), before)                                                                 # nothing in the game folder yet
        s.assertEqual(s.old(), store); s.good(); s.assertEqual(os.listdir(s.box), [])
        d = s.store + '/bw_own_chars_13'
        s.assertEqual(sorted(os.listdir(d)), sorted(['mod.ff', 'characters.json', 'bw_models.json', 'custom_ff_maker.json', 'README.md', M.STAMP]))
        st = json.loads(rd(d + '/' + M.STAMP)); s.assertEqual((st['format'], st['pack'], st['heroes'], st['gun_bone'], st['skin']), ('blackwing_character_pack/2', 'bw_own_chars_13', 1, 'tag_weapon_right', 1))
        s.assertEqual((st['bytes'], st['mod_ff']), (os.path.getsize(d + '/mod.ff'), hashlib.sha256(rd(d + '/mod.ff')).hexdigest()))
        h = s.heroes()[745]; s.assertEqual((h['row']['name'], h['row']['img'], h['own_model']), ('DARTH TALON', 'bw_face_darth_talon', 'bw_ch_darth_talon'))
        # like every other pack into the game
        s.assertIn('9 of 10 character packs', ' '.join(M.set_up(s.g))); s.setup_(); s.assertEqual(M.set_up(s.g), [])
        lua = rd(s.mods + LUA + HERO_LUA[0]).decode(); s.assertIn('{ idx=745, name="DARTH TALON"', lua)
        s.assertEqual(rd(s.mods + '/blackwing_menu/images/bw_face_darth_talon.png')[:4], b'\x89PNG')
        s.assertIn('["bw_own_chars_13"] = "745"', rd(s.mods + LUA + M.S.INDEX).decode()); s.assertIn('[745] = "bw_ch_darth_talon"', rd(s.mods + '/bw_own_chars_13/lua/bw_own_chars_13_list_post.lua').decode())
        s.assertIn('Darth Talon', [p['name'] for p in M.people(s.g) if p['pack'] == 'bw_own_chars_13'])
        p = M.plan(s.g, 745); s.assertEqual(p['on']['bw_own_chars_13'], True); M.bring(s.g, p, quiet, 4); s.assertEqual(M.picked(s.g), (745, 'bw_ch_darth_talon')); s.assertTrue(M.status(s.g)['in'])
        # and the whole way back
        M.undo(s.g, quiet); M.undo(s.g, quiet); same = lambda g: {k: v for k, v in g.items() if not k.endswith('picks.json')}
        s.assertEqual(same(s.game()), same(before)); s.assertEqual(M.picked(s.g)[0], 51)
        s.assertEqual(len(s.heroes()), 746); s.assertIn('new', ' '.join(['new'] if not N.todo(s.g)[0] else []))    # his number stays his, nothing is made again
        s.setup_(); s.assertIn('{ idx=745, name="DARTH TALON"', rd(s.mods + LUA + HERO_LUA[0]).decode())

    def test_no_row_of_another_hero_is_lost(s):
        old = {n: rd(s.mods + LUA + n) for n in HERO_LUA}; s.file('a_new_one.glb'); s.add(); s.setup_()
        for n, b in old.items():
            left = [x for x in b.split(b'\n') if x.strip()]; now = set(rd(s.mods + LUA + n).split(b'\n')); s.assertEqual([x for x in left if x not in now], [], n)
        lua = rd(s.mods + LUA + HERO_LUA[0]).decode(); s.assertEqual([int(x) for x in re.findall(r'^\s*\{ idx=(\d+), name=', lua, re.M)], list(range(746)))

    def test_the_same_file_twice_is_one_hero(s):
        s.file('kira.glb'); s.add(); store = tree(s.store)
        s.file('kira.glb'); r = s.add(); s.assertEqual((r['made'], r['refused']), ([], {})); s.assertIn('there already: Kira', r['known']['Kira'])
        s.file('another name.glb', n='kira.glb'); r = s.add(); s.assertEqual(r['made'], []); s.assertIn('Kira', str(r['known']))
        s.assertEqual(os.listdir(s.box), []); s.assertEqual({k: v for k, v in tree(s.store).items() if '_old' not in k}, store); s.assertEqual(len(s.heroes()), 746)
        s.file('kira.glb', 5001); r = s.add(); s.assertEqual(list(r['refused']), ['Kira']); s.assertIn('Give the file another name', r['refused']['Kira'])
        s.assertEqual(s.add()['refused'], {}); s.assertIn('another name', N.waiting(s.g, False)[0]['why_not'])          # said once, not tried again and again
        s.assertFalse(N.todo(s.g)[0]); s.assertIn('Kira did not come in', N.todo(s.g)[1][0])

    def test_the_last_pack_grows_then_the_next_one_starts(s):
        store = s.old()
        s.file('one.glb', 300_000); s.add(); s.file('two.glb', 275_000); s.file('three.glb', 10); s.add()
        s.assertEqual(s.zones, [('bw_own_chars_13', ['bw_ch_one']), ('bw_own_chars_13', ['bw_ch_one', 'bw_ch_three']), ('bw_own_chars_14', ['bw_ch_two'])])
        s.file('four.glb', 299_000, pixels=100e6); s.file('five.glb', 10, pixels=20e6); s.add()
        s.assertEqual({p: [r[2] for r in M.rows_of(s.store + '/' + p)] for p in s.table() if p >= 'bw_own_chars_13'}, {'bw_own_chars_13': ['ONE', 'THREE'], 'bw_own_chars_14': ['TWO', 'FIVE'], 'bw_own_chars_15': ['FOUR']})
        s.assertEqual(s.old(), store); s.assertEqual(len({r[0] for r in s.good()}), len(s.good())); s.assertEqual(json.loads(rd(s.store + '/packs.json'))['heroes'], 28 + 5)
        s.setup_(); s.assertEqual(M.set_up(s.g), [])
        s.file('six.glb', 10); s.add(); s.assertIn('packs are the ones from before', ' '.join(M.set_up(s.g))); s.setup_(); s.assertEqual(M.set_up(s.g), [])

    def test_too_big_and_other_faults_are_one_sentence(s):
        s.file('giant.glb', 575_001); s.file('sharp.glb', pixels=120e6); s.file('torn.glb', faults=['Torn is torn while standing.']); s.file('no bones.glb', bad='it has no skeleton.'); s.file('fine.glb')
        wr(s.box + '/notes.docx', 'x'); wr(s.box + '/a.rar', 'x'); wr(s.box + '/half.glb.part', 'x'); os.makedirs(s.box + '/empty')
        r = s.add(); s.assertEqual([m['name'] for m in r['made']], ['Fine']); s.assertEqual(sorted(r['refused']), ['Giant', 'No Bones', 'Sharp', 'Torn'])
        s.assertIn('575,001 points', r['refused']['Giant']); s.assertIn('pictures of Sharp are too big', r['refused']['Sharp']); s.assertEqual(r['refused']['Torn'], 'Torn is torn while standing.')
        w = {i['name']: i['why_not'] for i in N.waiting(s.g, False)}; s.assertEqual(set(w), {'Giant', 'No Bones', 'Sharp', 'Torn', 'Notes', 'A', 'Empty'}); s.assertTrue(all(w.values())); s.assertIn('Unpack', w['A'])
        s.file('torn.glb', 4999); s.assertTrue(N.todo(s.g)[0]); s.assertEqual([m['name'] for m in s.add()['made']], ['Torn'])                # a better file under the same name is tried

    def test_a_folder_with_two_characters_and_one_with_two_kinds(s):
        wr(s.box + '/pack/ahsoka.glb', model(11)); wr(s.box + '/pack/rex.fbx', model(12)); wr(s.box + '/pack/rex.glb', model(13)); wr(s.box + '/Sketchfab Thrawn/source/scene.gltf', '{"verts": 14, "buffers": [{"uri": "scene.bin"}]}'); wr(s.box + '/Sketchfab Thrawn/source/scene.bin', 'b')
        r = s.add(); s.assertEqual(sorted((m['name']) for m in r['made']), ['Ahsoka', 'Rex', 'Sketchfab Thrawn']); s.assertEqual(sum(x['verts'] for x in json.loads(rd(s.store + '/bw_own_chars_13/bw_models.json'))['models']), 11 + 13 + 14)

    def test_copies_levels_and_names_that_say_nothing(s):
        a = model(21); wr(s.box + '/Kit Fisto/kit.glb', a); wr(s.box + '/Kit Fisto/kit copy.glb', a); wr(s.box + '/ewok/ewok_lod1.glb', model(5)); wr(s.box + '/ewok/ewok_LOD0.glb', model(50)); wr(s.box + '/Zanna Quill/source/Unity2Skfb.gltf', model(31)); wr(s.box + '/Zanna Quill/head.fbx', model(9))
        r = s.add(); s.assertEqual(len([m for m in r['made'] if 'Kit' in m['name']]), 1); s.assertEqual(sorted(m['name'] for m in r['made'])[0], 'Ewok'); s.assertIn('Zanna Quill', [m['name'] for m in r['made']]); s.assertEqual(len(r['made']), 3); s.assertEqual(r['refused'], {})
        s.assertIn(50, [x['verts'] for x in json.loads(rd(s.store + '/bw_own_chars_13/bw_models.json'))['models']])
        src = s.root + '/Downloads'; wr(src + '/princess-leia/source/4353787c7e0048dab204795ab1387d05.blend', model(41)); wr(src + '/scene.glb', model(42)); wr(src + '/cal/unzipped/x.fbx', model(43))
        s.assertEqual([os.path.basename(p) for p in N.put_in([src + '/princess-leia/source/4353787c7e0048dab204795ab1387d05.blend', src + '/scene.glb', src + '/cal/unzipped'], quiet)], ['PRINCESS LEIA.blend', 'SCENE.glb', 'CAL'])

    def test_put_in_takes_what_belongs_to_the_model(s):
        src = s.root + '/downloads'; wr(src + '/x/scene.gltf', '{"verts": 14, "buffers": [{"uri": "scene.bin"}], "images": [{"uri": "textures/a%20b.png"}, {"uri": "../../secret.png"}]}'); wr(src + '/x/scene.bin', 'b'); wr(src + '/x/textures/a b.png', 'p'); wr(src + '/secret.png', 's'); wr(src + '/bo.glb', model())
        before = tree(src); a = N.put_in([src + '/x/scene.gltf', src + '/bo.glb'], quiet); b = N.put_in([src + '/bo.glb'], quiet)
        s.assertEqual([os.path.basename(x) for x in a + b], ['X', 'bo.glb', 'bo (2).glb']); s.assertEqual(sorted(tree(s.box)), sorted(os.path.normpath(x) for x in ('X/scene.gltf', 'X/scene.bin', 'X/textures/a b.png', 'bo.glb', 'bo (2).glb'))); s.assertEqual(tree(src), before)
        with s.assertRaisesRegex(K.Stop, 'not there any more'):
            N.put_in([src + '/none.glb'], quiet)

    def test_put_in_brings_the_pictures(s):
        """seen with real files 12-23: the pictures of a Sketchfab download lie in ../textures, without them he is refused as grey"""
        src = s.root + '/Downloads'; wr(src + '/maul/source/darthmaul.fbx', model(1)); wr(src + '/maul/textures/head.png', 'p'); wr(src + '/rex/rex.fbx', model(2)); wr(src + '/rex/helmet.tga', 'p'); wr(src + '/rex/notes.txt', 'n')
        wr(src + '/solo.fbx', model(3)); wr(src + '/holiday.jpg', 'private'); wr(src + '/solo_skin.png', 'p'); wr(src + '/bo/source/x.glb', model(4)); wr(src + '/bo/textures/bo.png', 'p')
        wr(src + '/mace/source/Unity2Skfb_unpacked/Unity2Skfb.gltf', '{"verts": 5}'); wr(src + '/mace/textures/m.png', 'p')
        N.put_in([src + '/mace/source/Unity2Skfb_unpacked/Unity2Skfb.gltf', src + '/maul/source/darthmaul.fbx', src + '/rex/rex.fbx', src + '/solo.fbx', src + '/bo/source'], quiet)
        s.assertEqual(sorted(x.replace(os.sep, '/') for x in tree(s.box)), ['BO/source/x.glb', 'BO/textures/bo.png', 'MACE/Unity2Skfb.gltf', 'MACE/textures/m.png', 'darthmaul/darthmaul.fbx', 'darthmaul/textures/head.png', 'rex/helmet.tga', 'rex/rex.fbx', 'solo/solo.fbx', 'solo/solo_skin.png'])
        s.assertEqual(sorted(m['name'] for m in s.add()['made']), ['Bo', 'Darthmaul', 'Mace', 'Rex', 'Solo'])

    # ---------------------------------------------------------------- a hero of the Character Maker
    def test_a_hero_with_a_bo3_model(s):
        made = []

        def convert(h, book, log=print):
            made.append(h['name']); p = s.root + '/src.glb'; wr(p, model(77)); return fake_convert(p, h, OC.OUT)
        with mock.patch.object(OC, 'Book', lambda cache=None: types.SimpleNamespace(sheet={})), mock.patch.object(OC, 'source', lambda h, _b: {'kind': 'bo3' if h['name'] != 'REAPER' else 'none', 'names': [], 'parts': ['x']}), mock.patch.object(OC, 'convert', convert):
            w = {i['name']: i for i in N.waiting(s.g)}; s.assertTrue(w['Seraph']['old']); s.assertEqual(w['Seraph']['why_not'], ''); s.assertEqual(w['Reaper']['why_not'], 'No model of this hero is on this PC. Add a model file with his name.')
            s.assertEqual(s.add()['made'], [])                                                           # the button by itself leaves the old ones alone
            r = s.add([w['Seraph']]); s.assertEqual([(m['name'], m['idx']) for m in r['made']], [('Seraph', w['Seraph']['idx'])]); s.assertEqual(made, ['SERAPH']); s.assertEqual(len(s.heroes()), 745)
            s.assertNotIn('Seraph', [i['name'] for i in N.waiting(s.g)]); s.good()
            s.setup_(); s.assertEqual(M.set_up(s.g), []); s.assertIn('{ idx=740, name="SERAPH"', rd(s.mods + LUA + HERO_LUA[0]).decode())
            j = json.loads(rd(C.HEROES)); s.assertEqual(j['heroes'][740]['own_model'], 'bw_ch_seraph'); j['heroes'][740]['row']['name'] = 'SERAPH TWO'; wr(C.HEROES, json.dumps(j)); s.assertEqual(N.waiting(s.g, False), [])   # a new name moves nobody

    # ---------------------------------------------------------------- cut off
    def test_cut_off_at_every_write(s):
        """PC off at the n-th write or rename of a click that puts a second hero into pack 13: always a good state, and the next click ends it"""
        s.file('first.glb'); s.add(); s.setup_(); store, n, real = s.old(), 0, (K.write_atomic, K._copy, N._rename)
        base = s.root; names = []
        while True:
            n += 1; left = [n]; names.append('x%d' % n); s.file('x%d.glb' % n, 100 + n)

            def dies(f):
                def g(*a, **k):
                    left[0] -= 1
                    if left[0] == 0:
                        raise KeyboardInterrupt
                    return f(*a, **k)
                return g
            with mock.patch.object(K, 'write_atomic', dies(real[0])), mock.patch.object(K, '_copy', dies(real[1])), mock.patch.object(N, '_rename', dies(real[2])):
                try:
                    s.add(); done = True
                except KeyboardInterrupt:
                    done = False
            if N.read()['half'] is None:
                s.good()
            s.assertEqual(s.old(), store, n)
            if not done:
                s.assertTrue(N.todo(s.g)[0] or 'X%d' % n in [r[2] for r in s.good()], n)
                N.rows(s.g); s.add()
            rows = s.good(); s.assertEqual([r[2] for r in rows].count('X%d' % n), 1, n); s.assertEqual(N.read()['half'], None); s.assertFalse(N.todo(s.g)[0], n)
            if done:
                break
        s.assertGreater(n, 12); s.assertEqual(sorted(r[2] for r in s.good() if r[0] >= 745), sorted(['FIRST'] + [x.upper() for x in names])); s.assertEqual(base, s.root)
        s.assertEqual(len(s.heroes()), 746 + n); s.setup_(); s.assertEqual(M.set_up(s.g), [])

    def test_the_linker_fails(s):
        """a fault about one character leaves him out, any other changes nothing"""
        s.file('good.glb'); s.file('broken.glb', 4000); before = tree(s.store)

        def link(folder, infos):
            for i, x in enumerate(infos, 1):
                if x['name'] == 'BROKEN':
                    raise RuntimeError('p02_model_%03d failed (exit 3): bad surface' % i)
        s.link = link; r = s.add(); s.assertEqual([m['name'] for m in r['made']], ['Good']); s.assertIn('refused by the pack builder', r['refused']['Broken'])
        s.assertEqual([(i['name'], bool(i['why_not'])) for i in N.waiting(s.g, False)], [('Broken', True)]); s.assertEqual(s.add()['made'], []); s.assertEqual(len(s.heroes()), 746); s.good()
        s.file('later.glb'); mid = {k: v for k, v in tree(s.store).items()}

        def full(folder, infos):
            raise RuntimeError('p04_build failed (exit 1): No space left on device')
        s.link = full
        with s.assertRaisesRegex(K.Stop, 'could not be built.*Nothing was changed, the made characters stay'):
            s.add()
        s.assertEqual(tree(s.store), mid); s.assertEqual(len(s.heroes()), 746); s.assertTrue(set(before) < set(mid))
        made = []; s.link = lambda f, i: None; s.child_do = lambda kind, j: made.append(kind); s.assertEqual([m['name'] for m in s.add()['made']], ['Later']); s.assertIn('pack', made)

    def test_a_fault_nobody_is_named_in(s):
        """the linker says no and not to whom: one by one, the good ones come in, the bad one is refused with a sentence"""
        s.file('anna.glb'); s.file('bert.glb'); s.file('carl.glb')

        def link(folder, infos):
            if 'BERT' in [i['name'] for i in infos]:
                raise RuntimeError('p04_build failed (exit 3): bad block')
        s.link = link; r = s.add(); s.assertEqual(sorted(m['name'] for m in r['made']), ['Anna', 'Carl']); s.assertEqual(list(r['refused']), ['Bert']); s.assertIn('bad block. Without him the pack is fine', r['refused']['Bert'])
        s.assertEqual(sorted(h['idx'] for h in s.heroes())[-1], 746); s.good(); s.assertFalse(N.todo(s.g)[0]); s.assertEqual(s.add()['made'], [])

    def test_the_drive_is_full_while_the_pack_is_kept(s):
        s.file('a.glb'); real = K._copy; before = tree(s.store)

        def full(a, b):
            if '_new' in b and b.endswith('mod.ff'):
                os.makedirs(os.path.dirname(b), exist_ok=True); wr(b, 'half'); raise OSError(28, 'No space left on device')
            return real(a, b)
        with mock.patch.object(K, '_copy', full), s.assertRaisesRegex(K.Stop, r'A drive was full in the middle \(.*GB free\)\. What is finished stays'):
            s.add()
        s.assertEqual(tree(s.store), before); s.assertFalse(os.path.exists(s.store + '/_new/')); s.assertEqual(len(s.heroes()), 745); s.assertEqual([m['idx'] for m in s.add()['made']], [745]); s.good()

    def test_nothing_big_stays_behind(s):
        """stopped, or the PC went off: the gigabytes of a half pack go, the report of the linker stays"""
        work = N.room() + '/work'

        def link(folder, infos):
            wr(work + '/packs/_work_' + folder + '/build/linker.log', 'what it said'); wr(work + '/packs/_work_' + folder + '/build/p02/big', 'x' * 999); raise KeyboardInterrupt
        s.file('a.glb'); s.link = link
        with s.assertRaises(KeyboardInterrupt):
            s.add()
        s.assertFalse(os.path.exists(work + '/packs/_work_bw_own_chars_13')); s.assertEqual(rd(work + '/linker_failed.log'), b'what it said')
        for p in (work + '/packs/_work_bw_own_chars_13/big', N.room() + '/_model_in/x/y', s.store + '/_new/bw_own_chars_13_x/mod.ff'):
            wr(p, 'left by a power cut')
        s.link = lambda f, i: None; s.add(); s.assertEqual([d for d in (work + '/packs', work + '/input', N.room() + '/_model_in', s.store + '/_new') if os.path.exists(d)], [])

    def test_a_hero_without_a_picture_gets_his_face(s):
        i = next(h['idx'] for h in s.heroes() if h['idx'] and not h['row'].get('img')); name = s.heroes()[i]['row']['name']; before = s.game()

        def convert(h, book, log=print):
            p = s.root + '/src.glb'; wr(p, model(77)); return fake_convert(p, h, OC.OUT)
        with mock.patch.object(OC, 'Book', lambda cache=None: types.SimpleNamespace(sheet={})), mock.patch.object(OC, 'source', lambda h, _b: {'kind': 'bo3', 'names': [], 'parts': ['x']}), mock.patch.object(OC, 'convert', convert):
            r = s.add([w for w in N.waiting(s.g) if w['idx'] == i]); s.assertEqual([m['idx'] for m in r['made']], [i])
        img = s.heroes()[i]['row']['img']; s.assertTrue(img.startswith('bw_face_')); s.assertFalse(N.todo(s.g)[0]); s.setup_(); s.assertEqual(M.set_up(s.g), [])
        row = next(x for x in rd(s.mods + LUA + HERO_LUA[0]).decode().split('\n') if '{ idx=%d, name=' % i in x); s.assertIn('img="%s"' % img, row); s.assertIn(name, row); s.assertTrue(os.path.isfile(s.mods + '/blackwing_menu/images/%s.png' % img))
        M.undo(s.g, quiet); s.assertEqual(s.game(), before)

    def test_the_character_maker_accepts_the_new_one(s):
        """its own check has no fault about him, before and after the button wrote him into the game: a fault would block its Save for ever"""
        s.file('mine.glb'); s.add()
        for _k in range(2):
            m = N.hero_list(s.g, full=True); s.assertEqual([c for c in m.check() if c[0] == 'ERROR'], []); s.assertEqual(m.hero(745)['row']['name'], 'MINE')
            if not _k:
                s.setup_()
        s.assertEqual([c for c in m.check() if c[1] == 745 and 'portrait' in c[2]], [])

    def test_a_pack_cut_short_in_the_store(s):
        s.file('mine.glb'); s.add(); f = s.store + '/bw_own_chars_13/mod.ff'; wr(f, rd(f)[:9]); s.assertTrue(N.todo(s.g)[0]); s.assertEqual([(m['idx'], m['pack']) for m in s.add()['made']], [(745, 'bw_own_chars_13')]); s.good(); s.assertFalse(N.todo(s.g)[0])

    def test_a_body_that_could_not_be_seen_stays_out(s):
        s.file('ghost.glb'); s.bad_skin = {'bw_ch_ghost': ['no radius']}; r = s.add(); s.assertIn('could not be seen in BO7: no radius', r['refused']['Ghost']); s.assertEqual(r['made'], []); s.assertNotIn('bw_own_chars_13', s.table()); s.assertEqual(len(s.heroes()), 745)

    def test_the_drives(s):
        s.file('a.glb'); s.disk = {'C': 9.4, 'E': 14.}; before = tree(s.root)
        with s.assertRaisesRegex(K.Stop, r'drive C: has 9\.4 GB free and needs 15 GB \(5\.\d GB more\) and drive E: has 14\.0 GB free and needs 15 GB') as e:
            s.add()
        s.assertEqual(str(e.exception).count('\n'), 0); s.assertEqual({k: v for k, v in tree(s.root).items() if 'lock' not in k}, {k: v for k, v in before.items() if 'lock' not in k}); s.assertEqual(sch.MIN_FREE_DISK_GB, 15)
        s.disk = {'C': 50., 'E': 50.}; s.file('full.glb', full=1)
        with s.assertRaisesRegex(K.Stop, 'could not be finished.*Press the button again'):
            s.add()
        os.remove(s.box + '/full.glb'); s.assertEqual([m['name'] for m in s.add()['made']], ['A'])             # what was made before it is not made twice

    def test_bo7_opens_while_a_pack_is_built(s):
        s.file('a.glb'); real, n, said = O.wait_closed, [0], []

        def opens(kind, j):
            n[0] += 1
            if n[0] in (1, 3):                                                                           # once while a file is read, once under the linker
                s.open = 'BO7'
        s.child_do = opens; one = Button.One
        with mock.patch.object(O, 'wait_closed', lambda *a: one.shut(s, real, *a)):
            r = s.add(waiting=said.append)
        s.assertEqual([m['idx'] for m in r['made']], [745]); s.assertEqual([x for x in said if x], ['BO7', 'BO7']); s.assertEqual(len(s.heroes()), 746); s.good()

    def test_it_can_be_stopped(s):
        s.file('a.glb'); stop = threading.Event(); s.child_do = lambda kind, j: stop.set() if kind == 'pack' else None
        with s.assertRaises(O.Cancelled):
            s.add(stop=stop)
        s.child_do = lambda kind, j: None; s.assertNotIn('bw_own_chars_13', s.table()); s.assertEqual([m['name'] for m in s.add()['made']], ['A'])

    def test_one_at_a_time(s):
        with M.only(s.g, 'new.lock', 'x'), s.assertRaisesRegex(K.Stop, 'Another window is adding'):
            s.add()

    # ---------------------------------------------------------------- other tools in between
    def test_the_character_maker_took_the_number(s):
        """the Character Maker was open and saved its own new hero over ours: his 745 stays his, ours gets 746 and the pack with it, built once"""
        s.file('mine.glb'); s.add(); s.setup_()
        j = json.loads(rd(C.HEROES)); other = json.loads(json.dumps(j['heroes'][744])); other['idx'] = other['row']['idx'] = 745; other['row']['name'] = 'SOMEBODY ELSE'; j['heroes'][745] = other
        lua = s.mods + LUA + HERO_LUA[0]; t = rd(lua).decode(); s.assertEqual(t.count('name="MINE"'), 1); wr(lua, t.replace('name="MINE"', 'name="SOMEBODY ELSE"')); wr(C.HEROES, json.dumps(j))
        s.assertTrue(N.todo(s.g)[0]); r = s.add(); s.assertEqual(r['made'], []); s.assertEqual(len(s.zones), 1)
        s.assertEqual([(h['row']['name'], h.get('own_model')) for h in s.heroes()[745:]], [('SOMEBODY ELSE', None), ('MINE', 'bw_ch_mine')]); s.assertEqual(M.rows_of(s.store + '/bw_own_chars_13'), [(746, 'bw_ch_mine', 'MINE')]); s.good()
        s.assertIn('packs are the ones from before', ' '.join(M.set_up(s.g))); s.setup_(); s.assertEqual(M.set_up(s.g), []); t = rd(lua).decode(); s.assertIn('{ idx=745, name="SOMEBODY ELSE"', t); s.assertIn('{ idx=746, name="MINE"', t)

    def test_the_hero_list_went_back_to_an_old_one(s):
        old = rd(C.HEROES); s.file('mine.glb'); s.add(); wr(C.HEROES, old); s.assertEqual([i['kind'] for i in N.waiting(s.g, False)], ['finish'])
        s.file('next.glb'); s.assertEqual([m['idx'] for m in s.add()['made']], [746]); s.assertEqual([h['row']['name'] for h in s.heroes()[745:]], ['MINE', 'NEXT'])

    def test_packs_json_was_made_new(s):
        """finish_packs.py writes only its own twelve"""
        old = rd(s.store + '/packs.json'); s.file('mine.glb'); s.add(); wr(s.store + '/packs.json', old); s.assertTrue(N.todo(s.g)[0]); s.assertEqual(s.add()['made'], []); s.assertIn('bw_own_chars_13', s.table()); s.assertEqual(len(s.zones), 1); s.good()

    def test_the_pack_folder_is_gone(s):
        s.file('mine.glb'); s.add(); os.replace(s.store + '/bw_own_chars_13', s.root + '/away'); s.assertEqual([(m['idx'], m['pack']) for m in s.add()['made']] or None, None if not N else [(745, 'bw_own_chars_13')]); s.good(); s.assertEqual(len(s.heroes()), 746)

    def test_a_damaged_list_stops_it(s):
        s.file('mine.glb'); s.add(); s.setup_(); s.file('two.glb'); wr(N._list(), 'xx'); s.assertEqual([m['idx'] for m in s.add()['made']], [746])          # the copy from before
        wr(N._list(), 'xx'); wr(N._list() + '.before', '')
        with s.assertRaisesRegex(K.Stop, 'cannot be read.*Nothing was changed'):
            s.add()
        n = O.look(s.g); s.assertNotIn('new', n['todo']); s.assertIn('ready', n['todo']); s.assertIn('cannot be read', ' '.join(n['notes']))            # the operator and the zombies go on
        d = s.click(); s.assertEqual(d['done'][-2:], ['hero', 'zombies']); s.assertTrue(M.status(s.g)['in'])

    def test_no_finished_packs_yet(s):
        s.file('mine.glb')
        with mock.patch.object(M, 'store', lambda: s.root + '/nowhere'):
            s.assertIn('not on this PC yet', N.waiting(s.g)[0]['why_not']); s.assertFalse(N.todo(s.g)[0])
            with s.assertRaisesRegex(K.Stop, 'not on this PC'):
                s.add()

    # ---------------------------------------------------------------- what a stranger found on 12-23
    def test_the_same_body_in_other_colours(s):
        """clone troopers: one FBX, other pictures. Both come in; a real copy under another name is said by name"""
        src = s.root + '/dl'
        for who, col in (('Captain Rex', 'blue'), ('Commander Cody', 'orange'), ('Fives', 'orange')):
            wr(src + '/%s/source/clone.fbx' % who, model(10)); wr(src + '/%s/textures/armour.png' % who, col)
        N.put_in([src + '/Captain Rex', src + '/Commander Cody'], quiet); r = s.add(); s.assertEqual(([m['name'] for m in r['made']], r['known'], r['refused'], os.listdir(s.box)), (['Captain Rex', 'Commander Cody'], {}, {}, []))
        N.put_in([src + '/Fives'], quiet); r = s.add(); s.assertEqual((r['made'], r['known']), ([], {'Fives': 'Fives: this one is there already: Commander Cody.'})); s.assertEqual(os.listdir(s.box), [])
        for who in 'ab':
            s.file('twin %s.glb' % who, 77, n='same')
        r = s.add(); s.assertEqual([m['name'] for m in r['made']], ['Twin A']); s.assertIn('Twin B: this one is there already: Twin A', r['known']['Twin B'])          # both in one click

    def test_the_pc_had_no_time(s):
        """Blender got nothing done in its minutes: no fault of the file. Tried again by itself, the others come in, and not for ever"""
        slow = 'Blender did not finish reading droid.fbx in 7 minutes. Either the file is very heavy or this PC is very busy: try again when it is quiet.'
        s.file('droid.glb', bad=slow); s.file('zara.glb'); r = s.add(); s.assertEqual([m['name'] for m in r['made']], ['Zara']); s.assertIn('The next click tries it again', r['refused']['Droid']); s.assertTrue(N.todo(s.g)[0]); s.assertEqual(os.listdir(s.box), ['droid.glb'])
        good = fake_convert
        with mock.patch.object(FAKE_IN, 'convert', lambda path, h, out, log=print: (wr(s.root + '/ok.glb', model(5)), good(s.root + '/ok.glb', h, out))[1]):
            r = s.add(); s.assertEqual(([m['name'] for m in r['made']], r['refused']), (['Droid'], {})); s.assertEqual(N.read()['tries'], {})
        s.file('heavy.glb', 9, bad=slow); s.add(); s.add(); s.assertTrue(N.todo(s.g)[0]); r = s.add(); s.assertIn('tried 3 times. Add the file again', r['refused']['Heavy']); s.assertFalse(N.todo(s.g)[0]); s.assertIn('Heavy did not come in', N.todo(s.g)[1][0])
        wr(s.root + '/dl/heavy.glb', rd(s.box + '/heavy.glb')); time.sleep(.02); N.put_in([s.root + '/dl/heavy.glb'], quiet); s.assertEqual(os.listdir(s.box), ['heavy.glb']); s.assertTrue(N.todo(s.g)[0])          # the very same file, added again: tried again

    def test_half_a_folder_had_no_time(s):
        wr(s.box + '/duo/ahsoka.glb', model(11)); wr(s.box + '/duo/rex.glb', model(12, bad='this PC is very busy.')); r = s.add(); s.assertEqual([m['name'] for m in r['made']], ['Ahsoka']); s.assertEqual(list(r['refused']), ['Rex'])
        r = s.add(); s.assertEqual((r['known'], list(r['refused'])), ({}, ['Rex']))                      # not "Ahsoka is there already"

    def test_the_linker_itself_is_broken(s):
        """its first step holds no character: nobody is blamed, everybody stays made, and it goes on when it works again"""
        def dead(folder, infos):
            raise RuntimeError('p00_project failed (exit 3221225781): ')
        s.file('anna.glb'); s.link = dead
        for _k in range(5):
            with s.assertRaisesRegex(K.Stop, r'does not work on this PC now: p00_project failed \(exit 3221225781\)\. Nothing was changed, the made characters stay'):
                s.add()
        s.assertEqual(N.read()['refused'], {}); s.assertTrue(N.todo(s.g)[0]); s.link = lambda f, i: None; s.assertEqual([m['name'] for m in s.add()['made']], ['Anna'])

    def test_a_fault_of_nobody_and_nothing_was_built(s):
        """a later step fails and no pack was built in this click: his file or the linker? Not decided at once"""
        def no(folder, infos):
            raise RuntimeError('p04_build failed (exit 3): bad block')
        s.file('anna.glb'); s.file('bert.glb'); s.link = no
        with s.assertRaisesRegex(K.Stop, 'bad block. Nothing was changed, and Anna and Bert stay made'):
            s.add()
        s.assertEqual((N.read()['refused'], len(N.read()['heroes'])), ({}, 2)); s.link = lambda f, i: None; s.assertEqual([m['name'] for m in s.add()['made']], ['Anna', 'Bert'])
        s.file('cara.glb'); s.link = no
        for _k in range(2):
            s.assertRaises(K.Stop, s.add)
        r = s.add(); s.assertIn('That was tried 3 times. Add his file again', r['refused']['Cara']); s.assertFalse(N.todo(s.g)[0]); s.good()

    def test_two_files_of_one_character(s):
        """seen with real files: the exported .gltf is grey, the .blend beside it is good. The folder's name counts"""
        wr(s.box + '/darth-maul/source/export/maul.gltf', model(5, bad='it would be grey.')); wr(s.box + '/darth-maul/source/darthmaul.blend', model(6)); wr(s.box + '/Ezio Auditore/ezio.fbx', model(7)); wr(s.box + '/Ezio Auditore/ezio@walk.fbx', model(8)); wr(s.box + '/Ezio Auditore/sword.fbx', model(9))
        r = s.add(); s.assertEqual(([m['name'] for m in r['made']], r['refused'], os.listdir(s.box)), (['Darth Maul', 'Ezio Auditore'], {}, [])); s.assertEqual([e['verts'] for e in N.read()['heroes']], [6, 7])
        s.assertIn('Darth Maul was made of darthmaul.blend and not of maul.gltf', r['notes'][0]); s.assertIn('Left out as movements or weapons: sword.fbx', r['notes'][1])
        wr(s.box + '/obi-wan/obiwan.gltf', model(5, bad='it would be grey.')); wr(s.box + '/obi-wan/Obi-wan.blend', model(6, bad='it is grey too.')); r = s.add(); s.assertEqual(r['refused'], {'Obi Wan': 'OBI WAN can not be made: it would be grey.'})

    def test_a_better_file_keeps_the_name(s):
        src = s.root + '/dl'; wr(src + '/darth_talon.glb', model(10, faults=['Darth Talon is torn while standing.'])); N.put_in([src + '/darth_talon.glb'], quiet); s.assertEqual(list(s.add()['refused']), ['Darth Talon'])
        wr(src + '/darth_talon (1).glb', model(11)); s.assertEqual([os.path.basename(p) for p in N.put_in([src + '/darth_talon (1).glb'], quiet)], ['darth_talon.glb']); s.assertEqual(len(os.listdir(N.room() + '/taken_out')), 1)
        r = s.add(); s.assertEqual(([m['name'] for m in r['made']], r['refused']), (['Darth Talon'], {})); s.assertEqual((os.listdir(s.box), N.todo(s.g)), ([], (False, [])))
        wr(src + '/bo/bo.glb', model(1, bad='no.')); N.put_in([src + '/bo'], quiet); s.add(); N.put_in([src + '/bo'], quiet); s.assertEqual(os.listdir(s.box), ['bo']); s.assertTrue(N.todo(s.g)[0])                  # the same folder again: tried again
        wr(src + '/Кратос.glb', model(3)); wr(src + '/Йода.glb', model(4)); N.put_in([src + '/Кратос.glb'], quiet); s.add(); N.put_in([src + '/Йода.glb'], quiet); s.assertIn('Кратос.glb', os.listdir(s.box))
        with s.assertRaisesRegex(K.Stop, 'in the inbox already'):
            N.put_in([s.box], quiet)

    def test_a_name_the_game_cannot_show(s):
        s.file('Кратос.glb'); s.file('1138.glb'); r = s.add(); s.assertEqual(sorted(r['refused']), ['1138', 'Кратос']); s.assertIn('"Кратос" has no letters from A to Z', r['refused']['Кратос']); s.assertIn('Кратос did not come in: ', ' '.join(N.todo(s.g)[1]))

    def test_a_pack_damaged_at_the_same_size(s):
        """a power cut leaves zeros: the operator and the zombies go in without it, the next click builds it again, he keeps his number"""
        s.file('mine.glb'); s.add(); f = s.store + '/bw_own_chars_13/mod.ff'; good = rd(f); wr(f, bytes(len(good))); d = s.click()
        s.assertEqual(d['done'], ['ready', 'hero', 'zombies']); s.assertIn('Pack 13 with new characters was damaged on the drive', d['notes'][0]); s.assertTrue(M.status(s.g)['in']); s.assertNotIn('bw_own_chars_13', M.packs(s.g))
        s.assertEqual(O.look(s.g)['todo'], ['new']); d = s.click(); s.assertEqual(d['done'], ['new', 'ready']); s.assertEqual(d['notes'], []); s.assertEqual(M.rows_of(s.mods + '/bw_own_chars_13'), [(745, 'bw_ch_mine', 'MINE')]); s.good()
        s.file('two.glb'); wr(f, bytes(len(rd(f)))); s.assertEqual(sorted(m['name'] for m in s.add()['made']), ['Mine', 'Two']); s.good()          # a click that adds somebody finds it itself
        s.setup_(); s.file('x.glb'); s.add(); wr(f, bytes(len(rd(f)))); k = len(s.zones); s.assertTrue(N.heal(s.g, quiet, [])); s.assertFalse(N.heal(s.g, quiet, [])); s.assertEqual(len(s.zones), k)

    def test_only_a_new_pack_was_missing_and_it_is_damaged(s):
        s.click(); s.file('mine.glb'); s.add(); f = s.store + '/bw_own_chars_13/mod.ff'; wr(f, bytes(len(rd(f)))); before = s.game(); d = s.click(); s.assertIn('was damaged on the drive', d['notes'][0]); s.assertEqual(s.game(), before); s.assertIn('new', O.look(s.g)['todo'])

    def test_a_hero_of_the_page_gets_a_body(s):
        """REAPER stands on the page without a model: a file with his name is his, not a second Reaper"""
        n = len(s.heroes()); i = next(h['idx'] for h in s.heroes() if h['row'].get('name') == 'REAPER'); old = json.loads(json.dumps(s.heroes()[i])); s.file('reaper.glb'); r = s.add()
        s.assertEqual(([(m['name'], m['idx'], m['model']) for m in r['made']], r['refused']), ([('Reaper', i, 'bw_ch_reaper')], {})); s.assertIn('Reaper stood on the page already, without a body', r['notes'][0]); s.assertEqual(len(s.heroes()), n); h = s.heroes()[i]; s.assertEqual(h['own_model'], 'bw_ch_reaper')
        s.assertEqual({k: v for k, v in h['row'].items() if k != 'img'}, {k: v for k, v in old['row'].items() if k != 'img'}); s.good(); s.setup_(); s.assertEqual(M.set_up(s.g), []); s.assertEqual(M.plan(s.g, i)['on']['bw_own_chars_13'], True)
        s.file('reaper.glb', 5001); s.assertIn('There is a character called Reaper already', s.add()['refused']['Reaper'])                                        # now he has one

    def test_lost_and_refused_and_back(s):
        """his pack is gone and the linker does not take him: his place on the page waits for a better file, and the old build in the game makes way for the new one"""
        s.file('mine.glb'); s.add(); s.setup_(); os.replace(s.store + '/bw_own_chars_13', s.root + '/away')

        def no(folder, infos):
            raise RuntimeError('p02_model_001 failed (exit 3): bad surface')
        s.link = no; r = s.add(); s.assertEqual(list(r['refused']), ['Mine']); s.assertIn('Add a model file with his name', N.waiting(s.g, False)[0]['why_not']); s.link = lambda f, i: None
        s.file('mine.glb', 5002); r = s.add(); s.assertEqual([(m['name'], m['idx'], m['pack']) for m in r['made']], [('Mine', 745, 'bw_own_chars_13')]); s.assertEqual(len(s.heroes()), 746); s.good(); s.setup_(); s.assertEqual(M.set_up(s.g), [])
        s.assertEqual([p for p, x in M.packs(s.g).items() if 745 in [y[0] for y in x['rows']]], ['bw_own_chars_13'])

    def test_a_lost_pack_that_is_not_the_last(s):
        """the hero of a lost pack 13 never goes into 14 while the old 13 with him is still in the game"""
        s.file('one.glb', 400_000); s.add(); s.file('two.glb', 10); s.file('big.glb', 300_000); s.add(); s.setup_(); s.assertEqual(max(s.table()), 'bw_own_chars_14'); os.replace(s.store + '/bw_own_chars_13', s.root + '/away'); s.file('new.glb', 11); s.add(); s.setup_()
        seen = [y[0] for p, x in M.packs(s.g).items() for y in x['rows']]; s.assertEqual(len(seen), len(set(seen))); s.assertIn('ONE', [r[2] for r in M.rows_of(s.store + '/bw_own_chars_13')]); s.assertEqual(M.set_up(s.g), []); s.good()

    def test_one_of_before_cannot_be_packed_any_more(s):
        s.file('one.glb'); s.add(); s.file('two.glb'); real, store = s.socket, tree(s.store + '/bw_own_chars_13')

        def sock(src, dst, skel):
            if 'one' in os.path.basename(str(src)):
                raise ValueError('source hierarchy mismatch')
            return real(src, dst, skel)
        with mock.patch.object(R, 'append_socket', sock):
            s.assertEqual([(m['name'], m['pack']) for m in s.add()['made']], [('Two', 'bw_own_chars_14')]); s.assertEqual(tree(s.store + '/bw_own_chars_13'), store); s.good()
            s.file('three.glb'); s.assertEqual([(m['name'], m['pack']) for m in s.add()['made']], [('Three', 'bw_own_chars_14')]); s.good()

    def test_a_look_before_he_goes_in(s):
        """a warning about his picture: made, seen, and only in when a man said so. The others do not wait for him"""
        look = '24% of AHSOKA has no picture in the file, only a plain colour that may be wrong: look at him before you add him.'
        s.file('ahsoka.glb', look=[look]); s.file('rex.glb', 6); d = s.click(); s.assertIn('Ahsoka is made and not in yet: 24% of AHSOKA', ' '.join(d['notes'])); s.assertEqual([h['row']['name'] for h in s.heroes()[745:]], ['REX']); s.assertEqual(os.listdir(s.box), [])
        w = N.waiting(s.g, False); s.assertEqual([(i['name'], i['kind']) for i in w], [('Ahsoka', 'made')]); s.assertIn('Looks right', w[0]['why_not']); s.assertFalse(N.todo(s.g)[0]); key = 'made:' + N.read()['heroes'][0]['key']; s.assertTrue(N.holds(key)); s.assertTrue(os.path.isfile(N.read()['heroes'][0]['picture'])); s.assertEqual(s.add()['made'], [])
        N.fine(key); s.assertFalse(N.holds(key)); s.assertTrue(N.todo(s.g)[0]); s.assertEqual([m['idx'] for m in s.add()['made']], [746]); s.good()
        s.file('barriss.glb', look=[look]); r = s.add(); s.assertEqual(list(r['hold']), ['Barriss']); s.assertEqual([m['name'] for m in s.add(N.waiting(s.g, False))['made']], ['Barriss'])       # chosen by hand is a yes too
        s.file('cad.glb', look=[look]); s.add(); key = next(e['key'] for e in N.read()['heroes'] if not e['pack']); N.forget(key); s.assertEqual(N.waiting(s.g, False), []); s.assertEqual(len(s.heroes()), 748)
        with s.assertRaisesRegex(K.Stop, 'in a pack already'):
            N.forget(N.read()['heroes'][0]['key'])

    def test_the_window_asks_for_that_look(s):
        """the code of the page New characters without its window: the pill, the two buttons, what they do, and no green 'Done.' after a click that failed"""
        import importlib.machinery
        if STAGED:
            sys.path.insert(0, HERE)
        import bw_new_wish as W
        f = next(f for f in (os.path.join(PATCHED, 'bw_character_studio.pyw'), os.path.join(TOOLS, 'bw_character_studio.pyw')) if os.path.isfile(f)); ld = importlib.machinery.SourceFileLoader('bw_character_studio_n', f)
        S_ = importlib.util.module_from_spec(importlib.util.spec_from_loader('bw_character_studio_n', ld)); ld.exec_module(S_)
        look = '24% of AHSOKA has no picture in the file, only a plain colour that may be wrong: look at him before you add him.'
        s.file('ahsoka.glb', look=[look]); s.file('torn.glb', faults=['Torn is torn.']); s.add(); said, shown_ = [], []
        a = types.SimpleNamespace(box=types.SimpleNamespace(set_sections=lambda secs, *_a: shown_.append(secs)), shell=types.SimpleNamespace(console=types.SimpleNamespace(say=lambda *x: said.append(x))), wait=lambda: False, now=None, face=lambda: None)

        def page():
            a.fresh = [dict(r, photo=None) for r in W.people(s.g)]; S_.App.draw_new(a); return {c['name']: dict(c, where=x['title']) for x in shown_[-1] for c in x['cards']}
        a.read_new = page; p = page(); s.assertEqual((p['Ahsoka']['where'], [b['text'] for b in p['Ahsoka']['buttons']]), ('Look at the picture first', ['Look', 'Looks right', 'Take it out'])); s.assertEqual((p['Torn']['pill'][0], [b['text'] for b in p['Torn']['buttons']]), ('Not possible', ['Take it out']))
        S_.App.new_click(a, p['Ahsoka']['key'], 'fine'); s.assertIn('comes in with the next click', said[-1][0]); s.assertNotIn('Looks right', [b['text'] for b in page()['Ahsoka']['buttons']]); s.assertEqual([m['name'] for m in s.add()['made']], ['Ahsoka'])
        s.file('cad.glb', look=[look]); s.add(); S_.App.new_click(a, page()['Cad']['key'], 'forget'); s.assertNotIn('Cad', page())
        a = mock.MagicMock(); a.track.state = {}; S_.App.ended(a, True, 'The new characters are not in. The rest is done. x'); s.assertEqual(a.shell.console.say.call_args[0][1], 'warn'); S_.App.ended(a, True, 'Done.'); s.assertEqual(a.shell.console.say.call_args[0][1], 'good')

    # ---------------------------------------------------------------- the one button
    def test_one_click_takes_the_new_one_too(s):
        before = s.game(); s.file('mine.glb'); s.assertEqual(O.look(s.g)['todo'], ['new', 'ready', 'hero', 'zombies'])
        d = s.click(); s.assertEqual((d['done'], d['notes']), (['new', 'ready', 'hero', 'zombies'], [])); s.assertEqual([k for k, st in s.steps if st == 'ok'].count('ready'), 1)
        s.assertIn('Mine', [p['name'] for p in M.people(s.g)]); s.assertEqual(O.look(s.g)['todo'], []); s.assertEqual(s.click()['done'], [])
        O.undo(s.g, quiet); same = lambda g: {k: v for k, v in g.items() if 'blackwing_sw_zombies' not in k and not k.endswith('picks.json')}; s.assertEqual(same(s.game()), same(before))
        s.assertEqual(s.click(745, 4)['done'], ['ready', 'hero', 'zombies']); s.assertEqual(M.picked(s.g), (745, 'bw_ch_mine')); s.assertEqual(len(s.zones), 1)

    def test_a_new_one_that_fails_stops_nobody_else(s):
        s.file('mine.glb'); s.disk = {'C': 3., 'E': 50.}; d = s.click(); s.assertEqual(d['done'], ['ready', 'hero', 'zombies']); s.assertIn('drive C: has 3.0 GB free', d['notes'][0]); s.assertTrue(M.status(s.g)['in'])
        s.assertEqual([st for k, st in s.steps if k == 'new'], ['run', 'bad']); s.assertIn('drive C:', N.failed()); s.assertNotIn('New characters', O.clicks(s.g)[0]['title'])          # it stays red and is no finished part
        s.disk = {'C': 50., 'E': 50.}; s.file('bad.glb', bad='it has no skeleton.'); d = s.click(); s.assertEqual(d['done'], ['new', 'ready']); s.assertIn('Bad did not come in', ' '.join(d['notes'])); s.assertEqual(N.failed(), '')

    def test_a_fault_nobody_thought_of_stops_nobody_else(s):
        s.file('mine.glb')
        with mock.patch.object(N, '_group', lambda *_a: {}['x']):
            d = s.click()
        s.assertEqual(d['done'], ['ready', 'hero', 'zombies']); s.assertIn('something went wrong (KeyError', d['notes'][0])

    def test_the_zombies_wear_the_new_one(s):
        s.file('mine.glb'); s.click(); data = {}; C.S._PACKS.clear()
        with mock.patch.object(C.S, 'kronos_dir', lambda: s.k), mock.patch.object(B, 'load', lambda: data), mock.patch.object(B, 'save', lambda d: data.update(json.loads(json.dumps(d)))):
            s.assertFalse(M.packs(s.g)['bw_own_chars_13']['on']); s.assertIn('bw_ch_mine', [c['model'] for c in C.cast()]); s.assertEqual(N.zombie_packs(s.g), [])
            ok, text = C.set_zombie('bw_ch_mine', True); s.assertTrue(ok, text); s.assertEqual(N.zombie_packs(s.g), ['bw_own_chars_13'])
            n = O.look(s.g); s.assertIn('hero', n['todo']); s.assertEqual(sorted(n['plan']['on']), ['bw_own_chars_01', 'bw_own_chars_05', 'bw_own_chars_13']); s.assertEqual(len(n['plan']['on']['bw_own_chars_13']), 4)
            s.click(); s.assertTrue(M.packs(s.g)['bw_own_chars_13']['on']); s.assertTrue(M.packs(s.g)['bw_own_chars_01']['on']); s.assertEqual(M.want_of(s.g, M.packs(s.g))[2], 'bw_own_chars_05'); s.assertNotIn('hero', O.look(s.g)['todo'])
            s.map_packs(12); n = O.look(s.g)                                                            # Ashes has room for one more pack beside the hero's: his and the first of the zombies' go first
            s.assertNotIn('zm_sat_firefly', n['plan']['on']['bw_own_chars_13']); s.assertIn('Pack 13 stays off on Ashes', ' '.join(n['notes'])); s.assertLessEqual(max(z for _p, z in n['plan']['maps'].values()), 14)


class Child(unittest.TestCase):
    """the real second program, with the stand-in converter beside it"""
    def setUp(s):
        os.makedirs(WORK + '/child', exist_ok=True); s.d = __import__('tempfile').mkdtemp(prefix='c_', dir=WORK + '/child')
        mine = '    import bw_model_in as I\n'; t = rd(N.__file__).decode('utf-8').replace('\r\n', '\n'); assert t.count(mine) == 2
        wr(s.d + '/bw_new_characters.py', t.replace(mine, '    sys.path.insert(0, HERE)\n' + mine))                    # installed, the real converter lies in tools and would win
        wr(s.d + '/bw_model_in.py', '''import sys, time, subprocess
sys.argv = ['x']
import types, test_fakes as F
find, faults, picture, face = F.fake_find, F.FAKE_IN.faults, F.FAKE_IN.picture, F.FAKE_IN.face
def convert(path, h, out, log=print):
    if 'slow' in path:
        subprocess.Popen([sys.executable, '-c', "import time,sys; open(sys.argv[1],'w').write('x'); time.sleep(6); open(sys.argv[1]+'2','w').write('x')", path + '.alive'])
        print('slow one begins', flush=True); time.sleep(400)
    if 'crash' in path:
        import os; print('something odd', flush=True); os._exit(7)
    return F.fake_convert(path, h, out, log)
''')
        src = rd(os.path.abspath(__file__)).decode('utf-8')
        wr(s.d + '/test_fakes.py', 'import json, os, types\nimport own_character as OC\nimport bw_new_characters as N\ndef rd(p):\n    with open(p, "rb") as f:\n        return f.read()\ndef wr(p, b):\n    os.makedirs(os.path.dirname(p), exist_ok=True)\n    with open(p, "wb") as f:\n        f.write(b.encode() if isinstance(b, str) else b)\n\n\n' + src[src.index('def picture_file'):src.index('class New(')])
        spec = importlib.util.spec_from_file_location('bw_new_installed', s.d + '/bw_new_characters.py'); s.N = importlib.util.module_from_spec(spec); spec.loader.exec_module(s.N)
        s.N.room = lambda: s.d + '/room'; s.open = ''; s.g = types.SimpleNamespace(running=lambda: s.open)
        q = mock.patch.dict(os.environ, PYTHONPATH=os.pathsep.join(PATHS)); q.start(); s.addCleanup(q.stop)

    def job(s, name):
        wr(s.d + '/' + name, model(55))
        return {'path': s.d + '/' + name, 'name': 'A', 'h': None, 'id': 'x', 'room': s.d + '/room', 'data': OC.DATA if os.path.isfile(OC.DATA + '/characters.json') else os.path.abspath(TOOLS + '/../data/characters'), 'idx': 745, 'known': {}, 'again': {}, 'seats': {}, 'names': [], 'slugs': []}

    def test_it_runs_and_says_what_it_does(s):
        said = []; r = s.N.child('take', s.job('mara jade.glb'), s.g, said.append, threading.Event()); s.assertNotIn('why', r['chars'][0]); s.assertEqual((r['chars'][0]['model'], r['end']), ('bw_ch_mara_jade', True)); s.assertIn('Making Mara Jade', said); s.assertTrue(os.path.isfile(r['chars'][0]['face']))

    def test_ended_at_once_with_everything_it_started(s):
        for how in ('game', 'stop'):
            j, stop = s.job('slow %s.glb' % how), threading.Event(); alive, at = j['path'] + '.alive', []

            def watch():
                for _ in range(3000):                                                      # a busy PC needs over a minute to load the converter
                    if os.path.exists(alive):
                        at.append(time.time())
                        return setattr(s, 'open', 'BO7') if how == 'game' else stop.set()
                    time.sleep(.1)
            threading.Thread(target=watch, daemon=True).start()
            with s.assertRaises(M.Opened if how == 'game' else O.Cancelled):
                s.N.child('take', j, s.g, quiet, stop)
            took = time.time() - at[0]; print('ended after %.1f s' % took); s.assertLess(took, 30); s.open = ''; time.sleep(7); s.assertFalse(os.path.exists(alive + '2'), 'the program it started still runs')

    def test_a_crash_is_a_sentence(s):
        with s.assertRaisesRegex(K.Stop, 'ended too early.*something odd.*Press the button again'):
            s.N.child('take', s.job('crash.glb'), s.g, quiet, threading.Event())

    def test_the_window_is_gone(s):
        boss = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(100)'])
        j = dict(s.job('slow.glb'), result=s.d + '/r.json', boss=boss.pid); wr(s.d + '/j.json', json.dumps(j)); p = subprocess.Popen([sys.executable, '-u', '-B', s.d + '/bw_new_characters.py', '_take', s.d + '/j.json'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(3000):                                                      # a busy PC needs over a minute to load the converter
            if os.path.exists(j['path'] + '.alive'):
                break
            time.sleep(.1)
        s.assertIsNone(p.poll()); boss.kill(); boss.wait(); p.wait(20); time.sleep(7); s.assertFalse(os.path.exists(j['path'] + '.alive2'))


class Small(unittest.TestCase):
    def test_the_newest_converter_is_used(s):
        """enemy_build.py puts tools in front of the path: a staged run took the old own_character.py from there"""
        code = 'import sys; sys.path.insert(0, sys.argv[1]); import bw_new_characters as N; O = N.own(); print(O.__file__); print(O.C.__file__); print(sys.modules["hero_bodies"].__file__)'
        out = subprocess.run([sys.executable, '-B', '-X', 'utf8', '-c', code, os.path.dirname(os.path.abspath(N.__file__))], capture_output=True, text=True, encoding='utf-8'); s.assertEqual(out.returncode, 0, out.stderr[-500:])
        want = os.path.join(S, 'new') if STAGED else TOOLS; s.assertEqual({os.path.normcase(os.path.dirname(x)) for x in out.stdout.split('\n') if x}, {os.path.normcase(os.path.abspath(want))})

    def test_names(s):
        s.assertEqual([N.name_of(x) for x in ('darth_talon', 'mace-windu', 'Obi-Wan  Kenobi (2005)', 'Padmé.v2', '???')], ['DARTH TALON', 'MACE WINDU', 'OBI-WAN KENOBI (2005)', 'PADME V2', ''])
        s.assertEqual([N.name_of(x) for x in ('rex (2)', 'darth_talon (1)', 'Bo(12)')], ['REX', 'DARTH TALON', 'BO'])

    def test_who_is_in_a_folder(s):
        """the folders of this PC a stranger tested, and what must stay two people"""
        who = lambda folder, *names: [(n, [os.path.basename(f) for f in fs]) for n, fs in N.who_is_in('D:/x/' + folder, ['D:/x/%s/%s' % (folder, n) for n in names])[0]]
        s.assertEqual(who('ahsoka-tano-return-season-7', 'ashokanew1.blend', 'ahsoka.gltf'), [('AHSOKA TANO RETURN SEASON 7', ['ahsoka.gltf', 'ashokanew1.blend'])])
        s.assertEqual(who('anakin-skywalker', 'model lower2.blend', 'anakin.gltf'), [('ANAKIN SKYWALKER', ['anakin.gltf', 'model lower2.blend'])])
        s.assertEqual(who('darth-maul', 'maul.gltf', 'darthmaul.blend'), [('DARTH MAUL', ['maul.gltf', 'darthmaul.blend'])])
        s.assertEqual(who('obi-wan', 'Obi-wan.blend', 'obiwan.gltf'), [('OBI WAN', ['obiwan.gltf', 'Obi-wan.blend'])])
        s.assertEqual(who('Ezio Auditore', 'ezio.fbx', 'ezio@walk.fbx', 'ezio_run.fbx', 'sword.fbx', 'ezio sword.fbx'), [('EZIO AUDITORE', ['ezio.fbx', 'ezio@walk.fbx'])])
        s.assertEqual(sorted(os.path.basename(f) for f in N.who_is_in('D:/x/E', ['D:/x/E/' + n for n in ('ezio.fbx', 'sword.fbx', 'ezio_run.fbx', 'idle.fbx')])[1]), ['ezio_run.fbx', 'idle.fbx', 'sword.fbx'])
        for folder, a, b in (('pack', 'ahsoka.glb', 'rex.glb'), ('ahsoka and rex', 'ahsoka.glb', 'rex.glb'), ('Clones', 'clone1.fbx', 'clone2.fbx'), ('clone', 'clone1.fbx', 'clone2.fbx'), ('x1', 'sandtrooper.fbx', 'snowtrooper.fbx'), ('x1', 'trooper a.fbx', 'trooper b.fbx'),
                             ('Ezio Auditore', 'altair.fbx', 'ezio.fbx'), ('leia', 'leia.fbx', 'leia hoth.fbx'), ('x1', 'darth maul.fbx', 'maul.fbx'), ('x1', 'death trooper.glb', 'storm trooper.glb')):
            s.assertEqual([f for _n, f in who(folder, a, b)], [[a], [b]], folder)
        s.assertEqual(who('Kirito', 'sword.fbx'), [('KIRITO', ['sword.fbx'])]); s.assertEqual(who('ewok', 'ewok_lod1.glb', 'ewok_LOD0.glb'), [('EWOK', ['ewok_LOD0.glb', 'ewok_lod1.glb'])])

    def test_a_drive_that_is_not_there(s):
        gone = next(d + ':/' for d in 'QRSTUVWYZ' if not os.path.exists(d + ':/')); got = []

        def look():
            try:
                N._free(gone + 'new_characters')
            except K.Stop as e:
                got.append(str(e))
        th = threading.Thread(target=look, daemon=True); th.start(); th.join(10); s.assertFalse(th.is_alive(), 'it hangs'); s.assertIn('The drive %s is not there' % gone[:2], got[0])

    def test_the_gun_bone_is_the_one_of_the_other_packs(s):
        s.assertEqual((N.GUN_BONE['name'], len(OC.skeleton()), N.GUN_BONE['parent']), (R.TAG, 81, [b['name'] for b in OC.skeleton()].index('j_wrist_ri') if 'j_wrist_ri' in [b['name'] for b in OC.skeleton()] else 32))

    def test_who_is_to_blame(s):
        inf = [{'model': 'bw_ch_a', 'name': 'A'}, {'model': 'bw_ch_ab', 'name': 'AB'}]; s.assertEqual(N.to_blame('p02_model_002 failed', inf)['name'], 'AB'); s.assertEqual(N.to_blame('bad bw_ch_ab here', inf)['name'], 'AB'); s.assertEqual(N.to_blame('bad bw_ch_a', inf)['name'], 'A'); s.assertIsNone(N.to_blame('p04_build failed', inf))

    def test_the_inbox_is_never_in_the_game(s):
        s.assertNotIn('cod25', N.INBOX.lower()); g = types.SimpleNamespace(ready=lambda: None, root='C:/x', keep=WORK + '/k/m')
        with mock.patch.object(N, 'room', lambda: 'C:/x/cod25/n'), s.assertRaisesRegex(K.Stop, 'may not be in the game folder'):
            N.add(g)


if __name__ == '__main__':
    unittest.main()
