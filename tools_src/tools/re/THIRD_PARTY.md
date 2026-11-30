# Third-party sources behind tools\re

These are the public sources the readers in this folder were checked against. They are shallow, read-only clones in `E:\re_src\`, downloaded with the owner's OK on 11-29. Nothing from them was built or run.

**No third-party code is copied into this folder.** Every script here is our own Python, written from the file layouts the sources describe and then checked against our own files. The table records which source taught us what. A source under the GPL is a reference only, and nothing derived from it is distributed.

| source (E:\re_src\...) | licence (checked in its LICENSE file) | used for | how |
|---|---|---|---|
| `Kenshin9977_GrayWolf` (Kenshin9977) | GPL-3.0 | BO7 XModel / LOD / XModelSurfs / XSurface field names; the 21-bit position, QTangent, half-UV and delta-face (meshlet) packing; the `.xsub` version-23 package layout | Reference only. `xsurface_fieldmap.py` and `bo7_xsub_reader.py` are our own code, and the bytes were checked against our Cast exports (`donor_fieldmap_*.json`) |
| `ate47_atian-cod-tools` (ate47) | dual GPL-3.0 **or MIT** (LICENSE.md); we take it under **MIT** | the IW fastfile container (header version 0x19, IWC marker, signed-file header, 12-byte block headers); the `.fp` patch wrapper (an RFC 3284 VCDIFF stream with flag 4 = extra source position and flag 8 = checksum); the BO7 XModel / XModelLodInfo / XModelSurfs offsets (`bo7_unlinker_xmodel.cpp`) | `bo7_ff_reader.py` is our own code following that layout. Its VCDIFF code table is built from the RFC 3284 rules, not taken from acts' table. MIT notice: "Copyright (c) 2025 Antoine Willerval", under the MIT licence in `licenses/mit.md` of that repo |
| `vugi99_C2M`, `Scobalula_Husky` | GPL-3.0 | the BO3 in-memory GfxWorld (float3 positions, 20-byte vertex data, 96-byte surfaces). They have **no** BO3 collision and no `.d3dbsp` reader | Reference only. `bo3_world_reader.py` reads the `.d3dbsp` file, whose lumps were worked out from our own files |
| `PredatorCZ_HavokLib` | GPL-3.0 | nothing: its README says it "doesn't support loading tagfiles and never will", and it has no `hkai` classes | Not used. `hkt_tagfile_reader.py` is our own reader of the Havok 2014 binary tagfile |
| `dtzxporter_cast` (Nick / dtzxporter) | MIT | the Cast file layout (README: node and property headers) | `cast_stats.py` is our own parser of that published layout. MIT notice: "Copyright (c) 2020 Nick" |
| `recastnavigation_recastnavigation` (Mikko Mononen) | zlib | not used yet: kept for a later navmesh generation step (nothing built) | none |
| `Nico-Posada_cod-luajit-decompiler` | MIT (LuaJIT Decompiler v2, marsinator358; LuaJIT, Mike Pall; Lua, PUC-Rio) | not used (not needed for geometry) | none |

Game libraries: `bo7_ff_reader.py` and `bo7_xsub_reader.py` load the game's own `oo2core_8_win64.dll` (RAD Oodle) through `ctypes` to decompress blocks. They load it read-only from the install folder they are given. Nothing is copied or changed.
