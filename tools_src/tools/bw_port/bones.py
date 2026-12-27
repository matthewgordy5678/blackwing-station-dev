"""Bones of any game -> BO7's. Order of trust: the same name, the name tables the project already has (cross_porter_core.WEAPON_ALIAS,
own_character.alias), then a place measured on the shape. What was measured is marked "review": a person has to look at it."""
import copy
import re

import numpy as np

import bw_operator_rig as RIG
import cross_porter_core as XPC
import own_character as OC

from . import PortError
from .model import CM, bone, change, flag
from .schema import SOCKETS

X = RIG.X
# what BO7's own guns call it (names read from their exported models). tag_ads and tag_weapon are this pipeline's names for the same spots
BO7_NAME = {"tag_weapon": "j_gun", "tag_ads": "tag_sight_on"}
SAME = {"tag_weapon": ("tag_weapon", "j_gun", "tag_weapon_right"), "tag_ads": ("tag_ads", "tag_sight_on", "tag_sight", "tag_aim"), "tag_flash": ("tag_flash", "tag_flash1", "tag_muzzle"),
        "tag_brass": ("tag_brass", "tag_eject"), "tag_ik_loc_le": ("tag_ik_loc_le", "tag_ik_loc_le_foregrip", "tag_ik_target_left"), "tag_ik_loc_ri": ("tag_ik_loc_ri", "tag_ik_target_right")}
WORDS = {"tag_flash": r"muzzle|flash|barrel_?(end|tip)", "tag_brass": r"eject|brass|shell", "tag_ads": r"(^|_)(ads|aim|sight|iron)", "tag_ik_loc_le": r"(^|_)(left_?|l_)(hand|ik|grip)|foregrip|(hand|ik|grip)(_(left|le|l)|left)$",
         "tag_ik_loc_ri": r"(^|_)(right_?|r_)(hand|ik|grip)|(hand|ik|grip)(_(right|ri|r)|right)$", "tag_weapon": r"^(weapon|gun|root|weapon_root|weaponroot)$"}


def _turn_z(deg):
    c, s = np.cos(np.radians(deg)), np.sin(np.radians(deg))
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1.0]])


def _find(bones, socket):
    """-> (bone number, how) of a socket the source has itself"""
    at = {b[0]: i for i, b in enumerate(bones)}
    for n in SAME[socket]:
        if n in at:
            return at[n], "same name" if n == socket or BO7_NAME.get(socket) == n else "lookup table"
    want = "tag_sight_on" if socket == "tag_ads" else socket
    for i, b in enumerate(bones):
        if XPC.alias_bone(b[0], "weapon_view") == want:
            return i, "lookup table"
    for i, b in enumerate(bones):
        if re.search(WORDS[socket], b[0]):
            return i, "name pattern"
    return None, None


def place_weapon(part, clips, flags, name, known, forward=None):
    """a gun of another game: barrel along +X, a length a gun can have. known = the unit and the axis are Call of Duty's already.
    -> (words, scale)"""
    if known:
        return "as in the source (Call of Duty: barrel +X, Z up)", 1.0
    v = body_of(part)
    ext = np.ptp(v, axis=0)
    how = "preset"
    if forward is None:
        i, _how = _find(part["bones"], "tag_flash")
        mid = (v.max(0) + v.min(0)) / 2
        if i is not None:
            d = part["bones"][i][2] - mid
            ax = 0 if abs(d[0]) >= abs(d[1]) else 1
            if ext[1 - ax] > 1.3 * ext[ax] and abs(d[1 - ax]) > .02 * ext[1 - ax]:
                ax = 1 - ax                                      # a spare blade beside it moves the middle: the barrel lies along the long side
            forward, how = np.sign(d[ax]) * np.eye(3)[ax], "muzzle bone"
        else:
            ax = 0 if ext[0] >= ext[1] else 1
            lo, hi = v[:, ax].min(), v[:, ax].max()
            a, b = v[v[:, ax] < lo + .12 * ext[ax]], v[v[:, ax] > hi - .12 * ext[ax]]
            forward, how = (1 if np.ptp(b[:, 2]) <= np.ptp(a[:, 2]) else -1) * np.eye(3)[ax], "the thin end"
            flags.append(flag("forward_guessed", name, "no muzzle bone: the thinner end was taken as the front", "review"))
    turn = -np.degrees(np.arctan2(forward[1], forward[0]))
    n, s = float(np.ptp(v, axis=0)[:2].max()) / CM, 1.0
    if not 4 <= n <= 75:                                         # 4.5 inches: the ballistic knife that lies on the ground
        s = next((k for k in (.01, 100, .1, 10, CM, 1 / CM, 1 / 39.3701, 39.3701) if 5 <= n * k <= 75), None)
        if s is None:
            raise PortError("%s: %.3g inches long, no usual unit makes a gun of that. Put \"units\" into the preset" % (name, n))
        flags.append(flag("unit_guessed", name, "the file says %.4g inches, taken as %.4g inches" % (n, n * s), "review"))
    R = _turn_z(turn)
    if abs(turn) > 1e-6 or s != 1.0:
        change(part, R, s, clips)
    return "turned %.0f degrees about Z (%s)" % (turn, how), s


