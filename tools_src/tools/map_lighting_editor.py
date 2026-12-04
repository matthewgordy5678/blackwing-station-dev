"""Offline lighting editor for Blackwing intermediate BO3 map packages.

Source light/entity values remain read-only. Preview changes are saved only to an
adjacent JSON sidecar; this tool does not compile BO7 lighting or write game files.
"""
from __future__ import annotations

import hashlib
import json
import math
import zipfile
from pathlib import Path
import tkinter as tk
from tkinter import colorchooser, filedialog, messagebox, ttk

SCHEMA = "blackwing.lighting_preview/1"
ENV_WORDS = ("worldspawn", "sun", "sky", "fog", "ambient", "reflection", "probe", "light_environment")


def load_lighting_package(package_path):
    """Read original light records and atmosphere-related entity key/values."""
    path = Path(package_path).resolve(strict=True)
    with zipfile.ZipFile(path) as zf:
        manifest = json.loads(zf.read("map_intermediate.json"))
        entities_doc = json.loads(zf.read("entities_lighting_collision.json"))
    if manifest.get("schema") != "blackwing.map_intermediate":
        raise ValueError("Unsupported Blackwing intermediate map package")
    lights = list(manifest.get("lights") or [])
    entities = list(entities_doc.get("entities") or [])
    atmosphere = []
    for row in entities:
        keys = row.get("keys") or {}
        classname = str(keys.get("classname", ""))
        if any(word in classname.casefold() for word in ENV_WORDS):
            # Keep the original key/value strings untouched. Only known light entity
            # classes are interpreted by the preview controls.
            atmosphere.append({"id": row.get("id"), "classname": classname, "keys": dict(keys)})
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    return {"package_path": str(path), "package_sha256": digest,
            "map": dict(manifest.get("map") or {}), "lights": lights,
            "atmosphere_entities": atmosphere,
            "lighting_fields": sorted({str(k) for row in lights for k in row.get("keys", {})}),
            "limits": {
                "source_light_records": len(lights),
                "atmosphere_entity_records": len(atmosphere),
                "preserved_but_not_compiled": ["directional shadow maps", "baked lightmaps", "reflection probes",
                    "skybox rendering", "fog/volumetrics", "bloom and color grading", "BO7 lighting registration"],
                "note": "Only source records present in the package are shown. Missing fields are not synthesized."}}


def _number(value):
    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except (TypeError, ValueError):
        return None


def preview_light(light, override=None):
    """Return display values while retaining the exact source record separately."""
    override = override or {}
    source = light.get("keys") or {}
    origin = light.get("origin") or (0, 0, 0)
    color_raw = override.get("color", light.get("color"))
    try:
        color = [float(x) for x in str(color_raw).replace(",", " ").split()]
        if len(color) < 3:
            raise ValueError
        rgb = [max(0.0, min(1.0, x)) for x in color[:3]]
    except (TypeError, ValueError):
        rgb = [1.0, 0.84, 0.55]
    intensity = _number(override.get("intensity", light.get("intensity")))
    radius = _number(override.get("radius", light.get("radius")))
    return {"entity": light.get("entity"), "origin": list(origin), "color": rgb,
            "intensity": intensity, "radius": radius,
            "source_fields": {k: source.get(k) for k in ("_color", "intensity", "radius") if k in source},
            "preview_scale_is_approximation": intensity is None or radius is None}


def build_sidecar(data, overrides):
    return {"schema": SCHEMA, "package_sha256": data["package_sha256"],
            "source_map": data["map"].get("name"), "source_read_only": True,
            "preview_overrides": {str(k): dict(v) for k, v in overrides.items()},
            "bo7_native_lighting_compiled": False,
            "note": "Desktop preview adjustments only; original BO3 records and package are unchanged."}


