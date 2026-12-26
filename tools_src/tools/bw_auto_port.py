"""Convert a fresh asset bundle offline. Called by the export panel, never installs."""
import json
import shutil
import subprocess
import sys
import wave
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import blackwing_validate as validate
import bw_asset_bundle as bundles
import bw_game_mounts as mounts


def convert_one(kind, path, out, name, game):
    out.mkdir(parents=True, exist_ok=True)
    flags = []
    if kind in ("pictures", "hud"):
        from PIL import Image
        target = out / (name + ".png")
        with Image.open(path) as image:
            image.convert("RGBA").save(target)
        with Image.open(target) as image:
            image.verify()
    elif kind == "sounds":
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            raise ValueError("FFmpeg is required for audio conversion.")
        target = out / (name + ".wav")
        subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-protocol_whitelist", "file",
                        "-f", {"opus": "ogg"}.get(path.suffix[1:].lower(), path.suffix[1:].lower()),
                        "-i", str(path), "-map", "0:a:0", "-ar", "48000", "-ac", "2",
                        "-c:a", "pcm_s16le", "-n", str(target)], check=True, timeout=300)
        with wave.open(str(target)) as audio:
            if audio.getframerate() != 48000 or not audio.getnframes():
                raise ValueError("Invalid PCM audio")
    elif kind == "animations":
        from bw_asset_readers import read_anim
        from xanim_bin_reader import write_seanim
        from seanim_reader import read_keys
        clip = read_anim(str(path))
        if not clip["tracks"] or not 0 < clip["frames"] <= 1000000:
            raise ValueError("No usable animation tracks or invalid frame count")
        for bone, track in clip["tracks"].items():
            if track.get("scale"):
                flags.append(f"{bone}: scale curves retained only in original CAST")
            if any(None in v for _, v in track.get("loc", [])):
                flags.append(f"{bone}: missing translation components filled with zero")
                track["loc"] = [(f, tuple(0 if x is None else x for x in v)) for f, v in track["loc"]]
            if not track.get("rot") and not track.get("loc"):
                raise ValueError("Scale-only tracks need a compatible rig")
        if any(mode not in ("absolute", None) for modes in clip["modes"].values() for mode in modes.values()):
            flags.append("Relative curves need rig review before playback")
        target = out / (name + ".seanim")
        write_seanim(dict(clip, first_frame=0, frames=[None] * clip["frames"],
                          parts=list(clip["tracks"])), str(target))
        check = read_keys(str(target))
        if check["frames"] != clip["frames"] or check["names"] != list(clip["tracks"]):
            raise ValueError("Animation readback failed")
    elif kind == "models":
        from bw_port import model, assets, port
        import bw_operator_rig as rig
        import os
        work = out / "_work" / name
        work.mkdir(parents=True)
        part = model.read(str(path), str(work))
        flags = part["flags"]
        pics = {k: assets.pbr_pictures(k, m, str(work)) for k, m in part["materials"].items()}
        colours = {k: m["colour"][:3] for k, m in part["materials"].items()}
        port._name_mats(dict(parts=[("model", part)], name=name, pictures=pics, colours=colours), flags)
        refs, _ = assets.textures(name, {m["m"] for m in part["meshes"]}, pics, colours,
                                  str(out / name / "textures"), flags)
        target = out / name / (name + ".cast")
        refs = {m: {k: os.path.relpath(v, target.parent).replace(os.sep, "/") for k, v in row.items()}
                for m, row in refs.items()}
        skel = [dict(name=b[0], parent=b[1], wp=b[2].tolist(), lp=b[3].tolist(), lr=b[4].tolist())
                for b in part["bones"]]
        rig.port_model([(part["bones"], part["meshes"])], name, target, skel, refs, own=True)
        if not rig.read_model(target)[1]:
            raise ValueError("No model geometry on readback")
    else:
        from bw_port import maps, port
        opts = dict(game=game, name=name, log=lambda *_: None)
        if kind == "maps":
            go = maps.port
            opts["registry"] = str(out / "host_map_registry.json")
            entities = path.parent.parent / "entities.json"
            if entities.is_file():
                opts["entities"] = str(entities)
        else:
            go = {"weapons": port.weapon, "characters": port.operator}[kind]
            for key, folder in (("anims", "animations"), ("sounds", "sounds")):
                side = path.parent.parent / folder
                if side.is_dir():
                    opts[key] = str(side)
        result = go(str(path), str(out), **opts)
        if result["result"] != "PASS":
            raise ValueError(str(result["problems"])[:500])
        return Path(result["manifest"]), result.get("review", [])
    return target, flags


def run(batch):
    batch = Path(batch).absolute()
    bundles.safe(batch)
    mounts.check_output(batch.parent, batch, validate.load_config(validate.base_dir()))
    if batch.parent.name != "asset_bundles" or batch.parent.parent.name != "exports":
        raise ValueError("Expected a private launcher batch.")
    manifest = batch / bundles.MANIFEST
    bundles.safe(manifest)
    doc, _ = bundles.inventory(batch)
    if doc != json.loads(manifest.read_text(encoding="utf-8")):
        raise ValueError("The staged inventory changed.")
    out = batch / "_converted"
    convert_items(batch, doc, out, batch.name[3:11])
    doc["converted"] = bundles.converted(batch)[0]
    mounts._write_json(manifest, doc)


