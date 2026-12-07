"""seanim_reader.py - read-only SEAnim (v1) reader and BO7 reload timing extractor (Claude 2, 2026-12-06).

SEAnim is the open animation export format (DTZxPorter SE formats) used by the Greyhound/GrayWolf
exports under E:\\zm_bo7\\guns\\<gun>_anims\\*.seanim. This module only READS those files:
header, bone names, per-bone key counts and notetracks. It writes nothing into any game or Kronos folder
and does not register or play animations (native BO7 writers stay fail-closed).

Use:
  py -3.12 tools\\seanim_reader.py info <file.seanim>
  py -3.12 tools\\seanim_reader.py reload-windows [--guns E:\\zm_bo7\\guns] [--out data\\research\\...json]

reload-windows reads anims_summary.csv (reload_file / reload_empty_file per gun) and reports, per stock BO7
reload: clip length, the weapon's reload_ms, and the readable notetracks
ik_out_start_left_hand / ik_in_start_left_hand (left hand leaves / returns to the gun = magazine window)
and end. Hashed notetrack names are counted but not resolved.
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import os
import struct
import sys

LOC, ROT, SCALE, NOTE = 1, 2, 4, 64
HAND_OFF = "ik_out_start_left_hand"
HAND_ON = "ik_in_start_left_hand"


class SEAnimError(ValueError):
    pass


def _cstr(b: bytes, o: int):
    e = b.find(b"\0", o)
    if e < 0:
        raise SEAnimError("unterminated string at %d" % o)
    return b[o:e].decode("utf-8", "replace"), e + 1


def read_keys(path: str) -> dict:
    """read() plus the key data: tracks[bone] = {"loc": [(frame, (x,y,z))], "rot": [(frame, (x,y,z,w))],
    "scale": [(frame, (x,y,z))]} for the channels present."""
    r = read(path)
    with open(path, "rb") as fh:
        b = fh.read()
    present, props = b[12], b[13]
    frames, bones = r["frames"], r["bones"]
    fw = "B" if frames <= 0xFF else ("H" if frames <= 0xFFFF else "I")
    fs = struct.calcsize(fw)
    bs = struct.calcsize("B" if bones <= 0xFF else "H")
    fl = "d" if props & 1 else "f"
    fls = struct.calcsize(fl)
    o = 36 + sum(len(n.encode("utf-8")) + 1 for n in r["names"]) + len(r["modifiers"]) * (bs + 1)
    tracks = {}
    for n in r["names"]:
        o += 1
        t = {}
        for bit, comps, label in ((LOC, 3, "loc"), (ROT, 4, "rot"), (SCALE, 3, "scale")):
            if present & bit:
                cnt, = struct.unpack_from("<" + fw, b, o)
                o += fs
                ks = []
                for _ in range(cnt):
                    fr, = struct.unpack_from("<" + fw, b, o)
                    vals = struct.unpack_from("<%d%s" % (comps, fl), b, o + fs)
                    o += fs + comps * fls
                    ks.append((fr, vals))
                t[label] = ks
        tracks[n] = t
    if o != r["parsed_bytes"] - (sum(fs + len(nm.encode("utf-8")) + 1 for _f, nm in r["notes"])):
        raise SEAnimError("key walk desync")
    r["tracks"] = tracks
    return r


def read(path: str) -> dict:
    with open(path, "rb") as fh:
        b = fh.read()
    if len(b) < 36 or b[:6] != b"SEAnim":
        raise SEAnimError("not an SEAnim file: %s" % path)
    try:
        ver, _hsize = struct.unpack_from("<HH", b, 6)
        atype, _aflags, present, props = struct.unpack_from("<BBBB", b, 10)
        fps, frames, bones = struct.unpack_from("<fII", b, 16)
        nmods = b[28]
        notes_n, = struct.unpack_from("<I", b, 32)
        if ver != 1:
            raise SEAnimError("unsupported SEAnim version %d" % ver)
        if fps <= 0:
            raise SEAnimError("invalid frame rate %r" % fps)
        o = 36
        fw = "B" if frames <= 0xFF else ("H" if frames <= 0xFFFF else "I")
        fs = struct.calcsize(fw)
        bw = "B" if bones <= 0xFF else "H"
        bs = struct.calcsize(bw)
        fls = 8 if props & 1 else 4
        names = []
        for _ in range(bones):
            n, o = _cstr(b, o)
            names.append(n)
        mods = {}
        for _ in range(nmods):
            i, = struct.unpack_from("<" + bw, b, o)
            o += bs
            if i >= len(names):
                raise SEAnimError("modifier bone index %d out of range" % i)
            mods[names[i]] = b[o]
            o += 1
        keys = {}
        for n in names:
            o += 1  # per-bone flags
            k = {}
            for bit, comps, label in ((LOC, 3, "loc"), (ROT, 4, "rot"), (SCALE, 3, "scale")):
                if present & bit:
                    cnt, = struct.unpack_from("<" + fw, b, o)
                    o += fs + cnt * (fs + comps * fls)
                    k[label] = cnt
            keys[n] = k
        notes = []
        if present & NOTE:
            for _ in range(notes_n):
                fr, = struct.unpack_from("<" + fw, b, o)
                o += fs
                n, o = _cstr(b, o)
                notes.append((fr, n))
        if o > len(b):
            raise SEAnimError("truncated file")
    except struct.error as e:
        raise SEAnimError("truncated or malformed: %s" % e) from e
    return {"version": ver, "anim_type": atype, "fps": fps, "frames": frames, "bones": bones,
            "names": names, "modifiers": mods, "keys": keys, "notes": notes,
            "parsed_bytes": o, "file_bytes": len(b)}


def note_times(r: dict, name: str) -> list:
    return [round(fr / r["fps"], 3) for fr, n in r["notes"] if n == name]


def reload_windows(guns_dir: str) -> dict:
    summary = os.path.join(guns_dir, "anims_summary.csv")
    out, errors = [], []
    with open(summary, encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    for row in rows:
        for kind, col, ms in (("reload", "reload_file", "reload_ms"), ("reload_empty", "reload_empty_file", "reload_empty_ms")):
            x = (row.get(col) or "").strip()
            base = {"gun": row["gun"], "weapon": row.get("weapon", ""), "kind": kind, "xanim": x}
            if not x:
                out.append(dict(base, status="no_file"))
                continue
            found = glob.glob(os.path.join(guns_dir, row["gun"] + "_anims", "*" + x + ".seanim"))
            if not found:
                out.append(dict(base, status="missing"))
                continue
            try:
                r = read(found[0])
            except SEAnimError as e:
                errors.append({"file": found[0], "error": str(e)})
                out.append(dict(base, status="error"))
                continue
            named = {HAND_OFF, HAND_ON, "end"}
            out.append(dict(base, status="ok", fps=r["fps"], frames=r["frames"],
                            anim_s=round(r["frames"] / r["fps"], 3),
                            weapon_ms=int(float(row.get(ms) or 0)),
                            left_hand_off_s=note_times(r, HAND_OFF), left_hand_on_s=note_times(r, HAND_ON),
                            end_s=note_times(r, "end"), notes=len(r["notes"]),
                            hashed_notes=sum(1 for _f, n in r["notes"] if n not in named and len(n) == 16
                                             and all(c in "0123456789abcdef" for c in n))))
    ok = [e for e in out if e["status"] == "ok"]
    return {"source": guns_dir, "level": "offline, BO7 stock exports; not live evidence",
            "counts": {"entries": len(out), "ok": len(ok), "errors": len(errors),
                       "with_hand_window": sum(1 for e in ok if e["left_hand_off_s"] and e["left_hand_on_s"])},
            "entries": out, "errors": errors}


def _graywolf_exe() -> str:
    try:
        import bw_paths
        p = bw_paths.graywolf()
        if p and os.path.isfile(p):
            return p
    except Exception:
        pass
    for p in (r"C:\Tools\GrayWolf\app\GrayWolf.exe", r"C:\Tools\GrayWolf\GrayWolf.exe"):
        if os.path.isfile(p):
            return p
    return ""


def _bo3_root() -> str:
    try:
        import bw_paths
        return bw_paths.bo3_tools_root() or ""
    except Exception:
        return ""


def bo3_notes(subdirs, cache_dir: str, bo3_root: str = "", graywolf: str = "", limit: int = 0) -> dict:
    """ORIGINAL BO3 Mod Tools anims (xanim_export/**.xanim_bin, read-only) -> .seanim cache via the installed
    GrayWolf `xanimbin-to-seanim` -> frames, fps, bones and named notetracks (sound / rumble / melee / footstep /
    barrier). A conversion is only counted when its output exists and parses here; failures are listed."""
    import subprocess
    root = os.path.join(bo3_root or _bo3_root(), "xanim_export")
    gw = graywolf or _graywolf_exe()
    if not os.path.isdir(root):
        raise SEAnimError("BO3 xanim_export not found: %s" % root)
    if not gw:
        raise SEAnimError("GrayWolf.exe not found (set it in bw_paths)")
    files = []
    for sd in subdirs:
        for dirpath, _d, names in os.walk(os.path.join(root, sd)):
            files += [os.path.join(dirpath, n) for n in names if n.lower().endswith(".xanim_bin")]
    files.sort()
    if limit:
        files = files[:limit]
    entries, failures = [], []
    for f in files:
        rel = os.path.relpath(f, root)
        out = os.path.join(cache_dir, os.path.splitext(rel)[0] + ".seanim")
        if not (os.path.isfile(out) and os.path.getmtime(out) >= os.path.getmtime(f)):
            os.makedirs(os.path.dirname(out), exist_ok=True)
            try:
                subprocess.run([gw, "xanimbin-to-seanim", f, out], capture_output=True, timeout=120)
            except subprocess.TimeoutExpired:
                failures.append({"file": rel, "error": "GrayWolf timeout"})
                continue
        try:
            r = read(out)
        except (OSError, SEAnimError) as e:
            failures.append({"file": rel, "error": str(e)})
            continue
        entries.append({"file": rel.replace("\\", "/"), "frames": r["frames"], "fps": r["fps"],
                        "seconds": round(r["frames"] / r["fps"], 3), "bones": r["bones"],
                        "notes": [[round(fr / r["fps"], 3), n] for fr, n in sorted(r["notes"])]})
    kinds = {}
    for e in entries:
        for _t, n in e["notes"]:
            k = n.split("#", 1)[0] if "#" in n else n
            kinds[k] = kinds.get(k, 0) + 1
    return {"level": "offline; ORIGINAL BO3 Mod Tools anims via GrayWolf xanimbin-to-seanim; not BO7 playback",
            "bo3_root": root, "graywolf": gw, "cache": cache_dir,
            "counts": {"files": len(files), "ok": len(entries), "failed": len(failures),
                       "with_notes": sum(1 for e in entries if e["notes"])},
            "note_kinds": dict(sorted(kinds.items(), key=lambda kv: -kv[1])),
            "entries": entries, "failures": failures}


def _write_json(path: str, data: dict) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1)
    os.replace(tmp, path)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("info")
    i.add_argument("file")
    w = sub.add_parser("reload-windows")
    w.add_argument("--guns", default=r"E:\zm_bo7\guns")
    w.add_argument("--out")
    n = sub.add_parser("bo3-notes")
    n.add_argument("--subdirs", default="ai/zombie,t7_viewmodels,codwaw,black_ops_2",
                   help="comma list under <BO3>/xanim_export")
    n.add_argument("--cache", default=r"E:\Blackwing_Temp\bo3_anim_seanim")
    n.add_argument("--out", required=True)
    n.add_argument("--limit", type=int, default=0)
    a = ap.parse_args(argv)
    if a.cmd == "bo3-notes":
        res = bo3_notes([s.strip() for s in a.subdirs.split(",") if s.strip()], a.cache, limit=a.limit)
        print(json.dumps(res["counts"]))
        _write_json(a.out, res)
        return 0 if res["counts"]["failed"] == 0 else 1
    if a.cmd == "info":
        r = read(a.file)
        print("fps %.1f frames %d bones %d type %d parsed %d/%d B" % (r["fps"], r["frames"], r["bones"], r["anim_type"],
                                                                   r["parsed_bytes"], r["file_bytes"]))
        for fr, n in r["notes"]:
            print("  note %4d %7.3f s  %s" % (fr, fr / r["fps"], n))
        return 0
    res = reload_windows(a.guns)
    print(json.dumps(res["counts"]))
    if a.out:
        _write_json(a.out, res)
    return 0 if res["counts"]["errors"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