def save_sidecar(data, overrides, output_path):
    output = Path(output_path).resolve()
    if output == Path(data["package_path"]).resolve():
        raise ValueError("Lighting preview sidecars must not overwrite the source map package")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(build_sidecar(data, overrides), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return output


class LightingEditor:
    def __init__(self, parent, package_path):
        self.data = load_lighting_package(package_path)
        self.overrides = {}
        self.current = None
        self.compare_source = False
        self.win = tk.Toplevel(parent)
        self.win.title("BO3 Lighting Editor — offline preview")
        self.win.geometry("1000x690")
        self.win.minsize(800, 540)
        bar = ttk.Frame(self.win, padding=8); bar.pack(fill="x")
        ttk.Label(bar, text=f"{self.data['map'].get('name', Path(package_path).stem)} — {len(self.data['lights'])} source lights").pack(side="left")
        ttk.Button(bar, text="Compare source / preview", command=self.toggle_compare).pack(side="right")
        body = ttk.Frame(self.win); body.pack(fill="both", expand=True, padx=8, pady=4)
        self.canvas = tk.Canvas(body, bg="#111827", highlightthickness=0, width=650)
        self.canvas.pack(side="left", fill="both", expand=True)
        panel = ttk.Frame(body, padding=10); panel.pack(side="right", fill="y")
        ttk.Label(panel, text="Source entity keys are preserved").pack(anchor="w")
        self.list = tk.Listbox(panel, width=36, height=13); self.list.pack(fill="x", pady=6)
        for i, light in enumerate(self.data["lights"]):
            self.list.insert("end", f"{light.get('entity','light')}  @  {light.get('origin')}")
        self.list.bind("<<ListboxSelect>>", self._pick)
        ttk.Label(panel, text="Preview overrides (sidecar only)").pack(anchor="w", pady=(8, 3))
        self.intensity = tk.StringVar(); self.radius = tk.StringVar(); self.color = tk.StringVar()
        for label, var in (("Intensity", self.intensity), ("Radius", self.radius), ("Color (source RGB)", self.color)):
            row = ttk.Frame(panel); row.pack(fill="x", pady=2)
            ttk.Label(row, text=label, width=18).pack(side="left")
            ttk.Entry(row, textvariable=var, width=16).pack(side="left", fill="x", expand=True)
        buttons = ttk.Frame(panel); buttons.pack(fill="x", pady=8)
        ttk.Button(buttons, text="Update preview", command=self.apply).pack(side="left")
        ttk.Button(buttons, text="Reset light", command=self.reset_light).pack(side="left", padx=4)
        ttk.Button(panel, text="Save preview sidecar…", command=self.save).pack(fill="x", pady=4)
        self.note = tk.Text(panel, width=40, height=13, wrap="word")
        self.note.pack(fill="both", expand=True, pady=6)
        self.note.insert("1.0", self._limitations_text()); self.note.configure(state="disabled")
        self.canvas.bind("<Configure>", lambda _e: self.draw())
        self.draw()
        if self.data["lights"]:
            self.list.selection_set(0); self._pick()

    def _limitations_text(self):
        limits = self.data["limits"]["preserved_but_not_compiled"]
        return ("Source environment entities: %d\n\n" % self.data["limits"]["atmosphere_entity_records"]
                + "Requires a verified BO7 pipeline: " + ", ".join(limits) + ".\n\n"
                + "This canvas is a top-down light-radius diagnostic, not a full 3D render or BO7 preview.")

    def _pick(self, _event=None):
        sel = self.list.curselection()
        if not sel: return
        self.current = sel[0]; light = self.data["lights"][self.current]
        override = self.overrides.get(str(light.get("entity")), {})
        self.intensity.set(str(override.get("intensity", light.get("intensity") or "")))
        self.radius.set(str(override.get("radius", light.get("radius") or "")))
        self.color.set(str(override.get("color", light.get("color") or "")))
        self.draw()

    def apply(self):
        if self.current is None: return
        light = self.data["lights"][self.current]; key = str(light.get("entity"))
        changes = {}
        for name, raw in (("intensity", self.intensity.get()), ("radius", self.radius.get())):
            if raw.strip():
                value = _number(raw)
                if value is None or value < 0:
                    messagebox.showerror("Lighting preview", f"{name.title()} must be a non-negative number.", parent=self.win); return
                changes[name] = value
        if self.color.get().strip(): changes["color"] = self.color.get().strip()
        self.overrides[key] = changes; self.draw()

    def reset_light(self):
        if self.current is None: return
        self.overrides.pop(str(self.data["lights"][self.current].get("entity")), None); self._pick()

    def toggle_compare(self):
        self.compare_source = not self.compare_source; self.draw()

    def draw(self):
        c = self.canvas; c.delete("all"); w, h = max(c.winfo_width(), 100), max(c.winfo_height(), 100)
        lights = self.data["lights"]
        if not lights:
            c.create_text(w/2, h/2, text="No source light entities found in this map package", fill="white"); return
        pts = [tuple(float((row.get("origin") or [0,0,0])[i] or 0) for i in (0,1)) for row in lights]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        span = max(max(xs)-min(xs), max(ys)-min(ys), 1.0); scale = min((w-60)/span, (h-60)/span)
        def xy(p): return (w/2+(p[0]-(min(xs)+max(xs))/2)*scale, h/2-(p[1]-(min(ys)+max(ys))/2)*scale)
        for i, light in enumerate(lights):
            p = xy(pts[i]); values = preview_light(light, self.overrides.get(str(light.get("entity"))))
            rad = values["radius"]
            rr = max(5, min(120, float(rad or 80)*scale*.08))
            if self.compare_source and str(light.get("entity")) in self.overrides:
                c.create_oval(p[0]-rr,p[1]-rr,p[0]+rr,p[1]+rr,outline="#ffffff",dash=(3,3))
                values = preview_light(light)
            col = "#"+"".join(f"{int(255*x):02x}" for x in values["color"])
            selected = i == self.current; r = max(4, rr*.17)
            c.create_oval(p[0]-rr,p[1]-rr,p[0]+rr,p[1]+rr,outline=col,width=2)
            c.create_oval(p[0]-r,p[1]-r,p[0]+r,p[1]+r,fill=col,outline="#ffffff" if selected else col,width=2)
            c.create_text(p[0]+r+3,p[1]-r-2,text=str(light.get("entity", "light")),fill="#e5e7eb",anchor="sw")
        c.create_text(12, 12, text="Top-down preview • radius visualization is scaled for readability", fill="#cbd5e1", anchor="nw")

    def save(self):
        path = filedialog.asksaveasfilename(parent=self.win, title="Save lighting preview overrides",
            initialfile=Path(self.data["package_path"]).stem + ".lighting-preview.json",
            defaultextension=".json", filetypes=(("Lighting preview sidecar", "*.json"),))
        if path:
            try:
                save_sidecar(self.data, self.overrides, path)
            except (OSError, ValueError) as exc:
                messagebox.showerror("Lighting preview", str(exc), parent=self.win)
                return
            messagebox.showinfo("Lighting preview", "Saved preview-only settings. Original map source/package is unchanged.", parent=self.win)


def open_editor(parent, package_path):
    return LightingEditor(parent, package_path)