def _spot(p):
    """a place of the preset (inches) as the matrix of a bone, not turned"""
    M = np.eye(4)
    M[:3, 3] = np.array(p, float) * CM
    if M.shape != (4, 4) or not np.isfinite(M).all():
        raise PortError("a socket of the preset is no place: %r" % (p,))
    return M


LOOSE = re.compile(r"(^|_)(mag|clip|magazine|bullet|shell|round|ammo|cartridge)\d*(_|$)")     # these move away in a reload, or wait as a spare beside the gun


def body_of(part):
    """points on the surface of the gun itself, without magazines and rounds. Big triangles count with points inside, not only corners"""
    whole = np.concatenate([m["vp"] for m in part["meshes"]]).astype(float)
    step, out = max(float(np.ptp(whole, axis=0).max()) / 64, 1e-6), []
    fill = np.array([(i, j, 8 - i - j) for i in range(9) for j in range(9 - i)]) / 8.0
    for m in part["meshes"]:
        n, v = len(m["vp"]), m["vp"].astype(float)
        on = np.full(n, not LOOSE.search(A_plain(m.get("name") or "")))
        if "wb" in m:
            k = len(m["wb"]) // n
            main = np.asarray(m["wb"]).reshape(n, k)[np.arange(n), np.asarray(m["wv"]).reshape(n, -1)[:, :k].argmax(1)].astype(int)
            on &= np.array([not LOOSE.search(b[0]) for b in part["bones"]])[main]
        f = m["f"][on[m["f"]].all(1)]
        q = v[f]
        q = q[np.ptp(q, axis=1).max(1) > step] if len(q) else q
        out += [v[on], np.einsum("ij,tjk->tik", fill, q).reshape(-1, 3)]
    v = np.concatenate(out)
    return v if len(v) > 20 else whole


def A_plain(name):
    from .assets import plain
    return plain(name)


def _measured(v, W, socket):
    """a place on the shape, in the axes of the weapon bone (barrel +X, Z up)"""
    p = (v - W[:3, 3]) @ W[:3, :3]
    lo, hi = p.min(0), p.max(0)
    L = np.maximum(hi - lo, 1e-6)
    tip = p[p[:, 0] > hi[0] - .03 * L[0]]
    mid = (lo[1] + hi[1]) / 2
    if socket == "tag_flash":
        q = (hi[0], (tip[:, 1].min() + tip[:, 1].max()) / 2, (tip[:, 2].min() + tip[:, 2].max()) / 2)
    elif socket == "tag_brass":
        q = (lo[0] + .5 * L[0], lo[1], lo[2] + .8 * L[2])
    elif socket == "tag_ads":
        q = (lo[0] + .35 * L[0], mid, hi[2])
    else:
        N = 48                                                   # how low the gun reaches, from butt to muzzle
        at = np.clip(((p[:, 0] - lo[0]) / L[0] * N).astype(int), 0, N - 1)
        low = np.full(N, np.inf)
        np.minimum.at(low, at, p[:, 2])
        low = np.where(np.isfinite(low), low, np.median(low[np.isfinite(low)]))
        deep = low < np.median(low) - .15 * L[2]                 # what hangs down: grip, magazine. The grip is the one at the back
        runs, i = [], 0
        while i < N:
            j = i
            while j < N and deep[j]:
                j += 1
            if j > i and (i + j) / 2 > .1 * N:
                runs.append((i, j))
            i = max(j, i + 1)
        a, b = runs[0] if runs else (int(.2 * N), int(.35 * N))
        b = min(b, a + max(3, int(4.5 * CM / L[0] * N)))         # a hand is no longer than that, a magazine may hang right behind it
        bottom, top = low[a:b].min(), np.median(low)
        x = lo[0] + (a + b) / 2 * L[0] / N
        q = (x, mid, bottom + .6 * max(top - bottom, 0))
        if socket.endswith("le"):
            x += min(.32 * (hi[0] - x), 14 * CM)
            q = (x, mid, low[min(N - 1, max(b, int((x - lo[0]) / L[0] * N)))])
    M = np.eye(4)
    M[:3, 3] = q
    return W @ M


