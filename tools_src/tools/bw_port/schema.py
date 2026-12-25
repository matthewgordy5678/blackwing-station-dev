"""The three manifests. A spec is plain data: "str", "num", "int", "bool" (with ? = may be null), [row] = a list of rows, {..} = an
object with exactly these fields. So a file of a Call of Duty game and one of any other game can not differ in shape without an error."""
import json
import math

from . import VERSION

SLOTS_WEAPON = ("idle", "fire", "reload", "reload_empty", "sprint", "raise", "drop", "ads_in", "ads_out")
SLOTS_OPERATOR = ("idle", "walk", "sprint", "crouch", "prone", "ads", "reload", "death")
EVENTS = ("fire", "fire_last", "reload", "reload_empty", "equip", "putaway", "dry_fire")
ARCHETYPES = ("ar", "smg", "pistol", "shotgun", "sniper", "lmg", "melee")
SLOTS_MELEE = ("idle", "raise", "drop", "swing_light_rl", "swing_light_lr", "swing_light_diag", "swing_heavy", "stab", "block", "inspect")
MELEE_SOUNDS = ("poweron", "hum", "poweroff", "swng_fast", "swng_slow", "clsh_zombie", "clsh_wall", "clsh_saber", "lock", "blst", "drag", "melt", "stab", "spin")
MELEE_FX = ("blade", "ignite", "retract", "trail", "clash", "deflect", "scorch", "melt", "light")
CRYSTALS = ("fire", "cryo", "shock", "toxic", "void", "vampiric", "kinetic", "unstable")
SOCKETS = ("tag_weapon", "tag_flash", "tag_brass", "tag_ads", "tag_ik_loc_le", "tag_ik_loc_ri")
FPS = 30

FLAG = {"code": "str", "where": "str", "text": "str", "level": "str"}                    # level: info / review / error
SOURCE = {"adapter": "str", "game": "str", "files": [{"role": "str", "path": "str", "sha256": "str", "format": "str"}], "licence": "str",
          "turned": "str", "scale": "num"}
UNITS = {"length": "str", "up": "str", "forward": "str", "cast_length": "str", "clip_length": "str"}
TEXTURE = {"path": "str", "format": "str", "mips": "int", "width": "int", "height": "int", "sha256": "str", "origin": "str", "input": "str"}
MATERIAL = {"name": "str", "source": "str", "surface": "str", "state": "str", "slots": {k: TEXTURE for k in ("albedo", "normal", "roughness", "occlusion")}}
MODEL = {"present": "bool", "source": "str?", "cast": "str?", "gltf": "str?", "sha256": "str?", "bones": "int", "meshes": "int", "vertices": "int",
         "triangles": "int", "materials": ["str"], "bounds": {"mins": ["num"], "maxs": ["num"]}}
BONE = {"model": "str", "source": "str", "target": "str", "method": "str"}
SOCKET = {"model": "str", "name": "str", "bo7_name": "str", "parent": "str", "position": ["num"], "method": "str", "review": "bool"}
CLIP = {"method": "str", "path": "str?", "format": "str?", "source": "str?", "source_fps": "num?", "fps": "int", "frames": "int", "seconds": "num",
        "bones": "int", "notes": [{"frame": "int", "name": "str"}], "bo7": {"mode": "str", "donor": "str", "clip": "str?", "why": "str"}}
SOUND = {"method": "str", "files": [{"path": "str", "sha256": "str"}], "source_alias": "str?", "bank": "str", "bo7_names": ["str"]}
BUDGET = [{"item": "str", "value": "num", "limit": "num", "ok": "bool"}]
HEAD = {"schema": "str", "version": "str", "kind": "str", "name": "str", "display": "str", "source": SOURCE, "units": UNITS}
TAIL = {"textures": [MATERIAL], "budgets": BUDGET, "flags": [FLAG], "handoff": "str?", "offline_only": "bool", "live_verified": "bool"}

