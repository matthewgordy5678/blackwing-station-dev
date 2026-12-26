"""bw_model_in.py on men made here out of tubes (every joint is known exactly): bone names of many programs, any pose, any direction, any size, files without
a skeleton, loose pieces, bad files and bad zips. The linker is a stand-in (acts.exe is never started). Blender is only used by the tests called Files.
   py -3.12 -B -X utf8 test_bw_model_in.py            BW_TEST_MODEL_IN = the folder for what the tests write"""
import tempfile
import io, json, os, re, shutil, struct, sys, unittest, zipfile, zlib
from unittest import mock
HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.environ.get('BW_TEST_MODEL_IN') or 'D:/zm_bo7_work/all_ops_scratch_1223/new_characters/tests_model_in'
os.makedirs(WORK, exist_ok=True); os.environ['BW_MODEL_IN'], os.environ['BW_OWN_CHARACTERS'] = WORK + '/work', WORK + '/own'
sys.path[:0] = [HERE] if os.path.isfile(os.path.join(HERE, 'bw_model_in.py')) else [HERE, os.path.dirname(HERE)]
import numpy as np
from PIL import Image
import bw_model_in as M
O, X, C, A3, SIDES = M.O, M.X, M.C, M.A3, M.SIDES
O.quiet()

# the joints of the man, cm, left side; three ways to hold the arms. x forward, y left, z up
BODY = {'pelvis': (0, 0, 96), 'spine1': (0, 0, 106), 'spine2': (0, 0, 118), 'spine3': (0, 0, 130), 'neck': (0, 0, 150), 'head': (1, 0, 160), 'hip': (0, 10, 93), 'knee': (1, 11, 51), 'ankle': (-3, 12, 10), 'ball': (10, 13, 3)}
ARMS = {'T': {'clavicle': (0, 4, 145), 'shoulder': (0, 18, 144), 'elbow': (0, 46, 144), 'wrist': (0, 72, 144)}, 'A': {'clavicle': (0, 4, 145), 'shoulder': (0, 18, 142), 'elbow': (0, 37, 122), 'wrist': (1, 55, 103)},
        'down': {'clavicle': (0, 4, 145), 'shoulder': (0, 19, 142), 'elbow': (-2, 27, 115), 'wrist': (4, 31, 90)}}
UP = {'spine1': 'pelvis', 'spine2': 'spine1', 'spine3': 'spine2', 'neck': 'spine3', 'head': 'neck', 'hip': 'pelvis', 'knee': 'hip', 'ankle': 'knee', 'ball': 'ankle', 'clavicle': 'spine3', 'shoulder': 'clavicle', 'elbow': 'shoulder', 'wrist': 'elbow'}
MID, LIMB = ('pelvis', 'spine1', 'spine2', 'spine3', 'neck', 'head'), ('clavicle', 'shoulder', 'elbow', 'wrist', 'hip', 'knee', 'ankle', 'ball')
FING = ('thumb', 'index', 'mid', 'ring', 'pinky')


def both(mid, limb, finger, side):
    """names of one program: the middle, the limbs with {} for the side, the fingers with {} {n} for side and number -> {(joint, side): name}"""
    d = {(k, ''): n for k, n in zip(MID, mid)}
    for s, w in zip(SIDES, side):
        d.update({(k, s): n.format(w) for k, n in zip(LIMB, limb)})
        for f, n in zip(FING, finger):
            d.update({(f + str(i), s): n.format(w, i=i, n=i - 1, p=('Proximal', 'Intermediate', 'Distal')[i - 1], e='' if i == 1 else i - 1) for i in (1, 2, 3)})
    return d


NAMES = {
    'Mixamo': both(['mixamorig:Hips', 'mixamorig:Spine', 'mixamorig:Spine1', 'mixamorig:Spine2', 'mixamorig:Neck', 'mixamorig:Head'],
                   ['mixamorig:%s' % x for x in ('{}Shoulder', '{}Arm', '{}ForeArm', '{}Hand', '{}UpLeg', '{}Leg', '{}Foot', '{}ToeBase')], ['mixamorig:{}Hand%s{i}' % x for x in ('Thumb', 'Index', 'Middle', 'Ring', 'Pinky')], ('Left', 'Right')),
    'Unreal': both(['pelvis', 'spine_01', 'spine_02', 'spine_03', 'neck_01', 'head'], ['clavicle_{}', 'upperarm_{}', 'lowerarm_{}', 'hand_{}', 'thigh_{}', 'calf_{}', 'foot_{}', 'ball_{}'],
                   ['%s_0{i}_{}' % x for x in ('thumb', 'index', 'middle', 'ring', 'pinky')], 'lr'),
    'Call of Duty': both(['j_mainroot', 'j_spinelower', 'j_spineupper', 'j_spine4', 'j_neck', 'j_head'], ['j_%s_{}' % x for x in LIMB], ['j_%s_{}_{i}' % x for x in FING], ('le', 'ri')),
    'Blender Rigify': both(['DEF-spine', 'DEF-spine.001', 'DEF-spine.002', 'DEF-spine.003', 'DEF-spine.004', 'DEF-spine.006'], ['DEF-%s.{}' % x for x in ('shoulder', 'upper_arm', 'forearm', 'hand', 'thigh', 'shin', 'foot', 'toe')],
                           ['DEF-%s.0{i}.{}' % x for x in ('thumb', 'f_index', 'f_middle', 'f_ring', 'f_pinky')], 'LR'),
    'Unity': both(['Hips', 'Spine', 'Chest', 'UpperChest', 'Neck', 'Head'], ['{}Shoulder', '{}UpperArm', '{}LowerArm', '{}Hand', '{}UpperLeg', '{}LowerLeg', '{}Foot', '{}Toes'], ['{}%s{p}' % x for x in ('Thumb', 'Index', 'Middle', 'Ring', 'Little')], ('Left', 'Right')),
    'Biped': both(['Bip01 Pelvis', 'Bip01 Spine', 'Bip01 Spine1', 'Bip01 Spine2', 'Bip01 Neck', 'Bip01 Head'], ['Bip01 {} %s' % x for x in ('Clavicle', 'UpperArm', 'Forearm', 'Hand', 'Thigh', 'Calf', 'Foot', 'Toe0')], ['Bip01 {} Finger%d{e}' % x for x in range(5)], 'LR'),
    'Valve': both(['ValveBiped.Bip01_Pelvis', 'ValveBiped.Bip01_Spine', 'ValveBiped.Bip01_Spine1', 'ValveBiped.Bip01_Spine2', 'ValveBiped.Bip01_Neck1', 'ValveBiped.Bip01_Head1'],
                  ['ValveBiped.Bip01_{}_%s' % x for x in ('Clavicle', 'UpperArm', 'Forearm', 'Hand', 'Thigh', 'Calf', 'Foot', 'Toe0')], ['ValveBiped.Bip01_{}_Finger%d{e}' % x for x in range(5)], 'LR'),
    'The Old Republic': both(['Root', 'Spine', 'Spine1', 'Spine2', 'Neck', 'Head'], ['{}Shoulder', '{}Arm', '{}ForeArm', '{}Hand', '{}UpLeg', '{}Leg', '{}Foot', '{}ToeBase'], [], ('Left', 'Right')),
    'Daz': both(['hip', 'abdomenLower', 'abdomenUpper', 'chestLower', 'neckLower', 'head'], ['{}Collar', '{}ShldrBend', '{}ForearmBend', '{}Hand', '{}ThighBend', '{}Shin', '{}Foot', '{}Toe'], ['{}%s{i}' % x for x in ('Thumb', 'Index', 'Mid', 'Ring', 'Pinky')], 'lr'),
    'Character Creator': both(['CC_Base_Hip', 'CC_Base_Waist', 'CC_Base_Spine01', 'CC_Base_Spine02', 'CC_Base_NeckTwist01', 'CC_Base_Head'], ['CC_Base_{}_%s' % x for x in ('Clavicle', 'Upperarm', 'Forearm', 'Hand', 'Thigh', 'Calf', 'Foot', 'ToeBase')],
                              ['CC_Base_{}_%s{i}' % x for x in ('Thumb', 'Index', 'Mid', 'Ring', 'Pinky')], 'LR'),
    'VRM': both(['J_Bip_C_Hips', 'J_Bip_C_Spine', 'J_Bip_C_Chest', 'J_Bip_C_UpperChest', 'J_Bip_C_Neck', 'J_Bip_C_Head'], ['J_Bip_{}_%s' % x for x in ('Shoulder', 'UpperArm', 'LowerArm', 'Hand', 'UpperLeg', 'LowerLeg', 'Foot', 'ToeBase')],
                ['J_Bip_{}_%s{i}' % x for x in ('Thumb', 'Index', 'Middle', 'Ring', 'Little')], 'LR'),
    'MikuMikuDance': both(['下半身', '上半身', '上半身2', '上半身3', '首', '頭'], ['{}肩', '{}腕', '{}ひじ', '{}手首', '{}足', '{}ひざ', '{}足首', '{}つま先'], [], '左右')}
