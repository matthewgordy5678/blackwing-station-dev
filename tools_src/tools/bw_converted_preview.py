"""Read-only desktop inspector for converted Blackwing files. No game or server needed."""
import json
import copy
import threading
from queue import Queue, Empty
import bw_preview_materials as materials
import os
import sys
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
import model_viewer_core as core


def local(base, path):
    path = Path(os.path.abspath(path))
    resolved = path.resolve()
    if not resolved.is_relative_to(base) or not resolved.is_file() or resolved != path:
        raise ValueError("Missing or linked preview file: " + path.name)
    return resolved


def choices(base, target):
    base = base.resolve()
    target = local(base, target)
    if target.name == "conversion.json":
        rows = json.loads(target.read_text(encoding="utf8"))["results"]
        outputs = [local(base, base / r["output"]) for r in rows if r.get("output")]
    else:
        outputs = [target]
    options = []
    for path in outputs:
        if path.name in ("weapon_manifest.json", "operator_manifest.json", "map_manifest.json"):
            files = [path.parent / "geometry/scene.glb"] if path.name == "map_manifest.json" else sorted(
                path.parent.glob("*/*.cast"), key=lambda p: (p.parent.name not in ("operator", "viewmodel"), p.name))
            options.extend(local(base, f) for f in files if f.is_file())
        elif path.suffix.lower() in (".cast", ".glb", ".png", ".wav", ".seanim"):
            options.append(path)
    if not options:
        raise ValueError("No previewable converted file in this selection.")
    return list(dict.fromkeys(options))


