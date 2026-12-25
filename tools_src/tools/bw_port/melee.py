"""What a gun has no words for: the moves of a blade, its fourteen sounds, its nine effects and the eight crystals. -> "melee" and "elemental_variant"
in the weapon manifest. The kit is three small tables (clips.json, sounds.json, elements.json, see tools/bw_sabers.py) and a folder of recordings.
What the kit does not have gets the stand-in of the archetype "melee", and the manifest says so."""
import os
import shutil

import numpy as np

import bw_operator_rig as RIG

from . import PortError, assets as A, schema as S
from .model import CM, flag

CLIPS = {"idle": "idle", "raise": "raise", "drop": "drop", "swing_light_rl": "light_rl", "swing_light_lr": "light_lr", "swing_light_diag": "light_diag",
         "swing_heavy": "heavy", "stab": "stab", "block": "block", "inspect": "inspect"}
# slot -> (its own recordings, * = the character font of this saber; the shared ones that stand in). The script chooses the same way
AUDIO = {"poweron": (("poweron_*",), ("poweron",)), "hum": (("hum_*",), ("hum_luke",)), "poweroff": (("poweroff_*",), ("poweroff",)),
         "swng_fast": (("swng_1", "swng_2", "swng_3"), ()), "swng_slow": (("swng_4",), ("swng_1",)), "clsh_zombie": (("clsh_1", "clsh_2"), ()),
         "clsh_wall": (("clsh_wall",), ("clsh_1",)), "clsh_saber": (("clsh_saber",), ("clsh_1", "clsh_2")), "lock": (("lock",), ("clsh_2",)), "blst": (("blst",), ("clsh_1",)),
         "drag": (("drag",), ("clsh_wall",)), "melt": (("melt",), ("drag",)), "stab": (("stab",), ("clsh_1",)), "spin": (("spin",), ("swng_1",))}
LOOPS = ("hum", "lock")


def _rot(a):
    p, y, r = np.radians(a)
    cp, sp, cy, sy, cr, sr = np.cos(p), np.sin(p), np.cos(y), np.sin(y), np.cos(r), np.sin(r)
    return np.array([[cp * cy, sr * sp * cy - cr * sy, cr * sp * cy + sr * sy], [cp * sy, sr * sp * sy + cr * cy, cr * sp * sy - sr * cy], [-sp, sr * cp, cr * cp]])


def clip(kit, slot):
    """rows of (place in tenths of an inch, pitch yaw roll) of the whole hand model -> one clip of its weapon bone, which sits in the hand"""
    n = CLIPS[slot]
    rows = (kit["clips"].get("clips") or {}).get(n)
    if not rows:
        return None
    r, hand = np.array(rows, float), np.array(kit["clips"]["hand"], float)
    R = [_rot(a) for a in r[:, 3:]]
    step, hit = kit["clips"]["step"], (kit["clips"].get("hit") or {}).get(n)
    return {"slot": slot, "name": "blackwing " + n, "fps": 1000 / step, "source_fps": 1000 / step, "frames": len(r), "notes": [(hit / step, "hit")] if hit else [], "modifiers": {}, "anim_type": 0,
            "tracks": {"tag_weapon": {"loc": [(i, tuple(((p + q @ hand) * CM).tolist())) for i, (p, q) in enumerate(zip(r[:, :3] / 10, R))],
                                      "rot": [(i, tuple(RIG.quat(q).tolist())) for i, q in enumerate(R)]}}}


def _file(kit, home, slot):
    s = kit["sounds"]["sounds"].get(slot)
    src = s and os.path.join(kit["recordings"], s["name"] + ".ogg")
    if not s or not os.path.isfile(src):
        return None
    if s.get("sha256") and A.sha(src) != s["sha256"]:
        raise PortError("the recording %s is not the one of the table" % src)
    to = "sounds/melee/%s.ogg" % slot
    os.makedirs(os.path.join(home, "sounds", "melee"), exist_ok=True)
    shutil.copyfile(src, os.path.join(home, to))
    return {"path": to, "sha256": A.sha(os.path.join(home, to)), "bo7_name": s["name"], "ms": int(s["ms"]), "font": slot}


def audio(kit, home, font, flags, name):
    out, bank = {}, A.ARCHETYPE["weapon"]["melee"]["bank"]
    for slot, (own, base) in AUDIO.items():
        got, how = [q for q in (_file(kit, home, x.replace("*", font)) for x in own) if q], "source"
        if not got:
            got, how = [q for q in (_file(kit, home, x) for x in base) if q], "shared base font"
        if not got:
            how = "archetype fallback"
        if how != "source":
            flags.append(flag("sound_fallback", "%s/%s" % (name, slot), "no recording of its own: %s" % ("the shared base font stands in" if got else "the bank of %s stands in" % bank)))
        out[slot] = {"method": how, "loop": slot in LOOPS, "files": got, "bank": bank}
    return out