JOINT = {'hip': 'j_hip_', 'knee': 'j_knee_', 'ankle': 'j_ankle_', 'ball': 'j_ball_', 'clavicle': 'j_clavicle_', 'shoulder': 'j_shoulder_', 'elbow': 'j_elbow_', 'wrist': 'j_wrist_'}


def joints(arms='A', fingers=True):
    """{(joint, side): place}"""
    P = {(k, ''): A3(BODY[k], float) for k in MID}
    for s, m in zip(SIDES, (1, -1)):
        P.update({(k, s): A3({**BODY, **ARMS[arms]}[k], float) * (1, m, 1) for k in LIMB})
        if fingers:                                                            # palms look down (T) or to the body: the thumb is in front
            W, a = P['wrist', s], M.unit(P['wrist', s] - P['elbow', s])
            for n, f in enumerate(FING):
                side = A3([1., 0, 0]) * ((3.2, 3, 1, -1, -3)[n]); base = W + a * (3.5 if n == 0 else 8.5) + side; way = M.unit(a + (1, 0, 0)) if n == 0 else a
                P.update({(f + str(i), s): base + way * 2.6 * (i - 1) for i in (1, 2, 3)})
    return P


def tube(a, b, ra, rb, n=14, rings=9):
    """a closed tube with round ends -> corners, faces, uv"""
    a, b = A3(a, float), A3(b, float); d = M.unit(b - a); p = M.unit(np.cross(d, (0, 0, 1.) if abs(d[2]) < .9 else (1., 0, 0))); q = np.cross(d, p); w = np.arange(n) / n * 2 * np.pi; V, uv = [], []
    for k in range(rings + 4):
        t = np.clip((k - 2) / (rings - 1), 0, 1); r = (ra + (rb - ra) * t) * (.55 if k in (0, rings + 3) else .9 if k in (1, rings + 2) else 1); end = (-.8 * ra if k == 0 else -.4 * ra if k == 1 else .8 * rb if k == rings + 3 else .4 * rb if k == rings + 2 else 0)
        V.append(a + (b - a) * t + d * end + r * (np.cos(w)[:, None] * p + np.sin(w)[:, None] * q)); uv.append(np.column_stack([np.arange(n) / n, np.full(n, (k + .5) / (rings + 4))]))
    F = [f for k in range(rings + 3) for i in range(n) for j in ((i + 1) % n,) for f in ((k * n + i, k * n + j, k * n + n + i), (k * n + j, k * n + n + j, k * n + n + i))]; F += [(0, i + 1, i) for i in range(1, n - 1)]; z = (rings + 3) * n; F += [(z, z + i, z + i + 1) for i in range(1, n - 1)]
    return np.concatenate(V), np.array(F), np.concatenate(uv)


def man(names='Unreal', arms='A', fingers=True, skin=True, extra=()):
    """-> (bones [name, parent, place], corners, faces, uv, weights corners x bones). names = a table, or 'blind' for names that say nothing"""
    P = joints(arms, fingers); order = [k for k in P if k[0] in MID] + [k for k in P if k[0] in LIMB] + [k for k in P if k[0][:-1] in FING]; T = NAMES['Unreal' if names == 'blind' else names]
    if ('thumb1', 'le') not in T:
        order = [k for k in order if k[0][:-1] not in FING]
    at = {k: i for i, k in enumerate(order)}
    def up(k):
        j, s = k
        if j[:-1] in FING:
            return (j[:-1] + str(int(j[-1]) - 1), s) if j[-1] > '1' else ('wrist', s)
        q = UP.get(j); return None if q is None else (q, s) if (q, s) in at else (q, '')
    bones = [['Bone.%03d' % i if names == 'blind' else T[k], at[up(k)] if up(k) else -1, P[k]] for k, i in at.items()]; parts = []
    def limb(ks, r):                                                           # one tube along the joints, the shares change softly at each joint
        for i in range(len(ks) - 1):
            v, f, u = tube(P[ks[i]], P[ks[i + 1]], r[i], r[i + 1]); w = np.zeros((len(v), len(order))); d = P[ks[i + 1]] - P[ks[i]]; t = (v - P[ks[i]]) @ d / (d @ d); own, nxt = at.get(ks[i], at.get(('wrist', ks[i][1]), 0)), at.get(ks[i + 1], at.get(('wrist', ks[i][1]), 0))
            k = np.clip((t - .85) / .3, 0, 1); j = np.clip((.15 - t) / .3, 0, 1) if i else 0 * t; prv = at.get(ks[i - 1], own) if i else own
            np.add.at(w, (np.arange(len(v)), nxt), k); np.add.at(w, (np.arange(len(v)), prv), j); np.add.at(w, (np.arange(len(v)), own), 1 - k - j); parts.append((v, f, u, w))
    limb([('pelvis', ''), ('spine1', ''), ('spine2', ''), ('spine3', ''), ('neck', '')], (13, 13, 14, 15, 7)); limb([('neck', ''), ('head', '')], (6, 7))
    v, f, u = tube((1, 0, 162), (1, 0, 174), 9, 8); w = np.zeros((len(v), len(order))); w[:, at['head', '']] = 1; parts.append((v, f, u, w))
    for s, m in zip(SIDES, (1, -1)):
        limb([('hip', s), ('knee', s), ('ankle', s)], (8, 6, 4.5)); limb([('clavicle', s), ('shoulder', s), ('elbow', s), ('wrist', s)], (6, 5.5, 4.4, 3.2)); limb([('ankle', s), ('ball', s)], (4, 2.6))
        W, a = P['wrist', s], M.unit(P['wrist', s] - P['elbow', s]); v, f, u = tube(W, W + a * 8, 3.2, 3.4); w = np.zeros((len(v), len(order))); w[:, at['wrist', s]] = 1; parts.append((v, f, u, w))
        if fingers:
            for q in FING:
                limb([(q + str(i), s) for i in (1, 2, 3)], (1.1, 1, .8))
    for a, b, ra, rb, bone in extra:                                           # loose pieces: on a bone, or without any
        v, f, u = tube(a, b, ra, rb); w = np.zeros((len(v), len(order)))
        if bone:
            w[:, at[bone]] = 1
        parts.append((v, f, u, w))
    n, F = 0, []
    for v, f, u, w in parts:
        F.append(f + n); n += len(v)
    return bones, np.concatenate([p[0] for p in parts]), np.concatenate(F), np.concatenate([p[2] for p in parts]), np.concatenate([p[3] for p in parts])


def normals(V, F):
    n = np.zeros_like(V); c = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]])
    for k in range(3):
        np.add.at(n, F[:, k], c)
    return n / (np.linalg.norm(n, axis=1)[:, None] + 1e-12)


def picture(path, colour=(180, 90, 40, 255)):
    os.makedirs(os.path.dirname(path), exist_ok=True); a = np.zeros((64, 64, 4), 'u1'); a[:] = colour; a[::8] = (30, 30, 30, 255); Image.fromarray(a).save(path); return path


