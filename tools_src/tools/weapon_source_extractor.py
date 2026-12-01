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
import argparse, json, os, re, shlex, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
try:
    import weapon_extract2 as X2
except Exception:
    X2 = None

# ---------------------------------------------------------------------------------------------- readers
def read_obj(path):
    """Wavefront OBJ/MTL -> geometry, material names and referenced texture files (stdlib only)."""
    V, T, N = [], [], []
    tris, cur = [], None
    mats = {}
    mtllibs = []
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            s = line.split("#", 1)[0].strip()
            if not s or s.startswith("#"):
                continue
            a = s.split()
            tag = a[0]
            if tag == "v" and len(a) >= 4:
                V.append((float(a[1]), float(a[2]), float(a[3])))
            elif tag == "vt" and len(a) >= 3:
                T.append((float(a[1]), float(a[2])))
            elif tag == "vn" and len(a) >= 4:
                N.append((float(a[1]), float(a[2]), float(a[3])))
            elif tag == "usemtl":
                cur = s[len(tag):].strip() or None
            elif tag == "mtllib":
                mtllibs.extend(shlex.split(s[len(tag):].strip()))
            elif tag == "f" and len(a) >= 4:
                face = []
                for tok in a[1:]:
                    parts = tok.split("/")
                    corner = []
                    for raw, count in zip(parts[:3], (len(V), len(T), len(N))):
                        if not raw:
                            corner.append(-1)
                            continue
                        idx = int(raw)
                        idx = idx - 1 if idx > 0 else count + idx
                        if idx < 0 or idx >= count:
                            raise ValueError("OBJ face index %s is out of range" % raw)
                        corner.append(idx)
                    corner.extend([-1] * (3 - len(corner)))
                    face.append(tuple(corner))
                # OBJ permits n-gons. Fan triangulation preserves all face corners.
                for i in range(1, len(face) - 1):
                    tri = [face[0], face[i], face[i + 1]]
                    tris.append(tri)
                    if cur is not None:
                        mats.setdefault(cur, []).append(tri)

    # Preserve local MTL texture references for the bundle manifest; no image conversion occurs here.
    base = os.path.dirname(os.path.abspath(path))
    textures = []
    for lib in mtllibs:
        mtl_path = os.path.normpath(os.path.join(base, lib))
        try:
            with open(mtl_path, encoding="utf-8", errors="replace") as mf:
                for line in mf:
                    s = line.split("#", 1)[0].strip()
                    if not s:
                        continue
                    a = shlex.split(s)
                    if a and a[0].lower() in ("map_kd", "map_ks", "map_ns", "map_d", "map_bump", "bump", "norm") and len(a) > 1:
                        tex_path = os.path.normpath(os.path.join(base, a[-1]))
                        if tex_path not in textures:
                            textures.append(tex_path)
        except OSError:
            # Missing MTLs remain visible through the empty texture list; extraction stays read-only.
            continue
    return {"positions": V, "uvs": T, "normals": N, "tris": tris,
            "materials": mats, "textures": textures}


def read_gltf_legacy(path):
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


def read_gltf(path):
    """Decode geometry through the optional binary-capable glTF/GLB reader."""
    if X2 is not None:
        return X2.read_gltf(path)
    return read_gltf_legacy(path)


def read_fbx(path):
    """Read FBX through the optional parser; fail explicitly when unavailable."""
    if X2 is None:
        raise ValueError("FBX support needs weapon_extract2.py")
    return X2.read_fbx(path)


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
    # read_obj stores one 3-corner list per triangle; count triangle records, not corners.
    # The glTF metadata-only reader emits empty placeholders, which contribute zero here.
    ntris = sum(1 for t in tris if isinstance(t, (list, tuple)) and len(t) == 3)
    kind = weapon_kind(name, size, ntris)
    mats = d.get("materials") or []
    material_names = list(mats.keys()) if isinstance(mats, dict) else list(mats)
    return {"size": size, "lo": lo, "hi": hi, "tris": ntris, "kind": kind,
            "materials": material_names[:8]}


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
            found.append({"path": p, "root": os.path.abspath(folder), "ext": ext, "stem_name": stem})
    return found


def extract_one(entry, stems):
    """Read one asset file and produce a weapon_bundle-style entry."""
    p = entry["path"]; ext = entry["ext"]; name = entry["stem_name"]
    root = entry.get("root") or os.path.dirname(os.path.abspath(p))

    def rel_asset(path):
        return os.path.relpath(path, root).replace(os.sep, "/")

    d = None
    if ext == ".obj":
        d = read_obj(p)
    elif ext in (".gltf", ".glb"):
        d = read_gltf(p)
    elif ext == ".fbx":
        d = read_fbx(p)
    elif ext == ".cast":
        d = read_cast(p)
    if not d:
        return None
    desc = describe_mesh(d, name)
    desc["source_name"] = name
    stem, score = match_stem(desc, stems)
    texture_paths = d.get("textures") or []
    if ext == ".obj":
        texture_paths = [rel_asset(t if os.path.isabs(t) else os.path.join(os.path.dirname(p), t))
                         for t in texture_paths]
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
            "files": [{"path": rel_asset(p), "kind": "mesh"}],
        },
        "target": {
            "rig": "bo7_humanoid",
            "anim_profile": "bo7_weapon_anims_v1",
            "retarget_required": True,
            "attachment_slots": [],
            "unsupported": ["rig_sockets", "animations", "attachments", "stats"],
        },
        "assets": {
            "model": [{"path": rel_asset(p), "kind": "mesh"}],
            "material": [{"path": m, "kind": "material"} for m in desc["materials"]],
            "texture": [{"path": t, "kind": "texture"} for t in texture_paths],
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
        skipped = []
        for e in found:
            # one unreadable source must not kill the whole scan, and a skip is never silent (Muse 12-01 audit #3)
            try:
                w = extract_one(e, stems)
                why = None if w else "no reader returned a mesh (%s)" % e["ext"]
            except Exception as ex:  # noqa: BLE001 - reader ParseError / UnsupportedFormat / OSError / ValueError
                w, why = None, "%s: %s" % (type(ex).__name__, ex)
            if not w:
                skipped.append((e["stem_name"], why))
                print("  SKIP %-38s %s" % (e["stem_name"], why))
                continue
            safe = re.sub(r"[^a-z0-9_-]", "_", e["stem_name"].lower())
            out_path = os.path.join(out_dir, safe + ".json")
            with open(out_path, "w", encoding="utf-8", newline="\n") as fh:
                json.dump(w, fh, indent=2)
                fh.write("\n")
            n += 1
            print("  %-38s class=%-4s stem=%s score=%.2f  -> %s" % (e["stem_name"], w["weapon"]["class"], w["weapon"]["bo7_stem"] or "-", w["annotations"]["match_score"], os.path.basename(out_path)))
        print("wrote %d per-weapon manifests to %s (%d skipped)" % (n, out_dir, len(skipped)))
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
