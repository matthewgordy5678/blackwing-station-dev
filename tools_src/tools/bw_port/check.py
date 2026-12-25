"""One dry run for all three kinds. The tests are the ones the project has: bw_operator_rig.validate_rig (rig-results.json),
bw_operator_materials.validate_dds, asset_hub_core's budget, bw_operator_coop.manifest, handoff_standard.validate. Nothing is repeated here."""
import json
import os
from collections import Counter
from pathlib import Path

import numpy as np

import bw_hero_skin_codes as CODES
import bw_operator_coop as COOP
import bw_operator_materials as MAT
import bw_operator_rig as RIG
import handoff_standard as HS
import import_sources as IS
from asset_hub_core import TARGETS

from . import PortError, assets as A, isolation as I, model as M, schema as S

LIMIT = TARGETS["bo7"]
HAND = 6                                                         # inches from the weapon bone to the nearest skin
COVERED, BLOCKED = .98, .02                                      # shares of the walk points the simple collision must hold and leave free
MAP_ZONES = 4                                                    # zone files the loader keeps of one pack
MAP_TRIS = 420000                                                # bo3_own_map.py --tris: what one zone of a map takes


def _row(item, value, limit):
    return {"item": item, "value": value, "limit": limit, "ok": bool(value <= limit)}


def budgets(man):
    out = []
    for w, m in (man.get("models") or {}).items() if man["kind"] != "map" else ():
        if m["present"]:
            out += [_row(w + " triangles", m["triangles"], LIMIT["lod0_tris"]), _row(w + " bones", m["bones"], 255)]
    if man["kind"] == "map":
        out.append(_row("map triangles in %d zone files" % MAP_ZONES, man["geometry"]["triangles"] + man["models"]["triangles"], MAP_TRIS * MAP_ZONES))
    side = max([max(s["width"], s["height"]) for t in man["textures"] for s in t["slots"].values()], default=0)
    return out + [_row("longest picture side", side, LIMIT["max_tex"])]


def dds(home, man):
    bad = []
    for t in man["textures"]:
        for k, s in t["slots"].items():
            p = os.path.join(home, s["path"])
            try:
                MAT.validate_dds(p, s["format"], (s["width"], s["height"]), nonflat=s["origin"] == "derived")
                if A.sha(p) != s["sha256"]:
                    raise ValueError("changed after it was written")
                if k == "normal" and s["format"] != "BC5":
                    raise ValueError("a normal that is not BC5")
            except (OSError, ValueError, KeyError) as e:
                bad.append("%s/%s: %s" % (t["name"], k, str(e)[:160]))
    return bad


def rigs(home, man):
    """rows in the shape of rig-results.json"""
    rows, names = [], {t["name"] for t in man["textures"]}
    person = man["kind"] == "operator"
    for w, m in man["models"].items():
        if not m["present"]:
            continue
        row = {"id": man["coop"]["id"] if person else len(rows) + 1, "model": Path(m["cast"]).stem, "part": w, "kind": man["kind"], "issues": [], "notes": []}
        rows.append(row)
        try:
            ref = RIG.read(Path(home) / ("skeleton.json" if person else w + "_skeleton.json"))
            p = Path(home) / m["cast"]
            own = not person and RIG.TAG in [b["name"] for b in ref]
            row.update(RIG._own_tag(p, ref, names) if own else RIG.validate_rig(p, ref, material_names=names, require_tag=person))
            have = {b["name"] for b in ref}
            if person:
                a = man["animations"]["idle"]
                row.update(idle=a["path"] or a["bo7"]["clip"], voice=man["voice"]["bank"], voice_basis=man["voice"]["basis"], coop_code=man["coop"]["code"], materials=len(m["materials"]))
                if not row["idle"]:
                    row["issues"].append("no idle bound")
                if not row["voice"]:
                    row["issues"].append("no voice")
                if w == "operator":
                    tag = np.array(man["sockets"][0]["position"])
                    row["hand_to_weapon_bone"] = round(min(float(np.linalg.norm(q["vp"] - tag, axis=1).min()) for q in RIG.read_model(p)[1]), 2)
                    if row["hand_to_weapon_bone"] > HAND:
                        row["issues"].append("the weapon bone is %.1f inches away from the skin: the gun would float" % row["hand_to_weapon_bone"])
            else:
                row["weapon_tag"] = any(t in have for t in RIG.WEAPON_ROOT)
                row["issues"] += ["no attachment bone"] * (not row["weapon_tag"]) + ["socket missing: " + s for s in S.SOCKETS if s not in have]
                at = {s["name"]: s["position"] for s in man["sockets"] if s["model"] == w}
                if at["tag_flash"][0] <= at["tag_ik_loc_ri"][0]:
                    row["issues"].append("the muzzle lies behind the right hand: the gun points the wrong way")
            if A.sha(p) != m["sha256"] or row["vertices"] != m["vertices"]:
                raise ValueError("the file is not the one of the manifest")
            row.update(cast=m["cast"], sha256=m["sha256"])
        except (OSError, ValueError, KeyError, IndexError, TypeError) as e:
            row["issues"].append("%s: %s" % (type(e).__name__, str(e)[:200]))
    return rows


