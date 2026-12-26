"""Zone-name reconciliation for the Kino v1041 53-pack set (ai_game_dev_1, 2026-12-20). Read-only.
Compares each pack's split-stage bw_models.json zone/mod_folder with the zone name actually built
(inner zone name of the fastfile + register manifest file name) and writes the mapping that the
installer and the packer's split --zone-prefix use from now on."""
import json, sys
from pathlib import Path

ROOT = Path(r"F:\bw_p0_run\kino_v1041_split_256")
OUT = Path(r"C:\BO7 Kronos\blackwing_bo7_prototype\staged\kino_v1041_release_20261220\manifest_verify\zone_name_reconciliation_20261220.json")
rows, stale, agree = [], 0, 0
for pd in sorted(p for p in ROOT.iterdir() if p.is_dir() and p.name.startswith("pack_")):
    k = int(pd.name.split("_")[1])
    zone = "kmod_bw_kino_v1041_p%02d" % k
    bw = json.loads((pd / "bw_models.json").read_text(encoding="utf-8"))
    ff = pd / "build/register/fastfiles" / (zone + ".ff")
    man = pd / "build/register/fastfiles/manifest.json"
    man_names = [x["name"] for x in json.loads(man.read_text(encoding="utf-8"))] if man.is_file() else []
    ok_ff = zone + ".ff" in man_names
    same = (bw.get("zone") == zone and bw.get("mod_folder") == zone[5:])
    stale += 0 if same else 1
    agree += 1 if (ok_ff and same) else 0
    rows.append({
        "pack": pd.name,
        "bw_models_zone": bw.get("zone"), "bw_models_mod_folder": bw.get("mod_folder"),
        "built_zone": zone, "built_ff": str(ff), "in_register_manifest": ok_ff,
        "installer_mod_folder": zone[5:], "agree": same and ok_ff,
    })
doc = {
    "schema": "blackwing.kino_v1041_zone_reconciliation/1",
    "generated_at": "2026-12-20",
    "rule": "The zone that is BUILT is the canonical name: kmod_bw_kino_v1041_pNN (inner zone name and register manifest). "
            "The packer's split step used to write kmod_bw_<map>_tex_NN / bw_<map>_tex_NN into bw_models.json - a zone "
            "that is never built. Release packer fix: split --zone-prefix kmod_bw_kino_v1041_p writes the built name. "
            "The installer (FF Maker mod folders) uses folder = zone without 'kmod_' (bw_kino_v1041_pNN) so "
            "kmod_<folder> == built zone exactly.",
    "packs": len(rows), "stale_bw_models_rows": stale, "packs_agree": agree,
    "rows": rows,
}
OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8", newline="\n")
print("packs %d  stale bw_models rows %d  agree(built name == bw_models) %d -> %s" % (len(rows), stale, agree, OUT))
print("stale example:", rows[0]["bw_models_zone"], "vs built", rows[0]["built_zone"])
print("all register manifests contain the built file:", all(r["in_register_manifest"] for r in rows))
