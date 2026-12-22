"""Blackwing Playtest Center - one-click play-test launcher.

Every available map is shown with a genuine screenshot where one exists. PLAY validates the
package, backs up the game folder, installs the selected map (only that map), then opens
KronosLauncher.exe after the owner confirms. Remove restores the folder from the backup.

Safety rules (never bypassed):
  * BO7 (cod25-cod.exe) must be closed before any install or remove.
  * Every package is fully hash-checked before a single file is touched.
  * The install policy runs unchanged; packages that need unsigned zone loading stay blocked.
  * A map's PLAY never installs or launches a different map.
  * Standalone (Godot) maps never touch BO7 at all.
  * No generated screenshots: a missing screenshot is labelled as missing.
"""
if __name__ == "__main__":  # the shared Blackwing look (tools/bw_ui.py); off with --classic or BW_UI=0
    try:
        import bw_paths
        __file__ = bw_paths.real_file(__file__)     # in an EXE: the project's folder, not the temporary one
        import bw_ui
        bw_ui.install()
    except Exception:  # noqa: BLE001 - the tool also works without it
        pass
import hashlib
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import playtest_center_core as PC   # noqa: E402
import playtest_datacenter as DC    # noqa: E402
import playtest_library as PL       # noqa: E402
import playtest_mod_folders as MF   # noqa: E402
import blocker_doctor as BD         # noqa: E402

# Blocker Doctor findings that mean an unsigned zone loader would run: never launched past, only repaired
UNSIGNED_LOADER_FINDINGS = ("cfg.smz", "cfg.proxy")

APP = "Blackwing Playtest Center"
SETTINGS = Path(os.environ.get("APPDATA", str(Path.home()))) / "Blackwing" / "playtest_center.json"
CACHE = SETTINGS.parent / "playtest_discovery_cache.json"
SMOKE_CACHE = SETTINGS.parent / "standalone_smoke_cache.json"

THEMES = {
    "light": {
        "bg": "#f4f5f7", "panel": "#ffffff", "card": "#ffffff", "fg": "#111827", "dim": "#6b7280",
        "border": "#e5e7eb", "accent": "#2563eb", "green": "#15803d", "yellow": "#b45309",
        "red": "#b91c1c", "orange": "#c2410c", "badge": "#eef2ff", "badge_fg": "#3730a3",
        "play_bg": "#e9eaee", "play_fg": "#111827", "play_hover": "#dfe1e6",
        "play_off_bg": "#f1f2f4", "play_off_fg": "#9ca3af",
        "log_bg": "#ffffff", "shot_bg": "#e5e7eb", "trough": "#e5e7eb",
    },
    "dark": {
        "bg": "#111318", "panel": "#191d24", "card": "#1d222b", "fg": "#e8edf5", "dim": "#9aa5b8",
        "border": "#2b3240", "accent": "#38bdf8", "green": "#4ade80", "yellow": "#fbbf24",
        "red": "#f87171", "orange": "#fb923c", "badge": "#233044", "badge_fg": "#93c5fd",
        "play_bg": "#2a3240", "play_fg": "#f3f4f6", "play_hover": "#344052",
        "play_off_bg": "#222833", "play_off_fg": "#6b7280",
        "log_bg": "#151a21", "shot_bg": "#242a35", "trough": "#222833",
    },
}

# One status per card, from the owner's taxonomy (2026-12-05). READY means "ready for an approved playtest":
# integrity and install policy passed; it is not evidence that the map plays correctly in BO7.
MISSING_PACKAGE, UNSUPPORTED, INTEGRITY_FAILURE = "MISSING PACKAGE", "UNSUPPORTED", "INTEGRITY FAILURE"
LOADING_RESTRICTION, MISSING_RUNTIME = "LOADING RESTRICTION", "MISSING RUNTIME"
STATUS_COLOR = {"READY": "green", "INSTALLED": "green", INTEGRITY_FAILURE: "red", LOADING_RESTRICTION: "red",
                UNSUPPORTED: "red", MISSING_RUNTIME: "orange", "AMBIGUOUS": "red", MISSING_PACKAGE: "dim",
                "IN DEVELOPMENT": "orange"}
STATUS_LABEL = {"READY": "READY FOR APPROVED PLAYTEST"}
_LOADER_CODES = {"requires_blocked_loader", "ships_stock_mod_zones", "unsigned_zone_route_keys",
                 "custom_zone_files", "executable_payload", "installer_touches_loader_files"}
_INTEGRITY_CODES = {"hash_mismatch", "listed_file_missing", "manifest_missing_or_unreadable",
                    "script_or_binary_not_in_manifest", "file_not_in_manifest", "installer_missing"}
_BUILD_UNSUPPORTED = {"collision_collapsed", "placeholder_world_asset", "empty_world_asset",
                      "manifest_path_missing", "no_collision_tiles", "mod_json_unreadable", "inspect_error"}


def _refusal_status(refusals) -> str:
    codes = {str(r.get("code")) for r in refusals or []}
    if codes & _LOADER_CODES:
        return LOADING_RESTRICTION
    if codes & _INTEGRITY_CODES:
        return INTEGRITY_FAILURE
    return UNSUPPORTED


def _build_status(build) -> str:
    codes = {str(p.get("code")) for p in build.get("problems") or []}
    return UNSUPPORTED if codes & _BUILD_UNSUPPORTED else LOADING_RESTRICTION


# ---------------------------------------------------------------------------
# Photos
# ---------------------------------------------------------------------------
def _asset_dir() -> str:
    meipass = getattr(sys, "_MEIPASS", None)
    candidates = []
    if meipass:
        candidates.append(os.path.join(meipass, "data", "launcher_photos"))
    try:
        import bw_paths
        wb = bw_paths.workbench()
        if wb:
            candidates.append(os.path.join(wb, "data", "launcher_photos"))
    except Exception:
        pass
    candidates.append(os.path.join(os.path.dirname(HERE), "data", "launcher_photos"))
    for c in candidates:
        if c and os.path.isdir(c):
            return c
    return ""


def _photo_path(name: str) -> str:
    if not name:
        return ""
    p = os.path.join(_asset_dir(), name)
    return p if os.path.isfile(p) else ""


_img_cache: dict = {}


def _rounded_photo(name: str, w: int, h: int, bg: str, radius: int = 14):
    key = (name, w, h, bg, radius)
    if key in _img_cache:
        return _img_cache[key]
    path = _photo_path(name)
    if not path:
        _img_cache[key] = None
        return None
    try:
        from PIL import Image, ImageDraw, ImageOps, ImageTk
        im = Image.open(path).convert("RGB")
        im = ImageOps.fit(im, (max(w, 8), max(h, 8)), method=Image.LANCZOS, centering=(0.5, 0.45))
        mask = Image.new("L", im.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, im.size[0] - 1, im.size[1] - 1), radius=radius, fill=255)
        out = Image.new("RGB", im.size, bg)
        out.paste(im, (0, 0), mask)
        img = ImageTk.PhotoImage(out)
        _img_cache[key] = img
        return img
    except Exception:
        _img_cache[key] = None
        return None


# ---------------------------------------------------------------------------
# Catalogue.  photos: genuine screenshots only; a None photo is labelled as missing.
# ---------------------------------------------------------------------------
MAP_CATALOGUE = [
    {"key": "nacht", "name": "Nacht der Untoten", "source_game": "World at War",
     "map_type": "Hybrid BO7", "patterns": ["nacht", "nazi_zombie_prototype", "zm_prototype"],
     "photo": "nacht_runtime.jpg", "photo_caption": "Blackwing runtime screenshot"},
    {"key": "kino", "name": "Kino der Toten", "source_game": "Black Ops 1",
     "map_type": "Hybrid BO7", "patterns": ["kino", "theater", "zm_kino"],
     "photo": "kino_runtime.jpg",
     "photo_caption": "Theater photo: Dec 4 run through the unsigned SMZ route. The installed Hybrid plays in the "
                      "Ashes lake house"},
    {"key": "giant", "name": "The Giant", "source_game": "Black Ops 3",
     "map_type": "Hybrid BO7", "patterns": ["giant", "zm_factory", "zm_giant", "der riese", "nazi_zombie_factory"],
     "photo": "giant_steam.jpg", "photo_caption": "Blackwing runtime screenshot (Steam)"},
    {"key": "origins", "name": "Origins", "source_game": "Black Ops 3",
     "map_type": "Hybrid BO7", "patterns": ["origins", "zm_tomb", "zm_origins"],
     "photo": "origins_steam.jpg", "photo_caption": "Origins lobby screenshot (Steam)"},
    {"key": "harvest", "name": "Harvest Feast", "source_game": "Black Ops 3 (original)",
     "map_type": "Hybrid BO7", "patterns": ["harvest", "kowakujo", "zm_harvest"],
     "photo": "harvest_steam.jpg", "photo_caption": "Blackwing runtime screenshot (Steam)"},
    {"key": "mustafar", "name": "Mustafar", "source_game": "SWBF2",
     "map_type": "Hybrid BO7", "patterns": ["mustafar", "zm_mus"],
     "photo": "mustafar_steam.jpg", "photo_caption": "Blackwing runtime screenshot (Steam)"},
    {"key": "blackwing", "name": "Blackwing Station", "source_game": "Blackwing",
     "map_type": "Hybrid BO7", "patterns": ["blackwing station", "ashes"],
     "photo": "blackwing_steam.jpg", "photo_caption": "Blackwing Station title screen (Steam)"},
    {"key": "naboo", "name": "Naboo Jedi Temple", "source_game": "SWBF2",
     "map_type": "Hybrid BO7", "patterns": ["naboo", "jedi temple"],
     "photo": "naboo_steam.jpg", "photo_caption": "Blackwing runtime screenshot (Steam)"},
    {"key": "tantive", "name": "Tantive IV", "source_game": "SWBF2",
     "map_type": "Hybrid BO7", "patterns": ["tantive", "zm_tan"],
     "photo": "tantive_steam.jpg", "photo_caption": "Blackwing runtime screenshot (Steam)"},
    {"key": "deathstar", "name": "Death Star", "source_game": "SWBF2",
     "map_type": "Hybrid BO7", "patterns": ["death star", "dea1", "swbf_dea1"],
     "photo": None, "photo_caption": "No genuine screenshot yet"},
]

