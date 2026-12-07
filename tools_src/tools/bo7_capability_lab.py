"""bo7_capability_lab.py - what can Kronos / BO7 really do with our own stuff: one list, and one match that answers the open questions.

    py -3.12 bo7_capability_lab.py report [word]        the list (also written to docs/CAPABILITY_MATRIX.md)
    py -3.12 bo7_capability_lab.py on [--risky]         next BO7 start runs the lab: test pictures in, switch on (BO7 must be closed)
    py -3.12 bo7_capability_lab.py off                  everything out again
    py -3.12 bo7_capability_lab.py learn                after the match: read the answers into the list, camo names into the Camo Maker
    py -3.12 bo7_capability_lab.py status

The list is data/capability_lab/matrix.json. States: supported | stock only | untested | failed | blocked.
"supported" + live = seen in a match. Nobody sets "live" by hand for the rows the lab answers: learn does it from the game's own answers.
--risky also lets BO7 load two more of its own files during the match. That may crash the match.
"""
import argparse
import os
import re
import sys
import time
import hashlib
import shutil
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import bo7_texture_pack as T  # noqa: E402
import camo_maker as C  # noqa: E402
import bo3_asset_port as P  # noqa: E402

MATRIX = os.path.join(P.WB, "data", "capability_lab", "matrix.json")
DOC = os.path.join(P.WB, "docs", "CAPABILITY_MATRIX.md")
STORE = os.path.join(P.KRONOS, "blackwing_caplab", "settings.json")
OUT = os.path.join(P.KRONOS, "blackwing_caplab_out", "results.json")
TEST_ROOT = os.path.join(P.WB, "data", "capability_lab", "runtime_tests")
ACTIVE_TEST = os.path.join(TEST_ROOT, "active_install.json")
TEST_BACKUPS = os.path.join(P.WB, "_backups", "capability_lab_runs")
ANTIGRAVITY_STAGE = r"D:\zm_bo7_staging\antigravity_bo7_investigation"
PACK = "fair_test_firefly"
STATES = ("supported", "stock only", "untested", "failed", "blocked")
FLAGS = ("built", "tested", "live")


def load():
    d = T.jload(MATRIX, None)
    if not isinstance(d, dict) or not isinstance(d.get("rows"), list):
        raise RuntimeError("the list is missing: " + MATRIX)
    for r in d["rows"]:
        if not isinstance(r, dict) or r.get("state") not in STATES or any(k not in r for k in ("id", "area", "what", "why", "needs") + FLAGS):
            raise RuntimeError("bad row in the list: %s" % (r.get("id") if isinstance(r, dict) else r))
    for section, keys in (("folders", ("folder", "read", "what")), ("attempts", ("way", "result", "needs"))):
        items = d.get(section)
        if not isinstance(items, list) or any(not isinstance(i, dict) or any(k not in i for k in keys) for i in items):
            raise RuntimeError("bad %s in the list: %s" % (section, MATRIX))
    return d


def markdown(d):
    o = ["# What BO7 + Kronos can do with our own stuff", "",
         "Made by `tools/bo7_capability_lab.py report` from `data/capability_lab/matrix.json`. Change that file, not this page.", "",
         "- **supported**: works with the normal Kronos. **stock only**: works, but only with things BO7 already has.",
         "- **untested**: there is a reason to think it works, nobody saw it. **failed**: we tried it and it did not work.",
         "- **blocked**: there is no supported way. The last column says what would have to exist.",
         "- built = we have a tool or script. tested = checked without the game. live = seen in a BO7 match.", ""]
    for area in dict.fromkeys(r["area"] for r in d["rows"]):
        o += ["## " + area, "", "| What | State | Built | Tested | Live | Why we say so | What is missing |", "|---|---|---|---|---|---|---|"]
        for r in d["rows"]:
            if r["area"] == area:
                o.append("| " + " | ".join([r["what"], "**%s**" % r["state"]] + ["yes" if r[k] else "no" for k in FLAGS]
                                           + [(r["why"] + (" Game said: " + r["game_said"] if r.get("game_said") else "")).replace("|", "/"),
                                              r["needs"].replace("|", "/") or "-"]) + " |")
        o.append("")
    o += ["## Folders Kronos makes, and which it reads", "", "| Folder in kronos\\Assets | Exists | Read | What for |", "|---|---|---|---|"]
    o += ["| %s | yes | %s | %s |" % (f["folder"], "**yes**" if f["read"] else "**no**", f["what"]) for f in d["folders"]]
    o += ["", "## Ways we tried to load our own 3D into BO7", "", "| Way | What happened | What would have to change |", "|---|---|---|"]
    o += ["| %s | %s | %s |" % (a["way"], a["result"], a["needs"]) for a in d["attempts"]]
    return "\n".join(o) + "\n"


