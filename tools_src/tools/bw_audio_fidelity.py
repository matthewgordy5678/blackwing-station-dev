#!/usr/bin/env python3
"""Weapon-audio fidelity validator (P4, 2026-12-13) -- metadata first.

Game/decoded audio is PC-only (team rule): this tool never downloads, copies,
redistributes or publishes audio.  It validates a MANIFEST the PC side
produces (hashes + format metadata + DECLARED event/attachment associations)
and, for its own tests, synthetic own-generated WAV files.  It deliberately
does NOT do what Rev42's hub validate_audio_fixture does: no event/mag/reload
classification inferred from substrings of a filename (a hashed identifier
containing "ext" is not an extended magazine; absence of "fast" is not
"stock"), no fake-header acceptance, no silent skipping of non-audio entries,
no animation timing inferred from anything.  Unknown stays unknown (null).

Manifest schema bw_audio_manifest/1:
  {schema, fixture_id, provenance:{kind: pc_metadata|own_synthetic, ref},
   archive:{name, sha256}|null, non_audio_entries:[paths],
   entries:[{original_path, original_id, payload_sha256, bytes,
             format:{container, codec, sample_rate_hz, channels,
                     bits_per_sample, frames, duration_s},   # nulls allowed
             associations:[{event, attachment, reload_group, mag_config,
                            source:"declared", ref}],
             animation_timing: null | {value_s, source:"source_metadata", ref}}]}
"""
from __future__ import annotations
import collections, hashlib, json, re, wave
from pathlib import Path

SCHEMA = "bw_audio_manifest/1"
_SHA = re.compile(r"^[0-9a-f]{64}$")
_FMT = ("container", "codec", "sample_rate_hz", "channels", "bits_per_sample",
        "frames", "duration_s")

class AudioFidelityError(ValueError):
    pass

def _errs(m):
    e = []
    if not isinstance(m, dict) or m.get("schema") != SCHEMA:
        return [f"schema must be {SCHEMA}"]
    prov = m.get("provenance") or {}
    if prov.get("kind") not in ("pc_metadata", "own_synthetic") or not prov.get("ref"):
        e.append("provenance.kind pc_metadata|own_synthetic + ref required")
    arc = m.get("archive")
    if arc is not None and (not arc.get("name") or not _SHA.match(str(arc.get("sha256", "")))):
        e.append("archive needs name + lowercase sha256, or null")
    if not isinstance(m.get("non_audio_entries"), list):
        e.append("non_audio_entries must be listed (never silently skipped)")
    entries = m.get("entries")
    if not isinstance(entries, list) or not entries:
        e.append("entries must be a non-empty list"); return e
    paths = collections.Counter()
    for i, x in enumerate(entries):
        w = f"entries[{i}] {x.get('original_path')!r}"
        for k in ("original_path", "original_id"):
            if not isinstance(x.get(k), str) or not x[k].strip():
                e.append(f"{w}: {k} required, preserved verbatim")
        p = str(x.get("original_path", ""))
        paths[p.casefold()] += 1
        if p.startswith(("/", "\\")) or ".." in Path(p).parts or re.match(r"^[A-Za-z]:", p):
            e.append(f"{w}: path must be relative, no traversal")
        if not _SHA.match(str(x.get("payload_sha256", ""))):
            e.append(f"{w}: payload_sha256 must be 64 lowercase hex")
        if not isinstance(x.get("bytes"), int) or x["bytes"] <= 0:
            e.append(f"{w}: bytes must be a positive int")
        f = x.get("format")
        if not isinstance(f, dict) or set(f) < set(_FMT):
            e.append(f"{w}: format must carry {_FMT} (null when unknown)")
        else:
            for k in ("sample_rate_hz", "channels", "bits_per_sample", "frames"):
                if f[k] is not None and (not isinstance(f[k], int) or f[k] <= 0):
                    e.append(f"{w}: format.{k} positive int or null")
            if f["frames"] and f["sample_rate_hz"] and f["duration_s"] is not None:
                if abs(f["duration_s"] - f["frames"] / f["sample_rate_hz"]) > 1.5 / f["sample_rate_hz"]:
                    e.append(f"{w}: duration_s disagrees with frames/sample_rate_hz")
        if not isinstance(x.get("associations"), list):
            e.append(f"{w}: associations list required ([] = unknown, not a guess)")
        else:
            for a in x["associations"]:
                if a.get("source") != "declared" or not a.get("ref"):
                    e.append(f"{w}: association must be declared with a ref, never filename-inferred")
                if set(a) < {"event", "attachment", "reload_group", "mag_config"}:
                    e.append(f"{w}: association needs event/attachment/reload_group/mag_config (nulls allowed)")
        t = x.get("animation_timing", "missing")
        if t == "missing":
            e.append(f"{w}: animation_timing required (null when unknown)")
        elif t is not None and not (isinstance(t, dict) and t.get("source") == "source_metadata"
                                    and t.get("ref") and isinstance(t.get("value_s"), (int, float))):
            e.append(f"{w}: animation timing only from source_metadata with ref; inference refused")
    for p, n in paths.items():
        if n > 1:
            e.append(f"duplicate original_path (case-insensitive): {p} x{n}")
    return e

