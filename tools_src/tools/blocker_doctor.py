r"""Blackwing Blocker Doctor: turns the blocker ledger into checks that run, explain and (when safe) repair.

    py -3.12 tools\blocker_doctor.py                 diagnose (read-only), print the table
    py -3.12 tools\blocker_doctor.py --json          same, JSON
    py -3.12 tools\blocker_doctor.py --repair        apply ONLY verified, reversible config repairs (backup first),
                                                     then re-run the check; a repair counts only if the re-check passes
    py -3.12 tools\blocker_doctor.py --page          also write docs\BLOCKER_DOCTOR.md

Every finding is one of:
  INTERNAL  - our bug or our configuration; fixable by us. Some have an automatic repair.
  EXTERNAL  - a restriction outside our code (publisher signatures, missing authorized engine interfaces,
              owner approvals). Never auto-repaired, never turned GREEN here; the finding names the legitimate route.
  OK        - check passed.

Security: no repair ever enables an unsigned loader, removes a signature check or touches protected binaries.
Repairs only ever make the configuration MORE restrictive (turn unsigned loaders / conflicting mods off) or fix our
own files. Nothing runs while BO7 is running except read-only checks. It never launches BO7. It never edits the
blocker ledger's statuses; it writes its own report beside it.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
DEFAULT_GAME = Path(r"C:\BO7 Kronos")
BACKUP_ROOT = PROJECT / "backups"
PAGE = PROJECT / "docs" / "BLOCKER_DOCTOR.md"
PACKAGE_ROOTS = [Path(r"D:\zm_bo7_staging\bo7_native"), Path(r"D:\zm_bo7_staging\bo7_native_runs"),
                 Path(r"D:\zm_bo7_staging\blackwing")]
LEGACY_PACKAGE_DEFAULT = Path(r"D:\zm_bo7_staging\bo7_native\world_pkg")
LOADER_DLLS = ("d3dcompiler_47.dll",)
GSCC_BO7 = 0x1A           # 1A 47 53 43 = current BO7; 0x19 is rejected live ("is not a BO7 gscc")
# mods that replace the same host map; both enabled = the player spawns in whichever wins (seen live 12-06 00:37)
CONFLICTS = [("blackwater_lake", "blackwing_kino", "both take over zm_sat_firefly's lake house")]
TOOLS_COMPILE_RE = re.compile(r"""["']-g["']\s*,\s*["']bo7_19["']|-g\s+bo7_19""")


@dataclass
class Finding:
    id: str
    title: str
    kind: str                     # OK | INTERNAL | EXTERNAL
    severity: str = "YELLOW"      # RED | YELLOW | GREEN
    detail: str = ""
    fix: str = ""                 # the legitimate route
    repair: str | None = None     # name of an automatic repair, if one exists
    evidence: list = field(default_factory=list)


# ------------------------------------------------------------------ helpers
def bo7_running() -> bool:
    try:
        r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq cod25-cod.exe", "/NH"], capture_output=True, text=True,
                           timeout=15, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return "cod25-cod.exe" in r.stdout.lower()
    except (OSError, subprocess.TimeoutExpired):
        return False


def _mods_json(game: Path) -> Path:
    return game / "cod25" / "kronos" / "mods.json"


def _enabled_map(game: Path) -> dict:
    try:
        return json.loads(_mods_json(game).read_text(encoding="utf-8-sig")).get("enabled") or {}
    except (OSError, ValueError, AttributeError):
        return {}


def _mod_on(game: Path, name: str) -> bool:
    """Kronos loads every mod folder unless mods.json says enabled=false."""
    return (game / "cod25" / "kronos" / "mods" / name).is_dir() and _enabled_map(game).get(name, True) is not False


def _loader_packs(game: Path) -> list:
    """Zone packs that are switched on. Only Stock Mod Zones loads them: without it, and without its DLL, every own map is empty."""
    mods = game / "cod25" / "kronos" / "mods"
    try:
        return sorted(p.parent.name for p in mods.glob("*/mod.ff") if _mod_on(game, p.parent.name))
    except OSError:
        return []


def _needed(packs) -> str:
    return " NEEDED NOW by %d map packs that are switched on (%s ...): without it these maps do not load, so there is no automatic repair." % (len(packs), packs[0])


def default_package_dir(roots=None) -> Path:
    """Folder the Runtime Loader should open with: the legacy default if it exists, else the newest compiled
    package (a folder holding asset-package.json) under the known staging roots, else the legacy default."""
    if LEGACY_PACKAGE_DEFAULT.joinpath("asset-package.json").is_file():
        return LEGACY_PACKAGE_DEFAULT
    found = []
    for r in (roots if roots is not None else PACKAGE_ROOTS):
        r = Path(r)
        if not r.is_dir():
            continue
        for depth in ("*", "*/*", "*/*/*"):
            for m in r.glob(depth + "/asset-package.json"):
                try:
                    found.append((m.stat().st_mtime, m.parent))
                except OSError:
                    pass
    return max(found)[1] if found else LEGACY_PACKAGE_DEFAULT


def _backup(files, tag) -> Path:
    import hashlib
    dst = BACKUP_ROOT / ("blocker_doctor_%s_%s" % (tag, time.strftime("%Y%m%d_%H%M%S")))
    dst.mkdir(parents=True, exist_ok=True)
    lines = []
    for f in files:
        f = Path(f)
        if f.is_file():
            shutil.copy2(f, dst / f.name)
            lines.append("%s *%s" % (hashlib.sha256(f.read_bytes()).hexdigest(), f.name))
    (dst / "SHA256SUMS").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return dst