def _closed(running):
    import relic_hunt_core as RH
    if RH.bo7_running() if running is None else running:
        raise RuntimeError("BO7 is running: close it first, nothing was changed")


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def _safe_target(root, relative):
    root = Path(root).resolve()
    target = (root / Path(relative)).resolve()
    try:
        target.relative_to(root)
    except ValueError as exc:
        raise RuntimeError("unsafe test destination outside Kronos: " + str(relative)) from exc
    return target


def _write_case(case_dir, case_id, title, status, targets, evidence, notes=()):
    os.makedirs(case_dir, exist_ok=True)
    manifest = {"schema": "blackwing_runtime_capability_test/1", "id": case_id, "title": title,
                "status": status, "targets": targets, "evidence": evidence, "notes": list(notes),
                "runtime_verified": False, "created_at": time.strftime("%Y-%m-%d %H:%M:%S")}
    T.jsave(os.path.join(case_dir, "test_manifest.json"), manifest)
    return manifest


def prepare_runtime_tests(staging=None, runtime_root=None):
    """Stage four isolated test packages. This does not touch Kronos or launch BO7."""
    from PIL import Image

    staging = os.path.abspath(staging or ANTIGRAVITY_STAGE)
    runtime_root = os.path.abspath(runtime_root or P.KRONOS)
    wall = os.path.join(staging, "poc_01_texture_ab", "mustafar_original_wall.png")
    camo = os.path.join(staging, "poc_B_camo_override", "bw_mustafar_lava_camo.png")
    mapents = os.path.join(staging, "poc_C_mapents_and_prestream", "zm_sat_firefly_probe.mapents")
    mapents_script = os.path.join(staging, "poc_C_mapents_and_prestream", "bw_ag_prestream_probe.gsc")
    missing = [p for p in (wall, camo, mapents, mapents_script) if not os.path.isfile(p)]
    if missing:
        raise RuntimeError("staged Antigravity test input is missing: " + ", ".join(missing))

    root = os.path.join(TEST_ROOT, "cases")
    cases = {}
    # Known positive control: this is the locally documented HUD pack path, kept separate from GfxImage.
    ui_dir = os.path.join(root, "ui_positive")
    ui_file = os.path.join(ui_dir, "payload", "Assets", "Images", "perks", "Blackwing Capability Lab",
                           "ui_icon_perks_zm_juggernaut.png")
    os.makedirs(os.path.dirname(ui_file), exist_ok=True)
    with Image.open(wall) as image:
        side = min(image.size)
        x, y = (image.width - side) // 2, (image.height - side) // 2
        image.crop((x, y, x + side, y + side)).convert("RGBA").resize((256, 256), Image.Resampling.LANCZOS).save(ui_file)
    cases["ui_positive"] = _write_case(
        ui_dir, "ui_positive", "Known UI image positive control", "ready",
        [{"source": os.path.relpath(ui_file, ui_dir).replace("\\", "/"),
          "destination": "Assets/Images/perks/Blackwing Capability Lab/ui_icon_perks_zm_juggernaut.png"}],
        "Select the Blackwing Capability Lab pack under HUD Customization > PERK ICONS; this only checks the documented 2D UI path.",
        ["Uses the original Mustafar texture as the icon stimulus; the original file is not modified.",
         "Do not count this as evidence for 3D world image replacement."])

    # A single world surface with a precomputed valid image-hash name, loaded on Mustafar's configured host.
    world_dir = os.path.join(root, "gfximage_world")
    os.makedirs(os.path.join(world_dir, "payload", "Assets", "Images"), exist_ok=True)
    target_hash, material, host = "29d6710872a34b17", "tw/base_wood_planks_splintered_burned_2sided", "zm_sat_hornet"
    name_cache = T.jload(T.NAMES, {})
    target_name = name_cache.get(target_hash)
    if not target_name or "%016x" % P.xhash(target_name) != target_hash:
        raise RuntimeError("no verified image-name preimage is cached for the selected stock wall GfxImage")
    conflicts, _count = T.other_pictures("runtime_capability_probe")
    if target_hash in conflicts:
        raise RuntimeError("the selected wall GfxImage is already replaced by another installed pack; choose a conflict-free target")
    # Confirm the candidate still resolves to a world material on the selected host from the indexed inventory.
    use_db = T.use()
    row = use_db.get("materials", {}).get(material)
    if not row or row.get("slots", {}).get("47") != "ximage_" + target_hash:
        raise RuntimeError("the selected BO7 wall material no longer matches the indexed colour image")
    image_path = os.path.join(world_dir, "payload", "Assets", "Images", target_name + ".png")
    with Image.open(wall) as image:
        image.convert("RGBA").resize((512, 512), Image.Resampling.LANCZOS).save(image_path)
    cases["gfximage_world"] = _write_case(
        world_dir, "gfximage_world", "One original Mustafar wall texture on one BO7 world GfxImage", "ready",
        [{"source": "payload/Assets/Images/" + target_name + ".png",
          "destination": "Assets/Images/" + target_name + ".png", "sha256": _sha256(image_path)}],
        "Launch only on " + host + "; inspect the stock surface using material " + material + ". Compare against baseline screenshot.",
        ["Single hashed colour image only; no normal/specular/emissive channel is changed.",
         "Target BO7 image hash: " + target_hash, "Original source: " + wall,
         "This tests the existing Kronos image lookup path; it does not register new models or materials."])

    # Camos: stage the original input, but require a real camo name from a separate in-game discovery step.
    camo_dir = os.path.join(root, "camos")
    camo_payload = os.path.join(camo_dir, "payload", "Camos", "bw_mustafar_lava_camo.png")
    os.makedirs(os.path.dirname(camo_payload), exist_ok=True)
    shutil.copy2(camo, camo_payload)
    cases["camos"] = _write_case(
        camo_dir, "camos", "Original Mustafar camo image probe", "awaiting_verified_camo_name",
        [], "A verified stock camo identifier is required before a slot package can be formed.",
        ["Input is staged only; do not install it as a guessed flat filename.",
         "Use the game's reported camo list, then prepare one slot with prepare-camo-test <actual-name>."])

    # MapEnts probe plus its small GSC observer; the observer only reports whether the entity exists.
    ents_dir = os.path.join(root, "mapents")
    entries = ((mapents, "payload/Assets/MapEnts/zm_sat_firefly_probe.mapents", "Assets/MapEnts/zm_sat_firefly_probe.mapents"),
               (mapents_script, "payload/mods/bw_caplab_mapents/scripts/bw_ag_prestream_probe.gsc",
                "mods/bw_caplab_mapents/scripts/bw_ag_prestream_probe.gsc"))
    targets = []
    for src, rel, dest in entries:
        dst = os.path.join(ents_dir, *rel.split("/"))
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)
        targets.append({"source": rel, "destination": dest, "sha256": _sha256(dst)})
    mod_json = os.path.join(ents_dir, "payload", "mods", "bw_caplab_mapents", "mod.json")
    T.jsave(mod_json, {"name": "Blackwing MapEnts capability probe", "author": "Blackwing", "version": "1",
                       "type": "script", "description": "One MapEnts read probe; no custom geometry or collision."})
    targets.append({"source": "payload/mods/bw_caplab_mapents/mod.json",
                    "destination": "mods/bw_caplab_mapents/mod.json", "sha256": _sha256(mod_json)})
    cases["mapents"] = _write_case(
        ents_dir, "mapents", "One MapEnts entity recognition probe", "ready", targets,
        "On zm_sat_firefly, inspect dvar bw_ag_probe_res; MAPENTS_LOADED=1 means the named probe entity was found.",
        ["This is a single experimental MapEnts probe, not a general MapEnts deployment feature.",
         "The GSC file is only an observer and does not create geometry or collision."])

    index = {"schema": "blackwing_runtime_capability_test_index/1", "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
             "runtime_root": runtime_root, "game_launched": False,
             "tests": {k: {"title": v["title"], "status": v["status"], "manifest": os.path.join(root, k, "test_manifest.json")}
                       for k, v in cases.items()}}
    T.jsave(os.path.join(TEST_ROOT, "test_index.json"), index)
    return index


