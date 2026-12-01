"""weapon_bundle.py - standalone weapon-bundle manifest contract + validator.

Source-game-neutral: it validates a normalized weapon-bundle manifest
(model, material/texture, animation, attachment and stats metadata + relative
asset paths) and reports missing files or prerequisites. It does NOT convert
meshes/animations/audio, does NOT edit bo7_gun.py or any BO3/BO7 asset, and
does NOT claim plug-and-play conversion across arbitrary source games.

Usage (py -3.12):
    py -3.12 weapon_bundle.py init          <out.json>   # emit a starter manifest
    py -3.12 weapon_bundle.py validate      <manifest.json> [--asset-root <dir>]

Exit code 0 = valid. Non-zero = missing/invalid fields; see printed lines.
"""
import argparse, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))

# Every top-level key the manifest must carry.
REQUIRED_TOP = ["schema", "weapon", "provenance", "source", "target", "assets", "stats", "annotations"]

# weapon.* fields that must be present and non-empty.
REQUIRED_WEAPON = ["name", "class", "group", "rarity"]

# stats.* fields that must be present (values may be null = "not supported by this adapter").
REQUIRED_STATS = ["damage", "rof", "mag", "reload", "ads", "move", "pellets", "spread", "recoil", "alt_fire"]

# assets.* sections that must exist (each may be empty = adapter has none of that kind).
REQUIRED_ASSET_SECTIONS = ["model", "material", "animation", "attachment", "sound", "image"]

# Per-asset-entry required fields.
REQUIRED_ASSET_FIELDS = ["path", "kind"]

STATS_NUMERIC = ["damage", "rof", "mag", "reload", "ads", "move", "spread", "recoil"]
STATS_INT = ["pellets"]
STATS_BOOL = ["alt_fire"]

VALID_CLASSES = ["pi", "sm", "ar", "lm", "sh", "sn", "dm", "me", "eq", "ww"]
VALID_GROUPS = ["sw", "ww", "hol", "cl1", "cl2", "saber", "bo7", "equip"]
VALID_RARITY = [0, 1, 2, 3, 4, 5]
VALID_SCHEMA = "weapon_bundle.v1"


def fail(lines, msg):
    lines.append("FAIL: " + msg)


def warn(lines, msg):
    lines.append("WARN: " + msg)


def info(lines, msg):
    lines.append("INFO: " + msg)


def load_json(path, lines):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError) as e:
        fail(lines, "cannot read manifest %s: %s" % (path, e))
        return None


def check_top_level(m, lines):
    for k in REQUIRED_TOP:
        if k not in m:
            fail(lines, "missing top-level key '%s'" % k)
        elif m[k] is None:
            fail(lines, "top-level key '%s' is null" % k)


def check_weapon(m, lines):
    w = m.get("weapon") or {}
    for k in REQUIRED_WEAPON:
        if k not in w or w[k] in (None, ""):
            fail(lines, "weapon.%s is missing or empty" % k)
    cls = w.get("class")
    if cls is not None and cls not in VALID_CLASSES:
        fail(lines, "weapon.class '%s' not in %s" % (cls, VALID_CLASSES))
    grp = w.get("group")
    if grp is not None and grp not in VALID_GROUPS:
        fail(lines, "weapon.group '%s' not in %s" % (grp, VALID_GROUPS))
    rar = w.get("rarity")
    if rar is not None and rar not in VALID_RARITY:
        fail(lines, "weapon.rarity %r not in %s" % (rar, VALID_RARITY))


def check_stats(m, lines):
    s = m.get("stats") or {}
    for k in REQUIRED_STATS:
        if k not in s:
            fail(lines, "stats.%s is missing" % k)
    for k in STATS_NUMERIC:
        v = s.get(k)
        if v is not None and not isinstance(v, (int, float)):
            fail(lines, "stats.%s must be numeric, got %r" % (k, v))
    for k in STATS_INT:
        v = s.get(k)
        if v is not None and not isinstance(v, int):
            fail(lines, "stats.%s must be int, got %r" % (k, v))
    for k in STATS_BOOL:
        v = s.get(k)
        if v is not None and not isinstance(v, bool):
            fail(lines, "stats.%s must be bool, got %r" % (k, v))


def check_assets(m, lines, asset_root):
    a = m.get("assets") or {}
    for sec in REQUIRED_ASSET_SECTIONS:
        if sec not in a:
            fail(lines, "assets.%s section is missing" % sec)
    for sec in REQUIRED_ASSET_SECTIONS:
        entries = a.get(sec) or []
        if not isinstance(entries, list):
            fail(lines, "assets.%s must be a list" % sec)
            continue
        for i, e in enumerate(entries):
            if not isinstance(e, dict):
                fail(lines, "assets.%s[%d] is not an object" % (sec, i))
                continue
            for f in REQUIRED_ASSET_FIELDS:
                if f not in e or e[f] in (None, ""):
                    fail(lines, "assets.%s[%d].%s missing or empty" % (sec, i, f))
            p = e.get("path")
            if p and asset_root:
                full = os.path.join(asset_root, p)
                if not os.path.isfile(full):
                    warn(lines, "assets.%s[%d].path '%s' not found under --asset-root" % (sec, i, p))
            kind = e.get("kind")
            if kind is not None and kind not in ("mesh", "anim", "material", "texture", "image",
                                                   "sound", "attachment", "socket", "other"):
                warn(lines, "assets.%s[%d].kind '%s' is not a recognized kind" % (sec, i, kind))