def _owner_window(project: Path = None) -> dict:
    """Owner live-test authorization (data/autotest/live_test_authorization.json). Read only."""
    f = (project or PROJECT) / "data" / "autotest" / "live_test_authorization.json"
    try:
        j = json.loads(f.read_text(encoding="utf-8-sig"))
        until = float(j.get("until") or 0)
        txt = " ".join(str(j.get(k, "")) for k in ("note", "note2"))
        return {"active": until > time.time(), "until": until, "smz": "Stock Mod Zones" in txt or "SMZ" in txt}
    except (OSError, ValueError, TypeError):
        return {"active": False, "until": 0, "smz": False}


def dll_provenance(path, backup_globs=(r"F:\Blackwing_Backups\*\d3dcompiler_47.dll",)) -> dict:
    """Read-only facts about a DLL: hash, size, Authenticode certificate-table presence, PE time, backup match.
    Never loads or modifies the file. 'signed' only says a certificate table exists, not that it validates."""
    import glob
    import hashlib
    import struct
    p = Path(path)
    d = p.read_bytes()
    out = {"path": str(p), "size": len(d), "sha256": hashlib.sha256(d).hexdigest().upper()}
    try:
        pe = struct.unpack_from("<I", d, 0x3C)[0]
        out["pe_time_utc"] = time.strftime("%Y-%m-%d %H:%M", time.gmtime(struct.unpack_from("<I", d, pe + 8)[0]))
        magic = struct.unpack_from("<H", d, pe + 24)[0]
        sec_off = pe + 24 + (112 if magic == 0x20B else 96) + 4 * 8
        out["certificate_table_bytes"] = struct.unpack_from("<I", d, sec_off)[0]
    except struct.error:
        out["certificate_table_bytes"] = None
    out["smz_loader_strings"] = b"Stock Mod Zones" in d
    out["backup_matches"] = [b for g in backup_globs for b in glob.glob(g, recursive=True)
                             if os.path.getsize(b) == len(d) and hashlib.sha256(Path(b).read_bytes()).hexdigest().upper() == out["sha256"]][:3]
    return out


# ------------------------------------------------------------------ checks
def check_game(game: Path) -> list:
    out = []
    exe, kl = game / "cod25" / "cod25-cod.exe", game / "KronosLauncher.exe"
    if not exe.is_file() and not (game / "cod25-cod.exe").is_file():
        out.append(Finding("game.root", "BO7 install found", "INTERNAL", "RED",
                           "no cod25-cod.exe under %s" % game, "Set the game folder in Playtest Center Settings."))
    else:
        out.append(Finding("game.root", "BO7 install found", "OK", "GREEN", str(game)))
    if not kl.is_file():
        out.append(Finding("game.kronos", "Kronos launcher present", "EXTERNAL", "RED",
                           "KronosLauncher.exe missing", "Install Kronos v1.42 from its official source."))
    else:
        out.append(Finding("game.kronos", "Kronos launcher present", "OK", "GREEN", str(kl)))
    return out


def check_unsigned_loader(game: Path) -> list:
    out = []
    if _enabled_map(game).get("stock_mod_zones") is True or (
            (game / "cod25/kronos/mods/stock_mod_zones").is_dir() and "stock_mod_zones" not in _enabled_map(game)):
        win, packs = _owner_window(), _loader_packs(game)
        if win["active"] and win["smz"]:
            out.append(Finding("cfg.smz", "Unsigned zone loader (Stock Mod Zones) is OFF", "INTERNAL", "YELLOW",
                               "stock_mod_zones is ON under the OWNER-APPROVED unsigned SMZ window until %s "
                               "(not native, changes no blocker)" % time.strftime("%H:%M", time.localtime(win["until"])),
                               "Turn it off when the window closes. Auto-repair withheld while approved."))
        else:
            out.append(Finding("cfg.smz", "Unsigned zone loader (Stock Mod Zones) is OFF", "INTERNAL", "RED",
                               "stock_mod_zones is enabled in mods.json (accepts zones without a publisher signature)" + (_needed(packs) if packs else ""),
                               "Switch the map packs off first." if packs else "Turn it off. Supported launches must not load unsigned zones.",
                               repair=None if packs else "smz_off"))
    else:
        out.append(Finding("cfg.smz", "Unsigned zone loader (Stock Mod Zones) is OFF", "OK", "GREEN"))
    dlls = [str(p) for d in (game, game / "cod25") for n in LOADER_DLLS for p in [d / n] if p.is_file()]
    if dlls:
        prov = [dll_provenance(x) for x in dlls]
        facts = "; ".join("%s sha256=%s.. size=%d cert_table=%s backup_match=%s" % (
            Path(q["path"]).name, q["sha256"][:12], q["size"], q["certificate_table_bytes"],
            bool(q["backup_matches"])) for q in prov)
        win, packs = _owner_window(), _loader_packs(game)
        if win["active"] and win["smz"] and all(q["backup_matches"] and q["smz_loader_strings"] for q in prov):
            out.append(Finding("cfg.proxy", "No proxy loader DLL beside the game", "INTERNAL", "YELLOW",
                               "OWNER-APPROVED Stock Mod Zones loader (byte-identical to the owner-approved backup) "
                               "until %s. %s" % (time.strftime("%H:%M", time.localtime(win["until"])), facts),
                               "Turn it off after the window closes. Auto-repair withheld while approved.",
                               evidence=prov))
        else:
            out.append(Finding("cfg.proxy", "No proxy loader DLL beside the game", "INTERNAL", "RED",
                               "proxy DLL present: " + ", ".join(dlls) + " | " + facts + (_needed(packs) if packs else ""),
                               "Switch the map packs off first." if packs else "Quarantine it (moved to backups, never deleted).",
                               repair=None if packs else "proxy_quarantine",
                               evidence=dlls))
    else:
        out.append(Finding("cfg.proxy", "No proxy loader DLL beside the game", "OK", "GREEN"))
    return out


