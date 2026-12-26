"""Verify the refreshed Kino v1041 53-pack build hash by hash (ai_game_dev_1, 2026-12-20).

Read-only. For every pack_01..pack_53 under --root:
  casts on disk == stage.json models == checkpoint expected_models == names_registered
  == registration report names (set equality with the stage model names)
  progress.json compiled == total == casts and failed == [] where the fail-closed packer wrote it
  ff on disk re-hashed == checkpoint ff_sha256 and ff_bytes; zone file passes the game's own name checks
  (custom_ff_core.check_zone_file) and its inner name IS kmod_bw_kino_v1041_pNN
Then compares with the Dec 19 manifest (which packs changed: rebuilt packs) and writes a refreshed
manifest + verification report. Exit 0 only when all 53 verify and the model total is 13,564.
"""
import argparse, datetime, hashlib, json, os, sys, time
from pathlib import Path

REPO = Path(r"C:\BO7 Kronos\blackwing_bo7_prototype")
sys.path.insert(0, str(REPO / "tools"))
import custom_ff_core as C  # noqa: E402


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for c in iter(lambda: fh.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=r"F:\bw_p0_run\kino_v1041_split_256")
    ap.add_argument("--old-manifest", default=str(REPO / "data/research/kino_v1041_build_complete_20261219.json"))
    ap.add_argument("--out-dir", default=str(REPO / "staged/kino_v1041_release_20261220/manifest_verify"))
    a = ap.parse_args()
    root = Path(a.root)
    out = Path(a.out_dir); out.mkdir(parents=True, exist_ok=True)
    old = {}
    if os.path.isfile(a.old_manifest):
        for r in json.loads(Path(a.old_manifest).read_text(encoding="utf-8")).get("rows", []):
            old[r["pack"]] = r
    packs = sorted(p for p in root.iterdir() if p.is_dir() and p.name.startswith("pack_"))
    rows, problems, notes = [], [], []
    tot_models = tot_names = tot_places = tot_bytes = 0
    for pd in packs:
        k = int(pd.name.split("_")[1])
        name = "kmod_bw_kino_v1041_p%02d" % k
        probs = []
        st = json.loads((pd / "stage.json").read_text(encoding="utf-8"))
        expect = [m["name"] for m in st["models"]]
        casts = sorted(x[:-5] for x in os.listdir(pd / "casts") if x.endswith(".cast")) if (pd / "casts").is_dir() else []
        placements = len(json.loads((pd / "placements.json").read_text(encoding="utf-8")).get("placements", []))
        ck_p = pd / "build/checkpoint.json"
        ck = json.loads(ck_p.read_text(encoding="utf-8")) if ck_p.is_file() else None
        pr_p = pd / "build/progress.json"
        pr = json.loads(pr_p.read_text(encoding="utf-8")) if pr_p.is_file() else None
        rr_p = pd / "build/register/model-registration-report.json"
        rr = json.loads(rr_p.read_text(encoding="utf-8")) if rr_p.is_file() else None
        reg_names = list(rr.get("names", [])) if rr else []
        ff = pd / "build/register/fastfiles" / (name + ".ff")
        if len(casts) != len(expect):
            probs.append("casts on disk %d != stage models %d" % (len(casts), len(expect)))
        if sorted(casts) != sorted(expect):
            probs.append("cast names != stage model names")
        if ck is None:
            probs.append("no checkpoint.json")
        else:
            # fail-closed checkpoints (Dec 20 rebuilds) carry ok/expected_models/names_registered/failed[];
            # the Dec 19 checkpoints carry status PASS_COMPILE + models_chained/models_failed (pack_01 style)
            # or only names_registered + ff_sha256 (old sequential builder). Accept only a PASS of its own style.
            ck_style = "fail-closed" if "ok" in ck else ("PASS_COMPILE" if ck.get("status") == "PASS_COMPILE" else "legacy")
            if "ok" in ck and ck.get("ok") is not True: probs.append("checkpoint ok=%r" % ck.get("ok"))
            if ck_style == "PASS_COMPILE" and (ck.get("models_failed", 0) != 0 or ck.get("models_chained") != len(expect)):
                probs.append("checkpoint models_chained %r / models_failed %r != %d/0" % (ck.get("models_chained"), ck.get("models_failed"), len(expect)))
            if ck.get("name") != name: probs.append("checkpoint name %r != %r" % (ck.get("name"), name))
            if "expected_models" in ck and ck.get("expected_models") != len(expect):
                probs.append("checkpoint expected_models %r != %d" % (ck.get("expected_models"), len(expect)))
            if ck.get("names_registered") != len(expect): probs.append("checkpoint names_registered %r != %d" % (ck.get("names_registered"), len(expect)))
        if pr is None:
            probs.append("no progress.json")
        else:
            if pr.get("total") != len(expect): probs.append("progress total %r != %d" % (pr.get("total"), len(expect)))
            if pr.get("compiled") != len(expect): probs.append("progress compiled %r != %d" % (pr.get("compiled"), len(expect)))
            if "failed" in pr:
                if pr["failed"]: probs.append("progress failed list not empty: %r" % (pr["failed"][:3],))
            else:
                notes.append("%s: progress.json has no failed[] (built before the fail-closed packer; Dec 19 build)" % pd.name)
        if rr is None:
            probs.append("no model-registration-report.json")
        elif len(reg_names) != len(expect) or set(reg_names) != set(expect):
            probs.append("registered names %d (set-equal=%s) != stage models %d" % (len(reg_names), set(reg_names) == set(expect), len(expect)))
        ff_sha = ff_bytes = inner = None
        if not ff.is_file():
            probs.append("missing %s" % ff)
        else:
            ff_bytes = ff.stat().st_size
            ff_sha = sha(ff)
            if ck is not None:
                if ck.get("ff_sha256") != ff_sha: probs.append("ff sha %s != checkpoint %s" % (ff_sha[:12], str(ck.get("ff_sha256"))[:12]))
                if ck.get("ff_bytes") != ff_bytes: probs.append("ff bytes %d != checkpoint %r" % (ff_bytes, ck.get("ff_bytes")))
            try:
                ok, checks, inner = C.check_zone_file(str(ff), name)
                if not ok: probs.append("zone checks failed: %r" % checks)
                if inner != name: probs.append("inner zone name %r != %r" % (inner, name))
            except Exception as exc:                               # noqa: BLE001
                probs.append("zone check error: %s" % exc)
        oldrow = old.get(pd.name)
        changed = None if oldrow is None else (oldrow.get("sha256") != ff_sha or oldrow.get("names_registered") != len(reg_names))
        rows.append({
            "pack": pd.name, "ff": str(ff), "bytes": ff_bytes, "sha256": ff_sha,
            "names_registered": len(reg_names), "casts": len(casts), "placements": placements,
            "zone": inner, "checkpoint_ok": None if ck is None else ck.get("ok", ck.get("status")),
            "checkpoint_style": None if ck is None else ck_style,
            "checkpoint_generated_at": None if ck is None else ck.get("generated_at"),
            "texture_subs_used": None if ck is None else ck.get("texture_subs_used"),
            "progress_failed_field": (None if pr is None else ("failed" in pr)),
            "changed_from_dec19_manifest": changed,
            "old_sha256": None if oldrow is None else oldrow.get("sha256"),
            "problems": probs,
        })
        tot_models += len(expect); tot_names += len(reg_names); tot_places += placements
        tot_bytes += ff_bytes or 0
        for x in probs:
            problems.append("%s: %s" % (pd.name, x))
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    verified = sum(1 for r in rows if not r["problems"])
    manifest = {
        "schema": "blackwing.kino-v1041-build-complete/1",
        "generated_at": now,
        "candidate": "kino_v1041_matfix+polish",
        "supersedes": "data/research/kino_v1041_build_complete_20261219.json",
        "root": str(root),
        "packs": len(rows), "verified": verified,
        "models": tot_models, "names_registered": tot_names, "placements": tot_places,
        "total_main_ff_bytes": tot_bytes,
        "rows": rows,
    }
    (out / "kino_v1041_build_complete_20261220.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    report = {
        "schema": "blackwing.kino_v1041_manifest_verify/1", "generated_at": now, "root": str(root),
        "packs": len(rows), "verified": verified, "failed": len(rows) - verified,
        "models_total": tot_models, "names_registered_total": tot_names, "placements_total": tot_places,
        "total_main_ff_bytes": tot_bytes,
        "changed_packs": [r["pack"] for r in rows if r.get("changed_from_dec19_manifest")],
        "subs_packs": [r["pack"] for r in rows if r.get("texture_subs_used")],
        "problems": problems, "notes": notes,
        "verdict": "PASS" if (not problems and verified == 53 and tot_names == 13564 and tot_models == 13564) else "FAIL",
    }
    (out / "manifest_verify_20261220.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    print("packs %d  verified %d  failed %d  models %d  names %d  placements %d  ff bytes %d"
          % (len(rows), verified, len(rows) - verified, tot_models, tot_names, tot_places, tot_bytes))
    print("changed vs Dec 19:", ", ".join(report["changed_packs"]))
    print("packs built with texture subs:", ", ".join(report["subs_packs"]))
    for p in problems[:40]:
        print("  PROBLEM", p)
    print("VERDICT:", report["verdict"])
    return 0 if report["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
