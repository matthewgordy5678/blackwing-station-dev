"""GDT dependency reader (read-only). Parses Mod Tools .gdt files into entries
{name, gdf, props}, then for zombie characters follows: character -> body/hat/head/gore parts ->
xmodel entries -> materials -> image names, and checks whether each image exists in model_export.
Writes data/asset_recovery/zombie_gdt_dependencies.json. Names only; nothing copied/exported."""
import json, os, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).parent))
from bw_storage_guard import check  # noqa: E402
MT = "D:/SteamLibrary/steamapps/common/Call of Duty Black Ops III 455130/model_export"
ENTRY = re.compile(r'^\t"([^"]+)" \( "([^"]+)" \)\s*\n\t\{\n(.*?)\n\t\}', re.S | re.M)
PROP = re.compile(r'^\t\t"([^"]+)" "([^"]*)"', re.M)
IMG_KEYS = ("colorMap", "normalMap", "specColorMap", "glossMap", "detailMap", "occlusionMap", "aoMap", "emissiveMap", "cosinePowerMap")


def parse(path):
    t = open(path, encoding="utf8", errors="ignore").read()
    return {m.group(1): {"gdf": m.group(2), "p": dict(PROP.findall(m.group(3)))} for m in ENTRY.finditer(t)}


def main():
    ok, rep = check(str(ROOT / "data/asset_recovery"), 5 * 2**20)
    if not ok:
        sys.exit(rep["why"])
    ents = {}
    for f in ("t7_characters_zombie.gdt", "cod7_zombie_characters.gdt", "characters_zombies.gdt", "t7_characters_zombie_dlc3.gdt"):
        p = os.path.join(MT, f)
        if os.path.exists(p):
            for k, v in parse(p).items():
                ents.setdefault(k, dict(v, src=f))
    imgs = set()
    for r, _, fs in os.walk(MT):
        for f in fs:
            if f.lower().endswith((".tif", ".tiff", ".png")):
                imgs.add(os.path.splitext(f.lower())[0])
    gdf = {}
    for v in ents.values():
        gdf[v["gdf"]] = gdf.get(v["gdf"], 0) + 1
    chars = {k: v for k, v in ents.items() if v["gdf"] == "character.gdf"}
    out = {}
    for name, c in chars.items():
        p = c["p"]
        parts = {k: v for k, v in p.items() if v and re.search(r"^(body|hat|head|headAlias|legDmg\d|torsoDmg\d|armDmg\d|gibDef|gear|misc\d|fxDef)$", k) and not k.endswith("Alias") or k in ("headAlias",) and v}
        resolved = {}
        for k, v in parts.items():
            e = ents.get(v)
            if not e:
                resolved[k] = {"entry": v, "found": False}
                continue
            # material link is by naming convention mtl_<xmodel name> (the xmodel entry lists no material)
            mats = [m for m in (("mtl_" + v), ("mtl_" + re.sub(r"_g_\w+$", "", v))) if m in ents and ents[m]["gdf"] == "material.gdf"]
            mats = list(dict.fromkeys(mats))
            ims = []
            for m in mats:
                for kk in IMG_KEYS + ("occMap", "alphaRevealMap"):
                    im = ents[m]["p"].get(kk)
                    if im and not im.startswith("$"):
                        ie = ents.get(im)
                        base = (ie or {}).get("p", {}).get("baseImage", "")
                        path = os.path.join(os.path.dirname(MT), base.replace("\\\\", "/").replace("\\", "/")) if base else ""
                        ims.append((m, kk, im, bool(path) and os.path.exists(path)))
            resolved[k] = {"entry": v, "found": True, "gdf": e["gdf"], "materials": mats,
                           "images": [{"material": a, "slot": b, "image": c2, "exists": d} for a, b, c2, d in ims]}
        n_img = sum(len(r.get("images", [])) for r in resolved.values())
        n_ok = sum(1 for r in resolved.values() for i in r.get("images", []) if i["exists"])
        out[name] = {"src": c["src"], "parts": resolved, "images_total": n_img, "images_found": n_ok}
    res = {"level": "offline GDT text parse; names only", "gdf_counts": gdf, "characters": len(chars),
           "model_export_image_stems": len(imgs), "chars": out}
    (ROOT / "data/asset_recovery/zombie_gdt_dependencies.json").write_text(json.dumps(res, indent=1), encoding="utf8")
    print("gdf:", gdf)
    for n, o in list(out.items())[:40]:
        print(n, "parts", len(o["parts"]), "found", sum(1 for p in o["parts"].values() if p["found"]), "images", o["images_found"], "/", o["images_total"])


if __name__ == "__main__":
    main()