def check_provenance(m, lines):
    p = m.get("provenance") or {}
    for k in ("source_game", "source_format", "adapter", "adapter_version"):
        if k not in p or p[k] in (None, ""):
            fail(lines, "provenance.%s missing or empty" % k)


def check_target(m, lines):
    t = m.get("target") or {}
    if "rig" not in t or t["rig"] in (None, ""):
        fail(lines, "target.rig missing or empty")
    if "anim_profile" not in t or t["anim_profile"] in (None, ""):
        fail(lines, "target.anim_profile missing or empty")


def validate(path, asset_root=None):
    lines = []
    m = load_json(path, lines)
    if m is None:
        return False, lines
    if m.get("schema") != VALID_SCHEMA:
        fail(lines, "schema must be '%s', got %r" % (VALID_SCHEMA, m.get("schema")))
    check_top_level(m, lines)
    check_weapon(m, lines)
    check_stats(m, lines)
    check_assets(m, lines, asset_root)
    check_provenance(m, lines)
    check_target(m, lines)
    for line in lines:
        print(line)
    return not any(l.startswith("FAIL:") for l in lines), lines


def init(out_path):
    starter = {
        "schema": VALID_SCHEMA,
        "weapon": {
            "name": "Example Blaster",
            "class": "pi",
            "group": "sw",
            "rarity": 3,
            "our_name": "DL-44",
            "pap_name": "DL-44 (Upgraded)",
            "bo7_stem": "sat_pi_timir",
            "feel": "semi-auto blaster pistol",
            "confidence": 2
        },
        "provenance": {
            "source_game": "Star Wars Battlefront II (2005)",
            "source_format": "CAST",
            "adapter": "cast_adapter.v1",
            "adapter_version": "0.1.0",
            "notes": "reuses BO7 sat_pi_timir stem; no new BO7 model"
        },
        "source": {
            "rig": "bo3_humanoid",
            "socket_set": "weapon_socket_set_v1",
            "up_axis": "Z",
            "units": "inches",
            "files": []
        },
        "target": {
            "rig": "bo7_humanoid",
            "anim_profile": "bo7_weapon_anims_v1",
            "retarget_required": True,
            "attachment_slots": [
                {"name": "muzzle", "socket": "tag_weapon_muzzle", "kind": "fx"},
                {"name": "flashlight", "socket": "tag_weapon_flashlight", "kind": "attachment"}
            ],
            "unsupported": []
        },
        "assets": {
            "model": [{"path": "models/example_blaster.cast", "kind": "mesh"}],
            "material": [{"path": "materials/example_blaster.mat", "kind": "material"}],
            "texture": [{"path": "textures/example_blaster_albedo.png", "kind": "texture"}],
            "animation": [{"path": "anims/example_blaster_idle.anim", "kind": "anim"}],
            "attachment": [{"path": "attachments/example_blaster_barrel.slot", "kind": "attachment"}],
            "sound": [{"path": "sounds/example_blaster_fire.ogg", "kind": "sound"}],
            "image": [{"path": "images/example_blaster_icon.png", "kind": "image"}]
        },
        "stats": {
            "damage": 45,
            "rof": 6.0,
            "mag": 12,
            "reload": 2.0,
            "ads": 0.25,
            "move": 0.95,
            "pellets": 1,
            "spread": 2.0,
            "recoil": 4.0,
            "alt_fire": False
        },
        "annotations": {
            "effect": "burn",
            "effect_args": {"burns_for": 30, "total_damage_pct": 25},
            "wall_cost": 500,
            "box_sw": 1,
            "box_hv": 0,
            "notes": "name-only mapping; BO7 stem proven_give=true"
        }
    }
    os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(starter, fh, indent=2)
        fh.write("\n")
    print("wrote starter manifest to %s" % out_path)


def main():
    ap = argparse.ArgumentParser(description="weapon-bundle manifest contract + validator")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_init = sub.add_parser("init", help="emit a starter manifest JSON")
    p_init.add_argument("out", help="output manifest path")
    p_val = sub.add_parser("validate", help="validate a manifest JSON")
    p_val.add_argument("manifest", help="manifest path to validate")
    p_val.add_argument("--asset-root", default=None, help="root to resolve relative asset paths against")
    a = ap.parse_args()
    if a.cmd == "init":
        init(a.out)
        return 0
    ok, _ = validate(a.manifest, a.asset_root)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
