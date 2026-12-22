r"""bo3_anim_sound_sync.py - ORIGINAL BO3 sound events from animation notetracks -> alias -> original audio file (Claude 2, 2026-12-06).

BO3 weapon/zombie animations carry sound notetracks "sndnt#<alias>" at exact frames (e.g. vm_raygun_t7_reload:
sndnt#wpn_ray_reload_open @ frame 13). The zone's sound alias table maps <alias> -> FileSpec + playback settings
(volume, distance, bus, looping, ...). This tool joins the two, so a reload plays the ORIGINAL files at the ORIGINAL
times instead of guessed parts back to back (tools/bo3_gun_sounds.py's "r" files, which stay as they are).

Inputs (all offline exports of the owner's own BO3 made with the installed GrayWolf, read-only):
  audio  : disk-export <zone>.ff --type sound --audio-format flac --sound-aliases on   -> <root>/<zone>/bo3/sounds/{<zone>.csv, all/, en/}
  anims  : disk-export --type anim --anim-format seanim (retail) and xanimbin-to-seanim (Mod Tools)
Outputs: JSON only. Writes nothing into BO3, BO7 or Kronos. Native sound bank writers: none (fail-closed).

  py -3.12 tools\bo3_anim_sound_sync.py anim <clip.seanim> --audio E:\Blackwing_Temp\bo3_audio\full
  py -3.12 tools\bo3_anim_sound_sync.py coverage --audio ... --anims DIR[,DIR] --out report.json [--decode]
"""
from __future__ import annotations

import argparse
import csv
import glob
import hashlib
import json
import os
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import seanim_reader as SA  # noqa: E402

SOUND_PREFIXES = ("sndnt#", "sndnt:", "snd#")
KEEP = ("FileSpec", "Looping", "VolMin", "VolMax", "DistMin", "DistMaxDry", "DistMaxWet", "Bus", "VolumeGroup",
        "PitchMin", "PitchMax", "LimitCount", "LimitType", "Storage", "Template", "PanType", "Secondary", "Subtitle",
        "StopAlias", "Probability", "StartDelay")


LANGS = {"all", "en", "english", "fr", "de", "it", "es", "ru", "pl", "ja", "pt", "ea", "fa"}


def _file_index(audio_root):
    """{relative path without language folder, lower-case, no extension: [absolute paths]} over every exported zone.

    Measured 2026-12-06: zone tables may omit the implicit "all\\" folder (zm_factory: wpn/energy/dg2/...) and
    may reference audio that GrayWolf wrote under ANOTHER zone's export (zm_factory alias -> zm_common file)."""
    idx = {}
    for sounds in glob.glob(os.path.join(audio_root, "*", "bo3", "sounds")):
        for dp, _dn, fns in os.walk(sounds):
            for fn in fns:
                if fn.lower().endswith((".flac", ".wav", ".opus")):
                    rel = os.path.relpath(os.path.join(dp, fn), sounds).replace("\\", "/").lower()
                    parts = rel.split("/")
                    if parts[0] in LANGS:
                        parts = parts[1:]
                    idx.setdefault(os.path.splitext("/".join(parts))[0], []).append(os.path.join(dp, fn))
    return idx


def load_aliases(audio_root):
    """{alias: [row, ...]} from every <zone>/bo3/sounds/<zone>.csv under audio_root. Several rows = random variants."""
    out = {}
    files = _file_index(audio_root)
    for path in sorted(glob.glob(os.path.join(audio_root, "*", "bo3", "sounds", "*.csv"))):
        zone = os.path.splitext(os.path.basename(path))[0]
        sounds_dir = os.path.dirname(path)
        with open(path, encoding="utf-8", errors="replace", newline="") as fh:
            for r in csv.DictReader(fh):
                name = (r.get("Name") or "").strip().lower()
                if not name:
                    continue
                row = {k: r.get(k, "") for k in KEEP}
                row["zone"] = zone
                parts = [x for x in row["FileSpec"].lower().split("\\") if x]
                lang = parts[0] if parts and parts[0] in LANGS else ("all" if parts else "")
                key = os.path.splitext("/".join(parts[1:] if parts and parts[0] in LANGS else parts))[0]
                cands = files.get(key, []) if key else []
                own = [c for c in cands if os.path.normcase(c).startswith(os.path.normcase(sounds_dir))]
                pick = (own or [c for c in cands if (os.sep + lang + os.sep) in c] or cands)
                row["file"] = pick[0] if pick else ""
                row["file_from_zone"] = os.path.basename(os.path.dirname(os.path.dirname(os.path.dirname(row["file"])))) if row["file"] else ""
                row["language"] = lang
                out.setdefault(name, []).append(row)
    return out