def coop(root, man):
    """the skin through the real co-op code: written as an enabled pack, read by bw_operator_coop.manifest, sent as its number, found again.
    All operators of this folder together, so two with one number are found too"""
    mans = {}
    for d in sorted(os.listdir(root)):
        p = os.path.join(root, d, S.FILE["operator"])
        if os.path.isfile(p):
            m = S.read(p)
            mans[m["name"]] = m
    mans[man["name"]] = man
    try:
        t = Path(root) / "_work" / "coop_test" / "mods"
        pack = t / "bw_port_ch_test"
        pack.mkdir(parents=True, exist_ok=True)
        S.write(t.parent / "mods.json", {"enabled": {pack.name: True}})
        S.write(pack / "mod.json", {"zone_maps": ["zm_test"]})
        (pack / "mod.ff").write_bytes(b"test")
        S.write(pack / "characters.json", {"characters": [{"idx": m["coop"]["id"], "model": m["coop"]["body"]} for m in mans.values()]})
        lua = "\n".join('  [%d] = "%s"' % (m["coop"]["id"], m["coop"]["body"]) for m in mans.values())
        got = COOP.manifest(t / "blackwing_menu", lua)
        for m in mans.values():
            c = m["coop"]
            e = got[c["id"]]
            if (e["code"], e["wire"], e["body"], e["skin"]) != (c["code"], c["wire"], c["body"], c["skin"]):
                raise ValueError("%s: the co-op code of the menu is %s" % (m["name"], e))
            back = [q for q in got.values() if q["code"] == c["wire"] - CODES.BASE]
            if len(back) != 1 or back[0]["body"] != c["body"] or not CODES.BASE < c["wire"] <= CODES.BASE + CODES.MAXCODE:
                raise ValueError("%s: number %d does not lead back to %s" % (m["name"], c["wire"], c["body"]))
        s = man["skin"]
        if json.loads(json.dumps(s)) != s or not s["name"] or not s["source_parts"] or s["materials"] != sorted(t["name"] for t in man["textures"]):
            raise ValueError("the skin's own data is not complete")
        return []
    except (ValueError, KeyError, OSError) as e:
        return ["co-op: " + str(e)[:200]]


def clips(home, man):
    from seanim_reader import read_keys
    bad = []
    bones, _m = RIG.read_model(os.path.join(home, man["models"]["operator" if man["kind"] == "operator" else "viewmodel"]["cast"]))
    long = {b[0]: float(np.linalg.norm(b[3])) for b in bones if b[1] >= 0}
    for s, c in S.all_clips(man).items():
        if c["path"]:
            r = read_keys(os.path.join(home, c["path"]))
            if (r["frames"], r["fps"]) != (c["frames"], c["fps"]) or c["fps"] != S.FPS:
                bad.append("clip %s: %s frames at %s" % (s, r["frames"], r["fps"]))
            how = {n.lower(): v for n, v in (r.get("modifiers") or {}).items()}
            q = [float(np.linalg.norm(t["loc"][0][1])) / long[n.lower()] for n, t in r["tracks"].items()
                 if t.get("loc") and long.get(n.lower(), 0) > .5 and how.get(n.lower(), r.get("anim_type") or 0) == 0
                 and not n.lower().startswith(("tag_", "bullet", "wingflap"))]
            q = [x for x in q if x > .05]                        # a bone that moves from its place starts at nothing
            if len(q) > 2 and not .6 < float(np.median(q)) < 1.6:
                bad.append("clip %s: its bones are %.2f times as long as the model's (another unit?)" % (s, np.median(q)))
        elif not c["bo7"]["donor"]:
            bad.append("clip %s: nothing stands in" % s)
    return bad