def check_conflicts(game: Path) -> list:
    out = []
    for a, b, why in CONFLICTS:
        if _mod_on(game, a) and _mod_on(game, b):
            out.append(Finding("cfg.conflict.%s" % a, "%s vs %s" % (a, b), "INTERNAL", "RED",
                               "both enabled: " + why, "Disable %s while testing %s." % (a, b),
                               repair="conflict_off:%s" % a))
        else:
            out.append(Finding("cfg.conflict.%s" % a, "%s vs %s" % (a, b), "OK", "GREEN"))
    return out


def _frame_offset(block: str) -> tuple[float, ...]:
    """Translate authored map coordinates to world coordinates. Only handle literal offsets and sums."""
    values = {"level.bw_kia_z": 0.0}
    for name, value in re.findall(r"^\s*(level\.bw_\w+)\s*=\s*(-?\d+(?:\.\d+)?)\s*;", block, re.M):
        values[name] = float(value)

    def component(expr):
        parts = re.fullmatch(r"\s*([-\w.]+)(?:\s*([+-])\s*([\w.]+))?\s*", expr)
        if not parts:
            raise ValueError("unrecognized coordinate")
        a, sign, b = parts.groups()
        def number(v):
            return values[v] if v in values else float(v)

        return number(a) + (0 if not sign else (1 if sign == "+" else -1) * number(b))

    def vector(name):
        match = re.search(r"level\.bw_" + name + r"\s*=\s*\(([^()]+)\)\s*;", block)
        if not match or match[1].count(",") != 2:
            raise ValueError("missing vector")
        return tuple(component(v) for v in match[1].split(","))

    return tuple(a - b for a, b in zip(vector("kib_o"), vector("m_c")))


def check_collision_frames(game: Path) -> list:
    """Compare the enabled own-map source to its paired, hash-verified collision build report."""
    import hashlib
    import math

    mods = game / "cod25/kronos/mods"
    source = mods / "blackwing_own_maps/scripts/zm_blackwing_own_maps.gsc"
    if not _mod_on(game, "blackwing_own_maps") or not source.is_file():
        return []
    try:
        text = source.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return [Finding("mods.frame", "Own-map source unreadable", "INTERNAL", "YELLOW", evidence=[str(source)])]
    out = []
    text = re.sub(r"/\*.*?\*/|//[^\n]*", "", text, flags=re.S)
    for block in re.findall(r"^bw_m\d+_set\(\)\s*\{(.*?)^\}", text, re.M | re.S):
        tile = re.search(r'level\.bw_m_tiles\s*=\s*"([\w-]+)"\s*;', block)
        if not tile or not _mod_on(game, tile[1]):
            continue
        folder = mods / tile[1]
        report = folder / "build_report.json"
        if not report.is_file():
            continue  # older packages do not carry a build report
        fid = "mods.frame." + tile[1]
        evidence = [str(source), str(report)]
        try:
            meta = json.loads(report.read_text(encoding="utf-8-sig"))
            if not isinstance(meta, dict) or "at" not in meta:
                continue
            at = meta["at"]
            if not isinstance(at, list) or len(at) != 3 or not all(type(v) in (int, float) and math.isfinite(v) for v in at):
                raise ValueError("invalid collision coordinates")
            expected = _frame_offset(block)
            if not all(math.isfinite(v) for v in expected):
                raise ValueError("non-finite source coordinates")
            with (folder / "mod.ff").open("rb") as f:
                if hashlib.file_digest(f, "sha256").hexdigest() != str(meta.get("sha256")).lower():
                    raise ValueError("build report hash differs from the installed collision file")
        except (OSError, ValueError, OverflowError) as exc:
            out.append(Finding(fid, "Collision alignment unverified", "INTERNAL", "YELLOW",
                               f"{tile[1]}: {exc}", "Verify the build report and matching source.", evidence=evidence))
            continue
        diff = tuple(round(v - x, 5) for v, x in zip(at, expected))
        if any(abs(v) > 0.001 for v in diff):
            out.append(Finding(fid, "Gameplay and collision coordinates differ", "INTERNAL", "RED",
                               f"{tile[1]}: collision minus script XYZ {diff}. Script {expected}, collision {at}.",
                               "Pair the matching gameplay source and compiled script with the collision build. "
                               "Check starts, ground and exits before a live test.", evidence=evidence))
    return out


def check_gscc(game: Path) -> list:
    bad, total = [], 0
    for f in (game / "cod25" / "kronos" / "mods").glob("*/scripts/compiled/*.gscc"):
        if not _mod_on(game, f.parents[2].name):
            continue
        total += 1
        try:
            head = f.read_bytes()[:16]
        except OSError:
            continue
        if len(head) < 4 or head[0] != GSCC_BO7 or head[1:4] != b"GSC":
            bad.append("%s (header %s)" % (f.relative_to(game), head[:4].hex()))
        elif len(head) < 16 or head[8:16] == bytes(8):
            # 12-06 live: a zero script-name hash made Kronos log "link ... failed (-2)" and stop linking every
            # mod after it (no Blackwing status, no start room). Compile with --name custom_scripts/<file>.gsc.
            bad.append("%s (script-name hash is zero: link fails -2 and blocks later mods)" % f.relative_to(game))
    if bad:
        return [Finding("mods.gscc", "Enabled compiled scripts are current-BO7 format", "INTERNAL", "RED",
                        "%d of %d enabled .gscc files have a header BO7 rejects or no script name" % (len(bad), total),
                        r"Recompile from cod25\kronos\tools: acts.exe -t gscc -g bo7 -p pc "
                        r"--name custom_scripts/<file>.gsc -o <base> <file.gsc>",
                        evidence=bad[:20])]
    return [Finding("mods.gscc", "Enabled compiled scripts are current-BO7 format", "OK", "GREEN",
                    "%d .gscc checked" % total)]


