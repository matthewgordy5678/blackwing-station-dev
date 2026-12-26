r"""menu_maker_core.py - Blackwing Menu Maker: design an in-game mod menu without code (12-01, claude-menu-maker).

One LAYOUT (data\menu_layout.json) drives every game:
    {"version": 1, "stamp": "...", "theme": {"accent": "#e8611a", ...},
     "tabs": [{"id": "setup", "title": "MATCH SETUP", "hidden": false, "special": ""|"hero"|"perks",
               "rows": [{"key": "PLAY/Our Maps", "label": "...", "desc": "...", "kind": "pick", "hidden": false,
                         "needs": ""|"phantom", "custom": false,
                         "export": {"dvar": "bw_x", "values": [...], "labels": [...]} | {"cmd": "name"} | {"info": "dvar"}}]}]}
    key "TAB/old label" = a row of the hand-written BO7 F7 menu (blackwing_menu_post.lua buildView); custom rows
    (custom = true) carry their own action in "export" (a dvar to cycle or a command name).

Targets
    BO7  -> blackwing_menu_layout_post.lua (data only: rawset BLACKWING_MENU_LAYOUT) + a patched copy of
            blackwing_menu_post.lua that applies it IN PLACE on its VIEW table (tab order / names, row order / labels /
            descriptions / hidden, custom dvar or bw_cmd rows, theme colours). Staged to D:\zm_bo7_staging\menu_maker\
            only; `install` (BO7 closed) copies both into kronos\mods\blackwing_menu\lua after a backup.
    BO3  -> T7 LUI Lua (rows in the Esc list, the owner's three-road style: ExecNow set / SetDvar / SendMenuResponse)
            + GSC handler, D:\zm_bo7_staging\bo3_export\menu\ (offline, never touches the BO3 project).
    WaW / BO1 -> menudef .menu files (one per tab) + menu list + GSC menuresponse handler,
            D:\zm_bo7_staging\waw_export\menu\ and bo1_export\menu\ (UNVERIFIED: games not installed).

Lua rules kept (Kronos / T7): no new globals (rawset only, checked from the Lua 5.1 bytecode: no SETGLOBAL), every
function under ~2400 constants, no closures created inside loops.

CLI: py -3.12 tools\menu_maker_core.py check | build [--target BO7|BO3|WaW|BO1|all] | install | reset | rows
"""
import argparse
import copy
import datetime
import json
import os
import re
import shutil
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

LOCK_OWNER = "claude-menu-maker"
LAYOUT_JSON = os.path.join(REPO, "data", "menu_layout.json")
AUDIT_MD = r"D:\zm_bo7_staging\menu_cleanup\AUDIT.md"
STAGING = os.environ.get("BW_MENU_MAKER_OUT") or r"D:\zm_bo7_staging\menu_maker"
TARGETS = ("BO7", "BO3", "WaW", "BO1", "BO2", "MW2", "MW3", "CoD4", "CoD2")   # 12-01 claude-cod-coverage: + data\game_targets.json
LAYOUT_LUA = "blackwing_menu_layout_post.lua"
MENU_LUA = "blackwing_menu_post.lua"
PATCH_MARK = "-- 12-01 MENU MAKER LAYOUT"
MAX_CONSTANTS = 2400


def kronos_menu_dir():
    try:
        import bw_paths
        return os.path.join(bw_paths.kronos_mods(), "blackwing_menu", "lua")
    except Exception:  # noqa: BLE001
        return r"C:\BO7 Kronos\cod25\kronos\mods\blackwing_menu\lua"


def menu_lua_path():
    return os.environ.get("BW_MENU_LUA") or os.path.join(kronos_menu_dir(), MENU_LUA)


# ------------------------------------------------------------------------------------------------ theme ----------
# 12-01 BO7 LOOK (claude-menu-redesign): two presets. "BO7" = the F7 menu styled like BO7's own menus (purple selection,
# near-black glass, tab underline); "Classic Blackwing" = the old orange / blue look (filled tabs). The style word goes
# to the menu as BLACKWING_MENU_LAYOUT.style ("bo7" | "classic"); every colour can still be changed one by one.
THEME_PRESETS = {
    "BO1 Classic": {"style": "classic", "colors": {"accent": "#d7bd65", "tabIdle": "#181818", "tabText": "#111111", "tabTextIdle": "#b9b9b9", "toastOk": "#387d45", "toastBad": "#9c3028", "valOn": "#9ee27d", "valOff": "#e18376", "valOther": "#e4d28c", "bg": "#080909", "panel": "#171819", "rowIdle": "#202122", "line": "#414243", "text": "#eeeeea", "textDim": "#a7a7a0", "title": "#e5d28a"}},
    "BO2 World": {"style": "classic", "colors": {"accent": "#d8a64a", "tabIdle": "#15202a", "tabText": "#08121b", "tabTextIdle": "#a7b7c4", "toastOk": "#397a51", "toastBad": "#a54132", "valOn": "#a9df9a", "valOff": "#e58778", "valOther": "#dfc27a", "bg": "#071019", "panel": "#111d27", "rowIdle": "#172631", "line": "#304452", "text": "#e6edf1", "textDim": "#92a5b2", "title": "#e8ca83"}},
    "BO7 Native": {"style": "bo7", "colors": {"accent": "#7b5cff", "tabIdle": "#0e1118", "tabText": "#ffffff", "tabTextIdle": "#8b93a7", "toastOk": "#23854a", "toastBad": "#b3322a", "valOn": "#6ee7a0", "valOff": "#ff8a80", "valOther": "#e6e0ff", "bg": "#0a0c11", "panel": "#141821", "rowIdle": "#1b202b", "line": "#2c3240", "text": "#f2f4f8", "textDim": "#9aa3b5", "title": "#ffffff"}},
    "Blackwing Galaxy": {"style": "classic", "colors": {"accent": "#55d7ff", "tabIdle": "#101027", "tabText": "#080817", "tabTextIdle": "#a4a6d0", "toastOk": "#318a72", "toastBad": "#ad435f", "valOn": "#82edcf", "valOff": "#ff849c", "valOther": "#d5a8ff", "bg": "#080817", "panel": "#14142b", "rowIdle": "#1d1d3a", "line": "#3c3c68", "text": "#f0efff", "textDim": "#aaa8d0", "title": "#c6f4ff"}},
    "BO1 Classic": {"style": "classic", "colors": {
        "accent": "#d7bd65", "tabIdle": "#181818", "tabText": "#111111", "tabTextIdle": "#b9b9b9",
        "toastOk": "#387d45", "toastBad": "#9c3028", "valOn": "#9ee27d", "valOff": "#e18376", "valOther": "#e4d28c",
        "bg": "#080909", "panel": "#171819", "rowIdle": "#202122", "line": "#414243", "text": "#eeeeea",
        "textDim": "#a7a7a0", "title": "#e5d28a"}},
    "BO2 World": {"style": "classic", "colors": {
        "accent": "#d8a64a", "tabIdle": "#15202a", "tabText": "#08121b", "tabTextIdle": "#a7b7c4",
        "toastOk": "#397a51", "toastBad": "#a54132", "valOn": "#a9df9a", "valOff": "#e58778", "valOther": "#dfc27a",
        "bg": "#071019", "panel": "#111d27", "rowIdle": "#172631", "line": "#304452", "text": "#e6edf1",
        "textDim": "#92a5b2", "title": "#e8ca83"}},
    "BO7 Native": {"style": "bo7", "colors": {
        "accent": "#7b5cff", "tabIdle": "#0e1118", "tabText": "#ffffff", "tabTextIdle": "#8b93a7",
        "toastOk": "#23854a", "toastBad": "#b3322a", "valOn": "#6ee7a0", "valOff": "#ff8a80", "valOther": "#e6e0ff",
        "bg": "#0a0c11", "panel": "#141821", "rowIdle": "#1b202b", "line": "#2c3240", "text": "#f2f4f8",
        "textDim": "#9aa3b5", "title": "#ffffff"}},
    "Blackwing Galaxy": {"style": "classic", "colors": {
        "accent": "#55d7ff", "tabIdle": "#101027", "tabText": "#080817", "tabTextIdle": "#a4a6d0",
        "toastOk": "#318a72", "toastBad": "#ad435f", "valOn": "#82edcf", "valOff": "#ff849c", "valOther": "#d5a8ff",
        "bg": "#080817", "panel": "#14142b", "rowIdle": "#1d1d3a", "line": "#3c3c68", "text": "#f0efff",
        "textDim": "#aaa8d0", "title": "#c6f4ff"}},
    "BO7": {"style": "bo7", "colors": {
        "accent": "#7b5cff", "tabIdle": "#0e1118", "tabText": "#ffffff", "tabTextIdle": "#8b93a7",
        "toastOk": "#23854a", "toastBad": "#b3322a", "valOn": "#6ee7a0", "valOff": "#ff8a80", "valOther": "#e6e0ff",
        "bg": "#0a0c11", "panel": "#141821", "rowIdle": "#1b202b", "line": "#2c3240", "text": "#f2f4f8",
        "textDim": "#9aa3b5", "title": "#ffffff"}},
    "Classic Blackwing": {"style": "classic", "colors": {
        "accent": "#e8611a", "tabIdle": "#162238", "tabText": "#080c14", "tabTextIdle": "#c8d4e6",
        "toastOk": "#1f7a3a", "toastBad": "#9c2a1c", "valOn": "#55ff88", "valOff": "#ff7b7b", "valOther": "#ffd24d",
        "bg": "#050912", "panel": "#0d1729", "rowIdle": "#101c30", "line": "#2a405e", "text": "#d8e0ec",
        "textDim": "#8ea4c4", "title": "#ffd24d"}},
}
THEME_PRESET_DEFAULT = "BO7"
STYLES = ("bo7", "classic")
THEME_DEFAULT = dict(THEME_PRESETS[THEME_PRESET_DEFAULT]["colors"])
THEME_NAMES = {
    "accent": "Selection / tab underline", "tabIdle": "Tab bar + footer", "tabText": "Active tab text",
    "tabTextIdle": "Tab text (not active)", "toastOk": "Feedback bar: done", "toastBad": "Feedback bar: not possible",
    "valOn": "Value ON / FREE", "valOff": "Value OFF", "valOther": "Other values",
    "bg": "Menu background", "panel": "Detail panel", "rowIdle": "Row (not selected)", "line": "Lines / value pills",
    "text": "Text", "textDim": "Text (dim)", "title": "Titles",
}


def apply_theme_preset(layout, name):
    """-> layout with the preset's colours + style (name: a THEME_PRESETS key, case-insensitive)"""
    key = next((k for k in THEME_PRESETS if k.lower() == str(name).strip().lower()), None)
    if key is None:
        raise ValueError("unknown theme preset %r (have: %s)" % (name, ", ".join(THEME_PRESETS)))
    layout["theme"] = dict(THEME_PRESETS[key]["colors"])
    layout["style"] = THEME_PRESETS[key]["style"]
    layout["theme_preset"] = key
    return layout


