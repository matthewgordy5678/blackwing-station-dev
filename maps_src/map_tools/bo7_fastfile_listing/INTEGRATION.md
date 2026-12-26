# INTEGRATION.md — for main-pc Claude to merge

**Do not apply automatically.** These are standalone-module + patch
deliveries for Claude to merge with edit locks, per the owner's rule
(2026-12-01): do NOT edit `lookalike.py`, `prop_match.py`,
`map_import.py`, `map_maker.pyw` or `map_maker_core.py` directly — this
delivery does not touch any of them. It touches only the two `re/`
readers, via the patches below. No repo files were edited here and
nothing was committed or pushed.

## Baseline

- Dev repo `matthewgordy5678/blackwing-station-dev`, file
  `tools_src/tools/re/bo7_ff_reader.py`, identical at commits `c2f86e7`
  and `700d62e` (11,595 bytes, verified by diff).
- `tools_src/tools/re/bo7_xsub_reader.py`, same commits.
- Both patches were generated with `diff -u` against those exact files
  and dry-run applied to pristine copies: both apply cleanly, and the
  patched files are byte-identical to the copies validated here.

## Patch 1 (main): `patches/bo7_ff_reader_zlib_lz4.patch`

Apply from the repo root (edit lock on the file first):

```bat
py -3.12 tools\edit_lock.py acquire tools_src\tools\re\bo7_ff_reader.py --owner Claude
patch -p1 < <path-to>\bo7_fastfile_listing\patches\bo7_ff_reader_zlib_lz4.patch
py -3.12 tools\edit_lock.py release tools_src\tools\re\bo7_ff_reader.py
```

(If `patch` is unavailable on Windows, apply the hunks by hand — the
anchors below are exact for the baseline file.)

### Anchors (baseline `bo7_ff_reader.py`, 293 lines)

| Hunk | Anchor | Change |
|---|---|---|
| Docstring | L11–13, `Blocks are decompressed with Oodle …` | Notes zlib (stdlib) + pure-Python LZ4, named errors |
| Imports | L21–24, `import argparse … import sys` | Adds `import zlib` |
| New code | After L34, `OODLE = {6, 7, 0xC, …}` | Adds `UnsupportedCompressionError`, `LZ4Error`, `_lz4_read_length`, `lz4_block_decompress`, `_zlib_block_decompress` (~110 lines, shared with `bo7_ff_listing.py` — keep the two in sync) |
| `decoder()` | L100–110 | Types 2/3 → zlib, 4/5 → pure-Python LZ4; Oodle-missing and unknown types now `raise UnsupportedCompressionError` instead of `sys.exit`; zstd on Python < 3.14 raises the same named error instead of an `ImportError` traceback. Stored (1) and zstd (0x12/0x13) behaviour otherwise unchanged |
| `main()` | L268, `dec = decoder(comp, a.oodle)` | Wrapped in `try/except UnsupportedCompressionError → sys.exit(str(e))` so the CLI exit stays clean |
| `main()` patch path | L281, `vc, nh, … = read_fp(fpb, a.oodle)` | Same wrap (`sys.exit("patch: …")`); `.fp` files using zlib/LZ4 now decode via the new code in `read_fp()` (L242, unchanged call site) |

### Behaviour changes to know about

- `decoder()` raising instead of exiting: any other caller of
  `decoder()` (only `main()` and `read_fp()` in the repo) gets a
  `ValueError` subclass it can catch. `bo7_xsub_reader.py` imports only
  `Oodle` from this file, so it is unaffected by patch 1.
- The zlib path tries the zlib wrapper first, then raw deflate as a
  fallback. Both failing raises `ValueError` naming the compression.
- The LZ4 path is strict: decoded length must equal the block header's
  uncompressed size, or it raises `LZ4Error`. There is no stored-block
  fallback in the patched reader (the standalone module has one behind
  `--allow-stored-lz4`; if a real LZ4 block ever turns out to be stored
  raw, that is the place to confirm it first).

## Patch 2 (optional): `patches/bo7_xsub_reader_lz4_optional.patch`

Same procedure, file `tools_src/tools/re/bo7_xsub_reader.py`. Two
hunks, anchors for the baseline file:

| Hunk | Anchor | Change |
|---|---|---|
| Import | L24, `from bo7_ff_reader import Oodle` | Also imports `lz4_block_decompress` (so patch 1 must be merged first, or the import fails) |
| `read_object()` | L75–80, `if comp == 0: … elif comp == 6:` | Adds `elif comp == 3: data = lz4_block_decompress(src, us)` — block compression 3 is LZ4 per the file's own docstring |

Note: `main()` in that file still constructs `Oodle(a.oodle)` for every
`extract`, even for LZ4-only objects; if `--oodle` is omitted that
construction fails before `read_object` runs. If you merge this patch,
consider passing `None` when no Oodle block is present (out of scope
here, left for you — do not silently change CLI behaviour).

## Standalone module

`bo7_ff_listing.py` is self-contained (stdlib only) and does not need
to live in the repo to be useful. If you want it in the repo, the
natural home is `tools_src/tools/re/bo7_ff_listing.py` next to the
readers, with `test_bo7_ff_listing.py` beside it. It duplicates the
container parsing from `bo7_ff_reader.py` deliberately (so it works
standalone); if both live in the repo, keep the LZ4 decoder in the two
files in sync — or, later, have the listing module import the decoder
from `bo7_ff_reader` when run from inside `re/` (not done here, to keep
the standalone copy working anywhere).

## Testing on Matthew's PC

1. `py -3.12 -I test_bo7_ff_listing.py` in the unzipped folder —
   expect `OK (skipped=1)` (the skip is the zstd round-trip; Python
   3.12 has no `compression.zstd`). Under `py -3.15` the zstd test
   should run instead of skipping.
2. After merging patch 1, re-run the repo reader on the synthetic
   files this delivery was validated with (rebuild them with the test
   builder if needed): a zlib `.ff` that used to print
   `compression 2 not handled` must now decompress.
3. **Real `.ff` validation (needs Matthew, read-only):** run
   `probe` on a real BO7 `.ff` from the game install, then `list`
   (or the patched reader's `decompress`) on a copy — never on the
   original, never upload or publish the file or its output, and never
   copy game files out of the install. Confirm which compression ids
   real zones actually use (the expectation from the task is zlib/LZ4
   zones exist; Oodle zones still need the DLL). If a real zlib block
   fails, capture the exact error message — do not hand-edit the
   decoder to force it through.
4. Do NOT test by launching BO7. This tool never needs the game
   running.

## What is still missing (needs Matthew, not more guessing)

A true asset table — see README.md. The two inputs that would unlock
it are on the owner's PC, not in the repo:

1. `C:\Tools\GrayWolf\app\zonekit\profiles\bo7\types.json`
   (type id → type name). `bo7_ff_listing.py --types <that file>`
   already loads it; it only annotates today.
2. The verified on-disk entry layout of the decompressed zone's asset
   table (entry stride, type-field offset/size, name pointer or hash
   offset), derived from the game's loader tables / zonekit tables —
   not from a string scan. Once that is written down, the listing
   module's `list_assets()` can grow a real `parse_xasset_table()`
   beside the string scan, and the tests can pin it with synthetic
   entries built to that layout.

Until then, the string-scan listing is the honest best effort, and its
report says so in every output.
