"""Convert a fresh asset bundle offline. Called by the export panel, never installs."""
import json
import os
import re
import shutil
import subprocess
import sys
import time
import wave
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import blackwing_validate as validate
import bw_asset_bundle as bundles
import bw_game_mounts as mounts


RULES = b"3"                                                     # goes up when the same files give a better result: older results are then made again. Maps count their own (bw_port.maps.RULES)
PICTURED = ("models", "weapons", "characters", "operators")      # kinds with materials: their count goes up below without making sounds and clips again
PATIENCE = 600                                                   # seconds for one thing in a helper; bw_take_all.pyw ends a converter that says nothing for 900
VIEW = r"view(?:model)?|vm"
WORLD = r"world(?:model)?|wm"
PROP = r"prop"


def gun_part(path):
    """(name of the gun, what this file is of it, LOD): t6_wpn_pistol_fiveseven_view_LOD0 -> its first-person shape"""
    stem = path.stem.lower()
    lod = re.search(r"_lod(\d+)$", stem)
    stem = stem[:lod.start()] if lod else stem
    part = ""
    for word, names in (("view", VIEW), ("world", WORLD), ("prop", PROP), ("world", r"w$")):
        hit = re.search(r"(?:^|_)(?:%s)(?=_|$)" % names, stem)
        if hit and stem[:hit.start()] + stem[hit.end():]:
            stem, part = (stem[:hit.start()] + stem[hit.end():]).strip("_"), word
            break
    return re.sub(r"(^|_)(weapon|wpn)(?=_|$)", "", stem).strip("_") or stem, part, int(lod.group(1)) if lod else 0


def guns(paths):
    """The files of one export -> [(first-person file, third-person file or None, [files not used])]. The view, world and pick-up shape of
    a gun are ONE gun, and only its best LOD is taken; a file that says nothing about itself stays a gun of its own."""
    rows = {}
    for path in sorted(paths, key=lambda p: (gun_part(p)[2], str(p))):
        base, part, _lod = gun_part(path)
        rows.setdefault((str(path.parent), path.suffix.lower(), base), {}).setdefault(part, []).append(path)
    out = []
    for row in rows.values():
        order = [k for k in ("view", "", "world", "prop") if k in row]
        first = order[0]
        world = next((k for k in ("world", "", "prop") if k in row and k != first), None)
        used = [row[first][0]] + ([row[world][0]] if world is not None else [])
        out.append((used[0], used[1] if len(used) > 1 else None, [p for v in row.values() for p in v if p not in used]))
    return sorted(out, key=lambda r: str(r[0]))


def own_folder(batch, path):
    """The folder of its export a file lies in: "geometry" for <export>/geometry/x.glb, but "playable" for the finished copy of a map that
    lies in the same export; until 12-26 every shape of that copy was taken for one more map"""
    for up in path.parents:
        if up == batch.parent:
            break
        if (up / "export_report.json").is_file():
            return path.relative_to(up).parts[0]
    return path.relative_to(batch).parts[1]


def ready_map(path):
    """The finished map the full export made from the same file (bw_full_map_export: <map>/playable/), or None: then it is converted here.
    One that did not pass its own checks would not pass them here either: ValueError with what the export said."""
    home = path.parent.parent
    try:
        report = json.loads((home / "export_report.json").read_text(encoding="utf-8-sig"))
        if not str(report.get("collision")).startswith("made") or not report.get("playable"):
            return None
        folder = (home / report["playable"]).resolve()
        manifest = folder / "map_manifest.json"
        doc = json.loads(manifest.read_text(encoding="utf-8-sig"))
        checks = json.loads((folder / "validation.json").read_text(encoding="utf-8-sig"))
        from bw_port import maps
        if not folder.is_relative_to(home.resolve()) or doc.get("kind") != "map" or doc.get("rules", 1) < maps.RULES:
            return None
        if report.get("playable_for"):                           # the export names the file it was made from
            if (home / report["playable_for"]["file"]).resolve() != path.resolve() or _sha(path) != report["playable_for"]["sha256"]:
                return None
        else:
            ended = datetime.fromisoformat(report["made_at"]).replace(tzinfo=None)
            made = datetime.strptime(checks["made"], "%Y-%m-%d %H:%M")      # both are written in the files: a copied folder has new file times
            minute = timedelta(minutes=1)
            if not ended - timedelta(seconds=report["seconds"]) - minute <= made <= ended + minute:
                return None                                      # from another run
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    if report["collision"] != "made" or checks["errors"]:
        raise ValueError(("the export converted this map already, but " + "; ".join([report["collision"].partition("but ")[2]] * (report["collision"] != "made") + [str(q) for q in checks["errors"]]))[:500])
    return folder