def hex_ok(s):
    return isinstance(s, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", s) is not None


# ------------------------------------------------------------------------------------------------ BO7 source ----
def read_menu_source(path=None):
    with open(path or menu_lua_path(), encoding="utf-8") as fh:
        return fh.read()


_TAB_RX = re.compile(r'\{\s*id\s*=\s*"(\w+)",\s*title\s*=\s*"([^"]*)"([^\n]*?)rows\s*=\s*\{')
_ROW_RX = re.compile(r'^\s*\{\s*"([A-Z]+)",\s*"((?:[^"\\]|\\.)*)",\s*"((?:[^"\\]|\\.)*)",\s*"((?:[^"\\]|\\.)*)",'
                     r'\s*"(\w+)"\s*(,\s*needs\s*=\s*P\s*)?\},', re.M)
_HID_RX = re.compile(r'\["([A-Z]+/[^"]+)"\]\s*=\s*"((?:[^"\\]|\\.)*)"')


def parse_view(src):
    """the F7 VIEW of blackwing_menu_post.lua (buildView + VIEW_HIDDEN) -> (tabs, hidden{key: reason})"""
    a = src.find("local function buildView()")
    b = src.find("local VIEW = buildView()", a)
    if a < 0 or b < 0:
        raise ValueError("buildView() not found in %s" % MENU_LUA)
    body = src[a:b]
    heads = list(_TAB_RX.finditer(body))
    if not heads:
        raise ValueError("no tabs found in buildView()")
    tabs = []
    for i, m in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(body)
        flags = m.group(3)
        t = {"id": m.group(1), "title": m.group(2),
             "special": "hero" if "hero = true" in flags else ("perks" if "perks = true" in flags
                                                                  else ("relics" if "relics = true" in flags else "")),
             "rows": []}
        for r in _ROW_RX.finditer(body, m.end(), end):
            t["rows"].append({"tab": r.group(1), "old": r.group(2), "label": r.group(3), "desc": r.group(4),
                              "kind": r.group(5), "needs": "phantom" if r.group(6) else ""})
        tabs.append(t)
    h0 = src.find("local VIEW_HIDDEN = {", b)
    h1 = src.find("\n  }", h0)
    hidden = dict(_HID_RX.findall(src[h0:h1])) if h0 > 0 else {}
    return tabs, hidden


# ------------------------------------------------------------------------------------------------ audit ---------
STATUS_CODES = ("works", "broken", "needs_mod", "unknown", "info", "custom")
STATUS_WORDS = {"works": "WORKS", "broken": "BROKEN", "needs_mod": "NEEDS MOD", "unknown": "UNKNOWN",
                "info": "INFO", "custom": "CUSTOM"}
# rows whose audit line is prose (not a table row) or worded differently
MANUAL_STATUS = {
    "WEAPONS/Wonder Weapon": "BROKEN (give -> zm_dm_give_named_fn, Phantom)",
    "WEAPONS/Assault / Marksman": "BROKEN (give -> zm_dm_give_named_fn, Phantom)",
    "WEAPONS/SMG / Shotgun / Heavy": "BROKEN (give -> zm_dm_give_named_fn, Phantom)",
    "WEAPONS/Give Ray Gun": "BROKEN (zm_dm, Phantom)",
    "WEAPONS/Pack-a-Punch Held Gun": "BROKEN (devdo pap, Phantom)",
    "WEAPONS/Weapon Rarity Upgrade": "BROKEN (devdo rarity, Phantom)",
    "WEAPONS/Max Loadout": "BROKEN (devdo + armor, Phantom)",
    "WEAPONS/Rapid Fire": "BROKEN (zm_dmx_rapid, Phantom)",
    "WEAPONS/Refill All Ammo": "WORKS (core bw_refill_ammo)",
    "PLAY/Skip +1 Round": "BROKEN (bw_cmd nextround / skip5 -> zm_dm, Phantom)",
    "PLAY/Starting Points": "WORKS (bw_start_points)",
    "MODES/Start S.A.M.": "WORKS (core bw_run_sam_trial)",
    "MODES/Start Horde Rush": "WORKS (core bw_run_horde_rush)",
    "MODES/Spawn Boss": "BROKEN (spawnmenu store, Phantom zm_zspawn)",
    "SANDBOX/Golden Armor": "BROKEN (zm_dmx, Phantom)",
    "SANDBOX/Chain-Reaction": "BROKEN (Phantom)",
    "BOTS/Heal & Refill": "WORKS (core fullheal)",
    "RELICS/Career: Best / Total Rounds": "info (bw_best_round, bw_total_rounds)",
    "RELICS/Career: Milestones Done": "info (bw_ch_done)",
    "RELICS/Career: Total Kills": "info (bw_total_kills)",
    "RELICS/Relic: Glass Cannon": "WORKS (bw_relic_lowhp)",
    "RELICS/Relic: Heavy Boots": "WORKS (bw_relic_slow)",
    "RELICS/Relic: Start Broke": "WORKS (bw_relic_broke)",
    "RELICS/Career: Owned Perks": "info, duplicate of the PERKS tab counter",
    "RELICS/Total Effective XP": "info (XP Boost plus the hard rules)",
    "PLAY/Keep Perks on Down": "WORKS (bw_perk_keep)",
}


# 12-01 claude-menu-features re-implemented these 19 rows in BO7 GSC (zm_blackwing_menu.gsc, bw_mf_ok / bw_mf_err
# answers); they are no longer `needs = P` in blackwing_menu_post.lua. BO7 only: the BO3 / WaW / BO1 / BO2 exports
# still leave them out (their GSC has no handler for these commands).
BO7_ONLY_ROWS = (
    "MODES/One in the Chamber", "MODES/Sharpshooter", "PLAY/Jump to Round", "PLAY/Skip +1 Round", "BOTS/Arm All Bots",
    "WEAPONS/Wonder Weapon", "WEAPONS/Assault / Marksman", "WEAPONS/SMG / Shotgun / Heavy", "WEAPONS/Give Ray Gun",
    "WEAPONS/Pack-a-Punch Held Gun", "WEAPONS/Weapon Rarity Upgrade", "WEAPONS/Max Loadout", "SANDBOX/Golden Armor",
    "SANDBOX/Weapon Damage Multiplier", "SANDBOX/Chain-Reaction", "SANDBOX/Kill Pinata", "SANDBOX/Kill All / Freeze All",
    "MODES/Spawn Boss", "MODES/Clear Spawned Bosses")
for _k in BO7_ONLY_ROWS:
    MANUAL_STATUS[_k] = "WORKS (12-01 BO7 GSC zm_blackwing_menu, answers OK / ERR; not game-tested yet)"


def _norm_label(s):
    return re.sub(r"[^a-z0-9+]+", " ", str(s).lower()).strip()


def parse_audit(path=None):
    """AUDIT.md table rows -> {normalized old label: status text}"""
    p = path or AUDIT_MD
    out = {}
    try:
        with open(p, encoding="utf-8") as fh:
            text = fh.read()
    except OSError:
        return out
    for line in text.splitlines():
        if not line.startswith("|") or line.startswith("|---") or line.startswith("| Row"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 2:
            continue
        status = next((c for c in cells[1:] if re.match(r"\**(WORKS|BROKEN|UNKNOWN|info|BO3)", c)), None)
        if status:
            out[_norm_label(cells[0].split("(")[0])] = status.strip("*")
    return out


def classify(text, needs=""):
    t = (text or "").strip()
    if needs == "phantom" and not t.upper().startswith("WORKS"):
        return "needs_mod", t or "BROKEN (needs the Phantom Menu mod, which is off / not shipped)"
    up = t.upper()
    if up.startswith("WORKS") and ("info" in t.lower().split("(")[0] or "info," in t.lower()):
        return "info", t
    if up.startswith("WORKS"):
        return "works", t
    if up.startswith("BROKEN"):
        return ("needs_mod" if ("PHANTOM" in up or "MOD" in up) else "broken"), t
    if up.startswith("UNKNOWN"):
        return "unknown", t
    if up.startswith("INFO"):
        return "info", t
    if up.startswith("BO3"):
        return "broken", t
    return "unknown", t or "not in the audit"


def row_status(row, audit):
    """-> (code, text) for one layout row"""
    if row.get("custom"):
        ex = row.get("export") or {}
        if ex.get("cmd"):
            return "custom", "custom command '%s': BO7 sends bw_cmd %s|n (needs a GSC handler for it)" % (ex["cmd"], ex["cmd"])
        if ex.get("dvar"):
            return "custom", "custom dvar row: cycles %s (works if a script reads that dvar)" % ex["dvar"]
        return "broken", "custom row without an action"
    key = row.get("key", "")
    if key in MANUAL_STATUS:
        return classify(MANUAL_STATUS[key], row.get("needs", ""))
    old = key.split("/", 1)[-1]
    n = _norm_label(old)
    hit = audit.get(n)
    if hit is None:
        for k, v in audit.items():
            if k and (k.startswith(n) or n.startswith(k)):
                hit = v
                break
    return classify(hit or "", row.get("needs", ""))


# ------------------------------------------------------------------------------------------------ export hints --
# what each built-in row does, for the BO3 / WaW / BO1 menus (dvar = cycle values; cmd = command; info = show a dvar)
ON_OFF = {"values": ["0", "1"], "labels": ["OFF", "ON"]}
EXPORT_HINTS = {
    "PLAY/Our Maps": {"cmd": "load_map"},
    "PLAY/Mode Preset": {"cmd": "preset"},
    "MODES/Gun Gauntlet": {"dvar": "bw_gungame", "values": ["0", "1", "2"], "labels": ["OFF", "Standard (10 kills)", "Reverse (5 kills)"]},
    "MODES/Knife Only": dict(dvar="bw_knife_only", **ON_OFF),
    "PLAY/Starting Points": {"dvar": "bw_start_points", "values": ["0", "2500", "10000", "50000"],
                             "labels": ["Stock", "+2,500", "+10,000", "+50,000"]},
    "PLAY/Max Zombies": {"dvar": "bw_max_zombies", "values": ["24", "32", "48", "64"], "labels": ["24", "32", "48", "64"]},
    "PLAY/Lobby Max Players": {"dvar": "bw_max_players", "values": ["4", "8", "12", "18"], "labels": ["4", "8", "12", "18"]},
    "PLAY/Keep Perks on Down": dict(dvar="bw_perk_keep", **ON_OFF),
    "PLAY/Round Ammo Refill": dict(dvar="bw_round_ammo", **ON_OFF),
    "PLAY/Fast Health Regen": dict(dvar="bw_fast_regen", **ON_OFF),
    "MODES/One in the Chamber": {"cmd": "one_in_chamber"},
    "MODES/Sharpshooter": {"cmd": "sharpshooter"},
    "PLAY/Jump to Round": {"cmd": "round_jump"},
    "PLAY/Skip +1 Round": {"cmd": "next_round"},
    "BOTS/Spawn +1 Computer": {"cmd": "add_bot"},
    "BOTS/Zombie Teammates": dict(dvar="bw_zomb_team", **ON_OFF),
    "BOTS/Smart Computers": dict(dvar="bw_bb_smart", **ON_OFF),
    "BOTS/Regroup Computers": {"cmd": "regroup"},
    "BOTS/Heal & Refill": {"cmd": "heal_all"},
    "BOTS/Dismiss All Computers": {"cmd": "dismiss_bots"},
    "BOTS/Kick All Computers": {"cmd": "kick_bots"},
    "BOTS/Arm All Bots": {"cmd": "arm_bots"},
    "SANDBOX/God Mode": dict(dvar="bw_godmode", **ON_OFF),
    "SANDBOX/Invisible to Zombies": dict(dvar="bw_ignoreme", **ON_OFF),
    "SANDBOX/Infinite Ammo": dict(dvar="bw_inf_ammo", **ON_OFF),
    "SANDBOX/+50K / +250K": {"cmd": "add_points"},
    "WEAPONS/Refill All Ammo": {"cmd": "refill_ammo"},
    "SANDBOX/Drop Power-Up": {"cmd": "drop_powerup"},
    "SANDBOX/Movement Speed": {"dvar": "bw_speed", "values": ["1.0", "1.15", "1.25", "1.5", "2.0"],
                               "labels": ["1.0x", "1.15x", "1.25x", "1.5x", "2.0x"]},
    "RELICS/Base Rank XP Multiplier": {"dvar": "bw_xp_mult", "values": ["1", "2", "3", "4", "5"], "labels": ["1x", "2x", "3x", "4x", "5x"]},
    "RELICS/Relic: Start Broke": dict(dvar="bw_relic_broke", **ON_OFF),
    "RELICS/Relic: Glass Cannon": dict(dvar="bw_relic_lowhp", **ON_OFF),
    "RELICS/Relic: Heavy Boots": dict(dvar="bw_relic_slow", **ON_OFF),
    "RELICS/Total Effective XP": {"info": "bw_xp_mult"},
    "PLAY/Camera View": {"dvar": "cg_thirdPerson", "values": ["0", "1"], "labels": ["FIRST PERSON", "THIRD PERSON"]},
    "PLAY/Perk Icon Size": {"dvar": "bw_perk_scale", "values": ["0.75", "1", "1.25"], "labels": ["Small", "Normal", "Big"]},
    "PLAY/Wonder Weapon Melee Slot": dict(dvar="bw_melee_wonder", **ON_OFF),
    "RELICS/Career: Total Kills": {"info": "bw_total_kills"},
    "RELICS/Career: Best / Total Rounds": {"info": "bw_best_round"},
    "RELICS/Career: Milestones Done": {"info": "bw_ch_done"},
    "PLAY/Blackwing Mod": dict(dvar="bw_enabled", **ON_OFF),
    "PLAY/HUD Style": {"dvar": "bw_hud_style", "values": ["0", "1", "2"], "labels": ["Blackwing", "Classic", "Minimal"]},
    "RELICS/Relic: Knife Only": dict(dvar="bw_knife_only", **ON_OFF),
    "RELICS/Career: Active Hero": {"info": "bw_hero"},
    "RELICS/Career: Owned Perks": {"info": "bw_perks_count"},
    "RELICS/Close Blackwing Menu": {"cmd": "close"},
}


def _slug(s):
    return re.sub(r"_+", "_", re.sub(r"[^a-z0-9]+", "_", str(s).lower())).strip("_") or "row"


def export_for(key, kind):
    h = EXPORT_HINTS.get(key)
    if h:
        return copy.deepcopy(h)
    return {"cmd": _slug(key.split("/", 1)[-1])} if kind != "info" else {"info": ""}


# ------------------------------------------------------------------------------------------------ layout --------
def stamp():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def default_layout(src=None):
    """the layout that reproduces today's F7 menu exactly (built from blackwing_menu_post.lua)"""
    tabs, hidden = parse_view(src if src is not None else read_menu_source())
    out = {"version": 1, "name": "Blackwing F7 menu", "stamp": stamp(),
           "selector": {"style": "BO2 World", "locations": []}, "theme": dict(THEME_DEFAULT),
           "style": THEME_PRESETS[THEME_PRESET_DEFAULT]["style"], "theme_preset": THEME_PRESET_DEFAULT, "tabs": []}
    for t in tabs:
        lt = {"id": t["id"], "title": t["title"], "hidden": False, "special": t["special"], "rows": []}
        for r in t["rows"]:
            key = "%s/%s" % (r["tab"], r["old"])
            lt["rows"].append({"key": key, "label": r["label"], "desc": r["desc"], "kind": r["kind"],
                               "hidden": key in hidden, "needs": r["needs"], "custom": False,
                               "export": export_for(key, r["kind"])})
        out["tabs"].append(lt)
    return out


def normalize(layout):
    L = copy.deepcopy(layout or {})
    L.setdefault("version", 1)
    L.setdefault("name", "Blackwing F7 menu")
    selector = L.get("selector") if isinstance(L.get("selector"), dict) else {}
    selector.setdefault("style", "BO2 World")
    rows = selector.get("locations")
    clean_rows = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        key = str(row.get("key", "")).strip()
        if not key or len(key) > 96:
            continue
        try:
            lat = max(-90.0, min(90.0, float(row.get("latitude", 0) or 0)))
            lon = ((float(row.get("longitude", 0) or 0) + 180.0) % 360.0) - 180.0
        except (TypeError, ValueError):
            lat, lon = 0.0, 0.0
        clean_rows.append({"key": key, "title": str(row.get("title", key))[:96],
                           "description": str(row.get("description", ""))[:500],
                           "art": str(row.get("art", ""))[:260], "latitude": lat, "longitude": lon})
    selector["locations"] = clean_rows
    if selector["style"] not in ("BO1 Classic", "BO2 World", "BO7 Native", "Blackwing Galaxy"):
        selector["style"] = "BO2 World"
    L["selector"] = selector
    preset = L.get("theme_preset") if L.get("theme_preset") in THEME_PRESETS else None
    if "theme_preset" not in L:
        # a layout from before the presets: untouched old colours = it never chose them -> the new BO7 default
        old = THEME_PRESETS["Classic Blackwing"]["colors"]
        lt = {k: str(v).lower() for k, v in (L.get("theme") or {}).items()}
        if not lt or all(lt.get(k) == old[k] for k in lt):
            L["theme"], preset = {}, THEME_PRESET_DEFAULT
    L["theme_preset"] = preset or "custom"
    if L.get("style") not in STYLES:
        L["style"] = THEME_PRESETS[preset]["style"] if preset else "bo7"
    th = dict(THEME_PRESETS[preset]["colors"] if preset else THEME_DEFAULT)
    for k, v in (L.get("theme") or {}).items():
        if k in th and hex_ok(v):
            th[k] = v.lower()
    L["theme"] = th
    tabs = []
    for t in L.get("tabs") or []:
        if not isinstance(t, dict) or not t.get("id"):
            continue
        nt = {"id": _slug(t["id"]), "title": str(t.get("title") or t["id"]), "hidden": bool(t.get("hidden")),
              "special": t.get("special") or "", "rows": []}
        for r in t.get("rows") or []:
            if not isinstance(r, dict) or not r.get("key"):
                continue
            nt["rows"].append({"key": str(r["key"]), "label": str(r.get("label") or r["key"]), "desc": str(r.get("desc") or ""),
                               "kind": str(r.get("kind") or "button"), "hidden": bool(r.get("hidden")),
                               "needs": str(r.get("needs") or ""), "custom": bool(r.get("custom")),
                               "export": dict(r.get("export") or {})})
        tabs.append(nt)
    L["tabs"] = tabs
    try:                       # 12-01 claude-menu-sync: RELICS tab, max equipped relics (menu default 5)
        rm = int(L.get("relicMax") or 5)
    except (TypeError, ValueError):
        rm = 5
    L["relicMax"] = max(1, min(rm, 39))
    return L


def load_layout(path=None, src=None):
    p = path or LAYOUT_JSON
    if os.path.isfile(p):
        with open(p, encoding="utf-8") as fh:
            return normalize(json.load(fh))
    return default_layout(src)


def save_layout(layout, path=None):
    p = path or LAYOUT_JSON
    L = normalize(layout)
    L["stamp"] = stamp()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + ".tmp", "w", encoding="utf-8", newline="\n") as fh:
        json.dump(L, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    os.replace(p + ".tmp", p)
    return p


def visible_tabs(layout):
    return [t for t in layout["tabs"] if not t.get("hidden")]


def check_layout(layout, src=None, audit=None):
    """-> (errors, warnings, notes)"""
    L = normalize(layout)
    errs, warns, notes = [], [], []
    try:
        base, _hid = parse_view(src if src is not None else read_menu_source())
        known = {"%s/%s" % (r["tab"], r["old"]) for t in base for r in t["rows"]}
        base_ids = {t["id"]: t for t in base}
    except (OSError, ValueError) as e:
        known, base_ids = set(), {}
        warns.append("could not read the BO7 menu file: %s" % e)
    vis = visible_tabs(L)
    if not vis:
        errs.append("every tab is hidden: at least one tab must stay visible")
    if len(vis) > 7:
        errs.append("%d visible tabs: the F7 tab strip has room for 7" % len(vis))
    ids = [t["id"] for t in L["tabs"]]
    for d in sorted(set(i for i in ids if ids.count(i) > 1)):
        errs.append("tab id '%s' is used twice" % d)
    seen, phantom = {}, 0
    audit = parse_audit() if audit is None else audit
    for t in L["tabs"]:
        if len(t["title"]) > 16:
            warns.append("tab '%s': title longer than 16 letters may not fit the tab" % t["title"])
        if t["special"] and t["hidden"]:
            warns.append("tab '%s' (%s) is hidden: the main-menu tiles that open it will open the menu on tab 1"
                         % (t["title"], t["special"]))
        if base_ids and t["id"] not in base_ids and not t["special"] and not any(r["custom"] for r in t["rows"]):
            warns.append("new tab '%s' has no custom rows (built-in rows moved here work too)" % t["title"])
        shown = 0
        for r in t["rows"]:
            if r["key"] in seen:
                errs.append("row '%s' is in two tabs (%s and %s)" % (r["key"], seen[r["key"]], t["id"]))
            seen[r["key"]] = t["id"]
            if not r["custom"] and known and r["key"] not in known:
                errs.append("row '%s' is not in the BO7 menu any more (remove it or make it custom)" % r["key"])
            if r["custom"]:
                ex = r["export"]
                if not (ex.get("dvar") or ex.get("cmd") or ex.get("info")):
                    errs.append("custom row '%s' needs a dvar or a command" % r["label"])
                if ex.get("dvar") and not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,62}", ex["dvar"]):
                    errs.append("custom row '%s': dvar name '%s' is not valid" % (r["label"], ex["dvar"]))
                if ex.get("cmd") and not re.fullmatch(r"[a-z0-9_]{1,40}", ex["cmd"]):
                    errs.append("custom row '%s': command '%s' must be a-z 0-9 _" % (r["label"], ex["cmd"]))
                vals, labs = ex.get("values") or [], ex.get("labels") or []
                if ex.get("dvar") and len(vals) < 2:
                    errs.append("custom row '%s': give at least 2 values" % r["label"])
                if labs and len(labs) != len(vals):
                    errs.append("custom row '%s': %d labels for %d values" % (r["label"], len(labs), len(vals)))
            if len(r["label"]) > 34:
                warns.append("row '%s': label over 34 letters may be cut" % r["label"])
            if len(r["desc"]) > 90:
                warns.append("row '%s': description over 90 letters may wrap off the panel" % r["label"])
            for ch in "\r\n":
                if ch in r["label"] or ch in r["desc"]:
                    errs.append("row '%s': no line breaks in labels / descriptions" % r["label"])
            if not r["hidden"] and not t["hidden"]:
                shown += 1
                code, _txt = row_status(r, audit)
                if code in ("broken", "needs_mod"):
                    if r.get("needs") == "phantom":
                        phantom += 1
                    else:
                        warns.append("'%s' is visible but the audit says %s" % (r["label"], STATUS_WORDS[code]))
        exp_rows = sum(1 for r in t["rows"] if not r["hidden"] and r.get("needs") != "phantom")
        if exp_rows > 16 and not t["special"]:
            notes.append("tab '%s' has %d rows: WaW / BO1 menus show the first 16" % (t["title"], exp_rows))
    if phantom:
        notes.append("%d rows need the Phantom Menu mod: F7 shows them only when it is loaded; BO3 / WaW / BO1 leave them out"
                     % phantom)
    return errs, warns, notes


# ------------------------------------------------------------------------------------------------ Lua helpers ---
def lua_str(s):
    s = str(s).replace("\\", "\\\\").replace('"', '\\"').replace("\r", " ").replace("\n", " ")
    return '"%s"' % s


def lua_hex(h):
    return "0x" + h.lstrip("#").lower()


def gen_bo7_layout_lua(layout):
    """blackwing_menu_layout_post.lua: data only. Publishes BLACKWING_MENU_LAYOUT with rawset (no new global), then
    asks a menu that is already loaded to apply it. One function per tab keeps the constants low."""
    L = normalize(layout)
    out = ["-- Blackwing F7 menu layout, made by the Blackwing Menu Maker (tools\\menu_maker.pyw) %s." % L.get("stamp") or "",
           "-- Generated file: edit the layout in the Menu Maker, not here. blackwing_menu_post.lua applies it to its VIEW",
           "-- (tab order / names, row order / labels / descriptions / hidden, custom rows, colours). Delete this file to get",
           "-- the built-in menu back. Kronos rules: no new globals (rawset only), small functions.",
           "do",
           "  local G = _G"]
    tab_fns = []
    for i, t in enumerate(L["tabs"], 1):
        fn = "tab%d" % i
        tab_fns.append(fn)
        out.append("  local function %s()" % fn)
        out.append("    return { id = %s, title = %s, hidden = %s, rows = {" % (lua_str(t["id"]), lua_str(t["title"]),
                                                                              "true" if t["hidden"] else "false"))
        for r in t["rows"]:
            parts = ["key = %s" % lua_str(r["key"]), "label = %s" % lua_str(r["label"]), "desc = %s" % lua_str(r["desc"]),
                     "hidden = %s" % ("true" if r["hidden"] else "false")]
            if r["custom"]:
                ex = r["export"]
                parts.append("kind = %s" % lua_str(r["kind"]))
                if ex.get("cmd"):
                    parts.append("cmd = %s" % lua_str(ex["cmd"]))
                elif ex.get("dvar") or ex.get("info"):
                    parts.append("dvar = %s" % lua_str(ex.get("dvar") or ex.get("info")))
                    vals = [str(v) for v in (ex.get("values") or [])]
                    if vals:
                        parts.append("values = { %s }" % ", ".join(lua_str(v) for v in vals))
                        labs = [str(v) for v in (ex.get("labels") or vals)]
                        parts.append("labels = { %s }" % ", ".join(lua_str(v) for v in labs))
            out.append("      { %s }," % ", ".join(parts))
        out.append("    } }")
        out.append("  end")
    out.append("  local function theme()")
    out.append("    return { %s }" % ", ".join("%s = %s" % (k, lua_hex(v)) for k, v in sorted(L["theme"].items())))
    out.append("  end")
    out.append("  local L = { stamp = %s, style = %s, theme = theme(), relicMax = %d, tabs = { %s } }" % (
        lua_str(L.get("stamp") or stamp()), lua_str(L.get("style") or "bo7"), int(L.get("relicMax") or 5),
        ", ".join("%s()" % f for f in tab_fns)))
    out.append('  rawset(G, "BLACKWING_MENU_LAYOUT", L)')
    out.append("  -- the menu file may already be loaded (file order): ask it to apply the layout now")
    out.append('  local M = rawget(G, "BLACKWING_MENU")')
    out.append('  if type(M) == "table" and type(M.applyLayout) == "function" then pcall(M.applyLayout) end')
    out.append("end")
    return "\n".join(out) + "\n"


# The block added to blackwing_menu_post.lua right after `M.VIEW, M.VIEW_HIDDEN = VIEW, VIEW_HIDDEN`.
# It only rewrites the CONTENTS of the existing VIEW table (every function keeps its reference). Kept as a Python
# constant so tests can run exactly this code in lupa against a mock VIEW.
LAYOUT_BLOCK = r'''
  -- 12-01 MENU MAKER LAYOUT (tools\menu_maker.pyw): blackwing_menu_layout_post.lua publishes BLACKWING_MENU_LAYOUT =
  -- { stamp, theme = { accent = 0x.., ... }, tabs = { { id, title, hidden, rows = { { key = "TAB/old label", label,
  -- desc, hidden } or a custom row { key, label, desc, kind, dvar / cmd, values, labels } } } } }. Applied IN PLACE on
  -- VIEW (every function keeps its reference); no layout (or a broken one) = the built-in VIEW above. Rows the layout
  -- does not list stay in their own tab, hidden (bw_menu_show_all 1 shows them). Either file may load first.
  -- 12-01 BO7 LOOK: BO7 colours by default (purple selection on near-black glass); the Menu Maker's "Classic Blackwing"
  -- preset (style = "classic") brings back the orange filled tabs and blue panels.
  local function themeDefaults()
    return { accent = 0x7b5cff, tabIdle = 0x0e1118, tabText = 0xffffff, tabTextIdle = 0x8b93a7,
      toastOk = 0x23854a, toastBad = 0xb3322a, valOn = 0x6ee7a0, valOff = 0xff8a80, valOther = 0xe6e0ff,
      bg = 0x0a0c11, panel = 0x141821, rowIdle = 0x1b202b, line = 0x2c3240, text = 0xf2f4f8, textDim = 0x9aa3b5,
      title = 0xffffff }
  end
  M.theme = themeDefaults()
  M.themeStyle = "bo7"
  -- custom rows: one shared val / act (no closures per row); the row comes in as the item (runItem passes it)
  local LAYOUT_SRC = {
    val = function(it)
      local r = type(it) == "table" and it.row or nil
      if type(r) ~= "table" then return "-" end
      if r.mmCmd then return "RUN" end
      local vals, labs = r.mmValues or {}, r.mmLabels or {}
      local cur = getDvar(tostring(r.mmDvar), vals[1] or "-")
      for i, v in ipairs(vals) do
        if v == cur then return labs[i] or v end
      end
      return cur
    end,
    act = function(d, it)
      local r = type(it) == "table" and it.row or nil
      if type(r) ~= "table" then return end
      if r.mmCmd then
        sendCmd(tostring(r.mmCmd))
        setStatus(tostring(r[3]) .. ": sent")
        return
      end
      local vals = r.mmValues
      if not r.mmDvar or type(vals) ~= "table" or #vals == 0 then return end
      local cur = getDvar(tostring(r.mmDvar), vals[1])
      local idx = 0
      for i, v in ipairs(vals) do
        if v == cur then idx = i end
      end
      idx = idx + ((d == -1) and -1 or 1)
      if idx < 1 then idx = #vals elseif idx > #vals then idx = 1 end
      setDvar(tostring(r.mmDvar), vals[idx])
    end,
  }
  local function layoutRow(src, lr)
    if src then
      return { src[1], src[2], tostring(lr.label or src[3]), tostring(lr.desc or src[4]), src[5], needs = src.needs }
    end
    if lr.dvar == nil and lr.cmd == nil then return nil end
    return { "LAYOUT", tostring(lr.key or "?"), tostring(lr.label or "?"), tostring(lr.desc or ""),
      tostring(lr.kind or "cycle"), mmCustom = true, mmDvar = lr.dvar, mmCmd = lr.cmd,
      mmValues = (type(lr.values) == "table") and lr.values or nil, mmLabels = (type(lr.labels) == "table") and lr.labels or nil }
  end
  local function applyLayoutNow()
    local L = rawget(G, "BLACKWING_MENU_LAYOUT")
    local base = buildView()
    local out = base
    M.theme = themeDefaults()
    M.themeStyle = (type(L) == "table" and L.style == "classic") and "classic" or "bo7"
    if type(L) == "table" and type(L.tabs) == "table" then
      local byKey, byId, made, madeById = {}, {}, {}, {}
      for _, vt in ipairs(base) do
        byId[vt.id] = vt
        for _, r in ipairs(vt.rows) do byKey[r[1] .. "/" .. r[2]] = r end
      end
      for _, lt in ipairs(L.tabs) do
        if type(lt) == "table" and type(lt.id) == "string" and madeById[lt.id] == nil then
          local bt = byId[lt.id]
          local nt = { id = lt.id, title = tostring(lt.title or (bt and bt.title) or lt.id), rows = {} }
          if bt then nt.hero = bt.hero; nt.perks = bt.perks; nt.relics = bt.relics end
          if nt.hero or nt.perks or nt.relics then
            nt.rows = bt.rows
          elseif type(lt.rows) == "table" then
            for _, lr in ipairs(lt.rows) do
              if type(lr) == "table" then
                local k = tostring(lr.key or "")
                local src = byKey[k]
                if src then byKey[k] = nil end
                local nr = layoutRow(src, lr)
                if nr then
                  if lr.hidden == true then nr.lhide = true elseif lr.hidden == false then nr.lhide = false end
                  nt.rows[#nt.rows + 1] = nr
                end
              end
            end
          end
          madeById[lt.id] = nt
          if lt.hidden ~= true then made[#made + 1] = nt end
        end
      end
      for _, vt in ipairs(base) do
        local nt = madeById[vt.id]
        if nt and not nt.hero and not nt.perks and not nt.relics then
          for _, r in ipairs(vt.rows) do
            if byKey[r[1] .. "/" .. r[2]] then
              byKey[r[1] .. "/" .. r[2]] = nil
              nt.rows[#nt.rows + 1] = { r[1], r[2], r[3], r[4], r[5], needs = r.needs, lhide = true }
            end
          end
        end
      end
      if #made > 0 and madeById.relics == nil and byId.relics then made[#made + 1] = byId.relics end
      if #made > 0 then out = made end
      if type(L.theme) == "table" then
        for k, v in pairs(L.theme) do
          if M.theme[k] ~= nil and type(v) == "number" then M.theme[k] = v end
        end
      end
    end
    for i = #VIEW, 1, -1 do VIEW[i] = nil end
    for i, vt in ipairs(out) do VIEW[i] = vt end
    if (tonumber(M.tab) or 1) > #VIEW then M.tab = 1; M.sel = 1; M.scroll = 0 end
    M.layoutStamp = (out ~= base) and tostring(L.stamp or "?") or nil
  end
  M.applyLayout = function()
    local ok, err = pcall(applyLayoutNow)
    if not ok then log("menu layout not applied: " .. tostring(err)) end
    M.dirty = true
    return ok
  end
  M.applyLayout()
'''

# (anchor, replacement) pairs; every anchor must be found exactly once in the source
PATCHES = [
    ("  M.VIEW, M.VIEW_HIDDEN = VIEW, VIEW_HIDDEN\n",
     "  M.VIEW, M.VIEW_HIDDEN = VIEW, VIEW_HIDDEN\n" + LAYOUT_BLOCK),
    ('    local why = VIEW_HIDDEN[r[1] .. "/" .. r[2]]\n',
     '    if r.lhide == true then return "hidden in the Menu Maker layout" end\n'
     '    local why = (r.lhide ~= false) and VIEW_HIDDEN[r[1] .. "/" .. r[2]] or nil\n'),
    ("      local src = legacyItem(r[1], r[2])\n",
     "      local src = r.mmCustom and LAYOUT_SRC or legacyItem(r[1], r[2])\n"),
    ("val = src.val, act = src.act, src = src }\n",
     "val = src.val, act = src.act, src = src, row = r }\n"),
    ('      local okv, v = pcall(item.val)\n      setStatus(tostring(item.label) .. ": " .. ((okv and v ~= nil) and tostring(v) or "-"))\n',
     '      local okv, v = pcall(item.val, item)\n      setStatus(tostring(item.label) .. ": " .. ((okv and v ~= nil) and tostring(v) or "-"))\n'),
    ("    local ok, err = pcall(item.act, d)\n", "    local ok, err = pcall(item.act, d, item)\n"),
    ('      local okv, v = pcall(item.val)\n      setStatus(tostring(item.label) .. ": " .. ((okv and v ~= nil) and tostring(v) or "done"))\n',
     '      local okv, v = pcall(item.val, item)\n      setStatus(tostring(item.label) .. ": " .. ((okv and v ~= nil) and tostring(v) or "done"))\n'),
    ("        local okV, v = pcall(item.val)\n", "        local okV, v = pcall(item.val, item)\n"),
    ("      te.bg:SetRGB(act and 0xe8611a or 0x162238)\n", "      te.bg:SetRGB(act and M.theme.accent or M.theme.tabIdle)\n"),
    ("      te.txt:SetRGB(act and 0x080c14 or 0xc8d4e6)\n", "      te.txt:SetRGB(act and M.theme.tabText or M.theme.tabTextIdle)\n"),
    ('      M.toastBg:SetRGB((M.statusTone == "bad") and 0x9c2a1c or 0x1f7a3a)\n',
     '      M.toastBg:SetRGB((M.statusTone == "bad") and M.theme.toastBad or M.theme.toastOk)\n'),
    ('        r.val:SetRGB(active and 0xffffff or (isGreen and 0x55ff88 or (v == "OFF" and 0xff7b7b or 0xffd24d)))\n',
     '        r.val:SetRGB(active and 0xffffff or (isGreen and M.theme.valOn or (v == "OFF" and M.theme.valOff or M.theme.valOther)))\n'),
]


def patch_menu_lua(src):
    """-> patched source (idempotent: an already patched file comes back unchanged). Raises ValueError when the
    file changed so much that an anchor is missing or found twice (then nothing is patched)."""
    if PATCH_MARK in src:
        return src
    out = src
    for old, new in PATCHES:
        n = out.count(old)
        if n != 1:
            raise ValueError("menu patch anchor found %d times (need 1): %r" % (n, old.strip()[:90]))
        out = out.replace(old, new, 1)
    return out


# ------------------------------------------------------------------------------------------------ Lua checks ----
def _lua51_scan(blob):
    """Lua 5.1 string.dump() chunk -> (setglobals [(name, line)], max constants in one function)"""
    if blob[:5] != b"\x1bLuaQ":
        raise ValueError("not a Lua 5.1 chunk")
    endian, sint, ssize, sinstr, snum = blob[6], blob[7], blob[8], blob[9], blob[10]
    e = "<" if endian == 1 else ">"
    ifmt = {4: "i", 8: "q"}[sint]
    sfmt = {4: "I", 8: "Q"}[ssize]
    pos = [12]
    found, maxk = [], [0]

    def rd(fmt, n):
        v = struct.unpack_from(e + fmt, blob, pos[0])[0]
        pos[0] += n
        return v

    def rstr():
        n = rd(sfmt, ssize)
        s = blob[pos[0]:pos[0] + n]
        pos[0] += n
        return s[:-1].decode("utf-8", "replace") if n else None

    def func():
        rstr()
        rd(ifmt, sint)
        rd(ifmt, sint)
        pos[0] += 4
        code = [rd("I", sinstr) for _ in range(rd(ifmt, sint))]
        nk = rd(ifmt, sint)
        maxk[0] = max(maxk[0], nk)
        ks = []
        for _ in range(nk):
            t = blob[pos[0]]
            pos[0] += 1
            if t == 0:
                ks.append(None)
            elif t == 1:
                ks.append(bool(blob[pos[0]]))
                pos[0] += 1
            elif t == 3:
                ks.append(rd("d", snum))
            elif t == 4:
                ks.append(rstr())
            else:
                raise ValueError("bad constant type %d" % t)
        for _ in range(rd(ifmt, sint)):
            func()
        lines = [rd(ifmt, sint) for _ in range(rd(ifmt, sint))]
        for _ in range(rd(ifmt, sint)):
            rstr()
            rd(ifmt, sint)
            rd(ifmt, sint)
        for _ in range(rd(ifmt, sint)):
            rstr()
        for pc, ins in enumerate(code):
            if ins & 0x3F == 7:  # OP_SETGLOBAL
                k = ins >> 14
                if 0 <= k < len(ks) and isinstance(ks[k], str):
                    found.append((ks[k], lines[pc] if pc < len(lines) else 0))

    func()
    return found, maxk[0]


_LUA = [None]


def _lua_dumper():
    if _LUA[0] is None:
        from lupa import lua51
        L = lua51.LuaRuntime(unpack_returned_tuples=True, encoding=None)
        _LUA[0] = L.eval(b"function(s, n) local f, e = loadstring(s, n); if not f then return nil, e end; "
                         b"return string.dump(f), nil end")
    return _LUA[0]


def lua_check(src, name="chunk"):
    """-> {"error": str|None, "globals": [(name, line)], "max_constants": n}  (Lua 5.1 via lupa)"""
    if isinstance(src, str):
        src = src.encode("utf-8")
    if src.startswith(b"\xef\xbb\xbf"):
        src = src[3:]
    blob, err = _lua_dumper()(src, ("@" + name).encode("utf-8"))
    if blob is None:
        return {"error": err.decode("utf-8", "replace") if isinstance(err, bytes) else str(err), "globals": [],
                "max_constants": 0}
    g, k = _lua51_scan(bytes(blob))
    return {"error": None, "globals": g, "max_constants": k}


def closures_in_loops(src):
    """lines where a `function` is written inside a for / while body (the Kronos closure crash pattern) - a simple
    text scan of the GENERATED code only (the generators never do this; the test keeps it that way)."""
    hits, stack, awaiting = [], [], 0
    for no, line in enumerate(src.splitlines(), 1):
        code = re.sub(r'"(\\.|[^"\\])*"', '""', line.split("--")[0])
        for tok in re.findall(r"\b(for|while|function|if|do|end|repeat|until)\b", code):
            if tok in ("for", "while"):
                awaiting += 1
                stack.append("loop")
            elif tok == "do":
                if awaiting:
                    awaiting -= 1
                else:
                    stack.append("do")
            elif tok == "function":
                if "loop" in stack:
                    hits.append(no)
                stack.append("function")
            elif tok in ("if", "repeat"):
                stack.append(tok)
            elif tok in ("end", "until") and stack:
                stack.pop()
    return hits

# ------------------------------------------------------------------------------------------------ BO7 build -----
def _log(log, msg):
    if log:
        log(msg)


def bo7_running():
    try:
        out = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, timeout=20,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    found = set()
    for line in out.splitlines():
        name = line.split(",")[0].strip('"').lower()
        if name.startswith("cod25") or name in ("cod.exe", "cod24.exe", "cod26.exe"):
            found.add(name)
    return sorted(found)


def build_bo7(layout, out_dir=None, src_path=None, log=None):
    """stage blackwing_menu_layout_post.lua + the patched blackwing_menu_post.lua; checks both with lupa.
    -> {"ok", "files", "problems", "notes"}"""
    L = normalize(layout)
    L["stamp"] = L.get("stamp") or stamp()
    res = {"ok": False, "files": [], "problems": [], "notes": []}
    errs, warns, notes = check_layout(L, src=read_menu_source(src_path))
    res["notes"] += ["warning: " + w for w in warns] + notes
    if errs:
        res["problems"] += errs
        return res
    src = read_menu_source(src_path)
    try:
        patched = patch_menu_lua(src)
    except ValueError as e:
        res["problems"].append(str(e))
        return res
    data = gen_bo7_layout_lua(L)
    before = {g[0] for g in lua_check(src, MENU_LUA)["globals"]}
    for name, text in ((LAYOUT_LUA, data), (MENU_LUA, patched)):
        chk = lua_check(text, name)
        if chk["error"]:
            res["problems"].append("%s does not compile: %s" % (name, chk["error"]))
        new_g = [g for g in chk["globals"] if g[0] not in before]
        if new_g:
            res["problems"].append("%s writes globals: %s" % (name, ", ".join("%s (line %d)" % g for g in new_g[:8])))
        if chk["max_constants"] > MAX_CONSTANTS:
            res["problems"].append("%s: a function has %d constants (limit ~%d)" % (name, chk["max_constants"], MAX_CONSTANTS))
        res["notes"].append("%s: lupa OK, no new globals, biggest function %d constants" % (name, chk["max_constants"]))
    cl = closures_in_loops(data)
    if cl:
        res["problems"].append("%s: function written inside a loop at lines %s" % (LAYOUT_LUA, cl[:5]))
    if res["problems"]:
        return res
    od = out_dir or STAGING
    lua_dir = os.path.join(od, "blackwing_menu", "lua")
    os.makedirs(lua_dir, exist_ok=True)
    for name, text in ((LAYOUT_LUA, data), (MENU_LUA, patched)):
        p = os.path.join(lua_dir, name)
        with open(p, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        res["files"].append(p)
    lj = os.path.join(od, "menu_layout.json")
    save_layout(L, lj)
    res["files"].append(lj)
    readme = os.path.join(od, "README.txt")
    with open(readme, "w", encoding="utf-8", newline="\r\n") as fh:
        fh.write(BO7_README % {"stamp": L["stamp"], "src": src_path or menu_lua_path(), "patched": "already had the patch"
                               if PATCH_MARK in src else "patched now (12 small edits, see menu_maker_core.PATCHES)"})
    res["files"].append(readme)
    res["ok"] = True
    _log(log, "BO7 staged: " + lua_dir)
    return res


BO7_README = """Blackwing Menu Maker - BO7 F7 menu layout (staged %(stamp)s)

blackwing_menu\\lua\\blackwing_menu_layout_post.lua   the layout (data only, rawset BLACKWING_MENU_LAYOUT)
blackwing_menu\\lua\\blackwing_menu_post.lua          the F7 menu, %(patched)s
menu_layout.json                                     the layout the files were made from

Source menu file: %(src)s
INSTALL (BO7 must be CLOSED): py -3.12 tools\\menu_maker_core.py install
  = backup (bw_backup, label menu_maker) + copy both .lua files into kronos\\mods\\blackwing_menu\\lua.
Undo: delete blackwing_menu_layout_post.lua (the patched menu then shows its built-in tabs) or restore the backup.
In game: F7. Rows hidden by the layout come back with: set bw_menu_show_all 1
Custom rows: a dvar row cycles its values with Enter / Left / Right; a command row sends bw_cmd <name>|<n>
(zm_bwb_core.gsc bw_menu_handle_cmd ignores names it does not know - add a case there for new commands).
"""


import bw_put_in_game  # noqa: E402


@bw_put_in_game.guard("Menu Maker", "dict", when=lambda *a, **k: k.get("dest_dir") is None and len(a) < 4)
def install_bo7(staged_dir=None, log=None, backup_root=None, dest_dir=None):
    """copy the staged BO7 files into kronos\\mods\\blackwing_menu\\lua (BO7 closed, backup first)"""
    sd = os.path.join(staged_dir or STAGING, "blackwing_menu", "lua")
    dest = dest_dir or kronos_menu_dir()
    files = [os.path.join(sd, n) for n in (LAYOUT_LUA, MENU_LUA)]
    for f in files:
        if not os.path.isfile(f):
            return {"ok": False, "problem": "not staged yet: %s (Save & Build first)" % f}
    run = bo7_running()
    if run and dest_dir is None:
        return {"ok": False, "problem": "BO7 is running (%s): close it first" % ", ".join(run)}
    try:
        import edit_lock
        for n in (LAYOUT_LUA, MENU_LUA):
            info = edit_lock.who_has(os.path.join(dest, n))
            if info and not info.get("stale") and info.get("owner") != LOCK_OWNER:
                return {"ok": False, "problem": "%s is locked by %s" % (n, info.get("owner"))}
    except ImportError:
        pass
    targets = [os.path.join(dest, n) for n in (LAYOUT_LUA, MENU_LUA)]
    bid = None
    try:
        import bw_backup
        bid = bw_backup.backup(targets, "menu_maker", tool="menu_maker", note="before Menu Maker install",
                               backup_root=backup_root)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "problem": "backup failed: %s" % e}
    for f, t in zip(files, targets):
        shutil.copy2(f, t)
        _log(log, "installed " + t)
    return {"ok": True, "backup": bid, "changed": targets}


# ------------------------------------------------------------------------------------------------ BO3 export ----
def _rows_for_export(layout):
    """visible tabs -> [(tab, [rows])]; special tabs (characters / perks grid) have no rows outside BO7"""
    out = []
    for t in visible_tabs(normalize(layout)):
        if t["special"]:
            continue
        rows = []
        for r in t["rows"]:
            if r["hidden"] or r.get("needs") == "phantom" or r["key"] in BO7_ONLY_ROWS:
                continue
            ex = r["export"] or {}
            if not (ex.get("dvar") or ex.get("cmd") or ex.get("info")):
                continue
            rows.append(r)
        if rows:
            out.append((t, rows))
    return out


def bo3_out_dir():
    base = os.environ.get("BW_BO3_EXPORT_OUT") or r"D:\zm_bo7_staging\bo3_export"
    return os.path.join(base, "menu")


def gen_bo3_lua(layout):
    """T7 LUI: our rows in the zombies Esc list (DataSources.StartMenuGameOptions), owner's three-road style.
    Everything local; CoD.BwMenuMakerRows is a FIELD of the game's CoD table (like CoD.OutbreakTesterEscRows)."""
    tabs = _rows_for_export(layout)
    o = ["-- Blackwing Menu Maker: BO3 (T7) Esc-menu rows, generated %s. Do not edit: change the layout in the tool." % stamp(),
         "-- Rows send their choice three ways, each on its own (the outbreak_startmenu.lua way): a console 'set' of",
         "-- bw_menu_cmd, a direct SetDvar of bw_menu_cmd, and the menu response 'bw_menu' that bw_menu_maker.gsc hears.",
         "-- No new globals (the game refuses them once a match runs): every name below is local.",
         "local BW_REPLACE_ESC_LIST = true   -- false: your own Esc list calls CoD.BwMenuMakerRows(add, controller)",
         "local BwTab = 1"]
    fns = []
    for i, (t, rows) in enumerate(tabs, 1):
        fns.append("bwTab%d" % i)
        o.append("local function bwTab%d()" % i)
        o.append("    return { title = %s, rows = {" % lua_str(t["title"].upper()))
        for r in rows:
            ex = r["export"]
            if ex.get("cmd"):
                o.append("        { label = %s, cmd = %s }," % (lua_str(r["label"].upper()), lua_str(ex["cmd"])))
            elif ex.get("dvar"):
                vals = [str(v) for v in ex.get("values") or ["0", "1"]]
                labs = [str(v) for v in ex.get("labels") or vals]
                o.append("        { label = %s, dvar = %s, values = { %s }, labels = { %s } }," % (
                    lua_str(r["label"].upper()), lua_str(ex["dvar"]), ", ".join(lua_str(v) for v in vals),
                    ", ".join(lua_str(v.upper()) for v in labs)))
            else:
                o.append("        { label = %s, info = %s }," % (lua_str(r["label"].upper()), lua_str(ex["info"])))
        o.append("    } }")
        o.append("end")
    o.append("local BW_TABS = { %s }" % ", ".join("%s()" % f for f in fns))
    o.append(BO3_LUA_TAIL)
    return "\n".join(o) + "\n"


BO3_LUA_TAIL = r'''
local function BwDvar(name)
    local v = nil
    pcall(function() v = Engine.DvarString(nil, name) end)
    return v
end

local function BwSend(controller, response)
    pcall(function() Engine.ExecNow(controller, "set bw_menu_cmd " .. response) end)
    pcall(function() Engine.SetDvar("bw_menu_cmd", response) end)
    pcall(function() Engine.SendMenuResponse(controller, "bw_menu", response) end)
end

local function BwRowText(row)
    if row.dvar then
        local cur = BwDvar(row.dvar) or row.values[1]
        for i = 1, #row.values do
            if row.values[i] == cur then
                return row.label .. ": " .. (row.labels[i] or cur)
            end
        end
        return row.label .. ": " .. tostring(cur)
    end
    if row.info then
        return row.label .. ": " .. tostring(BwDvar(row.info) or "-")
    end
    return row.label
end

-- one action maker, called once per row while the list is built (not a closure written in a loop body)
local function BwRowAction(row)
    return function(element, a1, controller, a3, menu)
        if row.dvar then
            local cur = BwDvar(row.dvar) or row.values[1]
            local nexti = 1
            for i = 1, #row.values do
                if row.values[i] == cur then
                    nexti = i % #row.values + 1
                end
            end
            pcall(function() Engine.SetDvar(row.dvar, row.values[nexti]) end)   -- the label shows it at once
            BwSend(controller, "set|" .. row.dvar .. "|" .. row.values[nexti])
        elseif row.cmd then
            BwSend(controller, "cmd|" .. row.cmd)
        end
        StartMenuGoBack_ListElement(element, a1, controller, a3, menu)
    end
end

local function BwNextTab(element, a1, controller, a3, menu)
    BwTab = BwTab % #BW_TABS + 1
    StartMenuGoBack_ListElement(element, a1, controller, a3, menu)
end

local function BwAddRows(add, controller)
    local tab = BW_TABS[BwTab]
    if not tab then
        return
    end
    add(tab.title .. "  (" .. BwTab .. " / " .. #BW_TABS .. ")  NEXT TAB", BwNextTab)
    for i = 1, #tab.rows do
        add(BwRowText(tab.rows[i]), BwRowAction(tab.rows[i]))
    end
end

-- a field of the game's CoD table, not a new global: other Esc lists can show our rows too
CoD.BwMenuMakerRows = BwAddRows

local function BwStartMenuList(controller)
    local items = {}
    local function add(text, action)
        table.insert(items, { models = { displayText = text, action = action } })
    end
    table.insert(items, { models = { displayText = "MENU_RESUMEGAME_CAPS", action = StartMenuGoBack_ListElement } })
    if Engine.IsLobbyHost(Enum.LobbyType.LOBBY_TYPE_GAME) then
        BwAddRows(add, controller)
        add("MENU_END_GAME_CAPS", QuitGame_MP)
    else
        add("MENU_QUIT_GAME_CAPS", QuitGame_MP)
    end
    return items
end

if BW_REPLACE_ESC_LIST then
    DataSources.StartMenuGameOptions = ListHelper_SetupDataSource("StartMenuGameOptions", BwStartMenuList, true)
end
'''


def gen_bo3_gsc(layout):
    tabs = _rows_for_export(layout)
    dvars = sorted({r["export"]["dvar"] for _t, rows in tabs for r in rows if r["export"].get("dvar")})
    cmds = sorted({r["export"]["cmd"] for _t, rows in tabs for r in rows if r["export"].get("cmd")})
    o = ["// Blackwing Menu Maker: BO3 (T7) handler for the Esc-menu rows (bw_menu_maker.lua), generated %s." % stamp(),
         "// Two roads, like outbreak_session.gsc: the menu response 'bw_menu' and the host's dvar bw_menu_cmd.",
         "// 'set|<dvar>|<value>' sets the dvar on the server and applies the few effects this file knows;",
         "// 'cmd|<name>' runs a command. Everything else: level notify(\"bw_menu_set\", dvar, value, player) /",
         "// level notify(\"bw_menu_cmd\", name, player) so your own scripts can react.",
         "// Dvars in this layout: " + (", ".join(dvars) or "-"),
         "// Commands in this layout: " + (", ".join(cmds) or "-"),
         "",
         "#using scripts\\codescripts\\struct;",
         "#using scripts\\shared\\callbacks_shared;",
         "#using scripts\\shared\\system_shared;",
         "#using scripts\\zm\\_zm_score;",
         "",
         "#insert scripts\\shared\\shared.gsh;",
         "",
         "#namespace bw_menu_maker;",
         "",
         'REGISTER_SYSTEM("bw_menu_maker", &__init__, undefined)',
         BO3_GSC_BODY]
    return "\n".join(o) + "\n"


BO3_GSC_BODY = r'''
function __init__()
{
    SetDvar("bw_menu_cmd", "");
    callback::on_connect(&on_player_connect);
}

function on_player_connect()
{
    self thread menu_response_think();
    if(self IsHost())
        self thread dvar_road_think();
}

// self = a player: the menu response road
function menu_response_think()
{
    self endon("disconnect");
    level endon("end_game");
    while(true)
    {
        self waittill("menuresponse", menu, response);
        if(menu != "bw_menu" || !self IsHost())
            continue;
        SetDvar("bw_menu_cmd", "");     // the dvar road must not run it a second time
        self thread run_response(response);
    }
}

// self = the host: the dvar road (the Lua sets bw_menu_cmd on the host's own machine, which runs the server too)
function dvar_road_think()
{
    self endon("disconnect");
    level endon("end_game");
    while(true)
    {
        wait(0.25);
        cmd = GetDvarString("bw_menu_cmd");
        if(!isdefined(cmd) || cmd == "")
            continue;
        SetDvar("bw_menu_cmd", "");
        self thread run_response(cmd);
    }
}

function run_response(response)
{
    parts = StrTok(response, "|");
    if(parts.size < 2)
        return;
    if(parts[0] == "set" && parts.size >= 3)
    {
        SetDvar(parts[1], parts[2]);
        apply_dvar(parts[1], parts[2]);
        level notify("bw_menu_set", parts[1], parts[2], self);
        return;
    }
    if(parts[0] == "cmd")
    {
        run_cmd(parts[1]);
        level notify("bw_menu_cmd", parts[1], self);
    }
}

// effects this file can do on its own; other dvars are only set (your scripts read them)
function apply_dvar(dvar, value)
{
    on = (value != "0" && value != "");
    players = GetPlayers();
    switch(dvar)
    {
        case "bw_godmode":
            foreach(p in players)
            {
                if(on)
                    p EnableInvulnerability();
                else
                    p DisableInvulnerability();
            }
            break;
        case "bw_ignoreme":
            foreach(p in players)
                p.ignoreme = on;
            break;
        case "bw_inf_ammo":
            level notify("bw_inf_ammo_stop");
            if(on)
                level thread inf_ammo_think();
            break;
        case "bw_speed":
            foreach(p in players)
                p SetMoveSpeedScale(Float(value));
            break;
    }
}

function inf_ammo_think()
{
    level endon("bw_inf_ammo_stop");
    level endon("end_game");
    while(true)
    {
        foreach(p in GetPlayers())
        {
            w = p GetCurrentWeapon();
            if(isdefined(w) && w != level.weaponNone)
                p SetWeaponAmmoClip(w, w.clipSize);
        }
        wait(0.1);
    }
}

function run_cmd(name)
{
    players = GetPlayers();
    switch(name)
    {
        case "refill_ammo":
        case "heal_all":
            foreach(p in players)
            {
                foreach(w in p GetWeaponsListPrimaries())
                    p GiveMaxAmmo(w);
                if(name == "heal_all")
                    p.health = p.maxhealth;
            }
            break;
        case "add_points":
            foreach(p in players)
                p zm_score::add_to_player_score(50000);
            break;
    }
}
'''


BO3_README = """Blackwing Menu Maker - BO3 (T7) mod menu, generated %(stamp)s from the same layout as the BO7 F7 menu.
NOT tested in BO3 by the tool: the Lua compiles in lupa (Lua 5.1, no new globals); the GSC is checked for balanced
braces only. Nothing here was copied into your BO3 project.

Files
  ui\\uieditor\\bw_menu_maker.lua      the rows, shown in the zombies Esc menu (host only). The first row cycles the tabs;
                                      each row press sets / runs it and closes the menu (open it again to see the value).
  scripts\\zm\\bw_menu_maker.gsc       the handler (menu response 'bw_menu' + dvar road bw_menu_cmd).

Hook it into a map
  1. Copy both files into your map / mod folder (same sub folders).
  2. Zone file: add
       scriptparsetree,scripts/zm/bw_menu_maker.gsc
       rawfile,ui/uieditor/bw_menu_maker.lua
  3. Map .gsc: #using scripts\\zm\\bw_menu_maker;   (REGISTER_SYSTEM starts it)
  4. Map .csc main(): LuiLoad("ui.uieditor.bw_menu_maker");
  5. Already have your own Esc list (like outbreak_startmenu.lua)? Set BW_REPLACE_ESC_LIST = false at the top of the
     Lua and call CoD.BwMenuMakerRows(add, controller) where your list adds its rows (load our file before yours).

Effects built in: bw_godmode, bw_ignoreme, bw_inf_ammo, bw_speed; commands refill_ammo, heal_all, add_points.
Everything else is set as a dvar / sent as level notify("bw_menu_set", dvar, value, player) and
level notify("bw_menu_cmd", name, player) for your own scripts. Colours: the stock Esc list styling (theme is BO7 only).
Tabs: %(tabs)s
"""


def build_bo3(layout, out=None, log=None):
    L = normalize(layout)
    od = out or bo3_out_dir()
    if os.path.isdir(od):
        shutil.rmtree(od)
    lua = gen_bo3_lua(L)
    gsc = gen_bo3_gsc(L)
    res = {"ok": False, "files": [], "problems": [], "notes": []}
    chk = lua_check(lua, "bw_menu_maker.lua")
    if chk["error"]:
        res["problems"].append("BO3 Lua does not compile: " + chk["error"])
    if chk["globals"]:
        res["problems"].append("BO3 Lua writes globals: %s" % chk["globals"][:5])
    bad = gsc_brace_problems(gsc)
    res["problems"] += ["BO3 GSC: " + b for b in bad]
    if res["problems"]:
        return res
    tabs = [t["title"] for t, _r in _rows_for_export(L)]
    for rel, text, crlf in (("ui/uieditor/bw_menu_maker.lua", lua, False), ("scripts/zm/bw_menu_maker.gsc", gsc, True),
                            ("README.txt", BO3_README % {"stamp": stamp(), "tabs": ", ".join(tabs) or "-"}, True)):
        p = os.path.join(od, *rel.split("/"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="\r\n" if crlf else "\n") as fh:
            fh.write(text)
        res["files"].append(p)
    save_layout(L, os.path.join(od, "menu_layout.json"))
    res["notes"].append("BO3 Lua: lupa OK, no new globals; %d tabs" % len(tabs))
    res["ok"] = True
    _log(log, "BO3 menu written: " + od)
    return res


def gsc_brace_problems(text):
    code = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    code = re.sub(r"//[^\n]*", "", code)
    code = re.sub(r'"(\\.|[^"\\])*"', '""', code)
    return ["unbalanced %s%s: %d / %d" % (a, b, code.count(a), code.count(b))
            for a, b in ("{}", "()", "[]") if code.count(a) != code.count(b)]


# ------------------------------------------------------------------------------------------------ WaW / BO1 -----
MENU_ROWS_MAX = 16


def _rgba(h, a=1.0):
    h = h.lstrip("#")
    return "%.2f %.2f %.2f %.2f" % (int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0, a)


def _menu_str(s):
    return '"%s"' % str(s).replace('"', "'").replace("\\", "/").replace("\n", " ")


def _row_id(tab_i, row_i):
    return "r%d_%d" % (tab_i, row_i)


def gen_oldcod_menus(layout, game):
    """-> ({filename: text} .menu files, menu list text, [(menu name)])"""
    L = normalize(layout)
    th = L["theme"]
    tabs = _rows_for_export(L)
    names = ["bw_menu_" + t["id"] for t, _r in tabs]
    files = {}
    tab_w = 480 // max(1, len(tabs))
    for ti, (t, rows) in enumerate(tabs, 1):
        name = names[ti - 1]
        o = ['#include "ui/menudef.h"', "",
             "// Blackwing Menu Maker: %s tab '%s' (%s, generated %s). UNVERIFIED: built from the documented menudef"
             % (game.upper(), t["title"], "World at War" if game == "waw" else "Black Ops", stamp()),
             "// format; %s is not installed on this PC." % ("World at War" if game == "waw" else "Black Ops 1"),
             "{", "\tmenuDef", "\t{",
             "\t\tname\t\t\t%s" % _menu_str(name),
             "\t\trect\t\t\t0 0 640 480",
             "\t\tfocuscolor\t\t%s" % _rgba(th["valOther"]),
             "\t\tstyle\t\t\tWINDOW_STYLE_EMPTY",
             "\t\tpopup",
             "\t\tonOpen { setdvar ui_bw_desc \"\"; }",
             "\t\tonEsc { scriptMenuResponse \"close\"; close self; }",
             "",
             "\t\titemDef { name \"bg\" rect 80 40 480 400 style WINDOW_STYLE_FILLED backcolor 0.03 0.06 0.12 0.92 visible 1 decoration }",
             "\t\titemDef { name \"title\" rect 80 44 480 24 textalign ITEM_ALIGN_CENTER textscale 0.45 textfont UI_FONT_NORMAL "
             "forecolor %s text \"BLACKWING MENU\" visible 1 decoration }" % _rgba(th["valOther"])]
        for tj, (t2, _r2) in enumerate(tabs, 1):
            x = 80 + (tj - 1) * tab_w
            act = tj == ti
            o.append("\t\titemDef { name \"tab_%d\" type ITEM_TYPE_BUTTON rect %d 72 %d 22 style WINDOW_STYLE_FILLED "
                     "backcolor %s forecolor %s textalign ITEM_ALIGN_CENTER textalignx 0 textaligny 17 textscale 0.28 "
                     "text %s visible 1 action { play \"mouse_click\"; close self; open %s; } }"
                     % (tj, x, tab_w - 4, _rgba(th["accent"] if act else th["tabIdle"], 0.95),
                        _rgba(th["tabText"] if act else th["tabTextIdle"]), _menu_str(t2["title"]), _menu_str(names[tj - 1])))
        for ri, r in enumerate(rows[:MENU_ROWS_MAX], 1):
            y = 104 + (ri - 1) * 20
            rid = _row_id(ti, ri)
            ex = r["export"]
            resp = ("info|%s" % rid) if ex.get("info") else ("row|%s" % rid)
            o.append("\t\titemDef { name %s type ITEM_TYPE_BUTTON rect 90 %d 280 18 textalign ITEM_ALIGN_LEFT textaligny 15 "
                     "textscale 0.28 forecolor 0.85 0.88 0.93 1 text %s visible 1 "
                     "mouseEnter { setdvar ui_bw_desc %s; } action { play \"mouse_click\"; scriptMenuResponse %s; } }"
                     % (_menu_str(rid), y, _menu_str(r["label"]), _menu_str(r["desc"]), _menu_str(resp)))
            o.append("\t\titemDef { name %s rect 380 %d 170 18 textalign ITEM_ALIGN_RIGHT textaligny 15 textscale 0.28 "
                     "forecolor %s exp text( dvarString( %s ) ) visible 1 decoration }"
                     % (_menu_str(rid + "_v"), y, _rgba(th["valOther"]), _menu_str("bw_mm_" + rid)))
        if len(rows) > MENU_ROWS_MAX:
            o.append("\t\t// %d more rows in this tab are not shown (16 rows fit)" % (len(rows) - MENU_ROWS_MAX))
        o.append("\t\titemDef { name \"desc\" rect 90 430 460 20 textalign ITEM_ALIGN_LEFT textscale 0.25 forecolor 0.85 0.72 0.35 1 "
                 "exp text( dvarString( \"ui_bw_desc\" ) ) visible 1 decoration }")
        o += ["\t}", "}"]
        files[name + ".menu"] = "\n".join(o) + "\n"
    mlist = "// Blackwing Menu Maker menu list (%s)\n{\n%s}\n" % (game.upper(), "".join(
        '\tloadMenu { "ui/%s.menu" }\n' % n for n in names))
    return files, mlist, names


def gen_oldcod_gsc(layout, game):
    """T4 / T5 dialect (no function keyword, no foreach): maps\\_bw_menu_maker.gsc"""
    L = normalize(layout)
    tabs = _rows_for_export(L)
    names = ["bw_menu_" + t["id"] for t, _r in tabs]
    o = ["// Blackwing Menu Maker: %s menu handler, generated %s. UNVERIFIED (%s not installed on this PC)."
         % (game.upper(), stamp(), "World at War" if game == "waw" else "Black Ops 1"),
         "// Call maps\\_bw_menu_maker::init(); from your map's main() after _zombiemode::main();",
         "// Open the menu: bind a key to   openScriptMenu bw_menu open   (or call player bw_menu_open()).",
         "",
         "init()",
         "{"]
    for n in names:
        o.append("\tprecacheMenu(\"%s\");" % n)
    o.append("\tlevel.bw_mm_first = \"%s\";" % (names[0] if names else ""))
    o.append("\tbw_menu_rows();")
    o.append("\tlevel thread bw_menu_connect();")
    o.append("}")
    o.append("")
    o.append("bw_menu_rows()")
    o.append("{")
    o.append("\tlevel.bw_mm = [];")
    o.append("\tlevel.bw_mm_ids = [];")
    for ti, (t, rows) in enumerate(tabs, 1):
        for ri, r in enumerate(rows[:MENU_ROWS_MAX], 1):
            rid = _row_id(ti, ri)
            ex = r["export"]
            o.append("\tr = spawnStruct();")
            o.append("\tr.id = \"%s\";" % rid)
            o.append("\tr.label = \"%s\";" % r["label"].replace('"', "'"))
            if ex.get("cmd"):
                o.append("\tr.kind = \"cmd\";")
                o.append("\tr.cmd = \"%s\";" % ex["cmd"])
            elif ex.get("dvar"):
                vals = [str(v).replace(",", ".") for v in ex.get("values") or ["0", "1"]]
                labs = [str(v).replace(",", "") for v in ex.get("labels") or vals]
                o.append("\tr.kind = \"dvar\";")
                o.append("\tr.dvar = \"%s\";" % ex["dvar"])
                o.append("\tr.values = strTok(\"%s\", \",\");" % ",".join(vals))
                o.append("\tr.labels = strTok(\"%s\", \",\");" % ",".join(labs).replace('"', "'"))
            else:
                o.append("\tr.kind = \"info\";")
                o.append("\tr.dvar = \"%s\";" % ex["info"])
            o.append("\tlevel.bw_mm[r.id] = r;")
            o.append("\tlevel.bw_mm_ids[level.bw_mm_ids.size] = r.id;")
    o.append("}")
    o.append(OLDCOD_GSC_BODY)
    return "\n".join(o) + "\n"


OLDCOD_GSC_BODY = r'''
bw_menu_connect()
{
	for(;;)
	{
		level waittill("connected", player);
		player thread bw_menu_think();
	}
}

bw_menu_open()
{
	self bw_menu_labels();
	self openMenu(level.bw_mm_first);
}

bw_menu_think()
{
	self endon("disconnect");
	for(;;)
	{
		self waittill("menuresponse", menu, response);
		if(response == "open")
		{
			self bw_menu_open();
			continue;
		}
		if(response == "close")
			continue;
		parts = strTok(response, "|");
		if(parts.size < 2 || !isDefined(level.bw_mm[parts[1]]))
			continue;
		if(self != get_players()[0])
		{
			self iPrintLn("Only the host can change these.");
			continue;
		}
		r = level.bw_mm[parts[1]];
		if(r.kind == "cmd")
		{
			bw_menu_cmd(r.cmd, self);
			level notify("bw_menu_cmd", r.cmd, self);
		}
		else if(r.kind == "dvar")
		{
			cur = getDvar(r.dvar);
			nexti = 0;
			for(i = 0; i < r.values.size; i++)
			{
				if(r.values[i] == cur)
					nexti = (i + 1) % r.values.size;
			}
			setDvar(r.dvar, r.values[nexti]);
			bw_menu_apply(r.dvar, r.values[nexti]);
			level notify("bw_menu_set", r.dvar, r.values[nexti], self);
		}
		players = get_players();
		for(i = 0; i < players.size; i++)
			players[i] bw_menu_labels();
	}
}

// the value column of every row: one client dvar per row (bw_mm_<row id>)
bw_menu_labels()
{
	for(i = 0; i < level.bw_mm_ids.size; i++)
	{
		r = level.bw_mm[level.bw_mm_ids[i]];
		text = "";
		if(r.kind == "cmd")
			text = "RUN";
		else
		{
			cur = getDvar(r.dvar);
			text = cur;
			if(r.kind == "dvar")
			{
				for(j = 0; j < r.values.size; j++)
				{
					if(r.values[j] == cur && j < r.labels.size)
						text = r.labels[j];
				}
			}
		}
		self setClientDvar("bw_mm_" + r.id, text);
	}
}

// effects this file does on its own; everything else is only set / notified
bw_menu_apply(dvar, value)
{
	on = (value != "0" && value != "");
	players = get_players();
	for(i = 0; i < players.size; i++)
	{
		if(dvar == "bw_ignoreme")
			players[i].ignoreme = on;
		if(dvar == "bw_speed")
			players[i] SetMoveSpeedScale(Float(value));
	}
	if(dvar == "bw_godmode")
	{
		level notify("bw_god_stop");
		if(on)
			level thread bw_god_think();
	}
}

bw_god_think()
{
	level endon("bw_god_stop");
	for(;;)
	{
		players = get_players();
		for(i = 0; i < players.size; i++)
			players[i].health = players[i].maxhealth;
		wait(0.05);
	}
}

bw_menu_cmd(name, who)
{
	players = get_players();
	for(i = 0; i < players.size; i++)
	{
		if(name == "refill_ammo" || name == "heal_all")
		{
			guns = players[i] GetWeaponsListPrimaries();
			for(j = 0; j < guns.size; j++)
				players[i] GiveMaxAmmo(guns[j]);
		}
		if(name == "heal_all")
			players[i].health = players[i].maxhealth;
		if(name == "add_points")
			players[i] maps\_zombiemode_score::add_to_player_score(50000);
	}
}
'''

OLDCOD_README = """Blackwing Menu Maker - %(title)s mod menu (menudef), generated %(stamp)s.
%(verified)s

Files
  ui\\bw_menu_<tab>.menu     one menu per tab (tab buttons switch menus; 16 rows per tab fit)
  ui\\bw_menu.txt            the menu list (loadMenu lines)
  maps\\_bw_menu_maker.gsc   menuresponse handler: precacheMenu, row values (client dvars bw_mm_<row>), effects

Hook it into a mod (%(title)s Mod Tools)
  1. Copy ui\\ and maps\\ into your mod folder (raw\\ for %(tool_root)s).
  2. %(zone)s
  3. Map main(): maps\\_bw_menu_maker::init();  after the zombiemode main.
  4. Open it: bind F7 "openScriptMenu bw_menu open"   (the GSC answers with openMenu), or call player bw_menu_open().
Rows: a dvar row cycles its values, a command row sends its name (refill_ammo, heal_all, add_points built in; others
are level notify("bw_menu_cmd", name, player)), an info row shows a dvar. Esc closes. Host only.
Tabs: %(tabs)s
"""


def build_oldcod(layout, game, out=None, log=None):
    import oldcod_target as OT
    game = OT.norm_game(game)
    L = normalize(layout)
    od = out or OT.out_dir(game, "menu", clean=True)
    if out and os.path.isdir(od):
        shutil.rmtree(od)
    os.makedirs(od, exist_ok=True)
    res = {"ok": False, "files": [], "problems": [], "notes": []}
    menus, mlist, names = gen_oldcod_menus(L, game)
    gsc = gen_oldcod_gsc(L, game)
    probs = OT.lint_gsc(gsc, game, extra_known={"precacheMenu", "spawnStruct", "strTok", "getDvar", "setDvar", "openMenu",
                                                "setClientDvar", "iPrintLn", "get_players", "GetWeaponsListPrimaries",
                                                "GiveMaxAmmo", "SetMoveSpeedScale", "Float", "isDefined"})
    res["problems"] += ["GSC: " + p for p in probs]
    for fn, text in menus.items():
        res["problems"] += ["%s: %s" % (fn, p) for p in menu_problems(text, names)]
    if res["problems"]:
        return res
    for fn, text in menus.items():
        res["files"].append(OT.write_text(os.path.join(od, "ui", fn), text))
    res["files"].append(OT.write_text(os.path.join(od, "ui", "bw_menu.txt"), mlist))
    res["files"].append(OT.write_text(os.path.join(od, "maps", "_bw_menu_maker.gsc"), gsc))
    title = "World at War" if game == "waw" else "Black Ops 1"
    zone = ("mod.csv: add  menufile,ui/bw_menu.txt  and  menu,ui/bw_menu_<tab>  lines (one per tab)" if game == "waw"
            else "zone_source\\<map>.csv: add  menufile,ui/bw_menu.txt  (+ menu,ui/bw_menu_<tab>)")
    res["files"].append(OT.write_text(os.path.join(od, "README.txt"), OLDCOD_README % {
        "title": title, "stamp": stamp(), "verified": OT.verified_label(game), "zone": zone,
        "tool_root": "raw" if game == "waw" else "raw / mods", "tabs": ", ".join(t["title"] for t, _r in _rows_for_export(L)) or "-"}))
    save_layout(L, os.path.join(od, "menu_layout.json"))
    res["notes"].append("%s: %d menus, GSC lint clean; UNVERIFIED (game not installed)" % (game.upper(), len(menus)))
    res["ok"] = True
    _log(log, "%s menu written: %s" % (game.upper(), od))
    return res


def menu_problems(text, known_menus=()):
    """structure check of a generated .menu: braces balance, one menuDef with a name, every open targets a known menu,
    every itemDef has a rect"""
    probs = []
    code = re.sub(r"//[^\n]*", "", text)
    code_ns = re.sub(r'"[^"]*"', '""', code)
    if code_ns.count("{") != code_ns.count("}"):
        probs.append("unbalanced braces %d / %d" % (code_ns.count("{"), code_ns.count("}")))
    if code.count("menuDef") != 1:
        probs.append("%d menuDef blocks (need 1)" % code.count("menuDef"))
    if not re.search(r'^\s*name\s+"[\w]+"', code, re.M):
        probs.append("menuDef has no name")
    if '#include "ui/menudef.h"' not in text:
        probs.append("missing #include \"ui/menudef.h\"")
    for m in re.findall(r'open\s+"([^"]+)"', code):
        if known_menus and m not in known_menus:
            probs.append("opens unknown menu %s" % m)
    for item in re.findall(r"itemDef\s*\{([^\n]*)\}", code):
        if " rect " not in " " + item:
            probs.append("an itemDef has no rect")
    return probs


def t6iw_pages(layout):
    """Menu Maker tabs / rows -> the pages / items schema of tools\\menu_t6iw_backend.py (BO2 / MW2 / MW3)"""
    L = normalize(layout)
    pages, main = [], {"id": "main", "title": "BLACKWING", "items": []}
    for t, rows in _rows_for_export(L):
        pid = _slug(t["id"]) or "tab"
        main["items"].append({"label": t["title"], "action": "page", "arg": pid})
        items = []
        for r in rows[:MENU_ROWS_MAX]:
            ex = r["export"]
            if ex.get("dvar"):
                vals = [str(v) for v in ex.get("values") or ["0", "1"]]
                if len(vals) == 2:
                    items.append({"label": r["label"], "action": "dvar_toggle", "arg": ex["dvar"]})
                else:
                    items.append({"label": r["label"], "action": "dvar_set", "arg": ex["dvar"], "arg2": vals[-1]})
            elif ex.get("cmd"):
                items.append({"label": r["label"], "action": "dvar_set", "arg": "bw_cmd", "arg2": ex["cmd"]})
            else:
                items.append({"label": r["label"], "action": "say", "arg": r.get("desc") or r["label"]})
        items.append({"label": "Back", "action": "back"})
        pages.append({"id": pid, "title": t["title"], "items": items})
    main["items"].append({"label": "Close", "action": "close"})
    return {"title": "BLACKWING", "pages": [main] + pages}


# ------------------------------------------------------------------------------------------------ all targets ---
def build(layout, target, log=None, out=None):
    t = target.upper() if target.upper() != "WAW" else "WaW"
    if t == "BO7":
        return build_bo7(layout, out_dir=out, log=log)
    if t == "BO3":
        return build_bo3(layout, out=out, log=log)
    if t in ("WAW", "WaW"):
        return build_oldcod(layout, "waw", out=out, log=log)
    if t == "BO1":
        return build_oldcod(layout, "bo1", out=out, log=log)
    if t in ("COD4", "COD2"):          # 12-01 claude-cod-coverage: MP script menus (tools\\iw_classic_gen.py)
        import iw_classic_gen as IC
        r = IC.export("menu", t.lower(), say=lambda m: _log(log, m), layout=layout)
        files = [os.path.join(dp, f) for dp, _d, fs in os.walk(r["out"]) for f in fs]
        return {"ok": True, "files": files, "problems": [], "notes": ["%s: %d menus; %s" % (t, r["menus"], r["verified"])],
                "out": r["out"]}
    if t in ("BO2", "MW2", "MW3"):     # 12-01: the script-only clients (tools\\menu_t6iw_backend.py, claude-plutonium-iw4x)
        import menu_t6iw_backend as MT
        r = MT.build(t6iw_pages(layout), {"BO2": "bo2", "MW2": "iw4x", "MW3": "iw5"}[t], out=out)
        return {"ok": r["ok"], "files": r["files"], "problems": r["errors"], "out": r["out"],
                "notes": ["%s: %d items, %d left out; %s" % (t, r["items"], len(r["skipped"]), r["verified"])]}
    raise ValueError("target must be one of %s" % ", ".join(TARGETS))


def preview_value(row):
    """a plausible value for the tkinter mock render"""
    ex = row.get("export") or {}
    k = row.get("kind")
    if k == "info":
        return "0"
    if k == "button":
        return "RUN" if row.get("custom") else ""
    if ex.get("labels"):
        return ex["labels"][0]
    if k == "toggle":
        return "OFF"
    return "-"


def _main(argv=None):
    ap = argparse.ArgumentParser(description="Blackwing Menu Maker (no GUI)")
    ap.add_argument("cmd", choices=("check", "build", "install", "reset", "rows", "theme"))
    ap.add_argument("preset", nargs="?", default=None, help="theme: %s" % " | ".join(THEME_PRESETS))
    ap.add_argument("--target", default="BO7", help="BO7 | BO3 | WaW | BO1 | all")
    ap.add_argument("--layout", default=None)
    a = ap.parse_args(argv)
    if a.cmd == "reset":
        p = save_layout(default_layout(), a.layout)
        print("layout reset to the built-in F7 menu: " + p)
        return 0
    L = load_layout(a.layout)
    if a.cmd == "theme":
        if not a.preset:
            print("theme presets: %s (now: %s, style %s)" % (", ".join(THEME_PRESETS), L.get("theme_preset") or "custom",
                                                             L.get("style")))
            return 0
        p = save_layout(apply_theme_preset(L, a.preset), a.layout)
        print("theme %s saved to %s (run build to stage it)" % (L["theme_preset"], p))
        return 0
    if a.cmd == "rows":
        audit = parse_audit()
        for t in L["tabs"]:
            print("[%s] %s%s" % (t["id"], t["title"], " (hidden)" if t["hidden"] else ""))
            for r in t["rows"]:
                code, txt = row_status(r, audit)
                print("   %-10s %-3s %-34s %s" % (STATUS_WORDS[code], "H" if r["hidden"] else "", r["label"], txt[:70]))
        return 0
    if a.cmd == "check":
        e, w, n = check_layout(L)
        for x in e:
            print("ERROR  " + x)
        for x in w:
            print("WARN   " + x)
        for x in n:
            print("NOTE   " + x)
        print("check: %d errors, %d warnings" % (len(e), len(w)))
        return 1 if e else 0
    if a.cmd == "install":
        r = install_bo7(log=print)
        print(r)
        return 0 if r.get("ok") else 1
    targets = TARGETS if a.target.lower() == "all" else (a.target,)
    rc = 0
    for t in targets:
        r = build(L, t, log=print)
        for x in r["notes"]:
            print("  " + x)
        for x in r["problems"]:
            print("  PROBLEM " + x)
        print("%s: %s" % (t, "OK" if r["ok"] else "FAILED"))
        rc |= 0 if r["ok"] else 1
    return rc


if __name__ == "__main__":
    sys.exit(_main())

