"""Real-artifact compiler run (UCIE3, 2026-12-14, rev 2): validate the Giant's hosted collision packages, read-only.

    py -3.15 -B giant_build_validation.py                  canonical Giant floor (bw_own_factory_floor)
    py -3.15 -B giant_build_validation.py --package coll   the older package, for comparison

Packages (copies OUTSIDE cod25 are the inputs; the installed copies are only hashed):
  floor  F:\\Blackwing_Staging\\giant_floor_1214\\bw_own_factory_floor  (Custom FF Maker 2026-12-14, 2,349 boxes)
  coll   F:\\Blackwing_Builds\\bw_own_factory_coll                       (OM-KINO-FLOOR-003, 2026-12-12, 2,365 boxes)
Checks, each by its owner's component (nothing re-implemented):
  * file sha256 == the sha its build record states; installed copy hash compared (read only)
  * container: bo7_ff_writer.verify() (all relations except the RSA signature)
  * zone walk: per tile box decode->encode and table codec decode->encode byte-identical
  * collision contract (Game Dev 1) with the slots read from the tile bytes and mod.json collision_tiles_off
  * reconciliation (giant_collision_reconcile): which solid plan the boxes come from, and the non-plan remainder
  * rollback: verified copies of the installed package folders and mods.json (read only; nothing in cod25 changes)
Writes only evidence/zm_giant[_coll]/ here and the rollback copy under F:\\Blackwing_Backups. Never loads into BO7.
"""
from __future__ import annotations

import argparse
import json
import shutil
import struct
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import bw_compiler_entry as E  # noqa: E402
import giant_collision_reconcile as R  # noqa: E402

COD25 = Path(r"C:\BO7 Kronos\cod25")
MODS = COD25 / "kronos" / "mods"
MODS_JSON = COD25 / "kronos" / "mods.json"
BACKUP_ROOT = Path(r"F:\Blackwing_Backups")
# Host tiles per cell on zm_sat_firefly. Source: bw_own_factory_coll/build_report.json; both packages use the same
# cells and slots, and Game Dev 1's floor checkpoint lists the same two hashes.
HOST_TILE_BY_CELL = {501: "1711024bfaa90e11", 533: "35f4ae9dd6661180"}

