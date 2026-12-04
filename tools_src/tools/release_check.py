"""Blackwing BO7 release check: run BEFORE building / uploading a release zip.

    py -3 release_check.py

Warns about test-only switches that must not be on (or shipped) in a release:
  - TEST MODE store file   kronos\\blackwing_testmode\\settings.json      (god mode + 500k points; testmode_switch.py off)
  - self-test switch files kronos\\blackwing_selftest\\settings.json and
                           kronos\\mods\\blackwing_menu\\lua\\blackwing_selftest_on_post.lua   (selftest_switch.py off)
  - perk test / PERK FX    kronos\\blackwing_perktest\\settings.json (run 1-4; perkfx_switch.py writes run 4) and
                           kronos\\mods\\blackwing_menu\\lua\\blackwing_perktest_on_post.lua   (perktest_switch.py off)
  - MODE TEST store file   kronos\\blackwing_modetest\\settings.json      (modetest_switch.py off)
  - RELIC MAKER switch     kronos\\blackwing_relics\\settings.json  values.run = 1   (relic_maker_core.py off)
  - EASTER EGG test        kronos\\blackwing_ee_cfg\\settings.json  values.run = 1   (ee_switch.py off)
  - HARVEST test pack      kronos\\harvest_test_cfg\\settings.json  values.run = 1, or
                           kronos\\mods\\blackwing_harvest_test\\lua\\blackwing_harvesttest_on_post.lua (harvest_pack.py off)
  - GOBBLEGUM test         kronos\\blackwing_gums\\settings.json  values.on = 1    (gum_core.py --test off)
  - ENEMY MAKER test       kronos\\blackwing_enemies\\settings.json  values.on = 1 (enemy_build.py switch off)
  - SOUND HOOKS            kronos\\blackwing_sounds\\hooks.json  values.on = 1  (sound_maker_core.py hooks off)
  - geo probe switch files kronos\\geo_port_probe_cfg\\settings.json and
                           kronos\\mods\\blackwing_geo_probe\\lua\\blackwing_geoprobe_on_post.lua (geoprobe_switch.py off)
  - WEAPON TEST store file kronos\\blackwing_weapontest\\settings.json values.give = a gun key (weapontest_switch.py off)
  - PLAYER BOTS            kronos\\blackwing_botbrain_cfg\\settings.json kind player_* / player_risky 1 / prep != none,
                           or players\\progression.cfg test_bots > 0          (player_bots_switch.py off)
  - IMPORT SELF-TEST/TOUR  kronos\\geo_*_cfg\\settings.json values selftest / tour / <key>_selftest / <key>_tour = 1
  - DEBUG DVARS            bw_*dbg* / bw_*debug* / bw_*test* / geo_*_selftest / geo_*_tour set non-zero in a store's
                           "dvars" or in players\\*.cfg
  - TEST DEFINES           #define ANY_TEST / *_TEST* / *_DEBUG* non-zero in blackwing_menu GSC sources, in the zip's
                           .gsc files and in the BO3 companion mod (owner rule: ANY_TEST must be 0 for upload)
  - GSC BYTE POOL          a script of the installed mods would get "does not fit" (Kronos 4 MB custom region,
                           tools\\gsc_pool_check.py), or less than 256 KB of the pool is left
  - any of the above (or a .gscc in a scripts\\compiled folder) inside <publish>\\blackwing_menu_mod.zip
Exit code: 0 = clean, 1 = at least one warning (a release must not go out with exit 1).
"""
import glob
import json
import os
import re
import sys
import zipfile

try:  # bw_paths (TOOLS EXE 11-29): the folders come from the shared settings
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import bw_paths
    KRONOS = bw_paths.kronos()
except ImportError:
    KRONOS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "cod25", "kronos")
ZIP = globals()["bw_paths"].publish_zip() if globals().get("bw_paths") else os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "publish", "blackwing_menu_mod.zip")
MOD_LUA = os.path.join(KRONOS, "mods", "blackwing_menu", "lua")