def _hand(v, W):
    """how far along the barrel the right hand would be"""
    return ((_measured(v, W, "tag_ik_loc_ri")[:3, 3] - W[:3, 3]) @ W[:3, :3])[0]


def weapon(part, which, flags, clips=(), known=True, given=None):
    """lookup table + fallbacks + sockets that are missing. Bones and weights of the source stay, new sockets carry no weight.
    known = the clips count the gun from the hand, as Call of Duty does. given = {socket: [x, y, z] in inches} of the preset; names of its own are
    made too (tag_blade_tip). -> (rows for bone_map, rows for sockets)"""
    bones, given = part["bones"], given or {}
    old, taken, table = [b[0] for b in bones], {b[0] for b in bones}, []
    for b in bones:                                              # names first
        n = b[0]
        t = n if n.startswith(("j_", "tag_")) else XPC.alias_bone(n, "weapon_view").lower()
        if t != n and t.startswith(("j_", "tag_")) and t not in taken:
            b[0] = t
            taken.add(t)
        table.append({"model": which, "source": n, "target": b[0], "method": "kept" if b[0] == n else "lookup table"})
    new = {r["source"]: r["target"] for r in table}
    for c in clips:
        c["tracks"] = {new.get(n, n): t for n, t in c["tracks"].items()}
    looked = {r["target"] for r in table if r["method"] == "lookup table"}
    found = {}
    for s in SOCKETS:
        i, how = _find(bones, s)
        found[s] = i, "lookup table" if i is not None and bones[i][0] in looked else how
        if i is not None and found[s][1] != "name pattern" and table[i]["target"] != s:
            table[i].update(target=s, method="lookup table")
    v, rows = body_of(part), []
    root, how = found["tag_weapon"]
    if root is None or bones[root][0] != "tag_weapon":
        made = root is None
        if made:                                                 # where the right hand holds it
            W, how = _spot(given["tag_weapon"]) if "tag_weapon" in given else _measured(v, np.eye(4), "tag_ik_loc_ri"), "preset" if "tag_weapon" in given else "measured on the shape"
            if how != "preset":
                flags.append(flag("socket_made", which + "/tag_weapon", "the source has no weapon bone: put at the grip", "review"))
        else:
            W = bones[root][5].copy()
        b = bone("tag_weapon", -1, W, [])                        # the attachment goes on top, everything hangs on it
        bones.insert(0, b)
        for q in bones[1:]:
            q[1] += 1
            if q[1] == 0:
                n = bone(q[0], 0, q[5], bones)
                q[3], q[4] = n[3], n[4]
                if not known:                                    # moves of the old top bone were counted from the middle of the world
                    inv = np.linalg.inv(W)
                    for t in (c["tracks"][q[0]] for c in clips if q[0] in c["tracks"]):
                        t.update({k: [(f, tuple(((inv @ np.append(x, 1))[:3] if k == "loc" else RIG.quat(inv[:3, :3] @ X.rot(x))).tolist())) for f, x in ks] for k, ks in t.items()})
        for m in part["meshes"]:
            if "wb" in m:
                m["wb"] = np.asarray(m["wb"]).astype(int) + 1
            else:
                m.update(wb=np.ones(len(m["vp"]), int), wv=np.ones(len(m["vp"])), mi=np.array([1]))
        found = {s: (i + 1 if i is not None else None, h) for s, (i, h) in found.items()}
        rows.append(["tag_weapon", b, how, made and how != "preset"])
        root = 0
    else:
        rows.append(["tag_weapon", bones[root], how, False])
    W = bones[root][5]
    nose, body = found["tag_flash"][0], v
    if nose is not None:                                         # what sits in front of the muzzle (silencer, blade) is no part a hand is measured on
        end = ((bones[nose][2] - W[:3, 3]) @ W[:3, :3])[0]
        if _hand(v, W) >= end:
            back = v[((v - W[:3, 3]) @ W[:3, :3])[:, 0] < end]
            body = back if len(back) > 20 and _hand(back, W) < end else v
    for s in [*SOCKETS[1:], *(k for k in given if k not in SOCKETS)]:
        i, how = found.get(s, (None, None))
        if i is not None and bones[i][0] == s:
            rows.append([s, bones[i], how, False])
            continue
        if s in given:
            i, M, how = None, _spot(given[s]), "preset"
        elif i is None:
            M, how = _measured(body if "_ik_" in s else v, W, s), "measured on the shape"
            flags.append(flag("socket_made", "%s/%s" % (which, s), "not in the source: placed on the shape", "review"))
        else:
            M = bones[i][5]
        b = bone(s, i if i is not None else root, M.copy(), bones)
        bones.append(b)
        rows.append([s, b, how, how in ("measured on the shape", "name pattern")])
    names = [b[0] for b in bones]
    if len(set(names)) != len(names) or len(names) > 255:
        raise PortError("%s: %d bones, %d different names" % (which, len(names), len(set(names))))
    return table, [{"model": which, "name": s, "bo7_name": BO7_NAME.get(s, s), "parent": bones[b[1]][0] if b[1] >= 0 else "", "position": [round(float(x) / CM, 4) for x in b[2]], "method": h, "review": bool(r)} for s, b, h, r in rows]


