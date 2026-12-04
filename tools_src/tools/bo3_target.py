r"""bo3_target.py - shared bits for the "Target: BO7 / BO3" switch of the HUD, Sound and Weapon makers (12-01,
claude-bo3-hud-snd-wpn). BO7 output of every tool is unchanged; BO3 output is written OFFLINE to staging only:

    D:\zm_bo7_staging\bo3_export\hud\      tools\hud_bo3_export.py     (BO3 LUI Lua widget + image GDT + zone lines)
    D:\zm_bo7_staging\bo3_export\sound\    tools\sound_bo3_export.py   (BO3 alias .csv + .szc entry + sound_assets)
    D:\zm_bo7_staging\bo3_export\weapons\  tools\weapon_bo3_export.py  (zm_<map>_weapons.csv + wall-buy prefab)

Never runs the BO3 linker / Radiant, never writes into the owner's BO3 project or usermaps, never touches Kronos.
The out folder can be moved with the environment variable BW_BO3_EXPORT_OUT (tests use a temp folder).
"""
import datetime
import json
import os
import shutil

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
DATA = os.path.join(REPO, "data", "bo3_export")
TARGETS = ("BO7", "BO3")
DEFAULT_OUT = r"D:\zm_bo7_staging\bo3_export"


def out_root():
    return os.environ.get("BW_BO3_EXPORT_OUT") or DEFAULT_OUT


def out_dir(kind, clean=True):
    """<out root>\\<kind>; clean = empty it first (only ever inside the staging out root)"""
    root = os.path.abspath(out_root())
    d = os.path.abspath(os.path.join(root, kind))
    if d == root or os.path.commonpath([root, d]) != root:
        raise RuntimeError("refusing to write outside the export root: " + d)
    if clean and os.path.isdir(d):
        shutil.rmtree(d)
    os.makedirs(d, exist_ok=True)
    return d


def bo3_project():
    """the owner's BO3 mod folder (READ ONLY: used for templates / name lists, never written)"""
    try:
        import bw_paths
        p = bw_paths.bo3_project()
        if p:
            return p
    except Exception:
        pass
    return os.environ.get("BW_BO3_PROJECT") or os.path.join(os.path.expanduser("~"), "Desktop", "zm_battlefront_outbreak",
                                                            "zm_battlefront_outbreak")


def write_text(path, text, crlf=False):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\r\n" if crlf else "\n") as fh:
        fh.write(text)
    return path


def write_json(path, obj):
    return write_text(path, json.dumps(obj, indent=2, ensure_ascii=False) + "\n")


def stamp():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M")


# ---------------------------------------------------------------- GDT (image + 2d material, cloned from the owner's)
def _gdt_templates():
    p = os.path.join(DATA, "ui_image_template.gdt")
    with open(p, encoding="utf-8") as fh:
        text = fh.read()
    body = "\n".join(l for l in text.splitlines() if not l.startswith("//"))
    i = body.index('"{MATERIAL}" ( "material.gdf" )')
    i = body.rfind("\n", 0, i) + 1
    return body[:i].rstrip("\n"), body[i:].rstrip("\n")


def ui_image_gdt(entries):
    """entries [(material_name, png_path_relative_to_the_BO3_root)] -> full .gdt text. Each gets one image
    i_<material> and one 2d material <material> (the owner's own i_zm_outbreak_bp_jugg / zm_outbreak_bp_jugg pair
    with only the names and the PNG path changed)."""
    img_t, mat_t = _gdt_templates()
    parts = ["{"]
    for mat, png in entries:
        img = "i_" + mat
        parts.append(img_t.replace("{IMAGE}", img).replace("{PNG}", png.replace("/", "\\")))
        parts.append(mat_t.replace("{MATERIAL}", mat).replace("{IMAGE}", img))
    parts.append("}")
    return "\n".join(parts) + "\n"


def readme(title, lines):
    return "\n".join([title, "=" * len(title), "Made %s by the Blackwing tools (Target: BO3). Offline only: nothing here was"
                      " linked or tested in BO3 yet." % stamp(), ""] + list(lines)) + "\n"