def prepare_firefly_acceptance_suite(staging=None):
    """Build the evidence-backed Antigravity Firefly suite; no Kronos files are touched."""
    from PIL import Image, ImageDraw, ImageFont

    staging = os.path.abspath(staging or ANTIGRAVITY_STAGE)
    source_wall = os.path.join(staging, "poc_01_texture_ab", "mustafar_original_wall.png")
    if not os.path.isfile(source_wall):
        raise RuntimeError("original Mustafar wall texture is missing: " + source_wall)
    case_id = "firefly_acceptance_v2"
    case_dir = os.path.join(TEST_ROOT, "cases", case_id)
    if os.path.isdir(case_dir):
        old = T.jload(os.path.join(case_dir, "test_manifest.json"), {})
        if old.get("schema") != "blackwing_runtime_capability_test/1" or old.get("id") != case_id:
            raise RuntimeError("refusing to replace an unrecognized test folder: " + case_dir)
        shutil.rmtree(case_dir)
    image_dir = os.path.join(case_dir, "payload", "Assets", "Images")
    perk_dir = os.path.join(image_dir, "perks", "Blackwing Capability Lab")
    os.makedirs(perk_dir, exist_ok=True)
    targets, notes = [], []

    def add_png(file_name, make):
        path = os.path.join(image_dir, file_name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        make(path)
        target_hash = T.image_hash(file_name)
        targets.append({"source": "payload/Assets/Images/" + file_name,
                        "destination": "Assets/Images/" + file_name, "sha256": _sha256(path),
                        "target_image_hash": target_hash})
        return path

    def numbered_magenta(path):
        im = Image.new("RGB", (512, 512), (255, 0, 220))
        dr = ImageDraw.Draw(im)
        for y in range(0, 512, 64):
            for x in range(0, 512, 64):
                if (x // 64 + y // 64) % 2:
                    dr.rectangle((x, y, x + 63, y + 63), fill=(22, 22, 22))
        dr.rectangle((104, 104, 408, 408), fill=(255, 255, 0))
        dr.text((220, 172), "#1", fill=(0, 0, 0), font=ImageFont.load_default(120))
        im.save(path)

    # Candidate 1 is the shared-file positive; Candidate 5 is intentionally supplied as the
    # same-prop negative control. A correct reader changes #1 while the one-file surface stays stock.
    img1 = add_png("bwt_nwux0bw3tjuaclb2.png", numbered_magenta)
    img5 = add_png("bwt_ldtdcbz5pmzaev0n.png", lambda p: T._fit(
        os.path.join(P.WB, "data", "texture_packs", "fair_test_firefly", "images", "bwt_ldtdcbz5pmzaev0n.png"),
        (512, 256), "RGBA").save(p))
    expected_hashes = {"bwt_nwux0bw3tjuaclb2.png": "741f0ddf25dd4415",
                       "bwt_ldtdcbz5pmzaev0n.png": "105dba512de16317"}
    for path in (img1, img5):
        name = os.path.basename(path)
        if T.image_hash(name) != expected_hashes[name]:
            raise RuntimeError("acceptance image name/hash does not match Antigravity's verified candidate: " + name)

    # Test 2: exact packed NOG split from Antigravity's specification; no sRGB pre-correction is applied.
    def nog_split(path):
        im = Image.new("RGBA", (512, 512))
        px = im.load()
        for y in range(512):
            for x in range(512):
                px[x, y] = (255, 128, 255, 128) if x < 256 else (0, 255, 255, 0)
        im.save(path)
    nog_name = "bwt_t2ulhbbgmpvagrob.png"
    if T.image_hash(nog_name) != "73c2f9618501015e":
        raise RuntimeError("cached collision filename for the NOG candidate failed its hash check")
    add_png(nog_name, nog_split)

    # Supplemental original BO3 texture: one low-blast-radius Firefly world slab candidate.
    def mustafar_wall(path):
        with Image.open(source_wall) as image:
            image.convert("RGBA").resize((512, 512), Image.Resampling.LANCZOS).save(path)
    wall_name = "bwt_iowefa6fb41acymh.png"
    if T.image_hash(wall_name) != "2199f44fd46c7f40":
        raise RuntimeError("Mustafar wall target filename no longer matches the verified Firefly world image")
    add_png(wall_name, mustafar_wall)

    # Test 3: 0x4a effect emissive candidate, cross-zone lookup; separate vivid green checker.
    def emissive(path):
        im = Image.new("RGB", (512, 512), (0, 255, 0))
        dr = ImageDraw.Draw(im)
        for y in range(0, 512, 64):
            for x in range(0, 512, 64):
                if (x // 64 + y // 64) % 2:
                    dr.rectangle((x, y, x + 63, y + 63), fill=(4, 48, 4))
        dr.rectangle((96, 96, 416, 416), outline=(255, 255, 255), width=12)
        im.save(path)
    glow_name = "bwt_f2thrab2cdzaccfx.png"
    if T.image_hash(glow_name) != "2d000d83658fc86f":
        raise RuntimeError("cached collision filename for the 0x4a candidate failed its hash check")
    add_png(glow_name, emissive)

    # Known positive control on the separately documented 2D perk-icon path.
    ui_file = os.path.join(perk_dir, "ui_icon_perks_zm_juggernaut.png")
    with Image.open(source_wall) as image:
        side = min(image.size); x, y = (image.width - side) // 2, (image.height - side) // 2
        image.crop((x, y, x + side, y + side)).convert("RGBA").resize((256, 256), Image.Resampling.LANCZOS).save(ui_file)
    targets.append({"source": "payload/Assets/Images/perks/Blackwing Capability Lab/ui_icon_perks_zm_juggernaut.png",
                    "destination": "Assets/Images/perks/Blackwing Capability Lab/ui_icon_perks_zm_juggernaut.png",
                    "sha256": _sha256(ui_file), "positive_control": "documented_UI_pack"})

    # Fail closed if any candidate is currently overridden by an unrelated asset pack.
    occupied, _count = T.other_pictures("runtime_capability_probe")
    clashes = [os.path.basename(r["destination"]) for r in targets if r.get("target_image_hash") in occupied]
    if clashes:
        raise RuntimeError("test image hash already has another active replacement: " + ", ".join(clashes))
    notes += [
        "Single host map: zm_sat_firefly. Baseline screenshot before looking at each test object.",
        "Test 1: shared diffuse on military_ammo_restock should show loud magenta #1; the supplied ONE_FILE #5 should remain stock.",
        "Test 2: bwt_t2ulhbbgmpvagrob.png is 0x48 NOG. Left half=(255,128,255,128); right=(0,255,255,0). Inspect normal/gloss shading for sRGB gamma distortion.",
        "Test 3: bwt_f2thrab2cdzaccfx.png targets the 0x4a emissive image on t10_fxp_igc_cin_sam_portal_c; inspect for green checker emission.",
        "Supplemental: the original Mustafar wall texture is applied to Firefly's candidate 0x47 world slab GfxImage.",
        "UI positive control is a distinct documented Perk Icons pack; it is not evidence for 3D GfxImage support.",
        "Camo names are collected in this match by the existing CapLab GSC. The numbered 36-slot Camo image pack must be staged after the real name is known and is a follow-up restart, because Kronos reads Assets/Camos at BO7 startup.",
        "MapEnts is excluded: Antigravity confirms no current runtime reader.",
        "All visual/world/collision/nav claims remain unverified until the user observes the live match.",
    ]
    evidence = {"host_map": "zm_sat_firefly", "baseline_screenshot": "evidence/00_baseline.png",
                "expected_screenshots": ["evidence/01_same_prop_ab.png", "evidence/02_nog_gamma.png",
                                         "evidence/03_emissive.png", "evidence/04_mustafar_world_texture.png",
                                         "evidence/05_ui_positive_control.png"],
                "logs": ["C:\\BO7 Kronos\\cod25\\poi_reg.log",
                         "C:\\BO7 Kronos\\cod25\\kronos\\blackwing_caplab_out\\results.json"],
                "automatic_restore": "restore_test is armed to wait for BO7 exit when install-test --auto-restore is selected"}
    manifest = _write_case(case_dir, case_id, "Antigravity Firefly Texture Acceptance Suite v2", "ready",
                           targets, evidence, notes)
    manifest["test_spec"] = "antigravity_bo7_runtime_test_spec_2026-12-03.md + five_3d_texture_candidates.json"
    manifest["runtime_verified"] = False
    T.jsave(os.path.join(case_dir, "test_manifest.json"), manifest)
    return manifest


def _case_manifest(case_id):
    path = os.path.join(TEST_ROOT, "cases", case_id, "test_manifest.json")
    manifest = T.jload(path, None)
    if not manifest or manifest.get("schema") != "blackwing_runtime_capability_test/1":
        raise RuntimeError("runtime test is not prepared: " + case_id)
    return os.path.dirname(path), manifest


def _copy_verified(source, target):
    os.makedirs(os.path.dirname(target), exist_ok=True)
    temp = target + ".blackwing_installing"
    shutil.copy2(source, temp)
    if _sha256(source) != _sha256(temp):
        os.remove(temp)
        raise RuntimeError("staged file failed SHA-256 verification: " + source)
    os.replace(temp, target)


def install_test(case_id, camo_name=None, running=None):
    """Install exactly one prepared test with a verified backup receipt."""
    _closed(running)
    if os.path.isfile(ACTIVE_TEST):
        active = T.jload(ACTIVE_TEST, {})
        raise RuntimeError("another capability test is installed (" + str(active.get("id")) + "); restore it first")
    case_path, manifest = _case_manifest(case_id)
    if case_id == "camos":
        if not camo_name or camo_name not in T.jload(C.NAMES, {}):
            raise RuntimeError("Camos test needs an actual BO7 camo name from the verified in-game list; no guessed name accepted")
        source = os.path.join(case_path, "payload", "Camos", "bw_mustafar_lava_camo.png")
        made = C.make("runtime_capability_probe", source, camo_name, slots="0", size=512)
        src = os.path.join(C.MADE, "runtime_capability_probe", "camo", made["folder"], "0.png")
        manifest["targets"] = [{"source_absolute": src,
            "destination": "Assets/Camos/bw_runtime_capability_probe/" + made["folder"] + "/0.png",
            "sha256": _sha256(src)}]
        manifest["status"] = "ready"
        manifest["evidence"] = "Equip the exact existing BO7 camo " + camo_name + "; look for the original Mustafar lava image in slot 0."
        T.jsave(os.path.join(case_path, "test_manifest.json"), manifest)
    if manifest.get("status") not in ("ready", "installed") or not manifest.get("targets"):
        raise RuntimeError("this test is not installable yet: " + str(manifest.get("status")))
    stamp = time.strftime("%Y%m%d_%H%M%S")
    backup_dir = os.path.join(TEST_BACKUPS, stamp + "_" + re.sub(r"[^a-z0-9_]+", "_", case_id.lower()))
    os.makedirs(backup_dir, exist_ok=False)
    rows, created_dirs = [], set()
    try:
        for i, row in enumerate(manifest["targets"]):
            source = row.get("source_absolute") or os.path.join(case_path, *row["source"].split("/"))
            target = _safe_target(P.KRONOS, row["destination"])
            if not os.path.isfile(source) or (row.get("sha256") and _sha256(source) != row["sha256"]):
                raise RuntimeError("prepared test source/hash is missing or changed: " + source)
            parent = target.parent
            chain = []
            while not parent.exists() and parent != Path(P.KRONOS):
                chain.append(str(parent)); parent = parent.parent
            if not parent.exists():
                raise RuntimeError("test destination root does not exist: " + str(target.parent))
            for folder in reversed(chain):
                os.mkdir(folder); created_dirs.add(folder)
            old = target.is_file()
            old_hash = _sha256(str(target)) if old else None
            backup_name = "original_%04d_%s" % (i, target.name) if old else None
            if old:
                shutil.copy2(target, os.path.join(backup_dir, backup_name))
                if _sha256(os.path.join(backup_dir, backup_name)) != old_hash:
                    raise RuntimeError("original file backup failed verification: " + str(target))
            _copy_verified(source, str(target))
            rows.append({"destination": str(target), "installed_sha256": _sha256(str(target)), "previous_exists": old,
                         "previous_sha256": old_hash, "backup_file": backup_name})
        receipt = {"schema": "blackwing_runtime_capability_install_receipt/1", "id": case_id,
                   "installed_at": time.strftime("%Y-%m-%d %H:%M:%S"), "backup_dir": backup_dir,
                   "files": rows, "created_dirs": sorted(created_dirs), "runtime_verified": False,
                   "note": "File installation verified; this is not evidence of in-game capability."}
        T.jsave(os.path.join(backup_dir, "install_receipt.json"), receipt)
        T.jsave(ACTIVE_TEST, receipt)
        manifest["status"] = "installed"
        T.jsave(os.path.join(case_path, "test_manifest.json"), manifest)
        return receipt
    except Exception:
        for row in reversed(rows):
            target = row["destination"]
            if row["previous_exists"] and row.get("backup_file"):
                shutil.copy2(os.path.join(backup_dir, row["backup_file"]), target)
            elif os.path.exists(target):
                os.remove(target)
        for folder in sorted(created_dirs, key=len, reverse=True):
            try: os.rmdir(folder)
            except OSError: pass
        raise


def verify_test(case_id=None):
    """Verify current file hashes only; never reports runtime success."""
    receipt = T.jload(ACTIVE_TEST, None)
    if not receipt or (case_id and receipt.get("id") != case_id):
        raise RuntimeError("no matching installed runtime test")
    checks = []
    for row in receipt.get("files", []):
        target = row["destination"]
        exists = os.path.isfile(target)
        actual = _sha256(target) if exists else None
        checks.append({"destination": target, "exists": exists, "matches_installed": exists and actual == row["installed_sha256"],
                       "sha256": actual})
    return {"id": receipt["id"], "integrity_passed": bool(checks) and all(x["matches_installed"] for x in checks),
            "runtime_verified": False, "files": checks}


def restore_test(case_id=None, running=None):
    """Restore only files still matching this test's installed hashes; leave user edits untouched."""
    _closed(running)
    receipt = T.jload(ACTIVE_TEST, None)
    if not receipt or (case_id and receipt.get("id") != case_id):
        raise RuntimeError("no matching installed capability test to restore")
    backup_dir = os.path.abspath(receipt.get("backup_dir", ""))
    if os.path.commonpath([os.path.abspath(TEST_BACKUPS), backup_dir]) != os.path.abspath(TEST_BACKUPS):
        raise RuntimeError("backup receipt points outside Blackwing capability test backups")
    restored, conflicts = [], []
    for row in reversed(receipt.get("files", [])):
        target = row["destination"]
        if not os.path.isfile(target) or _sha256(target) != row.get("installed_sha256"):
            conflicts.append(target); continue
        backup_name = row.get("backup_file")
        if row.get("previous_exists"):
            original = os.path.join(backup_dir, backup_name or "")
            if not os.path.isfile(original) or _sha256(original) != row.get("previous_sha256"):
                raise RuntimeError("original backup is missing or failed hash verification: " + target)
            _copy_verified(original, target)
            restored.append({"path": target, "status": "original_restored"})
        else:
            os.remove(target); restored.append({"path": target, "status": "test_file_removed"})
    for folder in sorted(receipt.get("created_dirs", []), key=len, reverse=True):
        try: os.rmdir(folder)
        except OSError: pass
    result = {"id": receipt["id"], "complete": not conflicts, "restored": restored, "conflicts_left_untouched": conflicts,
              "runtime_verified": False}
    T.jsave(os.path.join(backup_dir, "restore_report.json"), result)
    if not conflicts:
        os.remove(ACTIVE_TEST)
        case_path, manifest = _case_manifest(receipt["id"])
        manifest["status"] = "ready"
        T.jsave(os.path.join(case_path, "test_manifest.json"), manifest)
    return result


def runtime_test_status():
    index = T.jload(os.path.join(TEST_ROOT, "test_index.json"), {})
    active = T.jload(ACTIVE_TEST, None)
    return {"prepared": index.get("tests", {}), "active_test": active.get("id") if active else None,
            "runtime_verified": False, "bo7_running": False}


def on(risky=False, running=None):
    _closed(running)
    said = []
    if not os.path.isfile(os.path.join(T.PACKS, PACK, "pack.json")):
        raise RuntimeError("make the test pictures first: bo7_texture_pack.py fairtest")
    T.install(PACK, running=False)
    said.append("test pictures in")
    names = T.jload(C.NAMES, {})
    second = next((n for n, v in names.items() if v == 2), None)         # the lab puts camo number 2 on the gun
    if second:
        C.make_test(second)
        C.install("slot_test", running=False)
        said.append("number test on camo " + second)
    if os.path.isfile(OUT):
        os.replace(OUT, OUT + ".old")
    T.jsave(STORE, {"dvars": {}, "values": dict({"run": 1}, **({"risky": 1} if risky else {})), "version": 1})
    return ", ".join(said + ["lab ON for the next BO7 start" + (" with the risky steps" if risky else "")])


def off(running=None):
    _closed(running)
    T.restore(PACK, running=False)
    C.restore("slot_test", running=False)
    if os.path.isfile(STORE):
        os.remove(STORE)
    return "lab off, test pictures out"


def verdicts(v):
    """{row id: (state or None, live, text)} from the answers the script wrote. No answer = no row."""
    out = {}

    def got(step, pat):
        t = str(v.get("step_" + step) or "")
        return re.search(pat, t), t
    ok, t = got("1", r"stock 1 nonsense 0")
    if ok:
        m, t2 = got("2", r"bo3 antenna (\d)")
        if m:
            out["model_bo3"] = ("supported" if m.group(1) == "1" else "blocked", True, t2)
    elif t and not t.startswith("START"):
        out["model_check"] = ("failed", True, t)
    m, t = got("4", r"camos (\d+)")
    if m:
        out["camo_names"] = ("stock only" if int(m.group(1)) else "failed", True, t)
    m, t = got("5", r"gun with camo")
    if t and not t.startswith("START"):
        out["camo_world"] = ("untested" if m else "failed", False, t + (" (look at the screenshot)" if m else ""))
    m, t = got("6", r"moved (\d+)")
    if m:
        out["nav_block"] = ("supported" if int(m.group(1)) > 8 else "failed", True, t)
    for step, row in (("7", "zone_load"), ("8", "zone_model")):
        t = str(v.get("step_" + step) or "")
        if t.startswith("START"):
            out[row] = ("failed", True, t + " ... and no answer: the match ended in this step")
        elif t.startswith("loaded"):
            good = "loaded 1" in t and (step == "7" or "after 1" in t.split("model")[-1])
            out[row] = ("stock only" if good else "failed", True, t)
    return out


def learn(path=None):
    v = (T.jload(path or OUT, {}) or {}).get("values") or {}
    if not v:
        raise RuntimeError("the lab has not run yet: no answers in %s" % (path or OUT))
    d, said = load(), []
    for r in d["rows"]:
        if r["id"] in (got := verdicts(v)):
            st, live, text = got[r["id"]]
            r.update(state=st, live=live, game_said="%s (%s)" % (text, time.strftime("%Y-%m-%d")))
            said.append("%s: %s" % (r["what"], st))
    camos = {str(x): int(k[5:]) for k, x in v.items() if re.fullmatch(r"camo_\d+", k)}
    if camos:
        T.jsave(C.NAMES, dict(sorted(camos.items(), key=lambda x: x[1])))
        said.append("%d camo names for the Camo Maker" % len(camos))
    if "done" not in v:
        said.append("the match stopped before the end: last step " + max((k for k in v if k.startswith("step_")), default="?"))
    write_doc(d)
    T.jsave(MATRIX, d)
    return said


def write_doc(d=None):
    with open(DOC, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(markdown(d or load()))
    return DOC


def status():
    return "%s, test pictures %s, answers from the last match: %s" % (
        "lab ON" if os.path.isfile(STORE) else "lab off", "IN THE GAME" if PACK in T.status()["in_the_game"] else "not in the game",
        "yes" if os.path.isfile(OUT) else "none yet")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=("report", "on", "off", "learn", "status"))
    ap.add_argument("word", nargs="?")
    ap.add_argument("--risky", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "report":
        d = load()
        for r in d["rows"]:
            if not a.word or a.word.lower() in (r["area"] + r["what"] + r["state"]).lower():
                print("%-11s %-5s %s: %s" % (r["state"], "live" if r["live"] else "", r["area"], r["what"]))
        print("written: " + write_doc(d))
    elif a.cmd == "on":
        print(on(a.risky))
    elif a.cmd == "off":
        print(off())
    elif a.cmd == "learn":
        print("\n".join(learn()))
    else:
        print(status())
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except RuntimeError as e:
        print("STOP: %s" % e)
        sys.exit(1)