SPEC = {
    "weapon": {**HEAD, "archetype": "str", "models": {"viewmodel": MODEL, "worldmodel": MODEL}, "bone_map": [BONE], "sockets": [SOCKET],
               "animations": {k: CLIP for k in SLOTS_WEAPON}, "audio": {k: SOUND for k in EVENTS},
               "stats": {k: {"value": "num", "origin": "str"} for k in ("clip", "reserve", "rpm", "reload_s", "damage", "pellets")}, **TAIL},
    "operator": {**HEAD, "faction": "str", "models": {k: MODEL for k in ("operator", "body", "head", "gear")}, "bone_map": [BONE], "sockets": [SOCKET],
                 "skeleton": {"name": "str", "bones": "int", "sha256": "str", "weapon_bone": "str"}, "animations": {k: CLIP for k in SLOTS_OPERATOR},
                 "voice": {"bank": "str", "basis": "str", "original": "bool", "role": "str", "donor": "int"},
                 "skin": {"name": "str", "display": "str", "source_name": "str", "source_parts": ["str"], "variant": "str", "camo": "str", "materials": ["str"]},
                 "coop": {"id": "int", "body": "str", "skin": "str", "code": "int", "wire": "int", "id_basis": "str"}, **TAIL},
    "map": {**HEAD, "mode": "str", "extinction": "str?", "geometry": {"gltf": "str", "obj": "str", "scene": "str", "converter": "str", "triangles": "int", "vertices": "int", "materials": "int",
            "surfaces": [{"material": "str", "triangles": "int", "solid": "bool"}], "bounds": {"mins": ["num"], "maxs": ["num"]}},
            "collision": {"path": "str", "boxes": "int", "hulls": "int", "movers": "int", "origin": "str", "covered": "num?", "blocked": "num?"}, "entities": {"path": "str", "count": "int", "roles": [{"role": "str", "count": "int"}]},
            "models": {"path": "str", "count": "int", "placed": "int", "triangles": "int"}, "zones": [{"name": "str", "cells": "int", "spawners": "int"}],
            "doors": [{"id": "str", "kind": "str", "cost": "int", "width": "num"}],
            "scaffold": {"added": "bool", "why": "str"}, "nav": {"path": "str?", "mesh": {"result": "str", "path": "str?", "obj": "str?", "detour": "str?", "coverage_pct": "num?", "on_foot_pct": "num?",
                    "pieces": "int", "links": "int", "islands": "int", "narrow_doors": "int", "dead_spawners": "int"}},
            "environment": {"path": "str", "sky": "str", "sun": "str", "fog": "str", "lights": "int"},
            "standalone": {"host_map_id": "str", "zone_prefix": "str", "worldspawn_id": "str", "mode": "str", "level_below": "str?", "host_slot": "str", "entry": "str", "unload": "str", "result": "str", "live_verified": "bool",
                           "checks": [{"check": "str", "result": "str", "found": "str"}]},
            "tour": {"result": "str", "path": "str?", "checks": [{"check": "str", "result": "str", "found": "str"}]}, **TAIL},
}
_RGB = ["int"]
# what only some weapons have. A manifest without it stays as it always was; with it, every field counts. {"*": x} = any names, each one x
OPTIONAL = {"weapon": {
    "melee": {"colour": "str", "game_model": "str", "hands": {"method": "str", "model": "str", "socket": "str", "fingers_move": "bool"}, "animations": {k: CLIP for k in SLOTS_MELEE},
              "audio": {k: {"method": "str", "loop": "bool", "files": [{"path": "str", "sha256": "str", "bo7_name": "str", "ms": "int", "font": "str"}], "bank": "str"} for k in MELEE_SOUNDS},
              "vfx": {k: {"method": "str", "kind": "str", "id": "str", "at": "str", "note": "str"} for k in MELEE_FX}},
    "elemental_variant": {"active": "str", "presets": {k: {"label": "str", "core_rgb": _RGB, "aura_rgb": _RGB, "ribbon_rgb": _RGB, "ribbon_model": "str", "light_rgb": _RGB, "light_fx": "str", "impact_fx": "str", "decal_fx": "str",
              "stay_fx": "str", "end_fx": "str", "flicker": "bool", "sound": {"method": "str", "files": [{"path": "str", "sha256": "str", "bo7_name": "str", "ms": "int", "font": "str"}]}, "flags": {"*": "scalar"}} for k in CRYSTALS}}}}
ID = {k: "blackwing_%s_manifest" % k for k in SPEC}
FILE = {k: "%s_manifest.json" % k for k in SPEC}
_T = {"scalar": (bool, int, float, str), "str": str, "bool": bool, "int": int, "num": (int, float)}