def load_modtools_aliases(mt_root, aliases):
    """Add aliases defined ONLY in the Mod Tools' share/raw/sound/aliases/*.csv (FileSpec relative to sound_assets/).
    Retail zone aliases always win; every added row is tagged provenance=modtools_alias_csv with its csv, so a
    community port (e.g. blundergat_sounds.csv -> sound_assets/black_ops_2/...) is never presented as a BO3 retail sound."""
    added = 0
    base = os.path.join(mt_root, "sound_assets")
    for path in sorted(glob.glob(os.path.join(mt_root, "share", "raw", "sound", "aliases", "**", "*.csv"), recursive=True)):
        try:
            fh = open(path, encoding="utf-8", errors="replace", newline="")
        except OSError:
            continue
        with fh:
            for r in csv.DictReader(fh):
                name = (r.get("Name") or "").strip().lower()
                if not name or name.startswith("#") or (name in aliases and aliases[name][0].get("provenance") != "modtools_alias_csv"):
                    continue
                row = {k: (r.get(k) or "") for k in KEEP}
                spec = row["FileSpec"].replace("\\", "/")
                f = os.path.join(base, spec) if spec else ""
                row.update(zone="modtools:" + os.path.relpath(path, mt_root).replace("\\", "/"), language="all",
                           file=f if f and os.path.isfile(f) else "", file_from_zone="", provenance="modtools_alias_csv")
                aliases.setdefault(name, []).append(row)
                added += 1
    return added


def wav_info(path):
    """RIFF/WAVE header facts (PCM or other format tag) + data-chunk size check."""
    r = {"ok": False, "problems": []}
    with open(path, "rb") as fh:
        b = fh.read()
    if b[:4] != b"RIFF" or b[8:12] != b"WAVE":
        r["problems"].append("not a RIFF/WAVE file")
        return r
    o, fmt, data = 12, None, None
    while o + 8 <= len(b):
        cid, sz = b[o:o + 4], struct.unpack_from("<I", b, o + 4)[0]
        if cid == b"fmt ":
            fmt = struct.unpack_from("<HHIIHH", b, o + 8)
        elif cid == b"data":
            data = (o + 8, sz)
        o += 8 + sz + (sz & 1)
    if not fmt or not data:
        r["problems"].append("no fmt/data chunk")
        return r
    tag, ch, rate, _bps_bytes, align, bits = fmt
    if data[0] + data[1] > len(b):
        r["problems"].append("data chunk truncated")
    frames = data[1] // align if align else 0
    r.update(sample_rate=rate, channels=ch, bits=bits, format_tag=tag, samples=frames, bytes=len(b),
             duration_s=round(frames / rate, 4) if rate and frames else None)
    if not frames:
        r["problems"].append("0 samples")
    r["ok"] = not r["problems"]
    return r


def audio_info(path):
    if path and path.lower().endswith(".wav") and os.path.isfile(path):
        return wav_info(path)
    return flac_info(path)


def flac_info(path):
    """Header-level facts of a FLAC (STREAMINFO) + size sanity. decode=True later runs a full ffmpeg decode."""
    r = {"ok": False, "problems": []}
    if not path or not os.path.isfile(path):
        r["problems"].append("missing")
        return r
    size = os.path.getsize(path)
    with open(path, "rb") as fh:
        head = fh.read(42)
    if head[:4] != b"fLaC" or len(head) < 42 or (head[4] & 0x7F) != 0:
        r["problems"].append("not a FLAC (no fLaC + STREAMINFO)")
        return r
    si = head[8:42]
    bits = int.from_bytes(si[10:18], "big")
    rate = bits >> 44
    ch = ((bits >> 41) & 0x7) + 1
    bps = ((bits >> 36) & 0x1F) + 1
    total = bits & ((1 << 36) - 1)
    r.update(sample_rate=rate, channels=ch, bits=bps, samples=total, bytes=size,
             duration_s=round(total / rate, 4) if rate and total else None)
    if not rate:
        r["problems"].append("sample rate 0")
    if not total:
        r["problems"].append("0 samples / unknown length")
    elif size < 64 + total * ch * bps / 8 * 0.02:  # lossless FLAC is never < 2 % of PCM except silence
        r["notes"] = ["very high compression (silence?)"]
    r["ok"] = not r["problems"]
    return r


DECODE_CACHE_PATH = os.environ.get("BW_DECODE_CACHE", r"E:\Blackwing_Temp\bo3_audio_decode_cache.json")
_decode_cache = None
_decode_dirty = 0


def _decode_cache_load():
    global _decode_cache
    if _decode_cache is None:
        try:
            with open(DECODE_CACHE_PATH, encoding="utf-8") as fh:
                _decode_cache = json.load(fh)
        except (OSError, ValueError):
            _decode_cache = {}
    return _decode_cache


