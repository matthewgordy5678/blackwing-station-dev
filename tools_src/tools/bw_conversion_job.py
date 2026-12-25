#!/usr/bin/env python3
"""bw_conversion_job -- the ONE job architecture shared by every Blackwing conversion engine.

Purpose: stop the project growing a sixth conversion engine. Any engine (map, weapon, character, prop)
can describe its work with this module so that jobs, caches, checkpoints, stage results and reports
mean the same thing everywhere and cannot contaminate each other.

This module is deliberately **dependency-free** (stdlib only), **read-only** (it computes identities and
validates contracts; it never converts, writes to a game tree, or launches anything), and **safe to copy**
into any engine's folder. It defines:

  * asset types and their INPUT CONTRACTS          (what each converter can actually consume)
  * source-format detection                         (magic bytes, not extensions)
  * asset-type detection                            (evidence-based, conservative)
  * job identity + cache identity                   (source hash + tool hashes + asset type + config)
  * stage result schema                             (one vocabulary for every stage)
  * checkpoint shape with resumable, recoverable stages

It does NOT contain an authorization decision. `execution_authorized` is not something this module can
set, read as true, or route around; see AUTHORIZATION_POLICY_PROPOSAL.md. Nothing here can cause a build.

    py -3.12 -I -B bw_conversion_job.py contracts
    py -3.12 -I -B bw_conversion_job.py detect <path>
    py -3.12 -I -B bw_conversion_job.py selftest
"""
from __future__ import annotations

import hashlib
import json
import os
import struct
import sys

SCHEMA_JOB = "blackwing.conversion_job/1"
SCHEMA_CACHE = "blackwing.conversion_cache_identity/1"
SCHEMA_STAGE = "blackwing.conversion_stage/1"
SCHEMA_CHECKPOINT = "blackwing.conversion_checkpoint/3"
SCHEMA_CONTRACTS = "blackwing.input_contracts/1"

VERSION = "1.0"

# --------------------------------------------------------------------------- asset types
ASSET_TYPES = ("map", "weapon", "character", "prop")

# The stage vocabulary every engine uses. An engine may run a subset; it may not rename a status.
STAGE_STATUSES = (
    "executed",     # the stage ran; its outputs are on disk
    "cached",       # an identical (stage, input, config, asset_type, tools) result was reused
    "planned",      # an offline PLAN was produced; nothing compiled or loaded
    "gapped",       # a finding about the source that blocks a later step; recorded, not invented
    "delegated",    # this lane belongs to another engine; nothing here ran
    "blocked",      # an authorization gate refused; nothing ran
    "unavailable",  # a required module could not be imported here
    "failed",       # the stage raised; failure class + repair recorded
    "skipped",      # explicitly not applicable to this input
)
# Only these may be cached: they are deterministic functions of (input, config, tools).
CACHEABLE = ("executed", "planned", "gapped", "skipped")
# These stop a run: continuing would produce evidence about a state that does not exist.
STOPPING = ("blocked", "failed")

LEVELS = {
    "executed": "offline_executed", "cached": "offline_cached", "planned": "offline_plan_only",
    "gapped": "recipe_gap_recorded", "delegated": "owned_by_another_engine",
    "blocked": "blocked_by_authorization", "unavailable": "module_unavailable",
    "failed": "failed", "skipped": "not_applicable",
}

# --------------------------------------------------------------------------- input contracts
# What each asset type's converter can consume DIRECTLY. `accepts` is a set of source SHAPES (see
# detect_shape), never a bare file extension: a .cast file and a CAST folder are different shapes.
INPUT_CONTRACTS = {
    "map": {
        "owner_engine": "tools/bw_uce.py",
        "accepts": ("bo3_map_export",),
        "required": ("export_dir", "map_name"),
        "produced": ("recipe.json", "solid.json", "data.gsc", "collision/mod.ff"),
        "note": "bw_uce reads the owner's BO3 export folder; it does not take a single model file.",
    },
    "weapon": {
        "owner_engine": "tools/bo3_gun_to_ff.py",
        "accepts": ("cast_folder",),
        "required": ("src", "folder", "model", "out"),
        "produced": ("gun.cast", "materials.json", "kmod_<folder>.ff"),
        "note": "a CAST folder is gun.json + gun.cast + materials.json; a bare .cast is not one.",
    },
    "character": {
        "owner_engine": "tools/own_character.py",
        "accepts": ("hero_name",),
        "required": ("what",),
        "produced": ("character.cast", "textures/", "kmod_<folder>.ff"),
        "note": "the converter takes a roster hero name; the roster reads that hero's own source.",
    },
    "prop": {
        "owner_engine": "tools/custom_ff_core.py",
        "accepts": ("bw_bundle",),
        "required": ("src", "folder"),
        "produced": ("bw_models.json", "materials.json", "kmod_<folder>.ff"),
        "note": "props go through the generic model bundle path; no per-prop converter exists.",
    },
}

