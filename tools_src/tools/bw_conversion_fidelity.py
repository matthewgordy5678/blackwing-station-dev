#!/usr/bin/env python3
"""Machine-readable Blackwing conversion-fidelity report: schema constants,
fail-closed validator, preflight checklist, inventory diff, material-
substitution ledger, skeleton/package gates, evidence states, external
validator hooks, and a stdlib-only CLI.

This module operates only on JSON metadata supplied by a converter. It reads
no game assets, launches nothing, converts nothing, and never upgrades
evidence. Unknown is not a pass. A declared loss can never be "exact"; an
opaque fallback is never equivalent to transparency or emissive; structural
skeleton invalidity cannot be waived by a ledger entry.

Report (``bw_conversion_fidelity/1``; full JSON Schema beside this file)::

  {"schema":"bw_conversion_fidelity/1","run_id":"...","stage":"preflight|converted|packaged",
   "provenance":"verified|relayed|synthetic",
   "subject":{"id":"...","kind":"maps|characters|..."},
   "converter":{"name":"...","source_hash":"..."},
   "evidence":{"state":"research|implemented|offline|integrated|pc|gameplay|production",
               "tester":null,"date":null,"build_hash":null,"artifacts":[]},
   "categories":{<all 11>:{"applicable":bool,"reason":"required if not applicable",
                           "empty_reason":"required if applicable but no source items"}},
   "preflight":{"checked_before_start":true,"discovery_complete":true,
                "checked_categories":[...],
                "dependencies":[{"id":"...","category":"textures","required":true,
                                  "status":"found|missing|ambiguous|unknown",
                                  "resolved_ref":"metadata ref/hash, not asset bytes"}]},
   "source_inventory":[{"id":"...","category":"materials","hash":"...",
                        "properties":{"alpha":"blend","emissive":true},"metrics":{"triangles":10}}],
   "output_inventory":[{"id":"...","source_id":"...|null","category":"materials",
                        "properties":{},"metrics":{},"generated_reason":"if source_id null"}],
   "loss_ledger":[{"asset_id":"...","category":"...","classification":"dropped|substituted|degraded|unsupported|missing|resampled|retargeted","reason":"..."}],
   "material_substitutions":[{"source_id":"...","output_id":"...","reason":"...",
                              "documented_by":"...","source_properties":{},"output_properties":{}}],
   "skeletons":[{"asset_id":"...","required":true,"status":"valid|invalid|missing|unknown",
                 "bones":[{"id":"root","parent":null}],"errors":[]}],
   "package":{"required_files":["manifest.json"],"files":[{"path":"manifest.json","sha256":"<64 hex>"}]},
   "required_validators":["acceptance"],
   "external":{"acceptance_manifest":{},"animation":{"source":{},"converted":{}},
               "geometry":{"before":{},"after":{}}},
   "claimed_classification":"exact|lossy_declared|null"}

CLI:
  bw_conversion_fidelity.py validate report.json [--validator-path DIR ...]
  bw_conversion_fidelity.py preflight report.json
  bw_conversion_fidelity.py schema
Exit 0 = gate passed, 1 = gate failed (report printed as JSON), 2 = bad input.
"""
import argparse, importlib, importlib.util, json, re, sys
from pathlib import Path

SCHEMA = "bw_conversion_fidelity/1"
CATEGORIES = ("maps", "characters", "weapons", "props", "materials", "textures",
              "animations", "sounds", "collision", "navigation", "gameplay_entities")
EVIDENCE_STATES = ("research", "implemented", "offline", "integrated", "pc",
                   "gameplay", "production")
STAGES = ("preflight", "converted", "packaged")
PROVENANCE = ("verified", "relayed", "synthetic")
LOSS_CLASSIFICATIONS = ("dropped", "substituted", "degraded", "unsupported",
                        "missing", "resampled", "retargeted")
TRANSPARENT_ALPHA = {"blend", "transparent", "translucent", "cutout", "mask",
                     "alphatest", "alpha_test", "additive"}
EXTERNAL_VALIDATORS = {"acceptance": "bw_conversion_acceptance",
                       "animation": "bw_animation_preservation",
                       "lossless_geometry": "bw_lossless_geometry"}