# --------------------------------------------------------------------------------------------- people
def _height(at):
    f = [at[n] for n in ("j_ankle_le", "j_ankle_ri") if n in at]
    return at["j_head"][2] - np.mean([q[2] for q in f]) if "j_head" in at and f else None


def human(parts, skel, clips, flags, name, known, lego=False):
    """names, direction and size of one or more parts (body first) for BO7's human skeleton; the turn of each limb is bw_operator_rig's.
    -> (rows for bone_map, words, scale)"""
    base = [b for b in skel if b["name"] != RIG.TAG]
    at7 = {b["name"]: np.array(b["wp"], float) for b in base}
    rows, first = [], None
    for which, part in parts:
        bones = part["bones"]
        old = [b[0] for b in bones]
        gap = OC.bo7_names(bones)
        if first is None:
            first = gap
            if len(gap) > 6:
                if clips:                                        # their tracks belong to bones that are given up here: a clip would stand still
                    flags.append(flag("clip_dropped", name, "%d clips of the source left out: they move bones that BO7's skeleton can not be matched to" % len(clips), "review"))
                    del clips[:]
                s = _no_skeleton(parts, base, flags, name)
                return [{"model": w, "source": b[0], "target": b[0], "method": "no skeleton"} for w, p in parts for b in p["bones"]], "stood in the middle, feet on the floor", s
            for n in gap:
                flags.append(flag("bone_missing", "%s/%s" % (which, n), "the source has no such bone: its skin follows the next bone up", "review"))
        names = {b["name"] for b in base}
        for o, b in zip(old, bones):
            t, p = b[0], b
            while t not in names and p[1] >= 0:
                p = bones[p[1]]
                t = p[0]
            rows.append({"model": which, "source": o, "target": t if t in names else "j_spine4", "method": "same name" if o == b[0] == t else "lookup table" if b[0] == t else "parent fallback"})
    for c in clips:                                              # clips follow the new names of the first part
        new = dict(zip([r["source"] for r in rows], [b[0] for _w, p in parts for b in p["bones"]]))
        c["tracks"] = {new.get(n, n): t for n, t in c["tracks"].items()}
    at = {b[0]: b[2] for b in parts[0][1]["bones"]}
    words, s, R = "as in the source", 1.0, None
    side = at["j_hip_le"] - at["j_hip_ri"] if "j_hip_le" in at and "j_hip_ri" in at else None
    if side is not None:
        turn = float(np.degrees(np.arctan2(side[0], side[1])))
        if abs(turn) > 10:                                       # their left side belongs to +Y, then they look along +X
            R, words = _turn_z(turn), "turned %.0f degrees about Z (left hip to +Y)" % turn
    h, h7 = _height(at), _height(at7)
    if h and h > 0 and not lego and abs(h7 / h - 1) > .05:
        s = h7 / h
        flags.append(flag("scaled", name, "made %.3f times as big, so that head and feet stand at BO7's height" % s, "info" if known or .5 < s < 2 else "review"))
    if R is not None or s != 1.0:
        for k, (_w, p) in enumerate(parts):
            change(p, R, s, clips if k == 0 else ())
    if lego:
        for _w, p in parts:
            why = {}
            p["meshes"] = OC.brick(p["bones"], p["meshes"], base, why=why) or p["meshes"]
            flags.append(flag("lego", name, why.get("repaired") or why.get("declined") or "", "info" if why.get("repaired") else "review"))
    return rows, words, s