def cast(name, body, turn=np.eye(3), size=1., colour=True, skeleton=True, suit='suit'):
    """the man as a .cast file in a folder of its own, turned and in another size"""
    bones, V, F, uv, W = body; d = os.path.join(WORK, 'in', name); shutil.rmtree(d, ignore_errors=True); os.makedirs(d); V = V @ turn.T * size; at = [A3(b[2]) @ turn.T * size for b in bones]; o = np.argsort(-W, 1)[:, :4]; w = np.take_along_axis(W, o, 1); w = w / np.maximum(w.sum(1), 1e-9)[:, None]
    skel = [{'name': b[0], 'parent': b[1], 'lp': list((at[i] - (at[b[1]] if b[1] >= 0 else 0)) / X.CM), 'lr': [0, 0, 0, 1]} for i, b in enumerate(bones)] if skeleton else [{'name': 'tag_origin', 'parent': -1, 'lp': [0, 0, 0], 'lr': [0, 0, 0, 1]}]
    if not skeleton:
        o, w = o * 0, w * 0 + (1, 0, 0, 0)
    X.write_cast(os.path.join(d, name + '.cast'), name, [(V.astype('f4'), normals(V, F).astype('f4'), uv.astype('f4'), F, suit, o, w)], {}, skel)
    if colour:
        picture(os.path.join(d, suit + '_col.png'))
    return os.path.join(d, name + '.cast')


def more_bones(body, rows, take=None):
    """more bones: (name, parent (a name or None), place); take = {name of a new bone: which corners it takes}. A bone may name one that comes later. Parents come first in the file"""
    bones, V, F, uv, W = body; bones = [[a, b, A3(c, float)] for a, b, c in bones]; n = len(bones); names = [b[0] for b in bones] + [r[0] for r in rows]; W = np.column_stack([W, np.zeros((len(V), len(rows)))])
    for name, up, place, *kids in rows:
        bones.append([name, names.index(up) if up else -1, A3(place, float)])
        for k in kids:
            bones[names.index(k)][1] = names.index(name)
    for name, on in (take or {}).items():
        W[on] = 0; W[on, names.index(name)] = 1
    order, todo = [], [i for i, b in enumerate(bones) if b[1] < 0]
    while todo:
        order.append(todo.pop(0)); todo += [i for i, b in enumerate(bones) if b[1] == order[-1]]
    at = {o: i for i, o in enumerate(order)}
    return [[bones[o][0], at[bones[o][1]] if bones[o][1] >= 0 else -1, bones[o][2]] for o in order], V, F, uv, W[:, order]


def hero(name):
    return {'idx': 901, 'name': name.upper(), 'slug': O.slug(name), 'era': '', 'bo3_id': None}


def rot(ax, deg):
    return O.axis_turn(ax, deg)


SKEL = O.skeleton(); AT7 = {b['name']: i for i, b in enumerate(SKEL)}; WP = {b['name']: A3(b['wp']) for b in SKEL}


class Case(unittest.TestCase):
    def make(s, name, body, **k):
        info = M.convert(cast(name, body, **k), hero(name), WORK + '/out', log=lambda *_a: None); return info

    def skin(s, info):
        """-> corners in cm, the shares on BO7's 81 bones"""
        V, W = [], []
        for m in X.read(M.cast_of(info, WORK + '/out'))[1]:
            n = len(m['vp']); w = np.zeros((n, len(SKEL))); np.add.at(w, (np.arange(n)[:, None], m['wb'].reshape(n, -1).astype(int)), m['wv'].reshape(n, -1)); V.append(m['vp'] * 2.54); W.append(w)
        return np.concatenate(V), np.concatenate(W)

    def stands(s, info, msg='', cm=3.2):
        """every limb lies around BO7's own bone, the soles on the floor, the toes in front, left is left"""
        V, W = s.skin(info); main = W.argmax(1)
        for a, b in (('j_shoulder_', 'j_elbow_'), ('j_elbow_', 'j_wrist_'), ('j_hip_', 'j_knee_'), ('j_knee_', 'j_ankle_')):
            for d in SIDES:
                A, B = WP[a + d], WP[b + d]; v = V[main == AT7[a + d]]; s.assertGreater(len(v), 30, msg + ' ' + a + d); t = (v - A) @ (B - A) / ((B - A) @ (B - A)); v = v[(t > .2) & (t < .8)]
                e = v - A - ((v - A) @ (B - A) / ((B - A) @ (B - A)))[:, None] * (B - A); s.assertLess(np.linalg.norm(e.mean(0)), cm, '%s %s%s lies beside its bone' % (msg, a, d))
        s.assertLess(abs(np.percentile(V[:, 2], .3)), 1.5, msg + ' soles'); s.assertTrue(170 < V[:, 2].max() < 196, '%s is %.0f cm high' % (msg, V[:, 2].max()))
        for d, m in zip(SIDES, (1, -1)):
            f = V[W[:, [AT7['j_ankle_' + d], AT7['j_ball_' + d]]].sum(1) > .5]; s.assertGreater(f[:, 0].max() - WP['j_ankle_' + d][0], 8, msg + ' toes'); s.assertGreater(f[:, 1].mean() * m, 3, msg + ' feet'); s.assertGreater(V[main == AT7['j_elbow_' + d]][:, 1].mean() * m, 15, msg + ' arms')
        s.assertEqual(M.faults(info), [], msg)


class Names(unittest.TestCase):
    def test_every_program(s):
        for who, T in NAMES.items():
            fingers = ('thumb1', 'le') in T; bones, V, _F, _u, W = man(who, 'T', fingers); B = {'name': [b[0] for b in bones], 'parent': [b[1] for b in bones], 'head': A3([b[2] for b in bones])}; got = M.by_name(B, W.sum(0)); back = {v: k for k, v in T.items()}
            for k, j in JOINT.items():
                for d in SIDES:
                    s.assertEqual(back[B['name'][got[j + d]]], (k, d), '%s: %s%s' % (who, j, d))
            if who != 'Blender Rigify':                                        # Rigify has no word for neck and head: fit() takes the top of the spine
                s.assertEqual([k in got and back[B['name'][got[k]]][0] for k in ('neck', 'head')], ['neck', 'head'], who)
            for f in FING if fingers else ():
                s.assertEqual([back[B['name'][got['j_%s_%s_%d' % (f, d, i)]]] for d in SIDES for i in (1, 2, 3)], [(f + str(i), d) for d in SIDES for i in (1, 2, 3)], who)

    def test_words_that_are_no_limbs(s):
        for n in ('IK_hand_l', 'thigh_l_ctrl', 'LeftHand_end', 'Bip01 L Toe0Nub', 'index_metacarpal_l', 'weapon_r', 'cape_03', 'Armature', 'foot_target.L', 'MCH-hand.L'):
            s.assertEqual(M.word(n)[0], '', n)
        for n, k in (('leftforearm', 'elbow'), ('lefthand', 'wrist'), ('leftupleg', 'hip'), ('lefthandthumb1', 'thumb'), ('lthigh', 'hip'), ('leftarm', 'arm?')):
            s.assertEqual(M.word(n)[:2], (k, 'le'), n)
        s.assertTrue(M.word('upperarm_twist_01_l')[3] and M.word('LeftForeArmRoll')[3])

    def test_the_tree_alone(s):
        """names that say nothing: the same bones are found from the tree and the places, in every pose"""
        for arms in ARMS:
            for fingers in (True, False):
                bones, V, _F, _u, W = man('blind', arms, fingers); real = man('Unreal', arms, fingers)[0]; back = {v: k for k, v in NAMES['Unreal'].items()}; B = {'name': [b[0] for b in bones], 'parent': [b[1] for b in bones], 'head': A3([b[2] for b in bones])}; B['tail'] = B['head'].copy()
                got = M.by_tree(B, W.sum(0), V)
                for k in ('hip', 'knee', 'ankle', 'shoulder', 'elbow', 'wrist'):
                    s.assertEqual({back[real[got[JOINT[k] + d]][0]] for d in SIDES}, {(k, d) for d in SIDES}, '%s %s' % (arms, k))
                s.assertEqual(back[real[got['head']][0]][0], 'head')
                if fingers:
                    s.assertEqual({back[real[got['j_%s_%s_1' % (f, d)]][0]] for f in FING for d in SIDES}, {(f + '1', d) for f in FING for d in SIDES}, arms)


