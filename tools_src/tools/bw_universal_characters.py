"""bw_universal_characters -- the CHARACTER asset class of the Blackwing universal converter.

The map side of the universal converter (`universal_conversion_orchestrator.py` + `own_map_pack`) turns a whole map
mod into a package. This is the character side: one character in, one BO7 zone out, with a SPEC file in between so a
character from any game is described the same way (RESEARCH NOTE at the bottom says what an adapter has to provide).

    py -3.12 tools\\bw_universal_characters.py specs --out data\\characters\\character_specs_starwars.json
    py -3.12 tools\\bw_universal_characters.py convert 72
    py -3.12 tools\\bw_universal_characters.py convert specs.json --pack
    py -3.12 tools\\bw_universal_characters.py verify E:\\zm_bo7_custom_ff\\bw_ch_proof_01

Nothing here installs into cod25 or starts the game: it builds mod folders under E:\\zm_bo7_custom_ff, exactly like
`own_character.py`. The install is a separate, owner-gated step (`bw_install_charzone.py`, dry run first).

WHAT "GOOD" MEANS (verify prints these; they are the contract)
  * the cast carries the BO7 human skeleton BY NAME (81/81) -- otherwise BO7's player animation cannot drive it
  * `stretch_rest` 0 -- the rest pose is the source silhouette, so proportions are preserved
  * `loose_limbs` under 0.01 -- the mesh really fits the skeleton instead of hanging near it
  * every material resolves to a real colour map, and the report says which materials fell back to a flat
  * the zone passes the game's own zone checks
"""
from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


import custom_ff_core as C  # noqa: E402
import own_character as O  # noqa: E402

SPEC_FORMAT = "blackwing_universal_character/1"
DATA = os.path.join(os.path.dirname(HERE), "data", "characters")


# ------------------------------------------------------------------------------ the spec
def spec_from_hero(idx):
    """the BO3-mod adapter: one of the owner's 738 characters -> a spec (the same shape any other game fills in)"""
    h = O.pick(idx)
    j = O.made(h)
    return {
        "format": SPEC_FORMAT,
        "name": h["name"],
        "slug": h["slug"],
        "era": h["era"],
        "star_wars": O.is_star_wars(h),
        "source": {"kind": "bo3_hero", "idx": h["idx"], "bo3_id": h["bo3_id"]},
        "skeleton": "bo7_human",
        "maps": list(O.MAPS),
        "made": bool(j),
        "model": (j or {}).get("model"),
    }


def all_specs(star_wars_only=True):
    return [spec_from_hero(h["idx"]) for h in O.heroes() if (not star_wars_only or O.is_star_wars(h))]


def load_specs(where):
    """a spec file, one spec, or an idx/name -> [ spec ]"""
    if isinstance(where, dict):
        return [where]
    if isinstance(where, (int,)) or (isinstance(where, str) and (where.isdigit() or not where.lower().endswith(".json"))):
        if where not in ("all", "all-star-wars"):
            return [spec_from_hero(where)]
        return all_specs()
    with open(where, encoding="utf-8") as f:
        doc = json.load(f)
    if isinstance(doc, list):
        return doc
    if doc.get("format") == SPEC_FORMAT:
        return [doc]
    if isinstance(doc.get("characters"), list):
        return doc["characters"]
    raise ValueError("%s is not a character spec file (format must be %s)" % (where, SPEC_FORMAT))


# ------------------------------------------------------------------------------ the cast
def cast_report(path):
    """-> {model, bones, bones_shared, materials, verts} read straight out of the .cast (no guessing from the build log)"""
    bones, model, mats = [], None, 0
    from bw_cast_tree import read_cast_tree
    root = read_cast_tree(path)

    verts = 0
    def walk(n):
        nonlocal model, mats, verts
        if n["id"] == C.CAST["mesh"]:
            verts += len(n["props"]["vp"])
        if n["id"] == C.CAST["model"] and model is None:
            model = n["props"].get("n")
        if n["id"] == C.CAST["bone"]:
            bones.append(n["props"].get("n"))
        if n["id"] == C.CAST["material"]:
            mats += 1
        for k in n["kids"]:
            walk(k)

    walk(root)
    base = O.skeleton()
    expected = [b["name"] for b in base]
    socket = bones == expected + ["tag_weapon_right"]
    if socket:
        # Only accept the appended, unweighted socket with a verified reference.
        from pathlib import Path
        from bw_operator_rig import read, sha, validate_rig
        path = Path(path)
        ref = path.parent.parent / "skeleton.json"
        meta = path.with_name("character.json")
        if ref.is_file() and meta.is_file() and read(meta).get("skeleton_sha256") == sha(ref):
            extended = read(ref)
            if extended[:-1] == base:
                validate_rig(path, extended)
                expected.append("tag_weapon_right")
    return {"model": model, "bones": len(bones), "bones_shared": len(set(bones) & set(expected)),
            "skeleton": len(expected), "hierarchy_matches": bones == expected,
            "materials": mats, "verts": verts}