def decode_cache_flush():
    global _decode_dirty
    if _decode_cache is None or not _decode_dirty:
        return
    try:
        tmp = DECODE_CACHE_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(_decode_cache, fh)
        os.replace(tmp, DECODE_CACHE_PATH)
        _decode_dirty = 0
    except OSError:
        pass  # a cache that cannot be written only costs a re-decode next time


def decode_check(path, ffmpeg):
    """ffmpeg full decode of one file. Results are cached by (path, size, mtime) in DECODE_CACHE_PATH so an interrupted run
    resumes; an OS failure to START ffmpeg (e.g. WinError 1455, paging file too small) saves the cache and re-raises: it
    says nothing about the file, so it is never recorded as a bad file."""
    global _decode_dirty
    c = _decode_cache_load()
    st = os.stat(path)
    key = "%s|%d|%d" % (os.path.normcase(os.path.abspath(path)), st.st_size, int(st.st_mtime))
    if key in c:
        return tuple(c[key])
    try:
        p = subprocess.run([ffmpeg, "-v", "error", "-i", path, "-f", "null", "-"], capture_output=True, text=True,
                           creationflags=0x08000000 if os.name == "nt" else 0)
    except OSError:
        _decode_dirty += 1
        decode_cache_flush()
        raise
    res = (p.returncode == 0 and not p.stderr.strip(), p.stderr.strip()[:200])
    c[key] = list(res)
    _decode_dirty += 1
    if _decode_dirty >= 200:
        decode_cache_flush()
    return res


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _anim_head(path):
    if path.lower().endswith(".cast"):
        import cast_reader as CR
        a = CR.read_anim_keys(path)
        return {"fps": a["fps"], "frames": a["frames"], "notes": a["notes"]}
    return SA.read(path)


def anim_events(seanim_path, aliases, ffmpeg=None):
    r = _anim_head(seanim_path)
    fps = r["fps"] or 30.0
    ev = {"clip": os.path.splitext(os.path.basename(seanim_path))[0], "fps": fps, "frames": r["frames"],
          "duration_s": round(r["frames"] / fps, 4), "sound_events": [], "other_notes": 0}
    for frame, note in r["notes"]:
        low = note.lower()
        pre = next((p for p in SOUND_PREFIXES if low.startswith(p)), None)
        if not pre:
            ev["other_notes"] += 1
            continue
        alias = low[len(pre):]
        rows = aliases.get(alias, [])
        e = {"t": round(frame / fps, 4), "frame": frame, "alias": alias, "variants": len(rows)}
        if not rows:
            e["status"] = "alias_not_found"
        else:
            files = []
            for row in rows:
                fi = audio_info(row["file"]) if row["file"] else {"ok": False, "problems": ["alias has no FileSpec"]}
                if fi["ok"] and ffmpeg:
                    ok, err = decode_check(row["file"], ffmpeg)
                    fi["decoded"] = ok
                    if not ok:
                        fi["ok"] = False
                        fi["problems"].append("decode: " + err)
                files.append({"filespec": row["FileSpec"], "zone": row["zone"], "language": row["language"],
                              "looping": row["Looping"], "vol": [row["VolMin"], row["VolMax"]],
                              "dist": [row["DistMin"], row["DistMaxDry"]], "bus": row["Bus"], "ok": fi["ok"],
                              "duration_s": fi.get("duration_s"), "sample_rate": fi.get("sample_rate"),
                              "channels": fi.get("channels"), "problems": fi["problems"],
                              "provenance": row.get("provenance", "retail_zone")})
            e["files"] = files
            e["status"] = "ok" if all(f["ok"] for f in files) else ("partial" if any(f["ok"] for f in files) else "files_bad")
        ev["sound_events"].append(e)
    ev["sound_events"].sort(key=lambda e: (e["frame"], e["alias"]))
    return ev


def index_anims(dirs):
    idx = {}
    for d in dirs:
        for ext in ("*.seanim", "*.cast"):  # SEAnim first: an existing .seanim wins over a .cast of the same clip
            for p in glob.glob(os.path.join(d, "**", ext), recursive=True):
                idx.setdefault(os.path.splitext(os.path.basename(p))[0].lower(), p)
    return idx


def gun_clips(prefix, idx, kinds=("reload", "reload_empty", "first_raise", "pullout", "putaway", "fire", "ads_fire")):
    """Viewmodel clips of one gun: vm_<prefix>_<kind> (retail) or viewmodel_<prefix>_<kind> (BO2/Mod Tools)."""
    out = {}
    for k in kinds:
        for cand in ("vm_%s_%s" % (prefix, k), "viewmodel_%s_%s" % (prefix, k)):
            if cand in idx:
                out[k] = idx[cand]
                break
    return out