class LoosePictures(unittest.TestCase):
    def surface(s, name, **pic):
        return {name: {'name': name, 'pic': pic}}

    def near(s, *names):
        return {n.lower(): 'x/' + n + '.png' for n in names}

    def test_another_name_for_the_same_thing(s):
        S = s.surface('NewBody'); notes = M.by_word(S, s.near('Body_Material_baseColor', 'Body_Material_normal', 'Body_Material_roughness', 'HeadMaterial_baseColor'))
        s.assertEqual(S['NewBody']['pic'], {'a': 'x/Body_Material_baseColor.png', 'n': 'x/Body_Material_normal.png', 'g': 'x/Body_Material_roughness.png'}); s.assertEqual(len(notes), 1)

    def test_no_guess(s):
        for name, files in (('NewBody', ('Body_col', 'new_body_baseColor')), ('Default OBJ.001', ('Body_col',)), ('Material.005', ('Material_col',)), ('Body', ('Body_normal',))):
            S = s.surface(name); s.assertEqual(M.by_word(S, s.near(*files)), []); s.assertEqual(S[name]['pic'], {})

    def test_its_own_picture_stays(s):
        S = s.surface('Body', a='own.png'); M.by_word(S, s.near('Body_col')); s.assertEqual(S['Body']['pic'], {'a': 'own.png'})

    def test_numbered_sets_stay_apart(s):
        S = s.surface('NewBody1'); M.by_word(S, s.near('Body1_baseColor', 'Body2_normal'))
        s.assertEqual(S['NewBody1']['pic'], {'a': 'x/Body1_baseColor.png'})

    def test_a_named_picture_is_checked_for_standing_on_its_head(s):
        S = s.surface('NewBody'); M.by_word(S, s.near('Body_col')); s.assertTrue(S['NewBody']['guess'])

    def test_two_different_pictures_of_one_name_are_not_guessed(s):
        with tempfile.TemporaryDirectory() as d:
            for folder, what in (('source', b'one'), ('textures', b'two')):
                os.makedirs(os.path.join(d, folder))
                with open(os.path.join(d, folder, 'Body_col.png'), 'wb') as f:
                    f.write(what)
            S = s.surface('Body'); s.assertEqual(M.by_word(S, M.loose(os.path.join(d, 'source', 'm.glb'))), []); s.assertEqual(S['Body']['pic'], {})


class Bodies(Case):
    def test_every_program_stands_like_the_others(s):
        turns = [np.eye(3), rot((0, 0, 1), 90), rot((0, 0, 1), 200), rot((1, 0, 0), -90), rot((1, 0, 0), -90) @ rot((0, 0, 1), -90), rot((0, 0, 1), -90)]
        for n, who in enumerate(NAMES):
            arms, size = ('T', 'A', 'down')[n % 3], (1, .01, 1 / 2.54, 100, 3.3)[n % 5]; body = man(who, arms, ('thumb1', 'le') in NAMES[who]); info = s.make('man_%d' % n, body, turn=turns[n % 6], size=size)
            s.stands(info, '%s, arms %s' % (who, arms)); s.assertIn('names of its bones', info['model_in']['joints_from'], who)

    def test_joints_are_where_the_file_has_them(s):
        info = s.make('exact', man('Unreal', 'A'), turn=rot((0, 0, 1), 70)); J = info['model_in']['joints']; P = joints('A'); c = (P['hip', 'le'] + P['hip', 'ri']) / 2 * (1, 1, 0); k = J['j_knee_le'][2] / P['knee', 'le'][2]
        for j, n in JOINT.items():
            if j not in ('ball', 'clavicle'):
                for d in SIDES:
                    s.assertLess(np.linalg.norm(A3(J[n + d]) - (P[j, d] - c) * k), 2.5, n + d)

    def test_names_that_say_nothing(s):
        for arms in ARMS:
            info = s.make('blind_' + arms, man('blind', arms), turn=rot((0, 0, 1), 200)); s.stands(info, arms); s.assertIn('bone tree', info['model_in']['joints_from'])

    def test_no_skeleton_at_all(s):
        for arms in ('T', 'A'):
            info = s.make('bare_' + arms, man('Unreal', arms), turn=rot((0, 0, 1), 90), skeleton=False); s.stands(info, arms, 5.5); s.assertIn('shape', info['model_in']['joints_from'])
        with s.assertRaisesRegex(O.Missing, 'no skeleton was found'):          # the hands on the hips cannot be told from the body
            s.make('bare_down', man('Unreal', 'down', extra=[((0, 24, 95), (0, 24, 120), 7, 7, None), ((0, -24, 95), (0, -24, 120), 7, 7, None)]), skeleton=False)

    def test_left_and_right_changed_over(s):
        T = dict(NAMES['Unreal']); T.update({(k, d): NAMES['Unreal'][k, 'ri' if d == 'le' else 'le'] for k, d in T if d})
        with mock.patch.dict(NAMES, {'mirror': T}):
            info = s.make('mirror', man('mirror', 'A'))
        s.stands(info); s.assertTrue(any('changed over' in x for x in info['notes']))

    def test_fingers(s):
        P = joints('A', True); V, W = s.skin(s.make('fingers', man('Unreal', 'A'))); hand = [AT7[n] for n in AT7 if re.match('j_(thumb|index|mid|ring|pinky)_le', n)]; s.assertGreater((W[:, hand].sum(1) > .5).sum(), 200)
        info = s.make('mitten', man('Unreal', 'A', fingers=False)); s.stands(info); V, W = s.skin(info)             # none in the file: all of the hand goes with the hand
        s.assertLess(W[:, hand].sum(), 1); s.assertGreater((W[:, AT7['j_wrist_le']] > .9).sum(), 50); s.assertEqual(info['model_in']['fingers'], [])

    def test_loose_pieces(s):
        """a helmet and a pouch without weights hang on one bone, what floats far away and the floor are left out"""
        info = s.make('loose', man('Unreal', 'A', extra=[((1, 0, 180), (1, 0, 186), 9, 5, None), ((13, -9, 92), (13, -9, 98), 3, 3, None), ((0, 80, 20), (0, 80, 30), 4, 4, None)])); s.stands(info); V, W = s.skin(info)
        h = V[:, 2] > 182; s.assertGreater(h.sum(), 40); s.assertGreater(W[h][:, [AT7['j_head']]].sum(1).min(), .99)
        p = (V[:, 0] > 11) & (V[:, 1] < -3) & (V[:, 1] > -16) & (V[:, 2] > 84) & (V[:, 2] < 103); s.assertGreater(p.sum(), 30); s.assertEqual(len(set(W[p].argmax(1))), 1); s.assertGreater(W[p].max(1).min(), .99); s.assertFalse((np.abs(V[:, 1]) > 70).any())

    def test_a_jet_pack_beside_the_arm(s):
        """no skeleton: the jets hang near the elbows, but on the pack. They stay on it when an arm goes up"""
        jets = [((-22, -34, 118), (-22, 34, 118), 5, 5, None)]; info = s.make('jet', man('Unreal', 'A', extra=jets), skeleton=False); V, W = s.skin(info); arm = [AT7[n + d] for n in ('j_shoulder_', 'j_elbow_', 'j_wrist_') for d in SIDES]
        jet = (V[:, 0] < -19) & (np.abs(V[:, 1]) > 25); s.assertGreater(jet.sum(), 20); s.assertLess(W[jet][:, arm].sum(1).max(), .05)

    def test_a_child_is_told(s):
        """a big head: he gets the size of a man, because BO7 has one size of body, and the owner reads it"""
        bones, V, F, uv, W = man('Unreal', 'A'); h = W[:, [i for i, b in enumerate(bones) if b[0] == 'head']].sum(1); V = V + h[:, None] * (V - (1, 0, 160)) * 1.6; info = s.make('child', (bones, V, F, uv, W)); s.assertTrue(info['model_in']['small']); s.assertTrue(any('small' in x for x in info['notes']))

    def test_the_same_form_as_own_character(s):
        """the keys of character.json that the packs, the gun bone and the linker's list read. Stand-in for the linker: it only looks at what it is given"""
        info = s.make('form', man('Mixamo', 'T')); out = WORK + '/out'; s.assertEqual([b[0] for b in X.read(M.cast_of(info, out))[0]], [b['name'] for b in SKEL]); s.assertEqual(len(SKEL), 81); disk = json.load(open(out + '/made/form/character.json', encoding='utf-8')); s.assertEqual(disk['model'], 'bw_ch_form')
        import inspect; src = inspect.getsource(O.convert); keys = set(re.findall(r"'(\w+)':", src[src.index("info = {"):src.index('with open(os.path.join(d')])) | {'stretch_pose'}; s.assertGreater(len(keys), 18); s.assertEqual(keys - set(info), set())
        seen = {}
        def build(lk, prof, z, side, models, work, log):
            seen.update(rows=json.load(open(side, encoding='utf-8'))['materials'], models=models); raise RuntimeError('stand-in')
        with mock.patch.object(O, 'OUT', out), mock.patch.object(O.C, 'linker_exe', lambda *a: 'x'), mock.patch.object(O.C, 'linker_profile', lambda *a: {}), mock.patch.object(O.C, 'linker_build', build), s.assertRaisesRegex(RuntimeError, 'stand-in'):
            O.zone('bw_test_model_in', [disk], zones=WORK + '/zones', log=lambda *_a: None)
        s.assertTrue(os.path.isfile(seen['models'][0]['cast']))
        for r in seen['rows']:
            size = {Image.open(r[k]['path']).size for k in ('albedo', 'normal', 'roughness', 'occlusion')}; s.assertEqual(len(size), 1); s.assertLessEqual(max(max(q) for q in size), O.PIC)

    def test_pictures(s):
        info = s.make('look', man('Unreal', 'T')); p = Image.open(M.picture(info, WORK + '/out')); s.assertEqual(p.size, (1500, 460)); f = Image.open(M.face(info, WORK + '/out')); s.assertEqual(f.size, (256, 256)); a = np.asarray(f.convert('RGB')).astype(int)
        s.assertGreater((np.abs(a - 41).max(2) > 12).mean(), .2); s.assertTrue((a[:6] == 41).all())       # air over the head, no gap in the ground


