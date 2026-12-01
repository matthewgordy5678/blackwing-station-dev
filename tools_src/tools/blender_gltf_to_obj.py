"""Run in background Blender to stage a static glTF scene for Visual Bundle."""
import re
import sys
from pathlib import Path

import bpy


IMAGE_SUFFIXES = {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp"}
SKY_NAME = re.compile(r"(^|[_/])sky(box|dome|_\d+|$)|^sky_", re.I)
GENERIC_NODE_NAME = re.compile(r"^(prop|node|instance|inst|object|mesh)?[_ ]?\d*$", re.I)


def main():
    source, destination, sky = sys.argv[sys.argv.index("--") + 1:]
    destination = Path(destination)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=source, import_pack_images=True)

    bpy.ops.object.select_all(action="DESELECT")
    for obj in bpy.context.scene.objects:
        if obj.type != "MESH":
            continue
        name = obj.data.name if GENERIC_NODE_NAME.match(obj.name) else obj.name
        if sky == "keep" or not SKY_NAME.search(name):
            obj.select_set(True)

    for index, image in enumerate(bpy.data.images):
        if not image.packed_file:
            continue
        suffix = IMAGE_SUFFIXES.get(image.file_format)
        if suffix is None:
            raise ValueError("Unsupported glTF image format: %s (%s)" % (image.name, image.file_format))
        # Use a unique basename even if two embedded images shared a display name.
        path = destination.parent / ("texture_%04d%s" % (index, suffix))
        path.write_bytes(image.packed_file.data)
        image.unpack(method="REMOVE")
        image.filepath = str(path)

    # Output in the original glTF coordinate frame. Visual Bundle applies the
    # same unit, axis, and host placement settings that were used for map import.
    bpy.ops.wm.obj_export(filepath=str(destination), forward_axis="NEGATIVE_Z", up_axis="Y",
                          export_uv=True, export_normals=True, export_materials=True,
                          export_triangulated_mesh=True, path_mode="RELATIVE",
                          export_pbr_extensions=True, export_selected_objects=True)


if __name__ == "__main__":
    main()