def verify_made(slug):
    """the contract checks for one made character -> (ok, {check: value/false})"""
    home = os.path.join(O.OUT, "made", slug)
    cj = os.path.join(home, "character.json")
    if not os.path.isfile(cj):
        return False, {"made": "no character.json in %s" % home}
    with open(cj, encoding="utf-8") as f:
        j = json.load(f)
    cast = os.path.join(home, j["model"] + ".cast")
    if not os.path.isfile(cast):
        return False, {"cast": "missing %s" % cast}
    r = cast_report(cast)
    flats = [m["name"] for m in j["rows"] if "bw_flat_" in (m.get("normal") or {}).get("path", "")]
    chk = {
        "skeleton_bones": "%d/%d" % (r["bones_shared"], r["skeleton"]),
        "skeleton_ok": r["bones_shared"] == r["skeleton"] == r["bones"] and r["hierarchy_matches"],
        "stretch_rest": j.get("stretch_rest"),
        "stretch_ok": j.get("stretch_rest") == 0,
        "loose_limbs": j.get("loose_limbs"),
        "loose_ok": (j.get("loose_limbs") or 0) < 0.01,
        "materials": r["materials"],
        "verts": r["verts"],
        "height_inches": j.get("height_inches"),
        "colour_maps": len(j["rows"]),
        "materials_on_flat_normal": len(flats),
    }
    chk["ok"] = bool(chk["skeleton_ok"] and chk["stretch_ok"] and chk["loose_ok"])
    return chk["ok"], chk


def verify_zone(folder):
    """a whole built character zone -> (ok, {check: value/false})"""
    out = {}
    maker = os.path.join(folder, "custom_ff_maker.json")
    if not os.path.isfile(maker):
        return False, {"zone": "no custom_ff_maker.json in %s (not built by our tools)" % folder}
    with open(maker, encoding="utf-8") as f:
        stamp = json.load(f)
    ff = os.path.join(folder, "mod.ff")
    okz, checks, _i = C.check_zone_file(ff, stamp["zone"])
    out["zone"] = stamp["zone"]
    out["mod_ff_bytes"] = os.path.getsize(ff)
    out["zone_checks_ok"] = okz
    with open(os.path.join(folder, "bw_models.json"), encoding="utf-8") as f:
        bm = json.load(f)
    out["models"] = [m["name"] for m in bm.get("models", [])]
    bad = []
    for m in bm.get("models", []):
        slug = m["name"][len("bw_ch_"):] if m["name"].startswith("bw_ch_") else m["name"]
        ok, chk = verify_made(slug)
        out[slug] = chk
        if not ok:
            bad.append(slug)
    out["ok"] = bool(okz and not bad)
    return out["ok"], out


