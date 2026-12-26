# extract_room_import_guard — importing extract_room_sources no longer runs the job

Fixes audit round 2, finding 9 (companion):
`tools_src/tools/extract_room_sources.py` (49 lines) ran its whole job at
import time — a module-level loop over `JOBS` that raised `SystemExit` on a
missing input. Any tool that imported it (to reuse `JOBS` / `OUT`, or a test)
executed the extraction or died.

## What it does

- The whole job (loop over `JOBS`, room slicing, manifest write, prints)
  moved into `main()`, returning 0. `if __name__ == "__main__": raise
  SystemExit(main())` runs it as a script, exactly as before (same messages,
  same `SystemExit("Missing source input for ...")` on a missing input).
- Importing the module now does nothing but load code and read the paths
  config (`BO3` / `JOBS` / `OUT` stay module-level constants — they only
  resolve paths, they do no work). No files are created, nothing is printed,
  nothing is raised, even when every input is missing.
- No other behaviour changed: same inputs, same outputs, same manifest
  format, same room-file format.

## What it will NOT do

- It does not change what the tool extracts, and it does not make BO7 load
  any BO3 model. The `map_to_radiant` import at module top is unchanged
  (loading a sibling module is what imports do).

## Files

| file | what it is |
|---|---|
| `extract_room_sources.py` | full patched copy (for testing; Claude merges the patch, not the copy) |
| `extract_room_sources.patch` | the merge patch (job loop -> `main()`) |
| `test_extract_room_import_guard.py` | 14 checks, all offline on synthetic inputs |
| `README.md` | this file |
| `INTEGRATION.md` | install steps for main-pc Claude |

## Tests

```
python3 test_extract_room_import_guard.py [--repo-tools <tools_src/tools>]
```

14 PASS, `ALL TESTS PASSED` (12 standalone + 2 repo checks with
`--repo-tools`: patch applies cleanly, and the OLD copy provably raises
`SystemExit` at import with missing inputs). Without `--repo-tools` those
two SKIP with a message. Covered: import with missing inputs (no raise, no
output, no files), `main()` end to end on fake inputs (3 room files +
manifest + missing-room warning), `main()` still failing loudly on a
missing input, and both script runs (exit non-zero / exit 0).