_SHA256 = re.compile(r"^[0-9a-fA-F]{64}$")


def _err(errors, code, message, asset_id=None):
    e = {"code": code, "message": message}
    if asset_id is not None:
        e["asset_id"] = asset_id
    errors.append(e)


def _is_num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _index(items, label, errors):
    """Index inventory by id, flagging malformed/duplicate/unknown-category rows."""
    out = {}
    if not isinstance(items, list):
        _err(errors, "bad_inventory", f"{label} must be a list")
        return out
    for it in items:
        if not isinstance(it, dict) or not it.get("id"):
            _err(errors, "bad_inventory_item", f"{label} item without id: {it!r}")
            continue
        if it["id"] in out:
            _err(errors, "duplicate_id", f"{label} duplicate id {it['id']}", it["id"])
            continue
        if it.get("category") not in CATEGORIES:
            _err(errors, "unknown_category",
                 f"{label} {it['id']}: category {it.get('category')!r} not in {list(CATEGORIES)}", it["id"])
        out[it["id"]] = it
    return out


def preflight_checklist(report):
    """Dependency-discovery checklist, evaluated before any conversion starts.

    Returns dict(can_start, errors, warnings, missing, ambiguous, unknown,
    checked_categories). Required missing/ambiguous/unknown, incomplete
    discovery, a check not done before start, or an applicable category that
    was never checked all block the start. Optional gaps only warn.
    """
    errors, warnings = [], []
    r = report if isinstance(report, dict) else {}
    pre = r.get("preflight") if isinstance(r.get("preflight"), dict) else {}
    cats = r.get("categories") if isinstance(r.get("categories"), dict) else {}
    if pre.get("checked_before_start") is not True:
        _err(errors, "preflight_not_before_start",
             "preflight.checked_before_start is not true (dependencies must be discovered before conversion starts)")
    if pre.get("discovery_complete") is not True:
        _err(errors, "discovery_incomplete", "preflight.discovery_complete is not true")
    checked = pre.get("checked_categories") or []
    if not isinstance(checked, list):
        _err(errors, "bad_checked_categories", "preflight.checked_categories must be a list"); checked = []
    for c in CATEGORIES:
        if isinstance(cats.get(c), dict) and cats[c].get("applicable") is True and c not in checked:
            _err(errors, "category_not_checked", f"applicable category {c} not in preflight.checked_categories")
    buckets = {"missing": [], "ambiguous": [], "unknown": []}
    deps = pre.get("dependencies")
    if not isinstance(deps, list):
        _err(errors, "bad_dependencies", "preflight.dependencies must be a list (use [] only if discovery found none)")
        deps = []
    seen = set()
    for d in deps:
        if not isinstance(d, dict) or not d.get("id"):
            _err(errors, "bad_dependency", f"dependency without id: {d!r}"); continue
        if d["id"] in seen:
            _err(errors, "duplicate_dependency", f"duplicate dependency {d['id']}", d["id"])
        seen.add(d["id"])
        if d.get("category") not in CATEGORIES:
            _err(errors, "unknown_category", f"dependency {d['id']}: bad category {d.get('category')!r}", d["id"])
        status, required = d.get("status"), d.get("required") is True
        if status not in ("found", "missing", "ambiguous", "unknown"):
            _err(errors, "bad_dependency_status", f"dependency {d['id']}: status {status!r}", d["id"]); continue
        if status == "found":
            if required and not d.get("resolved_ref"):
                _err(errors, "found_without_ref",
                     f"required dependency {d['id']} claimed found without resolved_ref", d["id"])
            continue
        buckets[status].append(d["id"])
        if required:
            _err(errors, f"{status}_dependency",
                 f"required dependency {d['id']} is {status}; conversion must not start", d["id"])
        else:
            warnings.append(f"optional dependency {d['id']} is {status}")
    return {"can_start": not errors, "errors": errors, "warnings": warnings,
            "missing": sorted(buckets["missing"]), "ambiguous": sorted(buckets["ambiguous"]),
            "unknown": sorted(buckets["unknown"]), "checked_categories": list(checked),
            "dependencies_total": len(deps)}


