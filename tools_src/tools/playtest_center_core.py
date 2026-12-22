"""Blackwing Playtest Center core: stage, install, back up, remove and verify a play-test package.

This wraps the package's OWN files/install.ps1 (which already keeps backups and has -Remove); it does not
reimplement it. What it adds, in front of that script:

  * the package must pass tools/playtest_package_check.py (archive, CRC, every file SHA-256) first
  * extraction is zip-slip safe and re-verifies the extracted hashes
  * it refuses while BO7 (cod25-cod.exe) is running, and refuses a folder that is not a Kronos install
  * it refuses when the package would put a Stock Mod Zones loader DLL into the game folder, unless the
    caller explicitly allows it (the blocker ledger flags that unsigned-admission route; never silent)
  * a before/after snapshot of the game's mod state proves REMOVE put things back
Nothing here launches BO7. launch_plan() only describes what a PLAY button would start.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import playtest_package_check as ppc
import playtest_policy as policy
import playtest_restore as restore

GAME_PROCESS = "cod25-cod.exe"
KEEP_FOLDER = "blackwing_playtest"        # where install.ps1 keeps its own backups, inside kronos\
LOADER_DLL = "d3dcompiler_47.dll"
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class PlaytestError(RuntimeError):
    pass


def _sha(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest().upper()


def bo7_running(runner=subprocess.run) -> bool:
    try:
        out = runner(["tasklist", "/FI", f"IMAGENAME eq {GAME_PROCESS}", "/NH"], capture_output=True, text=True,
                     timeout=20, creationflags=NOWIN).stdout
    except (OSError, subprocess.SubprocessError):
        raise PlaytestError("Could not check whether BO7 is running, so nothing was changed.")
    return GAME_PROCESS.lower() in out.lower()


def validate_game_root(root) -> dict:
    root = Path(root)
    problems = []
    if not root.is_dir():
        problems.append("That folder does not exist.")
    elif not (root / "cod25" / "kronos" / "mods").is_dir():
        problems.append("No Kronos here: cod25\\kronos\\mods is missing. Pick the folder that holds KronosLauncher.exe.")
    return {"root": str(root), "ok": not problems, "problems": problems,
            "has_launcher": (root / "KronosLauncher.exe").is_file()}


def detect_game_roots(drives=None) -> list[str]:
    found = []
    for d in drives or [f"{c}:\\" for c in "CDEFGH"]:
        for name in ("BO7 Kronos", "Kronos", "Games\\BO7 Kronos", "Games\\Kronos"):
            p = Path(d) / name
            if (p / "cod25" / "kronos" / "mods").is_dir():
                found.append(str(p))
    return found


def _safe_member(name: str) -> bool:
    p = PurePosixPath(name.replace("\\", "/"))
    return not (p.is_absolute() or ".." in p.parts or (len(name) > 1 and name[1] == ":"))


def stage_package(zip_path, stage_dir, hash_files=True) -> Path:
    """Verify, then extract a package into stage_dir. Returns the package root folder inside it."""
    report = ppc.check(str(zip_path), crc=True, hash_files=hash_files)
    if report["integrity"] != "ok":
        raise PlaytestError("The package is damaged or unsafe: " + "; ".join(report["problems"][:3]))
    stage_dir = Path(stage_dir)
    try:
        import storage_manager as sm
        size = os.path.getsize(zip_path)
        sm.require_space_for_bytes(stage_dir, size, "package extraction", multiplier=2.5, minimum_gb=0.2)
    except PlaytestError:
        raise
    except Exception as exc:
        if exc.__class__.__name__ == "StorageError":
            raise PlaytestError(str(exc))
    stage_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as z:
        names = [i.filename for i in z.infolist()]
        if not all(_safe_member(n) for n in names):
            raise PlaytestError("The package contains an unsafe path; nothing was extracted.")
        z.extractall(stage_dir)
    tops = {n.split("/")[0] for n in names if n}
    root = stage_dir / next(iter(tops)) if len(tops) == 1 else stage_dir
    manifest = json.loads((root / "files" / "files.json").read_text(encoding="utf-8-sig"))
    for row in manifest.get("files", []):
        p = root / "files" / str(row["path"]).replace("\\", os.sep)
        if not p.is_file() or _sha(p) != str(row["sha256"]).upper():
            raise PlaytestError(f"Extracted file does not match its hash: {row['path']}")
    return root


def package_info(stage_root) -> dict:
    m = json.loads((Path(stage_root) / "files" / "files.json").read_text(encoding="utf-8-sig"))
    loader = (Path(stage_root) / "files" / "stock_mod_zones_by_its_maker" / LOADER_DLL).is_file()
    return {"title": m.get("title"), "version": m.get("version"), "way": m.get("way"), "folders": m.get("folders", []),
            "audio": m.get("audio", []), "two_players_tested": bool(m.get("two_players_tested")),
            "memory_gb": m.get("memory_gb"), "bytes": m.get("bytes"), "ships_loader": loader}


snapshot = restore.snapshot
diff_snapshots = restore.diff_snapshots
list_history = restore.list_history
unfinished = restore.unfinished


def stage_root() -> Path:
    """Staging directory on a configured build/data drive. Never silently falls back to C:."""
    candidates = [os.environ.get("BW_PLAYTEST_STAGE")]
    try:
        import storage_manager as sm
        candidates.append(sm.playtest_stage())
    except Exception:
        pass
    candidates.append(r"E:\Blackwing_Temp\playtest_stage")
    problems = []
    for c in candidates:
        if not c:
            continue
        try:
            p = Path(c)
            p.mkdir(parents=True, exist_ok=True)
            return p
        except OSError as exc:
            problems.append("%s (%s)" % (c, exc))
    raise PlaytestError("No staging drive is available. Blackwing will not fall back to C:. Tried: "
                        + "; ".join(problems))


def check_install_space(game_root, package_zip) -> None:
    """Raise PlaytestError when any drive involved in a safe install is too full."""
    try:
        import storage_manager as sm
        sm.check_space_before_install(game_root, str(package_zip))
    except PlaytestError:
        raise
    except Exception as exc:
        if exc.__class__.__name__ == "StorageError":
            raise PlaytestError(str(exc))
        # Storage helper unavailable: keep a conservative built-in check.
        free = shutil.disk_usage(stage_root()).free / 1_073_741_824
        try:
            need = max(os.path.getsize(package_zip) / 1_073_741_824 * 2.5 + 0.5, 2.0)
        except OSError:
            need = 2.0
        if free < need:
            raise PlaytestError("Staging drive has only %.1f GB free; need about %.1f GB." % (free, need))


def _run_installer(stage_root, game_root, remove=False, keep_others=True, runner=subprocess.run) -> dict:
    script = Path(stage_root) / "files" / "install.ps1"
    cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), "-Game", str(game_root)]
    if remove:
        cmd.append("-Remove")
    elif keep_others:
        cmd.append("-KeepOthers")      # never switch the player's other mods off from a button press
    r = runner(cmd, capture_output=True, text=True, timeout=1800, creationflags=NOWIN, stdin=subprocess.DEVNULL)
    return {"returncode": r.returncode, "output": (r.stdout or "")[-1500:] + (r.stderr or "")[-600:]}


def _guard(game_root, stage_root, running):
    """Every install/remove passes the policy first. There is no override and no 'loader already installed'
    exemption: an unsupported loader being present does not make a package supported."""
    g = validate_game_root(game_root)
    if not g["ok"]:
        raise PlaytestError(" ".join(g["problems"]))
    decision = policy.evaluate_staged(stage_root)
    if not decision["allowed"]:
        err = PlaytestError(policy.explain(decision))
        err.decision = decision
        raise err
    if running():
        raise PlaytestError("BO7 is running. Close it first, then try again. Nothing was changed.")
    return package_info(stage_root)


def _undo_and_report(journal, why):
    res = restore.undo(journal)
    return {"ok": False, "undone": res["ok"], "undo_problems": res["problems"], "message": why +
            (" The game folder was put back exactly as it was." if res["ok"] else
             " I could not fully restore the game folder: see the details. It will be retried the next time the window opens.")}


def install(stage_root, game_root, keep_others=True, running=bo7_running, runner=subprocess.run, history=None) -> dict:
    """Policy -> journal + backup -> run the package's installer -> verify nothing outside its folders changed.

    Any failure, or any change outside the folders the package declared, is undone from the backup and reported."""
    info = _guard(game_root, stage_root, running)
    try:
        import storage_manager as sm
        staged_bytes = 0
        for p in Path(stage_root).rglob("*"):
            if p.is_file():
                try:
                    staged_bytes += p.stat().st_size
                except OSError:
                    pass
        sm.require_space(game_root, max(staged_bytes * 2.5 / 1_073_741_824 + 0.5, 0.5), "game install")
    except PlaytestError:
        raise
    except Exception as exc:
        if exc.__class__.__name__ == "StorageError":
            raise PlaytestError(str(exc))
    journal = restore.begin(game_root, info["title"] or "package", info["folders"], info["audio"], history)
    before = journal.data["before"]
    try:
        res = _run_installer(stage_root, game_root, False, keep_others, runner)
    except BaseException:
        restore.undo(journal)                 # a half-written folder is worse than none
        raise
    after = snapshot(game_root)
    stray = restore.outside_allowed(before, after, info["folders"], info["audio"])
    if res["returncode"] != 0 or stray:
        why = ("The installer stopped." if res["returncode"] != 0 else
               "The installer changed files outside the folders the package declared (%s)." % ", ".join(stray[:3]))
        out = _undo_and_report(journal, why)
        out.update(action="install", title=info["title"], returncode=res["returncode"], output=res["output"], outside=stray)
        return out
    restore.finish(journal, True)
    return {"ok": True, "action": "install", "title": info["title"], "returncode": 0, "output": res["output"],
            "changes": diff_snapshots(before, after), "journal": journal.id,
            "message": f"{info['title']} is installed. Start KronosLauncher.exe, then: {info['way']}"}


def remove(game_root, running=bo7_running, history=None) -> dict:
    """Undo the newest installed journal for this game from its own backup. Independent of the package's script."""
    g = validate_game_root(game_root)
    if not g["ok"]:
        raise PlaytestError(" ".join(g["problems"]))
    if running():
        raise PlaytestError("BO7 is running. Close it first, then try again. Nothing was changed.")
    todo = [j for j in restore.unfinished(history, game_root)]
    for item in restore.list_history(history, game_root):
        if item["state"] == "installed":
            todo.append(restore.Journal.load(restore.history_root(history) / item["id"] / "journal.json"))
            break
    if not todo:
        return {"ok": True, "action": "remove", "message": "Nothing from the Playtest Center is installed."}
    results = [restore.undo(j) for j in todo]
    ok = all(r["ok"] for r in results)
    return {"ok": ok, "action": "remove", "results": results,
            "message": ("Removed. Your game folder matches how it was before the install." if ok else
                        "Removed, but the game folder is not exactly as it was before the install: see the details.")}