def problems(data, spec=None, at=""):
    """-> what does not fit the manifest's own kind, as sentences"""
    if spec is None:
        kind = data.get("kind")
        if kind not in SPEC:
            return ["unknown kind %r" % (kind,)]
        more = {k: v for k, v in OPTIONAL.get(kind, {}).items() if k in data}
        out = problems(data, {**SPEC[kind], **more}, kind)
        for k, p in (data.get("elemental_variant") or {}).get("presets", {}).items() if more and not out else ():
            out += ["%s.%s is no colour 0-255: %s" % (k, c, p[c]) for c in ("core_rgb", "aura_rgb", "ribbon_rgb", "light_rgb") if len(p[c]) != 3 or not all(0 <= x <= 255 for x in p[c])]
        if "elemental_variant" in more and not out and data["elemental_variant"]["active"] not in CRYSTALS:
            out.append("%s.elemental_variant.active is no crystal: %s" % (kind, data["elemental_variant"]["active"]))
        if data.get("schema") != ID[kind] or data.get("version") != VERSION:
            out.append("schema or version is not %s %s" % (ID[kind], VERSION))
        if data.get("offline_only") is not True or data.get("live_verified") is not False:
            out.append("a manifest never claims more than files: offline_only true, live_verified false")
        if kind == "map" and (data.get("standalone") or {}).get("level_below") is not None:
            out.append("a map stands on no other map")
        return out
    if isinstance(spec, dict):
        if not isinstance(data, dict):
            return ["%s is no object" % at]
        if "*" in spec:
            return [p for k in data for p in problems(data[k], spec["*"], "%s.%s" % (at, k))]
        out = ["%s.%s is missing" % (at, k) for k in spec if k not in data] + ["%s.%s is not in the schema" % (at, k) for k in data if k not in spec]
        for k in spec:
            if k in data:
                out += problems(data[k], spec[k], "%s.%s" % (at, k))
        return out
    if isinstance(spec, list):
        if not isinstance(data, list):
            return ["%s is no list" % at]
        return [p for i, r in enumerate(data) for p in problems(r, spec[0], "%s[%d]" % (at, i))]
    if data is None:
        return [] if spec.endswith("?") else ["%s is empty" % at]
    t = spec.rstrip("?")
    if not isinstance(data, _T[t]) or (t not in ("bool", "scalar") and isinstance(data, bool)):
        return ["%s is not %s" % (at, t)]
    if isinstance(data, float) and not math.isfinite(data):
        return ["%s is no finite number" % at]
    return []


def all_clips(man):
    """every clip row of a manifest: the slots all weapons have, and the moves of a melee weapon under their own names"""
    out = dict(man["animations"])
    out.update({k if k not in out else "melee_" + k: c for k, c in (man.get("melee") or {}).get("animations", {}).items() if c not in out.values()})
    return out


def shape(data, at=""):
    """every field path of a manifest; rows of a list count once"""
    if isinstance(data, dict):
        return {at} | {p for k, v in data.items() for p in shape(v, "%s.%s" % (at, k))}
    if isinstance(data, list):
        return {at} | {p for r in data for p in shape(r, at + "[]")}
    return {at}


def compare(a, b):
    """-> differences in shape between two manifests of one kind; [] = the same intermediate schema. A list that is empty on one side has
    no rows to compare: its row fields come from the spec, which problems() has checked already"""
    if a.get("kind") != b.get("kind"):
        return ["%s is not %s" % (a.get("kind"), b.get("kind"))]
    gone = OPTIONAL.get(a.get("kind"), {})
    sa, sb = (shape({k: v for k, v in d.items() if k not in gone}) for d in (a, b))
    empty = {p for s, d in ((sa, a), (sb, b)) for p in s if (p + "[]") not in s}
    return sorted("only in one of them: " + p for p in sa ^ sb if not any(p.startswith(e + "[]") for e in empty))


def json_schema(kind):
    """the same spec for other programs, as JSON Schema"""
    def of(s):
        if isinstance(s, dict):
            if "*" in s:
                return {"type": "object", "additionalProperties": of(s["*"])}
            return {"type": "object", "properties": {k: of(v) for k, v in s.items()}, "required": list(s), "additionalProperties": False}
        if isinstance(s, list):
            return {"type": "array", "items": of(s[0])}
        if s == "scalar":
            return {"type": ["boolean", "number", "string"]}
        t = {"str": "string", "bool": "boolean", "int": "integer", "num": "number"}[s.rstrip("?")]
        return {"type": [t, "null"] if s.endswith("?") else t}
    return {"$schema": "https://json-schema.org/draft/2020-12/schema", "title": ID[kind] + " " + VERSION, **of(SPEC[kind]), "properties": {k: of(v) for k, v in {**SPEC[kind], **OPTIONAL.get(kind, {})}.items()}}


def write(path, data):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)


def read(path):
    with open(path, encoding="utf-8-sig") as f:
        return json.load(f)
