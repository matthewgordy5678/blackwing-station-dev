"""Pictures, clips, sounds, numbers and voices -> one form. What the source does not have gets a stand-in, and the manifest says so."""
import hashlib
import json
import os
import re
import shutil

import numpy as np
from PIL import Image

import bw_operator_materials as MAT
import cross_porter_core as XPC
import custom_ff_core as C
import own_character as OC
from asset_hub_core import TARGETS

from . import HERE, PortError
from .model import CM, flag
from .schema import ARCHETYPES, EVENTS, FPS

DATA = os.path.dirname(OC.DATA)                                  # where the other tools find the project's data
CAP = TARGETS["bo7"]["max_tex"]
with open(os.path.join(HERE, "archetypes.json"), encoding="utf-8") as _f:
    ARCHETYPE = json.load(_f)


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


# --------------------------------------------------------------------------------------------- pictures
def pbr_pictures(name, m, work):
    """a glTF / MTL material -> the slots import_sources.ghosts_pictures gives for a Call of Duty one, so one compiler serves both"""
    os.makedirs(work, exist_ok=True)
    out, base = {}, os.path.join(work, C.asset_name(name)[:40] + "_" + hashlib.sha1(name.encode("utf-8")).hexdigest()[:8])
    if m.get("albedo"):
        out["colormap"] = (name, m["albedo"], "ok")
        k = np.array((list(m["colour"]) + [1])[:4], float)
        if np.abs(k - 1).max() > .02:                            # the file tints its picture
            with Image.open(_readable(m["albedo"], base + "_alb")) as im:
                a = np.asarray(im.convert("RGBA"), np.float32) * np.append(np.clip(k[:3], 0, 1) ** (1 / 2.2), np.clip(k[3], 0, 1))
            Image.fromarray(np.rint(a).astype(np.uint8)).save(base + "_col.png")
            out["colormap"] = (name, base + "_col.png", "ok")
    if m.get("specgloss") and "colormap" in out:
        f = with_metal(_readable(out["colormap"][1], base + "_alb"), _readable(m["specgloss"], base + "_spg"), base + "_met.png")
        out["colormap"] = (name, f, "ok")
    if m.get("normal"):
        out["normalmap"] = (name, m["normal"], "ok")
    g = None
    if m.get("specgloss"):
        out["specularmap"] = (name, m["specgloss"], "ok")
    elif m.get("rough_metal"):
        with Image.open(m["rough_metal"]) as im:
            a = np.asarray(im.convert("RGB"), np.float32)
        g = 255 - a[..., 1] * float(m["roughness"] if m["roughness"] is not None else 1)
        rgb = np.repeat(a[..., 2:3], 3, 2)
    elif m.get("gloss"):                                         # the same, but bright = smooth
        with Image.open(m["gloss"]) as im:
            g = np.asarray(im.convert("L"), np.float32)
        rgb = np.zeros((*g.shape, 3), np.float32)
    elif m.get("rough"):                                         # a grey picture of its own, as map_Pr of an .mtl
        with Image.open(m["rough"]) as im:
            g = 255 - np.asarray(im.convert("L"), np.float32)
        rgb = np.zeros((*g.shape, 3), np.float32)
    elif m.get("roughness") is not None and m["roughness"] < 1:   # 1 is only the default of the file format
        g, rgb = np.full((4, 4), 255 * (1 - m["roughness"]), np.float32), np.zeros((4, 4, 3), np.float32)
    if g is not None:
        Image.fromarray(np.rint(np.dstack([rgb, np.clip(g, 0, 254)])).astype(np.uint8), "RGBA").save(base + "_spc.png")
        out["specularmap"] = (name, base + "_spc.png", "ok")
    if m.get("occlusion"):
        with Image.open(m["occlusion"]) as im:
            im.convert("RGB").getchannel("R").save(base + "_occ.png")
        out["occlusionmap"] = (name, base + "_occ.png", "ok")
    return out