def _arms_at(base, drop, lift):
    """BO7's skeleton with straight arms, `drop` radians below level (0 = T pose), shoulders `lift` higher -> bones in the shape of read()"""
    W = [np.array(b["wp"], float) for b in base]
    R, at = [M[:3, :3] for M in _world(base)], {b["name"]: i for i, b in enumerate(base)}
    kids = lambda i: [k for k in range(len(base)) if i in _line(base, k)]
    for side, y in (("le", 1), ("ri", -1)):
        way = np.array([0, y * np.cos(drop), -np.sin(drop)])
        for k in kids(at["j_shoulder_" + side]):
            W[k] = W[k] + (0, 0, lift)
        for a, b in (("j_shoulder_", "j_elbow_"), ("j_elbow_", "j_wrist_"), ("j_wrist_", "j_mid_")):
            i, j = at.get(a + side), at.get(b + side + ("_1" if b == "j_mid_" else ""))
            if i is None or j is None:
                continue
            now = W[j] - W[i]
            T, o = X.turn(now, way), W[i].copy()
            for k in kids(i):
                W[k], R[k] = o + T @ (W[k] - o), T @ R[k]
    out = []
    for i, b in enumerate(base):
        M = np.eye(4)
        M[:3, :3], M[:3, 3] = R[i], W[i]
        out.append(bone(b["name"], b["parent"], M, out))
    return out


def _world(skel):
    W = []
    for b in skel:
        M = np.eye(4)
        M[:3, :3], M[:3, 3] = X.rot(b["lr"]), b["lp"]
        W.append(W[b["parent"]] @ M if b["parent"] >= 0 else M)
    return W


def _line(base, k):
    while k >= 0:
        yield k
        k = base[k]["parent"]


def _no_skeleton(parts, base, flags, name):
    """a shape without bones: BO7's bones are put into it with its arms as wide as the shape, every corner goes to the nearest ones.
    From there it is a source with a skeleton like any other. A person must look at it"""
    v = np.concatenate([m["vp"] for _w, p in parts for m in p["meshes"]]).astype(float)
    if np.ptp(v[:, 0]) > np.ptp(v[:, 1]):                        # wider from front to back than from hand to hand: it looks along Y
        for _w, p in parts:
            change(p, _turn_z(90), 1.0)
        v = np.concatenate([m["vp"] for _w, p in parts for m in p["meshes"]]).astype(float)
        flags.append(flag("pose", name, "turned a quarter so that the arms point left and right: check that it looks forward", "review"))
    lo, hi = v.min(0), v.max(0)
    rest = {b["name"]: np.array(b["wp"], float) for b in base}
    top = max(b["wp"][2] for b in base) + 12
    s, mid = top / max(hi[2] - lo[2], 1e-6), (lo + hi) / 2
    chain = [rest[n] for n in ("j_shoulder_le", "j_elbow_le", "j_wrist_le", "j_mid_le_1", "j_mid_le_2", "j_mid_le_3") if n in rest]
    reach = sum(float(np.linalg.norm(b - a)) for a, b in zip(chain, chain[1:])) + 3
    drop = float(np.arccos(np.clip(((hi[1] - lo[1]) * s / 2 - rest["j_shoulder_le"][1]) / reach, 0, 1)))
    side = (v[:, 1] - mid[1]) * s
    tips = (v[np.abs(side) > .97 * np.abs(side).max(), 2] - lo[2]) * s                       # the fingers say how high this figure's arms sit
    lift = float(np.clip(tips.mean() - (rest["j_shoulder_le"][2] - np.sin(drop) * reach), -20, 20)) if drop < 1.2 else 0.0
    bones = _arms_at(base, drop, lift)
    at = [b[2] for b in bones]
    use = [i for i, b in enumerate(base) if b["name"].startswith("j_") and not re.search(r"twist|_(index|mid|ring|pinky|thumb)_|helmet|eye", b["name"])]
    ends = [next((at[j] for j in use if base[j]["name"] == X.NEXT.get(base[i]["name"])), at[i] + (0, 0, 8 if base[i]["name"] == "j_head" else 0)) for i in use]
    for k, n in enumerate(base[i]["name"] for i in use):         # a hand goes on to its fingers
        if n.startswith("j_wrist_") and "j_mid_" + n[-2:] + "_1" in rest:
            ends[k] = at[[b["name"] for b in base].index("j_mid_" + n[-2:] + "_1")]
    for _w, p in parts:
        for m in p["meshes"]:
            q = (m["vp"] - (mid[0], mid[1], lo[2])) * s
            d = np.empty((len(q), len(use)))
            for k, (i, e) in enumerate(zip(use, ends)):
                a, b = at[i], e - at[i]
                t = np.clip((q - a) @ b / max(b @ b, 1e-9), 0, 1)[:, None]
                d[:, k] = np.linalg.norm(q - a - t * b, axis=1)
            o = np.argsort(d, axis=1)[:, :4]
            w = 1 / (np.take_along_axis(d, o, 1) + .5) ** 4
            w[w < .05 * w[:, :1]] = 0
            m.update(vp=q.astype(np.float32), wb=np.array(use)[o].reshape(-1), wv=(w / w.sum(1)[:, None]).reshape(-1), mi=np.array([4]))
        p["bones"] = copy.deepcopy(bones)
    flags.append(flag("auto_skin", name, "no usable skeleton in the source: BO7's bones were put into the shape, arms %.0f degrees below level, and the skin on the nearest ones" % np.degrees(drop), "review"))
    return float(s)