def exists(path):
    """ON when the file is there (switches that delete their file when OFF)"""
    return os.path.exists(path), ""


def store_on(path):
    """ON when the file is there and values.on is not 0 (gums / enemies remove the file when OFF)"""
    return store_run(path, "on")


def store_run(path, key="run"):
    """ON when the Kronos store file says values.run = 1 (switches that write run = 0 when OFF)"""
    if not os.path.isfile(path):
        return False, ""
    try:
        with open(path, encoding="utf-8-sig") as fh:
            d = json.load(fh)
    except (OSError, ValueError) as e:
        return True, " [file unreadable: %s; treated as ON]" % e
    v = (d.get("values") or {}).get(key) if isinstance(d, dict) else None
    on = str(v).strip().lower() in ("1", "true", "1.0", "on")
    return on, " [%s=%s]" % (key, v)


def store_give(path):
    """ON when the weapon-test store is there and values.give names a gun (weapontest_switch.py off deletes it)."""
    if not os.path.isfile(path):
        return False, ""
    try:
        with open(path, encoding="utf-8-sig") as fh:
            d = json.load(fh)
    except (OSError, ValueError) as e:
        return True, " [file unreadable: %s; treated as ON]" % e
    v = (d.get("values") or {}).get("give") if isinstance(d, dict) else None
    return bool(v), (" [give=%s]" % v) if v else ""


def bots_cfg_on(path):
    """ON when the Bot Brain switch file asks for a player-bot experiment (player_bots_switch.py exp): kind player_*,
    player_risky = 1 or prep != none. (12-01, from Muse's release_check_switches)"""
    if not os.path.isfile(path):
        return False, ""
    try:
        with open(path, encoding="utf-8-sig") as fh:
            d = json.load(fh)
    except (OSError, ValueError) as e:
        return True, " [file unreadable: %s; treated as ON]" % e
    v = (d.get("values") or {}) if isinstance(d, dict) else {}
    kind, risky, prep = str(v.get("kind", "zombie")), str(v.get("player_risky", "0")), str(v.get("prep", "none"))
    on = kind.startswith("player") or risky == "1" or prep != "none"
    return on, (" [kind=%s player_risky=%s prep=%s]" % (kind, risky, prep)) if on else ""


def cfg_test_bots(path):
    """ON when players\\progression.cfg has test_bots > 0 (Kronos adds lobby bots; player_bots_switch.py off = 0)."""
    try:
        for line in open(path, encoding="utf-8", errors="replace"):
            f = line.split()
            if len(f) == 2 and f[0] == "test_bots":
                return f[1] not in ("0", "0.0"), " [test_bots %s]" % f[1]
    except OSError:
        pass
    return False, ""