def validate_manifest(m):
    errors = _errs(m)
    if errors:
        return {"ok": False, "errors": errors}
    groups = collections.defaultdict(list)
    for x in m["entries"]:
        groups[x["payload_sha256"]].append(x["original_path"])
    dup = {h: sorted(v) for h, v in groups.items() if len(v) > 1}
    return {"ok": True, "errors": [], "fixture_id": m.get("fixture_id"),
            "total_entries": len(m["entries"]), "unique_payloads": len(groups),
            "duplicate_entries_total_minus_unique": len(m["entries"]) - len(groups),
            "duplicate_groups": dup, "duplicate_group_count": len(dup),
            "entries_with_no_declared_association":
                [x["original_path"] for x in m["entries"] if not x["associations"]],
            "unknown_format_fields": {x["original_path"]: [k for k in _FMT if x["format"][k] is None]
                                      for x in m["entries"]
                                      if any(x["format"][k] is None for k in _FMT)},
            "audio_only_claim": "not made here; non_audio_entries is the evidence",
            "complete_weapon_conversion_ready": False,
            "note": "Duplicate payloads are reported, never deduplicated away: each "
                    "identifier and association is preserved."}

def _assoc_key(x):
    return sorted(json.dumps({k: a.get(k) for k in
                              ("event", "attachment", "reload_group", "mag_config")},
                             sort_keys=True) for a in x["associations"])

