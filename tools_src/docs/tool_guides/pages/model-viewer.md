# Model Viewer
**Status:** Final — grounded in the registry entry and the tool's own help text at dev HEAD `b4b3578`.
**Tool:** `tools\model_viewer.pyw` · **Window:** Blackwing Model Viewer · **Category:** maps
**Registry:** `tools\registry\model_viewer.json`
**Source:** Registry model_viewer.json + tools\MODEL_VIEWER_EXE_BUILD.md. Note: the repo version at b4b3578 is the merged Model Viewer (imports model_viewer_core, uses Pillow) — not the earlier standalone Tk-only version.

## What it is for
Offline viewer and validator for Blackwing's converted models: open a model or a whole bundle, orbit it in 3D, compare LODs, check collision boxes, and run the checks to a green PASS or a red FAIL.

## When to use it
- You have a converted model (bw_model folder, bundle, or blackwing.model-folder) and want to see it and prove it is valid.
- You want LOD triangle counts, per-material toggles, collision boxes, or a side-by-side against the source OBJ.
- You want a headless check in a script (exit 0 PASS / 1 FAIL / 2 none found).

## Step by step
1. Open the Model Viewer.
2. Open a bw_model folder (mesh.json, lodN.bin, material.json, collision.json, textures, .cast from model_convert.py / visual_bundle.py / the offline converter), a whole bundle (bw_models index, which gives the model list), or a blackwing.model-folder (model.json + .glb — for example the staged bw_barrel).
3. In the 3D view: orbit, pan and zoom. The view decimates while you drag, so dragging stays smooth.
4. Switch LOD 0–3 and read the triangle counts and the drop against LOD0. Toggle materials one by one. Choose base-colour textures or flat shading. Turn on collision boxes (wireframe) and triangle edges.
5. Press Run checks. Green PASS or red FAIL, from: model_bundle_check, decoded geometry (index range, zero-area triangles), LOD totals against surface sums, view byte sizes, and UV collapse (the same rule as check_model_lod_uv.py).
6. Use Screenshot to save a PNG in data\model_viewer_shots.
7. For a side-by-side: source OBJ against the selected LOD. If there is no OBJ it falls back to LOD0 of the same model, and says so on the label.
8. Headless: py -3.12 tools\model_viewer_core.py check <path> — exit 0 PASS, 1 FAIL, 2 none found.
9. To build the exe: tools\model_viewer.spec plus build_model_viewer_exe.bat / .ps1 — see tools\MODEL_VIEWER_EXE_BUILD.md.

## What good output looks like
Run checks shows green PASS on every check, LOD counts drop sensibly from LOD0, and the screenshot in data\model_viewer_shots matches the model you opened.

## When it fails
- **A check shows red FAIL:** Read the named check: index range, zero-area triangles, LOD totals against surface sums, view byte sizes, or UV collapse. Fix the model (usually re-convert it) and check again.
- **Headless exit 2 — none found:** The path is wrong or holds no model. Point it at a bw_model folder, a bundle, or a model-folder.
- **The side-by-side label says it fell back to LOD0:** There is no source OBJ for this model. The comparison is LOD against LOD0 of the same model — still useful, but not a source comparison.

## What it does NOT do
- Local only: it never touches BO7, never installs anything, and never publishes anything.
- It does not make BO3 assets loadable in BO7. It only views and validates converted models offline.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Blackwing Model Viewer window
> State to capture: the staged bw_barrel open in the 3D view with the LOD panel showing triangle counts and Run checks green PASS
> Save as: `screenshots/model-viewer-01.png`
>
> No screenshot is included in this guide yet: there is no display in the
> offline build environment, so screenshots are never faked here. The PC
> operator captures this exact window and state — see
> [SCREENSHOT_CHECKLIST.md](../SCREENSHOT_CHECKLIST.md).

---
*Grounded in: Registry model_viewer.json + tools\MODEL_VIEWER_EXE_BUILD.md. Note: the repo version at b4b3578 is the merged Model Viewer (imports model_viewer_core, uses Pillow) — not the earlier standalone Tk-only version. If the tool has changed since this page was written, its current file in `tools\registry\` is right, not this page.*