# Maps under active development are listed so one menu shows every Blackwing map.
MAP_CATALOGUE += [
    {"key": "zod", "name": "Shadows of Evil", "source_game": "Black Ops 3",
     "map_type": "In Development", "patterns": ["shadows of evil", "zm_zod"],
     "photo": None, "photo_caption": "No genuine screenshot yet"},
    {"key": "eisendrache", "name": "Der Eisendrache", "source_game": "Black Ops 3",
     "map_type": "In Development", "patterns": ["eisendrache", "zm_castle"],
     "photo": None, "photo_caption": "No genuine screenshot yet"},
    {"key": "zetsubou", "name": "Zetsubou No Shima", "source_game": "Black Ops 3",
     "map_type": "In Development", "patterns": ["zetsubou", "zm_island"],
     "photo": None, "photo_caption": "No genuine screenshot yet"},
    {"key": "gorod", "name": "Gorod Krovi", "source_game": "Black Ops 3",
     "map_type": "In Development", "patterns": ["gorod", "zm_stalingrad"],
     "photo": None, "photo_caption": "No genuine screenshot yet"},
    {"key": "revelations", "name": "Revelations", "source_game": "Black Ops 3",
     "map_type": "In Development", "patterns": ["revelations", "zm_genesis"],
     "photo": None, "photo_caption": "No genuine screenshot yet"},
    {"key": "verruckt", "name": "Verrueckt", "source_game": "World at War",
     "map_type": "In Development", "patterns": ["verruckt", "zm_asylum", "asylum"],
     "photo": None, "photo_caption": "No genuine screenshot yet"},
    {"key": "ascension", "name": "Ascension", "source_game": "Black Ops 1",
     "map_type": "In Development", "patterns": ["ascension", "zm_cosmodrome", "cosmodrome"],
     "photo": None, "photo_caption": "No genuine screenshot yet"},
    {"key": "shangrila", "name": "Shangri-La", "source_game": "Black Ops 1",
     "map_type": "In Development", "patterns": ["shangri", "zm_temple"],
     "photo": None, "photo_caption": "No genuine screenshot yet"},
    {"key": "moon", "name": "Moon", "source_game": "Black Ops 1",
     "map_type": "In Development", "patterns": ["zm_moon"],
     "photo": None, "photo_caption": "No genuine screenshot yet"},
    {"key": "shinonuma", "name": "Shi No Numa", "source_game": "World at War",
     "map_type": "In Development", "patterns": ["shi no numa", "zm_sumpf", "sumpf"],
     "photo": None, "photo_caption": "No genuine screenshot yet"},
    {"key": "dierise", "name": "Die Rise", "source_game": "Black Ops 2",
     "map_type": "In Development", "patterns": ["die rise", "die_rise", "zm_die"],
     "photo": None, "photo_caption": "No genuine screenshot yet"},
    {"key": "coast", "name": "Coast", "source_game": "Blackwing",
     "map_type": "In Development", "patterns": ["coast", "zm_coast"],
     "photo": None, "photo_caption": "No genuine screenshot yet"},
]

_PLAIN_REFUSAL = {
    "script_or_binary_not_in_manifest": "the installer is not covered by the package's file hashes",
    "installer_touches_loader_files": "its installer moves or names loader DLLs",
    "ships_stock_mod_zones": "it bundles the Stock Mod Zones unsigned loader",
    "requires_blocked_loader": "its mods require Stock Mod Zones (unsigned zone loading)",
    "unsigned_zone_route_keys": "its mods use the unsigned zone-loading route",
    "custom_zone_files": "it ships custom .ff zones that need unsigned loading",
    "executable_payload": "it contains a DLL/EXE",
    "hash_mismatch": "a file does not match its recorded hash",
    "listed_file_missing": "a listed file is missing",
    "folder_not_project_owned": "it would add a folder that is not a Blackwing folder",
    "folder_not_declared": "it adds a folder it does not declare",
    "protected_folder": "it would overwrite a protected folder",
    "installer_missing": "it has no installer script",
}


def _refusal_summary(refusals) -> str:
    codes = []
    details = {}
    for r in refusals or []:
        code = str(r.get("code", ""))
        if code and code not in codes:
            codes.append(code)
            detail = str(r.get("detail") or "").strip()
            if detail:
                details[code] = detail
    core = [c for c in codes if c in ("requires_blocked_loader", "ships_stock_mod_zones",
                                      "unsigned_zone_route_keys", "custom_zone_files", "executable_payload")]
    ordered = core + [c for c in codes if c not in core]
    plain = [_PLAIN_REFUSAL.get(c, c.replace("_", " ")) for c in ordered[:3]]
    text = "; ".join(plain)
    evidence = [details[c] for c in ordered if c in details][:2]
    if evidence:
        text += " (" + " | ".join(evidence) + ")"
    if core:
        text += ". It needs the unsigned zone-loading route, which Blackwing policy does not allow"
    return text + "."


def _pkg_map_key(entry: dict) -> str | None:
    """Match a package to a catalogue map. Title/name wins over folder name; the longest matching
    pattern wins, so 'Origins' (zm_tomb) can never be mistaken for 'Revelations' (zm_genesis)."""
    title_hay = " ".join([str(entry.get("title") or ""), str(entry.get("name") or "")]).lower()
    folder_hay = " ".join(str(f) for f in (entry.get("folders") or [])).lower()
    for hay in (title_hay, folder_hay):
        if not hay:
            continue
        best, best_len = None, 0
        for spec in MAP_CATALOGUE:
            for p in spec["patterns"]:
                if p in hay and len(p) > best_len:
                    best, best_len = spec["key"], len(p)
        if best:
            return best
    return None


_STANDALONE_PHOTOS = {
    "mustafar": ("mustafar_steam.jpg", "Blackwing runtime screenshot (Steam)"),
    "blackwing_station": ("blackwing_steam.jpg", "Blackwing Station title screen (Steam)"),
}


def _standalone_photo(key, name):
    hay = ("%s %s" % (key or "", name or "")).lower()
    for token, pair in _STANDALONE_PHOTOS.items():
        if token in hay:
            return pair
    return None, "Standalone Godot project (no BO7 screenshots)"


FILTERS = [
    ("all", "All Maps"),
    ("cod", "Call of Duty"),
    ("starwars", "Star Wars"),
    ("blackwing", "Blackwing Originals"),
    ("standalone", "Standalone"),
    ("dev", "In Development"),
    ("ready", "Ready to Play"),
]
_STARWARS_KEYS = {"mustafar", "naboo", "tantive", "deathstar"}


def _filter_matches(model: dict, key: str) -> bool:
    if key == "all":
        return True
    if key == "standalone":
        return model.get("kind") == "standalone"
    if key == "dev":
        return model.get("map_type") == "In Development"
    if key == "ready":
        return model.get("status") in ("READY", "INSTALLED")
    src = str(model.get("source_game") or "").lower()
    raw_key = str(model.get("key") or "")
    short_key = raw_key.split(":", 1)[1] if ":" in raw_key else raw_key
    hay = ("%s %s %s" % (model.get("name") or "", short_key, src)).lower()
    if key == "starwars":
        return ("swbf" in src or "star wars" in src
                or any(k in hay.split() or k in short_key for k in _STARWARS_KEYS))
    if key == "blackwing":
        return "blackwing" in src or "blackwing" in hay or short_key.startswith("bw_")
    if key == "cod":
        if model.get("kind") == "standalone":
            return False
        return bool(src) and not _filter_matches(model, "starwars") and not _filter_matches(model, "blackwing")
    return True


def _dedupe_packages(packages: list) -> list:
    """Collapse identical copies of the same build found in more than one approved root.
    Different versions of one map stay separate so the card reports AMBIGUOUS instead of guessing."""
    kept, order = {}, []
    for p in packages:
        zip_path = str(p.get("zip") or "")
        try:
            st = Path(zip_path).stat()
            size, mtime = st.st_size, int(st.st_mtime)
        except OSError:
            size, mtime = 0, 0
        folders = tuple(sorted(str(f) for f in (p.get("folders") or ())))
        fp = (str(p.get("map_key") or ""), str(p.get("title") or p.get("name") or "").casefold(),
              str(p.get("version") or "").casefold(), os.path.normcase(zip_path), size, mtime, folders)
        prev = kept.get(fp)
        if prev is None:
            kept[fp] = p
            order.append(fp)
        elif p.get("playable") and not prev.get("playable"):
            kept[fp] = p
    return [kept[k] for k in order]


def _discover_packages_with_keys(playtest_root=None):
    result = PC.discover_playtest_packages(playtest_root=playtest_root, mod_roots=_mod_roots_for(playtest_root))
    for pkg in result.get("packages", []):
        pkg["map_key"] = _pkg_map_key(pkg)
    return result


def _mod_roots_for(playtest_root):
    """Same rule as package roots: an explicit custom package folder scans only itself (no E: builds)."""
    if os.environ.get("BW_MOD_FOLDER_ROOTS"):
        return None
    default = os.environ.get("BW_PLAYTEST_PACKAGES", PC.DEFAULT_PLAYTEST_ROOTS[0])
    if playtest_root and os.path.normcase(os.path.abspath(playtest_root)) != os.path.normcase(os.path.abspath(default)):
        return []
    return None


def _build_map_key(entry: dict):
    return _pkg_map_key({"title": entry.get("title"), "name": entry.get("name")}) or "build:" + str(entry.get("name"))


def _live_mod_folders(playtest_root) -> list:
    """Unpacked own_map builds, computed fresh on every refresh (never from the discovery cache)."""
    builds = PC.discover_mod_folder_builds(_mod_roots_for(playtest_root))
    for b in builds:
        b["map_key"] = _build_map_key(b)
    return MF.compare_siblings(builds, key=lambda e: e.get("map_key"))


def _project_signature(path) -> str:
    p = Path(path)
    try:
        files = sorted(f for f in p.rglob("*") if f.is_file() and f.suffix.lower() in _STANDALONE_SOURCE
                       and ".godot" not in f.relative_to(p).parts)
        return hashlib.sha256("|".join("%s:%d:%s" % (f.relative_to(p).as_posix(), f.stat().st_size, _file_sha(f))
                                       for f in files).encode()).hexdigest()
    except OSError:
        return "unreadable"