# --------------------------------------------------------------------------- format detection
# (magic prefix, format id). Ordered: the first match wins. Nothing is guessed from an extension.
MAGIC = (
    (b"cast", "cast"),
    (b"SEModel", "semodel"),
    (b"SEAnim", "seanim"),
    (b"glTF", "glb"),
    (b"*LZ4*", "xmodel_bin"),
    (b"PK\x03\x04", "zip"),
    (b"\x89PNG\r\n\x1a\n", "png"),
    (b"OggS", "ogg"),
    (b"RIFF", "wav_or_riff"),
    (b"DDS ", "dds"),
    (b"IWffs", "ff"),
)

TEXT_FORMATS = {
    ".gsc": "gsc", ".csc": "gsc", ".json": "json", ".map_ents": "map_ents",
    ".map": "radiant_map", ".mtl": "mtl", ".obj": "obj",
}


def detect_format(path):
    """-> (format_id, evidence). Reads 8 bytes. Never trusts the extension."""
    try:
        with open(path, "rb") as f:
            head = f.read(12)
    except OSError as exc:
        return "unreadable", {"kind": "oserror", "error": str(exc)[:200]}
    for sig, fmt in MAGIC:
        if head.startswith(sig):
            return fmt, {"kind": "magic", "magic": sig.decode("latin-1")}
    ext = os.path.splitext(path)[1].lower()
    if ext in TEXT_FORMATS:
        # Text formats have no universal magic; the extension is the only evidence and is recorded as such.
        return TEXT_FORMATS[ext], {"kind": "extension_only", "extension": ext}
    return "unknown", {"kind": "no_match", "head_hex": head.hex()}


def detect_shape(path, fmt=None):
    """The SHAPE a converter would be handed -- the thing input contracts are written against."""
    fmt = fmt or detect_format(path)[0]
    if fmt == "cast":
        base = os.path.dirname(path)
        return "cast_folder" if os.path.isfile(os.path.join(base, "gun.json")) else "cast_file"
    if fmt == "glb":
        return "glb"
    if fmt in ("semodel", "xmodel_bin"):
        return "model_file"
    if fmt == "seanim":
        return "anim_file"
    if fmt in ("png", "dds"):
        return "image"
    return fmt


# --------------------------------------------------------------------------- asset-type detection
SKINNED_HINT_BONES = 12


def detect_asset_type(path, fmt=None, facts=None):
    """Evidence-based asset-type guess. -> {"asset_type", "confidence", "evidence", "alternatives"}

    Conservative by design: a wrong asset type silently changes every later decision (converter,
    dependency classes, fidelity categories), so an ambiguous answer is reported as ambiguous rather
    than guessed.
    """
    facts = facts or {}
    fmt = fmt or detect_format(path)[0]
    ev = []
    alt = []

    base = os.path.basename(path).lower()
    parent = os.path.basename(os.path.dirname(path)).lower()
    if base == "gun.json" or os.path.isfile(os.path.join(os.path.dirname(path), "gun.json")):
        ev.append({"kind": "gun_json_beside_source", "weight": "strong"})
        return {"asset_type": "weapon", "confidence": "high", "evidence": ev,
                "alternatives": []}
    if base.endswith("map_ents") or parent.endswith("_export") and base.endswith(".ents"):
        return {"asset_type": "map", "confidence": "high",
                "evidence": [{"kind": "map_ents"}], "alternatives": []}

    bones = facts.get("bones") or 0
    meshes = facts.get("meshes") or 0
    names = " ".join(facts.get("material_names") or []).lower()
    if bones >= SKINNED_HINT_BONES:
        ev.append({"kind": "skeleton", "bones": bones, "threshold": SKINNED_HINT_BONES})
        alt.append("prop")
        return {"asset_type": "character", "confidence": "medium", "evidence": ev,
                "alternatives": alt}
    if "viewhands" in base or "hands" in base or base.startswith("c_zom"):
        ev.append({"kind": "hands_name_pattern", "name": base})
        return {"asset_type": "character", "confidence": "medium", "evidence": ev,
                "alternatives": ["weapon"]}
    if meshes and bones < SKINNED_HINT_BONES:
        ev.append({"kind": "rigid_mesh", "meshes": meshes, "bones": bones})
        return {"asset_type": "prop", "confidence": "medium", "evidence": ev,
                "alternatives": ["weapon"]}
    return {"asset_type": "unknown", "confidence": "none",
            "evidence": [{"kind": "insufficient", "format": fmt}], "alternatives": []}