class Found(Case):
    """what a second tester found on real files, made again on the man out of tubes"""
    def waist(s, names, floor=True):
        b = man(names, 'A'); V, W = b[1], b[4]; T = [x[0] for x in b[0]]; pel, sp = T[0], T[1]; on = (np.abs(V[:, 2] - 104) < 6) & (np.abs(V[:, 1]) < 16) & (W[:, [0, 1]].sum(1) > .5); s.assertGreater(on.sum(), 40)
        rows = [('Bone.901', 'Bone.900' if floor else None, (0, 0, 102), pel, sp)] + ([('Bone.900', None, (0, 0, 0))] if floor else []); return more_bones(b, rows, {'Bone.901': on})

    def test_a_floor_bone_does_not_hold_the_waist_on_a_foot(s):
        for who in ('Unreal', 'blind'):
            for floor in (True, False):
                info = s.make('waist_%s_%d' % (who, floor), s.waist(who, floor)); s.stands(info, '%s %s' % (who, floor)); V, W = s.skin(info); feet = [AT7[a + d] for a in ('j_ankle_', 'j_ball_') for d in SIDES]; mid = V[:, 2] > 60
                s.assertEqual(W[mid][:, feet].sum(), 0); s.assertEqual((info['stretch_rest'], info['model_in']['torn_by_pose'], info['model_in']['astray']), (0, 0, 0))

    def test_what_hangs_on_the_floor_bone_goes_by_its_own_place(s):
        """a pouch, and a boot, with bones of their own under the floor bone"""
        b = man('Unreal', 'A', extra=[((14, 5, 96), (14, 5, 100), 3, 3, None), ((-3, 12, 20), (-3, 12, 26), 7, 7, None)]); n = len(b[1]) // 2; k = len(tube((0, 0, 0), (0, 0, 1), 1, 1)[0]); at = np.arange(len(b[1])); del n
        info = s.make('floor_kids', more_bones(b, [('root', None, (0, 0, 0), 'pelvis'), ('Bone.950', 'root', (14, 5, 98)), ('Bone.951', 'root', (-3, 12, 14))], {'Bone.950': (at >= at[-1] + 1 - 2 * k) & (at < at[-1] + 1 - k), 'Bone.951': at >= at[-1] + 1 - k}))
        s.stands(info); V, W = s.skin(info); p = (V[:, 0] > 9) & (V[:, 2] > 88) & (V[:, 2] < 108) & (V[:, 1] > 0) & (V[:, 1] < 12); s.assertGreater(p.sum(), 20); s.assertGreater(W[p][:, [AT7[x] for x in ('j_mainroot', 'j_spinelower', 'j_hip_le')]].sum(1).min(), .95)

    def test_skin_on_a_far_foot_is_a_fault(s):
        """the check on the finished man sees a belly that hangs on an ankle, even when no edge is long enough to count as torn"""
        b = man('Unreal', 'A'); on = (np.abs(b[1][:, 2] - 104) < 6) & (np.abs(b[1][:, 1]) < 16); b[4][on] = 0; b[4][on, [x[0] for x in b[0]].index('foot_l')] = 1
        try:
            info = s.make('belly', b)
        except O.Missing:
            return
        s.assertGreater(info['model_in']['astray'], 30); s.assertTrue(any('far away' in x for x in M.faults(info)), M.faults(info))

    def test_a_heel_is_no_toe(s):
        """foot > heel > toes, as in Bounty Hunter: with and without a word that helps, with and without skin on the heel. The face stays in front"""
        for who in ('Unreal', 'blind'):
            for skin in (False, True):
                b = man(who, 'A'); names = [x[0] for x in b[0]]; T = [x[0] for x in man('Unreal', 'A')[0]]; V = b[1]; rows, take = [], {}; nose = V[:, 2] > 163; V[nose & (V[:, 0] > 6), 0] += 6
                for d, y, q in (('l', 12, '910'), ('r', -12, '911')):
                    rows.append(('Bone.' + q, names[T.index('foot_' + d)], (-12, y, 3), names[T.index('ball_' + d)]))
                    if skin:
                        take['Bone.' + q] = (V[:, 2] < 9) & (V[:, 0] < -5) & (V[:, 1] * y > 0)
                info = s.make('heel_%s_%d' % (who, skin), more_bones(b, rows, take), turn=rot((0, 0, 1), 130)); s.stands(info, '%s %s' % (who, skin)); v, _w = s.skin(info); h = v[v[:, 2] > 172]; s.assertGreater(h[:, 0].max() - WP['j_head'][0], 9, who); s.assertEqual(info['model_in']['look'], [])

    def test_feet_and_face_that_do_not_agree_are_told(s):
        """a head on back to front: nobody can know which end is right, so a man looks"""
        b = man('Unreal', 'A'); h = b[4][:, [x[0] for x in b[0]].index('head')] > .9; b[1][h, 0] = -b[1][h, 0] - 12; info = s.make('back', b); s.assertTrue(any('back to front' in x for x in info['model_in']['look'])); s.assertEqual(s.make('front', man('Unreal', 'A'))['model_in']['look'], [])

    def test_a_neck_of_several_bones_carries_the_head(s):
        """neck_01, neck_02 and no word for the head (The Force Unleashed). An end marker on top, or the skin one bone further up"""
        end = [('HeadEnd', 'neck_02', (0, 0, 182))]
        for tag, rows, take in (('plain', [], None), ('end', end, None), ('jiggle', [('headJiggle', 'neck_02', (1, 0, 160))], 'headJiggle'), ('between', [('neck_03', 'neck_01', (0, 0, 155), 'neck_02')], None)):
            b = man('Unreal', 'A'); T = [x[0] for x in b[0]]; i = T.index('head'); b = ([['neck_02' if x == 'head' else x, p, q] for x, p, q in b[0]],) + b[1:]; info = s.make('neck_' + tag, more_bones(b, rows, {take: b[4][:, i] > .5} if take else None)); s.stands(info, tag)
            _V, W = s.skin(info); s.assertGreater(W[:, AT7['j_head']].sum(), 150, tag); s.assertLess(abs(info['model_in']['joints']['j_head'][2] - 160 * 183 / 181), 6, tag)

    def test_a_brow_is_not_the_head(s):
        """names that say nothing and small bones in the face of a man with a high hat: the head is the bone the skin hangs on"""
        b = man('blind', 'A', extra=[((1, 0, 178), (1, 0, 186), 6, 4, ('head', ''))]); i = [x[0] for x in man('Unreal', 'A')[0]].index('head'); V = b[1]; brow = (b[4][:, i] > .9) & (V[:, 0] > 7) & (V[:, 2] > 166) & (V[:, 2] < 175); s.assertTrue(brow.any()); 
        for z in (158, 164, 168):                                  # wherever the brow lies
            info = s.make('brow', more_bones(b, [('Bone.940', b[0][i][0], (9, 0, z))], {'Bone.940': brow})); s.stands(info, str(z)); s.assertGreater(info['model_in']['skin']['head'], 150); s.assertLess(info['model_in']['joints']['j_head'][0], 5)

    def test_a_ring_on_the_foot_is_no_finger(s):
        """LeftInFootRing took the toes along to the hand"""
        s.assertEqual([M.word(n)[0] for n in ('LeftInFootRing', 'RightInFootRing', 'LeftHandRing1')], ['', '', 'ring']); T = {**NAMES['Unreal'], **{('ball', d): n for d, n in zip(SIDES, ('ring_9_l', 'ring_9_r'))}}
        with mock.patch.dict(NAMES, {'rings': T}):
            info = s.make('rings', man('rings', 'A')); s.stands(info); s.assertEqual(info['model_in']['astray'], 0)

    def test_a_name_without_latin_letters(s):
        """its folder name was empty, and own_character.convert empties <out>/made/<folder name> first: everybody was gone"""
        out = WORK + '/out_names'; shutil.rmtree(out, ignore_errors=True); f = cast('names', man('Unreal', 'A')); quiet = lambda *_a: None
        for n in ('Anna', '\u30f4\u30a7\u30a4\u30c0\u30fc', '!!!', 'Con'):
            i = M.convert(f, {'idx': 0, 'name': n, 'slug': O.slug(n), 'era': '', 'bo3_id': None}, out, log=quiet); s.assertTrue(os.path.isfile(M.cast_of(i, out))); s.assertRegex(i['slug'], '^[a-z0-9_]+$')
        s.assertEqual(len(os.listdir(out + '/made')), 4); s.assertIn('anna', os.listdir(out + '/made'))
        for bad in ('../x', 'a/b', '.', 'a b'):
            with s.assertRaisesRegex(O.Missing, 'name of its folder'):
                M.convert(f, {'name': 'X', 'slug': bad}, out, log=quiet)
        with mock.patch.object(sys, 'stdout', io.StringIO()):
            s.assertEqual(M.main([f, '--name', '\u9054\u65af', '--out', out]), 0)
        s.assertEqual(len(os.listdir(out + '/made')), 5)

    def test_no_number_and_no_era(s):
        info = M.convert(cast('none', man('Unreal', 'A')), {'idx': None, 'name': 'NONE', 'slug': 'none', 'era': None, 'bo3_id': None}, WORK + '/out', log=lambda *_a: None); s.assertTrue(os.path.isfile(M.picture(info, WORK + '/out'))); s.assertTrue(os.path.isfile(M.face(info, WORK + '/out')))

    def test_broken_numbers(s):
        """one point without a place: its triangles go, and the pictures are still counted"""
        b = man('Unreal', 'A'); b[1][100] = np.nan; b[1][101, 1] = 1e30; info = s.make('nan', b); s.stands(info); s.assertTrue(any('broken numbers' in x for x in info['notes'])); s.assertNotIn('NaN', open(WORK + '/out/made/nan/character.json', encoding='utf-8').read())
        with s.assertRaisesRegex(O.Missing, 'grey'):
            s.make('nan_grey', b, colour=False)
        b[1][::9] = np.inf
        with s.assertRaisesRegex(O.Missing, 'damaged'):
            s.make('nan_many', b)
        info['model_in']['bare'] = float('nan'); s.assertTrue(any('broken numbers' in x for x in M.faults(info)))

    def test_a_man_called_after_his_gun(s):
        for n in ('Stormtrooper_Rifleman', 'DarthMaul_with_Lightsaber'):
            info = s.make(n.lower(), man('Unreal', 'A'), skeleton=False, suit=n); s.stands(info, n, 5.5)
            info = s.make(n.lower() + '_b', man('Unreal', 'A'), suit=n); s.stands(info, n)
        from scipy import sparse                                               # beside him a real gun still goes, tied to nothing or to his hand
        def mesh(name, a, b, bone=None):
            v, f, u = tube(a, b, 4, 4); w = np.zeros((len(v), 2)); w[:, bone or 0] = bone is not None; return {'m': name, 'mesh': name, 'vp': v, 'vn': v * 0, 'u0': u, 'f': f, 'w': sparse.csr_matrix(w), 'hang': None}
        B = {'name': ['pelvis', 'hand_r'], 'parent': [-1, 0], 'head': np.zeros((2, 3))}; me = lambda *names: [mesh(n, (0, 0, 0), (0, 0, 180)) for n in names]; left = lambda ms: [m['mesh'] for m in M.tidy(ms, B, {}, [], {'name': 'X'})]
        s.assertEqual(left(me('Rifleman') + [mesh('Rifle', (30, 0, 60), (30, 0, 130)), mesh('E11_blaster', (30, 0, 60), (30, 0, 130))]), ['Rifleman']); s.assertEqual(left(me('Body') + [mesh('Rifle', (30, 0, 60), (30, 0, 160))]), ['Body']); s.assertEqual(left([mesh('Body', (0, 0, 0), (0, 0, 180), 0), mesh('Rifle', (30, 0, 60), (30, 0, 180), 1)]), ['Body'])
        s.assertEqual(left([mesh('Rifleman_top', (0, 0, 90), (0, 0, 180)), mesh('Rifleman_legs', (0, 0, 0), (0, 0, 90))]), ['Rifleman_top', 'Rifleman_legs'])

    def test_a_man_in_one_colour_is_told(s):
        """black or a grey nobody starts with: it can be right, so a man looks. Many colours too, with other words"""
        read = M.read_raw
        def with_colours(cols):
            def f(*a, **k):
                ms, B, S, notes = read(*a, **k); m = ms[0]; n = len(m['f']); out = []
                for i, c in enumerate(cols):
                    q = M.take(dict(m), np.arange(n) * len(cols) // n == i); q['m'] = 'c%d' % i; S['c%d' % i] = {'name': 'c%d' % i, 'pic': {}, 'channel': {}, 'color': c, 'rough': None, 'alpha': 1., 'cut': False}; out.append(q)
                return out, B, S, notes
            return f
        for cols, words in (([(0, 0, 0, 1)], 'one plain colour'), ([(.4, .4, .4, 1)], 'one plain colour'), ([(.4, .1, 0, 1), (0, .2, .5, 1), (.1, .3, .1, 1)], 'only plain colours')):
            with mock.patch.object(M, 'read_raw', with_colours(cols)):
                info = s.make('colours', man('Unreal', 'A')); s.assertEqual(M.faults(info), []); s.assertEqual(len(info['model_in']['look']), 1); s.assertIn(words, info['model_in']['look'][0])

    def test_damaged_casts(s):
        """80 copies of one file, cut short or with bytes changed: made, or one sentence, never the words of the program"""
        p = cast('hurt', man('Unreal', 'A', fingers=False)); d = open(p, 'rb').read(); said = 0
        for k in range(80):
            r = np.random.default_rng(k); b = bytearray(d[:int(r.integers(20, len(d)))] if k % 4 == 0 else d)
            for _ in range(0 if k % 4 == 0 else int(r.integers(1, 60))):
                b[int(r.integers(0, len(b)))] = int(r.integers(0, 256))
            open(p, 'wb').write(b)
            try:
                with np.errstate(all='ignore'):
                    info = M.convert(p, hero('hurt'), WORK + '/out', log=lambda *_a: None)
                M.faults(info)
            except O.Missing as e:
                said += 1; s.assertRegex(str(e), r'^HURT can not be made: [^\n]+\.$'); s.assertNotRegex(str(e), 'axis|index|dimension|array|Traceback')
        s.assertGreater(said, 20)


class Refused(Case):
    def no(s, words, f, name='someone'):
        with s.assertRaisesRegex(O.Missing, words) as e:
            M.convert(f, hero(name), WORK + '/out', log=lambda *_a: None)
        s.assertEqual(len(re.findall(r'[.](\s|$)', str(e.exception).replace('model file', ''))) <= 2, True); s.assertNotIn('\n', str(e.exception))

    def test_an_animal(s):
        trunk = {'pelvis': (0, 0, 70), 'spine1': (15, 0, 71), 'spine2': (30, 0, 72), 'spine3': (48, 0, 73), 'neck': (62, 0, 78), 'head': (75, 0, 95), 'hip': (0, 9, 66), 'knee': (6, 9, 36), 'ankle': (-8, 9, 12), 'ball': (0, 9, 3)}
        with mock.patch.dict(BODY, trunk), mock.patch.dict(ARMS, dog={'clavicle': (50, 3, 70), 'shoulder': (54, 9, 62), 'elbow': (50, 9, 36), 'wrist': (54, 9, 10)}):
            for who in ('blind', 'Unreal'):
                s.no('no skeleton was found|not that of a human', cast('dog', man(who, 'dog', fingers=False)))

    def test_a_skeleton_with_the_wrong_lengths(s):
        body = man('Unreal', 'A'); P = {b[0]: b for b in body[0]}; P['calf_l'][2] = A3(P['thigh_l'][2]) + (0, 0, -3); P['calf_r'][2] = A3(P['thigh_r'][2]) + (0, 0, -3); body[4][:] = np.roll(body[4], 3000, 0); s.no('not that of a human|no skeleton was found', cast('wrong', body))

    def test_no_pictures(s):
        s.no('grey', cast('grey', man('Unreal', 'A'), colour=False))

    def test_files_that_are_none(s):
        d = WORK + '/in/none'; os.makedirs(d, exist_ok=True); s.no('not a model file', d + '/not_there.glb'); open(d + '/x.txt', 'w').write('x'); s.no('not a model file', d + '/x.txt'); open(d + '/x.cast', 'wb').write(b'cast' + os.urandom(900)); s.no('could not be read', d + '/x.cast')

    def test_shares_on_the_wrong_bones(s):
        """skin tied to bones on the other side of the body tears when he walks: found and refused"""
        bones, V, F, uv, W = man('Unreal', 'A'); W = W.copy(); r = np.random.default_rng(4); i = r.random(len(W)) < .04; W[i] = W[r.integers(0, len(W), i.sum())]; info = s.make('torn', (bones, V, F, uv, W)); bad = M.faults(info); s.assertTrue(bad); s.assertTrue(any('tears' in x or 'pulled apart' in x or 'torn' in x for x in bad), bad)

    def test_half_a_man(s):
        bones, V, F, uv, W = man('Unreal', 'A'); arm = [i for i, b in enumerate(bones) if b[0].endswith('_l') and re.match('upperarm|lowerarm|hand|thumb|index|middle|ring|pinky', b[0])]; F = F[~(W[F][:, :, arm].sum(2) > .3).any(1)]
        try:
            bad = M.faults(s.make('half', (bones, V, F, uv, W)))
        except O.Missing as e:
            bad = [str(e)]
        s.assertTrue(bad)


class Zips(unittest.TestCase):
    def zip(s, name, rows):
        d = WORK + '/zips'; os.makedirs(d, exist_ok=True); p = os.path.join(d, name)
        with zipfile.ZipFile(p, 'w', zipfile.ZIP_DEFLATED) as z:
            for n, data in rows:
                z.writestr(n, data)
        shutil.rmtree(WORK + '/work/unzip', ignore_errors=True); return p

    def test_the_best_file_first(s):
        inner = s.zip('inner.zip', [('model/Hero.fbx', b'x' * 5000), ('model/Hero_LOD2.fbx', b'x' * 9000), ('readme.txt', b'x')]); p = s.zip('outer.zip', [('source/inner.zip', open(inner, 'rb').read()), ('textures/a_D.png', b'x' * 300), ('run.py', b'x'), ('go.exe', b'x')])
        got = M.find(p); s.assertEqual([os.path.basename(x) for x in got], ['Hero.fbx', 'Hero_LOD2.fbx']); s.assertTrue(all(os.path.abspath(WORK + '/work/unzip') in x for x in got)); names = [f for _r, _d, fs in os.walk(WORK + '/work/unzip') for f in fs]; s.assertFalse([x for x in names if x.endswith(('.py', '.exe'))]); s.assertEqual(M.find(p), got)

    def test_out_of_its_folder(s):
        for n in ('../../evil.glb', '/evil.glb', 'C:/evil.glb', 'a/../../../evil.glb', '..\\evil.glb', 'a/ /b.glb'):
            with s.assertRaisesRegex(O.Missing, 'outside its folder'):
                M.find(s.zip('evil.zip', [(n, b'x' * 400)]))
        s.assertFalse([1 for r, _d, fs in os.walk(WORK) for f in fs if f == 'evil.glb'])

    def test_a_bomb(s):
        p = s.zip('bomb.zip', [('a.glb', b'\0' * 3_000_000)])
        with mock.patch.object(M, 'UNZIP_ALL', 1_000_000), s.assertRaisesRegex(O.Missing, 'too big'):
            M.find(p)
        d = bytearray(open(p, 'rb').read()); i = d.rfind(b'PK\x01\x02'); d[i + 24:i + 28] = struct.pack('<I', 500); open(p, 'wb').write(d); shutil.rmtree(WORK + '/work/unzip', ignore_errors=True)       # the zip lies about the size
        with s.assertRaises(O.Missing):
            M.find(p)

    def test_no_room_and_damaged(s):
        p = s.zip('room.zip', [('a.glb', b'x' * 400)])
        with mock.patch.object(M.shutil, 'disk_usage', lambda _p: type('U', (), {'free': 5})()), s.assertRaisesRegex(O.Missing, 'too little free space'):
            M.find(p)
        open(p, 'wb').write(b'PK nothing'); s.assertRaisesRegex(O.Missing, 'damaged', M.find, p)


    def test_one_wrong_byte(s):
        """the packed bytes themselves are damaged: 200 tries, and the command line"""
        raw = np.random.default_rng(1).integers(0, 40, 60000).astype('u1').tobytes(); p = s.zip('byte.zip', [('hero.fbx', raw)]); d = open(p, 'rb').read(); hit = None
        for k in range(200):
            r = np.random.default_rng(k); b = bytearray(d); b[int(r.integers(60, len(b) - 120))] ^= int(r.integers(1, 255)); open(p, 'wb').write(b)
            try:
                zipfile.ZipFile(p).read('hero.fbx')
            except zlib.error:
                hit = bytes(b)
            except Exception:
                pass
            with s.assertRaisesRegex(O.Missing, 'damaged'):
                M.find(p)
        s.assertTrue(hit); open(p, 'wb').write(hit); said = io.StringIO()
        with mock.patch.object(sys, 'stdout', said):
            s.assertEqual(M.main([p, '--name', 'Zip', '--out', WORK + '/out']), 2)
        s.assertEqual(len(said.getvalue().strip().split('\n')), 1); s.assertEqual([f for _r, _d, fs in os.walk(WORK + '/work/unzip') for f in fs], [])

    def test_zips_in_a_zip_share_the_limit(s):
        rows = [('x%d.zip' % k, open(s.zip('in.zip', [('a%d.glb' % k, bytes([k]) * 900_000)]), 'rb').read()) for k in range(5)]; p = s.zip('nest.zip', rows); left = lambda: sum(os.path.getsize(os.path.join(r, f)) for r, _d, fs in os.walk(WORK + '/work/unzip') for f in fs)
        with mock.patch.object(M, 'UNZIP_ALL', 1_000_000), s.assertRaisesRegex(O.Missing, 'too big'):
            M.find(p)
        s.assertEqual(left(), 0); s.assertEqual(len(M.find(p)), 5); s.assertGreater(left(), 4_000_000)

    def test_nothing_stays_of_a_refused_zip(s):
        p = s.zip('left.zip', [('a.glb', b'x' * 500_000), ('b.glb', os.urandom(5000))]); d = bytearray(open(p, 'rb').read()); i = d.index(b'b.glb') + 200; d[i] ^= 255; open(p, 'wb').write(d)
        with s.assertRaises(O.Missing):
            M.find(p)
        s.assertEqual([f for _r, _d, fs in os.walk(WORK + '/work/unzip') for f in fs], [])

    def test_long_folder_names(s):
        deep = '/'.join(c * 64 for c in 'abcd'); got = M.find(s.zip('long.zip', [(deep + '/source/hero.glb', b'x' * 400), (deep + '/textures/a_D.png', b'x' * 400)])); s.assertEqual(len(got), 1); s.assertTrue(got[0].endswith(os.path.join('source', 'hero.glb'))); s.assertTrue(os.path.isfile(os.path.join(os.path.dirname(os.path.dirname(got[0])), 'textures', 'a_D.png')))
        with s.assertRaisesRegex(O.Missing, 'too long for Windows'):
            M.find(s.zip('long2.zip', [(deep + '/hero.glb', b'x' * 400), ('b.glb', b'x' * 400)]))


def glb(path, body, image, second=None, uri=None, matrix=None):
    """the man as a .glb with a skin and the picture inside. y is up in this format"""
    bones, V, F, uv, W = body; Y = A3([[0, 1., 0], [0, 0, 1], [1, 0, 0]]); V, at = (V @ Y.T / 100).astype('f4'), [A3(b[2]) @ Y.T / 100 for b in bones]; o = np.argsort(-W, 1)[:, :4]; w = np.take_along_axis(W, o, 1); w = (w / w.sum(1)[:, None]).astype('f4'); blob, views, acc = b'', [], []
    def add(a, kind, comp, minmax=False):
        nonlocal blob
        views.append({'buffer': 0, 'byteOffset': len(blob), 'byteLength': a.nbytes}); acc.append({'bufferView': len(views) - 1, 'componentType': comp, 'count': len(a), 'type': kind, **({'min': a.min(0).tolist(), 'max': a.max(0).tolist()} if minmax else {})}); blob += a.tobytes(); blob += b'\0' * (-len(blob) % 4); return len(acc) - 1
    ibm = np.tile(np.eye(4, dtype='f4'), (len(bones), 1, 1)); ibm[:, 3, :3] = -A3(at); at_ = {'POSITION': add(V, 'VEC3', 5126, True), 'NORMAL': add(normals(V.astype(float), F).astype('f4'), 'VEC3', 5126), 'TEXCOORD_0': add(uv.astype('f4'), 'VEC2', 5126), 'JOINTS_0': add(o.astype('u2'), 'VEC4', 5123), 'WEIGHTS_0': add(w, 'VEC4', 5126)}
    half = len(F) // 2 if second else len(F); prims = [{'attributes': at_, 'indices': add(F[:half].astype('u4').reshape(-1), 'SCALAR', 5125), 'material': 0}] + ([{'attributes': at_, 'indices': add(F[half:].astype('u4').reshape(-1), 'SCALAR', 5125), 'material': 1}] if second else []); m = add(ibm.reshape(-1, 16), 'MAT4', 5126); images = []
    for p in [image] + ([second] if second else []):
        d = open(p, 'rb').read(); views.append({'buffer': 0, 'byteOffset': len(blob), 'byteLength': len(d)}); images.append({'bufferView': len(views) - 1, 'mimeType': 'image/png'}); blob += d + b'\0' * (-len(d) % 4)
    if uri:
        images = [{'uri': uri}]
    nodes = [{'name': b[0], 'translation': (at[i] - (at[b[1]] if b[1] >= 0 else 0)).tolist(), **({'children': c} if (c := [j for j, q in enumerate(bones) if q[1] == i]) else {})} for i, b in enumerate(bones)]
    J = {'asset': {'version': '2.0'}, 'scene': 0, 'scenes': [{'nodes': [len(bones) + 1]}], 'nodes': nodes + [{'name': 'Suit', 'mesh': 0, 'skin': 0}, {'name': 'Man', 'children': [0, len(bones)], **({'rotation': matrix} if matrix else {})}], 'skins': [{'joints': list(range(len(bones))), 'inverseBindMatrices': m}], 'meshes': [{'primitives': prims}],
         'materials': [{'name': 'Suit', 'pbrMetallicRoughness': {'baseColorTexture': {'index': 0}}}] + ([{'name': 'Net', 'alphaMode': 'MASK', 'pbrMetallicRoughness': {'baseColorTexture': {'index': 1}}}] if second else []), 'textures': [{'source': i} for i in range(len(images))], 'images': images, 'accessors': acc, 'bufferViews': views, 'buffers': [{'byteLength': len(blob)}]}
    j = json.dumps(J).encode(); j += b' ' * (-len(j) % 4); os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb') as f:
        f.write(b'glTF' + struct.pack('<II', 2, 28 + len(j) + len(blob)) + struct.pack('<I', len(j)) + b'JSON' + j + struct.pack('<I', len(blob)) + b'BIN\0' + blob)
    return path


@unittest.skipUnless(M.blender(), 'Blender is not on this PC')
class Files(Case):
    def test_glb_with_a_picture_inside(s):
        d = WORK + '/in/glb/'; p = glb(d + 'man.glb', man('Mixamo', 'T'), picture(WORK + '/in/pic/suit.png'), matrix=[0, .5735764, 0, .8191520]); info = M.convert(p, hero('glb'), WORK + '/out', log=lambda *_a: None); s.stands(info); s.assertTrue(info['rows']); a = np.asarray(Image.open(info['rows'][0]['albedo']['path']).convert('RGB')); s.assertLess(np.abs(a.reshape(-1, 3) - (180, 90, 40)).max(1).min(), 3)
        s.assertFalse(os.listdir(WORK + '/work') and [x for x in os.listdir(WORK + '/work') if x.startswith('bw_in_')])        # its own leftovers are gone

    def test_glb_cut_out(s):
        net = WORK + '/in/pic/net.png'; a = np.zeros((64, 64, 4), 'u1'); a[:] = (200, 200, 200, 255); a[:, 32:, 3] = 0; Image.fromarray(a).save(net); body = man('Unreal', 'A'); full = M.convert(glb(WORK + '/in/glb/full.glb', body, picture(WORK + '/in/pic/suit.png')), hero('full'), WORK + '/out', log=lambda *_a: None)
        info = M.convert(glb(WORK + '/in/glb/net.glb', body, picture(WORK + '/in/pic/suit.png'), net), hero('net'), WORK + '/out', log=lambda *_a: None); s.assertEqual(info['materials'], 2)
        area = lambda i: sum(np.linalg.norm(np.cross(m['vp'][m['f'][:, 1]] - m['vp'][m['f'][:, 0]], m['vp'][m['f'][:, 2]] - m['vp'][m['f'][:, 0]]), axis=1).sum() for m in X.read(M.cast_of(i, WORK + '/out'))[1]); s.assertTrue(.5 < area(info) / area(full) < .92, area(info) / area(full))       # half of the net is air

    def test_a_file_that_asks_for_the_network(s):
        for u in ('//10.255.255.1/share/x.png', 'file://10.255.255.1/x.png', 'http://10.255.255.1/x.png', '%5C%5C10.255.255.1%5Cx.png'):
            with mock.patch.object(M.subprocess, 'Popen', None), s.assertRaisesRegex(O.Missing, 'another computer'):
                M.convert(glb(WORK + '/in/glb/net.glb', man('Unreal', 'A'), picture(WORK + '/in/pic/suit.png'), uri=u), hero('network'), WORK + '/out', log=lambda *_a: None)

    def test_a_damaged_file(s):
        p = WORK + '/in/glb/bad.glb'; os.makedirs(os.path.dirname(p), exist_ok=True); open(p, 'wb').write(b'glTF' + os.urandom(3000))
        with s.assertRaisesRegex(O.Missing, 'damaged'):
            M.convert(p, hero('bad'), WORK + '/out', log=lambda *_a: None)
        with s.assertRaisesRegex(O.Missing, 'could not be read by Blender'):
            shutil.copyfile(p, p[:-3] + 'fbx'); M.convert(p[:-3] + 'fbx', hero('bad'), WORK + '/out', log=lambda *_a: None)
        p = p[:-3] + 'fbx'
        with mock.patch.object(M, 'blender', lambda: None), s.assertRaisesRegex(O.Missing, 'Blender is needed'):
            M.convert(p, hero('bad'), WORK + '/out', log=lambda *_a: None)


if __name__ == '__main__':
    unittest.main(verbosity=2, warnings='ignore')
