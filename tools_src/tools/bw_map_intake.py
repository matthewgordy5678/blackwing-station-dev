"""Stage open-format map exports for the launcher's offline Kronos handoff."""
import json
import shutil
import tempfile
from pathlib import Path

import blackwing_validate as validate
import bw_game_mounts as mounts
import bw_launcher_handoff as handoff
from bw_universal_ingest import make_slot_ids, _check_slot_conflicts


def read(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        return data if isinstance(data, dict) else {}
    except (ValueError, OSError):
        return {}


def available(base):
    for report in sorted((base / "exports/any_game").glob("*/*/export_report.json")):
        folder = report.parent
        if folder.name.endswith((".new", ".bak")) or folder.resolve() != folder:
            continue
        data = read(report)
        if data.get("what") == "maps" and data.get("game_packs_unchanged") is True:
            yield folder, folder.parent.name, folder.name


def card(base, folder):
    meta = read(folder / "map_slot.json")
    game, name = meta.get("source_game"), meta.get("source_map")
    if not game or not name or folder.resolve() != folder or not (folder / "tour_summary.json").is_file():
        return
    ids = make_slot_ids(game, name)
    if ids["host_map_id"] == folder.name:
        return dict(ids, display_name=f"{name} ({game})", mode="zombies",
                    output_folder=folder.relative_to(base).as_posix(), imported_map=True)


def saved(base):
    for slot in sorted((base / "exports/map_slots").glob("zm_bw_*")):
        row = card(base, slot)
        if row:
            yield row


def stage(base, config, entries, source, game, name):
    base, source = Path(base).resolve(), Path(source).resolve()
    if not game.strip() or not name.strip():
        raise ValueError("Enter a source game and map name.")
    ids = make_slot_ids(game, name)
    dest = base / "exports/map_slots" / ids["host_map_id"]
    mounts.check_output(base, dest, config)
    if dest.is_relative_to(source) or source.is_relative_to(dest.parent):
        raise ValueError("Choose a separate exported map folder.")
    if dest.exists() or _check_slot_conflicts(ids, base) or any(
            str(row.get(k, "")).lower() == ids[k] for row in entries
            for k in ("host_map_id", "zone_prefix", "worldspawn_id")):
        raise ValueError("Map slot already exists. Pick it from Maps or use a different name.")
    report = source / "export_report.json"
    if report.exists():
        info = read(report)
        if info.get("what") != "maps" or info.get("game_packs_unchanged") is False:
            raise ValueError("This export is not a verified map export.")
    files, errors = handoff.collect_handoff_files(source)
    if errors:
        raise ValueError(errors[0])
    models = [rel.as_posix() for _, rel in files if rel.suffix.lower() in (".glb", ".obj")]
    if not models:
        raise ValueError("Choose an exported map containing GLB or OBJ geometry.")
    for path, rel in files:
        if rel.suffix.lower() == ".glb":
            with path.open("rb") as stream:
                header = stream.read(12)
            if header[:8] != b"glTF\x02\0\0\0" or int.from_bytes(header[8:], "little") != path.stat().st_size:
                raise ValueError("Invalid GLB header: " + rel.name)
        if rel.suffix.lower() == ".obj":
            with path.open("rb") as stream:
                if not any(line.lstrip().startswith(b"f ") for line in stream):
                    raise ValueError("No OBJ faces: " + rel.name)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as temp:
        out = Path(temp) / "slot"
        out.mkdir()
        for path, rel in files:
            if rel.suffix.lower() in (".gltf", ".json") and rel.as_posix() not in (
                    "materials.json", "lighting.json", "entities.json", "environment_fx.json"):
                continue
            target = out / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)
        mounts._write_json(out / "models.json", dict(host_map_id=dest.name, models=models))
        mounts._write_json(out / "map_slot.json", ids)
        validate.write_tour(out, dest.name, ids["source_game"], "zombies", in_bo7=False)
        if dest.exists():
            raise ValueError("Map slot already exists.")
        out.rename(dest)
    return card(base, dest)


def window(app):
    import threading
    from tkinter import Toplevel, StringVar, filedialog, ttk
    import bw_ui as U

    base = validate.base_dir()
    win = Toplevel(app.root, bg=U.BG)
    win.title("Any Game | Stage a map")
    win.transient(app.root)
    win.columnconfigure(1, weight=1)
    rows = list(available(base))
    source, game, name = [StringVar(win) for _ in range(3)]
    status = StringVar(win, "Offline only. This prepares a Kronos handoff, not a playable BO7 level.")

    def choose(row):
        for var, value in zip((source, game, name), row):
            var.set(str(value))

    def browse():
        path = filedialog.askdirectory(parent=win, title="Choose one exported GLB or OBJ map folder")
        if path:
            menu.set("")
            choose((path, "", Path(path).name))

    def run():
        if not all(v.get().strip() for v in (source, game, name)):
            status.set("Choose a map folder and enter the game and map names.")
            return
        args = (base, app.data.config, list(app.data.entries), source.get(), game.get(), name.get())
        status.set("Checking geometry and staging files...")
        button.state(["disabled"])
        win.protocol("WM_DELETE_WINDOW", win.bell)
        result = []

        def worker():
            try:
                result.append(stage(*args))
            except Exception as exc:
                result.append(str(exc))

        def finish():
            if not result:
                win.after(100, finish)
                return
            win.protocol("WM_DELETE_WINDOW", win.destroy)
            button.state(["!disabled"])
            if not isinstance(result[0], dict):
                status.set(result[0] or "Map could not be staged.")
                return
            app.data.entries.append(result[0])
            app.mode.set("All modes")
            app.pick_map("m%d" % (len(app.data.entries) - 1), "pick")
            app.say("Map staged. Run Dry Run before Send to Kronos. No game files changed.", "good")
            win.destroy()

        threading.Thread(target=worker, daemon=True).start()
        win.after(100, finish)

    for i, text in enumerate(("Map export", "Folder", "Source game", "Map name")):
        ttk.Label(win, text=text).grid(row=i, column=0, padx=12, pady=9, sticky="w")
    menu = ttk.Combobox(win, state="readonly", width=45, values=[f"{g} / {m}" for _, g, m in rows])
    menu.grid(row=0, column=1, sticky="ew")
    menu.bind("<<ComboboxSelected>>", lambda _: choose(rows[menu.current()]))
    if rows:
        menu.current(0)
        choose(rows[0])
    for i, var in enumerate((source, game, name), 1):
        ttk.Entry(win, textvariable=var, state="readonly" if i == 1 else "normal").grid(row=i, column=1, sticky="ew")
    ttk.Button(win, text="Browse...", command=browse).grid(row=1, column=2, padx=10)
    ttk.Label(win, text="Use one exported GLB or OBJ map folder with DDS textures.").grid(row=4, columnspan=3, pady=6)
    ttk.Label(win, textvariable=status, wraplength=500).grid(row=5, columnspan=3, padx=12, pady=6)
    button = ttk.Button(win, text="Stage Map", command=run)
    button.grid(row=6, column=1, pady=14)
    return win