def recover(game_root, history=None) -> list:
    """Repair an install that was interrupted (power cut, crash). Safe to call every time the window opens."""
    return restore.recover(history, game_root)


def launch_plan(game_root) -> dict:
    """What a PLAY button would start. Never starts anything."""
    root = Path(game_root)
    exe = root / "KronosLauncher.exe"
    return {"would_start": str(exe) if exe.is_file() else None, "exists": exe.is_file(),
            "starts_game": False, "requires_owner_approval": True,
            "note": "BO7 is started by the player from KronosLauncher.exe; this tool never launches it itself."}



def installed_state(game_root, history=None) -> dict:
    """What the Playtest Center itself installed and has not undone, read from ITS journal (not from the
    package's own note, which a package could write or omit)."""
    found = [{"note": h["id"], "version": h["package"], "folders": h["folders"], "state": h["state"]}
             for h in restore.list_history(history, game_root) if h["state"] == "installed"]
    return {"installed": bool(found), "packages": found}


def play_ready(game_root, running=bo7_running, history=None) -> dict:
    """PLAY is allowed only when everything it needs is verifiably in place. Returns the reasons when not."""
    why = []
    g = validate_game_root(game_root)
    if not g["ok"]:
        why += g["problems"]
    elif not g["has_launcher"]:
        why.append("KronosLauncher.exe is not in that folder.")
    if g["ok"] and not installed_state(game_root, history)["installed"]:
        why.append("No play-test package is installed yet. Press Install first.")
    try:
        if running():
            why.append("BO7 is already running.")
    except PlaytestError as exc:
        why.append(str(exc))
    return {"ready": not why, "reasons": why}


# ── Already-installed script mods (read-only) ────────────────────────────────────────────────────────────
SUPPORTED_MOD_TYPES = {"script", "ui"}