def validate_input(asset_type, path, fmt=None, facts=None):
    """Does this source satisfy that asset type's input contract? -> {ok, shape, missing, reason}"""
    contract = INPUT_CONTRACTS.get(asset_type)
    if not contract:
        return {"ok": False, "asset_type": asset_type, "reason": "no contract for this asset type",
                "known": list(INPUT_CONTRACTS)}
    shape = detect_shape(path, fmt)
    ok = shape in contract["accepts"]
    return {"ok": ok, "asset_type": asset_type, "shape": shape,
            "accepts": list(contract["accepts"]), "owner_engine": contract["owner_engine"],
            "required": list(contract["required"]),
            "reason": None if ok else
            ("%s converter (%s) takes %s; this source is %s"
             % (asset_type, contract["owner_engine"], "/".join(contract["accepts"]), shape))}


# --------------------------------------------------------------------------- hashing
def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_json(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True,
                                     separators=(",", ":")).encode("utf-8")).hexdigest()


def tool_hashes(tools_dir, names):
    """{module: sha256 or None} for the code that will run. Identity is worthless without this:
    a cache hit produced by different code is not the same computation."""
    out = {}
    for n in names:
        p = os.path.join(tools_dir, n if n.endswith(".py") else n + ".py")
        try:
            out[n] = sha256_file(p) if os.path.isfile(p) else None
        except OSError:
            out[n] = None
    return out


# --------------------------------------------------------------------------- identity
def cache_identity(source_sha256, asset_type, config_hash, tools):
    """The ONE cache identity. Two computations are interchangeable only if all of this matches.

    asset_type is included because it changes what a stage MEANS (the same GLB through the weapon and
    map lanes produces different recipes and different fidelity categories) -- excluding it is how
    caches contaminate each other. tool hashes are included because a stage is code, not data.
    """
    if asset_type not in ASSET_TYPES:
        raise ValueError("asset_type %r is not one of %s" % (asset_type, list(ASSET_TYPES)))
    return {"schema": SCHEMA_CACHE, "source_sha256": source_sha256, "asset_type": asset_type,
            "config_hash": config_hash, "tools": dict(sorted(tools.items()))}


def cache_key(stage, input_hash, identity):
    return sha256_json({"stage": stage, "input_hash": input_hash, "identity": identity,
                        "schema": SCHEMA_CACHE})


def job_id(source_sha256, asset_type, config_hash):
    """Deterministic: the same asset, type and config is the same job. A name is a label, not identity."""
    return "%s_%s" % (asset_type, sha256_json(
        {"source": source_sha256, "type": asset_type, "config": config_hash})[:16])


# --------------------------------------------------------------------------- stage result
def stage_result(stage, status, **kw):
    """One vocabulary for every stage of every engine. Refuses unknown statuses."""
    if status not in STAGE_STATUSES:
        raise ValueError("status %r not in %s" % (status, list(STAGE_STATUSES)))
    rec = {"schema": SCHEMA_STAGE, "stage": stage, "status": status,
           "level": LEVELS[status], "cacheable": status in CACHEABLE}
    rec.update(kw)
    return rec


def is_terminal(status):
    return status in STOPPING


# --------------------------------------------------------------------------- checkpoint
def new_checkpoint(job_id_, source, source_sha256, asset_type, config):
    return {"schema": SCHEMA_CHECKPOINT, "job_id": job_id_, "source": source,
            "source_sha256": source_sha256, "asset_type": asset_type, "config": config,
            "identity": None, "stages": {}, "recovery": []}


def checkpoint_can_resume(cp, stage, key):
    """A stage is reusable if it finished at the SAME key. 'unavailable' is never reusable: a module
    missing on the last run must be re-probed, not remembered as missing."""
    rec = (cp.get("stages") or {}).get(stage) or {}
    return rec.get("status") in CACHEABLE and rec.get("key") == key


def record_stage(cp, rec, key):
    cp.setdefault("stages", {})[rec["stage"]] = {
        "stage": rec["stage"], "status": rec["status"], "key": key,
        "at": rec.get("at"), "item": rec.get("item"), "title": rec.get("title")}
    return cp


def record_recovery(cp, stage, failure, action):
    """Failed-stage recovery is an explicit, recorded act -- never a silent retry."""
    cp.setdefault("recovery", []).append(
        {"stage": stage, "failure": failure, "action": action, "at": _now()})
    return cp


def _now():
    import time
    return time.strftime("%Y-%m-%dT%H:%M:%S")


# --------------------------------------------------------------------------- report
def report(job, stages, stopped_at=None, owner_decision=None, extra=None):
    counts = {}
    for s in stages:
        counts[s["status"]] = counts.get(s["status"], 0) + 1
    doc = {"schema": SCHEMA_JOB, "architecture_version": VERSION,
           "job_id": job["job_id"], "source": job["source"],
           "source_sha256": job["source_sha256"], "asset_type": job["asset_type"],
           "identity": job.get("identity"), "generated": _now(),
           "stopped_at": stopped_at, "stages": stages, "counts": counts,
           "owner_decision": owner_decision,
           "compiled_bo7_package": False, "execution_authorized": False, "live_verified": False,
           "note": ("Evidence only. Nothing was compiled, installed or loaded in BO7. "
                    "compiled_bo7_package stays false until a linker run is authorized and verified.")}
    if extra:
        doc.update(extra)
    return doc