def convert_items(batch, doc, out, prefix):
    out.mkdir(parents=True)
    results = []
    for i, item in enumerate(doc["items"], 1):
        kind = item["kind"]
        print("PROGRESS", (i-1)/len(doc["items"]), "Converting", kind, i, "of", len(doc["items"]), flush=True)
        paths = [batch / f["path"] for f in item["files"]]
        folder = {"animations":"animations", "hud":"pictures", "pictures":"pictures", "sounds":"sounds"}.get(kind, "geometry")
        paths = [p for p in paths if folder in p.relative_to(batch).parts[1:-1] and p.suffix.lower() in bundles.PRIMARY[kind]]
        paths = [p for p in paths if not (p.suffix.lower() == ".cast" and p.with_suffix(".glb") in paths)]
        if not paths:
            raise ValueError("No convertible files for " + item["name"])
        for j, path in enumerate(paths, 1):
            name = f"bw_{prefix}_{i}_{j}"
            row = dict(source=path.relative_to(batch).as_posix(), kind=kind, item=item["name"])
            try:
                target, review = convert_one(kind, path, out, name, item["game"])
                if not target.is_file():
                    raise ValueError("Missing output")
                row.update(output=target.relative_to(batch).as_posix(), review=review)
            except Exception as exc:
                row["error"] = str(exc)[:500] or type(exc).__name__
            results.append(row)
    bad = [r for r in results if "error" in r]
    warnings = sum(len(r.get("review", [])) for r in results)
    mounts._write_json(out / "conversion.json", dict(offline_only=True, live_verified=False, results=results))
    print(f"SUMMARY Converted {len(results)-len(bad)}/{len(results)} files | {warnings} review notes | See _converted/conversion.json")
    if bad:
        raise ValueError(str(bad[0]["item"]) + ": " + bad[0]["error"])


def stamps(base, files):
    result = {}
    for path in files:
        bundles.safe(path)
        stat = path.stat()
        result[path.relative_to(base).as_posix()] = [stat.st_size, stat.st_mtime_ns]
    return result


def complete(base, marker, inputs):
    if not marker.is_file():
        return None
    try:
        prior = json.loads(marker.read_text(encoding="utf-8"))
        if not prior["results"] or prior["inputs"] != inputs or not prior["outputs"]:
            return None
        paths = [(base / name).resolve() for name in prior["outputs"]]
        if any(not p.is_relative_to(marker.parent) or not p.is_file() for p in paths):
            return None
        if stamps(base, paths) == prior["outputs"]:
            return prior
    except (KeyError, ValueError, OSError, TypeError):
        return None


def take_reports(base, reports):
    """Convert prior or fresh Take Everything exports without overwriting a prior result."""
    import hashlib
    base = Path(base).absolute()
    config = validate.load_config(validate.base_dir())
    bundles.safe(base)
    mounts.check_output(base.parent, base, config)
    failed = 0
    for arg in reports:
        path = Path(arg).absolute()
        if not path.is_relative_to(base) or path.name != "export_report.json":
            raise ValueError("Unexpected export location")
        row = dict(source=path.relative_to(base).as_posix(), item=path.parent.name, kind="unknown")
        try:
            bundles.safe(path)
            info = json.loads(path.read_text(encoding="utf-8-sig"))
            row.update(item=info.get("thing") or info.get("map") or path.parent.name,
                       kind=info.get("what") or "maps")
            doc, files = bundles.inventory(base, [path])
            key = hashlib.sha256(path.read_bytes() + json.dumps(doc).encode()).hexdigest()[:16]
            root = base / "_converted" / key
            marker = root / "complete.json"
            mounts.check_output(base, marker, config)
            sources = [p for p, _ in files]
            inputs = stamps(base, sources)
            data = complete(base, marker, inputs)
            row["reused"] = data is not None
            if data is None:
                if shutil.disk_usage(base).free < (40 << 30):
                    raise ValueError("Less than 40 GB free")
                attempt = root / ("run_" + uuid.uuid4().hex[:8])
                convert_items(base, doc, attempt, key[:8])
                data = json.loads((attempt / "conversion.json").read_text(encoding="utf-8"))
                if stamps(base, sources) != inputs:
                    raise ValueError("Source files changed during conversion")
                data.update(inputs=inputs, outputs=stamps(base, [p for p in attempt.rglob("*")
                            if p.is_file() and "_work" not in p.relative_to(attempt).parts]))
                mounts._write_json(marker, data)
            notes = [note for result in data["results"] for note in result.get("review", [])]
            row.update(state="Review" if notes else "Converted", output=data["results"][0]["output"],
                       detail=(" | ".join(str(n.get("text", n) if isinstance(n, dict) else n) for n in notes))[:700])
        except Exception as exc:
            failed += 1
            row.update(state="Failed", detail=str(exc)[:500])
            print("ERROR", path.parent.name, str(exc)[:300])
        print("LIBRARY " + json.dumps(row), flush=True)
    if failed:
        raise ValueError(f"{failed} exports need review")


if __name__ == "__main__":
    try:
        if sys.argv[1] == "--take":
            take_reports(sys.argv[2], sys.argv[3:])
        else:
            run(sys.argv[1])
    except Exception as exc:
        print("ERROR", str(exc).replace("\n", " ")[:500])
        sys.exit(1)