def unsigned_loader_state(game_root) -> dict:
    """Is an unsigned zone loader active in this game folder? Read-only.

    Active = Stock Mod Zones enabled in mods.json, or a known proxy-loader DLL sitting next to the game exe
    (a proxy DLL is loaded by the game process whether or not mods.json enables its mod)."""
    root = Path(game_root)
    found = []
    for folder in (root, root / "cod25"):
        for name in policy.LOADER_NAMES:
            p = folder / name
            if p.is_file():
                found.append(str(p))
    enabled = {}
    try:
        enabled = json.loads((root / "cod25" / "kronos" / "mods.json").read_text(encoding="utf-8-sig")).get("enabled") or {}
    except (OSError, ValueError, AttributeError):
        enabled = {}
    smz = bool(enabled.get("stock_mod_zones"))
    reasons = []
    if smz:
        reasons.append(r"stock_mod_zones is enabled in cod25\kronos\mods.json")
    if found:
        reasons.append("proxy loader DLL present: " + ", ".join(found))
    return {"active": bool(reasons), "smz_enabled": smz, "proxy_dlls": found, "reasons": reasons}


def installed_mods(game_root) -> list:
    r"""Every mod folder in cod25\kronos\mods with its manifest facts and enabled flag. Read-only."""
    root = Path(game_root)
    mods_dir = root / "cod25" / "kronos" / "mods"
    try:
        enabled = json.loads((root / "cod25" / "kronos" / "mods.json").read_text(encoding="utf-8-sig")).get("enabled") or {}
    except (OSError, ValueError, AttributeError):
        enabled = {}
    out = []
    for mj in (sorted(mods_dir.glob("*/mod.json")) if mods_dir.is_dir() else []):
        try:
            j = json.loads(mj.read_text(encoding="utf-8-sig"))
            if not isinstance(j, dict):
                raise ValueError("not an object")
        except (OSError, ValueError) as exc:
            out.append({"folder": mj.parent.name, "readable": False, "error": str(exc)[:120]})
            continue
        requires = [str(x) for x in (j.get("requires") or [])]
        unsigned = sorted(policy.UNSIGNED_ROUTE_KEYS & set(j))
        has_ff = any(mj.parent.rglob("*.ff"))
        has_dll = any(mj.parent.rglob("*.dll"))
        problems = []
        # Kronos treats a manifest without "type" as a script mod; it is still checked for zones, DLLs and keys.
        mod_type = "script" if j.get("type") is None else str(j.get("type"))
        if mod_type not in SUPPORTED_MOD_TYPES:
            problems.append("type %r is not a plain script/ui mod" % j.get("type"))
        if mj.parent.name in policy.BLOCKED_REQUIREMENTS:
            problems.append("is the unsigned zone loader itself")
        if has_dll:
            problems.append("ships a native DLL")
        if set(requires) & policy.BLOCKED_REQUIREMENTS:
            problems.append("requires %s (unsigned zone loading)" % sorted(set(requires) & policy.BLOCKED_REQUIREMENTS)[0])
        if unsigned:
            problems.append("uses unsigned-route key %s" % unsigned[0])
        if has_ff:
            problems.append("contains custom .ff zones")
        missing = [r for r in requires if not (mods_dir / r / "mod.json").is_file()]
        off = [r for r in requires if r not in missing and not enabled.get(r)]
        if missing:
            problems.append("required mod missing: " + ", ".join(missing))
        if off:
            problems.append("required mod disabled: " + ", ".join(off))
        out.append({"folder": mj.parent.name, "readable": True, "name": str(j.get("name") or mj.parent.name),
                    "type": j.get("type"), "version": str(j.get("version") or ""),
                    "description": str(j.get("description") or ""), "requires": requires,
                    "enabled": bool(enabled.get(mj.parent.name)), "supported_route": not problems,
                    "problems": problems, "path": str(mj.parent)})
    return out


def installed_mod_ready(game_root, folder, running=bo7_running) -> dict:
    """PLAY readiness for an already-installed script mod: present, enabled, supported route, launcher present,
    no unsigned loader active, BO7 closed."""
    why = []
    g = validate_game_root(game_root)
    if not g["ok"]:
        why += g["problems"]
    elif not g["has_launcher"]:
        why.append("KronosLauncher.exe is not in that folder.")
    mod = next((m for m in installed_mods(game_root) if m.get("folder") == folder), None) if g["ok"] else None
    if g["ok"] and not mod:
        why.append("Mod folder %s is not installed." % folder)
    elif mod:
        if not mod.get("enabled"):
            why.append("%s is installed but disabled in mods.json." % folder)
        why += mod.get("problems") or []
    if g["ok"]:
        loader = unsigned_loader_state(game_root)
        if loader["active"]:
            why.append("Unsigned loader active (" + "; ".join(loader["reasons"]) + "). Disable it for a supported session.")
    try:
        if running():
            why.append("BO7 is already running.")
    except PlaytestError as exc:
        why.append(str(exc))
    return {"ready": not why, "reasons": why, "mod": mod}


def play_installed_mod(game_root, folder, running=bo7_running, starter=subprocess.Popen) -> dict:
    """Open KronosLauncher for an installed, supported script mod. Called only from a button the owner presses."""
    state = installed_mod_ready(game_root, folder, running)
    if not state["ready"]:
        raise PlaytestError(" ".join(state["reasons"]))
    discard_stale_autostart(game_root, running)
    exe = Path(game_root) / "KronosLauncher.exe"
    starter([str(exe)], cwd=str(exe.parent))
    return {"started": str(exe), "note": "Kronos opened. Start BO7 there; the map is in its mod's menu entry."}


def play(game_root, running=bo7_running, starter=subprocess.Popen, history=None) -> dict:
    """Start KronosLauncher.exe, the same thing the owner would double-click. Only called from a button the
    owner presses; tests inject a fake starter and never reach a real launch."""
    state = play_ready(game_root, running, history)
    if not state["ready"]:
        raise PlaytestError(" ".join(state["reasons"]))
    discard_stale_autostart(game_root, running)
    exe = Path(game_root) / "KronosLauncher.exe"
    starter([str(exe)], cwd=str(exe.parent))
    return {"started": str(exe), "note": "Kronos opened. Pick Zombies > Select Match > CUSTOM MAPS in the game."}