def coverage(audio_root, anim_dirs, guns, ffmpeg=None, modtools=None):
    aliases = load_aliases(audio_root)
    mt_added = load_modtools_aliases(modtools, aliases) if modtools else 0
    idx = index_anims(anim_dirs)
    rows, totals = [], {"guns": 0, "with_reload_clip": 0, "with_sound_events": 0, "all_events_ok": 0,
                        "events": 0, "events_ok": 0, "alias_not_found": 0, "files_bad": 0, "events_ok_retail": 0,
                        "events_ok_modtools_only": 0}
    for gun, prefix in guns.items():
        clips = gun_clips(prefix, idx)
        g = {"gun": gun, "prefix": prefix, "clips": {}}
        for kind, path in clips.items():
            g["clips"][kind] = anim_events(path, aliases, ffmpeg)
        evs = [e for c in g["clips"].values() for e in c["sound_events"]]
        g["events"] = len(evs)
        g["events_ok"] = sum(e["status"] == "ok" for e in evs)
        g["missing_aliases"] = sorted({e["alias"] for e in evs if e["status"] == "alias_not_found"})
        has_reload = "reload" in clips or "reload_empty" in clips
        g["status"] = ("no_reload_clip" if not has_reload else "no_sound_notetracks" if not evs
                       else "complete" if g["events_ok"] == len(evs) else "incomplete")
        totals["guns"] += 1
        totals["with_reload_clip"] += has_reload
        totals["with_sound_events"] += bool(evs)
        totals["all_events_ok"] += g["status"] == "complete"
        totals["events"] += len(evs)
        totals["events_ok"] += g["events_ok"]
        totals["alias_not_found"] += sum(e["status"] == "alias_not_found" for e in evs)
        totals["files_bad"] += sum(e["status"] in ("files_bad", "partial") for e in evs)
        mt = [e for e in evs if e["status"] == "ok" and all(f.get("provenance") == "modtools_alias_csv" for f in e["files"])]
        totals["events_ok_modtools_only"] += len(mt)
        totals["events_ok_retail"] += g["events_ok"] - len(mt)
        rows.append(g)
    return {"schema": "blackwing.bo3-anim-sound-sync/1", "audio_root": audio_root, "anim_dirs": anim_dirs,
            "aliases_loaded": len(aliases), "modtools_aliases_added": mt_added, "clips_indexed": len(idx), "totals": totals, "guns": rows,
            "level": "offline original-asset evidence; not BO7 playback"}


def _ffmpeg():
    try:
        import bo3_gun_sounds as G
        return G.ffmpeg()
    except Exception:  # noqa: BLE001
        return None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("anim")
    a.add_argument("seanim")
    a.add_argument("--audio", required=True)
    a.add_argument("--decode", action="store_true")
    c = sub.add_parser("coverage")
    c.add_argument("--audio", required=True)
    c.add_argument("--anims", required=True, help="comma-separated SEAnim folders")
    c.add_argument("--out", required=True)
    c.add_argument("--decode", action="store_true")
    c.add_argument("--modtools", default="", help="BO3 Mod Tools root: add aliases defined only in share/raw/sound/aliases (tagged)")
    c.add_argument("--extra", default="", help="extra gun=prefix pairs, comma-separated (e.g. blundergat=blundergat)")
    args = ap.parse_args(argv)
    ff = _ffmpeg() if args.decode else None
    if args.cmd == "anim":
        print(json.dumps(anim_events(args.seanim, load_aliases(args.audio), ff), indent=1))
        return 0
    import bo3_weapon_pack as W
    guns = dict(W.MOVE)
    # Claude 1's per-gun calibration (data/weapon_calibration/<gun>.json move_prefix) is the measured prefix: it wins
    cal = os.path.join(HERE, "..", "data", "weapon_calibration")
    for f in glob.glob(os.path.join(cal, "*.json")):
        try:
            with open(f, encoding="utf-8") as fh:
                c = json.load(fh)
        except (OSError, ValueError):
            continue
        if isinstance(c, dict) and c.get("gun") and c.get("move_prefix"):
            guns[c["gun"]] = c["move_prefix"]
    for pair in filter(None, args.extra.split(",")):
        k, v = pair.split("=", 1)
        guns[k] = v
    try:
        rep = coverage(args.audio, args.anims.split(","), guns, ff, args.modtools or None)
    finally:
        decode_cache_flush()  # keep every finished decode, even when the run is interrupted
    tmp = args.out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(rep, fh, indent=1)
    os.replace(tmp, args.out)
    print(json.dumps({"aliases_loaded": rep["aliases_loaded"], "clips_indexed": rep["clips_indexed"], "totals": rep["totals"]}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