PLAYERS = os.path.join(os.path.dirname(KRONOS), "players")
CHECKS = [  # what, path, how to read it, fix
    ("TEST MODE is ON (god mode + lots of points)", os.path.join(KRONOS, "blackwing_testmode", "settings.json"),
     exists, "py -3 testmode_switch.py off"),
    ("SELF-TEST store switch is ON", os.path.join(KRONOS, "blackwing_selftest", "settings.json"),
     exists, "py -3 selftest_switch.py off"),
    ("SELF-TEST Lua trigger is ON", os.path.join(MOD_LUA, "blackwing_selftest_on_post.lua"),
     exists, "py -3 selftest_switch.py off"),
    ("PERK TEST / PERK FX store switch is ON", os.path.join(KRONOS, "blackwing_perktest", "settings.json"),
     exists, "py -3 perktest_switch.py off  (or perkfx_switch.py off)"),
    ("RELIC PORTAL test is ON (a portal opens by itself)", os.path.join(KRONOS, "blackwing_relictest", "settings.json"),
     exists, "py -3.12 relictest_switch.py off"),
    ("OWN ART test is ON (game art pictures in the mod)", os.path.join(KRONOS, "blackwing_ownart", "settings.json"),
     exists, "py -3.12 ownart_switch.py off"),
    ("CAPABILITY LAB is ON (test pictures in the game)", os.path.join(KRONOS, "blackwing_caplab", "settings.json"),
     exists, "py -3.12 bo7_capability_lab.py off"),
    ("TRAPS / LIGHTING / POWER-UPS test is ON", os.path.join(KRONOS, "blackwing_newtest", "settings.json"),
     exists, "py -3.12 newtest_switch.py off"),
    ("PERK TEST Lua trigger is ON", os.path.join(MOD_LUA, "blackwing_perktest_on_post.lua"),
     exists, "py -3 perktest_switch.py off"),
    ("MODE TEST is ON (every match plays one Mode Maker mode)", os.path.join(KRONOS, "blackwing_modetest", "settings.json"),
     exists, "py -3 modetest_switch.py off"),
    ("RELIC MAKER test switch is ON (run=1)", os.path.join(KRONOS, "blackwing_relics", "settings.json"),
     store_run, "py -3.12 relic_maker_core.py off"),
    ("EASTER EGG test is ON (run=1, debug markers)", os.path.join(KRONOS, "blackwing_ee_cfg", "settings.json"),
     store_run, "py -3 ee_switch.py off"),
    ("HARVEST test pack store switch is ON (run=1)", os.path.join(KRONOS, "harvest_test_cfg", "settings.json"),
     store_run, "py -3.12 harvest_pack.py off"),
    ("HARVEST test pack Lua trigger is ON",
     os.path.join(KRONOS, "mods", "blackwing_harvest_test", "lua", "blackwing_harvesttest_on_post.lua"),
     exists, "py -3.12 harvest_pack.py off"),
    ("GOBBLEGUM test is ON (on=1)", os.path.join(KRONOS, "blackwing_gums", "settings.json"),
     store_on, "py -3 gum_core.py --test off"),
    ("ENEMY MAKER test is ON (on=1)", os.path.join(KRONOS, "blackwing_enemies", "settings.json"),
     store_on, "py -3 enemy_build.py switch off"),
    ("SOUND HOOKS switch is ON (Sound Maker GSC hooks, OFF until tested)",
     os.path.join(KRONOS, "blackwing_sounds", "hooks.json"), store_on, "py -3 sound_maker_core.py hooks off"),
    ("GEO PROBE store switch is ON", os.path.join(KRONOS, "geo_port_probe_cfg", "settings.json"),
     exists, "py -3 geoprobe_switch.py off"),
    ("GEO PROBE Lua trigger is ON", os.path.join(KRONOS, "mods", "blackwing_geo_probe", "lua", "blackwing_geoprobe_on_post.lua"),
     exists, "py -3 geoprobe_switch.py off"),
    ("WEAPON TEST is ON (a gun is given at the next match)", os.path.join(KRONOS, "blackwing_weapontest", "settings.json"),
     store_give, "py -3 weapontest_switch.py off"),
    ("PLAYER BOTS experiment is ON (Bot Brain kind / risky / prep)",
     os.path.join(KRONOS, "blackwing_botbrain_cfg", "settings.json"), bots_cfg_on, "py -3 -I player_bots_switch.py off"),
    ("PLAYER BOTS test_bots is ON (lobby test bots)", os.path.join(PLAYERS, "progression.cfg"),
     cfg_test_bots, "py -3 -I player_bots_switch.py off"),
]
ZIP_BAD = ("blackwing_testmode/", "blackwing_modetest/", "blackwing_selftest/", "blackwing_selftest_on_post.lua",
           "blackwing_perktest/", "blackwing_perktest_on_post.lua", "geo_port_probe_cfg/",
           "blackwing_geoprobe_on_post.lua", "blackwing_ee_cfg/", "blackwing_relics/settings.json",
           "harvest_test_cfg/", "blackwing_harvesttest_on_post.lua", "blackwing_gums/", "blackwing_enemies/", "blackwing_sounds/hooks.json",
           "blackwing_weapontest/", "blackwing_botbrain_cfg/", "blackwing_playerbots/", "geo_imp_cfg/settings.json")