# ── Opt-in "Launch straight into map (hide Kronos)" ────────────────────────────────────────────────────────
# KronosLauncher has no known command-line switch that starts BO7, so this mode opens the launcher minimized and
# lets the existing Auto Tester (tools/auto_tester_core.py, the launch step of data/autotest/straight_to_map.json)
# press the launcher's Play button. 12-06: BO7 runs elevated, so its menus can not be clicked from outside (UIPI);
# the map row is now started inside BO7 by the Blackwing Menu autostart (see write_autostart_request below). Kronos still starts and runs BO7 underneath; nothing
# here loads a map independently of Kronos. The readiness checks are the unchanged play_ready /
# installed_mod_ready ones, and live input needs the owner's explicit confirmation (authorized=True).
STRAIGHT_SCRIPT = "straight_to_map"
STRAIGHT_NOTE = ("Kronos runs underneath: KronosLauncher still starts BO7; it was only opened minimized and its Play "
                 "button pressed for you. This is not independent map loading.")
SW_SHOWMINNOACTIVE = 7
SW_MINIMIZE = 6
STRAIGHT_ROW_TOP, STRAIGHT_ROW_STEP = 167, 52.5   # Standard list rows, 1400-wide space (same as bo7_test_runner)


def _straight_script_path() -> Path:
    """The workbench copy first (so a row fixed after a live run applies without a rebuild), then a bundled copy."""
    name = Path("data") / "autotest" / (STRAIGHT_SCRIPT + ".json")
    cands = []
    try:
        import bw_paths
        cands.append(Path(bw_paths.workbench()) / name)
    except Exception:  # noqa: BLE001
        pass
    cands.append(HERE.parent / name)
    if getattr(sys, "_MEIPASS", None):
        cands.append(Path(sys._MEIPASS) / name)
    return next((c for c in cands if c.is_file()), cands[-1])


