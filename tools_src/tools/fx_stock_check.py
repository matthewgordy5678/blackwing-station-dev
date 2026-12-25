"""Blackwing STOCK FX CHECK (Operation Blackwing - visual effects, Claude 1, 12-06).

Checks every BO7 effect name our GSC uses (loadfxasset / loadfx "...") against the BO7 Zombies FX list
(Utilites BO7_Assets_FX.md, names from each map's fastfile) and says on which maps it is loaded. An effect name that
is not loaded on a map can stop the calling thread there (see bo3_weapons_to_bo7_template.gsc note), so a name only
counts as COMPATIBLE when it is in the "Every Zombies map" section, or MAP-ONLY with its map list.
Also lists stock-BO7 CANDIDATES for the original-effect priorities (Ray Gun, Blundergat, M1911, teleporters, PaP,
zombies) by keyword. Candidates are names only: what they look like in-game is not proven until seen live.
Read only. No install, no game launch, no native writer.

    py -3.12 tools/fx_stock_check.py            -> data/fx/bo7_stock_fx_match.json + .md
"""
import json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DB = r"E:\Blackwing_Temp\community_packs_20261206\extracted\Utilites\BO7_Assets_FX.md"
SCAN = [os.path.join(ROOT, "tools"), r"C:\BO7 Kronos\cod25\kronos\mods", r"D:\zm_bo7_staging\mods"]
OUT = os.path.join(ROOT, "data", "fx")
NAME_RE = re.compile(r'loadfx(?:asset)?\s*\(\s*(?:#)?"([A-Za-z0-9_/\.]+)"')
EVERY = "Every Zombies map"
PRIORITY = {  # BO3 original effect -> keyword patterns for a stock BO7 stand-in (approximation, never "original")
    "ray_gun_projectile_impact": [r"raygun", r"ray_gun"],
    "ray_gun_mk2": [r"raygun_mk2", r"mk2"],
    "blundergat_acidgat": [r"mantis.*(acid|proj|impact)", r"acid", r"blunder"],
    "m1911_muzzle_pap": [r"muzzle.*pist", r"pi_.*flash", r"pistol.*muzzle"],
    "teleporter": [r"teleport", r"portal"],
    "pack_a_punch": [r"pack_?a_?punch", r"\bpap\b", r"_pap_", r"pap_"],
    "zombie_eyes_spawn_death": [r"zombie.*eye", r"zmb.*eye", r"spawn.*(ground|dirt)", r"zombie.*(death|gib)"],
    "powerup_glow": [r"powerup_glow"],
    "perk_machine_light": [r"perk.*(light|glow)", r"(light|glow).*perk"],
    "mystery_box": [r"mystery_?box", r"magicbox", r"magic_box"],
}


def parse_db(path=DB):
    maps, cur, inblock = {}, None, False
    for line in open(path, encoding="utf-8"):
        line = line.rstrip("\n")
        if line.startswith("## "):
            cur = line[3:].strip()
            if cur == "Contents":
                cur = None
            continue
        if line.startswith("```"):
            inblock = not inblock
            continue
        if inblock and cur and line.strip():
            maps.setdefault(line.strip().lower(), []).append(cur)
    return maps


def used_names(roots=SCAN):
    used = {}
    for root in roots:
        if not os.path.isdir(root):
            continue
        for dp, _dn, fns in os.walk(root):
            if "__pycache__" in dp or "tests" in dp.split(os.sep):
                continue
            for fn in fns:
                if not fn.endswith((".gsc", ".py", ".csc")) or fn == "fx_stock_check.py":
                    continue
                p = os.path.join(dp, fn)
                try:
                    txt = open(p, encoding="utf-8", errors="replace").read()
                except OSError:
                    continue
                for m in NAME_RE.finditer(txt):
                    used.setdefault(m.group(1).lower(), set()).add(p)
    return used


def verdict(where):
    if not where:
        return "NOT-IN-ZM-FX-LIST"
    return "COMPATIBLE-ALL-ZM" if EVERY in where else "MAP-ONLY"


def check(db, used):
    rows = []
    for n, files in sorted(used.items()):
        where = db.get(n, [])
        rows.append({"fx": n, "verdict": verdict(where), "maps": where, "used_in": sorted(files)})
    cands = {}
    for k, pats in PRIORITY.items():
        hit = [n for n in db if any(re.search(p, n) for p in pats)]
        hit.sort(key=lambda n: (EVERY not in db[n], n))
        cands[k] = [{"fx": n, "verdict": verdict(db[n]), "maps": db[n]} for n in hit[:25]]
        cands[k + "_total"] = len(hit)
    return rows, cands


def main(argv):
    db = parse_db()
    rows, cands = check(db, used_names())
    os.makedirs(OUT, exist_ok=True)
    doc = {"db": DB, "db_names": len(db), "used": rows, "candidates": cands,
           "note": "COMPATIBLE = name loaded by BO7 on every ZM map (fastfile list). Visual look not proven live. "
                   "Candidates are stock stand-ins (RECREATED-APPROXIMATION), never original BO3 effects."}
    json.dump(doc, open(os.path.join(OUT, "bo7_stock_fx_match.json"), "w", encoding="utf-8"), indent=1)
    L = ["# Stock BO7 FX check (%d names in the BO7 ZM FX list)" % len(db), "",
         "| fx used by our GSC | verdict | maps | files |", "|---|---|---|---|"]
    for r in rows:
        L.append("| %s | %s | %s | %s |" % (r["fx"], r["verdict"], ", ".join(r["maps"]) or "-",
                                            ", ".join(sorted({os.path.basename(f) for f in r["used_in"]}))))
    L += ["", "## Stock stand-in candidates per original-effect priority (names only; look unproven)", ""]
    for k in PRIORITY:
        L.append("- **%s**: %d match(es); all-ZM: %s" % (k, cands[k + "_total"], ", ".join(
            c["fx"] for c in cands[k] if c["verdict"] == "COMPATIBLE-ALL-ZM")[:600] or "none"))
    open(os.path.join(OUT, "bo7_stock_fx_match.md"), "w", encoding="utf-8").write("\n".join(L) + "\n")
    bad = [r for r in rows if r["verdict"] != "COMPATIBLE-ALL-ZM"]
    print("used %d fx names: %d all-ZM, %d map-only, %d not in the ZM fx list (absence is not proof: core/forge fastfiles are not in that list)" % (
        len(rows), sum(r["verdict"] == "COMPATIBLE-ALL-ZM" for r in rows),
        sum(r["verdict"] == "MAP-ONLY" for r in rows), sum(r["verdict"] == "NOT-IN-ZM-FX-LIST" for r in rows)))
    for r in bad:
        print("  %-60s %s %s" % (r["fx"], r["verdict"], ",".join(r["maps"])))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
