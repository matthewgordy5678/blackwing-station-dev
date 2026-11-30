"""Blackwing BO7 release check: run BEFORE building / uploading a release zip.

    py -3 release_check.py

Warns about test-only switches that must not be on (or shipped) in a release:
  - TEST MODE store file   kronos\\blackwing_testmode\\settings.json      (god mode + 500k points; testmode_switch.py off)
  - self-test switch files kronos\\blackwing_selftest\\settings.json and
                           kronos\\mods\\blackwing_menu\\lua\\blackwing_selftest_on_post.lua   (selftest_switch.py off)
  - perk test switch files kronos\\blackwing_perktest\\settings.json and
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
  - any of the above (or a .gscc in a scripts\\compiled folder) inside <publish>\\blackwing_menu_mod.zip
Exit code: 0 = clean, 1 = at least one warning.
"""
import json
import os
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


CHECKS = [  # what, path, how to read it, fix
    ("TEST MODE is ON (god mode + lots of points)", os.path.join(KRONOS, "blackwing_testmode", "settings.json"),
     exists, "py -3 testmode_switch.py off"),
    ("SELF-TEST store switch is ON", os.path.join(KRONOS, "blackwing_selftest", "settings.json"),
     exists, "py -3 selftest_switch.py off"),
    ("SELF-TEST Lua trigger is ON", os.path.join(MOD_LUA, "blackwing_selftest_on_post.lua"),
     exists, "py -3 selftest_switch.py off"),
    ("PERK TEST store switch is ON", os.path.join(KRONOS, "blackwing_perktest", "settings.json"),
     exists, "py -3 perktest_switch.py off"),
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
]
ZIP_BAD = ("blackwing_testmode/", "blackwing_modetest/", "blackwing_selftest/", "blackwing_selftest_on_post.lua",
           "blackwing_perktest/", "blackwing_perktest_on_post.lua", "geo_port_probe_cfg/",
           "blackwing_geoprobe_on_post.lua", "blackwing_ee_cfg/", "blackwing_relics/settings.json",
           "harvest_test_cfg/", "blackwing_harvesttest_on_post.lua", "blackwing_gums/", "blackwing_enemies/", "blackwing_sounds/hooks.json")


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


def main():
    warns = []
    for what, path, how, fix in CHECKS:
        on, extra = how(path)
        if on:
            warns.append("WARNING: %s: %s%s  (fix: %s)" % (what, path, extra, fix))
    warns += gsc_slot_warnings()
    if os.path.isfile(ZIP):
        try:
            with zipfile.ZipFile(ZIP) as z:
                names = [n.replace("\\", "/") for n in z.namelist()]
        except (OSError, zipfile.BadZipFile) as e:
            names = []
            warns.append("WARNING: cannot read %s: %s" % (ZIP, e))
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
    print("RELEASE CHECK: clean (no test mode / self-test / perk / mode / relic / EE / harvest / gum / enemy / geo probe switches on, "
          "zip has none of them)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