def check_lua_syntax(game: Path) -> list:
    """2026-12-20 (antigravity): catch Lua syntax/block-balance bugs in enabled mods before launch
    (born from the Blackwing Survival line-265 unexpected ')' failure in poi_reg.log)."""
    sys.path.insert(0, str(HERE))
    try:
        import bw_lua_lint as LL
    except Exception as exc:          # noqa: BLE001 - optional guard
        return [Finding("mods.lua_syntax", "Enabled Lua UI scripts pass syntax/balance check", "INTERNAL", "YELLOW",
                        "bw_lua_lint unavailable: %s" % exc)]
    bad, total = [], 0
    mods_dir = game / "cod25" / "kronos" / "mods"
    if mods_dir.is_dir():
        for mod_dir in sorted(mods_dir.iterdir()):
            if not mod_dir.is_dir() or not _mod_on(game, mod_dir.name):
                continue
            for f in sorted(mod_dir.rglob("*.lua")):
                total += 1
                try:
                    res = LL.lint_file(f)
                except OSError:
                    continue
                if not res["ok"]:
                    first = res["errors"][0]
                    bad.append("%s:%d (%s)" % (f.relative_to(game), first["line"], first["message"]))
    if bad:
        return [Finding("mods.lua_syntax", "Enabled Lua UI scripts pass syntax/balance check", "INTERNAL", "RED",
                        "%d of %d enabled .lua files have a Lua syntax/block-balance error (Kronos rejects the file at load)"
                        % (len(bad), total),
                        r"Fix the reported Lua syntax/block error (py -3.12 tools\bw_lua_lint.py --kronos-root <kronos>), "
                        "back up first, and re-check with BO7 closed.",
                        evidence=bad[:20])]
    return [Finding("mods.lua_syntax", "Enabled Lua UI scripts pass syntax/balance check", "OK", "GREEN",
                    "%d .lua checked" % total)]


def check_unlisted_wip(game: Path) -> list:
    """2026-12-20 (antigravity): catch enabled _wip_* / compile-test mod folders (Kronos enables unlisted
    folders by default; _wip_blackwing_survival_compile_tests's 55 dummy .gsc files exhausted Kronos's
    script budget and silently blocked blackwing_kino, blackwing_menu, and blackwing_survival_original)."""
    mods_dir = game / "cod25" / "kronos" / "mods"
    bad = []
    if mods_dir.is_dir():
        for mod_dir in sorted(mods_dir.iterdir()):
            if not mod_dir.is_dir():
                continue
            low = mod_dir.name.lower()
            is_wip = low.startswith("_wip_") or "compile_test" in low
            if is_wip and _mod_on(game, mod_dir.name):
                gsc_count = len(list(mod_dir.rglob("*.gsc"))) + len(list(mod_dir.rglob("*.gscc")))
                bad.append("%s (%d scripts)" % (mod_dir.name, gsc_count))
    if bad:
        return [Finding("mods.unlisted_wip", "No WIP / compile-test mods enabled", "INTERNAL", "RED",
                        "%d WIP/compile-test mod(s) enabled (can exhaust Kronos script budget and block real Blackwing mods)"
                        % len(bad),
                        "Disable WIP/compile-test folders inside mods.json['enabled'] with BO7 closed (or run --repair).",
                        repair="disable_wip", evidence=bad)]
    return [Finding("mods.unlisted_wip", "No WIP / compile-test mods enabled", "OK", "GREEN",
                    "no enabled _wip_* or compile-test mod folders")]


def check_mapname(game: Path) -> list:
    """Kronos v1.42 leaves dvar mapname empty in matches; scripts gating on it alone never run."""
    bad = []
    for f in (game / "cod25" / "kronos" / "mods").glob("*/scripts/*.gsc"):
        if not _mod_on(game, f.parents[1].name):
            continue
        try:
            t = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if re.search(r'getdvar\(\s*@?"mapname"', t) and "level.script" not in t:
            bad.append(str(f.relative_to(game)))
    if bad:
        return [Finding("mods.mapname", "Map checks fall back to level.script", "INTERNAL", "YELLOW",
                        "these scripts read dvar mapname without the level.script fallback (Kronos v1.42 leaves "
                        "it empty in matches, so map-specific code silently never runs)",
                        "Add: if (mn == \"\" && isdefined(level.script)) mn = level.script;  (third-party mods: report to "
                        "their author, do not edit their files)", evidence=bad)]
    return [Finding("mods.mapname", "Map checks fall back to level.script", "OK", "GREEN")]


def check_tool_compile_targets(tools_dir: Path = HERE) -> list:
    bad = []
    for f in sorted(tools_dir.glob("*.py")):
        if f.name == Path(__file__).name:
            continue
        try:
            if TOOLS_COMPILE_RE.search(f.read_text(encoding="utf-8", errors="replace")):
                bad.append(f.name)
        except OSError:
            pass
    if bad:
        return [Finding("tools.bo7_19", "Tools compile for the current BO7", "INTERNAL", "YELLOW",
                        "these tools still call acts with -g bo7_19. As a syntax check that is harmless (Kronos compiles the .gsc "
                        "itself), but any .gscc they SHIP is rejected live ('is not a BO7 gscc')",
                        "Change the compile target to -g bo7 (each tool's owner; see group_chat 00:27).",
                        evidence=bad)]
    return [Finding("tools.bo7_19", "Tools compile for the current BO7", "OK", "GREEN")]