# --------------------------------------------------------------------------- selftest
def _selftest():
    fails = []

    def check(name, got, want):
        ok = got == want
        print("  %-52s %-28s %s" % (name, got, "ok" if ok else "FAIL (want %s)" % (want,)))
        if not ok:
            fails.append(name)

    print("contracts")
    check("four asset types", sorted(INPUT_CONTRACTS), sorted(ASSET_TYPES))
    for t in ASSET_TYPES:
        check("%s has an owner engine" % t, bool(INPUT_CONTRACTS[t]["owner_engine"]), True)
        check("%s accepts a non-empty shape set" % t, bool(INPUT_CONTRACTS[t]["accepts"]), True)

    print("identity")
    h = {"a": "1" * 64}
    i_w = cache_identity("d" * 64, "weapon", "c" * 64, h)
    i_c = cache_identity("d" * 64, "character", "c" * 64, h)
    check("same input, different asset type -> different cache key",
          cache_key("s", "i", i_w) != cache_key("s", "i", i_c), True)
    i_w2 = cache_identity("d" * 64, "weapon", "c" * 64, {"a": "2" * 64})
    check("different tool hash -> different cache key",
          cache_key("s", "i", i_w) != cache_key("s", "i", i_w2), True)
    check("key order of tools does not matter",
          cache_key("s", "i", cache_identity("d" * 64, "weapon", "c" * 64,
                                             {"b": "2" * 64, "a": "1" * 64}))
          == cache_key("s", "i", cache_identity("d" * 64, "weapon", "c" * 64,
                                                {"a": "1" * 64, "b": "2" * 64})), True)
    try:
        cache_identity("d" * 64, "banana", "c" * 64, h)
        check("unknown asset type refused", False, True)
    except ValueError:
        check("unknown asset type refused", True, True)

    print("stage vocabulary")
    check("nine statuses", len(STAGE_STATUSES), 9)
    check("blocked is terminal", is_terminal("blocked"), True)
    check("executed is not terminal", is_terminal("executed"), False)
    try:
        stage_result("x", "made_up")
        check("unknown status refused", False, True)
    except ValueError:
        check("unknown status refused", True, True)
    check("every level labelled", all(s in LEVELS for s in STAGE_STATUSES), True)

    print("checkpoint")
    cp = new_checkpoint("j", "src", "d" * 64, "weapon", {})
    check("cannot resume a stage that never ran", checkpoint_can_resume(cp, "a", "k"), False)
    record_stage(cp, {"stage": "a", "status": "executed", "at": "t"}, "k")
    check("can resume at the same key", checkpoint_can_resume(cp, "a", "k"), True)
    check("cannot resume at a different key", checkpoint_can_resume(cp, "a", "other"), False)
    record_stage(cp, {"stage": "b", "status": "unavailable", "at": "t"}, "k")
    check("unavailable is re-probed, not resumed", checkpoint_can_resume(cp, "b", "k"), False)

    print("input contracts")
    v = validate_input("map", "whatever.glb", "glb")
    check("map does not accept a bare glb", v["ok"], False)
    v = validate_input("nonsense", "x", "glb")
    check("unknown asset type fails closed", v["ok"], False)

    print("report")
    doc = report({"job_id": "j", "source": "s", "source_sha256": "d" * 64,
                  "asset_type": "weapon"}, [stage_result("a", "executed")])
    check("never claims a compiled package", doc["compiled_bo7_package"], False)
    check("never claims authorization", doc["execution_authorized"], False)
    check("counts computed", doc["counts"], {"executed": 1})

    print()
    if fails:
        print("FAIL: %d" % len(fails))
        return 1
    print("PASS: the shared job architecture is self-consistent")
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] == "selftest":
        return _selftest()
    if argv[0] == "contracts":
        print(json.dumps({"schema": SCHEMA_CONTRACTS, "asset_types": list(ASSET_TYPES),
                          "contracts": INPUT_CONTRACTS, "statuses": list(STAGE_STATUSES)},
                         indent=1))
        return 0
    if argv[0] == "detect" and len(argv) > 1:
        p = argv[1]
        fmt, fev = detect_format(p)
        shape = detect_shape(p, fmt)
        row = {"path": p, "format": fmt, "format_evidence": fev, "shape": shape}
        if os.path.isfile(p):
            row["source_sha256"] = sha256_file(p)
        print(json.dumps(row, indent=1))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
