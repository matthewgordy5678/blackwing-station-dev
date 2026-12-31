"""bw_game_mounts.py - Game Mounts and Create-a-Class presets for Blackwing Station (logic only, no window).

Read-only against every game install folder: it only asks whether files and folders exist. It writes three things,
all inside the Blackwing folder: launcher_config.json (through blackwing_validate.save_config, which keeps a .bak),
mount_manifest.json (.bak first) and exports/class_presets/<name>.json (.bak first).
Weapon, operator and HUD ids come from mount_manifest.json or are typed in. An optional map
references the launcher catalog by source game and id. Presets never contain install paths or game files.
"""
import datetime
import json
import os
import re
import shutil
import string
import sys
import tempfile
from pathlib import Path

SCHEMA = "1.0"
ASSETS = ("maps", "weapons", "operators", "hud")
DEFAULT_TOGGLES = {"maps": True, "weapons": True, "operators": True, "hud": False}
# id: (display name, folder names in a Steam/Battle.net library, marker files or folders, Battle.net)
GAMES = {
    "waw": ("Call of Duty: World at War", ("Call of Duty World at War",), ("CoDWaW.exe", "CoDWaWmp.exe"), False),
    "bo1": ("Call of Duty: Black Ops", ("Call of Duty Black Ops",), ("BlackOps.exe", "BlackOpsMP.exe", "zone/Common"), False),
    "bo2": ("Call of Duty: Black Ops II", ("Call of Duty Black Ops II",), ("t6zm.exe", "t6sp.exe", "t6mp.exe", "zone/all"), False),
    "bo3": ("Call of Duty: Black Ops III", ("Call of Duty Black Ops III",), ("BlackOps3.exe", "zone"), False),
    "bo4": ("Call of Duty: Black Ops 4", ("Call of Duty Black Ops 4",), ("BlackOps4.exe", "Data"), True),
    "ghosts": ("Call of Duty: Ghosts", ("Call of Duty Ghosts",), ("iw6sp64_ship.exe", "iw6mp64_ship.exe"), False),
}
# which loadout slot needs which toggle
SLOT_ASSET = {"primary_weapon": "weapons", "secondary_weapon": "weapons", "operator": "operators", "hud_theme": "hud",
              "map": "maps"}
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.-]{0,63}$")


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


# ---- config
def merge_defaults(config):
    """Adds game_mounts and every game's enabled / path / asset_toggles where missing. Changes config in place, returns it."""
    mounts = config.get("game_mounts")
    if not isinstance(mounts, dict):
        mounts = config["game_mounts"] = {}
    old = config.get("mounted_games") if isinstance(config.get("mounted_games"), dict) else {}
    for gid in GAMES:
        g = mounts.get(gid)
        if not isinstance(g, dict):
            g = mounts[gid] = {}
        g["enabled"] = g.get("enabled") is True
        seed = g.get("install_path", g.get("path", old.get(gid)))
        # Keep the original alias readable by earlier launcher builds.
        g["path"] = g["install_path"] = seed if isinstance(seed, str) else ""
        t = g.get("asset_toggles")
        t = t if isinstance(t, dict) else {}
        g["asset_toggles"] = {k: t.get(k, v) is True for k, v in DEFAULT_TOGGLES.items()}
    return config


# ---- read-only detection
def markers(gid, folder):
    """-> markers of that game found in the folder (only exists checks, nothing is opened or written)"""
    if not folder or not os.path.isdir(folder):
        return []
    return [m for m in GAMES[gid][2]
            if (Path(folder, m).is_file() if m.lower().endswith(".exe") else Path(folder, m).is_dir())]


def is_mounted(gid, folder):
    """Generic zone/Data markers need the game's own folder name to avoid cross-mounting."""
    return _matches_game(gid, folder, markers(gid, folder))


def _matches_game(gid, folder, found):
    return any(m not in ("zone", "Data") for m in found) or (
        bool(found) and Path(folder).name.casefold() in {n.casefold() for n in GAMES[gid][1]})