def compare(source, converted, preserve_payload=True, duration_tolerance_s=0.0):
    """Fidelity of a converted manifest against its source manifest."""
    for label, m in (("source", source), ("converted", converted)):
        v = validate_manifest(m)
        if not v["ok"]:
            return {"ok": False, "errors": [f"{label}: {e}" for e in v["errors"]]}
    S = {x["original_path"]: x for x in source["entries"]}
    C = {x["original_path"]: x for x in converted["entries"]}
    problems = [f"missing in converted: {p}" for p in sorted(set(S) - set(C))]
    problems += [f"extra in converted: {p}" for p in sorted(set(C) - set(S))]
    for p in sorted(set(S) & set(C)):
        s, c = S[p], C[p]
        if s["original_id"] != c["original_id"]:
            problems.append(f"{p}: original_id changed {s['original_id']!r} -> {c['original_id']!r}")
        if _assoc_key(s) != _assoc_key(c):
            problems.append(f"{p}: event/attachment associations changed")
        if s["animation_timing"] != c["animation_timing"]:
            problems.append(f"{p}: animation_timing changed/invented")
        if preserve_payload and s["payload_sha256"] != c["payload_sha256"]:
            problems.append(f"{p}: payload hash changed under preserve_payload")
        for k in ("sample_rate_hz", "channels", "frames"):
            if s["format"][k] is not None and s["format"][k] != c["format"][k]:
                problems.append(f"{p}: format.{k} {s['format'][k]} -> {c['format'][k]}")
        if s["format"]["duration_s"] is not None:
            d = c["format"]["duration_s"]
            if d is None or abs(d - s["format"]["duration_s"]) > duration_tolerance_s:
                problems.append(f"{p}: duration_s {s['format']['duration_s']} -> {d}")
    # Duplicate structure must survive even a transcode: same-payload entries
    # stay same, distinct payloads never collapse into one.
    def partition(D):
        g = collections.defaultdict(set)
        for p, x in D.items():
            if p in set(S) & set(C):
                g[x["payload_sha256"]].add(p)
        return sorted(sorted(v) for v in g.values())
    if partition(S) != partition(C):
        problems.append("duplicate-payload grouping changed (collapse or split)")
    return {"ok": not problems, "problems": problems,
            "checked": len(set(S) & set(C)), "preserve_payload": preserve_payload,
            "heard_in_game": False, "complete_weapon_conversion_ready": False}

def check_expected(m, expected):
    """Compare a manifest against RELAYED expectations; reports, never asserts truth."""
    v = validate_manifest(m)
    if not v["ok"]:
        return v
    got = {"total_entries": v["total_entries"], "unique_payloads": v["unique_payloads"],
           "duplicate_entries_total_minus_unique": v["duplicate_entries_total_minus_unique"],
           "archive_sha256": (m.get("archive") or {}).get("sha256"),
           "sample_rates_hz": sorted({x["format"]["sample_rate_hz"] for x in m["entries"]
                                      if x["format"]["sample_rate_hz"]})}
    return {"ok": all(got.get(k) == val for k, val in expected.items()),
            "got": got, "expected_relayed": expected,
            "mismatches": {k: {"got": got.get(k), "expected": val}
                           for k, val in expected.items() if got.get(k) != val}}

def probe_own_wav(path):
    """Metadata for an OWN synthetic WAV (stdlib wave; real RIFF parse)."""
    p = Path(path); data = p.read_bytes()
    with wave.open(str(p), "rb") as w:
        frames, rate, ch, width = w.getnframes(), w.getframerate(), w.getnchannels(), w.getsampwidth()
        raw = w.readframes(frames)
    if len(raw) != frames * ch * width:
        raise AudioFidelityError(f"{p}: truncated WAV frames")
    return {"payload_sha256": hashlib.sha256(data).hexdigest(),
            "pcm_sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(data),
            "format": {"container": "wav", "codec": "pcm", "sample_rate_hz": rate,
                       "channels": ch, "bits_per_sample": width * 8, "frames": frames,
                       "duration_s": frames / rate}}

def soundalias_coordination(m):
    """For Codex: what a SoundAlias step would need.  No alias is invented."""
    v = validate_manifest(m)
    if not v["ok"]:
        return v
    return {"fixture_id": m.get("fixture_id"), "status": "coordination_only_no_alias_written",
            "per_entry_inputs_available": ["original_id", "original_path", "payload_sha256",
                                           "format", "declared associations"],
            "unknowns_for_codex": [
                "target SoundAlias name/namespace convention and who owns it",
                "sound bank / container route that is supported (Kronos/SMZ), if any",
                "whether hashed original identifiers map to anything on the target, evidenced",
                "volume/pitch/attenuation/loop/randomisation: NOT in this manifest, do not default silently",
                "animation event timing: null unless source_metadata supplies it",
                "duplicate payloads: one bank entry with many aliases, or copies? owner/Codex call",
                "in-game audition gate: Matthew, PC-side, after an authorised route exists"],
            "entries": len(m["entries"]), "unique_payloads": v["unique_payloads"],
            "execution_authorized": False}