def mesh(path, base):
    model = core.Model("preview", str(path.parent), path.stem)
    surfaces, notes = [], set()
    if path.suffix.lower() == ".cast":
        import cast_reader
        for part in cast_reader.read_model(str(path))["meshes"]:
            name = part.get("material") or "unassigned"
            surfaces.append(core.Surface(name, part["positions"], part["uvs"], part["indices"]))
            slots = part.get("material_slots", {})
            if not slots.get("albedo"):
                notes.add(name + ": no albedo")
            for key, value in slots.items():
                try:
                    tex = local(base, (path.parent / value.replace(chr(92), "/")).absolute())
                    if key == "albedo":
                        model.materials[name] = {"png": str(tex)}
                except (OSError, ValueError):
                    notes.add(name + ": missing " + key)
    else:
        parts, doc, binary = core.glb_surfaces(path, model.errors)
        materials.materials(model, path, base, doc, binary, local, notes)
        notes.update(model.errors)
        # mp_source scenes are already Z-up inches. Undo the generic glTF axis/unit conversion.
        native_axes = doc.get("asset", {}).get("generator") == "Blackwing mp_source"
        for mat, pos, uv, idx in parts:
            if native_axes:
                pos = pos[:, [0, 2, 1]] * [1, 1, -1] / core.GLB_TO_INCH
            surfaces.append(core.Surface(str(mat), pos, uv, idx, False))
        if native_axes:
            points = {}
            entities = path.parent.parent / "entities.json"
            if entities.is_file():
                try:
                    data = json.loads(local(base, entities).read_text(encoding="utf8"))
                    for ent in data["entities"]:
                        role = ent.get("role")
                        if role in materials.PINS:
                            point = np.asarray(ent["origin"], dtype=float)
                            if point.shape == (3,) and np.isfinite(point).all():
                                points.setdefault(role, []).append(point.tolist())
                except (OSError, KeyError, ValueError, TypeError, AttributeError):
                    notes.add("Could not read all map markers")
            model.meta["points"] = points
    if not surfaces or not any(len(s.idx) for s in surfaces):
        raise ValueError("No triangles in this file.")
    total = sum(len(s.idx) for s in surfaces)
    stride = max(1, (total + 99999) // 100000)
    for s in surfaces:
        if not np.isfinite(s.pos).all() or not np.isfinite(s.uv).all():
            raise ValueError("Non-finite vertex or texture coordinates")
        if s.idx.size and (s.idx.min() < 0 or s.idx.max() >= len(s.pos)):
            raise ValueError("Triangle index outside vertex buffer")
        if len(s.uv) != len(s.pos):
            raise ValueError("UV count does not match vertex count")
        if not s.has_uv:
            notes.add(s.material + ": missing UVs")
        s.idx = s.idx[::stride]
    model.lods = [surfaces]
    if stride > 1:
        notes.add("Large mesh: preview sampled")
    for name, mat in model.materials.items():
        if mat.get("png") and core._texture(mat) is None:
            notes.add(name + ": unreadable albedo")
    used = sum("image" in mat or bool(mat.get("png")) for mat in model.materials.values())
    style = f"{used} sampled textures" if used else "material colors"
    return model, f"{total:,} triangles | {len(surfaces)} surfaces | {style}", sorted(notes)


def flat(path):
    if path.suffix == ".png":
        with Image.open(path) as src:
            size = src.size
            src.thumbnail((1600, 1000))
            return src.convert("RGBA"), f"{size[0]} x {size[1]} pixels"
    image = Image.new("RGB", (960, 400), core.BG)
    pen = ImageDraw.Draw(image)
    if path.suffix == ".wav":
        with wave.open(str(path)) as stream:
            frames, rate = stream.getnframes(), stream.getframerate()
            if stream.getsampwidth() != 2 or not frames:
                raise ValueError("Expected non-empty 16-bit PCM")
            for x in range(960):
                stream.setpos(x * frames // 960)
                chunk = np.frombuffer(stream.readframes(min(4096, max(1, frames // 960))), dtype="<i2")
                h = np.abs(chunk.astype(float)).max() * 180 / 32768
                pen.line((x, 200-h, x, 200+h), fill="#72dac1")
            return image, f"Waveform | {frames/rate:.2f} s | {rate:,} Hz | {stream.getnchannels()} channels"
    from seanim_reader import read_keys
    clip = read_keys(str(path))
    for i, (name, track) in enumerate(list(clip["tracks"].items())[:16]):
        y = 11 + 24*i
        pen.text((10, y), name[:22], fill="white")
        for channel, color in (("loc", "#72dac1"), ("rot", "#edb55b")):
            for frame, _ in track.get(channel, []):
                x = 180 + 760 * frame / max(1, clip["frames"]-1)
                pen.line((x, y, x, y+12), fill=color)
    return image, f"Keyframes | {clip['frames']} frames | {clip['fps']:g} fps | First 16 tracks | teal position, amber rotation"


def window(root, base, target):
    import tkinter as tk
    from tkinter import ttk
    from PIL import ImageTk
    paths = choices(base, target)
    root.title("Blackwing | Offline preview")
    root.geometry("940x660")
    toolbar = ttk.Frame(root, padding=8)
    toolbar.pack(fill="x")
    pick = ttk.Combobox(toolbar, state="readonly", values=[p.name for p in paths])
    pick.pack(side="left", fill="x", expand=True, padx=6)
    pick.current(0)
    wire = tk.BooleanVar(root)
    textured = tk.BooleanVar(root, True)
    clips = tk.BooleanVar(root)
    markers = tk.BooleanVar(root)
    model = None
    generation = 0
    timer = None
    results = Queue()
    label = tk.StringVar(root)
    ttk.Label(root, textvariable=label, padding=8, wraplength=880).pack(side="bottom", fill="x")
    canvas = tk.Canvas(root, bg="#202228", highlightthickness=0)
    canvas.pack(fill="both", expand=True)
    camera = core.Camera()
    scene = picture = bounds = pending = None
    last = [0, 0]

    def draw():
        nonlocal pending
        pending = None
        w, h = max(4, canvas.winfo_width()), max(4, canvas.winfo_height())
        if scene is not None:
            image, _ = core.render(scene, camera, w, h, cap=24000, wire=wire.get())
        elif picture is not None:
            image = picture.copy()
            image.thumbnail((w, h))
        else:
            return
        display(image)

    def display(image):
        if model is not None and markers.get():
            materials.overlay(image, model, camera)
        canvas.photo = ImageTk.PhotoImage(image)
        canvas.delete("all")
        canvas.create_image(canvas.winfo_width()//2, canvas.winfo_height()//2, image=canvas.photo)

    def refine():
        nonlocal timer
        timer = None
        if model is None or wire.get() or not textured.get():
            return
        w, h = max(4, canvas.winfo_width()), max(4, canvas.winfo_height())
        scale = min(1, 1280/w, 900/h)
        current, view, obj = generation, copy.deepcopy(camera), model
        hidden = () if clips.get() else obj.meta.get("collision", ())

        def worker():
            try:
                image = materials.raster(obj, view, int(w*scale), int(h*scale), hidden,
                                         lambda: generation != current)
                if image is not None and current == generation:
                    results.put((current, image.resize((w,h)) if scale < 1 else image))
            except Exception as exc:
                results.put((current, str(exc)))
        threading.Thread(target=worker, daemon=True).start()

    def poll():
        try:
            while True:
                index, result = results.get_nowait()
                if index == generation:
                    if isinstance(result, str):
                        label.set("Fast preview only: " + result)
                    else:
                        display(result)
        except Empty:
            pass
        root.after(60, poll)

    def redraw(*_):
        nonlocal pending, generation, timer
        generation += 1
        if timer is not None:
            root.after_cancel(timer)
        timer = root.after(240, refine)
        if pending is None:
            pending = root.after(24, draw)

    def rebuild():
        nonlocal scene
        if model is not None:
            hidden = () if clips.get() else model.meta.get("collision", ())
            scene = core.Scene(model, hidden=hidden, textured=textured.get())
        redraw()

    def reset():
        camera.yaw, camera.pitch = -55, 28
        camera.frame(bounds)
        redraw()

    def overhead():
        camera.frame(bounds)
        if bounds:
            span = np.subtract(bounds[1], bounds[0])
            width, height = max(1, canvas.winfo_width()), max(1, canvas.winfo_height())
            focal = min(width, height) / (2 * np.tan(np.radians(camera.fov / 2)))
            camera.dist = max(1, span[2]/2 + 1.22*focal*max(span[0]/width, span[1]/height))
        camera.yaw, camera.pitch = -90, 89.99
        redraw()

    def load(*_):
        nonlocal scene, picture, bounds, model
        scene = picture = bounds = model = None
        redraw()
        core._TEX_CACHE.clear()
        canvas.delete("all")
        path = paths[pick.current()]
        try:
            if path.suffix in (".cast", ".glb"):
                model, info, notes = mesh(path, base)
                bounds = model.bounds()
                rebuild()
                label.set(info + " | Drag to orbit, right drag to pan, scroll to zoom" +
                          ("\nReview: " + " | ".join(notes[:4]) if notes else ""))
            else:
                picture, info = flat(path)
                label.set(info)
            reset()
        except Exception as exc:
            label.set("Cannot preview: " + str(exc))

    def press(e):
        last[:] = [e.x, e.y]

    def drag(e, pan=False):
        dx, dy = e.x-last[0], e.y-last[1]
        press(e)
        if pan:
            camera.pan(dx, dy, canvas.winfo_height())
        else:
            camera.yaw -= dx*.5
            camera.pitch = max(-89, min(89, camera.pitch + dy*.5))
        redraw()

    def zoom(factor):
        camera.dist = max(1, min(1e8, camera.dist*factor))
        redraw()

    ttk.Checkbutton(toolbar, text="Textures", variable=textured, command=rebuild).pack(side="left")
    ttk.Checkbutton(toolbar, text="Player clips", variable=clips, command=rebuild).pack(side="left")
    ttk.Checkbutton(toolbar, text="Wireframe", variable=wire, command=redraw).pack(side="left")
    ttk.Checkbutton(toolbar, text="Markers", variable=markers, command=redraw).pack(side="left")
    ttk.Button(toolbar, text="Top view", command=overhead).pack(side="left")
    ttk.Button(toolbar, text="Reset view", command=reset).pack(side="left", padx=8)
    pick.bind("<<ComboboxSelected>>", load)
    canvas.bind("<Configure>", redraw)
    for key in ("1", "3"):
        canvas.bind("<ButtonPress-" + key + ">", press)
        canvas.bind("<B" + key + "-Motion>", lambda e, k=key: drag(e, k=="3"))
    canvas.bind("<MouseWheel>", lambda e: zoom(.85 if e.delta > 0 else 1/.85))
    canvas.bind("<Button-4>", lambda e: zoom(.85))
    canvas.bind("<Button-5>", lambda e: zoom(1/.85))
    root.bind("<Escape>", lambda _: root.destroy())
    poll()
    load()


if __name__ == "__main__":
    import tkinter as tk
    from tkinter import messagebox
    root = tk.Tk()
    try:
        window(root, Path(sys.argv[1]).resolve(), Path(sys.argv[2]).absolute())
    except Exception as exc:
        messagebox.showerror("Preview unavailable", str(exc), parent=root)
        root.destroy()
    else:
        root.mainloop()
