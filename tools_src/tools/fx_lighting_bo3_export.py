r"""fx_lighting_bo3_export.py - Blackwing FX & Lighting exporter for Black Ops III (T7 Mod Tools).

Reads data\map_moods.json and writes Radiant worldspawn/SSI sun notes + .vision presets + zone lines
to D:\zm_bo7_staging\bo3_export\fx_lighting\ (or --out DIR).

UNVERIFIED: BO3 Mod Tools (APE / linker) are not installed on this PC; outputs are generated from
documented T7 formats and require compilation + in-game verification in BO3 Mod Tools.
"""
import argparse
import datetime
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
DATA = os.path.join(REPO, "data")
DEFAULT_OUT = r"D:\zm_bo7_staging\bo3_export\fx_lighting"


def _slug(s):
    return re.sub(r"_+", "_", re.sub(r"[^a-z0-9]+", "_", str(s).lower())).strip("_") or "mood"


def export(out=DEFAULT_OUT, say=print):
    os.makedirs(out, exist_ok=True)
    vis_dir = os.path.join(out, "share", "raw", "vision")
    os.makedirs(vis_dir, exist_ok=True)
    try:
        with open(os.path.join(DATA, "map_moods.json"), encoding="utf-8-sig") as fh:
            moods = json.load(fh)
    except (OSError, ValueError):
        moods = {}
    presets = moods.get("presets") or {}
    zone_lines, ssi_rows = [], []
    for key, p in sorted(presets.items()):
        sk = _slug(key)
        sun = p.get("sun") or [1.0, 0.9, 0.8, 1.0]
        sundir = p.get("sundir") or [45, 180]
        vis_txt = "\n".join([
            'r_glow "1"',
            'r_glowRadius0 "8"',
            'r_glowBloomCutoff "0.65"',
            'r_glowBloomIntensity0 "0.5"',
            'r_filmEnable "1"',
            'r_filmContrast "1.05"',
            'r_filmLightTint "%.3f %.3f %.3f"' % (float(sun[0]), float(sun[1]), float(sun[2])),
        ]) + "\n"
        with open(os.path.join(vis_dir, "bw_%s.vision" % sk), "w", encoding="utf-8") as fh:
            fh.write(vis_txt)
        zone_lines.append("rawfile,vision/bw_%s.vision" % sk)
        ssi_rows.append({
            "preset": key,
            "title": p.get("title", key),
            "suncolor": [float(sun[0]), float(sun[1]), float(sun[2])],
            "sunlight": float(sun[3] if len(sun) > 3 else 1.0),
            "sundirection": [float(sundir[0]), float(sundir[1]), 0.0],
        })
    with open(os.path.join(out, "bo3_ssi_presets.json"), "w", encoding="utf-8") as fh:
        json.dump({"generated": datetime.datetime.now().isoformat(timespec="seconds"), "presets": ssi_rows}, fh, indent=2)
    with open(os.path.join(out, "zone_lines.txt"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(zone_lines) + "\n")
    with open(os.path.join(out, "README.txt"), "w", encoding="utf-8") as fh:
        fh.write(
            "Blackwing FX & Lighting for Black Ops III (T7 Mod Tools)\n"
            "========================================================\n"
            "STATUS: UNVERIFIED (BO3 Mod Tools not installed on this PC)\n\n"
            "Presets exported: %d\n"
            "1. Copy share\\raw\\vision\\bw_*.vision into your BO3 Mod Tools share\\raw\\vision\\ folder.\n"
            "2. Add zone_lines.txt entries to your map's zone_source\\<map>.zone.\n"
            "3. Apply suncolor / sunlight / sundirection values from bo3_ssi_presets.json to your Radiant SSI / worldspawn.\n"
            % len(ssi_rows)
        )
    res = {"ok": True, "game": "bo3", "out": out, "presets": len(ssi_rows),
           "verified": "UNVERIFIED (BO3 Mod Tools not installed on this PC)"}
    say("BO3 fx_lighting -> %s (%d presets)" % (out, len(ssi_rows)))
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description="Export Blackwing FX & Lighting presets for BO3 (T7 Mod Tools)")
    ap.add_argument("--out", default=DEFAULT_OUT)
    a = ap.parse_args(argv)
    export(a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
