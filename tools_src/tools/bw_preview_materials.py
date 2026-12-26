"""Read-only map materials and a perspective-correct CPU preview for converted meshes."""
import base64
import io
import math
from urllib.parse import unquote

import numpy as np
from PIL import Image, ImageDraw
import model_viewer_core as core


def materials(model, path, base, doc, binary, local, notes):
    # Limit total decoded preview textures on maps with large material tables.
    side = min(512, max(32, int(math.sqrt((32 << 20) / max(1, len(doc.get("materials", [])))))))
    for i, material in enumerate(doc.get("materials", [])):
        name = material.get("name") or str(i)
        pbr = material.get("pbrMetallicRoughness", {})
        mat = model.materials[str(i)] = {"name": name}
        if name.lower().startswith(("bw_clip_", "clip_player", "playerclip")):
            model.meta.setdefault("collision", []).append(str(i))
        factor = pbr.get("baseColorFactor", [1, 1, 1, 1])
        mat["tint"] = np.clip(np.asarray(factor[:3], float), 0, 1)
        mat["mask"] = material.get("alphaCutoff", .5) if material.get("alphaMode") == "MASK" else None
        ref = pbr.get("baseColorTexture")
        if not ref:
            continue
        try:
            texture = doc["textures"][ref["index"]]
            image = doc["images"][texture["source"]]
            uri = image.get("uri", "")
            if uri.startswith("data:image/") and ";base64," in uri:
                source = io.BytesIO(base64.b64decode(uri.split(",", 1)[1], validate=True))
            elif uri:
                rel = unquote(uri).replace(chr(92), "/")
                if ":" in rel or rel.startswith("/"):
                    raise ValueError("external texture")
                source = local(base, path.parent / rel)
            else:
                view = doc["bufferViews"][image["bufferView"]]
                start = view.get("byteOffset", 0)
                source = io.BytesIO(binary[start:start + view["byteLength"]])
            with Image.open(source) as src:
                src.thumbnail((side, side))
                mat["image"] = src.convert("RGBA")
        except (OSError, KeyError, IndexError, TypeError, ValueError, NotImplementedError):
            notes.add(name + ": missing or unreadable albedo")


def raster(model, camera, width, height, hidden=(), cancelled=lambda: False):
    """Resolve visible pixels by inverse depth, interpolating UV/z before wrapping."""
    rgb = np.empty((height, width, 3), dtype=np.uint8)
    rgb[:] = core.BG
    depth = np.zeros((height, width))
    eye, right, up, forward = camera.basis()
    rotation = np.stack((right, up, forward))
    focal = min(width, height) / (2 * math.tan(math.radians(camera.fov / 2)))
    light = -forward + .6 * up - .4 * right
    light /= np.linalg.norm(light)
    for surface in model.lods[0]:
        if surface.material in hidden or not len(surface.idx):
            continue
        mat = model.materials.get(surface.material, {})
        tex = np.asarray(mat["image"]) if "image" in mat else core._texture(mat)
        tint = mat.get("tint", 1)
        color = core.material_colour(surface.material)
        positions = (surface.pos - eye) @ rotation.T
        z = positions[:, 2]
        faces = surface.idx[(z[surface.idx] > max(.01, camera.dist * .0001)).all(axis=1)]
        if not len(faces):
            continue
        xyz = positions[faces]
        inv = 1. / xyz[:, :, 2]
        x = width / 2 + focal * xyz[:, :, 0] * inv
        y = height / 2 - focal * xyz[:, :, 1] * inv
        x0 = np.clip(np.floor(x.min(axis=1)), 0, width).astype(int)
        x1 = np.clip(np.ceil(x.max(axis=1)), 0, width).astype(int)
        y0 = np.clip(np.floor(y.min(axis=1)), 0, height).astype(int)
        y1 = np.clip(np.ceil(y.max(axis=1)), 0, height).astype(int)
        triangles = surface.pos[faces]
        normals = np.cross(triangles[:, 1]-triangles[:, 0], triangles[:, 2]-triangles[:, 0])
        shade = .4 + .6 * np.abs(normals @ light) / np.maximum(1e-12, np.linalg.norm(normals, axis=1))
        denom = (y[:,1]-y[:,2])*(x[:,0]-x[:,2]) + (x[:,2]-x[:,1])*(y[:,0]-y[:,2])
        for i in np.flatnonzero((x1>x0) & (y1>y0) & (np.abs(denom) > .1)):
            if cancelled():
                return None
            a, b, c = x[i]
            d, e, f = y[i]
            for top in range(y0[i], y1[i], 96):
                if cancelled():
                    return None
                yy, xx = np.ogrid[top:min(top+96,y1[i]), x0[i]:x1[i]]
                px, py = xx+.5-c, yy+.5-f
                u = ((e-f)*px + (c-b)*py) / denom[i]
                v = ((f-d)*px + (a-c)*py) / denom[i]
                w = 1-u-v
                iz = u*inv[i,0] + v*inv[i,1] + w*inv[i,2]
                region = depth[top:top+len(yy), x0[i]:x1[i]]
                iy, ix = np.nonzero((u>=-1e-7) & (v>=-1e-7) & (w>=-1e-7) & (iz>region))
                if not len(iy):
                    continue
                if tex is not None and surface.has_uv:
                    weights = np.stack([q[iy,ix] for q in (u,v,w)], axis=1)
                    uv = (weights*inv[i]) @ surface.uv[faces[i]] / iz[iy,ix,None]
                    if surface.uv_flip:
                        uv[:,1] *= -1
                    tx, ty = ((uv % 1) * (tex.shape[1], tex.shape[0])).astype(int).T
                    sample = tex[ty, tx]
                    if mat.get("mask") is not None and sample.shape[1] == 4:
                        keep = sample[:,3] >= mat["mask"]*255
                        iy, ix, sample = iy[keep], ix[keep], sample[keep]
                    pixels = sample[:,:3] * tint
                else:
                    pixels = color
                region[iy,ix] = iz[iy,ix]
                rgb[iy+top,ix+x0[i]] = np.clip(pixels * shade[i], 0, 255)
    return Image.fromarray(rgb)


PINS = {
    "zombie_spawn": ("Zombie", "#ff795e"), "door": ("Door", "#ffce57"),
    "spawn_player": ("Player", "#57efc3"), "power": ("Power", "#6fc2ff"),
    "pap": ("Pack-a-Punch", "#e5a6ff"),
}


def overlay(image, model, camera):
    points = model.meta.get("points", {})
    if not points:
        return
    eye, right, up, forward = camera.basis()
    w, h = image.size
    focal = min(w, h) / (2 * math.tan(math.radians(camera.fov / 2)))
    draw = ImageDraw.Draw(image)
    left = 12
    for role, (text, color) in PINS.items():
        if not points.get(role):
            continue
        pos = np.asarray(points[role]) - eye
        z = pos @ forward
        visible = z > .01
        pos, z = pos[visible], z[visible]
        x = w/2 + focal * (pos @ right) / z
        y = h/2 - focal * (pos @ up) / z
        radius = 2 if role == "zombie_spawn" else 4
        for a, b in zip(x, y):
            if 0 <= a < w and 0 <= b < h:
                draw.ellipse((a-radius,b-radius,a+radius,b+radius), fill=color, outline="#171d27")
        legend = f"{text} {len(points[role])}"
        end = left + int(draw.textlength(legend)) + 16
        draw.rectangle((left, 10, end, 33), fill="#141c28")
        draw.text((left+8, 15), legend, fill=color)
        left = end