def check_runtime_loader_default() -> list:
    d = default_package_dir()
    if d.joinpath("asset-package.json").is_file():
        return [Finding("loader.default_pkg", "Runtime Loader opens a real package", "OK", "GREEN", str(d))]
    return [Finding("loader.default_pkg", "Runtime Loader opens a real package", "INTERNAL", "YELLOW",
                    "no compiled package (asset-package.json) found; default %s does not exist" % d,
                    "Build one with the native pipeline, or Browse to a package folder.")]


def check_independent_loading() -> list:
    return [Finding("ext.native_loading", "Independent BO7 loading (without Kronos)", "EXTERNAL", "RED",
                    "BO7 loads only publisher-signed zones; no authorized registration interface exists "
                    "(NO_SIGNATURE_VERIFYING_AUTHORIZED_REGISTRATION_PATH). Script/UI mods load through Kronos.",
                    "Legitimate route: the Kronos developers (or the publisher) expose a signed-content registration "
                    "interface. Owner posts the technical request. Never bypass signatures.")]


def check_presentmon() -> list:
    sys.path.insert(0, str(HERE))
    try:
        import bo7_perf_monitor as pm
        exe = pm.find_presentmon()
    except Exception:          # noqa: BLE001 - the monitor is optional here
        exe = None
    if exe:
        return [Finding("ext.presentmon", "Frame-time capture available (PresentMon)", "OK", "GREEN", exe)]
    return [Finding("ext.presentmon", "Frame-time capture available (PresentMon)", "EXTERNAL", "YELLOW",
                    "PresentMon.exe not present; FPS / 1% lows / frame times cannot be measured (RAM, VRAM, GPU% can)",
                    "Owner approval to download Intel PresentMon (free, MIT) into tools/third_party/PresentMon/.")]


BO7_HOST_MAPS = ("zm_sat_firefly", "zm_sat_locust", "zm_sat_mantis")
# names seen only in BO3-generated scripts (zm_utility:: is valid in BO7: the live-verified Kino script uses it)
BO3_ONLY_CALLS = re.compile(r"\bzombie_score\b|GetEnt\(\s*\"door_main\"")


