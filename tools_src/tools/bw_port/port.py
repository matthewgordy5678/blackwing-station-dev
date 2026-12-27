"""weapon() and operator(): raw data of either adapter -> one folder with the manifest, the CAST and glTF files, DDS, clips, and the checks."""
import json
import os
from pathlib import Path

import numpy as np

import bw_hero_skin_codes as CODES
import bw_operator_coop as COOP
import bw_operator_rig as RIG
import custom_ff_core as C

from . import PortError, VERSION
from . import adapters, assets as A, bones as B, check, melee, model as M, rigged, schema as S

EMPTY = {"present": False, "source": None, "cast": None, "gltf": None, "sha256": None, "bones": 0, "meshes": 0, "vertices": 0, "triangles": 0, "materials": [], "bounds": {"mins": [0, 0, 0], "maxs": [0, 0, 0]}}


def _open(kind, path, out, name=None, preset=None, adapter="auto", log=print, **k):
    out = os.path.abspath(out)
    if "cod25" in out.replace(os.sep, "/").lower().split("/"):
        raise PortError("the result never goes into the game's folder: pick another one")
    work = os.path.join(out, "_work")
    os.makedirs(work, exist_ok=True)
    raw = adapters.load(kind, path, work, adapter, preset=preset, log=log, **k)
    if name:
        raw["name"] = C.asset_name(name)
    log("%s %s from %s (%s): %s" % (kind, raw["name"], raw["game"], raw["adapter"], ", ".join(p for p, _d in raw["parts"])))
    home = os.path.join(out, raw["name"])
    os.makedirs(home, exist_ok=True)
    return raw, home


def _write_model(srcs, name, home, folder, skel, refs, source, own, prefix, pics, only=None):
    """CAST through the operator tool's own writer, then the same as glTF with bones and pictures -> the row of the manifest"""
    dst = Path(home) / folder / (name + ".cast")
    refs = {m: {k: os.path.relpath(p, dst.parent).replace(os.sep, "/") for k, p in r.items()} for m, r in refs.items()}          # the folder can be moved
    RIG.port_model([(p["bones"], p["meshes"]) for p in srcs], name, dst, skel, refs, own=own, prefix=prefix, only=only)
    room = os.path.join(home, "geometry", "rooms", folder.replace("/", "_"))
    os.makedirs(room, exist_ok=True)
    bones, meshes, st = rigged.write(dst, os.path.join(room, folder.replace("/", "_") + ".gltf"), folder.replace("/", "_"), pics)
    r = lambda p: os.path.relpath(p, home).replace(os.sep, "/")
    return {"present": True, "source": source, "cast": r(dst), "gltf": r(os.path.join(room, folder.replace("/", "_") + ".gltf")), "sha256": A.sha(dst), "bones": len(bones), "meshes": len(meshes),
            "vertices": int(sum(len(m["vp"]) for m in meshes)), "triangles": int(st["triangles"]), "materials": sorted({m["m"] for m in meshes}), "bounds": st["bounds"]}


def _head(raw, turned, scale):
    return {"schema": S.ID[raw["kind"]], "version": VERSION, "kind": raw["kind"], "name": raw["name"], "display": str(raw["display"]),
            "source": {"adapter": raw["adapter"], "game": str(raw["game"]), "files": [{"role": r, "path": os.path.basename(p), "sha256": A.sha(p), "format": os.path.splitext(p)[1][1:].lower()} for r, p in raw["files"]],
                       "licence": str(raw["licence"]), "turned": turned, "scale": round(float(scale), 6)},
            "units": {"length": "inch", "up": "+Z", "forward": "+X", "cast_length": "inch", "clip_length": "inch"}}


def _name_mats(raw, flags):
    for which, p in raw["parts"]:
        for m in p["meshes"]:
            if not m["m"]:
                m["m"] = "no_material"
                flags.append(M.flag("no_material", "%s/%s" % (which, m.get("name")), "a mesh without a material", "review"))
    used = {m["m"] for _w, p in raw["parts"] for m in p["meshes"]}
    new, taken = {}, set()
    for m in sorted(used):                                       # "Mat.A" and "mat_a" would be one material in BO7
        k, i = m, 1
        while C.material_name(raw["name"], k) in taken:
            i += 1
            k = "%s_%d" % (m, i)
        taken.add(C.material_name(raw["name"], k))
        new[m] = k
    for _w, p in raw["parts"]:
        for m in p["meshes"]:
            m["m"] = new[m["m"]]
    for q in (raw["pictures"], raw["colours"]):
        q.update({new[m]: q[m] for m in used if m in q})


