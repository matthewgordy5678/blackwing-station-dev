"""Render transparent directional sprites from a GLB/glTF prop with Blender."""

import argparse
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def render(source, folder, views, pixels):
    import bpy
    from mathutils import Vector

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(source))
    scene = bpy.context.scene
    points = [
        obj.matrix_world @ Vector(corner)
        for obj in scene.objects if obj.type == "MESH" and obj.data.polygons
        for corner in obj.bound_box
    ]
    if not points:
        raise ValueError("The source has no mesh faces to render.")
    low = Vector(tuple(min(p[i] for p in points) for i in range(3)))
    high = Vector(tuple(max(p[i] for p in points) for i in range(3)))
    center = (low + high) / 2
    radius = max((p - center).length for p in points)
    if not math.isfinite(radius) or radius <= 0:
        raise ValueError("The source mesh has invalid bounds.")

    for obj in list(scene.objects):
        if obj.type == "LIGHT":
            bpy.data.objects.remove(obj, do_unlink=True)

    camera = bpy.data.objects.new("Sprite Camera", bpy.data.cameras.new("Sprite Camera"))
    scene.collection.objects.link(camera)
    scene.camera = camera
    camera.data.type = "ORTHO"
    camera.data.ortho_scale = radius * 2.22
    camera.data.clip_start = radius / 1000
    camera.data.clip_end = radius * 16

    # Use base color without baking scene lighting. The existing glTF
    # surface shader keeps alpha cutouts and transparency intact.
    scene.world = None
    for material in bpy.data.materials:
        if not material.use_nodes:
            continue
        links = material.node_tree.links
        for node in material.node_tree.nodes:
            if node.type != "BSDF_PRINCIPLED":
                continue
            base = node.inputs["Base Color"]
            emission = node.inputs["Emission Color"]
            strength = node.inputs["Emission Strength"]
            for socket in (emission, strength):
                for link in list(socket.links):
                    links.remove(link)
            emission.default_value = base.default_value
            if base.is_linked:
                links.new(base.links[0].from_socket, emission)
            strength.default_value = 1.0
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 12
    scene.cycles.use_denoising = True
    scene.render.film_transparent = True
    scene.render.resolution_x = scene.render.resolution_y = pixels
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.view_settings.view_transform = "Standard"

    elevation = 12
    pitch = math.radians(elevation)
    frames = []
    for index in range(views):
        azimuth = index * 360 / views
        angle = math.radians(azimuth)
        direction = Vector((math.cos(angle) * math.cos(pitch),
                            math.sin(angle) * math.cos(pitch), math.sin(pitch)))
        camera.location = center + direction * (radius * 3)
        camera.rotation_euler = (-direction).to_track_quat("-Z", "Y").to_euler()
        filename = f"view_{index:02d}.png"
        scene.render.filepath = str(folder / filename)
        bpy.ops.render.render(write_still=True)
        frames.append({"image": filename, "azimuth_deg": azimuth})

    manifest = {
        "format": "blackwing_directional_sprite", "version": 1, "source": source.name,
        "pixels": [pixels, pixels], "elevation_deg": elevation,
        "azimuth_convention": "Camera position from +X toward +Y in Blender Z-up coordinates",
        "bounds_min": list(low), "bounds_max": list(high),
        "image_center_above_ground": float(center.z - low.z),
        "orthographic_width": float(camera.data.ortho_scale),
        "units": "Blender scene units after glTF import",
        "views": frames,
        "runtime": "Offline sprite data. Display on an in-world surface in BO7 is unverified.",
    }
    (folder / "sprites.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def cast_to_preview_glb(source, work):
    from PIL import Image
    from asset_codecs import dds_to_png
    from bo3_asset_port import write_glb
    from prop_match import read_cast

    meshes = read_cast(str(source))
    converted = {}
    missing = set()
    for mesh in meshes:
        mesh["tuv"] = mesh["tris"]
        texture = mesh.get("tex")
        if not texture:
            continue
        path = Path(texture)
        if not path.is_file():
            missing.add(texture)
            continue
        if path.suffix.lower() == ".png":
            continue
        if path not in converted:
            png = work / f"base_color_{len(converted)}.png"
            try:
                with Image.open(path) as image:
                    image.convert("RGBA").save(png)
            except (OSError, NotImplementedError):
                if path.suffix.lower() != ".dds":
                    raise
                dds_to_png(path, png)
            converted[path] = png
        mesh["tex"] = str(converted[path])
    if missing:
        print(f"Note: {len(missing)} referenced texture(s) missing from the CAST export.", flush=True)
    model = work / (source.stem + ".glb")
    write_glb(meshes, str(model))
    return model


def graywolf_preview(exe, source, output):
    from PIL import Image

    if not exe.is_file() or source.suffix.lower() != ".glb" or output.suffix.lower() != ".png":
        raise ValueError("GrayWolf preview requires GrayWolf.exe, a GLB input, and a PNG output.")
    with tempfile.TemporaryDirectory(prefix=".preview-", dir=output.parent) as temp:
        png = Path(temp) / "preview.png"
        result = subprocess.run(
            [str(exe), "render-glb-png", str(source), "--out", str(png)],
            cwd=temp, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace",
            env=dict(os.environ, GRAYWOLF_NO_UPDATE="1"), timeout=120,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if result.returncode or not png.is_file():
            raise ValueError("GrayWolf could not render this model. Use a version with render-glb-png.\n"
                             + (result.stderr or result.stdout)[-1200:])
        with Image.open(png, formats=["PNG"]) as image:
            image.verify()
        if output.exists():
            raise FileExistsError(f"Output file already exists: {output}")
        png.rename(output)
    print(f"Exported GrayWolf preview to {output}")


def main():
    from import_sources import find_blender

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="GLB, glTF or CAST model with its textures")
    parser.add_argument("output", type=Path, help="New sprite directory or preview PNG")
    parser.add_argument("--views", type=int, choices=(8, 16), default=8)
    parser.add_argument("--pixels", type=int, choices=(256, 512, 1024), default=512)
    parser.add_argument("--blender", help="Path to blender.exe")
    parser.add_argument("--graywolf", type=Path, help="Render a single PNG using this GrayWolf.exe")
    args = parser.parse_args()
    source, output = args.source.resolve(), args.output.resolve()
    if source.suffix.lower() not in (".glb", ".gltf", ".cast") or not source.is_file():
        parser.error("Choose an existing GLB, glTF, or CAST file.")
    if output.exists() or not output.parent.is_dir():
        parser.error("Choose a new output under an existing folder.")
    if args.graywolf:
        try:
            graywolf_preview(args.graywolf.resolve(), source, output)
        except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
            parser.exit(1, f"GrayWolf preview failed: {exc}\n")
        return
    blender = find_blender(args.blender or "")
    if not blender:
        parser.error("Blender was not found. Install it or pass --blender.")

    try:
        with tempfile.TemporaryDirectory(prefix=".sprite-", dir=output.parent) as temp:
            work = Path(temp)
            model = cast_to_preview_glb(source, work) if source.suffix.lower() == ".cast" else source
            frames = work / "frames"
            frames.mkdir()
            print(f"Rendering {args.views} views of {source.name} in Blender...", flush=True)
            command = [
                blender, "-b", "--factory-startup", "--disable-autoexec", "--python-exit-code", "1",
                "--python", str(Path(__file__).resolve()), "--",
                str(model), str(frames), str(args.views), str(args.pixels),
            ]
            result = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                    encoding="utf-8", errors="replace", timeout=1800,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            manifest = frames / "sprites.json"
            if result.returncode or not manifest.is_file() or len(list(frames.glob("view_*.png"))) != args.views:
                raise ValueError("Blender did not finish the sprite set.\n" + (result.stderr or result.stdout)[-2400:])
            if source != model:
                data = json.loads(manifest.read_text(encoding="utf-8"))
                data["source"] = source.name
                manifest.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
            if output.exists():
                raise FileExistsError(f"Output folder already exists: {output}")
            frames.rename(output)
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as exc:
        parser.exit(1, f"Sprite export failed: {exc}\n")
    print(f"Exported {args.views} transparent PNGs and sprites.json to {output}")


if __name__ == "__main__":
    if "--" in sys.argv:
        model, destination, count, size = sys.argv[sys.argv.index("--") + 1:]
        render(Path(model), Path(destination), int(count), int(size))
    else:
        main()