def inventory_diff(source, output, loss_ledger):
    """Pure source-vs-output diff (dicts keyed by id).

    Returns silent_losses (source ids with no output and no ledger entry),
    declared_absent, unaccounted_outputs, unknown_source_refs, matched.
    Multiple outputs may map to one source (surface splits are legitimate).
    """
    ledger_ids = {e.get("asset_id") for e in loss_ledger if isinstance(e, dict)}
    matched, unaccounted, unknown_refs = {}, [], []
    for oid, o in output.items():
        sid = o.get("source_id")
        if sid is None:
            if not o.get("generated_reason"):
                unaccounted.append(oid)
        elif sid not in source:
            unknown_refs.append(oid)
        else:
            matched.setdefault(sid, []).append(oid)
    absent = [s for s in source if s not in matched]
    return {"matched": {k: sorted(v) for k, v in sorted(matched.items())},
            "silent_losses": sorted(s for s in absent if s not in ledger_ids),
            "declared_absent": sorted(s for s in absent if s in ledger_ids),
            "unaccounted_outputs": sorted(unaccounted),
            "unknown_source_refs": sorted(unknown_refs)}


def _check_skeleton_bones(sk, errors):
    bones = sk.get("bones")
    if bones is None:
        return
    aid = sk.get("asset_id")
    if not isinstance(bones, list) or not bones:
        _err(errors, "invalid_skeleton", f"skeleton {aid}: bones present but empty/not a list", aid); return
    ids = [b.get("id") for b in bones if isinstance(b, dict)]
    if len(ids) != len(bones) or None in ids or len(set(ids)) != len(ids):
        _err(errors, "invalid_skeleton", f"skeleton {aid}: bone ids missing or duplicated", aid); return
    par = {b["id"]: b.get("parent") for b in bones}
    for b in bones:
        if b.get("parent") is not None and b["parent"] not in par:
            _err(errors, "invalid_skeleton", f"skeleton {aid}: bone {b['id']} parent {b['parent']!r} missing", aid)
    for i in par:
        seen, x = set(), i
        while x is not None and x in par:
            if x in seen:
                _err(errors, "invalid_skeleton", f"skeleton {aid}: parent cycle at {i}", aid); break
            seen.add(x); x = par[x]
    for v in sk.get("vertices") or []:
        ws = [x.get("weight") for x in (v.get("influences") or []) if isinstance(x, dict)]
        if not ws or not all(_is_num(w) and w >= 0 for w in ws) or abs(sum(ws) - 1) > 1e-4:
            _err(errors, "invalid_skeleton",
                 f"skeleton {aid}: vertex {v.get('id')} weights missing/negative/unnormalized (zero-sum is not bone 0)", aid)


def _load_validator(name, paths):
    mod_name = EXTERNAL_VALIDATORS[name]
    for d in paths or []:  # explicit path wins, loaded by file (no sys.path/cache surprises)
        f = Path(d) / (mod_name + ".py")
        if f.is_file():
            spec = importlib.util.spec_from_file_location(f"_bw_fidelity_{mod_name}", f)
            mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod); return mod
    try:
        return importlib.import_module(mod_name)
    except ImportError:
        return None

def run_external_validators(report, validator_paths=None):
    """Hook existing validators when importable; absence is reported, not fatal
    here (validate_report makes absence fatal only for required_validators).

    acceptance: bw_conversion_acceptance.check(external.acceptance_manifest)
    animation: bw_animation_preservation.compare(external.animation.source/converted)
    lossless_geometry: bw_lossless_geometry.check_equivalence(external.geometry.before/after)
    A validator with no embedded payload is "no_payload", never a pass.
    """
    ext = report.get("external") if isinstance(report.get("external"), dict) else {}
    results = {}
    for name in EXTERNAL_VALIDATORS:
        mod = _load_validator(name, validator_paths)
        if mod is None:
            results[name] = {"status": "absent", "module": EXTERNAL_VALIDATORS[name]}; continue
        try:
            if name == "acceptance" and isinstance(ext.get("acceptance_manifest"), dict):
                res = mod.check(ext["acceptance_manifest"]); ok = bool(res.get("accepted"))
            elif name == "animation" and isinstance(ext.get("animation"), dict) \
                    and "source" in ext["animation"] and "converted" in ext["animation"]:
                res = mod.compare(ext["animation"]["source"], ext["animation"]["converted"]); ok = bool(res.get("ok"))
            elif name == "lossless_geometry" and isinstance(ext.get("geometry"), dict) \
                    and "before" in ext["geometry"] and "after" in ext["geometry"]:
                res = mod.check_equivalence(ext["geometry"]["before"], ext["geometry"]["after"]); ok = bool(res.get("passed"))
            else:
                results[name] = {"status": "no_payload", "module": EXTERNAL_VALIDATORS[name]}; continue
        except Exception as exc:  # validator refusing malformed payload = failure, not crash
            results[name] = {"status": "failed", "module": EXTERNAL_VALIDATORS[name],
                             "detail": f"{type(exc).__name__}: {exc}"}; continue
        results[name] = {"status": "passed" if ok else "failed",
                         "module": EXTERNAL_VALIDATORS[name], "result": res}
    return results