def with_metal(colour, spec, to):
    """a game with a shine picture paints bare metal nearly black and keeps its colour in the shine picture. BO7 gets one colour picture: what
    shines more than cloth, wood or plastic can (4 %) is added, in light and not in picture numbers, so everything else stays. -> file"""
    with Image.open(colour) as im:
        a = np.asarray(im.convert("RGBA"), np.float32)
    with Image.open(spec) as im:
        s = np.asarray(im.convert("RGB").resize((a.shape[1], a.shape[0]), Image.Resampling.BILINEAR), np.float32)
    add = np.clip((s / 255) ** 2.2 - .04, 0, 1)
    if (add > .004).mean() < .001:
        return colour
    rgb = np.clip((a[..., :3] / 255) ** 2.2 + add, 0, 1) ** (1 / 2.2) * 255
    Image.fromarray(np.rint(np.dstack([rgb, a[..., 3]])).astype(np.uint8), "RGBA").save(to)
    return to


def holes(path):
    """how see-through a picture is: solid, holes (a leaf, a grate), soft (glass) or missing"""
    if not path or not os.path.isfile(path):
        return "missing"
    with Image.open(path) as im:
        a = np.asarray(im.convert("RGBA").getchannel("A"), float) / 255
    if (a > .98).mean() > .995:
        return "solid"
    return "soft" if ((a > .15) & (a < .85)).mean() > .4 else "holes"