def _finish(man, home, log):
    """the shared end: budgets, checks, hand-off, manifest"""
    counts, reg = man.pop("counts", None), man.pop("registry", None)
    for slot, gone in rigged.clips(home, man) if man["kind"] != "map" else ():
        if gone:
            man["flags"].append(M.flag("clip_bones_outside", slot, "%d bones of the clip are not in this model (the hands, most of the time): they are in the .seanim, not in the glTF" % len(gone)))
    man.update(offline_only=True, live_verified=False)
    man["budgets"] = check.budgets(man)
    seen, flags = set(), []
    for f in man["flags"]:
        k = tuple(f.values())
        if k not in seen:
            seen.add(k)
            flags.append(f)
    by = {}                                                      # a big map says the same thing of a thousand materials: one row for all of them
    for f in flags:
        by.setdefault((f["code"], f["text"], f["level"]), []).append(f)
    man["flags"] = [q for rows in by.values() for q in (rows if len(rows) < 13 else [dict(rows[0], where="%d places: %s, ..." % (len(rows), ", ".join(r["where"] for r in rows[:5])))])]
    man["handoff"] = "manifest.json"
    p = os.path.join(home, S.FILE[man["kind"]])
    S.write(p, man)
    res = check.run(home, man, log, counts, reg)
    return {"manifest": p, "folder": home, "result": res["result"], "problems": res["problems"], "review": [f for f in man["flags"] if f["level"] != "info"], "data": man}


def weapon(path, out, colour=None, **k):
    raw, home = _open("weapon", path, out, **k)
    flags, name, log = raw["flags"], raw["name"], k.get("log", print)
    parts = dict(raw["parts"])
    if not parts:
        raise PortError("no model was found")
    _name_mats(raw, flags)
    turned, scale = "", 1.0
    fwd = raw["preset"].get("forward")
    if raw["preset"].get("units") and not raw["known"]:
        s = {"m": 1, "cm": .01, "mm": .001, "in": .0254}[raw["preset"]["units"]]
        for q in parts.values():
            M.change(q, None, s, raw["clips"] if q is parts.get("viewmodel") else ())
    for which, p in raw["parts"]:
        turned, scale = B.place_weapon(p, raw["clips"] if which == raw["parts"][0][0] else (), flags, which, raw["known"], None if fwd is None else M.MODEL @ np.array(fwd, float))
    for have, gone in (("worldmodel", "viewmodel"), ("viewmodel", "worldmodel")):
        if gone not in parts:
            parts[gone] = M.copy_of(parts[have])
            raw["files"] += [(gone, next(p for r, p in raw["files"] if r == have))]
            flags.append(M.flag("model_shared", gone, "the source has no %s: the %s is used for both" % (gone, have), "review" if gone == "viewmodel" else "info"))
    kind = A.archetype_of(name, raw["stats"], raw["preset"].get("archetype"), flags, raw["preset"].get("called"))
    refs, rows = A.textures(name, {m["m"] for p in parts.values() for m in p["meshes"]}, raw["pictures"], raw["colours"], os.path.join(home, "textures"), flags, colour, log)
    table, sockets, models, pics = [], [], {}, rigged.pictures(rows, home)
    for which in ("viewmodel", "worldmodel"):
        p = parts[which]
        t, s = B.weapon(p, which, flags, raw["clips"] if which == "viewmodel" else (), raw["known"], (raw["preset"].get("sockets") or {}).get(which))
        table, sockets = table + t, sockets + s
        skel = [dict(name=b[0], parent=b[1], wp=b[2].tolist(), lp=b[3].tolist(), lr=np.asarray(b[4]).tolist()) for b in p["bones"]]
        S.write(os.path.join(home, which + "_skeleton.json"), skel)
        src = next(q for r, q in raw["files"] if r == which)
        models[which] = _write_model([p], "%s_%s" % (name, "view" if which == "viewmodel" else "world"), home, which, skel, refs, os.path.basename(src), True, name, pics)
    clips = {c["slot"]: c for c in raw["clips"]}
    man = dict(_head(raw, turned, scale), archetype=kind, models=models, bone_map=table, sockets=sockets,
               animations={s: A.clip_row("weapon", s, clips.get(s), kind, os.path.join(home, "anims"), home, flags, name) for s in S.SLOTS_WEAPON},
               audio=A.audio(raw["sounds"], raw["stats"], kind, flags, name, clips, home), stats=A.numbers(raw["stats"], kind, flags, name), textures=rows, flags=flags)
    if raw["preset"].get("melee"):
        melee.add(man, home, raw["preset"])
    return _finish(man, home, log)