# ------------------------------------------------------------------------------ build
def convert(where, pack=False, dry=False, log=print, again=False, loose_ok=False):
    """specs -> made characters (-> zones). Never installs."""
    specs = load_specs(where)
    heroes = []
    for s in specs:
        if (s.get("source") or {}).get("kind") != "bo3_hero":
            raise ValueError("%s: source kind %r has no adapter yet (see the RESEARCH NOTE at the bottom of this file)"
                             % (s.get("name"), (s.get("source") or {}).get("kind")))
        heroes.append(O.pick(s["source"]["idx"]))
    log("%d character(s) to convert" % len(heroes))
    if dry:
        for h in heroes:
            log("  %-4d %-38s made=%s" % (h["idx"], h["name"], bool(O.made(h))))
        return []
    got, bad = O.convert_many(heroes, again=again, log=log)
    for idx, why in sorted(bad.items()):
        log("  not made %d: %s" % (idx, why))
    log("made %d of %d" % (len(got), len(heroes)))
    passed, failed = [], []
    for h in got:
        ok, chk = verify_made(h["slug"])
        (passed if ok else failed).append(h)
        if not ok:
            log("  CONTRACT FAILED %s: loose=%s stretch_rest=%s bones=%s" % (
                h["slug"], chk.get("loose_limbs"), chk.get("stretch_rest"), chk.get("skeleton_bones")))
    if failed:
        log("%d character(s) do not pass the contract (a body that does not fit the skeleton deforms): %s"
            % (len(failed), ", ".join(h["name"] for h in failed[:12])))
        if not loose_ok:
            log("  they are NOT packed. Re-run with --loose-ok to build them into a separate LOOSE zone for a "
                "visual check in game (never mixed with the passing characters).")
    if pack and passed:
        zones = O.cmd_pack(who=[h["idx"] for h in passed], log=log)
        log("zones: %s" % ", ".join(z for z in zones))
    if pack and failed and loose_ok:
        log("packing %d LOOSE character(s) into their own zone for a visual check" % len(failed))
        try:
            loose_zones = O.cmd_pack(who=[h["idx"] for h in failed], tag="loose", log=log)
            log("loose zones: %s" % ", ".join(loose_zones))
        except TypeError:
            loose_zones = O.cmd_pack(who=[h["idx"] for h in failed], log=log)
            log("loose zones: %s" % ", ".join(loose_zones))
    return got


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sp = ap.add_subparsers(dest="cmd", required=True)
    a = sp.add_parser("specs", help="write the spec file for the roster (the shape any other game fills in)")
    a.add_argument("--out", default=os.path.join(DATA, "character_specs_starwars.json"))
    a.add_argument("--all", action="store_true", help="every character, not only Star Wars")
    b = sp.add_parser("convert", help="spec file, idx, name, all or all-star-wars -> made characters")
    b.add_argument("where")
    b.add_argument("--pack", action="store_true", help="then pack every made character into zones")
    b.add_argument("--again", action="store_true", help="re-make characters that are already made (apply a converter fix to existing output)")
    b.add_argument("--loose-ok", action="store_true", help="also pack the characters that FAIL the binding contract, into a separate LOOSE zone, for a visual check in game")
    b.add_argument("--dry", action="store_true")
    c = sp.add_parser("verify", help="check a made character (slug) or a built zone (folder)")
    c.add_argument("what")
    d = sp.add_parser("verify-all", help="every made character, one line each")
    d.add_argument("--era")
    x = ap.parse_args(argv)
    try:
        if x.cmd == "specs":
            sp_ = all_specs(star_wars_only=not x.all)
            os.makedirs(DATA, exist_ok=True)
            with open(x.out, "w", encoding="utf-8") as f:
                json.dump({"format": SPEC_FORMAT, "count": len(sp_), "characters": sp_}, f, indent=1)
            made = sum(1 for s in sp_ if s["made"])
            print("%d spec(s), %d already made -> %s" % (len(sp_), made, x.out))
            return 0
        if x.cmd == "convert":
            convert(x.where, pack=x.pack, dry=x.dry, again=getattr(x, 'again', False),
                    loose_ok=getattr(x, 'loose_ok', False))
            return 0
        if x.cmd == "verify":
            if os.path.isdir(x.what):
                ok, chk = verify_zone(x.what)
            else:
                ok, chk = verify_made(x.what)
            print(json.dumps(chk, indent=1, default=str))
            print("OK" if ok else "NOT OK")
            return 0 if ok else 1
        bad = 0
        for h in O.heroes():
            if x.era and x.era.upper() not in h["era"].upper():
                continue
            if again or not O.made(h):
                continue
            ok, chk = verify_made(h["slug"])
            bad += 0 if ok else 1
            print("%-4d %-38s %-9s stretch_rest=%s loose=%s mats=%s%s" % (
                h["idx"], h["name"], "OK" if ok else "FAILED", chk.get("stretch_rest"), chk.get("loose_limbs"),
                chk.get("materials"), "" if chk.get("skeleton_ok") else "  SKELETON " + str(chk.get("skeleton_bones"))))
        print("%d character(s) failed the contract" % bad)
        return 1 if bad else 0
    except (OSError, ValueError, O.Missing) as e:
        print("refused: %s" % e)
        return 2


if __name__ == "__main__":
    sys.exit(main())


# ------------------------------------------------------------------------------ RESEARCH NOTE
# An adapter for another game has to answer three questions, and nothing else. Fill a spec like this:
#
#   {"format": "blackwing_universal_character/1", "name": "...", "slug": "...",
#    "source": {"kind": "<game>", "parts": ["/path/to/model.file", ...]},
#    "skeleton": "bo7_human", "maps": ["zm_sat_firefly"]}
#
#   1. WHERE is the mesh, and in what format? A reader that gives (positions, normals, uvs, triangles, together with a
#      bone index and 4 weights per vertex). BO3's is `read_bin`/`bo3_fetch` in own_character.py.
#   2. WHERE are its textures? One colour map per material at least. Anything the source lacks (normal, gloss, AO)
#      is written as a flat of the same size -- the linker refuses a mismatched size, and a missing normal map cannot
#      be invented.
#   3. WHICH skeleton, and how does it map to BO7's 81 bones? `bo3_character_to_ff.retarget` does BO3 -> BO7 by name
#      and by nearest-parent fallback. A source with different bone names needs its own name map; a source whose
#      proportions are far from human will show up as a high `stretch_rest` and must be refused, not shipped.
#
# If those three are answered, `convert` + `pack` + `verify` work unchanged: that is the whole contract.