def _sha(path):
    import hashlib
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def convert_one(kind, path, out, name, game, called=None, world=None):
    """called = its name in the game it comes from, world = the third-person file of a gun"""
    out.mkdir(parents=True, exist_ok=True)
    flags = []
    if kind in ("pictures", "hud"):
        from PIL import Image
        target = out / (name + ".png")
        with Image.open(path) as image:
            if image.format == "PNG" and image.mode == "RGBA" and not image.info:      # it has the right form already
                shutil.copyfile(path, target)
            else:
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
        flags = [f for f in flags if not isinstance(f, dict) or f.get("level") != "info"]          # like guns: only what a person should look at
    else:
        from bw_port import maps, port
        import bw_offline_doctor as doctor
        opts = dict(game=game, name=name, log=lambda *_: None)
        ready = ready_map(path) if kind == "maps" else None
        if ready:                                                # not a second time: the export built it from this very map
            home = out / ready.name
            shutil.copytree(ready, home)
            manifest = home / "map_manifest.json"
            flags = [f for f in json.loads(manifest.read_text(encoding="utf-8-sig")).get("flags", []) if f.get("level") != "info"]
            return manifest, flags + doctor.check(manifest, path.parent.parent)
        if kind == "maps":
            go = maps.port
            opts["registry"] = str(out / "host_map_registry.json")
            entities = path.parent.parent / "entities.json"
            if entities.is_file():
                opts["entities"] = str(entities)
        else:
            go = {"weapons": port.weapon, "characters": port.operator}[kind]
            if called:
                opts["more"] = ["called=" + called]
            if kind == "weapons":
                opts.update(doctor.weapon_options(path))
                if world is not None:
                    opts.setdefault("more", []).append("world=" + os.path.relpath(world, path.parent))
            for key, folder in (("anims", "animations"), ("sounds", "sounds")):
                side = path.parent.parent / folder
                if side.is_dir():
                    opts[key] = str(side)
        result = go(str(path), str(out), **opts)
        if result["result"] != "PASS":
            home = Path(result["folder"]).resolve()
            if kind == "characters" and result["problems"] and all("the weapon bone is" in str(p) for p in result["problems"]) and home != out.resolve() and home.is_relative_to(out.resolve()):
                shutil.rmtree(home)                              # this try's own folder. The lists of BO1 and BO2 call heads, hats and shoes characters too
                target, flags = convert_one("models", path, out, name, game)
                return target, [dict(code="part_of_a_character", where=name, level="info", text="A single part (a head, a hat, shoes) or a thing, no whole character: made as a plain model")] + flags
            raise ValueError(str(result["problems"])[:500])
        manifest = Path(result["manifest"])
        return manifest, result.get("review", []) + doctor.check(manifest, path.parent.parent)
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


