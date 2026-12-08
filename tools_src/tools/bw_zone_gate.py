"""ZONE-NAME-GATE-301 (Claude 4, 2026-12-07): no mod.ff goes into a BO7 mods folder unless it passes the game's zone
checks for that folder.

BO7 (Stock Mod Zones) loads cod25/kronos/mods/<folder>/mod.ff as zone `kmod_<folder>`. A mod.ff built or renamed for
another name fails those checks and is not served, so the map loses that zone (hand install of 236: coll_new11 into
bw_own_theater_coll2d, which broke Kino's floor). custom_ff_core.install() already refused that; this module gives every
other install path the same fail-closed check, using custom_ff_core.check_zone_file unchanged.

Python:  import bw_zone_gate as ZG
         ZG.require(path_to_mod_ff, target_folder)       raises ZoneGateRefused on any failure (also: unreadable / missing)
         ZG.require_dir(src_dir, target_folder)          same for <src_dir>/mod.ff; a folder without mod.ff is not a zone, passes
Shell:   py -3.12 tools\\bw_zone_gate.py <mod.ff> <target folder>
         exit 0 = PASS, 3 = REFUSED (reason printed), 2 = usage. PowerShell installers: run it and stop unless $LASTEXITCODE -eq 0.
Read-only: never writes anything.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)


class ZoneGateRefused(RuntimeError):
    pass


def zone_for(folder):
    folder = os.path.basename(str(folder).rstrip("/\\"))
    if not folder:
        raise ZoneGateRefused("no target folder name")
    return "kmod_" + folder


def check(mod_ff, folder):
    """-> dict(ok, zone, internal, failed): never raises for a bad file"""
    zone = zone_for(folder)
    try:
        import custom_ff_core as C
        ok, checks, inner = C.check_zone_file(mod_ff, zone)
        return {"ok": bool(ok), "zone": zone, "internal": inner, "failed": sorted(k for k, v in checks.items() if not v)}
    except Exception as e:  # noqa: BLE001 - missing / unreadable / not a zone = refuse
        return {"ok": False, "zone": zone, "internal": None, "failed": ["unreadable: %s: %s" % (type(e).__name__, e)]}


def require(mod_ff, folder):
    r = check(mod_ff, folder)
    if not r["ok"]:
        raise ZoneGateRefused("REFUSED: %s is not a valid %s (inside: %s; failed: %s). Rename/rebuild it for this folder "
                              "(custom_ff_core rename) instead of installing it." % (mod_ff, r["zone"], r["internal"],
                                                                                      ", ".join(r["failed"])))
    return r


def require_dir(src_dir, folder=None):
    """gate a whole mod folder before it is copied to mods/<folder> (default: its own name)"""
    ff = os.path.join(src_dir, "mod.ff")
    if not os.path.isfile(ff):
        return None
    return require(ff, folder or src_dir)


def main(argv=None):
    a = sys.argv[1:] if argv is None else argv
    if len(a) != 2:
        print(__doc__)
        return 2
    r = check(a[0], a[1])
    print(json.dumps(r))
    if not r["ok"]:
        print("REFUSED: %s is not a valid %s; do not install it" % (a[0], r["zone"]), file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