def validate_report(report, validator_paths=None):
    """Fail-closed validation. Returns a JSON-serializable verdict dict:
    ok, classification (exact|lossy_declared|not_converted|failed), can_start,
    can_package, errors[{code,message,asset_id?}], warnings, silent_losses,
    per-category summary, preflight, external_validators, evidence_state."""
    errors, warnings = [], []
    if not isinstance(report, dict):
        return {"ok": False, "classification": "failed", "can_start": False, "can_package": False,
                "errors": [{"code": "bad_report", "message": "report is not an object"}],
                "warnings": [], "silent_losses": [], "categories": {}}
    r = report
    if r.get("schema") != SCHEMA:
        _err(errors, "bad_schema", f"schema must be {SCHEMA}")
    for k in ("run_id", "stage", "provenance", "subject", "converter", "evidence",
              "categories", "preflight", "source_inventory", "output_inventory",
              "loss_ledger", "material_substitutions", "skeletons", "package"):
        if k not in r:
            _err(errors, "missing_section", f"missing required section: {k}")
    stage = r.get("stage")
    if stage not in STAGES:
        _err(errors, "bad_stage", f"stage must be one of {list(STAGES)}")
    provenance = r.get("provenance")
    if provenance not in PROVENANCE:
        _err(errors, "bad_provenance", f"provenance must be one of {list(PROVENANCE)}")
    if not (r.get("converter") or {}).get("source_hash"):
        _err(errors, "missing_converter_hash", "converter.source_hash missing (cannot tell which code ran)")
    if not (r.get("subject") or {}).get("id"):
        _err(errors, "missing_subject", "subject.id required")

    cats = r.get("categories") if isinstance(r.get("categories"), dict) else {}
    for c in cats:
        if c not in CATEGORIES:
            _err(errors, "unknown_category", f"categories.{c} is not a known category")
    for c in CATEGORIES:
        entry = cats.get(c)
        if not isinstance(entry, dict) or not isinstance(entry.get("applicable"), bool):
            _err(errors, "category_undeclared", f"categories.{c}.applicable (bool) required for all 11 categories")
        elif entry["applicable"] is False and not entry.get("reason"):
            _err(errors, "category_undeclared", f"categories.{c}: not applicable without a reason")

    pre = preflight_checklist(r)
    errors.extend(pre["errors"]); warnings.extend(pre["warnings"])

    source = _index(r.get("source_inventory") or [], "source_inventory", errors)
    output = _index(r.get("output_inventory") or [], "output_inventory", errors)
    ledger = r.get("loss_ledger") if isinstance(r.get("loss_ledger"), list) else []
    if not isinstance(r.get("loss_ledger"), list):
        _err(errors, "bad_loss_ledger", "loss_ledger must be a list")
    ledger_by = {}
    for e in ledger:
        if not isinstance(e, dict) or not e.get("asset_id"):
            _err(errors, "bad_loss_entry", f"loss entry without asset_id: {e!r}"); continue
        aid = e["asset_id"]; ledger_by.setdefault(aid, []).append(e)
        if aid not in source:
            _err(errors, "loss_for_unknown_asset", f"loss ledger references unknown source asset {aid}", aid)
        if e.get("classification") not in LOSS_CLASSIFICATIONS:
            _err(errors, "bad_loss_classification", f"{aid}: classification {e.get('classification')!r}", aid)
        if not e.get("reason"):
            _err(errors, "undocumented_loss", f"{aid}: loss entry without reason", aid)
        if aid in source and e.get("category") not in (None, source[aid].get("category")):
            _err(errors, "loss_category_mismatch", f"{aid}: ledger category != source category", aid)

    for c in CATEGORIES:
        entry = cats.get(c) if isinstance(cats.get(c), dict) else {}
        n = sum(1 for s in source.values() if s.get("category") == c)
        if entry.get("applicable") is True and n == 0 and not entry.get("empty_reason"):
            _err(errors, "applicable_category_empty",
                 f"categories.{c} applicable but source inventory has none and no empty_reason")
        if entry.get("applicable") is False and n:
            _err(errors, "category_contradiction", f"categories.{c} not applicable but {n} source items present")

    diff = inventory_diff(source, output, ledger)
    if stage in ("converted", "packaged"):
        for aid in diff["silent_losses"]:
            _err(errors, "silent_asset_loss",
                 f"{aid} ({source[aid].get('category')}) in source, absent from output, no loss-ledger entry", aid)
        for oid in diff["unaccounted_outputs"]:
            _err(errors, "unaccounted_output", f"output {oid} has no source_id and no generated_reason", oid)
        for oid in diff["unknown_source_refs"]:
            _err(errors, "unknown_source_ref", f"output {oid} source_id {output[oid].get('source_id')!r} not in source", oid)
        for sid, oids in diff["matched"].items():
            for oid in oids:
                if output[oid].get("category") != source[sid].get("category"):
                    _err(errors, "category_mismatch", f"{sid} -> {oid}: category changed", sid)
            # Numeric regressions (triangles, clips, channels, ...) summed over
            # split outputs; a reduction with no ledger entry is silent loss.
            for k, v in (source[sid].get("metrics") or {}).items():
                if not _is_num(v):
                    continue
                vals = [(output[o].get("metrics") or {}).get(k) for o in oids]
                if not all(_is_num(x) for x in vals):
                    if sid not in ledger_by:
                        _err(errors, "silent_degradation", f"{sid}: output metric {k} missing, no ledger entry", sid)
                elif sum(vals) < v and sid not in ledger_by:
                    _err(errors, "silent_degradation",
                         f"{sid}: {k} {v} -> {sum(vals)} with no loss-ledger entry", sid)

    # --- material substitution ledger: opaque != transparency/emissive ---
    subs = r.get("material_substitutions") if isinstance(r.get("material_substitutions"), list) else []
    if not isinstance(r.get("material_substitutions"), list):
        _err(errors, "bad_material_substitutions", "material_substitutions must be a list")
    sub_by = {}
    for s in subs:
        if not isinstance(s, dict) or not s.get("source_id"):
            _err(errors, "bad_substitution", f"substitution without source_id: {s!r}"); continue
        sid = s["source_id"]; sub_by[sid] = s
        if sid not in source:
            _err(errors, "substitution_for_unknown_asset", f"substitution for unknown asset {sid}", sid)
        if not s.get("reason") or not s.get("documented_by"):
            _err(errors, "undocumented_substitution",
                 f"{sid}: substitution requires reason and documented_by", sid)
        if not s.get("output_id"):
            _err(errors, "bad_substitution", f"{sid}: substitution without output_id", sid)
    declared_material_loss = []
    if stage in ("converted", "packaged"):
        for sid, oids in diff["matched"].items():
            if source[sid].get("category") != "materials":
                continue
            sp = source[sid].get("properties") or {}
            for oid in oids:
                op = output[oid].get("properties") or {}
                problems = []
                sa, oa = str(sp.get("alpha") or "").lower(), str(op.get("alpha") or "").lower()
                if sa in TRANSPARENT_ALPHA and oa not in TRANSPARENT_ALPHA:
                    problems.append(f"alpha {sa!r} -> {oa or 'unspecified'!r} (opaque fallback is not transparency)")
                elif sa and oa and sa != oa:
                    problems.append(f"alpha {sa!r} -> {oa!r}")
                if sp.get("emissive") is True and op.get("emissive") is not True:
                    problems.append("emissive true -> not emissive (opaque fallback is not emissive)")
                if sp.get("techset") and op.get("techset") and sp["techset"] != op["techset"]:
                    problems.append(f"techset {sp['techset']!r} -> {op['techset']!r}")
                if not problems:
                    continue
                sub = sub_by.get(sid)
                if sub and sub.get("reason") and sub.get("documented_by"):
                    declared_material_loss.append(sid)
                    warnings.append(f"{sid}: documented material substitution, still a loss: " + "; ".join(problems))
                else:
                    _err(errors, "incorrect_material_substitution",
                         f"{sid} -> {oid}: " + "; ".join(problems) + "; no documented substitution", sid)

    # --- skeletons: invalid/unknown required skeleton is unwaivable ---
    skels = r.get("skeletons") if isinstance(r.get("skeletons"), list) else []
    if not isinstance(r.get("skeletons"), list):
        _err(errors, "bad_skeletons", "skeletons must be a list")
    if stage in ("converted", "packaged") and isinstance(cats.get("characters"), dict) \
            and cats["characters"].get("applicable") is True and not skels:
        _err(errors, "missing_skeleton_evidence", "characters applicable but no skeleton evidence at all")
    for sk in skels:
        if not isinstance(sk, dict) or not sk.get("asset_id"):
            _err(errors, "bad_skeleton", f"skeleton without asset_id: {sk!r}"); continue
        aid, status = sk["asset_id"], sk.get("status")
        if status not in ("valid", "invalid", "missing", "unknown"):
            _err(errors, "bad_skeleton_status", f"skeleton {aid}: status {status!r}", aid)
        elif status != "valid" and sk.get("required") is True:
            _err(errors, "invalid_skeleton",
                 f"required skeleton {aid} is {status}; a ledger entry cannot waive this", aid)
        elif status == "valid" and sk.get("errors"):
            _err(errors, "invalid_skeleton", f"skeleton {aid} claimed valid but carries errors {sk['errors']}", aid)
        _check_skeleton_bones(sk, errors)

    # --- package gate ---
    pkg = r.get("package") if isinstance(r.get("package"), dict) else {}
    required_files = pkg.get("required_files") or []
    files = pkg.get("files") or []
    file_paths = {}
    for f in files if isinstance(files, list) else []:
        if not isinstance(f, dict) or not f.get("path"):
            _err(errors, "bad_package_file", f"package file without path: {f!r}"); continue
        if f["path"] in file_paths:
            _err(errors, "duplicate_package_file", f"duplicate package file {f['path']}")
        file_paths[f["path"]] = f
        if not _SHA256.match(str(f.get("sha256") or "")):
            _err(errors, "bad_package_hash", f"package file {f['path']}: sha256 must be 64 hex chars")
    missing_files = sorted(p for p in required_files if p not in file_paths)
    package_complete = bool(required_files) and not missing_files and bool(file_paths)
    if stage == "packaged":
        if not required_files:
            _err(errors, "incomplete_package", "packaged stage without package.required_files")
        for p in missing_files:
            _err(errors, "incomplete_package", f"required package file missing: {p}")
        if not file_paths:
            _err(errors, "incomplete_package", "packaged stage with no package files")
    elif stage == "converted" and missing_files:
        warnings.append(f"package not yet complete, missing: {missing_files}")

    # --- evidence states ---
    ev = r.get("evidence") if isinstance(r.get("evidence"), dict) else {}
    state = ev.get("state")
    if state not in EVIDENCE_STATES:
        _err(errors, "bad_evidence_state", f"evidence.state must be one of {list(EVIDENCE_STATES)}")
        state_idx = -1
    else:
        state_idx = EVIDENCE_STATES.index(state)
    if provenance in ("synthetic", "relayed") and state_idx > EVIDENCE_STATES.index("offline"):
        _err(errors, "evidence_overclaim",
             f"{provenance} provenance cannot claim {state} (ceiling: offline; relayed/synthetic is not verification)")
    if state_idx >= EVIDENCE_STATES.index("pc"):
        for k in ("tester", "date", "build_hash"):
            if not ev.get(k):
                _err(errors, "evidence_missing", f"{state} evidence without evidence.{k}")
        if not ev.get("artifacts"):
            _err(errors, "evidence_missing", f"{state} evidence without artifacts")
    if state == "production":
        if provenance != "verified":
            _err(errors, "evidence_overclaim", "production requires verified provenance")
        if stage != "packaged" or not package_complete:
            _err(errors, "evidence_overclaim", "production requires a complete packaged stage")
    if state in ("gameplay", "production") and stage == "preflight":
        _err(errors, "evidence_overclaim", f"{state} evidence claimed at preflight stage")

    # --- external validator hooks ---
    external = run_external_validators(r, validator_paths)
    for name in r.get("required_validators") or []:
        if name not in EXTERNAL_VALIDATORS:
            _err(errors, "unknown_validator", f"required validator {name!r} unknown")
        elif external[name]["status"] != "passed":
            _err(errors, "required_validator_not_passed",
                 f"required validator {name} status is {external[name]['status']}, not passed")
    for name, res in external.items():
        if res["status"] == "failed" and name not in (r.get("required_validators") or []):
            _err(errors, "external_validator_failed", f"external validator {name} failed on supplied payload")

    has_loss = bool(ledger or subs or declared_material_loss)
    if state == "production":
        if has_loss:
            _err(errors, "production_loss", "Production requires zero losses and substitutions")
        if not source or set(diff["matched"]) != set(source):
            _err(errors, "production_coverage", "Every original item needs a matching output")
    if r.get("claimed_classification") == "exact" and has_loss:
        _err(errors, "exact_claim_with_loss", "claimed exact but loss/substitution ledger is non-empty")
    if r.get("claimed_classification") not in (None, "exact", "lossy_declared"):
        _err(errors, "bad_claimed_classification", f"claimed_classification {r.get('claimed_classification')!r}")

    summary = {}
    for c in CATEGORIES:
        src_ids = [i for i, s in source.items() if s.get("category") == c]
        summary[c] = {"applicable": (cats.get(c) or {}).get("applicable"),
                      "source": len(src_ids),
                      "matched": sum(1 for i in src_ids if i in diff["matched"]),
                      "declared_absent": sum(1 for i in src_ids if i in diff["declared_absent"]),
                      "silent_losses": sum(1 for i in src_ids if i in diff["silent_losses"]),
                      "ledger_entries": sum(len(ledger_by.get(i, [])) for i in src_ids)}
    classification = ("failed" if errors else "not_converted" if stage == "preflight"
                      else "lossy_declared" if has_loss else "exact")
    return {"ok": not errors, "classification": classification,
            "can_start": pre["can_start"],
            "can_package": not errors and stage in ("converted", "packaged"),
            "package_complete": package_complete, "missing_package_files": missing_files,
            "errors": errors, "warnings": warnings,
            "silent_losses": diff["silent_losses"] if stage in ("converted", "packaged") else [],
            "inventory_diff": diff, "categories": summary, "preflight": pre,
            "external_validators": external, "evidence_state": state,
            "provenance": provenance, "run_id": r.get("run_id"),
            "note": "offline metadata validation only; not PC, gameplay, or production proof"}


def json_schema():
    """Load the JSON Schema shipped beside this module."""
    return json.loads((Path(__file__).with_name("bw_conversion_fidelity.schema.json"))
                      .read_text(encoding="utf-8"))


def main(argv=None):
    ap = argparse.ArgumentParser(description="Blackwing conversion-fidelity report validator (offline, metadata only)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("validate", "preflight"):
        p = sub.add_parser(name); p.add_argument("report")
        p.add_argument("--validator-path", action="append", default=[],
                       help="directory containing bw_conversion_acceptance.py etc. (repeatable)")
    sub.add_parser("schema")
    a = ap.parse_args(argv)
    if a.cmd == "schema":
        print(json.dumps(json_schema(), indent=2)); return 0
    try:
        report = json.loads(Path(a.report).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(json.dumps({"ok": False, "error": f"bad input: {exc}"}, indent=2)); return 2
    if a.cmd == "preflight":
        res = preflight_checklist(report)
        print(json.dumps(res, indent=2)); return 0 if res["can_start"] else 1
    res = validate_report(report, validator_paths=a.validator_path)
    print(json.dumps(res, indent=2, default=str))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
