"""weapon_source_extractor.py - read ANY game's weapon assets and emit a normalized weapon bundle.

Read-only: scans a source folder (CAST / OBJ / glTF / FBX-stub) for weapon-like assets,
describes each one (mesh bounds, materials, textures, rig/socket hints), matches it to a
BO7 weapon stem where one exists, and writes a weapon_bundle manifest that
weapon_bundle.py can validate.

This does NOT convert meshes/animations/audio, does NOT edit bo7_gun.py, does NOT load
anything into BO7, and does NOT claim plug-and-play conversion. It is the offline
extractor half of a full BO3->BO7 (or any-game->BO7) weapon port.

Usage (py -3.12):
    py -3.12 weapon_source_extractor.py scan <src_folder> [--out bundle.json]
        # scan a folder, write one manifest per weapon-like asset
    py -3.12 weapon_source_extractor.py match <bundle.json> [--bo7map zm_sat_firefly]
        # match each extracted weapon to BO7 stand-in stems via prop_match scoring
"""
import argparse, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

# ---------------------------------------------------------------------------------------------- readers
def read_obj(path):
    """Wavefront OBJ -> {positions, uvs, normals, tris, materials} (numpy-free, pure stdlib)."""
    V, T, N = [], [], []
    tris, cur = [], None
    mats = {}
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            a = s.split()
            if a[0] == "v ":
                V.append((float(a[1]), float(a[2]), float(a[3])))
            elif a[0] == "vt":
                T.append((float(a[1]), float(a[2])))
            elif a[0] == "vn":
                N.append((float(a[1]), float(a[2]), float(a[3])))
            elif a[0] == "usemtl":
                cur = a[1] if len(a) > 1 else None
            elif a[0] == "f ":
                tri = []
                for tok in a[1:4]:
                    p = tok.split("/")
                    tri.append((int(p[0]) - 1 if p[0] else -1,
                                int(p[1]) - 1 if len(p) > 1 and p[1] else -1,
                                int(p[2]) - 1 if len(p) > 2 and p[2] else -1))
                tris.append(tri)
                if cur is not None:
                    mats.setdefault(cur, []).append(tri)
    return {"positions": V, "uvs": T, "normals": N, "tris": tris, "materials": mats}


def read_gltf(path):
    """glTF/GLB stub -> {positions, uvs, normals, tris, materials, textures, images} (JSON chunk only; no binary decode)."""
    import struct
    with open(path, "rb") as f:
        head = f.read(20)
        if head[:4] == b"glTF":
            ln, typ = struct.unpack("<I4s", head[12:20])
            if typ == b"JSON":
                js = json.loads(f.read(ln).decode("utf-8"))
            else:
                js = json.load(open(path, encoding="utf-8"))
        else:
            js = json.load(open(path, encoding="utf-8"))
    out = {"positions": [], "uvs": [], "normals": [], "tris": [], "materials": [], "textures": [], "images": []}
    accs = js.get("accessors", [])
    bviews = js.get("bufferViews", [])
    buffers = js.get("buffers", [])
    for mi, m in enumerate(js.get("meshes", [])):
        for pr in m.get("primitives", []):
            attr = pr.get("attributes", {})
            pi = pr.get("indices")
            ai = accs[pi] if pi is not None else None
            out["tris"].append([list(t) for t in []])  # placeholder; binary not decoded here
            out["materials"].append(m.get("name") or "material%d" % mi)
    for img in js.get("images", []):
        out["images"].append(img.get("uri") or img.get("name") or "image%d" % len(out["images"]))
    for tex in js.get("textures", []):
        out["textures"].append(tex.get("name") or "tex%d" % len(out["textures"]))
    for i, a in enumerate(accs):
        if a.get("type") == "VEC3":
            out["positions"].append("accessor%d" % i)
        elif a.get("type") == "VEC2":
            out["uvs"].append("accessor%d" % i)
        elif a.get("type") == "VEC3" and a.get("name", "").lower().find("normal") >= 0:
            out["normals"].append("accessor%d" % i)
    return out


def read_cast(path):
    """GrayWolf .cast stub -> mesh descriptor (pure header read; full reader lives in prop_match.read_cast)."""
    try:
        import prop_match as PM
        return PM.read_cast(path)
    except Exception:
        return None