def sounds(home, man):
    rows = [*man["audio"].items(), *(man.get("melee") or {}).get("audio", {}).items(), *((k, p["sound"]) for k, p in (man.get("elemental_variant") or {}).get("presets", {}).items())]
    return ["sound %s: %s is not the file of the manifest" % (e, q["path"]) for e, a in rows for q in a["files"]
            if os.path.isabs(q["path"]) or not os.path.isfile(os.path.join(home, q["path"])) or A.sha(os.path.join(home, q["path"])) != q["sha256"]]


def gltfs(home, man):
    """the glTF files are read as any other program would: the same corners, bones and clips as the CAST"""
    bad = []
    for w, m in man["models"].items():
        if not m["present"]:
            continue
        try:
            d = M.read_gltf(os.path.join(home, m["gltf"]), "", M.MAP, pictures=False, unit_cm=1 / .0254)
            bones, meshes = RIG.read_model(os.path.join(home, m["cast"]))
            at = {b[0]: b[2] for b in d["bones"]}
            if set(at) != {b[0] for b in bones} or len(d["bones"]) != len(bones) or max(np.abs(at[b[0]] - b[2]).max() for b in bones) > .01:
                raise ValueError("other bones than the CAST")
            a, b = (np.concatenate([q["vp"] for q in x]) for x in (d["meshes"], meshes))
            if a.shape != b.shape or np.abs(a - b).max() > .01:
                raise ValueError("other corners than the CAST")
            here = {s for s, c in S.all_clips(man).items() if c["path"]} if w in ("operator", "viewmodel") else set()
            if not {c["name"] for c in d["clips"]} <= here:
                raise ValueError("other clips than the manifest")
        except (OSError, ValueError, KeyError, IndexError, PortError) as e:
            bad.append("glTF %s: %s: %s" % (w, type(e).__name__, str(e)[:160]))
    return bad


def bundle(home, man):
    """the project's hand-off folder (handoff_standard) around a weapon or an operator"""
    rooms, models = [], []
    for w, m in man["models"].items():
        if not m["present"]:
            continue
        base = os.path.splitext(m["gltf"])[0]
        bones, meshes = RIG.read_model(os.path.join(home, m["cast"]))
        IS.write_obj([IS.Mesh("%s_%d" % (w, i), [tuple(v) for v in q["vp"].tolist()], [tuple(f) for f in q["f"].tolist()]) for i, q in enumerate(meshes)], os.path.join(home, base + ".obj"), ["bw_port: " + man["name"], "z-up, units in"])
        with open(os.path.join(home, base + ".mtl"), "w", encoding="utf-8") as f:
            f.write("".join("newmtl %s\nKd 0.6 0.6 0.6\n" % n for n in m["materials"]))
        r = os.path.relpath(os.path.join(home, base), os.path.join(home, "geometry")).replace(os.sep, "/")
        rooms.append({"room": w, "mesh": {"file": r + ".obj", "mtl": r + ".mtl", "gltf": r + ".gltf", "bin": r + ".bin"}, "triangles": m["triangles"], "bounds": m["bounds"]})
        models.append({"name": Path(m["cast"]).stem, "count": 1, "bounds": m["bounds"], "triangles": m["triangles"], "bones": m["bones"], "source": m["cast"], "materials": m["materials"]})
    top = models[0]["name"]
    ent = HS.base_entity({"kv": {"classname": "script_model", "targetname": man["name"], "model": top, "origin": "0 0 0"}, "index": 0}, "bw_port")
    ent.update(id="e00000", role="other", subtype=man["kind"])
    head = {"schema": HS.SCHEMA, "version": HS.SCHEMA_VERSION, "map": man["name"]}
    tex = [{"name": os.path.basename(s["path"]), "file": s["path"], "semantic": k, "dds_target": s["format"], "sha256": s["sha256"]} for t in man["textures"] for k, s in t["slots"].items()]
    S.write(os.path.join(home, "entities.json"), dict(head, units="inches", up="z", entities=[ent]))
    S.write(os.path.join(home, "models.json"), dict(head, models=models, textures=tex))
    S.write(os.path.join(home, "geometry", "manifest.json"), {"format": "blackwing_visual_bundle", "version": 1, "rooms": rooms})
    finish_bundle(home, man, {"rooms": len(rooms), "entities": 1, "models": len(models), "textures": len(tex)})