def straight_script(path=None) -> dict:
    p = Path(path) if path else _straight_script_path()
    try:
        data = json.loads(p.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise PlaytestError("Straight-to-map script %s is missing or unreadable: %s" % (p, exc))
    if not isinstance(data, dict) or not isinstance(data.get("steps"), list):
        raise PlaytestError("Straight-to-map script %s has no steps." % p)
    return data


def straight_route(map_key, script=None) -> dict | None:
    """The menu route for one Playtest Center card key, or None. 'unverified' lists the steps nobody has seen live."""
    try:
        sc = script if script is not None else straight_script()
    except PlaytestError:
        return None
    r = (sc.get("routes") or {}).get(str(map_key or ""))
    if not isinstance(r, dict):
        return None
    try:
        row = int(r.get("row"))
    except (TypeError, ValueError):
        return None
    if not 1 <= row <= 30:
        return None
    verified = bool(r.get("row_verified"))
    return {"key": str(map_key), "map_title": str(r.get("map_title") or map_key), "host_map": str(r.get("host_map") or ""),
            "row": row, "row_verified": verified, "path": str(r.get("path") or ""),
            "unverified": [] if verified else ["map row %d = %s (%s)" % (row, r.get("map_title") or map_key,
                                                                         r.get("path") or "Standard list")]}


def straight_vars(route) -> dict:
    return {"map_title": route["map_title"], "host_map": route["host_map"], "row": route["row"],
            "row_y": int(STRAIGHT_ROW_TOP + STRAIGHT_ROW_STEP * (route["row"] - 1)), "list_y": 165,
            "row_state": "VERIFIED" if route["row_verified"] else "UNVERIFIED"}


def minimized_startupinfo():
    """STARTUPINFO asking Windows to show the launcher minimized without focus (None off Windows)."""
    if not hasattr(subprocess, "STARTUPINFO"):
        return None
    si = subprocess.STARTUPINFO()
    si.dwFlags |= getattr(subprocess, "STARTF_USESHOWWINDOW", 1)
    si.wShowWindow = SW_SHOWMINNOACTIVE
    return si


def start_launcher_minimized(game_root, folder=None, running=bo7_running, starter=subprocess.Popen, history=None) -> dict:
    """Same readiness gate as play_installed_mod (folder given) or play (package), then KronosLauncher minimized."""
    state = installed_mod_ready(game_root, folder, running) if folder else play_ready(game_root, running, history)
    if not state["ready"]:
        raise PlaytestError(" ".join(state["reasons"]))
    exe = Path(game_root) / "KronosLauncher.exe"
    kw = {"cwd": str(exe.parent)}
    si = minimized_startupinfo()
    if si is not None:
        kw["startupinfo"] = si
    starter([str(exe)], **kw)
    return {"started": str(exe), "minimized": True}


def _atc():
    import auto_tester_core  # the one copy of the menu clicks, input gate, STOP and security-prompt checks
    return auto_tester_core


def _default_minimize():
    atc = _atc()
    n = 0
    for w in atc.launcher_windows():
        try:
            atc.user32.ShowWindow(w[0], SW_MINIMIZE)
            n += 1
        except Exception:  # noqa: BLE001
            pass
    return n


# ── In-game autostart through the Blackwing Menu (replaces clicking BO7's menus) ──────────────────────────────
# BO7 (cod25-cod.exe) runs elevated, so Windows (UIPI) drops every click / key another program sends it. The
# straight-to-map route therefore only clicks KronosLauncher (not elevated) and leaves the map choice to our own
# Blackwing Menu mod: a ONE-SHOT request file, written while BO7 is closed, that the menu's
# lua\blackwing_autostart_post.lua reads at the Zombies menu and starts with the same Select Match row code
# (countdown, Esc / B cancels, used once). Lua only: no DLL, no .ff, no stock_mod_zones, no loader or signature step.
AUTOSTART_MOD = "blackwing_menu"
AUTOSTART_LUA = "blackwing_autostart_post.lua"
AUTOSTART_REQUEST = "blackwing_autostart_request_post.lua"
AUTOSTART_TTL = 900                     # seconds; the Lua ignores an older request (when the game has os.time)
# "frontend" (start the row from the BO7 title screen) CRASHED BO7 live 2026-12-06 02:03 (c0000005 at
# cod25-cod.exe+33ad13e, evidence D:\zm_bo7_logs\autotest\20261206_020043_autostart_check). Only the Zombies-menu start is
# allowed; it was verified live the same night (Kino Hybrid match HUD 1 min 50 s after launch).
AUTOSTART_START_FROM = ("zombies_menu",)
# Playtest Center card key -> the Select Match row title the Lua starts (its MAPS table holds the same keys)
AUTOSTART_MAPS = {"kino": "Kino der Toten (Hybrid)", "blackwing": "Blackwing Station",
                  "mustafar": "Battlefront: Mustafar", "harvest": "Harvest Feast",
                  "giant": "The Giant (Hybrid)", "origins": "Origins (Hybrid)",
                  "anim_probe": "Animation probe (test)"}
AUTOSTART_UNVERIFIED = ("in-game autostart verified live once (kino, 2026-12-06 02:05); other maps not seen live yet, "
                        "and BO7 waits at the title list until ZOMBIES is chosen")
AUTOSTART_LOG_RE = r"blackwing menu: autostart "
AUTOSTART_HUD_RE = r"blackwing qol: counter: BO3 block"


def autostart_lua_dir(game_root) -> Path:
    return Path(game_root) / "cod25" / "kronos" / "mods" / AUTOSTART_MOD / "lua"


def autostart_request_path(game_root) -> Path:
    return autostart_lua_dir(game_root) / AUTOSTART_REQUEST


def autostart_state(game_root) -> dict:
    """Is the Blackwing Menu with its autostart Lua installed and enabled here? Read-only."""
    root = Path(game_root)
    reasons = []
    lua = autostart_lua_dir(root) / AUTOSTART_LUA
    installed = lua.is_file()
    if not installed:
        reasons.append("The Blackwing Menu autostart (%s) is not installed in %s." % (AUTOSTART_LUA, lua.parent))
    try:
        enabled = json.loads((root / "cod25" / "kronos" / "mods.json").read_text(encoding="utf-8-sig")).get("enabled") or {}
    except (OSError, ValueError, AttributeError):
        enabled = {}
    on = bool(enabled.get(AUTOSTART_MOD))
    if not on:
        reasons.append("%s is not enabled in cod25\\kronos\\mods.json." % AUTOSTART_MOD)
    req = autostart_request_path(root)
    return {"ready": not reasons, "installed": installed, "enabled": on, "reasons": reasons,
            "lua": str(lua), "request": str(req) if req.is_file() else None}


def render_autostart_request(map_key, nonce, created, ttl=AUTOSTART_TTL, start_from="zombies_menu") -> str:
    """The request as a Lua data file. Every value is checked here, so nothing outside the whitelist reaches Lua."""
    if map_key not in AUTOSTART_MAPS:
        raise PlaytestError("No in-game autostart for '%s'." % map_key)
    if not (isinstance(nonce, str) and 8 <= len(nonce) <= 64 and nonce.isalnum() and nonce.isascii()):
        raise PlaytestError("Bad autostart nonce.")
    if start_from not in AUTOSTART_START_FROM:
        raise PlaytestError("Bad autostart start_from %r." % (start_from,))
    created, ttl = int(created), int(ttl)
    if not 60 <= ttl <= 3600:
        raise PlaytestError("Autostart ttl must be 60..3600 s.")
    return ("-- Blackwing Playtest Center: ONE-SHOT autostart request (generated; safe to delete while BO7 is closed).\n"
            "-- Read by blackwing_autostart_post.lua at the Zombies menu, used once. Map: %s\n"
            "rawset(_G, \"BLACKWING_AUTOSTART_REQUEST\", { version = 1, map = \"%s\", mode = \"solo\", "
            "nonce = \"%s\", created = %d, ttl = %d, start_from = \"%s\" })\n"
            % (AUTOSTART_MAPS[map_key], map_key, nonce, created, ttl, start_from))


def read_autostart_request(game_root) -> dict | None:
    """Parse a request file this module wrote (None when absent / not ours). Read-only."""
    import re
    p = autostart_request_path(game_root)
    try:
        text = p.read_text(encoding="utf-8")
    except OSError:
        return None
    m = re.search(r'map = "(\w+)", mode = "(\w+)", nonce = "(\w+)", created = (\d+), ttl = (\d+), '
                  r'start_from = "(\w+)"', text)
    if not m:
        return None
    return {"map": m.group(1), "mode": m.group(2), "nonce": m.group(3), "created": int(m.group(4)),
            "ttl": int(m.group(5)), "start_from": m.group(6), "path": str(p)}


def write_autostart_request(game_root, map_key, running=bo7_running, now=None, nonce=None, ttl=AUTOSTART_TTL,
                            start_from="zombies_menu") -> dict:
    """Write the one-shot request into the installed Blackwing Menu. Refuses while BO7 runs (installed mod files are
    never changed then) and when the menu's autostart Lua is missing or the mod disabled."""
    import secrets
    import time as _time
    g = validate_game_root(game_root)
    if not g["ok"]:
        raise PlaytestError(" ".join(g["problems"]))
    if running():
        raise PlaytestError("BO7 is already running; the autostart request was not written. Close BO7 first.")
    if map_key not in AUTOSTART_MAPS:
        raise PlaytestError("No in-game autostart for '%s'." % map_key)
    st = autostart_state(game_root)
    if not st["ready"]:
        raise PlaytestError(" ".join(st["reasons"]))
    created = int((now or _time.time)())
    nonce = nonce or secrets.token_hex(8)
    text = render_autostart_request(map_key, nonce, created, ttl, start_from)
    dest = autostart_request_path(game_root)
    tmp = dest.with_name(dest.name + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, dest)
    return {"path": str(dest), "sha256": _sha(dest), "map": map_key, "title": AUTOSTART_MAPS[map_key],
            "nonce": nonce, "created": created, "expires": created + int(ttl), "start_from": start_from}


def clear_autostart_request(game_root, running=bo7_running) -> bool:
    """Delete a leftover request so a normal launch is never redirected. Only while BO7 is closed. True = removed."""
    p = autostart_request_path(game_root)
    if not p.is_file():
        return False
    if running():
        raise PlaytestError("BO7 is running; the autostart request is left alone until it is closed.")
    p.unlink()
    return True


def discard_stale_autostart(game_root, running=bo7_running, log=lambda s: None) -> bool:
    """Best effort before a normal PLAY: remove a leftover request (never raises)."""
    try:
        removed = clear_autostart_request(game_root, running)
    except (PlaytestError, OSError) as exc:
        log("Autostart request left in place: %s" % exc)
        return False
    if removed:
        log("Removed a leftover in-game autostart request, so this launch opens the menus as usual.")
    return removed


def autostart_script(script=None) -> dict:
    """The Auto Tester script for the autostart route: ONLY the KronosLauncher Play step from straight_to_map.json,
    then read-only waits on poi_reg.log. No step sends input to BO7."""
    sc = script if script is not None else straight_script()
    launch = next((dict(s) for s in sc.get("steps") or [] if isinstance(s, dict) and s.get("type") == "launch"), None)
    if launch is None:
        raise PlaytestError("Straight-to-map script has no KronosLauncher launch step.")
    launch["label"] = "Kronos (minimized): Play tab, Play - Kronos starts BO7"
    return {"name": "straight_to_map_autostart",
            "description": "KronosLauncher Play only; the map is started inside BO7 by the Blackwing Menu autostart.",
            "steps": [launch,
                      {"type": "wait_log", "regex": AUTOSTART_LOG_RE + r"\w+ \(row", "from": "start", "timeout": 900,
                       "label": "Blackwing Menu started the map row (autostart line in poi_reg.log)"},
                      {"type": "wait_log", "regex": AUTOSTART_HUD_RE, "from": "start", "timeout": 420,
                       "label": "match HUD up (BO3 block counter)"},
                      {"type": "check_log", "regex": "Com_ERROR", "expect": "absent", "label": "no Com_ERROR"}]}


def run_straight_to_map(game_root, map_key, folder=None, authorized=False, running=bo7_running,
                        starter=subprocess.Popen, runner_factory=None, find_launcher=None, minimize=None,
                        log=lambda s: None, sleep=None, launcher_timeout=60, settle=5, history=None,
                        now=None, nonce=None, start_from="zombies_menu") -> dict:
    """One PLAY: write the one-shot in-game autostart request, open KronosLauncher minimized and let the Auto Tester
    press its Play button. BO7 itself is never clicked: the Blackwing Menu starts the map row inside the game.
    Only after the owner confirmed (authorized=True). Tests inject fake starter/runner/window functions."""
    if not authorized:
        raise PlaytestError("Launch straight into map needs the owner's confirmation; nothing was started.")
    script = straight_script()
    route = straight_route(map_key, script)
    if not route or map_key not in AUTOSTART_MAPS:
        raise PlaytestError("No straight-to-map route for '%s'. Turn the option off and use the normal PLAY." % map_key)
    sleep = sleep or __import__("time").sleep
    find_launcher = find_launcher or (lambda: _atc().launcher_windows())
    minimize = minimize or _default_minimize
    if runner_factory is None:
        def runner_factory(sc, vars_, emit):
            return _atc().Runner(sc, vars_, emit=emit, launch_authorized=True)
    # same readiness gate as before (BO7 closed, mod enabled, no unsigned loader), checked BEFORE any file is written
    ready = installed_mod_ready(game_root, folder, running) if folder else play_ready(game_root, running, history)
    if not ready["ready"]:
        raise PlaytestError(" ".join(ready["reasons"]))
    req = write_autostart_request(game_root, map_key, running=running, now=now, nonce=nonce, start_from=start_from)
    log("In-game autostart request written for %s (nonce %s, valid %d min): %s" % (
        req["title"], req["nonce"], AUTOSTART_TTL // 60, req["path"]))
    try:
        start_launcher_minimized(game_root, folder, running, starter, history)
    except Exception:
        discard_stale_autostart(game_root, running, log)
        raise
    log("KronosLauncher opened minimized. Waiting for its window …")
    waited = 0.0
    while not find_launcher():
        if waited >= launcher_timeout:
            raise PlaytestError("KronosLauncher's window did not appear within %ds; nothing was clicked. The autostart "
                                "request stays until the next PLAY (or %d min)." % (launcher_timeout, AUTOSTART_TTL // 60))
        sleep(1)
        waited += 1
    sleep(settle)
    unverified = [AUTOSTART_UNVERIFIED]
    log("UNVERIFIED step(s): " + "; ".join(unverified))
    log("In BO7: the Blackwing Menu shows 'Blackwing: starting %s from the Playtest Center' with a countdown; "
        "Esc / B cancels. If BO7 stops at the game mode select, pick ZOMBIES." % req["title"])
    state = {"minimized": False, "folder": None}

    def emit(kind, **kw):
        if kind == "log":
            log(kw.get("text", ""))
        elif kind == "step" and kw.get("i") == 0 and kw.get("status") == "ok" and not state["minimized"]:
            state["minimized"] = True
            try:
                minimize()
                log("BO7 started; KronosLauncher minimized again (it keeps running underneath).")
            except Exception as exc:  # noqa: BLE001
                log("Could not minimize KronosLauncher: %s" % exc)
        elif kind == "done":
            state["folder"] = kw.get("folder")
    vars_ = straight_vars(route)
    vars_.update({"autostart_nonce": req["nonce"], "autostart_map": map_key})
    result = runner_factory(autostart_script(script), vars_, emit).run()
    route = dict(route, unverified=unverified, way="in-game autostart (Blackwing Menu)")
    return {"result": result, "folder": state["folder"], "route": route, "unverified": unverified,
            "request": req, "note": STRAIGHT_NOTE}


# Blackwing playtest packages carry this prefix in the PLAYTEST folder (PLAYTEST_NACHT.zip, ...).
PLAYTEST_PACKAGE_PREFIX = "PLAYTEST_"
# Bump when discovery output changes shape or meaning; invalidates every cached verdict.
DISCOVERY_SCHEMA = "3-modfolders-20261205"
DEFAULT_PLAYTEST_ROOTS = ("G:/My Drive/Blackwing/PLAYTEST", "D:/zm_bo7_staging/playtest_packages")
CHECK_CACHE = Path(os.environ.get(
    "BW_PLAYTEST_CHECK_CACHE",
    Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Blackwing" / "playtest_check_cache.json"))


def _policy_fingerprint() -> str:
    """Cache entries are valid only for the package-check and policy code that produced them."""
    parts = ["discovery:%s" % DISCOVERY_SCHEMA]
    for mod in (ppc, policy):
        try:
            st = os.stat(mod.__file__)
            parts.append("%s:%d:%d" % (os.path.basename(mod.__file__), st.st_size, int(st.st_mtime)))
        except (OSError, TypeError):
            parts.append(os.path.basename(str(getattr(mod, "__file__", "?"))))
    if getattr(sys, "frozen", False):
        # one-file EXE: module paths point into a temp folder that does not exist, so the source stat above
        # degrades to bare names. Tie the cache to the EXE itself so a rebuilt EXE never reuses old verdicts.
        try:
            st = os.stat(sys.executable)
            parts.append("exe:%d:%d" % (st.st_size, int(st.st_mtime)))
        except OSError:
            parts.append("exe:?")
    return "|".join(parts)


def _zip_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest().upper()


def _load_check_cache() -> dict:
    try:
        data = json.loads(CHECK_CACHE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_check_cache(cache: dict) -> None:
    try:
        CHECK_CACHE.parent.mkdir(parents=True, exist_ok=True)
        if len(cache) > 200:
            for key in list(cache)[:-200]:
                cache.pop(key, None)
        CHECK_CACHE.write_text(json.dumps(cache, indent=1), encoding="utf-8")
    except OSError:
        pass


def playtest_roots(primary: str | None = None) -> list[Path]:
    """Every folder scanned for PLAYTEST_*.zip packages, de-duplicated. BW_PLAYTEST_ROOTS replaces
    the defaults (os.pathsep-separated). An explicit non-default primary scans only itself, so callers
    that point at one folder (tests, a custom selection) get exactly that folder."""
    env = os.environ.get("BW_PLAYTEST_ROOTS")
    default_primary = os.environ.get("BW_PLAYTEST_PACKAGES", DEFAULT_PLAYTEST_ROOTS[0])
    if env:
        raw = env.split(os.pathsep)
    elif primary and os.path.normcase(os.path.abspath(primary)) != os.path.normcase(os.path.abspath(default_primary)):
        raw = [primary]
    else:
        raw = [primary or default_primary] + list(DEFAULT_PLAYTEST_ROOTS[1:])
    out, seen = [], set()
    for item in raw:
        item = str(item or "").strip()
        if not item:
            continue
        norm = os.path.normcase(os.path.abspath(item))
        if norm not in seen:
            seen.add(norm)
            out.append(Path(item))
    return out


def discover_mod_folder_builds(mod_roots=None, key=None) -> list:
    """Unpacked own_map map builds (folders with mod.json). Always computed live (about 2 s), never cached,
    so a rebuild shows up on the next refresh. Read-only."""
    try:
        import playtest_mod_folders as MF
        return MF.discover_mod_folders(mod_roots, key)
    except Exception as exc:  # noqa: BLE001
        return [{"kind": "mod_folder", "path": "", "name": "?", "title": "mod-folder discovery failed",
                 "build": "", "status": "BLOCKED", "playable": False, "version": "", "repairable": [],
                 "assets": [], "collision": {}, "scripts": [],
                 "problems": [{"code": "inspect_error", "detail": str(exc)[:200], "repairable": False}]}]


def discover_playtest_packages(playtest_root: str | None = None, standalone_root: str | None = None,
                               mod_roots=None) -> dict:
    """Offline discovery of playtest packages and standalone maps for the selection menu.

    Scans every package root from playtest_roots() (G:/My Drive/Blackwing/PLAYTEST by default, plus
    local staging folders) for PLAYTEST_*.zip packages and checks each exactly the way the Install
    button does (archive + CRC + every file SHA-256 through playtest_package_check, then the install
    policy through playtest_policy). The policy step runs against a disposable temp staging folder,
    never against the real game folder.

    Also lists standalone (Godot) maps from playtest_library with their launch validation, so one
    selection menu can serve both the installed-package flow and standalone playtesting.

    Purely offline: never launches anything, never touches the game folder, never modifies game files.
    Returns {"packages": [...], "standalone": [...], "roots_scanned": [...], "error": ...}.
    """
    roots = playtest_roots(playtest_root)
    found = {"packages": [], "standalone": [], "mod_folders": [], "roots_scanned": [str(r) for r in roots],
             "cache_hits": 0, "error": None}
    if mod_roots is None and playtest_root and not os.environ.get("BW_MOD_FOLDER_ROOTS"):
        default_primary = os.environ.get("BW_PLAYTEST_PACKAGES", DEFAULT_PLAYTEST_ROOTS[0])
        if os.path.normcase(os.path.abspath(playtest_root)) != os.path.normcase(os.path.abspath(default_primary)):
            mod_roots = []      # an explicit custom folder scans only itself (same rule as playtest_roots)
    found["mod_folders"] = discover_mod_folder_builds(mod_roots)
    existing = [r for r in roots if r.is_dir()]
    if not existing:
        found["error"] = "No playtest folder found. Looked in: %s" % "; ".join(str(r) for r in roots)
        return found

    import playtest_library as PL  # noqa: E402  (imported lazily: keeps the core import graph unchanged)

    cache = _load_check_cache()
    cache_dirty = False
    seen_zips = set()
    for root in existing:
        for z in sorted(root.glob("*.zip")):
            if not z.is_file() or not z.name.startswith(PLAYTEST_PACKAGE_PREFIX):
                continue
            zkey = os.path.normcase(str(z.resolve()))
            if zkey in seen_zips:
                continue
            seen_zips.add(zkey)
            entry = {"kind": "package", "zip": str(z), "name": z.name, "root": str(root),
                     "title": "", "version": "", "folders": [],
                     "integrity": "failed", "problems": [],
                     "warnings": [], "policy_allowed": None, "refusals": [], "playable": False,
                     "two_players_tested": False}
            try:
                zip_sha = _zip_sha256(z) + "|" + _policy_fingerprint()
                cached = cache.get(zip_sha)
                if isinstance(cached, dict) and cached.get("cache_version") == 1:
                    entry.update({k: cached[k] for k in
                                  ("title", "version", "folders", "integrity", "problems",
                                   "warnings", "policy_allowed", "refusals", "playable") if k in cached})
                    found["cache_hits"] += 1
                else:
                    rep = ppc.check(str(z), crc=True, hash_files=True)
                    entry["integrity"] = rep.get("integrity")
                    entry["problems"] = [str(p) for p in (rep.get("problems") or [])]
                    entry["warnings"] = [str(w) for w in (rep.get("warnings") or [])]
                    entry["playable"] = str(rep.get("integrity")) == "ok"
                    if entry["playable"]:
                        stage_dir = Path(tempfile.mkdtemp(prefix="bw_pc_discover_", dir=str(stage_root())))
                        try:
                            st_root = stage_package(str(z), stage_dir)
                            info = package_info(st_root)
                            entry["title"] = str(info.get("title") or "")
                            entry["version"] = str(info.get("version") or "")
                            entry["folders"] = [str(f) for f in (info.get("folders") or [])]
                            entry["two_players_tested"] = bool(info.get("two_players_tested"))
                            dec = policy.evaluate_staged(st_root)
                            entry["policy_allowed"] = bool(dec.get("allowed"))
                            entry["refusals"] = [dict(r) for r in (dec.get("refusals") or [])]
                            entry["playable"] = bool(dec.get("allowed"))
                        finally:
                            shutil.rmtree(stage_dir, ignore_errors=True)
                    cache[zip_sha] = {"cache_version": 1, **{k: entry[k] for k in
                                      ("title", "version", "folders", "integrity", "problems",
                                       "warnings", "policy_allowed", "refusals", "playable",
                                       "two_players_tested")}}
                    cache_dirty = True
            except Exception as exc:  # noqa: BLE001 - a discovery must never crash the window
                entry["problems"].append("discovery error: %s" % exc)
            found["packages"].append(entry)
    if cache_dirty:
        _save_check_cache(cache)

    for m in PL.discover_standalone_maps(standalone_root):
        ok = PL.validate_standalone_project(m["path"])
        found["standalone"].append({
            "kind": "standalone",
            "map_key": m["key"],
            "name": m["name"],
            "game": m.get("game") or "standalone",
            "version": m.get("version") or "1.0",
            "path": m["path"],
            "is_bo7_native": False,
            "playable": bool(ok.get("valid") and not ok.get("missing_scripts")),
            "missing_files": [str(f) for f in (ok.get("missing_files") or [])],
            "missing_scripts": [str(s) for s in (ok.get("missing_scripts") or [])],
            "has_godot_project": bool(ok.get("has_godot_project")),
        })
    return found


def make_shortcut(target, arguments, shortcut_path, working_dir=None, icon=None, runner=subprocess.run) -> dict:
    """Write a Windows .lnk through WScript.Shell.

    The values go to a fixed script file as real -File parameters. (Passing them after -Command does not bind
    them to a param() block, and paths with spaces then break the parse.)"""
    import tempfile
    script = ("param([string]$lnk,[string]$target,[string]$arguments,[string]$wd,[string]$icon)\n"
              "$s=(New-Object -ComObject WScript.Shell).CreateShortcut($lnk)\n"
              "$s.TargetPath=$target\n$s.Arguments=$arguments\n"
              "if($wd){$s.WorkingDirectory=$wd}\nif($icon){$s.IconLocation=$icon}\n$s.Save()\n")
    Path(shortcut_path).parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(suffix=".ps1", prefix="bw_lnk_")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(script)
        r = runner(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", tmp, str(shortcut_path), str(target),
                    arguments or "", str(working_dir or ""), str(icon or "")],
                   capture_output=True, text=True, timeout=60, creationflags=NOWIN)
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass
    ok = r.returncode == 0 and Path(shortcut_path).is_file()
    return {"ok": ok, "path": str(shortcut_path), "error": None if ok else (r.stderr or r.stdout or "failed")[-300:]}


def self_test(workdir=None) -> dict:
    """Real stage -> policy -> install -> undo against a DISPOSABLE fake game folder.

    Used by the packaged EXE's --bw-self-test. It builds its own tiny package and its own history folder, so it
    needs no network, no real BO7 and writes nothing outside a temp folder. Raises on any mismatch."""
    import tempfile
    import zipfile
    base = Path(workdir or tempfile.mkdtemp(prefix="bw_playtest_selftest_"))
    try:
        game, hist = base / "FAKE_BO7", base / "history"
        (game / "cod25" / "kronos" / "mods" / "other_mod").mkdir(parents=True)
        (game / "cod25" / "kronos" / "mods" / "other_mod" / "mod.json").write_text('{"name":"other"}', encoding="utf-8")
        (game / "cod25" / "kronos" / "mods.json").write_text(json.dumps({"enabled": {"other_mod": True}}), encoding="utf-8")
        (game / "KronosLauncher.exe").write_bytes(b"MZ")
        ps1 = ('param([string]$Game = "", [switch]$Remove, [switch]$KeepOthers)\n'
               # same shape as the real installer's check, but never the real game: a running BO7 must not fail the self test
               'if (Get-Process -Name "cod25-cod_bw_selftest_never_running" -ErrorAction SilentlyContinue) { exit 1 }\n'
               '$mods = Join-Path $Game "cod25\\kronos\\mods"; $here = Split-Path -Parent $MyInvocation.MyCommand.Path\n'
               'Copy-Item -Recurse (Join-Path $here "mods\\bw_own_selftest") (Join-Path $mods "bw_own_selftest")\n'
               '$cfg = Join-Path $Game "cod25\\kronos\\mods.json"; $j = Get-Content $cfg -Raw | ConvertFrom-Json\n'
               '$j.enabled | Add-Member NoteProperty bw_own_selftest $true -Force\n'
               '$j | ConvertTo-Json -Depth 10 | Set-Content -Path $cfg\n')
        mod = b'{"name":"selftest"}'
        files = {"install.ps1": ps1.encode("utf-8"), "mods/bw_own_selftest/mod.json": mod}
        manifest = {"title": "Self test", "version": "st1", "way": "n/a", "folders": ["bw_own_selftest"], "audio": [],
                    "two_players_tested": False,
                    "files": [{"path": k, "sha256": hashlib.sha256(v).hexdigest().upper()} for k, v in files.items()]}
        pkg = base / "selftest.zip"
        with zipfile.ZipFile(pkg, "w") as z:
            z.writestr("PKG/files/files.json", json.dumps(manifest))
            for k, v in files.items():
                z.writestr("PKG/files/" + k, v)
        root = stage_package(pkg, base / "stage")
        before = snapshot(game)
        assert not play_ready(game, lambda: False, hist)["ready"], "PLAY must stay off before install"
        res = install(root, game, running=lambda: False, history=hist)
        assert res["ok"], res.get("message")
        assert installed_state(game, hist)["installed"], "install left no journal"
        assert play_ready(game, lambda: False, hist)["ready"], "PLAY must be ready after install"
        assert not play_ready(game, lambda: True, hist)["ready"], "PLAY must stay off while BO7 runs"
        rm = remove(game, running=lambda: False, history=hist)
        assert rm["ok"], rm
        assert not diff_snapshots(before, snapshot(game)), "remove did not restore the folder"
        assert not installed_state(game, hist)["installed"], "remove left a journal entry"
        return {"ok": True, "installed_files": res["changes"].get("files", {}).get("added_count", 0)}
    finally:
        if workdir is None:
            shutil.rmtree(base, ignore_errors=True)