def helpers(count):
    """How many things are converted side by side at most: a quarter of the processors, never over 6. The memory is asked before each helper starts"""
    return 1 if getattr(sys, "frozen", False) else max(1, min(count, 6, (os.cpu_count() or 4) // 4))


def has_room(need=1.0, keep=2.0):
    """memory for one more helper (measured: 0.67 GB for a model), with some left for the person at the PC"""
    try:
        from bw_port import navmesh
        return navmesh._free_gb() - keep >= need
    except (ImportError, OSError, AttributeError, TypeError):
        return False


def _helper(ask, line):
    """a helper process: answers one thing after the other until its line is closed"""
    try:
        while True:
            line.send(ask(*line.recv()))
    except (EOFError, OSError):
        return


def side_by_side(ask, todo, jobs=None):
    """[ask(*q) for q in todo] in this order, in helper processes with a line of their own each. A thing that breaks down two helpers, or needs longer than
    PATIENCE, is answered by ask(*q, failed=why), and only this one. (A ProcessPoolExecutor did this until 12-26: once it stood still for 45 minutes with 40 of
    150 pictures left, and one helper that broke down took all others along.)"""
    jobs = helpers(len(todo)) if jobs is None else jobs
    if jobs < 2 or len(todo) < 2:
        yield from (ask(*q) for q in todo)
        return
    import multiprocessing
    import queue
    import threading
    make, free, alive, gate = multiprocessing.get_context("spawn"), queue.LifoQueue(), [0], threading.Lock()

    def helper():
        while True:
            try:
                return free.get(timeout=1) if alive[0] else free.get_nowait()
            except queue.Empty:
                pass
            with gate:                                           # one at a time, so that the next one sees the memory this one took
                if alive[0] and not has_room():
                    continue                                     # full for a moment: wait for a helper or for room, whichever comes first
                line, other = make.Pipe()
                program = make.Process(target=_helper, args=(ask, other))
                program.start()
                other.close()
                alive[0] += 1
                return program, line

    def end(program, line, wait=0):
        with gate:
            alive[0] -= 1
        line.close()                                             # one without work goes when its line is closed
        program.join(wait)
        if program.is_alive():
            program.kill()
            program.join(10)

    def one(q):
        for _again in range(2):
            program, line = helper()
            stop = time.monotonic() + PATIENCE
            try:
                line.send(q)
                while not line.poll(1):
                    if not program.is_alive() and not line.poll():
                        raise EOFError
                    if time.monotonic() > stop:
                        end(program, line)
                        return ask(*q, failed="It took longer than %d minutes and was stopped" % (PATIENCE // 60))
                got = line.recv()
            except (EOFError, OSError):
                end(program, line)
                continue
            free.put((program, line))
            return got
        return ask(*q, failed="The converter broke down at it, two times")

    pool = ThreadPoolExecutor(jobs)
    try:
        yield from pool.map(one, todo)
    finally:
        pool.shutdown(cancel_futures=True)
        while not free.empty():
            end(*free.get_nowait(), wait=10)


def _one(batch, kind, path, out, name, game, item, world, spare, failed=None):
    """one thing of a batch -> its row of conversion.json. failed: why it can not be tried"""
    row = dict(source=path.relative_to(batch).as_posix(), kind=kind, item=item)
    if world is not None:
        row["world"] = world.relative_to(batch).as_posix()
    if spare:
        row["not_used"] = [p.relative_to(batch).as_posix() for p in spare]
    try:
        if failed:
            raise ValueError(failed)
        extra = {k: v for k, v in dict(called=item if kind in ("weapons", "characters") else None, world=world).items() if v is not None}
        target, review = convert_one(kind, path, out, name, game, **extra)
        if not target.is_file():
            raise ValueError("Missing output")
        row.update(output=target.relative_to(batch).as_posix(), review=review)
    except (Exception, SystemExit) as exc:                       # some of the older map tools stop with sys.exit
        row["error"] = str(exc)[:500] or type(exc).__name__
    return row


def convert_items(batch, doc, out, prefix, jobs=None):
    out.mkdir(parents=True)
    todo = []
    for i, item in enumerate(doc["items"], 1):
        kind = item["kind"]
        paths = [batch / f["path"] for f in item["files"]]
        folder = {"animations":"animations", "hud":"pictures", "pictures":"pictures", "sounds":"sounds"}.get(kind, "geometry")
        paths = [p for p in paths if own_folder(batch, p) == folder and p.suffix.lower() in bundles.PRIMARY[kind]]
        paths = [p for p in paths if not (p.suffix.lower() == ".cast" and p.with_suffix(".glb") in paths)]
        if not paths:
            raise ValueError("No convertible files for " + item["name"])
        whole = guns(paths) if kind == "weapons" else [(p, None, []) for p in paths]
        for j, (path, world, spare) in enumerate(whole, 1):
            name = f"bw_{prefix}_{i}_{j}"
            if kind == "maps" and len(whole) == 1:               # a map keeps its own name, people look for it in BO7's menu
                name = re.sub(r"[^a-z0-9]+", "_", re.split(r"[\\/]", item["name"].lower())[-1].split(".")[0]).strip("_") or name
            todo.append((batch, kind, path, out, name, item["game"], item["name"], world, spare))
    results = []
    big = sum(q[1] == "maps" for q in todo)                      # a map uses helpers of its own: one map at a time
    for row in side_by_side(_one, todo, 1 if big else jobs):
        results.append(row)
        print("PROGRESS", len(results)/len(todo), "Converted", len(results), "of", len(todo), flush=True)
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
    base = Path(base).absolute()
    config = validate.load_config(validate.base_dir())
    bundles.safe(base)
    mounts.check_output(base.parent, base, config)
    paths = [Path(arg).absolute() for arg in reports]
    if any(not p.is_relative_to(base) or p.name != "export_report.json" for p in paths):
        raise ValueError("Unexpected export location")

    def is_map(path):
        try:
            return (json.loads(path.read_text(encoding="utf-8-sig")).get("what") or "maps") == "maps"
        except (OSError, ValueError, AttributeError):
            return False
    big = {p for p in paths if is_map(p)}                        # a map uses helpers of its own: one map at a time, after the small things
    failed = 0
    for part, jobs in (([p for p in paths if p not in big], None), ([p for p in paths if p in big], 1)):
        for row in side_by_side(_report, [(base, p, config) for p in part], jobs):
            failed += row["state"] == "Failed"
            if row["state"] == "Failed":
                print("ERROR", row["item"], row["detail"][:300])
            print("LIBRARY " + json.dumps(row), flush=True)
    if failed:
        raise ValueError(f"{failed} exports need review")


def _report(base, path, config, failed=None):
    """one export of Take Everything -> its row of the library. failed: why it can not be tried"""
    import contextlib
    import hashlib
    import io
    row = dict(source=path.relative_to(base).as_posix(), item=path.parent.name, kind="unknown")
    try:
        bundles.safe(path)
        info = json.loads(path.read_text(encoding="utf-8-sig"))
        row.update(item=info.get("thing") or info.get("map") or path.parent.name,
                   kind=info.get("what") or "maps")
        if failed:
            raise ValueError(failed)
        doc, files = bundles.inventory(base, [path])
        rules = RULES
        if row["kind"] == "maps":
            from bw_port import maps
            rules += b" maps %d" % maps.RULES
        elif row["kind"] in PICTURED:
            rules += b" pictures 1"                             # 12-26: bump, shine and metal colour of the export are used
        key = hashlib.sha256(rules + path.read_bytes() + json.dumps(doc).encode()).hexdigest()[:16]
        root = base / "_converted" / key
        marker = root / "complete.json"
        mounts.check_output(base, marker, config)
        sources = [p for p, _ in files]
        stats = path.parent / "weapon_stats.json"
        if stats.is_file():
            sources.append(stats)
        inputs = stamps(base, sources)
        data = complete(base, marker, inputs)
        row["reused"] = data is not None
        if data is None:
            if shutil.disk_usage(base).free < (40 << 30):
                raise ValueError("Less than 40 GB free")
            attempt = root / ("run_" + uuid.uuid4().hex[:8])
            with contextlib.redirect_stdout(io.StringIO()):  # its lines would mix with those of the others
                convert_items(base, doc, attempt, key[:8], 1)
            data = json.loads((attempt / "conversion.json").read_text(encoding="utf-8"))
            if stamps(base, sources) != inputs:
                raise ValueError("Source files changed during conversion")
            data.update(inputs=inputs, outputs=stamps(base, [p for p in attempt.rglob("*")
                        if p.is_file() and "_work" not in p.relative_to(attempt).parts]))
            mounts._write_json(marker, data)
        notes = [note for result in data["results"] for note in result.get("review", [])]
        look = [n for n in notes if not isinstance(n, dict) or n.get("level") != "info"]
        row.update(state="Review" if look else "Converted", output=data["results"][0]["output"],
                   detail=(" | ".join(str(n.get("text", n) if isinstance(n, dict) else n) for n in notes))[:700])
    except (Exception, SystemExit) as exc:
        row.update(state="Failed", detail=str(exc)[:500])
    return row


if __name__ == "__main__":
    try:
        if sys.argv[1] == "--take":
            take_reports(sys.argv[2], sys.argv[3:])
        else:
            run(sys.argv[1])
    except Exception as exc:
        print("ERROR", str(exc).replace("\n", " ")[:500])
        sys.exit(1)
