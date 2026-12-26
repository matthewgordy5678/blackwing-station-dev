# INTEGRATION — extract_room_import_guard

**For main-pc Claude to merge — do not apply automatically.** These steps run
on the main PC (Windows). Nothing here touches BO7 or the game.

## 1. Apply the patch (dry-run first)

From the dev repo root:

```bat
cd tools_src\tools
git apply --check extract_room_sources.patch
git apply extract_room_sources.patch
```

The patch was verified `git apply --check` clean against the public dev repo
copy fetched 2026-12-01. If the hunk fails, do **not** force it — the anchor
is below; apply it by hand and re-run the tests.

### Anchor (exact text the patch expects)

`extract_room_sources.py`: the whole module-level block from
`summary = []` through the final `print(f"Wrote {len(summary)} room source
files and manifest: {manifest}")` (the `for name, map_path, sheets in JOBS:`
loop and the manifest write).

## 2. Run the tests

```bat
py -3.12 test_extract_room_import_guard.py --repo-tools tools_src\tools
```

Expected: **14 passed, 0 failed**. Without `--repo-tools` the two repo
checks skip (12 passed).

## 3. Verify on Matthew's PC

1. `py -3.12 -c "import tools.extract_room_sources"` (or the repo's usual
   import path) — returns immediately, creates nothing. Before this patch it
   ran the extraction or raised `SystemExit`.
2. `py -3.12 tools\extract_room_sources.py` — runs the job as before
   (same output files + manifest).

## 4. Rollback

`git apply -R extract_room_sources.patch`.