def _vdf_paths(vdf):
    try:
        text = Path(vdf).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    return [p.replace("\\\\", "\\") for p in re.findall(r'"path"\s*"([^"]+)"', text)]


def steam_roots():
    """Steam folders that exist, plus the libraries libraryfolders.vdf lists (read only)"""
    home = Path.home()
    if os.name == "nt":
        base = [Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Steam",
                Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Steam"]
        for d in string.ascii_uppercase:
            drive = Path(d + ":\\")
            if d in "AB" or not os.path.exists(drive):
                continue
            base += [drive / "SteamLibrary", drive / "Steam", drive / "Games" / "Steam", drive / "Games" / "SteamLibrary"]
    elif sys.platform == "darwin":
        base = [home / "Library/Application Support/Steam"]
    else:
        base = [home / ".steam/steam", home / ".local/share/Steam", home / ".var/app/com.valvesoftware.Steam/.local/share/Steam"]
    roots, seen = [], set()
    for b in base:
        for r in [b] + [Path(p) for p in _vdf_paths(b / "steamapps" / "libraryfolders.vdf")]:
            key = os.path.normcase(str(r))
            if key not in seen and (r / "steamapps" / "common").is_dir():
                seen.add(key); roots.append(r / "steamapps" / "common")
    return roots


def battlenet_roots():
    if os.name != "nt":
        home = Path.home()
        return [Path("/Applications"), home / "Applications", home / "Games",
                home / ".wine/drive_c/Program Files (x86)", home / ".wine/drive_c/Program Files"]
    out = []
    for env in ("ProgramFiles(x86)", "ProgramFiles"):
        p = os.environ.get(env)
        if p:
            out.append(Path(p))
    for d in string.ascii_uppercase:
        drive = Path(d + ":\\")
        if d not in "AB" and os.path.exists(drive):
            out += [drive, drive / "Games", drive / "Battle.net Games", drive / "Battle.net"]
    return [p for p in out if p.is_dir()]


def scan(roots=None, bnet=None):
    """-> {gid: folder} for every game found in the usual places (read only)"""
    roots = steam_roots() if roots is None else roots
    bnet = battlenet_roots() if bnet is None else bnet
    found = {}
    for gid, (_label, names, _m, is_bnet) in GAMES.items():
        for r in list(roots) + (list(bnet) if is_bnet else []):
            for n in names:
                cand = Path(r) / n
                if cand.is_dir() and is_mounted(gid, str(cand)):
                    found.setdefault(gid, str(cand))
    return found


def apply_scan(config, found):
    """fills a game's path only when it has none or its saved path no longer holds the game. -> ids changed"""
    merge_defaults(config)
    changed = []
    for gid, folder in found.items():
        g = config["game_mounts"][gid]
        if not is_mounted(gid, g.get("path")):
            g["path"] = g["install_path"] = str(folder); changed.append(gid)
    return changed


def status(config):
    """-> {gid: {"mounted", "markers", "enabled", "path", "asset_toggles"}}"""
    merge_defaults(config)
    out = {}
    for gid in GAMES:
        g = config["game_mounts"][gid]
        found = markers(gid, g["path"])
        out[gid] = {"mounted": _matches_game(gid, g["path"], found), "markers": found,
                    "enabled": bool(g["enabled"]), "path": g["path"], "asset_toggles": dict(g["asset_toggles"])}
    return out


def active(config):
    """games that are switched on and really found -> {gid: toggles}"""
    return {gid: s["asset_toggles"] for gid, s in status(config).items() if s["enabled"] and s["mounted"]}


def games_for(config, asset):
    return [gid for gid, t in active(config).items() if t.get(asset)]


# ---- files written by Blackwing (always .bak first)
def check_output(base, path, config):
    base = Path(base).resolve()
    target = base / Path(path).absolute().relative_to(Path(base).absolute())
    for candidate in (target, target.with_name(target.name + ".bak")):
        if candidate.resolve() != candidate or (candidate.exists() and candidate.stat().st_nlink > 1):
            raise ValueError("Refusing a linked launcher output: " + candidate.name)
    for g in config.get("game_mounts", {}).values():
        folder = g.get("install_path") or g.get("path") if isinstance(g, dict) else None
        if folder and target.is_relative_to(Path(folder).resolve()):
            raise ValueError("Launcher output cannot be inside a game installation")


def _write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write((json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf8"))
    try:
        if path.exists():
            shutil.copy2(path, path.with_name(path.name + ".bak"))
        os.replace(f.name, path)
    finally:
        Path(f.name).unlink(missing_ok=True)
    return path


def read_json(path, fallback=None):
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        return d if isinstance(d, dict) else fallback
    except (OSError, ValueError):
        return fallback


def check_bindings(bindings):
    """-> problems: every binding needs a kind (map/weapon/operator/hud), a source game and a target_slot nobody else has"""
    bad, seen = [], {}
    for i, b in enumerate(bindings):
        if not isinstance(b, dict):
            bad.append("binding %d is not an object" % i); continue
        slot = b.get("target_slot")
        if not isinstance(slot, str) or not slot.strip():
            bad.append("binding %d has no target_slot" % i)
        elif slot.strip().casefold() in seen:
            bad.append("target_slot %s is used by bindings %d and %d" % (slot, seen[slot.strip().casefold()], i))
        else:
            seen[slot.strip().casefold()] = i
        if b.get("kind", b.get("asset_type")) not in ("map", "weapon", "operator", "hud"):
            bad.append("binding %d has kind %r (map, weapon, operator or hud)" % (i, b.get("kind")))
    return bad


def same_folder(first, second):
    """Compare saved folder names without opening files or resolving a disconnected device."""
    return (isinstance(first, str) and isinstance(second, str) and
            os.path.normcase(os.path.normpath(first)) == os.path.normcase(os.path.normpath(second)))


def build_manifest(config, old=None):
    st = status(config)
    bindings = (old or {}).get("asset_bindings") if isinstance((old or {}).get("asset_bindings"), list) else []
    mounts, skipped = [], []
    for gid, s in st.items():
        if not s["enabled"]:
            continue
        if not s["mounted"]:
            skipped.append({"game_id": gid, "why": "switched on but NOT FOUND"}); continue
        mounts.append({"game_id": gid, "display_name": GAMES[gid][0], "install_path": s["path"], "verified_read_only": True,
                       "detected_markers": s["markers"], "asset_toggles": s["asset_toggles"]})
        previous = catalog(old, gid, s["path"])
        if previous:
            mounts[-1]["catalog"] = previous
    return {"schema_version": SCHEMA, "generated_at": now(), "mounts": mounts, "skipped": skipped,
            "asset_catalog": "asset_bindings come from Blackwing's own lists (bw_mount_catalog) or are made by hand; \"catalog\" of a game holds names read from it (asset_catalog_scanner), not converted things",
            "asset_bindings": bindings}


def catalog(manifest, game, folder=None):
    """the scanned names of one game: {"weapons": [...], "operators": [...], "huds": [...], "counts": {...}} or {}"""
    entries = (manifest or {}).get("mounts")
    for e in entries if isinstance(entries, list) else ():
        if isinstance(e, dict) and e.get("game_id") == game and isinstance(e.get("catalog"), dict):
            if folder is None or "install_path" not in e or same_folder(folder, e["install_path"]):
                return e["catalog"]
    return {}


NOT_YET = "not in BO7 yet"
STATE_LABEL = {"in_game": "Files listed", "built_not_listed": "Built, unlisted", "pack_off": "Pack off",
               "built": "Built", "converted": "Converted", "exported": "Export folder",
               "registered_only": "Registry only", "scanned": "Scanned name"}


def choice_rows(manifest, game, kind):
    """One source and kind. Keep scanned names distinct from bindings, including in search results."""
    rows = (manifest or {}).get("asset_bindings")
    out = {}
    for b in rows if isinstance(rows, list) else ():
        if not isinstance(b, dict) or b.get("source_game") != game or b.get("kind", b.get("asset_type")) != kind:
            continue
        key = str(b.get("asset_id") or b.get("id") or "").strip()
        if not key:
            continue
        name = str(b.get("name") or key)
        label = "%s  [%s]" % (name, key) if name != key else key
        out[label] = dict(game=game, id=key, name=name, label=label, state=str(b.get("state") or "binding"))
    bound = sorted(out.values(), key=lambda r: r["label"].casefold())
    have = {r["id"].casefold() for r in bound}
    field = {"weapon": "weapons", "operator": "operators", "hud": "huds"}.get(kind)
    names = catalog(manifest, game).get(field) if field else None
    if isinstance(names, list):
        for name in sorted({s.strip() for s in names if isinstance(s, str) and s.strip()}, key=lambda s: (s.casefold(), s)):
            if name.casefold() not in have:
                have.add(name.casefold())
                bound.append(dict(game=game, id=name, name=name, label="%s (%s)  [%s]" % (name, NOT_YET, name), state="scanned"))
    return bound


def choices(manifest, game, kind):
    """what a class slot offers for one game: what Blackwing has converted first, "Name  [id]", then the other names of the game, marked"""
    return [r["label"] for r in choice_rows(manifest, game, kind)]


def class_library(manifest, enabled):
    """Index once per refresh. enabled is the current active(config), never a saved list of mounts."""
    return {asset: {game: choice_rows(manifest, game, asset.rstrip("s"))
                    for game, toggles in enabled.items() if game in GAMES and toggles.get(asset)}
            for asset in ASSETS}


def search_library(library, slot, query="", game="", include_scanned=True):
    """Match words across the source game, name and raw id without reading any folders."""
    words = query.casefold().split()
    found = []
    for gid, rows in library[SLOT_ASSET[slot]].items():
        if game and game != gid:
            continue
        for r in rows:
            if not include_scanned and r["state"] == "scanned":
                continue
            text = " ".join((gid, GAMES[gid][0], r["name"], r["id"])).casefold()
            if all(w in text for w in words):
                found.append(r)
    return sorted(found, key=lambda r: (r["state"] == "scanned", r["name"].casefold(), r["game"], r["id"]))


def menu_loadout(loadout, library, bindings=()):
    """Separate the map (handled by One-Click) and planning-only picks from the menu handoff.

    The menu only knows ids. A name scanned in one game must not select a binding from
    another game with the same id. Keep typed ids for the existing menu's own validation.
    """
    menu = dict(loadout)
    menu.pop("map", None)
    skipped = []
    for slot, label in (("primary_weapon", "Primary"), ("secondary_weapon", "Secondary"), ("operator", "Operator")):
        pick = menu.get(slot) or {}
        game, key = pick.get("source_game"), pick.get("id")
        if not key:
            continue
        sources = library[SLOT_ASSET[slot]]
        row = next((r for r in sources.get(game, []) if r["id"] == key), None)
        reason = ""
        if row and row["state"] in ("scanned", "pack_off", "built", "built_not_listed", "converted"):
            reason = STATE_LABEL[row["state"]] + ". Check the pack and Refresh Lists in Game Mounts."
        elif not row and (any(r["id"] == key and r["state"] != "scanned" for rows in sources.values() for r in rows)
                          or any(b.get("kind", b.get("asset_type")) == SLOT_ASSET[slot].rstrip("s")
                                 and (b.get("asset_id") or b.get("id")) == key
                                 and b.get("source_game") != game for b in bindings)):
            reason = "Listed under another game. Select it again with Browse."
        if reason:
            skipped.append("%s (%s, %s): %s" % (label, game, key, reason))
            menu.pop(slot)
    return menu, skipped


def pick_id(text):
    """the id out of "Name  [id]"; a typed-in id stays as it is"""
    text = (text or "").strip()
    return text[text.rindex("  [") + 3:-1].strip() if text.endswith("]") and "  [" in text else text


def write_manifest(base, config):
    """-> (path, manifest). Raises ValueError when bindings collide; the old file then stays as it is."""
    path = Path(base) / "mount_manifest.json"
    check_output(base, path, config)
    old = read_json(path) if path.exists() else {}
    if old is None or not isinstance(old.get("asset_bindings", []), list):
        raise ValueError("Invalid existing mount manifest. Its bindings were left untouched.")
    m = build_manifest(config, old)
    bad = check_bindings(m["asset_bindings"])
    if bad:
        raise ValueError("; ".join(bad[:5]))
    return _write_json(path, m), m


def mounts_line(config):
    act = active(config)
    if not act:
        return "Game Mounts: none"
    return "Game Mounts: " + ", ".join("%s (%s)" % (g, ", ".join(a for a in ASSETS if t.get(a)) or "no assets") for g, t in act.items())


# ---- Create-a-Class presets
def presets_dir(base):
    return Path(base) / "exports" / "class_presets"


def list_presets(base):
    d = presets_dir(base)
    return sorted(p.stem for p in d.glob("*.json")) if d.is_dir() else []


def empty_loadout():
    return {"primary_weapon": {"source_game": "", "id": ""}, "secondary_weapon": {"source_game": "", "id": ""},
            "operator": {"source_game": "", "id": ""}, "hud_theme": {"source_game": "", "id": ""},
            "tactical": "", "lethal": "", "perks": ["", "", ""]}


def loadout_errors(lo):
    """Check file structure without probing drives, so a malformed save cannot half-fill the editor."""
    if not isinstance(lo, dict):
        return ["loadout must be an object"]
    bad = []
    for slot in SLOT_ASSET:
        pick = lo.get(slot, {})
        if not isinstance(pick, dict) or any(not isinstance(pick.get(k, ""), str) for k in ("source_game", "id")):
            bad.append("%s needs a game and a text id" % slot)
    perks = lo.get("perks", [])
    if not isinstance(perks, list) or len(perks) > 3 or not all(isinstance(p, str) for p in perks):
        bad.append("perks: at most 3 text values")
    if any(not isinstance(lo.get(k, ""), str) for k in ("lethal", "tactical")):
        bad.append("lethal and tactical must be text")
    return bad


def check_loadout(lo, config):
    """Validate mounted selections even for an unnamed class. This is not an entitlement check."""
    bad = loadout_errors(lo)
    if bad:
        return bad
    act = active(config)
    for slot, asset in SLOT_ASSET.items():
        pick = lo.get(slot, {})
        g, i = pick.get("source_game", ""), pick.get("id", "")
        if not g and not i:
            continue
        if not g or not i:
            bad.append("%s needs both a game and an id" % slot); continue
        if g not in GAMES:
            bad.append("%s: unknown game %s" % (slot, g))
        elif g not in act:
            bad.append("%s: %s is not mounted or not switched on" % (slot, g))
        elif not act[g].get(asset):
            bad.append("%s: %s has %s switched off" % (slot, g, asset))
    return bad


def check_preset(preset, config):
    bad = check_loadout(preset.get("loadout", {}), config)
    name = preset.get("preset_name", "")
    if not isinstance(name, str) or not _NAME.fullmatch(name):
        bad.insert(0, "preset name: letters, numbers, space, _ . - only (1-64)")
    return bad


def make_preset(name, loadout):
    used = sorted({(loadout.get(s) or {}).get("source_game") for s in SLOT_ASSET} - {"", None})
    lo = empty_loadout(); lo.update(loadout)
    lo["perks"] = [p for p in (lo.get("perks") or []) if p][:3]
    return {"schema_version": SCHEMA, "preset_name": name, "generated_at": now(), "source_mounts": used, "loadout": lo}


def save_preset(base, preset, config):
    bad = check_preset(preset, config)
    if bad:
        raise ValueError("; ".join(bad))
    path = presets_dir(base) / (preset["preset_name"] + ".json")
    check_output(base, path, config)
    return _write_json(path, preset)


def load_preset(base, name):
    if not _NAME.match(name or ""):
        return None
    return read_json(presets_dir(base) / (name + ".json"))


def presets_line(base, config):
    names = list_presets(base)
    last = config.get("last_class_preset") if isinstance(config.get("last_class_preset"), str) else ""
    return "Create-a-Class Presets: %d saved | last exported: %s" % (len(names), last or "none")