def effects(kit, d, gun, light):
    """the nine hooks. method: wired = BO7's own effect or our own model does it; fallback = something near it, note says what"""
    e = kit["elements"]
    fx, b, has = e["light_fx"][light], e["base"], set(kit["models"])
    row = lambda kind, i, at, note="", ok=True: {"method": "wired" if ok else "fallback", "kind": kind, "id": i, "at": at, "note": note}
    m = lambda n, at, note: row("own model", n, at, note) if n in has else row("own model", "bw_v_" + gun, at, "%s is not in the pack: the saber itself is all there is" % n, False)
    return {"blade": m("bw_v_" + gun, "tag_blade_start", "white core and coloured glow are the blade's own picture; an unstable or dark blade flickers in the script"),
            "ignite": row("BO7 effect", fx, "tag_flash", "with the hilt, half blade and full blade models one after the other"), "retract": row("BO7 effect", fx, "tag_flash", "the same models backwards"),
            "trail": m("bw_g_%s_t" % gun, "tag_blade_start to tag_blade_tip", "a flat arc of the blade's own mesh, in the colour of the crystal"),
            "clash": row("BO7 effect", b["clash_fx"], "where the blade hits"), "deflect": row("BO7 effect", fx, "in front of the blade", "with the sparks of a clash"),
            "scorch": row("BO7 effect", b["scorch_fx"], "the wall", "the fire goes out by itself; no mark stays on the wall: BO7 has no call for one that is known here", False),
            "melt": row("BO7 effect", b["melt_fx"], "the zombie"),
            "light": row("BO7 effect", fx, "in front of the eye", "the light of BO7's own glow effect in the nearest of six colours; a free colour is not possible from a script", False)}


def crystals(kit, home, active):
    e, out = kit["elements"], {}
    for k in S.CRYSTALS:
        c = e["crystals"][k]
        r = e["colours"][c["ribbon"]]
        s = _file(kit, home, "x_" + c["sound"])
        out[k] = {"label": c["label"], "core_rgb": c["core_rgb"], "aura_rgb": c["rgb"], "ribbon_rgb": r["rgb"], "ribbon_model": "bw_g_%s%s_t" % (kit["prefix"], c["ribbon"]), "light_rgb": c["rgb"], "light_fx": e["light_fx"][c["light_fx"]],
                  "impact_fx": c["hit_fx"] or e["base"]["clash_fx"], "decal_fx": e["base"]["scorch_fx"], "stay_fx": c["stay_fx"] or e["base"]["clash_fx"], "end_fx": c.get("shatter_fx") or e["base"]["melt_fx"], "flicker": bool(c["flicker"]),
                  "sound": {"method": "source" if s else "none: the sounds of the blade alone", "files": [s] if s else []}, "flags": dict(c["flags"])}
    return {"active": active, "presets": out}


def add(man, home, preset):
    if "melee" not in preset["_hand"]:                           # it names folders of this PC
        raise PortError("a melee kit is given by hand, not by a file that came with the model")
    kit, name, flags = preset["melee"], man["name"], man["flags"]
    d = kit["elements"]["colours"].get(kit["colour"])
    if d is None:
        raise PortError("there is no saber colour %r (there are %s)" % (kit["colour"], ", ".join(kit["elements"]["colours"])))
    rows = {}
    for slot in S.SLOTS_MELEE:
        c = clip(kit, slot)
        rows[slot] = r = A.clip_row("weapon", slot, c, "melee", os.path.join(home, "anims"), home, flags, name)
        if c:
            r["bo7"].update(mode="script moves the hand model", why="zm_blackwing_lightsaber.gsc plays the same rows; no way to load a new clip into BO7 is proven yet")
    for slot, m in (("idle", "idle"), ("raise", "raise"), ("drop", "drop"), ("fire", "swing_light_rl")):
        if rows[m]["path"]:
            man["animations"][slot] = rows[m]
    done = {"%s/%s" % (name, s) for s, r in man["animations"].items() if r["path"]} | {"%s/%s" % (name, s) for s, r in rows.items() if r["path"]}
    flags[:] = [f for f in flags if not (f["code"] == "clip_fallback" and f["where"] in done)]
    gun = kit["prefix"] + kit["colour"]
    man["melee"] = {"colour": kit["colour"], "game_model": "bw_v_" + gun, "hands": {"method": "source", "model": man["models"]["viewmodel"]["source"], "socket": "tag_weapon", "fingers_move": False},
                    "animations": rows, "audio": audio(kit, home, d["font"], flags, name), "vfx": effects(kit, d, gun, d["light_fx"])}
    man["elemental_variant"] = crystals(kit, home, d["crystal"])