def check_hybrid_package(pkg: Path, game: Path = DEFAULT_GAME) -> list:
    """Will this Kronos script-mod package actually DO anything in BO7? Static checks only (no BO7 run).
    Catches: script never started (no autoexec), mod folder that overwrites another map's mod, a compiled
    script that is missing or in a rejected format, a map gate naming a map BO7 does not have, BO3-only calls."""
    pkg = Path(pkg)
    mods = [m.parent for m in pkg.rglob("mod.json")]
    out, ref = [], []
    for mod in mods:
        try:
            mj = json.loads(mod.joinpath("mod.json").read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            out.append(Finding("pkg.manifest:%s" % mod.name, "%s: mod.json readable" % mod.name, "INTERNAL", "RED",
                               "mod.json missing or invalid"))
            continue
        gscs = sorted(set(mod.glob("scripts/*.gsc")) | set(mod.glob("scripts/mp/zm/maps/**/*.gsc")))
        if not gscs:
            continue
        name = mj.get("name") or mod.name
        stems = {g.stem for g in gscs}
        # own_map packages nest scripts under scripts/mp/zm/maps/<map>/ and are served by name,
        # not installed as Kronos script mods: folder identity and shipped-gscc rules do not apply
        # (Kronos compiles on launch; scripts/compiled stays intentionally empty).
        own_map = bool(mj.get("map")) or any("scripts/mp/zm/maps/" in str(g.relative_to(mod)).replace("\\", "/") for g in gscs)
        # 1 folder identity: a Giant package must not install into blackwing_kino.
        # Only map scripts follow the zm_blackwing_<map> naming; support bundles (zm_bwb_* in
        # blackwing_menu) are several helper scripts that legitimately share one mod folder.
        expected = {"blackwing_" + s.replace("zm_blackwing_", "") for s in stems}
        map_scripts = [g for g in gscs if g.stem.startswith("zm_blackwing_")]
        if not own_map and map_scripts and mod.name not in expected:
            out.append(Finding("pkg.folder:%s" % mod.name, "%s: own mod folder" % name, "INTERNAL", "RED",
                               "scripts %s install into folder %r (expected %s); installing would overwrite "
                               "that folder's mod" % (sorted(stems), mod.name, sorted(expected)),
                               "Rename the folder to match the script, and keep each map in its own folder."))
        for g in gscs:
            t = g.read_text(encoding="utf-8", errors="replace")
            fid = "%s/%s" % (mod.name, g.name)
            if not re.search(r"^\s*autoexec\s+\w+\s*\(", t, re.M):
                out.append(Finding("pkg.entry:" + fid, "%s: script has an autoexec entry" % g.name, "INTERNAL", "RED",
                                   "no `autoexec` function: Kronos loads the file but nothing ever calls it",
                                   "Add an autoexec entry like the live-verified Kino script (bw_kia_init)."))
            host_names = BO7_HOST_MAPS + ((mod.name, mj.get("name")) if own_map else ())
            # host gating is for map-entry scripts; generic support bundles (zm_bwb_* helpers run in
            # every match by design, e.g. the real-bots count bridge) are not tied to one map.
            if (own_map or g.stem.startswith("zm_blackwing_")) and not any(h and h in t for h in host_names):
                out.append(Finding("pkg.host:" + fid, "%s: gated to a BO7 host map" % g.name, "INTERNAL", "RED",
                                   "the script never names a BO7 map (%s); BO7 has no %s" % (
                                       ", ".join(BO7_HOST_MAPS), mj.get("map_id") or "BO3 map"),
                                   "Pick a BO7 host map and gate on it with the level.script fallback (see Kino)."))
            bad = sorted(set(BO3_ONLY_CALLS.findall(t)))
            if bad:
                out.append(Finding("pkg.api:" + fid, "%s: uses BO7 APIs only" % g.name, "INTERNAL", "YELLOW",
                                   "BO3-only names found: %s (undefined in BO7, the code silently does nothing)"
                                   % ", ".join(bad), "Port to the calls the live Kino script uses."))
            if own_map:
                continue
            cc = mod / "scripts" / "compiled" / (g.stem + ".gscc")
            if not cc.is_file():
                out.append(Finding("pkg.gscc:" + fid, "%s: compiled script shipped" % g.name, "INTERNAL", "RED",
                                   "missing %s" % cc.relative_to(pkg),
                                   r"acts.exe -t gscc -g bo7 -p pc (run from cod25\kronos\tools)"))
            else:
                h = cc.read_bytes()[:4]
                if h[:1] != bytes([GSCC_BO7]) or h[1:4] != b"GSC":
                    out.append(Finding("pkg.gscc:" + fid, "%s: compiled script format" % g.name, "INTERNAL", "RED",
                                       "header %s is rejected by BO7" % h.hex(), "Recompile with -g bo7."))
        ref.append(mod.name)
    if not ref and not out:
        return [Finding("pkg.empty", "package contains a script mod", "INTERNAL", "RED",
                        "no mod.json with scripts/*.gsc or nested own_map scripts/mp/zm/maps/**/*.gsc under %s" % pkg)]
    if not out:
        out.append(Finding("pkg.ok", "package static compatibility", "OK", "GREEN",
                           "mods checked: %s. Static only: gameplay still needs a live test." % ", ".join(ref)))
    return out


KRONOS_REFUSAL_RE = re.compile(r"RequestErrorPopup: \d+ \| Local Zombies \| (.*?)(?:\s+stack traceback|$)", re.M)
START_ROW_RE = re.compile(r"native modes: start row (\d+) \((?:[^/]*) / (.*?)\) -> launch (\d+) on (\w+)")


DIRECT_RE = re.compile(r"blackwing mp_zombies: direct-launching [^\r\n]*?\((\w+)\) via Engine\.Exec(?:Now)?\b")
SESSION_RE = re.compile(r"^---- pid \d+\s*$", re.M)
LINK_RE = re.compile(r"gsc: (?:link (\S+?\.gscc?) (?:-> (-?\d+)|failed \((-?\d+)\))|"
                     r"(\S+?\.gscc?) (not linked|unknown builtin|unresolved import|include)\b([^\r\n]*))")


def _session_log(game: Path) -> str:
    """Keep the last session's diagnostics even when verbose HUD logs bury the startup events."""
    from collections import deque

    events = deque(maxlen=8192)
    markers = (b"gsc: ", b"save init ok=1", b"native modes: start row", b"blackwing mp_zombies:",
               b"RequestErrorPopup:", b"handoff bw", b"bw_startroom_st = on")
    try:
        with (game / "cod25" / "poi_reg.log").open("rb") as f:
            size = f.seek(0, os.SEEK_END)
            f.seek(max(0, size - 64 * 1024 * 1024))
            while f.tell() < size:
                line = f.readline(16384)
                if not line:
                    break
                if line.startswith(b"---- pid ") and SESSION_RE.match(line.decode("ascii", errors="replace")):
                    events.clear()
                elif any(marker in line for marker in markers):
                    events.append(line[:2048].decode("utf-8", errors="replace").rstrip())
    except OSError:
        return ""
    return "\n".join(events)


def check_script_links(game: Path, *, text=None) -> list:
    """Report actual script refusals separately from static header checks. A later success supersedes a failure."""
    pending, failed = {}, {}
    for m in LINK_RE.finditer(_session_log(game) if text is None else text):
        linked, rc, err, script, why, rest = m.groups()
        name = (linked or script).lower()
        if linked:
            pending.pop(name, None)
            if (rc or err) == "0":
                failed.pop(name, None)
            else:
                failed[name] = "link result " + (rc or err)
        elif why == "not linked":
            failed[name] = pending.pop(name, None) or (why + rest).strip()[:140]
        else:
            pending[name] = (why + rest).strip()[:140]
    if not failed:
        return []
    detail = [f"{name} ({cause})" for name, cause in sorted(failed.items())]
    return [Finding("run.script_links", "Kronos refused scripts in the last log", "INTERNAL", "RED",
                    " | ".join(detail[:5]),
                    "Check the named imports with gsc_port_core.py check. Confirm link result 0 in a new "
                    "authorized session. A valid compiled header alone does not verify linking.",
                    evidence=detail[:20])]


def check_last_start(game: Path, *, text=None) -> list:
    """The last match start in the game log: did Kronos refuse it, and why. Reads cod25/poi_reg.log only.
    12-06 lesson: 'The selected map was not accepted by the native configuration' after a Lua start of a Kronos local
    row (100000000x) = the lobby map setter was skipped. The native Standard map list start of the same map works."""
    log = Path(game) / "cod25" / "poi_reg.log"
    if text is None:
        text = _session_log(Path(game))
    if not text:
        return []
    starts = list(START_ROW_RE.finditer(text))
    refusals = list(KRONOS_REFUSAL_RE.finditer(text))
    requests = starts + list(DIRECT_RE.finditer(text))
    last_request = max((x.start() for x in requests), default=-1)
    if last_request > (refusals[-1].start() if refusals else -1) and not MATCH_RE.search(text, last_request):
        return [Finding("run.last_start", "Map request awaiting host evidence", "INTERNAL", "YELLOW",
                        "The latest request has no subsequent save initialization in this log.",
                        "Check the next host slot and map zone list before counting a launch.", evidence=[str(log)])]
    if not refusals:
        if not MATCH_RE.search(text):
            return []
        return [Finding("run.last_start", "Match save initialized", "OK", "GREEN",
                        "A host slot was recorded. Check match identity separately.")]
    later_ok = MATCH_RE.search(text, refusals[-1].end())
    if later_ok:
        return [Finding("run.last_start", "Last match start accepted by Kronos", "OK", "GREEN",
                        "an earlier start was refused, but a later one reached a match in the same session")]
    msg = refusals[-1].group(1).strip()
    boundary = max([m.end() for m in MATCH_RE.finditer(text, 0, refusals[-1].start())]
                   + [m.end() for m in refusals[:-1]], default=0)
    last = max((m for m in requests if boundary <= m.start() < refusals[-1].start()),
               key=lambda m: m.start(), default=None)
    row = "a start not made by a Blackwing row"
    if last:
        row = ("MP Zombies request for " + last[1] if last.re is DIRECT_RE
               else "row %s (%s) -> launch %s on %s" % last.groups())
    fix = "Start the host map from BO7's own Standard > Play Solo > MAP SELECTION list."
    if "map was not accepted" in msg and last and last.re is START_ROW_RE:
        fix = ("Kronos refused the map for %s. A Lua start of a Kronos local row skips the lobby map setter; start "
               "the stock host map from Standard > Play Solo > MAP SELECTION instead (hybrids: arm them from the "
               "Playtest Center first). Do not edit Kronos files." % row)
    return [Finding("run.last_start", "Kronos refused the last match start", "INTERNAL", "RED",
                    "%s (%s)" % (msg, row), fix, evidence=[str(log)])]


HOST_NAMES = {"zm_sat_mantis": "Paradox Junction", "zm_sat_locust": "Totenreich", "zm_sat_firefly": "Ashes of the Damned"}
MATCH_RE = re.compile(r"save init ok=1 slot=(?!zmsave_none_slot\b)(\w+)")
ACTIVE_RES = (  # (regex on the match's log, what it means) - each one is a Blackwing map that switched ON
    (re.compile(r"hybrid: handoff bwgiant=1"), "The Giant (Hybrid)"),
    (re.compile(r"hybrid: handoff bworigins=1"), "Origins (Hybrid)"),
    (re.compile(r"handoff bwkino=(?!-)\S+"), "Kino der Toten (Hybrid)"),
    (re.compile(r"bw_startroom_st = on imp_(\w+?)_start_"), "{0} start room"),
    (re.compile(r"our maps: handoff bwmap=(?!-)(\S+)"), "imported map {0}"),
)


def check_match_identity(game: Path, *, text=None) -> list:
    """Owner 12-06: 'never report an incorrect host environment as the selected custom map'. For the last match in
    cod25/poi_reg.log: which menu row was picked, which BO7 host map really ran, and which Blackwing maps switched
    ON. More than one = the maps were not isolated (12-06 07:20: a Giant arm leaked into the Mustafar start room).
    Scripts switching on is not gameplay proof; the detail says so."""
    log = Path(game) / "cod25" / "poi_reg.log"
    if text is None:
        text = _session_log(Path(game))
    if not text:
        return []
    matches = list(MATCH_RE.finditer(text))
    if not matches:
        return []
    m = matches[-1]
    starts = [x for x in START_ROW_RE.finditer(text) if x.start() < m.start()]
    # handoffs are logged just BEFORE the start row line: the match's window starts after the previous match
    # (or after the last refused start, whose handoffs never reached a match)
    refused = [x.end() for x in KRONOS_REFUSAL_RE.finditer(text) if x.end() < m.start()]
    begin = max([matches[-2].end() if len(matches) > 1 else 0] + refused[-1:])
    # A later request can be in the log before its next save initialization.
    # Do not attribute its handoffs to the last recorded host.
    next_start = min((x.start() for rx in (START_ROW_RE, DIRECT_RE, KRONOS_REFUSAL_RE)
                      if (x := rx.search(text, m.end()))), default=len(text))
    region = text[begin:next_start]
    host = m.group(1)
    host_txt = "%s (%s)" % (HOST_NAMES[host], host) if host in HOST_NAMES else host
    picked = starts[-1].group(2).strip() if starts and starts[-1].start() >= begin else "BO7's own map list"
    direct = list(DIRECT_RE.finditer(text, begin, m.start()))
    if direct and (not starts or direct[-1].start() > starts[-1].start()):
        requested = direct[-1].group(1)
        if requested != host:
            return [Finding("run.match_identity", "Requested map differs from the next host slot", "INTERNAL", "RED",
                            f"MP Zombies requested {requested}. The next recorded host was {host_txt}.",
                            "Check the same session's zone list and script link results. A menu request cannot "
                            "confirm gameplay or explain a crash.", evidence=[str(log)])]
        picked = "MP Zombies " + requested
    active = []
    for rx, name in ACTIVE_RES:
        for a in rx.finditer(region):
            label = name.format(*(g.capitalize() for g in a.groups()))
            if label not in active:
                active.append(label)
    head = "picked %s; BO7 host map %s" % (picked, host_txt)
    if len(active) > 1:
        return [Finding("run.match_identity", "Two Blackwing maps ran in one match", "INTERNAL", "RED",
                        "%s; ON: %s" % (head, " + ".join(active)),
                        "Map isolation failed: start the map again from its own menu entry (the menu now discards a "
                        "leftover hybrid arm). Report this log to Claude if it repeats.", evidence=[str(log)])]
    if active:
        return [Finding("run.match_identity", "Last match: " + active[0], "OK", "GREEN",
                        "%s; ON: %s only. A Blackwing script map on a stock BO7 host, not a native custom map; "
                        "its scripts started, gameplay is checked separately." % (head, active[0]))]
    return [Finding("run.match_identity", "Last match: stock BO7 map", "OK", "GREEN",
                    "%s; no recognized Blackwing activation marker in the log" % head)]


def diagnose(game: Path = DEFAULT_GAME) -> list:
    game = Path(game)
    out = []
    for fn in (check_game, check_unsigned_loader, check_conflicts, check_collision_frames, check_gscc, check_lua_syntax,
               check_unlisted_wip, check_mapname):
        out += fn(game)
    text = _session_log(game)
    for fn in (check_last_start, check_match_identity, check_script_links):
        out += fn(game, text=text)
    out += check_tool_compile_targets() + check_runtime_loader_default() + check_presentmon() + \
        check_independent_loading()
    return out


# ------------------------------------------------------------------ repairs (config only, reversible, verified)
def _set_enabled(game: Path, name: str, value: bool) -> None:
    p = _mods_json(game)
    j = json.loads(p.read_text(encoding="utf-8-sig")) if p.is_file() else {}
    j.setdefault("enabled", {})[name] = value
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(j, indent=2), encoding="utf-8")
    os.replace(tmp, p)