TRUE_VALS = ("1", "true", "1.0", "on", "yes")
DEBUG_DVAR = re.compile(r"(?i)^(bw_\w*(dbg|debug|test)\w*|geo_\w+_(selftest|tour)|test_bots)$")
TEST_DEFINE = re.compile(r"(?m)^\s*#define\s+(ANY_TEST\w*|\w*_TEST\w*|\w*_DEBUG\w*)\s+([^\s/]+)")
BO3_ANY_DIR = os.path.join(os.path.expanduser("~"), "Desktop", "zm_battlefront_outbreak", "zm_battlefront_outbreak",
                           "companion_mod", "zm_outbreak_menu", "scripts", "zm")
GSC_SRC_DIRS = [os.path.join(KRONOS, "mods", "blackwing_menu", d) for d in ("gsc_src", "scripts")]


def _on(v):
    return str(v).strip().lower() in TRUE_VALS


def import_test_warnings(kronos=None):
    """12-01: import packs left in SELF-TEST or TOUR (map_import bundle_stores / map_pick): geo_*_cfg stores."""
    out = []
    root = kronos or KRONOS
    for sp in sorted(glob.glob(os.path.join(root, "geo_*_cfg", "settings.json"))):
        try:
            d = json.load(open(sp, encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        vals = d.get("values") or {} if isinstance(d, dict) else {}
        on = sorted(k for k, v in vals.items() if (k in ("selftest", "tour") or k.endswith(("_selftest", "_tour")))
                    and _on(v))
        if on:
            out.append("WARNING: IMPORT SELF-TEST / TOUR is ON: %s [%s]  (fix: py -3.12 map_pick.py pick none, "
                       "and set the *_tour values to 0)" % (sp, ", ".join(on)))
    return out


def debug_dvar_warnings(kronos=None, players=None):
    """12-01: bw_* debug / test dvars left on, in any Kronos store's "dvars" or in players\\*.cfg."""
    out = []
    root = kronos or KRONOS
    for sp in sorted(glob.glob(os.path.join(root, "*", "settings.json"))):
        try:
            d = json.load(open(sp, encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        dv = d.get("dvars") if isinstance(d, dict) else None
        for k, v in (dv.items() if isinstance(dv, dict) else []):
            if DEBUG_DVAR.match(str(k)) and _on(v):
                out.append("WARNING: DEBUG DVAR is ON: %s = %s in %s  (fix: set it to 0 / remove it)" % (k, v, sp))
    for cp in sorted(glob.glob(os.path.join(players or PLAYERS, "*.cfg"))):
        try:
            lines = open(cp, encoding="utf-8", errors="replace").read().splitlines()
        except OSError:
            continue
        for n, line in enumerate(lines, 1):
            f = line.split()
            if f[:1] in (["seta"], ["set"], ["sets"]) and len(f) >= 3:
                f = f[1:]
            if len(f) >= 2 and f[0] != "test_bots" and DEBUG_DVAR.match(f[0]) and _on(f[1].strip('"')):
                out.append("WARNING: DEBUG DVAR is ON: %s %s in %s line %d  (fix: set it to 0)" % (f[0], f[1], cp, n))
    return out


def define_warnings(dirs=None, zip_names_texts=None):
    """12-01: '#define ANY_TEST 1' style test builds (BO3 rule: ANY_TEST must be 0 for upload) in GSC sources."""
    out = []
    for d in (dirs if dirs is not None else GSC_SRC_DIRS + [BO3_ANY_DIR]):
        for p in sorted(glob.glob(os.path.join(d, "**", "*.gs[ch]"), recursive=True)):
            try:
                text = open(p, encoding="utf-8", errors="replace").read()
            except OSError:
                continue
            for m in TEST_DEFINE.finditer(text):
                if m.group(2) not in ("0", "0.0", "false", "\"\"", "\"0\""):
                    out.append("WARNING: TEST DEFINE is ON: #define %s %s in %s  (fix: set it to 0 and rebuild)"
                               % (m.group(1), m.group(2), p))
    for name, text in (zip_names_texts or []):
        for m in TEST_DEFINE.finditer(text):
            if m.group(2) not in ("0", "0.0", "false", "\"\"", "\"0\""):
                out.append("WARNING: TEST DEFINE is ON inside the release zip: #define %s %s in %s"
                           % (m.group(1), m.group(2), name))
    return out


def gsc_slot_warnings():
    """GSC 64 LIMIT (11-29): Kronos keeps at most 64 custom scripts per match and silently drops the rest.
    Red when more than 60 would load, or when the blackwing_menu bundles are older than their sources."""
    out = []
    try:
        import gsc_bundle
    except Exception as e:  # noqa: BLE001
        return ["WARNING: GSC slot count not checked (tools\\gsc_bundle.py: %s)" % e]
    sr = gsc_bundle.slot_report()
    if sr["count"] > gsc_bundle.SLOT_WARN:
        lost = ", ".join("%s\\%s" % (s, f) for s, f, _p in sr["dropped"]) or "none yet"
        out.append("WARNING: %d custom GSC scripts would load (Kronos cap %d, red above %d; blackwing_menu %d). "
                   "NOT loaded: %s  (fix: py -3 -I gsc_bundle.py install / park test mods / mods.json)"
                   % (sr["count"], sr["cap"], sr["warn"], sr["menu"], lost))
    for w in gsc_bundle.stale():
        out.append("WARNING: GSC bundles stale: %s  (fix: py -3 -I gsc_bundle.py install)" % w)
    return out


def gsc_pool_warnings():
    """GSC BYTE POOL (12-01): Kronos places every custom script into one 4 MB region per match and silently skips what
    does not fit ("gsc: X does not fit"); the imported-maps bundle starved the menu / perks / forge. tools\\gsc_pool_check.py
    predicts placed / refused in load order from the installed mods (read only)."""
    try:
        import gsc_pool_check
    except Exception as e:  # noqa: BLE001
        return ["WARNING: GSC byte pool not checked (tools\\gsc_pool_check.py: %s)" % e]
    return gsc_pool_check.warnings()


def main():
    warns = []
    for what, path, how, fix in CHECKS:
        on, extra = how(path)
        if on:
            warns.append("WARNING: %s: %s%s  (fix: %s)" % (what, path, extra, fix))
    warns += gsc_slot_warnings()
    warns += gsc_pool_warnings()
    warns += import_test_warnings()
    warns += debug_dvar_warnings()
    warns += define_warnings()
    if os.path.isfile(ZIP):
        gsc_texts = []
        try:
            with zipfile.ZipFile(ZIP) as z:
                names = [n.replace("\\", "/") for n in z.namelist()]
                for n in z.namelist():
                    if n.lower().endswith((".gsc", ".gsh", ".csc")):
                        gsc_texts.append((n, z.read(n)[:4 << 20].decode("utf-8", "replace")))
        except (OSError, zipfile.BadZipFile) as e:
            names = []
            warns.append("WARNING: cannot read %s: %s" % (ZIP, e))
        warns += define_warnings([], gsc_texts)
        for n in names:
            low = n.lower()
            if any(b.lower() in low for b in ZIP_BAD):
                warns.append("WARNING: test switch file inside the release zip: %s" % n)
            elif "/compiled/" in low and low.endswith(".gscc"):
                warns.append("WARNING: compiled .gscc inside the release zip: %s" % n)
    if warns:
        print("RELEASE CHECK: %d warning(s)" % len(warns))
        for w in warns:
            print("  " + w)
        return 1
    print("RELEASE CHECK: clean (no test mode / self-test / perk / mode / relic / EE / harvest / gum / enemy / geo probe / "
          "weapon test / player bots / import self-test+tour switches, debug dvars or test defines on; zip has none of them)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