def _placeholder(path, colour):
    """not one flat colour, so that everybody sees it is no real picture"""
    c = np.clip(np.array(list(colour)[:3], float), 0, 1) ** (1 / 2.2) * 255
    a = np.empty((64, 64, 3), np.float32)
    a[:] = np.clip(c, 24, 231)
    a[(np.indices((64, 64)).sum(0) // 8) % 2 == 1] += 18
    Image.fromarray(a.astype(np.uint8)).save(path)


SRGB_DXGI = {72: 71, 75: 74, 78: 77}                              # BC1, BC2, BC3 marked "sRGB": the same bytes under the plain name


def _readable(path, to):
    """BO3 marks some DDS as sRGB BC1/2/3, which Pillow does not open. -> path, or a copy with the plain mark; the picture itself is the same"""
    if not path.lower().endswith(".dds"):
        return path
    with open(path, "rb") as f:
        head = f.read(148)
        new = SRGB_DXGI.get(int.from_bytes(head[128:132], "little")) if head[84:88] == b"DX10" else None
        if not new:
            return path
        to = os.path.splitext(to)[0] + ".dds"
        with open(to, "wb") as o:
            o.write(head[:128] + new.to_bytes(4, "little") + head[132:])
            shutil.copyfileobj(f, o)
    return to


def _fit(path, to, cap=CAP):
    """sides that are powers of two and not over the budget; the source file stays"""
    path = _readable(path, to)
    with Image.open(path) as im:
        w, h = im.size
        n = tuple(min(cap, C._pow2_floor(int(s * 1.5) if s & (s - 1) else s, cap)) for s in (w, h))
        if n == (w, h):
            return path, None
        im.convert("RGBA").resize(n, Image.Resampling.LANCZOS).save(to)
    return to, "%d x %d -> %d x %d" % (w, h, *n)


def textures(owner, used, pictures, colours, out, flags, colour=None, log=print, cap=CAP, jobs=1):
    """used = the material names of the source; pictures = {name: slots}. -> (refs for the CAST, rows for the manifest)
    Colour is BC1, or BC3 where it is see-through (BC7 on request), normals BC5, roughness and occlusion BC1"""
    from pathlib import Path
    refs, rows, work, todo, ready, fits = {}, [], os.path.join(out, "_prepared"), {}, [], {}
    os.makedirs(work, exist_ok=True)
    names = own_names(owner, used)
    for m in sorted(used):
        own, p = names[m], dict(pictures.get(m) or {})
        state = (p.get("colormap") or (0, 0, "missing"))[2]
        for k, v in list(p.items()):
            if v[2] == "ok":
                try:
                    if v[1] not in fits:                         # many materials share a picture
                        fits[v[1]] = _fit(v[1], os.path.join(work, own + "_" + k + ".png"), cap)
                    f, why = fits[v[1]]
                except (OSError, ValueError, SyntaxError, NotImplementedError) as e:
                    p[k], f, why = (v[0], None, "missing"), None, None
                    flags.append(flag("picture_unreadable", "%s/%s" % (m, k), str(e)[:120], "review"))
                    state = "missing" if k == "colormap" else state
                if f:
                    p[k] = (v[0], f, "ok")
                if why:
                    flags.append(flag("picture_resized", "%s/%s" % (m, k), why))
            elif k != "colormap":
                flags.append(flag("picture_" + v[2], "%s/%s" % (m, k), str(v[0]), "review"))
        if state != "ok":
            f = os.path.join(work, own + "_placeholder.png")
            _placeholder(f, colours.get(m) or (.5, .5, .5))
            p["colormap"] = (m, f, "ok")
            flags.append(flag("placeholder", m, "no colour picture in the source (%s): a chequered stand-in is used" % state, "review"))
        key = (MAT.surface(own)[0], *sorted((k, v[1]) for k, v in p.items() if v[2] == "ok"))          # what has no picture is worked out for its surface: cloth is not metal
        todo.setdefault(key, (own, p, Path(out), colour))
        ready.append((m, own, state, key))
    if jobs > 1 and len(todo) > 8:
        import multiprocessing
        with multiprocessing.Pool(jobs) as pool:
            made = dict(zip(todo, pool.starmap(MAT.iw6_material, todo.values(), 1)))
    else:
        made = {k: MAT.iw6_material(*a) for k, a in todo.items()}
    for m, own, state, key in ready:
        row, rec = made[key]
        refs[own] = {"albedo": row["albedo"]["path"], "normal": row["normal"]["path"], "roughness": row["roughness"]["path"], "ao": row["occlusion"]["path"]}
        slots = {}
        for k in MAT.SLOTS:
            f, r = row[k]["path"], rec["slots"][k]
            w, h = rec["size"]
            slots[k] = {"path": rel(f, out), "format": r["format"], "mips": r["mips"], "width": w, "height": h, "sha256": r["sha256"],
                        "origin": "placeholder" if k == "albedo" and state != "ok" else r["source"], "input": os.path.basename(r["input"])}
        gone = [k for k in MAT.SLOTS[1:] if slots[k]["origin"] == "derived"]
        if gone:
            flags.append(flag("picture_estimated", m, "worked out from the colour picture: " + ", ".join(gone)))
        rows.append({"name": own, "source": m, "surface": rec["surface"], "state": "ok" if state == "ok" else "placeholder", "slots": slots})
    n = sum(r["state"] == "ok" for r in rows)
    log("   materials: %d with their picture, %d with a stand-in, %d DDS files" % (n, len(rows) - n, 4 * len(made)))
    return refs, rows


def own_names(owner, used):
    """{source material: its name in BO7}: "Mat.A" and "mat_a" would be the same one there"""
    out, taken = {}, set()
    for m in sorted(used):
        n = k = C.material_name(owner, m)
        i = 1
        while k in taken:
            i += 1
            k = "%s_%d" % (n[:56], i)
        taken.add(k)
        out[m] = k
    return out


def rel(path, out):
    """paths of a manifest count from the folder it lies in (textures/ is inside)"""
    return os.path.relpath(path, os.path.dirname(os.path.abspath(out))).replace(os.sep, "/")


# --------------------------------------------------------------------------------------------- clips
WORDS = {
    "weapon": {"idle": ("idle", "idle_loop"), "fire": ("fire", "fire_recoil", "shoot", "shot", "recoil", "fire_ads"), "reload": ("reload", "reload_tac", "reload_tactical"),
               "reload_empty": ("reload_empty", "reload_full", "empty_reload"), "sprint": ("sprint_loop", "sprint", "run"), "raise": ("raise", "pullout", "draw", "equip", "first_raise", "take_out"),
               "drop": ("drop", "putaway", "holster", "unequip", "put_away"), "ads_in": ("ads_up", "ads_in", "aim_in", "ads_base_up"), "ads_out": ("ads_down", "ads_out", "aim_out", "ads_base_down")},
    "operator": {"idle": ("idle", "stand_idle", "idle_loop"), "walk": ("walk", "walk_f", "walk_forward", "walking"), "sprint": ("sprint", "sprint_f", "run", "running", "run_f"),
                 "crouch": ("crouch_idle", "crouch", "crouching"), "prone": ("prone_idle", "prone"), "ads": ("ads", "aim", "aim_idle", "ads_idle"), "reload": ("reload", "reloading"), "death": ("death", "die", "dying", "dead")}}


def plain(name):
    s = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", os.path.splitext(name.split("|")[-1])[0])
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")


def choose(kind, names, stems=()):
    """{slot: clip name}: the slot's word behind the gun's own name, else the shortest name that ends with it"""
    at, out = {plain(n): n for n in sorted(names, reverse=True)}, {}
    for slot, words in WORDS[kind].items():
        own = next((s + "_" + w for w in words for s in stems if s + "_" + w in at), None)
        if own:                                                  # its own name with any of the words, before a look-alike: _pullout and not _first_raise
            out[slot] = at[own]
            continue
        for w in words:
            hit = [n for n in sorted(at, key=len) if n == w or n.endswith("_" + w)]
            if kind == "weapon" and slot == "sprint":
                hit = [n for n in hit if not re.search(r"sprint_(in|out)$", n)]
            if hit:
                out[slot] = at[hit[0]]
                break
    return out


def gun_stem(names):
    """the gun's own name in the clips of its export: what stands before the words of the most slots. The shortest wins, because
    viewmodel_galil_flame_reload is the reload with a flamethrower under the barrel. -> 'viewmodel_galil', or None"""
    at, rows = {plain(n) for n in names}, {}
    for n in at:
        for slot, words in WORDS["weapon"].items():
            for w in words:
                if n.endswith("_" + w):
                    rows.setdefault(n[:-len(w) - 1], set()).add(slot)
    rows = {s: k for s, k in rows.items() if len(k) >= 3 and k & {"fire", "reload"}}
    return min(rows, key=lambda s: (-len(rows[s]), len(s), s)) if rows else None


def from_rest(clips, rest):
    """12-26: Call of Duty keeps the way of a gun's own loose parts (magazine, bolt) from their rest place, but the exported CAST calls the keys
    absolute; taken at its word the magazine jumps to the middle of the gun. Told by the ends of the clips: a part that starts or ends at 0
    though it rests elsewhere, and none that starts or ends at its rest place. Corrects the clips -> the bones it was said of"""
    near, there, own = set(), set(), set()
    for c in clips:
        for b, t in c["tracks"].items():
            if b not in rest or not t.get("loc") or (c["modes"].get(b) or {}).get("loc", "absolute") != "absolute" or c["modifiers"].get(b):
                continue
            own.add(b)
            p = np.asarray(rest[b][0], float)
            if np.linalg.norm(p) < 2:
                continue
            for _f, v in (t["loc"][0], t["loc"][-1]):
                v = np.array([0.0 if x is None else x for x in v])
                (near if np.linalg.norm(v) < .5 else there if np.linalg.norm(v - p) < .5 else set()).add(b)
    if not near or there:
        return set()
    for c in clips:
        for b in own & set(c["tracks"]):
            if not c["tracks"][b].get("loc") or (c["modes"].get(b) or {}).get("loc", "absolute") != "absolute" or c["modifiers"].get(b):
                continue          # the same say as above, per clip: a word or a modifier of its own in this clip is left as it stands
            c["modes"][b] = dict(c["modes"].get(b) or {}, loc="relative")
    return own


def absolute(clip, rest, flags, name):
    """keys that count from the rest place (CAST says it per curve, SEAnim per bone or for the whole file) -> places and turns under the parent,
    as every later step reads them. rest = {bone: (place, turn)} of the model. A bone the model does not have keeps its keys and its word for them"""
    from bo3_viewmodel_glb import qmul, qnorm
    from bw_asset_readers import infer_translation_modes
    where, modes, how, kind = "%s/%s" % (name, clip["slot"]), clip.pop("modes", None) or {}, clip["modifiers"], clip["anim_type"]
    guess, words, tracks, keep = {}, {1: "additive", 2: "relative"}, {}, {}
    seen = {k: set() for k in ("relative", "guessed", "additive", "left")}
    if not modes and not how and not kind:                       # GrayWolf writes no word into a SEAnim, though its CAST of the same clip has one
        guess = infer_translation_modes(clip, {b: tuple(p) for b, (p, _q) in rest.items()})["bones"]

    def word(b, k):
        if k == "loc" and guess.get(b) == "relative":
            return "guessed"
        return (modes.get(b) or {}).get(k) or words.get(how.get(b, kind), "absolute")
    for b, t in clip["tracks"].items():
        t = {k: t[k] for k in ("loc", "rot") if t.get(k)}
        w = {k: word(b, k) for k in t}
        gap = any(x is None for _f, v in t.get("loc", ()) for x in v)      # a curve for one axis only
        for q in set(w.values()) - {"absolute"}:
            seen[q].add(b)
        if b not in rest:
            if set(w.values()) - {"absolute"} and (len(set(w.values())) > 1 or gap) or gap:   # SEAnim has one word for the whole bone
                seen["left"].add(b)
                t = {k: v for k, v in t.items() if w[k] == "absolute" and not (gap and k == "loc")}
            elif w and w[next(iter(w))] != "absolute":
                keep[b] = 1 if "additive" in w.values() else 2
        else:
            p, q = rest[b]
            for k in t:
                on = w[k] != "absolute"
                if k == "loc" and (on or gap):
                    t[k] = [(f, tuple(float((0 if on else r) if x is None else x) + (float(r) if on else 0) for x, r in zip(v, p))) for f, v in t[k]]
                elif k == "rot" and on:
                    t[k] = [(f, qnorm(qmul(tuple(map(float, q)), v))) for f, v in t[k]]
        if t:
            tracks[b] = t
    say = lambda k: "%d bones (%s%s)" % (len(seen[k]), ", ".join(sorted(seen[k])[:4]), ", ..." if len(seen[k]) > 4 else "")
    for k, text, level in (("relative", "%s count from the rest pose, as the file says", "info"), ("guessed", "%s count from the rest pose, though the file does not say so: their keys lie around zero", "review"),
                           ("additive", "%s are made to lie on top of another clip: put on the rest pose", "review"), ("left", "moves of %s are left out: they count from a rest pose this model does not have", "review")):
        if seen[k]:
            flags.append(flag("clip_" + k, where, text % say(k), level))
    return dict(clip, tracks=tracks, modifiers=keep, anim_type=0)


def one_rate(clip, fps=FPS):
    """every bone at the same frame rate; a value that never changes stays one key"""
    from bo3_viewmodel_glb import _key_at
    s = fps / float(clip["fps"])
    n = max(1, int(round((clip["frames"] - 1) * s)) + 1)
    tracks = {}
    for b, t in clip["tracks"].items():
        tracks[b] = {}
        for k in ("loc", "rot"):
            ks = [(float(f) * s, tuple(v)) for f, v in t.get(k) or []]
            if not ks:
                continue
            if len(ks) == 1 or max(abs(x - y) for _f, v in ks for x, y in zip(v, ks[0][1])) < 1e-6:
                tracks[b][k] = [(0, ks[0][1])]
            elif s == 1 and all(f == int(f) for f, _v in ks):
                tracks[b][k] = [(int(f), v) for f, v in ks if f < n]
            else:
                tracks[b][k] = [(f, _key_at(ks, f, k == "rot")) for f in range(n)]
    return dict(clip, fps=fps, frames=n, tracks=tracks, notes=[(min(n - 1, int(round(f * s))), x) for f, x in sorted(clip.get("notes") or [])])


def clip_row(kind, slot, clip, archetype, folder, base, flags, name):
    """one slot of the manifest; a clip of the source is written as SEAnim, else BO7's donor stands in"""
    a = ARCHETYPE["weapon"][archetype] if kind == "weapon" else ARCHETYPE["operator"]
    known = a["clips"].get(slot)
    bo7 = {"mode": "stock substitution", "donor": a["donor"], "clip": known,
           "why": ("named clip of the donor" if known else "the donor's own clip of this slot plays; its name is not known here") + ". No way to load a new clip into BO7 is proven yet"}
    if clip is None:
        flags.append(flag("clip_fallback", "%s/%s" % (name, slot), "not in the source: %s stands in" % a["donor"]))
        return {"method": "archetype fallback", "path": None, "format": None, "source": None, "source_fps": None, "fps": FPS, "frames": 0, "seconds": 0, "bones": 0, "notes": [], "bo7": bo7}
    from xanim_bin_reader import write_seanim
    from seanim_reader import read_keys
    c = one_rate(clip)
    c["tracks"] = {b: {k: [(f, tuple(x / CM for x in v)) for f, v in ks] if k == "loc" else ks for k, ks in t.items()} for b, t in c["tracks"].items()}   # inches, like the model beside it
    os.makedirs(folder, exist_ok=True)
    p = os.path.join(folder, slot + ".seanim")
    write_seanim({"first_frame": 0, "frames": [None] * c["frames"], "fps": c["fps"], "parts": list(c["tracks"]), "tracks": c["tracks"], "notes": c["notes"],
                  "modifiers": c.get("modifiers"), "anim_type": c.get("anim_type")}, p)
    back = read_keys(p)                                          # what was written is read again before anybody relies on it
    if back["frames"] != c["frames"] or back["names"] != list(c["tracks"]) or back["modifiers"] != {k: v for k, v in (c.get("modifiers") or {}).items() if k in c["tracks"]}:
        raise PortError("%s: the written clip does not read back" % p)
    return {"method": "source", "path": os.path.relpath(p, base).replace(os.sep, "/"), "format": "SEAnim", "source": clip["name"], "source_fps": float(clip.get("source_fps") or clip["fps"]), "fps": FPS,
            "frames": c["frames"], "seconds": round((c["frames"] - 1) / FPS, 4), "bones": len(c["tracks"]), "notes": [{"frame": int(f), "name": str(n)} for f, n in c["notes"]], "bo7": bo7}


# --------------------------------------------------------------------------------------------- sounds
SOUND = {"fire_last": r"(fire|shot).*last|last_?(shot|fire)", "dry_fire": r"dry|empty_?fire|fire_?empty|(?<!reload_)empty$", "reload_empty": r"reload.*empty|empty.*reload|reload_?full", "reload": r"reload|mag_?(in|out)|clip_?(in|out)",
         "equip": r"equip|raise|draw|pullout|take_?out|pickup", "putaway": r"putaway|put_?away|drop|holster|unequip", "fire": r"fire|shot|shoot"}
ALIAS = {"fire": ("fireSoundPlayer", "fireSound"), "fire_last": ("lastShotSoundPlayer", "lastShotSound"), "reload": ("reloadSound",), "reload_empty": (), "equip": ("raiseSound", "pickupSoundPlayer", "pickupSound"),
         "putaway": ("putawaySound",), "dry_fire": ("emptyFireSound",)}


def event_of(name):
    n = plain(os.path.basename(name))
    return next((e for e, rx in SOUND.items() if re.search(rx, n)), None)


def bank_names(bank):
    """{event: names} BO7 has for this gun, as far as they are known on this PC"""
    p = os.path.join(DATA, "sounds", "weapon_audio_names.json")
    out = {e: [] for e in EVENTS}
    if os.path.isfile(p):
        with open(p, encoding="utf-8") as f:
            rows = json.load(f)
        key = "/wpn/%s/%s/" % tuple(bank.split("_")[1:3])
        for v in sorted(x for x in rows.values() if x and key in x):
            t = v.split(key)[1].split(".")[0]
            e = "fire" if t.startswith("plr/fire/") else event_of(t) if t.startswith("reloads/") and "akimbo" not in t and "inspect" not in t else None
            if e and len(out[e]) < 6:
                out[e].append(v)
    return out


def audio(sounds, stats, archetype, flags, name, clips=None, home=None):
    """files of the source, copied into <home>/sounds, or the bank of the stand-in. The source's own sound names (weapon file, or the notes in its clips) are kept as names"""
    bank = ARCHETYPE["weapon"][archetype]["bank"]
    have, names, out = {e: [] for e in EVENTS}, bank_names(bank), {}
    for n in sorted(sounds):
        e = event_of(n)
        if e:
            stem, ext = os.path.splitext(os.path.basename(sounds[n]))
            to, i = "sounds/%s/%s%s" % (e, stem, ext), 1
            while any(q["path"].lower() == to.lower() for q in have[e]):
                i += 1
                to = "sounds/%s/%s_%d%s" % (e, stem, i, ext)
            os.makedirs(os.path.join(home, "sounds", e), exist_ok=True)
            shutil.copyfile(sounds[n], os.path.join(home, to))
            have[e].append({"path": to, "sha256": sha(os.path.join(home, to))})
        else:
            flags.append(flag("sound_unused", n, "its name does not say when it plays"))
    for e in EVENTS:
        alias = next((stats["sounds"][k] for k in ALIAS[e] if (stats.get("sounds") or {}).get(k)), None)
        c = (clips or {}).get({"equip": "raise", "putaway": "drop"}.get(e, e))
        if alias is None and c:
            alias = ", ".join(n for _f, n in sorted(c.get("notes") or []) if re.match(r"(weap|wpn|fly)_", n)) or None
        out[e] = {"method": "source" if have[e] else "archetype fallback", "files": have[e], "source_alias": alias, "bank": bank, "bo7_names": names[e]}
        if out[e]["method"] != "source":
            flags.append(flag("sound_fallback", "%s/%s" % (name, e), "not in the source: the bank of %s stands in" % bank))
    return out


# --------------------------------------------------------------------------------------------- numbers
STAT = {"clip": ("clip", "mag", "magazine", "clipSize"), "reserve": ("reserve", "ammo", "max_ammo"), "rpm": ("rpm", "fire_rate"), "reload_s": ("reload_s", "reload", "reload_time"), "damage": ("damage",), "pellets": ("pellets",)}
BY_NAME = (("melee", r"lightsaber|light_saber|_saber_|_sword_|katana|_knife_|bowie|_axe_|machete|energy_blade"),
           ("shotgun", r"shotgun|_sh_|spas|remington_?(870|1100)|870|pump|m1014|trench_?gun|olympia|rottweil|ithaca|_hs_?10|saiga|srm|_ksg|_mts_?255|bulldog|tac_?12|_fp_?6|double_?barrel|sawed|flechette|_shot_"),
           ("sniper", r"sniper|_sn_|bolt_?action|dragunov|barrett|_awp|l96|l115|psg_?1|wa_?2000|dsr_?50|ballista|_svu|xpr|_usr_|lynx|_vks|kar_?98|springfield|mosin|arisaka|ptrs|disruptor|intervention|cheytac|m40|_m21_"),
           ("lmg", r"lmg|_lm_|_m60|m249|_mg_?\d|rpk|minigun|_hk_?21|stoner|hamr|_lsat|_mk_?48|_qbb|ameli|_m27|chain_?saw|browning(?!_?hp)|_bar_|_dp_?28|type_?99|repeater|death_?machine|_saw_|_rpd"),
           ("smg", r"smg|_sm_|_mp_?[579]_?|_mp_?40|_mp5k|uzi|vector|_p90|bizon|ak_?74_?u|kiparis|_mac_?1[01]|_mpl_|pm_?63|skorpion|spectre|ppsh|thompson|type_?100|_pdw|chicom|msmc|insas|qcw|vepr|_cbj|_k7_|mtar_?x|_ump"),
           ("pistol", r"pistol|_pi_|handgun|revolver|glock|_m9(a1)?_|magnum|p226|1911|five_?seven|_kard|judge|fnp_?45|beretta|b23r|_asp_|cz_?75|makarov|python|colt|nambu|walther|_p38_|tokarev|deagle|desert_?eagle|_usp|_mp_?443|grach|bryar|_p99|executioner|browninghp"),
           ("launcher", r"launcher|rocket|bazooka|panzer|_rpg|_law_|_smaw|_m32_|war_?machine|china_?lake|mortar|_fhj|stinger|javelin|crossbow"),
           ("ar", r"rifle|assault|_ar_|_ak\d*|_m4(a1)?_|_m16|scar|famas|galil|commando|_aug_|fn_?fal|_fal_|_g11|enfield|_m14_|_an_?94|_mtar|saritch|type_?95|sig_?5\d\d|_sa_?58|hk_?416|_xm8|_tar_?21|peacekeeper|honey_?badger|_sc_?2010|_sa_?805|"
                  r"_fad_|_msbs|_arx|_r5|remington_?r5|_acr|_stg|garand|carbine|gewehr|_svt|_mk_?14|_imbel|_mr_?28|blaster|swat|_tavor"))


def kind_of_gun(*names):
    """the kind of gun a name tells, first name first; None = none of them says it"""
    return next((a for n in names if n for a, rx in BY_NAME if re.search(rx, "_" + plain(str(n)) + "_")), None)


def title(called):
    """a name people can read, from the name in the source game: t6_wpn_pistol_fiveseven -> Pistol Fiveseven"""
    called = re.split(r"[\\/]", str(called))[-1]                  # some games name a thing by its path
    s = re.sub(r"^(t\d|iw\d|s\d|h\d)_", "", plain(called))
    w = [q for q in s.split("_") if q and q not in ("wpn", "weapon", "viewmodel", "worldmodel", "vm", "wm", "mp") and not re.fullmatch(r"lod\d+", q)]
    half = len(w) // 2
    w = w[:half] if half and len(w) % 2 == 0 and w[:half] == w[half:] else w          # assault_rifle/assault_rifle of Halo
    return " ".join(q.capitalize() for q in w) or called


def archetype_of(name, stats, given, flags, called=None):
    k = str(given or "").lower() or None
    if k is None and stats.get("_has_class"):
        k = stats["class"]
    if k is None:
        k = kind_of_gun(re.split(r"[\\/]", str(called or ""))[-1], called, name)      # called: its name in the game it comes from, there may be folders in it
        flags.append(flag("archetype_guessed", name, "%s from its name%s" % (k, " " + str(called) if called else "") if k else "nothing says what kind of gun it is: taken as an assault rifle", "info" if k else "review"))
    k = XPC.CLASS_FROM.get(k, k) or "ar"
    if k not in ARCHETYPES:
        flags.append(flag("archetype_unknown", name, "%s has no own stand-ins, an assault rifle's are used" % k, "review"))
        k = "ar"
    return k


def numbers(stats, archetype, flags, name):
    a, out = ARCHETYPE["weapon"][archetype], {}
    for f, keys in STAT.items():
        v = next((stats[k] for k in keys if isinstance(stats.get(k), (int, float)) and stats[k] > 0), None)
        out[f] = {"value": v if v is not None else a["stats"][f], "origin": "source" if v is not None else a["donor"]}
    gone = [f for f in out if out[f]["origin"] != "source"]
    if gone:
        flags.append(flag("stats_fallback", name, "not in the source, taken from %s: %s" % (a["donor"], ", ".join(gone)), "review"))
    return out


# --------------------------------------------------------------------------------------------- voices
def voice(name, preset, flags):
    """a matched bank stays; without one bw_operator_handoff picks the nearest role of the same side"""
    from pathlib import Path
    import bw_operator_handoff as H
    book = H.voice_book(Path(DATA) / "characters" / "characters.json", Path(DATA) / "voice_maker" / "vo_plan.json")
    side = str(preset.get("faction") or "").upper() or None
    h = next((h for h in book["heroes"].values() if h["row"]["name"].lower() == name.lower()), None)
    if h is None:
        h = {"idx": -1, "row": {"name": str(preset.get("role") or name).upper(), "side": side or "LIGHT", "grp": 0}, "voice": None}
    if side is None:
        side = h["row"]["side"]
        if h["idx"] < 0:
            flags.append(flag("faction_default", name, "the source names no side: LIGHT was taken", "review"))
    v = preset.get("voice")
    if v and v in book["valid"]:
        return side, {"bank": v, "basis": "original", "original": True, "role": H.role(h["row"]["name"]), "donor": -1}
    if v:
        flags.append(flag("voice_unknown", name, "no bank with the name %s is in vo_plan.json" % v, "review"))
    r = H.pick_voice(h, book)
    if not r["original"]:
        flags.append(flag("voice_fallback", name, "%s: the bank %s stands in" % (r["basis"], r["voice"])))
    return side, {"bank": r["voice"], "basis": r["basis"], "original": bool(r["original"]), "role": r["role"], "donor": r["donor"]}
