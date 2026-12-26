# BO7 fastfile listing — Blackwing Station

**This does NOT make BO7 load BO3 models, characters or weapons in-game.**
There is no supported model/character/weapon loader in Kronos v1.42, and
nothing here creates one. This is offline research/listing tooling only:
read a BO7 fastfile container, decompress its blocks, and list the
asset-name strings inside the decompressed zone. It never touches BO7,
never writes a fastfile, never packs an asset, never injects anything,
never works around anti-tamper. Tests use synthetic data only — no real
game fastfiles and no game assets are included.

## What was wrong

`tools_src/tools/re/bo7_ff_reader.py` (dev repo, commits `c2f86e7` /
`700d62e` — the file is identical in both) could only decompress Oodle,
zstd and stored blocks. A `.ff` using zlib (types 2/3) or LZ4 (types 4/5)
exited with `compression N not handled`, even though zlib is in the
standard library. And it decompressed a zone to raw bytes but nothing
parsed any asset table, so there was no way to list what a fastfile
contains.

## What this delivers

| Compression | Id | Before | Now |
|---|---|---|---|
| none / stored | 1 | handled | handled (unchanged) |
| zlib_size | 2 | `not handled` | **handled — stdlib `zlib`** |
| zlib_speed | 3 | `not handled` | **handled — stdlib `zlib`** (same codec; size/speed is only a compression level) |
| lz4hc | 4 | `not handled` | **handled — pure-Python LZ4 block decoder** (no new dependency) |
| lz4 | 5 | `not handled` | **handled — same decoder** |
| kraken / leviathan / mermaid / selkie (Oodle) | 6, 7, 0xC–0x11 | DLL only | **unchanged: needs `--oodle <oo2core_8_win64.dll>`** (the game's own DLL, read-only) |
| zstd_size / zstd_speed | 0x12 / 0x13 | Python 3.14+ only | **unchanged**: works on Python 3.14+ (`compression.zstd`); on older Pythons it now raises a named error instead of an `ImportError` traceback |
| anything else | — | `sys.exit` | **`UnsupportedCompressionError` naming the type — never a silent skip** |

Why these decodings are correct (checked against the public reference,
not guessed):

- **zlib (2/3):** atian-cod-tools `fastfile_data_iw.cpp`
  (`GetFastFileCompressionAlgorithm`) maps both ids to `COMP_ZLIB` with no
  window-bits flag, and `GetZlibWindow` then gives window bits 15 — the
  standard zlib wrapper. Python's `zlib.decompress` uses window 15 by
  default. A raw-deflate stream (window −15) is also tried as a fallback
  and reported in the block note, because the BO1-remaster variant of this
  container is raw deflate.
- **LZ4 (4/5):** the same file maps both ids to `COMP_LZ4`, decompressed
  in `compress_utils.cpp` with `LZ4_decompress_safe` — the **raw LZ4 block
  format**, not the LZ4 frame format. Python has no stdlib LZ4, but the
  block format is small (token / literals / 2-byte offset / match), so
  this ships a pure-Python block decoder (`lz4_block_decompress`).
  It was verified against the third-party `lz4` package on this machine
  (7 payloads, incl. random data) and against hand-built block vectors
  (literals-only, simple match, extended literal/match lengths,
  overlapping offset-1 matches). The shipped module never imports `lz4`.

A block whose decompressed length does not match its header is an error,
never a silent truncation. `decoder()` now raises named errors instead of
calling `sys.exit`, so a caller can report the failure; the CLI still
exits cleanly with the message.

## The asset-table parser — read this before expecting a full listing

**The BO7 asset-table format cannot be determined from the dev repo or
from synthetic data alone, and this delivery does not fake one.**

What the repo actually contains: `bo7_ff_reader.py` decompresses a zone
to raw bytes and stops. No file in `tools_src/tools/re/` describes the
on-disk layout of an asset table, and no asset-type-id table is in the
repo — the per-type ids live in GrayWolf zonekit profiles (`types.json`)
on the owner's PC, not in GitHub. Even atian-cod-tools parses a
decompressed zone by hooking the game's own loader, not from a documented
on-disk table. So there is no verified `(type, name)` table to parse
offline from the repo alone.

What the parser does instead (best effort, labelled as such everywhere
it appears, including in the JSON report):

- `scan_strings()` — lists every printable-ASCII run (≥ 4 chars by
  default) in the decompressed zone, with byte offsets. Asset names in a
  CoD zone are stored as strings, so this is the only format-independent
  way to list candidate names offline. These are **candidate strings**,
  not a verified asset table: a string can also be a log line, a path
  inside another asset's data, or binary that happens to be printable.
- Path-like strings (containing `/` or `\`) are grouped by first path
  segment as a **heuristic** (`xmodel`, `material`, …). That grouping is
  NOT an asset type — it only says what the first path component is.
- `load_type_names()` reads a GrayWolf zonekit `types.json` if you give
  one (`--types`), so a future verified entry parser can map type ids to
  names. The report records the map when one was loaded.
- Every report carries
  `"asset_table_format": "UNKNOWN -- not determinable from the dev repo
  or synthetic data alone"`.

What is still needed for a true asset table (owner's PC, see
`INTEGRATION.md`): a zonekit `types.json` plus the verified on-disk entry
layout (entry stride, type-field offset, name pointer/offset) derived
from the game's loader tables. Do not guess that layout — a wrong table
parser would list wrong assets with confidence, which is worse than
saying "unknown".

## Files

- `bo7_ff_listing.py` — standalone module (stdlib only). `probe` /
  `list` CLI, `decompress_zone()`, `lz4_block_decompress()`,
  `decoder()` (drop-in for the repo reader's), `scan_strings()` /
  `list_assets()` / `load_type_names()`. Read-only: the only file it
  ever writes is the JSON report named by `--out`.
- `test_bo7_ff_listing.py` — 39 tests, synthetic data only (see below).
- `patches/bo7_ff_reader_zlib_lz4.patch` — **for Claude to merge — do
  not apply automatically.** Wires zlib + pure-Python LZ4 into the repo
  reader and turns its `sys.exit` calls into named errors. Validated:
  applies cleanly to the `c2f86e7`/`700d62e` file and the patched reader
  decompresses synthetic zlib / LZ4-HC / LZ4 / stored fastfiles
  byte-identically.
- `patches/bo7_xsub_reader_lz4_optional.patch` — optional, same idea for
  `bo7_xsub_reader.py`: its framed blocks use compression 3 = LZ4
  (per its own docstring) and currently raise for it. Validated against
  a synthetic `.xsub` with one LZ4 object: byte-identical, no Oodle DLL.
  Take it or leave it; the fastfile work does not depend on it.
- `README.md` (this file), `INTEGRATION.md` (merge steps for Claude),
  `run_tests.bat` (Windows one-liner for the owner's PC).

## Usage

```bat
py -3.12 -I bo7_ff_listing.py probe <file.ff>
py -3.12 -I bo7_ff_listing.py list <file.ff> --out report.json [--oodle <oo2core_8_win64.dll>]
py -3.12 -I bo7_ff_listing.py list <file.dec> --decompressed [--types types.json] [--show-strings]
```

`probe` only reads the header and block table. `list` decompresses the
zone, then prints the string counts, the heuristic first-segment groups,
and (with `--show-strings`) every candidate string with its offset.
`--out report.json` writes the full listing as JSON. `--allow-stored-lz4`
treats an undecodable LZ4 block whose stored size equals its
uncompressed size as stored raw data; off by default (fail loudly
rather than guess).

## Tests

```bat
py -3.12 -I test_bo7_ff_listing.py
```

**ALL TESTS PASSED: 39 tests, 0 failures, 1 skipped.**
The skip is the zstd round-trip, which needs Python 3.14+
(`compression.zstd`); this machine has Python 3.12, so the test that
runs here instead asserts the named "needs Python 3.14+" error. On the
owner's PC the same skip applies under `py -3.12`; under `py -3.15` the
zstd round-trip runs.

Coverage: zlib size/speed round-trips through a synthetic `.ff`,
raw-deflate fallback, zlib garbage / wrong-size errors, stored
round-trip, LZ4 hand-built vectors (literals, matches, extended
lengths, overlapping matches, all error cases), LZ4 container
round-trips for types 4 and 5, LZ4 cross-check against the `lz4`
package, unsupported/Oodle/unknown/zstd named errors, container errors
(bad magic, no IWC marker, wrong header version, truncated block),
string-scan listing (offsets, grouping, `min_len`, empty zone),
`types.json` loading, and CLI end-to-end (`probe`, `list`, `--out`,
`--decompressed`, unsupported-compression exit message).

## Limits

- Pure-Python LZ4 is slow on very large zones (byte-by-byte only for
  overlapping matches). It is meant for listing/probing, not bulk
  decompression; Oodle/zlib blocks are unaffected.
- The asset listing is a string scan, not a verified asset table (see
  above). Do not present its output as a definitive asset list.
- Signed fastfiles: the container walk skips the signed-file header as
  the repo reader does, but signature verification is not done (and not
  needed for listing).
- `.fp` patches: `read_fp()` in the patched reader benefits from the new
  decoders automatically, but patch application itself was not tested
  with a synthetic `.fp` — same `decoder()` path, different wrapper.