def finish_bundle(home, man, counts):
    with open(os.path.join(home, "README.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("# %s (%s)\n\nMade by `tools/bw_port` from %s. Offline files: nothing here was loaded by BO7.\n`%s` says what came from the source and what is a stand-in.\n" % (
            man["display"], man["kind"], man["source"]["game"], S.FILE[man["kind"]]))
    S.write(os.path.join(home, "manifest.json"), {"schema": HS.SCHEMA, "version": HS.SCHEMA_VERSION, "map": man["name"], "title": man["display"], "bo3_name": man["name"], "units": "inches",
            "unit_scale_to_metres": 0.0254, "axis": {"up": "z", "handedness": "right", "forward_at_yaw0": "+x"}, "counts": counts, "runtime": "offline handoff data; not loaded by BO7 today",
            "entry_points": {"entities": "entities.json", "models": "models.json", "geometry": "geometry/manifest.json", "readme": "README.md", man["kind"]: S.FILE[man["kind"]]}, "files": HS.file_rows(home)})


def open_doors(home):
    """the parts of buyable doors that are missing under "movers" of the collision"""
    es = S.read(os.path.join(home, "entities.json"))["entities"]
    to = {e.get("target") for e in es if e["role"] == "door"} - {"", None}
    body = {m["model"] for m in S.read(os.path.join(home, "collision.json"))["movers"] if m["boxes"] or m["hulls"]}
    return sorted({e["model"] for e in es if e.get("targetname") in to and str(e.get("model", "")).startswith("*")} - body)


def run(home, man, log=print, counts=None, registry=None):
    """-> {"result": "PASS" | "FAIL", "problems": [...]}"""
    root, key = os.path.split(os.path.abspath(home))
    bad = ["schema: " + p for p in S.problems(man)]
    bad += ["picture: " + p for p in dds(home, man)] + ["budget: %s is %s, the limit is %s" % (b["item"], b["value"], b["limit"]) for b in man["budgets"] if not b["ok"]]
    bad += ["%s: %s" % (f["where"], f["text"]) for f in man["flags"] if f["level"] == "error"]
    if man["kind"] == "map":
        finish_bundle(home, man, counts)
        bad += ["%s: %s" % (q["check"], q["found"]) for q in I.stamp(home, man, registry) if q["ok"] is False]
        finish_bundle(home, man, counts)                         # once more: the report and the manifest have their last words now
    else:
        rows = rigs(home, man)
        bad += ["%s: %s" % (r["model"], i) for r in rows for i in r["issues"]] + clips(home, man) + gltfs(home, man) + (sounds(home, man) if man["kind"] == "weapon" else [])
        if man["kind"] == "operator":
            bad += coop(root, man)
        S.write(os.path.join(home, "rig-results.json"), {"scope": "bw_port: %s of %s, offline files only" % (man["kind"], man["source"]["game"]), "live_verified": False, "checked": len(rows), "clean": sum(not r["issues"] for r in rows),
                "kinds": dict(Counter(r["kind"] for r in rows)), "flags": dict(Counter(i.split(":")[0] for r in rows for i in r["issues"])), "results": rows})
        bundle(home, man)
    old = HS.log
    HS.log = lambda *a: None
    try:
        v = HS.validate(key, root)
    finally:
        HS.log = old
    bad += ["hand-off: " + e for e in v["errors"]]
    if man["kind"] == "map":
        if man["scaffold"]["added"] and man["tour"]["result"] != "PASS":
            bad.append("tour report: %s (%s)" % (man["tour"]["result"], ", ".join(q["check"] for q in man["tour"]["checks"] if q["result"] == "FAIL")))
        c = man["collision"]
        gone = open_doors(home)
        if gone:
            bad.append("collision: %d doors have no body, a shut door would stop nobody: %s" % (len(gone), ", ".join(gone[:8])))
        if c["covered"] is not None and (c["covered"] < COVERED or c["blocked"] > BLOCKED):
            bad.append("collision: %.1f%% of the walk points have ground (at least %.0f%%), %.1f%% are blocked (at most %.0f%%)" % (100 * c["covered"], 100 * COVERED, 100 * c["blocked"], 100 * BLOCKED))
    log("%s %s: %s%s" % (man["kind"], man["name"], "PASS" if not bad else "FAIL", " (offline files only)" if not bad else ""))
    for b in bad[:20]:
        log("   " + b)
    n = [f for f in man["flags"] if f["level"] != "info"]
    log("   %d things to look at, %d stand-ins or notes" % (len(n), len(man["flags"]) - len(n)))
    return {"result": "FAIL" if bad else "PASS", "problems": bad}