def repair(game: Path, f: Finding, running=bo7_running) -> dict:
    """Apply f.repair, then re-run the finding's check. Returns {ok, backup, after}."""
    game = Path(game)
    if not f.repair:
        return {"ok": False, "why": "no automatic repair for %s (%s)" % (f.id, f.kind)}
    if f.kind != "INTERNAL":
        return {"ok": False, "why": "external restrictions are never auto-repaired"}
    if running():
        return {"ok": False, "why": "BO7 is running; config repairs wait until it is closed"}
    if f.repair in ("smz_off", "proxy_quarantine") and _loader_packs(game):          # a finding from before the packs were switched on
        return {"ok": False, "why": "map packs that are switched on need the loader; nothing was changed"}
    if f.repair == "smz_off":
        bk = _backup([_mods_json(game)], "smz_off")
        _set_enabled(game, "stock_mod_zones", False)
        after = check_unsigned_loader(game)[0]
    elif f.repair == "proxy_quarantine":
        bk = _backup([], "proxy_quarantine")
        for p in f.evidence:
            shutil.move(p, bk / ("quarantined_" + Path(p).name))
        after = check_unsigned_loader(game)[1]
    elif f.repair.startswith("conflict_off:"):
        name = f.repair.split(":", 1)[1]
        bk = _backup([_mods_json(game)], "conflict_" + name)
        _set_enabled(game, name, False)
        after = next(x for x in check_conflicts(game) if x.id == f.id)
    elif f.repair == "disable_wip":
        bk = _backup([_mods_json(game)], "disable_wip")
        for item in f.evidence:
            name = item.split(" ", 1)[0]
            _set_enabled(game, name, False)
        after = check_unlisted_wip(game)[0]
    else:
        return {"ok": False, "why": "unknown repair %r" % f.repair}
    return {"ok": after.kind == "OK", "backup": str(bk), "after": asdict(after)}