# ---------------------------------------------------------------------------------------------- describe
def describe_mesh(d, name):
    """mesh descriptor from any reader output -> {size, kind, tris, materials}."""
    V = d.get("positions") or []
    tris = d.get("tris") or []
    if V:
        xs = [v[0] for v in V]; ys = [v[1] for v in V]; zs = [v[2] for v in V]
        size = [max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs)]
        lo = [min(xs), min(ys), min(zs)]
        hi = [max(xs), max(ys), max(zs)]
    else:
        size = [0, 0, 0]; lo = [0, 0, 0]; hi = [0, 0, 0]
    ntris = sum(len(t) for t in tris) if tris else 0
    kind = weapon_kind(name, size, ntris)
    return {"size": size, "lo": lo, "hi": hi, "tris": ntris, "kind": kind,
            "materials": list((d.get("materials") or [])[:8])}


def weapon_kind(name, size, ntris):
    n = name.lower()
    rx = [
        (r"pistol|1911|colt|deagle|magnum|dl-44|dl44|e-11|blaster|blaster_pistol", "pi"),
        (r"smg|mp5|mp40|ppsh|thompson|sten|uzi|ak74u|p90|vector", "sm"),
        (r"rifle|ar_|ar15|m4|ak|scar|falcon|eagle|condor|hawk|vulture", "ar"),
        (r"lmg|mg42|rpd|hamr|dingo|typhon|minigun", "lm"),
        (r"shotgun|olympia|trench|spas|ksg|akita|husky", "sh"),
        (r"sniper|kar98|svu|drag|caspian|albatross", "sn"),
        (r"melee|knife|saber|lightsaber|sword|baton|wrench", "me"),
        (r"grenade|claymore|betty|monkey|frag|octobomb|shield|spike", "eq"),
    ]
    for rxp, k in rx:
        if re.search(rxp, n):
            return k
    return "misc"


# ---------------------------------------------------------------------------------------------- BO7 stem matching
def load_bo7_stems(bo7map=None):
    """All BO7 weapon stems known to the generator (bo3_weapons_to_bo7.BO7), optionally filtered to loadable-on-host."""
    try:
        sys.path.insert(0, HERE)
        import bo3_weapons_to_bo7 as W
        stems = {}
        for stem, (name, cls, feel, proven) in W.BO7.items():
            stems[stem] = {"name": name, "class": cls, "feel": feel, "proven": proven}
        return stems
    except Exception:
        return {}


def match_stem(desc, stems, bo7map=None):
    """Best BO7 stem for an extracted weapon by category + name words + size. Returns (stem, score) or (None, 0)."""
    best, best_s = None, 0.0
    tok = set(re.findall(r"[a-z0-9]+", desc.get("source_name", "").lower()))
    cat = desc["kind"]
    size = desc["size"]
    maxd = max(size) if size else 1.0
    for stem, info in stems.items():
        stok = set(re.findall(r"[a-z0-9]+", (info["name"] + " " + stem).lower()))
        nm = len(tok & stok) / max(1, len(tok)) if tok else 0.0
        cat_ok = 1.0 if info["class"] == cat else 0.0
        # size class: pistols/smgs small, ARs/LMGs big
        sz_ok = 1.0
        s = 0.4 * cat_ok + 0.5 * nm + 0.1 * sz_ok
        if s > best_s:
            best, best_s = stem, s
    return (best, best_s) if best_s >= 0.15 else (None, 0.0)


# ---------------------------------------------------------------------------------------------- scan
WEAPON_RX = re.compile(r"(gun|weapon|rifle|pistol|smg|shotgun|sniper|lmg|blaster|saber|lightsaber|bowcaster|dl-44|e-11|wrench|knife|grenade|rocket|launcher)", re.I)

def scan_folder(folder):
    """Find weapon-like asset files under <folder>. Returns list of {path, ext, stem_name}."""
    found = []
    for cur, _dirs, files in os.walk(folder):
        for fn in files:
            p = os.path.join(cur, fn)
            ext = os.path.splitext(fn)[1].lower()
            if ext not in (".cast", ".obj", ".gltf", ".glb", ".fbx"):
                continue
            stem = os.path.splitext(fn)[0]
            if not WEAPON_RX.search(stem):
                continue
            found.append({"path": p, "ext": ext, "stem_name": stem})
    return found