PACKAGES = {
    "floor": {"dir": Path(r"F:\Blackwing_Staging\giant_floor_1214\bw_own_factory_floor"), "name": "bw_own_factory_floor",
              "record": "custom_ff_maker.json", "sha_key": "mod_ff_sha256", "out": "zm_giant", "plan": "giant_plan_v2_uce"},
    "coll": {"dir": Path(r"F:\Blackwing_Builds\bw_own_factory_coll"), "name": "bw_own_factory_coll",
             "record": "build_report.json", "sha_key": "sha256", "out": "zm_giant_coll", "plan": "giant_plan_v1_E"},
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def game_running() -> bool:
    """custom_ff_core.game_running(); fails closed (True) if the check itself fails."""
    sys.path.insert(0, str(E.ROOT / "tools"))
    try:
        import custom_ff_core as C
        return bool(C.game_running())
    except Exception:
        return True


def rollback_copy(names, stamp: str) -> dict:
    """Copy the installed package folders + mods.json to F: and verify every file. Read-only on cod25."""
    if game_running():
        raise RuntimeError("BO7 is running (or the check failed); not copying from the install now")
    dest = BACKUP_ROOT / ("ucie3_giant_rollback_" + stamp)
    pairs = {}
    for n in names:
        src = MODS / n
        if not src.is_dir():
            continue
        for f in sorted(p for p in src.rglob("*") if p.is_file()):
            pairs[f] = dest / "mods" / n / f.relative_to(src)
    pairs[MODS_JSON] = dest / "mods.json"
    for src, dst in pairs.items():
        dst.parent.mkdir(parents=True, exist_ok=True)
        if not dst.is_file() or E.sha256_file(dst) != E.sha256_file(src):
            shutil.copy2(src, dst)
        if E.sha256_file(dst) != E.sha256_file(src):
            raise RuntimeError("backup copy differs: %s" % dst)
    return {"dest": dest, "pairs": pairs}


def main(which: str = "floor", rollback: bool = True) -> dict:
    sys.path.insert(0, str(E.ROOT / "tools"))
    sys.path.insert(0, str(E.ROOT / "tools" / "re"))
    sys.path.insert(0, str(E.ROOT / "staged" / "native_mapents_codec_1214"))
    import bo7_collision_boxes as B
    import bo7_map_inspect as I
    import bo7_native_map as N
    import bo7_table_codec as TC
    W = E.canonical_module("ff_writer")
    P = PACKAGES[which]
    build, out = P["dir"], HERE / "evidence" / P["out"]
    out.mkdir(parents=True, exist_ok=True)
    ff = build / "mod.ff"
    record = json.loads((build / P["record"]).read_text(encoding="utf-8"))
    modj = json.loads((build / "mod.json").read_text(encoding="utf-8"))
    rep = {"schema": "blackwing.giant_build_validation/2", "utc": _now(), "package": P["name"], "artifact": str(ff),
           "build_record": P["record"], "problems": []}
    data = ff.read_bytes()
    rep["sha256"] = E.sha256_bytes(data)
    rep["sha256_matches_build_record"] = rep["sha256"] == record.get(P["sha_key"])
    if not rep["sha256_matches_build_record"]:
        rep["problems"].append("mod.ff is not the file its build record describes")
    installed = MODS / P["name"] / "mod.ff"
    rep["installed_copy"] = {"path": str(installed), "present": installed.is_file(),
                             "identical": installed.is_file() and E.sha256_file(installed) == rep["sha256"]}
    try:
        rep["installed_copy"]["enabled_in_mods_json"] = bool(
            (json.loads(MODS_JSON.read_text(encoding="utf-8-sig")).get("enabled") or {}).get(P["name"]))
    except (OSError, ValueError):
        rep["installed_copy"]["enabled_in_mods_json"] = None
    checks, facts = W.verify(data)
    rep["container"] = {"checks": checks, "all_ok": all(checks.values()),
                        "facts": {k: facts.get(k) for k in ("name", "blocks", "compression", "raw_bytes", "blob_bytes", "tafa_ids")}}
    if not rep["container"]["all_ok"]:
        rep["problems"].append("container relations failed")
    raw = N.zone_parts(str(ff), None)[0]
    z = I.Zone(raw, None)
    rows = []
    for t in z.of("collisiontile"):
        tb = bytes(z.b[t["offset"]:t["offset"] + t["size"]])
        row = {"name": "%016x" % t["name"] if isinstance(t["name"], int) else str(t["name"]), "bytes": len(tb),
               "sha256": E.sha256_bytes(tb), "slot": struct.unpack_from("<I", tb, 0x54)[0],
               "cell": struct.unpack_from("<I", tb, 0x38)[0]}
        try:
            defines_base = (struct.unpack_from("<Q", tb, 0x20)[0] == N.BASE_KEY | 1 << 60 and tb[0x80:0x85] == b"base\0")
            ref = tb[:0x20] + struct.pack("<Q", N.BASE_KEY) + tb[0x28:0x80] + tb[0x85:] if defines_base else tb
            v = B.decode(ref)
            back = B.encode(v)
            row["boxes_decode"] = {"ok": True, "bodies": len(v["bodies"]), "tile": v["tile"],
                                   "defines_base_string": defines_base,
                                   "reencode_identical": (N.define_base(back) if defines_base else back) == tb}
        except Exception as exc:
            row["boxes_decode"] = {"ok": False, "error": "%s: %s" % (type(exc).__name__, exc)}
        try:
            d = TC.decode("collisiontile", tb)
            row["table_codec"] = {"ok": True, "reencode_identical": TC.encode(d) == tb}
        except Exception as exc:
            row["table_codec"] = {"ok": False, "error": "%s: %s" % (type(exc).__name__, exc)}
        for k in ("boxes_decode", "table_codec"):
            if not (row[k]["ok"] and row[k].get("reencode_identical")):
                rep["problems"].append("tile %s: %s decode-back not exact" % (row["name"], k))
        rows.append(row)
    rep["tiles"] = rows
    rep["box_total"] = sum((r.get("boxes_decode") or {}).get("bodies", 0) for r in rows)
    contract_tiles = [{"cell_id": r["cell"], "order_in_map": r["slot"],
                       "replaces_host_tile_hash": HOST_TILE_BY_CELL.get(r["cell"])} for r in rows]
    host = (modj.get("zone_maps") or [None])[0]
    coll = E.collision_evidence(out, host, contract_tiles, modj.get("collision_tiles_off") or [])
    rep["collision_contract"] = {k: coll["result"].get(k) for k in ("ok", "host_map", "tile_count", "errors", "live_runtime_proven")}
    if not coll["result"]["ok"]:
        rep["problems"].append("collision contract: %s" % coll["result"]["errors"])
    rep["dependencies"] = {"requires": modj.get("requires"), "zone_load": modj.get("zone_load"), "zone_maps": modj.get("zone_maps"),
                           "host_zone_present_in_cod25": bool(host) and (COD25 / (host + ".ff")).is_file()}
    # which plan the boxes really come from (labels are not trusted)
    rec = R.reconcile(packages={P["name"]: ff})
    pr = rec["packages"][P["name"]]
    rep["reconciliation"] = {"source_plan": pr["source_plan"], "expected_plan": P["plan"],
                             "non_plan_boxes": pr.get("non_plan_boxes"),
                             "vs": {k: {kk: v[kk] for kk in ("plan_rows", "package_boxes_matched", "all_plan_rows_covered")}
                                    for k, v in pr["vs"].items()}}
    if pr["source_plan"] != P["plan"]:
        rep["problems"].append("boxes come from %s, expected %s" % (pr["source_plan"], P["plan"]))
    label = str(modj.get("name", "")).lower()     # the name only: a description may mention Kino to explain itself
    kino_hits = (pr["vs"].get("kino_plan_E") or {}).get("package_boxes_matched", 0)
    rep["label_check"] = {"mod_json_name": modj.get("name"), "says_kino": "kino" in label,
                          "boxes_from_kino_plan": kino_hits, "source_plan": pr["source_plan"]}
    rep["label_check"]["label_wrong"] = rep["label_check"]["says_kino"] and kino_hits == 0 and \
        bool(pr["source_plan"] and pr["source_plan"].startswith("giant_"))
    rep["components_used"] = {Path(m.__file__).name: E.sha256_file(Path(m.__file__)) for m in (B, I, N, TC, W, R)}
    rep["components_used"]["bw_native_collision_contract.py"] = E.sha256_file(E.CANONICAL_MODULES["collision"])
    rep["route"] = "hosted on Ashes (zm_sat_firefly) via Stock Mod Zones per_map; NOT a self-hosted native Giant"
    rep["ok"] = not rep["problems"]
    rep["boundary"] = "offline validation of an existing build; never loaded by BO7 in this run; no gameplay or FPS claim"
    evidence = {
        "schema": "blackwing.candidate_evidence/1", "map_id": "zm_giant", "synthetic": False, "generated_utc": _now(),
        "compiler_registry_sha256": E.registry_sha256(),
        "note": "real artifact, partial evidence: collision-only hosted package; no CAST geometry validation or gameplay "
                "integration exists for it, so the candidate is expected to be BLOCKED on those",
    }
    if rollback:
        rb = rollback_copy([PACKAGES["floor"]["name"], PACKAGES["coll"]["name"]], datetime.now().strftime("%Y%m%d"))
        evidence["rollback"] = E.rollback_evidence(out, {str(k): v for k, v in rb["pairs"].items()})["spec"]
        rep["rollback_dest"] = str(rb["dest"])
    vspec = E.write_json_artifact(out, "giant_build_validation.json", rep)
    plan_path = R.PLANS[P["plan"]]
    inv = E.source_inventory(out, "zm_giant", [p for p in (plan_path, E.ROOT / "data" / "recipes" / "zm_factory.json") if p.is_file()])
    manifest = E.write_json_artifact(out, "compiled_manifest.json", {
        "map_id": "zm_giant", "source_map": "zm_factory", "package": P["name"], "source_plan": pr["source_plan"],
        "derived_from": "zone walk of mod.ff (not the build record)",
        "collision": {"host_map": host, "tile_count": len(rows), "boxes": rep["box_total"]}})
    copy = out / ("kmod_%s.ff" % P["name"])
    if not copy.is_file() or E.sha256_file(copy) != rep["sha256"]:
        E._atomic_write(copy, data)
    assert E.sha256_file(copy) == rep["sha256"]
    evidence.update({"compiled_map": E.file_spec(out, copy), "compiled_map_manifest": manifest,
                     "collision": coll["spec"], "source_inventory": inv["spec"], "build_validation": vspec})
    (out / "candidate_evidence.json").write_text(json.dumps(evidence, indent=1), encoding="utf-8")
    verdict = E.evaluate(evidence, out, "zm_giant")
    stages = E.stage_report(evidence, out, "zm_giant", verdict=verdict)
    E.write_json_artifact(out, "verdict.json", {"verdict": {k: verdict[k] for k in
                          ("levels", "blockers", "notify_owner_for_gameplay_test", "notify_blocked_by", "container")},
                          "stages": stages["stages"]})
    return {"package": P["name"], "validation_ok": rep["ok"], "problems": rep["problems"], "box_total": rep["box_total"],
            "installed_copy": rep["installed_copy"], "reconciliation": rep["reconciliation"], "label_check": rep["label_check"],
            "contract": rep["collision_contract"], "levels": verdict["levels"], "blockers": verdict["blockers"],
            "notify": verdict["notify_owner_for_gameplay_test"], "rollback": rep.get("rollback_dest"),
            "stages": {s["stage"]: s["state"] for s in stages["stages"]}}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--package", choices=sorted(PACKAGES), default="floor")
    ap.add_argument("--no-rollback", action="store_true")
    a = ap.parse_args()
    print(json.dumps(main(a.package, rollback=not a.no_rollback), indent=1, default=str))
