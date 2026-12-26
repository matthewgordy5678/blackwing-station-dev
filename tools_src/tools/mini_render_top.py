"""Blender 5.2 headless top-down orthographic renderer for BO3 / own-map minimaps.

Usage:
  blender -b --factory-startup -P tools/mini_render_top.py -- <glb_path> <out_png> <x0> <y1> <side> <px> <cam_z> <clip_end>

Renders the map from straight above with an orthographic camera sliced at `cam_z` (just below ceilings for indoor maps)
so real textured floors, decks, corridors, and walls appear cleanly like Toontown's minimap.
"""
import math
import os
import sys
import bpy

args = sys.argv[sys.argv.index("--") + 1:]
glb_path = str(args[0])
out_png = str(args[1])
x0 = float(args[2])
y1 = float(args[3])
side = float(args[4])
px = int(args[5])
cam_z = float(args[6]) if len(args) > 6 else 180.0
clip_end = float(args[7]) if len(args) > 7 else 900.0

bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete()

bpy.ops.import_scene.gltf(filepath=glb_path)

for o in bpy.data.objects:
    low = o.name.lower()
    if any(k in low for k in ("sky", "clip", "caulk", "nodraw", "portal", "trigger", "volume")):
        o.hide_render = True

for m in bpy.data.materials:
    if not m.use_nodes or not m.node_tree:
        continue
    bsdf = next((n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf and "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.05

s = bpy.context.scene
s.render.engine = "BLENDER_WORKBENCH"
s.display.shading.light = "STUDIO"
s.display.shading.color_type = "TEXTURE"
s.display.shading.show_backface_culling = False
s.render.resolution_x = px
s.render.resolution_y = px
s.view_settings.view_transform = "Standard"
s.render.film_transparent = True

cam = bpy.data.cameras.new("mini_cam")
cam.type = "ORTHO"
cam.ortho_scale = side
cam.clip_start = 1.0
cam.clip_end = clip_end
cam_obj = bpy.data.objects.new("mini_cam", cam)
cam_obj.location = (x0 + side / 2.0, y1 - side / 2.0, cam_z)
s.collection.objects.link(cam_obj)
s.camera = cam_obj

os.makedirs(os.path.dirname(os.path.abspath(out_png)), exist_ok=True)
s.render.filepath = out_png
bpy.ops.render.render(write_still=True)
print("TOP_OK", out_png, flush=True)