# ------------------------------------------------------------------ report
def summary(findings) -> dict:
    c = {"OK": 0, "INTERNAL": 0, "EXTERNAL": 0}
    for f in findings:
        c[f.kind] = c.get(f.kind, 0) + 1
    return {"counts": c, "red": [f.id for f in findings if f.severity == "RED" and f.kind != "OK"],
            "auto_repairable": [f.id for f in findings if f.repair and f.kind == "INTERNAL"]}


def render_page(findings, repairs=None) -> str:
    s = summary(findings)
    lines = ["# Blocker Doctor report", "",
             "Generated %s by tools/blocker_doctor.py. Read-only diagnosis; statuses in BLOCKER_LEDGER.md are not "
             "changed by this tool." % time.strftime("%Y-%m-%d %H:%M"), "",
             "Counts: %(OK)d ok, %(INTERNAL)d internal, %(EXTERNAL)d external." % s["counts"], "",
             "| Check | Kind | Status | Detail | Legitimate route |", "|---|---|---|---|---|"]
    for f in findings:
        lines.append("| %s | %s | %s | %s | %s |" % (f.title, f.kind, f.severity,
                                                    (f.detail + ("; " + ", ".join(map(str, f.evidence[:5]))
                                                                 if f.evidence else "")).replace("|", "/"),
                                                    f.fix.replace("|", "/")))
    if repairs:
        lines += ["", "## Repairs this run", ""] + ["- %s: %s" % (k, json.dumps(v)) for k, v in repairs.items()]
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--game", default=str(DEFAULT_GAME))
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--repair", action="store_true")
    ap.add_argument("--page", action="store_true")
    ap.add_argument("--package", help="static compatibility check of a script-mod package folder instead")
    a = ap.parse_args(argv)
    game = Path(a.game)
    if a.package:
        fs = check_hybrid_package(Path(a.package), game)
        if a.json:
            print(json.dumps([asdict(f) for f in fs], indent=1))
        else:
            for f in fs:
                print("%-9s %-6s %-44s %s" % (f.kind, f.severity, f.title[:44], f.detail[:150]))
        return 1 if any(f.severity == "RED" for f in fs) else 0
    findings = diagnose(game)
    repairs = {}
    if a.repair:
        for f in findings:
            if f.repair and f.kind == "INTERNAL":
                repairs[f.id] = repair(game, f)
        if repairs:
            findings = diagnose(game)
    if a.page:
        PAGE.write_text(render_page(findings, repairs), encoding="utf-8")
    if a.json:
        print(json.dumps({"findings": [asdict(f) for f in findings], "summary": summary(findings),
                          "repairs": repairs}, indent=1))
    else:
        for f in findings:
            print("%-9s %-6s %-48s %s" % (f.kind, f.severity, f.title[:48], f.detail[:110]))
        for k, v in repairs.items():
            print("REPAIR %s -> %s" % (k, "verified" if v.get("ok") else v.get("why") or "re-check failed"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