def skeleton():
    """BO7's human skeleton with the weapon attachment bone (bw_operator_rig.socket made it) -> (rows, file)"""
    import json
    import os
    own = os.path.join(os.path.dirname(X.SKEL), "bo7_human_skeleton_weapon.json")
    for p in (str(RIG.RESEARCH / "rig" / "skeleton.json"), own):
        if os.path.isfile(p):
            with open(p, encoding="utf-8-sig") as f:
                s = json.load(f)
            if s[-1]["name"] != RIG.TAG or s[s[-1]["parent"]]["name"] != RIG.WRIST:
                raise PortError("%s has no %s at the right wrist" % (p, RIG.TAG))
            return s, p
    raise PortError("the 82 bone skeleton is not on this PC: " + own)


def retarget_clip(clip, bones, skel):
    """a clip of the source skeleton -> the same pose on BO7's. For every frame: turn of the source bone in the world, taken back by the turn
    that brought the limb into BO7's rest pose. Only the hips move, all other bones keep BO7's lengths"""
    from bo3_viewmodel_glb import _key_at
    base = [b for b in skel if b["name"] != RIG.TAG]
    rt = X.retarget(bones, base)
    at = {b[0]: i for i, b in enumerate(bones)}
    W7 = _world(skel)
    out = {b["name"]: {"loc": [], "rot": []} for b in skel}
    hips = next((n for n in ("j_mainroot", "pelvis") if n in at), None)
    for f in range(clip["frames"]):
        S = []
        for b in bones:
            t, L = clip["tracks"].get(b[0], {}), np.eye(4)
            L[:3, :3] = X.rot(_key_at(t["rot"], f, True) if t.get("rot") else b[4])
            L[:3, 3] = _key_at(t["loc"], f) if t.get("loc") else b[3]
            S.append(S[b[1]] @ L if b[1] >= 0 else L)
        P = []
        for i, b in enumerate(skel):
            pw, L = P[b["parent"]] if b["parent"] >= 0 else np.eye(4), np.eye(4)
            L[:3, :3], L[:3, 3] = X.rot(b["lr"]), b["lp"]
            W, j = pw @ L, at.get(b["name"])
            if j is not None and b["name"] in X.NEXT or b["name"] == "j_head" and j is not None:
                D = S[j][:3, :3] @ bones[j][5][:3, :3].T
                W[:3, :3] = D @ rt[j][1].T @ W7[i][:3, :3]
            if b["name"] == hips and j is not None:
                W[:3, 3] = W7[i][:3, 3] + S[j][:3, 3] - bones[j][5][:3, 3]
            P.append(W)
            L = np.linalg.inv(pw) @ W
            out[b["name"]]["loc"].append((f, tuple(L[:3, 3].tolist())))
            out[b["name"]]["rot"].append((f, tuple(RIG.quat(L[:3, :3]).tolist())))
    return dict(clip, tracks=out, modifiers={}, anim_type=0)
