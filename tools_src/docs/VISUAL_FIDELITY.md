# Blackwing Visual Fidelity

Use the **Testing, Recovery & Release** workspace in Blackwing Studio, **Side by Side** in Map Studio, or **Blackwing Visual Fidelity.exe**. For the Python desktop interface, run `py -3.12 tools\bw_visual_fidelity.pyw` with NumPy and Pillow installed.

## Compare a whole map

1. Choose **Folders**. Select a reference folder and a separate converted folder.
2. Use the same paths on both sides. For example, pair `Courtyard\spawn.png` with `Courtyard\spawn.png`. A second map can have a different `spawn.png` under its own folder. Letter case is ignored. The extension is part of the name.
3. Choose a report folder outside both input trees. The desktop app creates a new subfolder if the destination contains anything. Original screenshots stay in their own folders.
4. Leave **Max changed pixels (%)** blank for a descriptive report. Enter a number from 0 through 100 to flag views that exceed your limit.
5. Choose **Compare folders**. Missing, extra, invalid and unreviewed views appear first. Compared views follow in descending order of changed pixel share. Use **Find** to filter by part of a path, result or issue. **Cancel** keeps completed pairs and marks the rest unreviewed once comparison has begun.

**Heatmap** shows RGB differences in amber and transparency differences in violet. **Before / after** lets you drag a divider across a freshly compared pair. **Details** shows scores, hashes and the changed rectangle. Coordinates start at the top left and exclude the right and bottom endpoints. Display scaling never changes the pixels used for scores.

**Show report folder** opens the output location. Open `review.html` locally in a browser, including on a phone if the whole report folder was transferred. Keep `views` and `batch.json` beside it. Each compared view has its own `comparison.json` and `difference_heatmap.png`. **Open report** in the app reads either JSON report, including earlier single-pair reports. Reopened reports use local heatmaps and skip the original images. New reports include the heatmap hash, which the app checks before displaying it.

## Choose the evidence level

- **Images** compares one pair, including legacy screenshots. **Folders** compares supported images with matching names. Neither mode can determine camera alignment from pixels. Match the camera, resolution, exposure, lighting and settings before comparing.
- **Capture records** looks recursively for `capture.json`. Each file describes one pair. A complete report covers the records found, and cannot prove a planned view was captured. Use **Folders** with a known reference set to check coverage.
- Use **Save capture template** to start a record beside two different PNGs. When the current view uses two PNGs in the chosen folder, it fills in their names, hashes and resolution. Existing files are protected. If the PNGs are in separate folders, put copies together under different names before comparing them in **Images**.
- Complete `run_id`, `asset_or_map`, both UTC timestamps (for example, `2026-12-28T16:00:00Z`), and the build, asset and profile SHA-256 values. Record the actual camera transform, field of view, renderer and all of the listed settings separately on each side. The v2 template lives in `data/visual_qa/capture_metadata_v2.json`. A shared v1 camera block is insufficient for this mode.
- Only single-frame PNGs beside the record qualify. The tool checks screenshot bytes against their hashes, recorded resolution against decoded size, and equality of the two recorded camera and graphics blocks. It records differences between the declared build, asset or profile identifiers. It cannot independently check those external files or verify that a camera was recorded truthfully.
- Image results describe offline, decoded 8-bit RGBA. An identical pair does not establish a live game result, motion fidelity, performance, multiplayer support or native BO7 certification.

## Read the scores

A changed pixel is counted once if any RGB channel differs by more than 8 or alpha differs by more than 1 on a 0–255 scale. An image can differ below these cutoffs. **Identical** requires every decoded channel to match. RGB is measured even under transparency. The heatmap shows differences below the counting cutoffs too.

Local SSIM measures brightness structure using 11×11 windows where they fit. It uses smaller windows for small images and the global measure below three pixels on a side. Color can differ even if luminance is almost identical. Check the RGB and alpha metrics too. Each asset class needs its own review criteria.

## Command line

```powershell
py -3.12 tools\bw_visual_fidelity.py ref.png converted.png --out reports\pair
py -3.12 tools\bw_visual_fidelity.py --folders originals converted --out reports\run01
py -3.12 tools\bw_visual_fidelity.py --folders originals converted --max-change-pct 2 --out reports\run02
py -3.12 tools\bw_visual_fidelity.py --captures captures --out reports\run03
```

Use a new or empty destination for each set. Exit code 0 means all views were compared within any specified limit. Code 1 indicates an incomplete set or a view above the limit. Code 2 indicates invalid arguments, inputs or a write failure. The original single-pair command keeps its filenames and overwrites its own previous reports. Choose a new folder to keep earlier pair results.

Each set supports up to 500 views, 20,000 scanned entries per root and 32 folder levels. PNG, JPG/JPEG, BMP, TIF/TIFF and WebP files are supported in folder mode. Inputs are limited to 96 MiB, 16,777,216 pixels and 16,384 pixels per side. Multi-frame files and linked entries are rejected. Each capture record is limited to 64 KiB. Reopened JSON reports have an 8 MiB limit. No service, account or upload is required. Report names, hashes and heatmaps can reveal project details. Keep the folder private.

## December 28, 2026 release

Folder review, per-image capture records, the comparison slider and portable HTML are new. This release corrects precision loss on large, nearly uniform views, counts byte thresholds exactly and shows color swaps even when brightness matches. The original pair API, command and report keys remain available.

Blackwing contributors include Nebula Core for resources and technical assistance.