def _attach_smoke(standalones: list, run_missing=True) -> None:
    """Attach a cached (or fresh) headless smoke result to each standalone map. Keyed by source content +
    Godot path, so an edited project is re-tested and an untouched one is not."""
    try:
        cache = json.loads(SMOKE_CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}
    godot = PL.find_godot()
    dirty = False
    for m in standalones:
        if not m.get("playable") or not godot:
            continue
        key = "%s|%s|%s" % (os.path.normcase(str(m.get("path"))), godot, _project_signature(m.get("path")))
        res = cache.get(key)
        if res is None and run_missing:
            res = PL.smoke_test_project(str(m.get("path")), godot)
            res = {k: res.get(k) for k in ("ok", "returncode", "frames", "script_errors", "warnings", "error",
                                            "evidence_level")}
            res["tested"] = time.strftime("%Y-%m-%d %H:%M")
            cache[key] = res
            dirty = True
        if res is not None:
            m["smoke"] = res
    if dirty:
        try:
            SMOKE_CACHE.parent.mkdir(parents=True, exist_ok=True)
            SMOKE_CACHE.write_text(json.dumps(cache, indent=1), encoding="utf-8")
        except OSError:
            pass


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------
def load_settings() -> dict:
    try:
        return json.loads(SETTINGS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_settings(data: dict):
    try:
        SETTINGS.parent.mkdir(parents=True, exist_ok=True)
        SETTINGS.write_text(json.dumps(data, indent=2), encoding="utf-8")
    except OSError:
        pass


def _load_cache() -> dict:
    try:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_cache(data: dict):
    try:
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        CACHE.write_text(json.dumps(data, indent=1), encoding="utf-8")
    except OSError:
        pass


CACHE_VERSION = 3          # 3: discovery schema in the policy fingerprint; mod folders never cached
_STANDALONE_SOURCE = {".gd", ".tscn", ".tres", ".godot", ".json", ".cfg", ".gdshader", ".shader"}


def _file_sha(path: Path) -> str:
    h = hashlib.sha256()
    try:
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
    except OSError:
        return "missing"
    return h.hexdigest()


def _root_signature(root: str) -> str:
    """Fingerprint package bytes and standalone sources, so edits anywhere invalidate the cached verdict."""
    parts = []
    for r in PC.playtest_roots(root):
        try:
            zips = sorted(p for p in Path(r).glob("PLAYTEST_*.zip") if p.is_file())
            parts.append("%s::%s" % (r, "|".join("%s:%d:%s" % (p.name, p.stat().st_size, PC._zip_sha256(p))
                                                for p in zips)))
        except OSError:
            parts.append("%s::" % r)
    try:
        import playtest_library as PL
        for sr in PL.standalone_roots():
            try:
                projects = sorted(p for p in Path(sr).iterdir()
                                  if p.is_dir() and (p / "project.godot").is_file())
                entries = []
                for p in projects:
                    files = sorted(f for f in p.rglob("*") if f.is_file() and f.suffix.lower() in _STANDALONE_SOURCE)
                    entries.append("%s::%s" % (p.name, "|".join(
                        "%s:%d:%s" % (f.relative_to(p).as_posix(), f.stat().st_size, _file_sha(f)) for f in files)))
                parts.append("S:%s::%s" % (sr, "|".join(entries)))
            except OSError:
                parts.append("S:%s::" % sr)
    except ImportError:
        pass
    return "||".join(parts)


# ---------------------------------------------------------------------------
# Map card
# ---------------------------------------------------------------------------
class MapCard(tk.Frame):
    def __init__(self, master, center, model, width, **kw):
        self.center = center
        self.model = model
        self.th = center.th
        super().__init__(master, bg=self.th["card"], bd=0, highlightthickness=1,
                         highlightbackground=self.th["border"], **kw)
        self._thumb = None
        self._img_w = max(width - 28, 240)
        self._img_h = int(self._img_w * 9 / 16)
        self._build()
        for w in self._clickable:
            w.bind("<Button-1>", lambda _e: self.center._select(self))

    def _build(self):
        th, m = self.th, self.model
        pad = 14
        card = tk.Frame(self, bg=th["card"])
        card.pack(fill="both", expand=True, padx=pad, pady=pad)

        self.canvas = tk.Canvas(card, width=self._img_w, height=self._img_h, bg=th["shot_bg"],
                                highlightthickness=0, cursor="hand2")
        self.canvas.pack(fill="x")
        img = _rounded_photo(m.get("photo") or "", self._img_w, self._img_h, th["card"])
        if img:
            self._thumb = img
            self.canvas.create_image(0, 0, anchor="nw", image=img)
        else:
            self.canvas.create_text(self._img_w // 2, self._img_h // 2,
                                    text="No genuine screenshot yet", fill=th["dim"],
                                    font=("Segoe UI", 10, "italic"))

        title = tk.Label(card, text=m.get("name") or "?", bg=th["card"], fg=th["fg"],
                         font=("Segoe UI", 14, "bold"), anchor="w")
        title.pack(fill="x", pady=(10, 0))

        meta = tk.Frame(card, bg=th["card"])
        meta.pack(fill="x", pady=(3, 0))
        tk.Label(meta, text=m.get("map_type") or "", bg=th["badge"], fg=th["badge_fg"],
                 font=("Segoe UI", 8, "bold"), padx=7, pady=2).pack(side="left")
        tk.Label(meta, text="  " + (m.get("photo_caption") or ""), bg=th["card"], fg=th["dim"],
                 font=("Segoe UI", 8)).pack(side="left")

        status_row = tk.Frame(card, bg=th["card"])
        status_row.pack(fill="x", pady=(7, 0))
        self.status_lbl = tk.Label(status_row, text=STATUS_LABEL.get(m.get("status"), m.get("status") or ""), bg=th["card"],
                                   fg=th[STATUS_COLOR.get(m.get("status"), "dim")],
                                   font=("Segoe UI", 9, "bold"))
        self.status_lbl.pack(side="left")
        extra = m.get("version") or ""
        if m.get("installed"):
            extra = ("installed " + extra).strip()
        if extra:
            tk.Label(status_row, text="  ·  " + extra, bg=th["card"], fg=th["dim"],
                     font=("Segoe UI", 8)).pack(side="left")

        reason = m.get("reason") or ""
        if reason:
            tk.Label(card, text=reason, bg=th["card"], fg=th["dim"], anchor="w", justify="left",
                     wraplength=max(self._img_w, 240), font=("Segoe UI", 8)).pack(fill="x", pady=(4, 0))
        for line in (m.get("modes_text"), m.get("online_text")):
            if line:
                tk.Label(card, text=line, bg=th["card"], fg=th["fg"], anchor="w", justify="left",
                         wraplength=max(self._img_w, 240), font=("Segoe UI", 8)).pack(fill="x", pady=(3, 0))
        self.repair_btn = None
        if m.get("repairable"):
            self.repair_btn = tk.Button(card, text="Repair manifest (%d fixable)" % len(m["repairable"]),
                                        command=lambda: self.center.repair_builds(self.model),
                                        relief="flat", bd=0, cursor="hand2", bg=th["panel"], fg=th["accent"],
                                        highlightthickness=1, highlightbackground=th["border"],
                                        font=("Segoe UI", 8, "bold"), padx=8, pady=3)
            self.repair_btn.pack(anchor="w", pady=(6, 0))

        self.play_btn = tk.Button(card, text="▶   PLAY", command=lambda: self.center.one_click_play(self.model),
                                  relief="flat", bd=0, cursor="hand2",
                                  font=("Segoe UI", 12, "bold"), height=2)
        self.play_btn.pack(fill="x", pady=(12, 0))
        self._style_play(bool(m.get("actionable")))

        self._clickable = [self, card, self.canvas, title, meta, status_row]

    def _style_play(self, enabled: bool):
        th = self.th
        if enabled:
            self.play_btn.configure(state="normal", bg=th["play_bg"], fg=th["play_fg"],
                                    activebackground=th["play_hover"], activeforeground=th["play_fg"])
        else:
            self.play_btn.configure(state="disabled", bg=th["play_off_bg"], fg=th["play_off_fg"],
                                    disabledforeground=th["play_off_fg"])

    def set_selected(self, on: bool):
        th = self.th
        self.configure(highlightthickness=2 if on else 1,
                       highlightbackground=th["accent"] if on else th["border"])


# ---------------------------------------------------------------------------
# Main window
# ---------------------------------------------------------------------------
class Center:
    def __init__(self, root, starter=None, running=None, settings=None):
        self.root = root
        self.starter = starter or PC.subprocess.Popen
        # Blocker Doctor pre-launch check: on for real launches; an injected starter (test harness) opts out
        self.preflight = starter is None
        self.running = running or PC.bo7_running
        self.settings = load_settings() if settings is None else settings
        self.persist = settings is None
        self.stage_root = None
        self.snapshot_before = None
        self.events = queue.Queue()
        self.questions = queue.Queue()
        self.busy = False
        self._busy_label = ""
        self.discovered = []
        self.packages = []
        self.standalones = []
        self.other_packages = []
        self.mod_folders = []
        self.models = []
        self.cards = {}
        self.selected_key = None
        self.auto_discover = bool(self.settings.get("auto_discover", True))
        self._godot_exe = os.environ.get("BW_GODOT_EXE", "godot")
        self._playtest_root = self.settings.get("playtest_root") or os.environ.get(
            "BW_PLAYTEST_PACKAGES", "G:/My Drive/Blackwing/PLAYTEST")
        self.theme_name = self.settings.get("theme", "light")
        if self.theme_name not in THEMES:
            self.theme_name = "light"
        self.one_look = bool(getattr(tk.Tk, "_bw_ui", False))
        if self.one_look:
            self.theme_name = "dark"
        self.th = THEMES[self.theme_name]
        self._cols = 0
        self._last_width = 0
        self._resize_job = None
        self.filter_key = "all"
        self.filter_buttons = {}
        self._adv_open = bool(self.settings.get("advanced_open", False))
        _img_cache.clear()          # PhotoImage objects belong to one Tk interpreter only

        root.title(APP)
        root.geometry("1200x860")
        root.minsize(780, 620)
        root.configure(bg=self.th["bg"])
        self.game = tk.StringVar(root, self.settings.get("game") or
                                 (PC.detect_game_roots() or [""])[0])
        self.zip = tk.StringVar(root, self.settings.get("zip", ""))
        self.pkg_dir = tk.StringVar(root, self._playtest_root)
        # opt-in, off by default: PLAY opens Kronos minimized and the Auto Tester clicks into the map
        self.straight = tk.BooleanVar(root, bool(self.settings.get("straight_to_map", False)))

        self._build()
        cached = self._cache_result()
        if cached:
            self._apply_discovery(cached, quiet=True)
        else:
            self.models = self._build_models()
            self._render_gallery()
        self.refresh()
        root.after(150, self._drain)
        root.bind_all("<MouseWheel>", self._wheel)
        if self.auto_discover:
            # even with a cached package verdict, rebuilt own_map folders are found fresh every time
            root.after(600, self.discover)

    # ── Layout ────────────────────────────────────────────────────────────────
    def _build(self):
        th = self.th
        root = self.root

        header = tk.Frame(root, bg=th["bg"])
        header.pack(fill="x", padx=26, pady=(20, 8))
        left = tk.Frame(header, bg=th["bg"])
        left.pack(side="left", fill="x", expand=True)
        tk.Label(left, text=APP, bg=th["bg"], fg=th["fg"],
                 font=("Segoe UI", 24, "bold"), anchor="w").pack(fill="x")
        tk.Label(left, text="Choose a map and press PLAY. Validation, backup and install happen automatically.",
                 bg=th["bg"], fg=th["dim"], font=("Segoe UI", 10), anchor="w").pack(fill="x", pady=(2, 0))
        right = tk.Frame(header, bg=th["bg"])
        right.pack(side="right")
        self.chk_straight = tk.Checkbutton(
            right, text="Launch straight into map (hide Kronos)", variable=self.straight,
            command=self._straight_changed, bg=th["bg"], fg=th["fg"], activebackground=th["bg"],
            activeforeground=th["fg"], selectcolor=th["panel"], relief="flat", highlightthickness=0,
            cursor="hand2", font=("Segoe UI", 9))
        self.chk_straight.pack(side="left", padx=(0, 10))
        self.btn_theme = tk.Button(right, text="Light mode" if self.theme_name == "dark" else "Dark mode",
                                   command=self._toggle_theme, bg=th["panel"], fg=th["fg"],
                                   relief="flat", padx=12, pady=6, cursor="hand2")
        if not self.one_look:
            self.btn_theme.pack(side="left", padx=4)
        self.btn_discover = tk.Button(right, text="⟳  Refresh", command=self.discover,
                                      bg=th["panel"], fg=th["fg"], relief="flat", padx=12, pady=6,
                                      cursor="hand2")
        self.btn_discover.pack(side="left", padx=4)

        self._filter_bar = tk.Frame(root, bg=th["bg"])
        self._filter_bar.pack(fill="x", padx=26, pady=(2, 4))
        for key, label in FILTERS:
            b = tk.Button(self._filter_bar, text=label, relief="flat", padx=11, pady=4,
                          highlightthickness=1, highlightbackground=th["border"],
                          cursor="hand2", font=("Segoe UI", 9),
                          command=lambda k=key: self._set_filter(k))
            b.pack(side="left", padx=(0, 5))
            self.filter_buttons[key] = b
        self.filter_count = tk.Label(self._filter_bar, text="", bg=th["bg"], fg=th["dim"],
                                     font=("Segoe UI", 9))
        self.filter_count.pack(side="right", padx=(8, 0))
        self._style_filter_buttons()

        outer = tk.Frame(root, bg=th["bg"])
        outer.pack(fill="both", expand=True, padx=18, pady=(2, 0))
        self._canvas = tk.Canvas(outer, bg=th["bg"], highlightthickness=0)
        sb = tk.Scrollbar(outer, orient="vertical", command=self._canvas.yview,
                          bg=th["trough"], troughcolor=th["trough"], bd=0, width=12)
        self._canvas.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self._canvas.pack(side="left", fill="both", expand=True)
        self._inner = tk.Frame(self._canvas, bg=th["bg"])
        self._inner_id = self._canvas.create_window((0, 0), window=self._inner, anchor="nw")
        self._inner.bind("<Configure>", lambda _e: self._canvas.configure(scrollregion=self._canvas.bbox("all")))
        self._canvas.bind("<Configure>", self._on_canvas_resize)
        for seq in ("<Button-4>", "<Button-5>"):
            self._canvas.bind_all(seq, self._wheel_linux)

        toggle_row = tk.Frame(root, bg=th["bg"])
        toggle_row.pack(fill="x", padx=26, pady=(4, 0))
        self.btn_adv = tk.Button(toggle_row, text=("▴  Advanced Options" if self._adv_open else "▾  Advanced Options"),
                                 command=self._toggle_adv, bg=th["bg"], fg=th["dim"], relief="flat",
                                 anchor="w", cursor="hand2", font=("Segoe UI", 9))
        self.btn_adv.pack(side="left")

        self._adv_frame = tk.Frame(root, bg=th["panel"], highlightthickness=1,
                                   highlightbackground=th["border"])
        self._build_adv()
        if self._adv_open:
            self._adv_frame.pack(fill="x", padx=26, pady=(4, 0))

        self.status = tk.Label(root, text="", bg=th["bg"], fg=th["dim"], anchor="w", justify="left",
                               wraplength=1120, padx=26, pady=8, font=("Segoe UI", 8))
        self.status.pack(fill="x", side="bottom")

    def _build_adv(self):
        th = self.th
        wrap = tk.Frame(self._adv_frame, bg=th["panel"])
        wrap.pack(fill="x", padx=16, pady=12)

        def row(label, var, browse):
            r = tk.Frame(wrap, bg=th["panel"])
            r.pack(fill="x", pady=3)
            tk.Label(r, text=label, bg=th["panel"], fg=th["fg"], width=16, anchor="w",
                     font=("Segoe UI", 9)).pack(side="left")
            tk.Entry(r, textvariable=var, bg=th["bg"], fg=th["fg"], insertbackground=th["fg"],
                     relief="flat").pack(side="left", fill="x", expand=True, padx=6, ipady=3)
            tk.Button(r, text="Browse…", command=browse, bg=th["bg"], fg=th["fg"],
                      relief="flat", padx=10).pack(side="left")

        row("BO7 folder", self.game, self.pick_game)
        row("Package folder", self.pkg_dir, self.pick_pkg_dir)
        row("Package .zip", self.zip, self.pick_zip)

        bar = tk.Frame(wrap, bg=th["panel"])
        bar.pack(fill="x", pady=(8, 0))
        self.btn_check = tk.Button(bar, text="Check package", command=self.check_pkg,
                                   bg=th["bg"], fg=th["fg"], relief="flat", padx=10, pady=4)
        self.btn_install = tk.Button(bar, text="Install package", command=self.install,
                                     bg=th["bg"], fg=th["fg"], relief="flat", padx=10, pady=4)
        self.btn_remove = tk.Button(bar, text="Remove & restore", command=self.remove,
                                    bg=th["bg"], fg=th["fg"], relief="flat", padx=10, pady=4)
        self.btn_open = tk.Button(bar, text="Open launcher (installed map)", command=self.play,
                                  bg=th["bg"], fg=th["fg"], relief="flat", padx=10, pady=4)
        for b in (self.btn_check, self.btn_install, self.btn_remove, self.btn_open):
            b.pack(side="left", padx=(0, 6))

        bar2 = tk.Frame(wrap, bg=th["panel"])
        bar2.pack(fill="x", pady=(6, 0))
        tk.Button(bar2, text="Install history", command=self.show_history,
                  bg=th["bg"], fg=th["fg"], relief="flat", padx=10, pady=4).pack(side="left", padx=(0, 6))
        tk.Button(bar2, text="Report problem", command=self.report_problem,
                  bg=th["bg"], fg=th["fg"], relief="flat", padx=10, pady=4).pack(side="left", padx=(0, 6))
        tk.Button(bar2, text="Diagnostics", command=self.show_diagnostics,
                  bg=th["bg"], fg=th["fg"], relief="flat", padx=10, pady=4).pack(side="left", padx=(0, 6))
        tk.Button(bar2, text="Performance", command=self.show_performance,
                  bg=th["bg"], fg=th["fg"], relief="flat", padx=10, pady=4).pack(side="left", padx=(0, 6))

        self.other_lbl = tk.Label(wrap, text="", bg=th["panel"], fg=th["dim"], anchor="w",
                                  justify="left", font=("Segoe UI", 8))
        self.other_lbl.pack(fill="x", pady=(8, 0))

        self.log = tk.Text(wrap, bg=th["log_bg"], fg=th["fg"], height=7, relief="flat",
                           wrap="word", font=("Consolas", 8), insertbackground=th["fg"])
        self.log.pack(fill="x", pady=(8, 0))
        self.log.configure(state="disabled")

    def _toggle_adv(self):
        self._adv_open = not self._adv_open
        self.btn_adv.configure(text=("▴  Advanced Options" if self._adv_open else "▾  Advanced Options"))
        if self._adv_open:
            self._adv_frame.pack(fill="x", padx=26, pady=(4, 0), before=self.status)
        else:
            self._adv_frame.pack_forget()
        if self.persist:
            self._save()

    def _toggle_theme(self):
        self.theme_name = "light" if self.theme_name == "dark" else "dark"
        self.th = THEMES[self.theme_name]
        self._img_cache_clear()
        if self.persist:
            self._save()
        for w in self.root.winfo_children():
            w.destroy()
        self._build()
        self._render_gallery()
        self.refresh()

    @staticmethod
    def _img_cache_clear():
        _img_cache.clear()

    # ── Gallery ───────────────────────────────────────────────────────────────
    def _on_canvas_resize(self, event):
        self._canvas.itemconfigure(self._inner_id, width=event.width)
        cols = 2 if event.width >= 900 else 1
        if cols != self._cols or abs(event.width - self._last_width) > 90:
            self._cols = cols
            self._last_width = event.width
            if self._resize_job:
                try:
                    self.root.after_cancel(self._resize_job)
                except tk.TclError:
                    pass
            self._resize_job = self.root.after(220, self._safe_render)

    def _safe_render(self):
        try:
            if self.root.winfo_exists():
                self._render_gallery()
        except tk.TclError:
            pass

    def _wheel(self, event):
        if isinstance(event.widget, tk.Text):
            return
        try:
            self._canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")
        except tk.TclError:
            pass

    def _wheel_linux(self, event):
        if isinstance(event.widget, tk.Text):
            return
        try:
            self._canvas.yview_scroll(-1 if event.num == 4 else 1, "units")
        except tk.TclError:
            pass

    def _set_filter(self, key: str):
        self.filter_key = key
        self._style_filter_buttons()
        self._render_gallery()

    def _style_filter_buttons(self):
        th = self.th
        for key, b in self.filter_buttons.items():
            active = key == self.filter_key
            b.configure(bg=th["accent"] if active else th["panel"],
                        fg="#ffffff" if active else th["fg"],
                        font=("Segoe UI", 9, "bold" if active else "normal"))

    def _visible_models(self) -> list:
        return [m for m in self.models if _filter_matches(m, self.filter_key)]

    def _render_gallery(self):
        for c in self.cards.values():
            c.destroy()
        self.cards = {}
        width = self._canvas.winfo_width() if self._canvas.winfo_width() > 50 else 1100
        cols = 2 if width >= 900 else 1
        self._cols = cols
        pad = 14
        card_w = max((width - pad * (cols + 1)) // cols, 300)
        for i in range(cols):
            self._inner.grid_columnconfigure(i, weight=1, uniform="cards")
        models = self._visible_models()
        label = dict(FILTERS).get(self.filter_key, "All Maps")
        self.filter_count.configure(text="%d map%s · %s" % (len(models), "" if len(models) == 1 else "s", label))
        for idx, model in enumerate(models):
            card = MapCard(self._inner, self, model, card_w)
            card.grid(row=idx // cols, column=idx % cols, sticky="nsew",
                      padx=pad, pady=pad)
            self.cards[model["key"]] = card
            if model["key"] == self.selected_key:
                card.set_selected(True)
        self._inner.update_idletasks()
        self._canvas.configure(scrollregion=self._canvas.bbox("all"))

    # ── Model building ────────────────────────────────────────────────────────
    def _build_models(self) -> list:
        game = self.game.get()
        valid = PC.validate_game_root(game)["ok"] if game else False
        try:
            running_now = bool(self.running())
        except PC.PlaytestError:
            running_now = True
        installed = []
        if valid:
            try:
                installed = PC.installed_state(game).get("packages") or []
            except Exception:
                installed = []
        installed_titles = {str(p.get("version") or "").casefold() for p in installed}
        self._installed_mods, self._loader = [], {"active": False, "reasons": []}
        if valid:
            try:
                self._installed_mods = PC.installed_mods(game)
                self._loader = PC.unsigned_loader_state(game)
            except Exception:
                self._installed_mods = []

        grouped = {}
        others = []
        for pkg in _dedupe_packages(self.packages):
            key = pkg.get("map_key")
            if key:
                grouped.setdefault(key, []).append(pkg)
                continue
            hay = ("%s %s" % (pkg.get("title") or "", pkg.get("name") or "")).lower()
            if re.search(r"\bguns?\b|\bweapons?\b", hay):
                others.append(pkg)
            else:
                grouped.setdefault("pkg:" + Path(str(pkg.get("name") or "package")).stem, []).append(pkg)
        self.other_packages = others

        builds_by_key = {}
        for b in self.mod_folders:
            builds_by_key.setdefault(b.get("map_key") or _build_map_key(b), []).append(b)

        models = []
        for spec in MAP_CATALOGUE:
            group = grouped.pop(spec["key"], [])
            models.append(self._model_for(spec, group, installed_titles, valid, running_now,
                                          builds_by_key.pop(spec["key"], [])))
        for key, group in grouped.items():
            spec = {"key": key, "name": group[0].get("title") or Path(group[0].get("name", key)).stem,
                    "source_game": "", "map_type": "Package", "photo": None,
                    "photo_caption": "No genuine screenshot yet"}
            models.append(self._model_for(spec, group, installed_titles, valid, running_now,
                                          builds_by_key.pop(key, [])))
        for key, builds in builds_by_key.items():
            spec = {"key": key, "name": builds[0].get("title") or builds[0].get("name") or key,
                    "source_game": "", "map_type": "Own-map build", "photo": None,
                    "photo_caption": "No genuine screenshot yet"}
            models.append(self._model_for(spec, [], installed_titles, valid, running_now, builds))
        godot = PL.find_godot()
        for m in self.standalones:
            models.append(self._standalone_model(m, godot))

        models.sort(key=lambda x: (0 if x["status"] in ("READY", "INSTALLED") else 1,
                                   0 if x["status"] != MISSING_PACKAGE else 1, x["name"].casefold()))
        return models

    @staticmethod
    def _build_lines(builds) -> tuple:
        """(reason text, repairable list) for own_map builds of one map. Best (most collision) build first."""
        if not builds:
            return "", []
        ranked = sorted(builds, key=lambda b: -((b.get("collision") or {}).get("total_bodies") or 0))
        best = ranked[0]
        collapsed = [b for b in builds if any(p.get("code") == "collision_collapsed" for p in b.get("problems") or [])]
        text = "Independent BO7 build%s found (%d): best %s (%s collision bodies) is not loadable: %s" % (
            "s" if len(builds) > 1 else "", len(builds), best.get("path"),
            (best.get("collision") or {}).get("total_bodies"), MF.summary(best, limit=3))
        if collapsed:
            text += " Collision collapsed in: %s." % ", ".join(
                "%s (%s bodies)" % (b.get("build"), (b.get("collision") or {}).get("total_bodies")) for b in collapsed)
        repairable = [{"path": b.get("path"), "problems": b.get("repairable")} for b in builds if b.get("repairable")]
        return text, repairable

    @staticmethod
    def _modes_text(has_pkg, has_builds, pkg_ready, two_pc) -> tuple:
        modes = ["Hybrid BO7 package: %s" % ("ready" if pkg_ready else ("blocked" if has_pkg else "none")),
                 "Independent BO7: %s" % ("blocked (no authorized loading route)" if has_builds else "none"),
                 "Standalone: none"]
        online = ("Offline: %s · Online/private co-op: %s" % (
            "after install, through your own BO7" if pkg_ready else "not available",
            "two-PC tested" if two_pc else "not verified (needs a two-PC session)"))
        return "Modes — " + " · ".join(modes), online

    def _standalone_model(self, m, godot) -> dict:
        photo, caption = _standalone_photo(m.get("map_key"), m.get("name"))
        role = m.get("role") or "map"
        smoke = m.get("smoke") or {}
        status, reason, actionable = "READY", "", True
        if not m.get("playable"):
            status, actionable = UNSUPPORTED, False
            reason = "Project is incomplete: " + ", ".join(
                list(m.get("missing_files") or []) + list(m.get("missing_scripts") or []))[:180]
        elif not godot and not m.get("exported_exe"):
            status, actionable = MISSING_RUNTIME, False
            reason = ("Godot 4 was not found on this PC. The project itself is complete. Install Godot 4.3 from "
                      "godotengine.org (or winget install GodotEngine.GodotEngine) and set BW_GODOT_EXE if it is "
                      "not on PATH.")
        elif smoke and not smoke.get("ok"):
            status, actionable = UNSUPPORTED, False
            reason = "Headless test failed: %s" % ("; ".join(smoke.get("script_errors") or [])
                                                   or smoke.get("error") or "exit %s" % smoke.get("returncode"))[:220]
        elif smoke:
            warn = len(smoke.get("warnings") or [])
            reason = "Runs without BO7: %s frames headless, exit 0, no script errors%s (tested %s)." % (
                smoke.get("frames"), ", %d engine warning%s" % (warn, "" if warn == 1 else "s") if warn else "",
                smoke.get("tested", "?"))
        else:
            reason = "Project complete; not smoke-tested yet (press Refresh)."
        coop = m.get("coop") or "offline_only"
        return {
            "key": "standalone:" + str(m.get("map_key")), "kind": "standalone",
            "name": m.get("name") or str(m.get("map_key")), "source_game": m.get("game") or "standalone",
            "map_type": "Standalone hub" if role == "selector" else "Standalone", "photo": photo,
            "photo_caption": caption, "status": status, "reason": reason,
            "version": str(m.get("version") or ""), "installed": False,
            "actionable": actionable, "pkg": None, "standalone": m, "repairable": [],
            "modes_text": "Modes — Standalone (Godot, independent of BO7): %s · Hybrid BO7: n/a · Independent BO7: n/a"
                          % ("ready" if actionable else "blocked"),
            "online_text": "Offline: %s · Online/private co-op: %s" % (
                "yes" if actionable else "no",
                "LAN co-op code present, not verified with two PCs" if coop == "lan_code_present" else "offline only"),
        }

    def _model_for(self, spec, group, installed_titles, game_valid=False, running_now=False, builds=()) -> dict:
        model = {"key": spec["key"], "kind": "package", "name": spec["name"],
                 "source_game": spec.get("source_game", ""), "map_type": spec.get("map_type", ""),
                 "photo": spec.get("photo"), "photo_caption": spec.get("photo_caption", ""),
                 "pkg": None, "standalone": None, "version": "", "installed": False,
                 "status": MISSING_PACKAGE, "reason": "", "actionable": False,
                 "builds": list(builds), "repairable": []}
        build_text, model["repairable"] = self._build_lines(builds)
        try:
            self._finish_package_model(model, spec, group, installed_titles, game_valid, running_now)
            if model["status"] not in ("READY", "INSTALLED"):
                self._apply_installed_mod(model, spec, running_now)
        finally:
            pkg = model.get("pkg") or {}
            model["modes_text"], model["online_text"] = self._modes_text(
                bool(group) or bool(model.get("installed_mod")), bool(builds),
                model["status"] in ("READY", "INSTALLED"), bool(pkg.get("two_players_tested")))
            if build_text:
                if model["status"] in (MISSING_PACKAGE, "IN DEVELOPMENT"):
                    best = max(builds, key=lambda b: (b.get("collision") or {}).get("total_bodies") or 0)
                    model["status"] = _build_status(best)
                    model["reason"] = build_text
                else:
                    model["reason"] = (model["reason"] + " " + build_text).strip()
        return model

    def _apply_installed_mod(self, model, spec, running_now):
        """An already-installed plain script mod for this map (e.g. Kino Hybrid) with a real readiness check."""
        mods = [m for m in getattr(self, "_installed_mods", []) or [] if m.get("readable")
                and _pkg_map_key({"title": m.get("name"), "name": m.get("folder")}) == spec["key"]]
        if not mods:
            return
        mods.sort(key=lambda m: (not m.get("supported_route"), not m.get("enabled"), m.get("folder")))
        mod = mods[0]
        state = PC.installed_mod_ready(self.game.get(), mod["folder"], running=lambda: running_now)
        prior = model.get("reason") or ""
        model["installed_mod"] = mod
        model["version"] = model.get("version") or mod.get("version") or ""
        if state["ready"]:
            model["status"], model["actionable"], model["installed"] = "INSTALLED", True, True
            model["reason"] = ("Script-only hybrid mod '%s' is installed and enabled; no unsigned loader is active. "
                               "PLAY opens KronosLauncher. %s" % (mod["folder"], mod.get("description", "")[:220]))
        else:
            reasons = state["reasons"]
            if any("Unsigned loader active" in r for r in reasons):
                model["status"] = LOADING_RESTRICTION
            elif any("already running" in r for r in reasons) and len(reasons) == 1:
                model["status"] = "INSTALLED"
            elif any("KronosLauncher" in r or "Kronos here" in r for r in reasons):
                model["status"] = MISSING_RUNTIME
            else:
                model["status"] = UNSUPPORTED
            model["actionable"] = False
            model["reason"] = "Installed mod '%s' is not ready: %s" % (mod["folder"], " ".join(reasons)[:300])
        if prior and model.get("pkg"):
            model["reason"] += " (PLAYTEST package: %s)" % prior[:160]

    def _finish_package_model(self, model, spec, group, installed_titles, game_valid, running_now):
        if not group:
            model["reason"] = ("No PLAYTEST_*.zip for this map was found in the package folder. "
                               "Put the package there and press Refresh.")
            if spec.get("map_type") == "In Development":
                model["status"] = "IN DEVELOPMENT"
            return model
        if len(group) > 1:
            names = ", ".join(str(g.get("name")) for g in group[:4])
            model["status"] = "AMBIGUOUS"
            model["reason"] = "More than one package matches this map: %s. Remove the duplicates; PLAY will not guess." % names
            return model

        pkg = group[0]
        model["pkg"] = pkg
        model["version"] = str(pkg.get("version") or "")
        title = str(pkg.get("title") or "").casefold()
        model["installed"] = bool(title and title in installed_titles)
        if str(pkg.get("integrity")) != "ok":
            model["status"] = INTEGRITY_FAILURE
            model["reason"] = "Package failed its integrity check: " + "; ".join(
                str(x) for x in (pkg.get("problems") or ["unknown problem"]))[:240]
        elif pkg.get("refusals"):
            model["status"] = _refusal_status(pkg.get("refusals"))
            model["reason"] = "Cannot install: " + _refusal_summary(pkg.get("refusals"))
        elif pkg.get("playable"):
            model["status"] = "INSTALLED" if model["installed"] else "READY"
            if model["installed"]:
                model["reason"] = "Installed. PLAY opens KronosLauncher; nothing is reinstalled."
            else:
                model["reason"] = "Package verified. PLAY installs only this map, then opens KronosLauncher."
            model["actionable"] = True
        else:
            model["status"] = UNSUPPORTED
            model["reason"] = "Package did not pass its checks."

        if model["actionable"]:
            if not game_valid:
                model["actionable"] = False
                model["status"] = MISSING_RUNTIME
                model["reason"] = "Package verified, but no BO7/Kronos folder is set. Set it in Advanced Options. " + " ".join(
                    PC.validate_game_root(self.game.get())["problems"])
            elif not PC.validate_game_root(self.game.get()).get("has_launcher"):
                model["actionable"] = False
                model["status"] = MISSING_RUNTIME
                model["reason"] = "Package verified, but KronosLauncher.exe is not in the BO7 folder."
            elif running_now:
                model["actionable"] = False
                model["reason"] = "BO7 is running. Close it before installing or launching."
        return model

    # ── Discovery ─────────────────────────────────────────────────────────────
    def _cache_result(self):
        if not self.persist:
            return None
        cache = _load_cache()
        if (cache.get("cache_version") == CACHE_VERSION
                and cache.get("root") == self._playtest_root
                and cache.get("policy_fingerprint") == PC._policy_fingerprint()
                and cache.get("signature") == _root_signature(self._playtest_root)):
            res = cache.get("result") or {}
            for pkg in res.get("packages", []):
                if "map_key" not in pkg:
                    pkg["map_key"] = _pkg_map_key(pkg)
            return res
        return None

    def discover(self):
        self._work("Checking packages (hash + policy)", self._scan, kind="pkgs")

    def _scan(self):
        cached = self._cache_result()
        if cached:
            res = cached
        else:
            signature = _root_signature(self._playtest_root)   # before the scan: a mid-scan swap cannot poison the cache
            res = _discover_packages_with_keys(self._playtest_root)
            if self.persist and not res.get("error"):
                keep = {k: v for k, v in res.items() if k != "mod_folders"}
                _save_cache({"cache_version": CACHE_VERSION, "root": self._playtest_root,
                             "policy_fingerprint": PC._policy_fingerprint(), "signature": signature,
                             "result": keep, "saved": time.time()})
        if self.persist:
            res["mod_folders"] = _live_mod_folders(self._playtest_root)
            _attach_smoke(res.get("standalone") or [])
        return res

    def _apply_discovery(self, res: dict, quiet=False):
        self.packages = list(res.get("packages") or [])
        for pkg in self.packages:
            if "map_key" not in pkg:
                pkg["map_key"] = _pkg_map_key(pkg)
        self.standalones = list(res.get("standalone") or [])
        if "mod_folders" in res:
            self.mod_folders = list(res.get("mod_folders") or [])
            for b in self.mod_folders:
                b.setdefault("map_key", _build_map_key(b))
        self.discovered = self.packages + self.standalones
        err = res.get("error")
        if err and not quiet:
            self.say("Discovery: " + err)
        elif not quiet:
            self.say("Found %d package(s), %d own-map build(s) and %d standalone map(s)." % (
                len(self.packages), len(self.mod_folders), len(self.standalones)))
        self.models = self._build_models()
        if hasattr(self, "other_lbl"):
            lines = []
            for p in self.other_packages:
                state = "blocked by policy" if p.get("refusals") else (
                    "verified" if p.get("playable") else "failed checks")
                lines.append("• %s %s (%s)" % (p.get("title") or p.get("name"), p.get("version") or "",
                                              state))
            self.other_lbl.configure(text=("Other packages found (not maps):\n" + "\n".join(lines))
                                     if lines else "")
        self._render_gallery()
        self.refresh()

    # ── Event plumbing ────────────────────────────────────────────────────────
    def say(self, text: str):
        if not hasattr(self, "log"):
            return
        self.log.configure(state="normal")
        self.log.insert("end", text.rstrip() + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _work(self, label: str, fn, kind="ok"):
        if self.busy:
            return
        self.busy = True
        self._busy_label = label
        self.refresh()
        self.say(label + " …")

        def run():
            try:
                self.events.put((kind, fn()))
            except PC.PlaytestError as exc:
                self.events.put(("err", str(exc)))
            except Exception as exc:
                self.events.put(("err", "%s: %s" % (type(exc).__name__, exc)))
        threading.Thread(target=run, daemon=True).start()

    def _drain(self):
        try:
            while True:
                question, box, done = self.questions.get_nowait()
                try:
                    box["yes"] = bool(messagebox.askyesno(APP, question, parent=self.root))
                finally:
                    done.set()
        except queue.Empty:
            pass
        try:
            while True:
                kind, payload = self.events.get_nowait()
                if kind == "message":   # a progress line: the task is still running, keep it busy
                    self.say(str(payload))
                    continue
                self.busy = False
                if kind == "err":
                    self.say("PROBLEM: " + str(payload))
                    messagebox.showerror(APP, str(payload), parent=self.root)
                elif kind == "pkgs":
                    self._apply_discovery(payload)
                else:
                    self.say(str(payload) if payload is not None else "done")
                self.refresh()
        except queue.Empty:
            pass
        try:
            if self.root.winfo_exists():
                self.root.after(150, self._drain)
        except tk.TclError:
            pass

    def _ask(self, question: str) -> bool:
        box = {"yes": False}
        done = threading.Event()
        self.questions.put((question, box, done))
        done.wait()
        return bool(box.get("yes"))

    def _log_async(self, text: str):
        self.events.put(("message", text))

    # ── Selection and PLAY ────────────────────────────────────────────────────
    def _select(self, card: MapCard):
        if self.selected_key and self.selected_key in self.cards:
            self.cards[self.selected_key].set_selected(False)
        self.selected_key = card.model["key"]
        card.set_selected(True)

    def _straight_changed(self):
        if self.straight.get():
            self.say("Launch straight into map is ON: PLAY leaves a one-shot start request for the Blackwing Menu, "
                     "opens KronosLauncher minimized and presses its Play button; inside BO7 the Blackwing Menu "
                     "starts the map (countdown, Esc cancels). Kronos runs underneath (it still starts BO7). "
                     "Not seen live yet: marked UNVERIFIED.")
        else:
            self.say("Launch straight into map is OFF: PLAY opens KronosLauncher as before.")
        if self.persist:
            self._save()

    def _busy_message(self) -> str:
        label = self._busy_label or ""
        if label.startswith("Checking packages"):
            return "Still scanning, PLAY will be ready in a moment."
        return "Still working on: %s. PLAY will be ready when it finishes." % (label or "the last task")

    def _straight_route_for(self, model):
        if not self.straight.get() or not model:
            return None
        route = PC.straight_route(model.get("key"))
        if route is None:
            self._log_async("Launch straight into map: no menu route for %s yet; using the normal launcher." %
                            model.get("name"))
        return route

    @staticmethod
    def _straight_question(model, route) -> str:
        try:
            idle = int(PC._atc().SAFETY.get("idle_seconds") or 0)
        except Exception:  # noqa: BLE001
            idle = 0
        lines = ["Launch straight into %s?" % model["name"], "",
                 "• KronosLauncher opens minimized; it comes up briefly so its Play button can be pressed for you, "
                 "then it is minimized again.",
                 "• Kronos runs underneath: it still starts BO7. This is not independent map loading.",
                 "• BO7 itself is never clicked (it runs as administrator). A one-shot request tells our Blackwing "
                 "Menu which map to start; at the Zombies menu it shows 'Blackwing: starting %s from the Playtest "
                 "Center' with a short countdown. Press Esc (or B) there to cancel." % model["name"],
                 "• If BO7 stops at the game mode select, pick ZOMBIES yourself; the map then starts.",
                 "• Do not touch mouse or keyboard while the launcher is clicked%s. Hold Esc for 2 seconds to stop." % (
                     " (it waits until you have been idle %d s)" % idle if idle else ""),
                 "• Security / UAC prompts are never clicked; the run stops instead."]
        if route.get("unverified"):
            lines += ["", "UNVERIFIED (not seen live yet): " + "; ".join(route["unverified"]) +
                      ". If the wrong map opens, leave the match and tell us."]
        return "\n".join(lines)

    def _run_straight(self, game, model, route, folder=None) -> str:
        """Runs in the worker thread after the owner confirmed (game read on the Tk thread). Returns the log text."""
        res = PC.run_straight_to_map(game, route["key"], folder=folder, authorized=True,
                                     running=self.running, starter=self.starter, log=self._log_async)
        text = "Straight into %s: %s. %s" % (model["name"], res["result"], res["note"])
        if res.get("unverified"):
            text += " UNVERIFIED: " + "; ".join(res["unverified"]) + "."
        if res.get("folder"):
            text += " Run report: %s" % res["folder"]
        return text

    def one_click_play(self, model=None):
        if self.busy:
            msg = self._busy_message()
            self.say(msg)
            messagebox.showinfo(APP, msg, parent=self.root)
            return
        if model is None:
            model = next((m for m in self.models if m["key"] == self.selected_key), None)
        if not model:
            messagebox.showinfo(APP, "Choose a map first.", parent=self.root)
            return
        if model["kind"] == "standalone":
            return self._play_standalone(model)
        if not self._preflight_ok():
            return
        if model.get("installed_mod") and not model.get("pkg") or (
                model.get("installed_mod") and model["status"] == "INSTALLED" and model.get("pkg", {}).get("refusals")):
            return self._play_installed_mod(model)
        if model["status"] not in ("READY", "INSTALLED") or not model.get("pkg"):
            messagebox.showerror(APP, "%s\n\n%s" % (model["name"], model.get("reason") or "Not ready."),
                                 parent=self.root)
            return
        game = self.game.get()
        g = PC.validate_game_root(game) if game else {"ok": False, "problems": ["Pick the BO7 folder."]}
        if not g["ok"]:
            messagebox.showerror(APP, "\n".join(g["problems"]), parent=self.root)
            return
        try:
            if self.running():
                messagebox.showerror(APP, "BO7 is running. Close it first; nothing was changed.", parent=self.root)
                return
        except PC.PlaytestError as exc:
            messagebox.showerror(APP, str(exc), parent=self.root)
            return

        pkg = model["pkg"]
        zip_path = str(pkg.get("zip") or "")
        expected = str(pkg.get("title") or "")
        route = self._straight_route_for(model)      # Tk variable: read here, never in the worker thread

        def go():
            PC.check_install_space(game, zip_path)
            stage = Path(tempfile.mkdtemp(prefix="play_%s_" % re.sub(r"\W+", "_", model["key"]),
                                          dir=str(PC.stage_root())))
            self._log_async("Verifying %s …" % (expected or os.path.basename(zip_path)))
            staged = PC.stage_package(zip_path, stage)
            info = PC.package_info(staged)
            title = str(info.get("title") or expected)
            installed = PC.installed_state(game)
            titles = {str(x.get("version") or "").casefold() for x in installed.get("packages") or []}
            if title.casefold() not in titles:
                if installed.get("installed"):
                    old = ", ".join(str(x.get("version")) for x in installed.get("packages") or [])
                    if not self._ask("A different map is installed (%s).\n\nRemove it and install '%s' instead?" % (old, title)):
                        return "Cancelled. Nothing was changed."
                    self._log_async("Removing the previously installed package …")
                    rm = PC.remove(game, running=self.running)
                    if not rm.get("ok"):
                        return rm.get("message") or "Could not remove the previous package."
                if not self._ask("Install '%s' now?\n\n"
                                 "• BO7 must stay closed (checked automatically).\n"
                                 "• The game folder is backed up and can be fully restored.\n"
                                 "• Only this map's declared folders are touched." % title):
                    return "Installation cancelled."
                self._log_async("Installing %s …" % title)
                snap = PC.snapshot(game)
                res = PC.install(staged, game, running=self.running)
                if not res.get("ok"):
                    return res.get("message") or "Install failed."
                self.snapshot_before = snap
                self.stage_root = staged
                self._log_async("Installed %s." % title)
                try:
                    rep = DC.build_ai_report(game_root=game, package_zip=zip_path)
                    self._log_async("Diagnostic report stored (id %s)." % rep.get("report_id", "?"))
                except Exception as exc:
                    self._log_async("Diagnostics skipped: %s" % exc)
            if route:
                if not self._ask(self._straight_question(model, route)):
                    return "Ready. Launch cancelled; press PLAY again when you want to start."
                return self._run_straight(game, model, route)
            if not self._ask("Open KronosLauncher now?\n\nStart BO7 there, then go to:\n%s" %
                             info.get("way", "Zombies > Select Match > CUSTOM MAPS")):
                return "Ready. Launch cancelled; press PLAY again when you want to start."
            note = PC.play(game, self.running, self.starter)["note"]
            return note

        self._work("PLAY: %s" % model["name"], go)

    def play(self):
        """Open KronosLauncher for whatever the Playtest Center installed. Never starts BO7 itself."""
        game = self.game.get()
        g = PC.validate_game_root(game) if game else {"ok": False, "problems": ["Pick the BO7 folder."]}
        if not g["ok"]:
            messagebox.showerror(APP, "\n".join(g["problems"]), parent=self.root)
            return
        try:
            state = PC.installed_state(game)
            if not state.get("installed"):
                messagebox.showerror(APP, "No play-test package is installed yet. Press PLAY on a map first.",
                                     parent=self.root)
                return
            ready = PC.play_ready(game, self.running)
            if not ready["ready"]:
                messagebox.showerror(APP, " ".join(ready["reasons"]), parent=self.root)
                return
        except PC.PlaytestError as exc:
            messagebox.showerror(APP, str(exc), parent=self.root)
            return
        if not messagebox.askyesno(APP, "Open KronosLauncher now? BO7 itself is started by you, in the launcher.",
                                   parent=self.root):
            return
        try:
            result = PC.play(game, self.running, self.starter)
            self.say(result["note"])
        except PC.PlaytestError as exc:
            messagebox.showerror(APP, str(exc), parent=self.root)

    def _play_installed_mod(self, model):
        mod = model.get("installed_mod") or {}
        if not model.get("actionable"):
            messagebox.showerror(APP, "%s\n\n%s" % (model["name"], model.get("reason") or "Not ready."), parent=self.root)
            return
        route = self._straight_route_for(model)
        if route:
            if not messagebox.askyesno(APP, self._straight_question(model, route), parent=self.root):
                return
            game = self.game.get()
            self._work("Straight into %s" % model["name"],
                       lambda: self._run_straight(game, model, route, folder=mod["folder"]))
            return
        if not messagebox.askyesno(APP, "Open KronosLauncher for %s?\n\nInstalled mod: %s\n%s\n\nBO7 itself is started "
                                   "by you in the launcher." % (model["name"], mod.get("folder"),
                                                                mod.get("description", "")[:300]), parent=self.root):
            return
        try:
            res = PC.play_installed_mod(self.game.get(), mod["folder"], self.running, self.starter)
            self.say(res["note"])
        except PC.PlaytestError as exc:
            messagebox.showerror(APP, str(exc), parent=self.root)

    def _play_standalone(self, model):
        cand = model.get("standalone") or {}
        if not cand.get("playable"):
            messagebox.showerror(APP, "%s is not ready yet." % model["name"], parent=self.root)
            return

        if not model.get("actionable"):
            messagebox.showerror(APP, "%s\n\n%s" % (model["name"], model.get("reason") or "Not ready."),
                                 parent=self.root)
            return

        def go():
            explicit = self._godot_exe if self._godot_exe and self._godot_exe != "godot" else None
            cfg = PL.play_command(str(cand.get("path") or ""), godot_exe=explicit)
            if not cfg.get("ok"):
                return "Cannot launch standalone: %s" % cfg.get("error")
            # a normal game window for the player; BO7 is not involved
            self.starter(cfg["command"], cwd=str(cfg.get("cwd") or "."))
            try:
                PL.record_standalone_session(str(cand.get("map_key")), str(cand.get("name")),
                                             {"ok": True, "event": "opened", "godot": cfg.get("godot")})
            except Exception:
                pass
            return "Opened '%s' in its own Godot window (independent of BO7)." % model["name"]
        self._work("Launching standalone", go)

    def repair_builds(self, model):
        """Fix only problems marked repairable (manifest paths). Never touches map binaries or the game."""
        items = model.get("repairable") or []
        if not items or self.busy:
            return
        lines = []
        for it in items:
            for p in it.get("problems") or []:
                lines.append("• %s\n   %s" % (it.get("path"), p.get("detail")))
        if not messagebox.askyesno(APP, "Repair these manifest problems?\n\n%s\n\nmod.json is backed up first. "
                                   "Security refusals are not changed." % "\n".join(lines[:8]), parent=self.root):
            return

        def go():
            out = []
            for it in items:
                r = MF.repair_manifest(it["path"])
                out.append(r.get("message") or str(r))
            res = self._scan()
            self.events.put(("pkgs", res))
            return "\n".join(out)
        self._work("Repairing manifests", go)

    # ── Manual (Advanced) operations ──────────────────────────────────────────
    def pick_game(self):
        p = filedialog.askdirectory(parent=self.root, title="Pick the folder that holds KronosLauncher.exe")
        if p:
            self.game.set(p)
            self._rescan_models()
            self.refresh()

    def pick_pkg_dir(self):
        p = filedialog.askdirectory(parent=self.root, title="Pick the folder with PLAYTEST_*.zip packages")
        if p:
            self.pkg_dir.set(p)
            self._playtest_root = p
            if self.persist:
                self._save()
            self.discover()

    def pick_zip(self):
        p = filedialog.askopenfilename(parent=self.root, filetypes=[("Playtest package", "*.zip")])
        if p:
            self.zip.set(p)
            self.stage_root = None
            self.refresh()

    def check_pkg(self):
        zip_path = self.zip.get()
        if not zip_path:
            return

        def go():
            stage = Path(tempfile.mkdtemp(prefix="manual_", dir=str(PC.stage_root())))
            self.stage_root = PC.stage_package(zip_path, stage)
            info = PC.package_info(self.stage_root)
            decision = PC.policy.evaluate_staged(self.stage_root)
            if not decision.get("allowed"):
                return "Package is intact, but the install policy refuses it: %s" % _refusal_summary(decision.get("refusals"))
            return "Package OK and policy-allowed: %s (%s)." % (info.get("title"), info.get("version"))
        self._work("Checking package", go)

    def install(self):
        game, stage = self.game.get(), self.stage_root
        if not stage:
            messagebox.showinfo(APP, "Check a package first.", parent=self.root)
            return

        def go():
            self.snapshot_before = PC.snapshot(game)
            res = PC.install(stage, game, running=self.running)
            if not res.get("ok"):
                return res.get("message") or "Install failed."
            try:
                rep = DC.build_ai_report(game_root=game, package_zip=str(self.zip.get()))
                return "Installed. Report id %s." % rep.get("report_id", "?")
            except Exception as exc:
                return "Installed. Diagnostics skipped: %s" % exc
        self._work("Installing", go)

    def remove(self):
        if not messagebox.askyesno(APP, "Remove the installed test package and restore the game folder?",
                                   parent=self.root):
            return
        game = self.game.get()

        def go():
            res = PC.remove(game, running=self.running)
            return res.get("message") or "Removed."
        self._work("Removing", go)

    def report_problem(self):
        game = self.game.get()
        g = PC.validate_game_root(game) if game else {"ok": False, "problems": ["No folder set"]}
        lines = ["Blackwing Playtest Center — Problem Report", "",
                 "BO7 folder: %s (valid: %s)" % (game, g["ok"]),
                 "BO7 running: %s" % bool(self.running()),
                 "Package folder: %s" % self._playtest_root,
                 "Selected map: %s" % (self.selected_key or "none"),
                 "Manual package: %s" % self.zip.get(),
                 "Stage root: %s" % self.stage_root, ""]
        try:
            lines += ["Package roots scanned:"] + ["  " + r for r in PC.playtest_roots(self._playtest_root)] + [""]
        except Exception as exc:
            lines += ["  (root error: %s)" % exc, ""]
        if self.packages:
            lines.append("Discovered packages:")
            for p in self.packages:
                if p.get("policy_allowed"):
                    state = "READY"
                elif p.get("refusals"):
                    state = "BLOCKED: " + _refusal_summary(p.get("refusals"))
                elif p.get("integrity") == "ok":
                    state = "NOT EVALUATED"
                else:
                    state = "FAILED: " + ("; ".join(p.get("problems") or []) or p.get("integrity") or "?")
                lines.append("  %s %s — %s" % (p.get("title") or p.get("name"), p.get("version") or "", state))
            lines.append("")
        if self.mod_folders:
            lines.append("Own-map builds (exact source paths):")
            for b in self.mod_folders:
                lines.append("  %s  [%s, %s collision bodies]" % (b.get("path"), b.get("title") or b.get("name"),
                                                                  (b.get("collision") or {}).get("total_bodies")))
                for p in b.get("problems") or []:
                    lines.append("      - %s%s: %s" % (p.get("code"), " (repairable)" if p.get("repairable") else "",
                                                       p.get("detail")))
            lines.append("")
        if self.models:
            lines.append("Gallery status:")
            for m in self.models:
                if m.get("kind") == "standalone":
                    detail = "standalone (%s)" % m.get("status")
                elif m.get("status") in ("READY", "INSTALLED"):
                    detail = m["status"]
                elif m.get("pkg") and m["pkg"].get("refusals"):
                    detail = "BLOCKED: " + _refusal_summary(m["pkg"].get("refusals"))
                else:
                    detail = m.get("reason") or m.get("status") or "not available"
                lines.append("  %s: %s" % (m.get("name"), detail))
            lines.append("")
        try:
            hist = PC.list_history(game_root=game)
            lines += ["Install history:"] + (
                ["  %s | %s | %s" % (h.get("created", ""), h.get("package", ""), h.get("state", "")) for h in hist]
                if hist else ["  (none)"])
        except Exception as exc:
            lines.append("  (history error: %s)" % exc)
        self._text_dialog("Problem Report", "\n".join(lines))

    def show_history(self):
        game = self.game.get()
        try:
            history = PC.list_history(game_root=game)
        except Exception as exc:
            messagebox.showerror(APP, "Cannot read history: %s" % exc, parent=self.root)
            return
        text = "No install history." if not history else "\n".join(
            "%s | %s | %s | %s" % (h.get("created", ""), h.get("package", ""), h.get("state", ""),
                                   ", ".join(h.get("folders", []))) for h in history)
        self._text_dialog("Install History", text, recover=game)

    # ---------------------------------------------------------------- Blocker Doctor (diagnostics + verified repairs)
    def _doctor_findings(self, full=True):
        game = Path(self.game.get() or BD.DEFAULT_GAME)
        if full:
            return BD.diagnose(game)
        # pre-launch subset; the game root itself is validated by PLAY
        return BD.check_unsigned_loader(game) + BD.check_conflicts(game) + BD.check_gscc(game)

    def _preflight_ok(self) -> bool:
        """Before a BO7 launch: catch our own config problems (unsigned loader on, conflicting mods, rejected
        scripts). Offer the verified repair; external restrictions never block here and are never 'repaired'."""
        if not self.preflight:
            return True
        try:
            bad = [f for f in self._doctor_findings(full=False) if f.kind == "INTERNAL" and f.severity == "RED"]
        except Exception as exc:                       # the doctor must never stop a launch by crashing
            self.say("Pre-launch check skipped: %s" % exc)
            return True
        if not bad:
            return True
        text = "\n".join("- %s: %s" % (f.title, f.detail) for f in bad)
        unsigned = [f for f in bad if f.id in UNSIGNED_LOADER_FINDINGS]
        if unsigned:
            # owner rule 2026-12-06: launch-anyway must never allow unsigned loading. Repair or do not launch.
            if not messagebox.askyesno(
                    APP, "Pre-launch check found an unsigned loader:\n\n%s\n\nThe launch is blocked until it is "
                         "repaired. Repair now (backed up, re-checked)?\n\nNo = do not launch" % text,
                    parent=self.root):
                self.say("Launch blocked: unsigned loader present (" + ", ".join(f.id for f in unsigned) + ").")
                return False
            if not self._apply_repairs(unsigned):
                return False
            bad = [f for f in bad if f.id not in UNSIGNED_LOADER_FINDINGS]
            if not bad:
                return True
            text = "\n".join("- %s: %s" % (f.title, f.detail) for f in bad)
        fixable = [f for f in bad if f.repair]
        if fixable:
            ans = messagebox.askyesnocancel(
                APP, "Pre-launch check found problems:\n\n%s\n\nYes = repair them now (backed up, re-checked)\n"
                     "No = launch unchanged (results will NOT count as a supported test)\nCancel = stop" % text,
                parent=self.root)
            if ans is None:
                return False
            if ans:
                return self._apply_repairs(fixable)
            self.say("Launching with unresolved pre-launch problems (owner's choice): " +
                     ", ".join(f.id for f in bad))
            return True
        return messagebox.askokcancel(APP, "Pre-launch check found problems with no automatic repair:\n\n%s"
                                           "\n\nLaunch anyway?" % text, parent=self.root)

    def _apply_repairs(self, findings) -> bool:
        game = Path(self.game.get() or BD.DEFAULT_GAME)
        lines, ok = [], True
        for f in findings:
            r = BD.repair(game, f, running=self.running)
            ok = ok and bool(r.get("ok"))
            lines.append("%s: %s%s" % (f.title, "repaired and re-checked" if r.get("ok") else
                                       "NOT repaired (%s)" % (r.get("why") or "re-check failed"),
                                       ("  [backup %s]" % r["backup"]) if r.get("backup") else ""))
        for ln in lines:
            self.say(ln)
        messagebox.showinfo(APP, "\n".join(lines), parent=self.root)
        return ok

    def diagnostics_text(self, findings) -> str:
        order = {"INTERNAL": 0, "EXTERNAL": 1, "OK": 2}
        rows = []
        for f in sorted(findings, key=lambda f: (order.get(f.kind, 3), f.severity != "RED")):
            rows.append("[%s %s] %s" % (f.kind, f.severity, f.title))
            if f.detail:
                rows.append("    " + f.detail)
            for e in f.evidence[:6]:
                rows.append("      - %s" % e)
            if f.fix and f.kind != "OK":
                rows.append("    Route: " + f.fix)
        rows += ["", "INTERNAL = ours to fix. EXTERNAL = outside our code (signatures, approvals); never auto-repaired.",
                 "Statuses in docs/BLOCKER_LEDGER.md are not changed here."]
        return "\n".join(rows)

    def show_diagnostics(self):
        try:
            findings = self._doctor_findings(full=True)
        except Exception as exc:
            messagebox.showerror(APP, "Diagnostics failed: %s" % exc, parent=self.root)
            return
        fixable = [f for f in findings if f.repair and f.kind == "INTERNAL"]
        self._text_dialog("Diagnostics (Blocker Doctor)", self.diagnostics_text(findings),
                          repair=(lambda dlg: (self._apply_repairs(fixable), dlg.destroy())) if fixable else None)

    def show_performance(self):
        import playtest_perf_panel as PP
        model = next((m for m in self.models if m.get("key") == self.selected_key), None)
        try:
            PP.open_panel(self.root, self.th, model, say=lambda t: self.root.after(0, lambda: self.say(t)))
        except Exception as exc:
            messagebox.showerror(APP, "Performance panel failed: %s" % exc, parent=self.root)

    def _text_dialog(self, title, text, recover=None, repair=None):
        th = self.th
        dlg = tk.Toplevel(self.root)
        dlg.title(title)
        dlg.configure(bg=th["bg"])
        dlg.geometry("760x420")
        txt = tk.Text(dlg, bg=th["log_bg"], fg=th["fg"], relief="flat", wrap="word",
                      font=("Consolas", 9))
        txt.pack(padx=14, pady=14, fill="both", expand=True)
        txt.insert("1.0", text)
        txt.configure(state="disabled")
        btns = tk.Frame(dlg, bg=th["bg"])
        btns.pack(pady=(0, 14))
        if repair:
            tk.Button(btns, text="Repair config issues", command=lambda: repair(dlg),
                      bg=th["panel"], fg=th["fg"], relief="flat", padx=12, pady=6).pack(side="left", padx=6)
        if recover:
            tk.Button(btns, text="Recover interrupted", command=lambda: self._recover(dlg, recover),
                      bg=th["panel"], fg=th["fg"], relief="flat", padx=12, pady=6).pack(side="left", padx=6)
        tk.Button(btns, text="Close", command=dlg.destroy, bg=th["panel"], fg=th["fg"],
                  relief="flat", padx=12, pady=6).pack(side="left", padx=6)

    def _recover(self, dlg, game):
        try:
            results = PC.recover(game_root=game)
        except Exception as exc:
            messagebox.showerror(APP, "Recovery failed: %s" % exc, parent=self.root)
            return
        if not results:
            messagebox.showinfo(APP, "Nothing to recover.", parent=self.root)
            return
        lines = ["Recovery:"] + [
            "  %s — %s: %s" % (r.get("package", ""), r.get("previous_state", ""),
                               "OK" if r.get("ok") else "; ".join(r.get("problems", [])))
            for r in results]
        messagebox.showinfo(APP, "\n".join(lines), parent=self.root)
        if all(r.get("ok") for r in results):
            dlg.destroy()
        self._rescan_models()
        self.refresh()

    # ── State ─────────────────────────────────────────────────────────────────
    def _rescan_models(self):
        self.models = self._build_models()
        self._render_gallery()

    def refresh(self):
        game = self.game.get()
        g = PC.validate_game_root(game) if game else {"ok": False, "problems": ["Pick the BO7 folder."]}
        state = PC.installed_state(game) if g["ok"] else {"installed": False, "packages": []}
        running_txt = ""
        try:
            if self.running():
                running_txt = " | BO7 is already running"
        except PC.PlaytestError as exc:
            running_txt = " | " + str(exc)
        self.status.configure(text=" | ".join(filter(None, [
            "BO7: " + ("OK" if g["ok"] else "; ".join(g["problems"])),
            "Installed: " + (", ".join(str(p.get("version", "?")) for p in state["packages"])
                             if state["installed"] else "nothing"),
            "Packages: " + self._playtest_root,
        ])) + running_txt)
        idle = not self.busy
        self.btn_discover.configure(state="normal" if idle else "disabled")
        if hasattr(self, "btn_check"):
            self.btn_check.configure(state="normal" if self.zip.get() and idle else "disabled")
            self.btn_install.configure(state="normal" if g["ok"] and self.stage_root and idle else "disabled")
            self.btn_remove.configure(state="normal" if g["ok"] and idle else "disabled")
            self.btn_open.configure(state="normal" if g["ok"] and idle else "disabled")
        self.models = self._build_models()
        self._render_gallery()
        if self.persist:
            self._save()

    def _save(self):
        save_settings({"game": self.game.get(), "zip": self.zip.get(), "playtest_root": self._playtest_root,
                       "auto_discover": self.auto_discover, "theme": self.theme_name,
                       "advanced_open": self._adv_open, "straight_to_map": bool(self.straight.get())})


# ---------------------------------------------------------------------------
def main():
    if "--bw-self-test" in sys.argv:
        PC.self_test()
        marker = os.environ.get("BLACKWING_SELF_TEST_MARKER")
        if marker:
            Path(marker).write_text("BW_CLIENT_PACKAGE_OK", encoding="ascii")
        print("BW_PLAYTEST_CENTER_SELF_TEST_OK")
        return
    root = tk.Tk()
    Center(root)
    root.mainloop()


if __name__ == "__main__":
    main()