def _free_id(out, given, own):
    """a number nobody has: not in the hero list, not in another port of this folder. own = the folder that is made again"""
    with open(os.path.join(A.DATA, "characters", "characters.json"), encoding="utf-8-sig") as f:
        used = {h["idx"] for h in json.load(f)["heroes"]}
    for d in sorted(os.listdir(out)):
        p = os.path.join(out, d, S.FILE["operator"])
        if d != own and os.path.isfile(p):
            used.add(S.read(p)["coop"]["id"])
    top = CODES.MAXCODE - COOP.BODY_OFFSET
    if given is not None:
        if given in used or not 0 < given <= top:
            raise PortError("the number %s is taken or not in 1..%d" % (given, top))
        return given, "given by hand"
    n = next((i for i in range(max(used, default=0) + 1, top + 1)), None) or next((i for i in range(1, top + 1) if i not in used), None)
    if n is None:
        raise PortError("no free operator number is left (1..%d)" % top)
    return n, "first free number after the %d that are taken" % len(used)


def operator(path, out, colour=None, id=None, **k):
    raw, home = _open("operator", path, out, **k)
    flags, name, log, pre = raw["flags"], raw["name"], k.get("log", print), raw["preset"]
    old = os.path.join(home, S.FILE["operator"])
    num = id if id is not None else pre.get("id")
    if num is None and os.path.isfile(old):                      # made before: the number stays, saved picks keep working
        num, basis = S.read(old)["coop"]["id"], "kept from the last run"
    else:
        num, basis = _free_id(os.path.dirname(home), num, os.path.basename(home))
    _name_mats(raw, flags)
    skel, file = B.skeleton()
    order = [q for w in ("body", "head", "gear") for q in raw["parts"] if q[0] == w]
    table, turned, scale = B.human(order, skel, raw["clips"], flags, name, raw["known"], bool(pre.get("lego")))
    if len(order) > 1 and raw["known"]:                          # Call of Duty saves a head in its own frame
        flags.append(M.flag("head_joined", name, "the head was put on the body's neck by the bone both have"))
    refs, rows = A.textures(name, {m["m"] for _w, p in order for m in p["meshes"]}, raw["pictures"], raw["colours"], os.path.join(home, "textures"), flags, colour, log)
    body = "bw_ch_" + name[:50]
    S.write(os.path.join(home, "skeleton.json"), skel)
    for q in order:
        if B.RIG.TAG in [b[0] for b in q[1]["bones"]]:
            flags.append(M.flag("weapon_bone", q[0], "the source's own %s is replaced by the one of BO7's skeleton" % RIG.TAG))
    clips = {c["slot"]: B.retarget_clip(dict(c, tracks=c["tracks"]), order[0][1]["bones"], skel) for c in raw["clips"]}
    pics = rigged.pictures(rows, home)
    files, names = {}, lambda w: next((os.path.basename(p) for r, p in raw["files"] if r == w), None)
    all_ = lambda: [M.copy_of(p) for _w, p in order]             # joining a head changes it, so each file starts from fresh ones
    files["operator"] = _write_model(all_(), body, home, "operator", skel, refs, " + ".join(os.path.basename(p) for r, p in raw["files"] if r in ("body", "head", "gear")), False, name, pics)
    for w in ("body", "head", "gear"):
        on = [i for i, (x, _p) in enumerate(order) if x == w]
        files[w] = _write_model(all_(), body + "_" + w, home, w, skel, refs, names(w) or names("body"), False, name, pics, on) if on else dict(EMPTY, materials=[])
        if not on and w == "head":
            flags.append(M.flag("no_head", name, "no head was found: if the body has none either, name it in the preset", "review"))
    side, voice = A.voice(str(raw["display"]), pre, flags)
    tag = skel[-1]
    code = COOP.BODY_OFFSET + num
    man = dict(_head(raw, turned, scale), faction=side, models=files, bone_map=table,
               sockets=[{"model": "operator", "name": tag["name"], "bo7_name": tag["name"], "parent": skel[tag["parent"]]["name"], "position": [round(x / M.CM, 4) for x in tag["wp"]], "method": "BO7 skeleton", "review": False}],
               skeleton={"name": "BO7 human + " + RIG.TAG, "bones": len(skel), "sha256": A.sha(os.path.join(home, "skeleton.json")), "weapon_bone": RIG.TAG},
               animations={s: A.clip_row("operator", s, clips.get(s), None, os.path.join(home, "anims"), home, flags, name) for s in S.SLOTS_OPERATOR}, voice=voice,
               skin={"name": name, "display": str(raw["display"]), "source_name": os.path.splitext(names("body"))[0], "source_parts": [os.path.basename(p) for r, p in raw["files"] if r in ("body", "head", "gear")],
                     "variant": str(pre.get("variant") or ""), "camo": str(pre.get("camo") or ""), "materials": sorted(refs)},
               coop={"id": num, "body": body, "skin": "", "code": code, "wire": CODES.BASE + code, "id_basis": basis}, textures=rows, flags=flags)
    return _finish(man, home, log)