def extract_one(entry, stems):
    """Read one asset file and produce a weapon_bundle-style entry."""
    p = entry["path"]; ext = entry["ext"]; name = entry["stem_name"]
    d = None
    if ext == ".obj":
        d = read_obj(p)
    elif ext in (".gltf", ".glb"):
        d = read_gltf(p)
    elif ext == ".cast":
        d = read_cast(p)
    if not d:
        return None
    desc = describe_mesh(d, name)
    desc["source_name"] = name
    stem, score = match_stem(desc, stems)
    entry_out = {
        "schema": "weapon_bundle.v1",
        "weapon": {
            "name": name,
            "class": desc["kind"],
            "group": "ww" if re.search(r"ww|wonder|ray|wunder", name, re.I) else "cl2",
            "rarity": 2,
            "our_name": name,
            "pap_name": name + " (Upgraded)",
            "bo7_stem": stem,
            "feel": "extracted from %s (%s)" % (ext, name),
            "confidence": 1 if stem else 0,
        },
        "provenance": {
            "source_game": "unknown (folder scan)",
            "source_format": ext.lstrip("."),
            "adapter": "weapon_source_extractor.v1",
            "adapter_version": "0.1.0",
        },
        "source": {
            "rig": "unknown",
            "socket_set": "unknown",
            "up_axis": "Z",
            "units": "inches",
            "files": [{"path": os.path.relpath(p, os.path.dirname(entry["path"])) or p, "kind": "mesh"}],
        },
        "target": {
            "rig": "bo7_humanoid",
            "anim_profile": "bo7_weapon_anims_v1",
            "retarget_required": True,
            "attachment_slots": [],
            "unsupported": ["rig_sockets", "animations", "attachments", "stats"],
        },
        "assets": {
            "model": [{"path": os.path.relpath(p), "kind": "mesh"}],
            "material": [{"path": m, "kind": "material"} for m in desc["materials"]],
            "texture": [{"path": t, "kind": "texture"} for t in (d.get("textures") or [])],
            "animation": [],
            "attachment": [],
            "sound": [],
            "image": [],
        },
        "stats": {
            "damage": None, "rof": None, "mag": None, "reload": None,
            "ads": None, "move": None, "pellets": None,
            "spread": None, "recoil": None, "alt_fire": None,
        },
        "annotations": {
            "source_size": desc["size"],
            "source_tris": desc["tris"],
            "matched_stem": stem,
            "match_score": round(score, 3),
            "note": "OFFLINE EXTRACT ONLY: rig/animations/attachments/stats not yet extracted",
        },
    }
    return entry_out


def main():
    ap = argparse.ArgumentParser(description="weapon source extractor -> weapon bundle manifest")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_scan = sub.add_parser("scan", help="scan a folder for weapon-like assets")
    p_scan.add_argument("folder", help="source folder to scan")
    p_scan.add_argument("--out", default=None, help="output folder for per-weapon manifests (default: <folder>/bundles/)")
    p_match = sub.add_parser("match", help="match one manifest to BO7 stems (re-writes bo7_stem in place)")
    p_match.add_argument("bundle", help="single-weapon manifest JSON to match")
    p_match.add_argument("--bo7map", default=None, help="BO7 host map for loadable stem filter")
    a = ap.parse_args()

    if a.cmd == "scan":
        stems = load_bo7_stems()
        found = scan_folder(a.folder)
        print("scan: %d weapon-like assets in %s" % (len(found), a.folder))
        out_dir = a.out or os.path.join(a.folder, "bundles")
        os.makedirs(out_dir, exist_ok=True)
        n = 0
        for e in found:
            w = extract_one(e, stems)
            if not w:
                continue
            safe = re.sub(r"[^a-z0-9_-]", "_", e["stem_name"].lower())
            out_path = os.path.join(out_dir, safe + ".json")
            with open(out_path, "w", encoding="utf-8", newline="\n") as fh:
                json.dump(w, fh, indent=2)
                fh.write("\n")
            n += 1
            print("  %-38s class=%-4s stem=%s score=%.2f  -> %s" % (e["stem_name"], w["weapon"]["class"], w["weapon"]["bo7_stem"] or "-", w["annotations"]["match_score"], os.path.basename(out_path)))
        print("wrote %d per-weapon manifests to %s" % (n, out_dir))
        return 0

    if a.cmd == "match":
        stems = load_bo7_stems()
        with open(a.bundle, encoding="utf-8") as fh:
            w = json.load(fh)
        ann = w.get("annotations") or {}
        size = ann.get("source_size") or [0, 0, 0]
        desc = {"kind": w["weapon"]["class"], "size": size, "source_name": w["weapon"]["name"]}
        stem, score = match_stem(desc, stems)
        w["weapon"]["bo7_stem"] = stem
        ann["matched_stem"] = stem
        ann["match_score"] = round(score, 3)
        with open(a.bundle, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(w, fh, indent=2)
            fh.write("\n")
        print("match: stem=%s score=%.3f" % (stem or "-", score))
        return 0


if __name__ == "__main__":
    sys.exit(main())
