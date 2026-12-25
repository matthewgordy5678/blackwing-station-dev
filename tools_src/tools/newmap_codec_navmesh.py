r"""newmap_codec_navmesh.py - strict, evidence-based reader for the BO7 'navmesh' zone asset.

WHAT THIS IS
  A field-level, byte-exact decoder for the whole `navmesh` asset as it really exists in genuine
  stock BO7 srv_ zones: the BO7 container (0xC0 header + side tables) AND the NavPower walking-mesh
  graphs embedded in it (frame header, section/navset preamble, graph header, areas, edges, KD-tree,
  graph tail). `encode()` rebuilds the asset purely from the decoded fields (sizes, checksums and
  KD-tree offsets are recomputed, never copied) and is used to PROVE the reader: every stock sample
  must come back byte-identical. It is NOT an authoring writer: see writer_status().

  It supersedes the payload notes in tools/newnav_navmesh.py, whose polygon walk was misaligned by
  24 bytes (it treated each edge's leading u64 as the tail of the previous record, which is why it
  needed a "truncated final vertex record"). The alignment used here is settled by geometry: an
  edge's leading u64 is the graph-relative offset of the neighbouring area, and that area holds
  exactly one reciprocal edge with the same two endpoints reversed, bit-identical, on 317,166/317,166
  adjacent edges (with the old alignment the endpoints never match: 0 of 192,786 probed).

EVIDENCE BASE (19 genuine stock zones, unpacked with Atian tools, never modified)
  srv_zm_sat_ruby / hornet / scarab / firefly / locust / mantis / ztron4,
  srv_mp_sat_green_screen / sm_chamber / co_sm_flat / odysseus / freerun / sm_abyss / flushed /
  karma / rift / den / beacon / ava_fort_skr.
  Each zone has exactly one navmesh asset; its end equals the next asset's offset (an independent
  boundary) in all 19. Totals: 266 graph records, 266 NavPower frames (79 empty, 113 frame-v3 /
  NavSet 55, 74 frame-v2 / NavSet 53), 13 all-zero scratch blocks, 276 graphs, 146,889 areas,
  572,531 edges, 146,889 KD leaves + 146,613 KD nodes, 718 hull groups / 971 hull records,
  7 box records, 566 volumes, 6,854 links, 6,630 segment records.
  Every count below that says "n/n" was measured on that set.

LAYOUT (byte order = the engine loader's walk order; verified gap-free on all 19)
  asset header 0xC0
  graph records         graph_count x 0x68, then per record: u32 0, NavPower frame (frame_bytes),
                        [frame_bytes zero bytes when scratch_flag and scratch_pointer are set]
  hull groups           hull_group_count x 0x10, then per group: hull records x 0x28, then per hull
                        with a loaded pointer: plane_count x 16-byte planes
  hull ids              hull_group_count x 16 bytes
  boxes                 box_count x 0x20, then per box plane_count x 16
  volumes               volume_count x 0x38, then per volume plane_count x 16 + 16 zero bytes
  links                 link_count x 0x4C, then link_count x 12-byte link trailers
  segments              segment_count x 56
  NavPower frame        24-byte header {0, version, size, checksum, 0, 0x01000001}; checksum is the
                        32-bit sum of the payload words (266/266)
  NavPower payload      section {0x10000, size, 1, ...} + NavSet {version, graph_count}; then
                        graph_count graphs, each total_bytes long
  graph                 header (0x150 NavSet 55 / 0x154 NavSet 53), areas (area_bytes), KD-tree
                        (kd_bytes = 28 + node bytes), optional 56-byte tail (tail_bytes)
  area                  72 bytes + edge_count x 32-byte edges

PROVENANCE LABELS
  PROVEN   - holds on every record of all 19 samples and is required for the gap-free walk /
             byte-identical rebuild, or is an exact arithmetic relation checked on every record.
  INFERRED - byte layout PROVEN, meaning is a consistent reading (e.g. float3 = position) that the
             bytes support but the engine has not confirmed.
  UNKNOWN  - bytes are decoded into a named field and round-trip, but their meaning / legal range
             is unknown. A writer must not invent these. See WRITER_BLOCKERS.

Usage
  py -3.12 tools\newmap_codec_navmesh.py verify  <zone.dec | navmesh.bin> [...]
  py -3.12 tools\newmap_codec_navmesh.py summary <zone.dec | navmesh.bin> [--json out.json]
  py -3.12 tools\newmap_codec_navmesh.py status
"""
from __future__ import annotations

import argparse
import json
import math
import os
import struct
import sys

PROVEN, INFERRED, UNKNOWN = 'PROVEN', 'INFERRED', 'UNKNOWN'

NAVMESH_TYPE_NAME = 'navmesh'
HERE_PTR = 0x7000000000000000          # "the block this pointer names follows right here"
HEADER_SIZE = 0xC0
GRAPH_RECORD_SIZE = 0x68
HULL_GROUP_SIZE = 0x10
HULL_SIZE = 0x28
HULL_ID_SIZE = 16
BOX_SIZE = 0x20
VOLUME_SIZE = 0x38
LINK_SIZE = 0x4C
LINK_TRAILER_SIZE = 12
SEGMENT_SIZE = 56
PLANE_SIZE = 16
VOLUME_TRAILER_SIZE = 16
HULL_PLANES_LOADED = 0x9000000000000000   # loader reads planes iff (key & this) != 0

FRAME_HEADER_SIZE = 24
FRAME_CONSTANT_FLAGS = 0x01000001
SECTION_ID = 0x00010000
NAVSET = {   # navset version -> (frame version, graph header size, area marker offset, preamble size)
    55: dict(frame_version=3, graph_header=0x150, marker=0x28, preamble=0x20, section_minus=16),
    53: dict(frame_version=2, graph_header=0x154, marker=0x30, preamble=0x18, section_minus=12),
}
AREA_SIZE = 72
EDGE_SIZE = 32
AREA_MARKER = 0xFFFFFFFF
AREA_PACKED_HIGH = 0x01FFFF80          # bits 7..24 of the packed word, constant 146,889/146,889
EDGE_COUNT_MASK = 0x7F
EDGE_INDEX_SHIFT = 25
EDGE_LOW_CONST = 0x000FFFFF            # low 25 bits of the edge's packed word, constant 572,531/572,531
KD_HEADER_SIZE = 28                    # bbox (6 x f32) + u32 node byte size
KD_LEAF_FLAG = 0x80000000
KD_AXIS_SHIFT = 28
KD_OFFSET_MASK = 0x0FFFFFFF
GRAPH_TAIL_SIZE = 56
GRAPH_NAME_OFFSET = 0x6C               # NavSet 55 only
GRAPH_NAME_SIZE = 56

#: 128 bytes that close every graph header (0xD0..0x150 in NavSet 55, 0xD4..0x154 in NavSet 53).
#: Byte-identical in 276/276 graphs; the last 32 bytes are the "prefix signature" older notes used
#: as a locator. Meaning UNKNOWN (build/version fingerprint?), so it is checked, not interpreted.
GRAPH_BUILD_BLOCK = bytes.fromhex(
    'bf14d67e2ddc8e6683ef574961ff698f61cdd11e9d9c167272e61df0844f4a77'
    '02d7e8392c53cbc9121e33749e0cf4d5d49fd4a4597e35cf3222f4cccfd3902d'
    '48d38f75e6d91d2ae5c0f72b788187440e5f5000d4618dbe7b0515073b33821f'
    '187092da6454ceb1853e6915f8466a0496730ed9162f6768d4f74a4ad0576876')
assert len(GRAPH_BUILD_BLOCK) == 128

#: Field table. Offsets are relative to the record base. 'size' 0 = variable-length block.
LAYOUT = (
    # ---- asset header, 0xC0 ----------------------------------------------------------------------
    dict(record='header', offset=0x00, size=8, name='ai_group_key', label=INFERRED,
         note='same value as the first qword of tacgraph/aipaths/aimarkup_generated of the same zone '
              '(ruby 0x59AB089D8FACA579); a per-zone AI-asset key. Derivation UNKNOWN'),
    dict(record='header', offset=0x08, size=4, name='const_08', label=PROVEN, note='always 28 (19/19)'),
    dict(record='header', offset=0x0C, size=4, name='graph_count', label=PROVEN, note='i32 graph records'),
    dict(record='header', offset=0x10, size=8, name='graph_pointer', label=PROVEN, note='0x7000000000000000'),
    dict(record='header', offset=0x18, size=8, name='hull_group_count', label=PROVEN,
         note='i32 + zero dword; ALSO the count of 16-byte hull ids (shared count, loader rule)'),
    dict(record='header', offset=0x20, size=8, name='hull_group_pointer', label=PROVEN, note='0x70.. or 0'),
    dict(record='header', offset=0x28, size=8, name='hull_id_pointer', label=PROVEN, note='0x70.. or 0'),
    dict(record='header', offset=0x30, size=8, name='box_count', label=PROVEN, note='i32 + zero dword'),
    dict(record='header', offset=0x38, size=8, name='box_pointer', label=PROVEN, note='0x70.. or 0'),
    dict(record='header', offset=0x40, size=8, name='volume_count', label=PROVEN, note='i32 + zero dword'),
    dict(record='header', offset=0x48, size=8, name='volume_pointer', label=PROVEN, note='0x70.. or 0'),
    dict(record='header', offset=0x50, size=8, name='link_count', label=PROVEN, note='i32 + zero dword'),
    dict(record='header', offset=0x58, size=8, name='link_pointer', label=PROVEN, note='0x70.. or 0'),
    dict(record='header', offset=0x60, size=0x48, name='unexercised_60_a7', label=PROVEN,
         note='zero in 19/19. The loader has three more count/pointer pairs here (12-, 36-byte rows and '
              '16-byte records) that no stock zone uses; a non-zero value is refused, not guessed'),
    dict(record='header', offset=0xA8, size=8, name='segment_count', label=PROVEN, note='i32 + zero dword'),
    dict(record='header', offset=0xB0, size=8, name='segment_pointer', label=PROVEN, note='0x70.. or 0'),
    dict(record='header', offset=0xB8, size=8, name='unexercised_b8', label=PROVEN,
         note='zero in 19/19; would name a nested 0x30 block that no stock zone uses (refused)'),
    # ---- graph record, 0x68 --------------------------------------------------------------------
    dict(record='graph_record', offset=0x00, size=4, name='zero_00', label=PROVEN, note='0 (266/266)'),
    dict(record='graph_record', offset=0x04, size=4, name='slot_04', label=UNKNOWN,
         note='0xFFFFFFFF in the 253 records without a scratch block; a small value (7..0x7D) in the 13 '
              'records with one'),
    dict(record='graph_record', offset=0x08, size=4, name='zero_08', label=PROVEN, note='0'),
    dict(record='graph_record', offset=0x0C, size=4, name='frame_bytes', label=PROVEN,
         note='i32 = 24 + NavPower payload length (266/266); also the scratch block length'),
    dict(record='graph_record', offset=0x10, size=0x3C, name='zero_10_4b', label=PROVEN, note='0'),
    dict(record='graph_record', offset=0x4C, size=4, name='mask_4c', label=PROVEN,
         note='bit L set iff this record frame contains a payload graph of layer L (mask == OR of 1<<layer '
              'over the frame graphs): 37/37 records across srv ruby/hornet/scarab, incl. mask 0x230 = '
              'layers {4,5,9}; all 11 stock mask values decompress the same way. Whether the engine also '
              'uses the mask to select an agent class is not proven.'),
    dict(record='graph_record', offset=0x50, size=4, name='zero_50', label=PROVEN, note='0'),
    dict(record='graph_record', offset=0x54, size=4, name='scratch_flag', label=PROVEN,
         note='u8 (1 when the scratch block is present, 13/266) + 3 zero bytes'),
    dict(record='graph_record', offset=0x58, size=8, name='frame_pointer', label=PROVEN, note='0x70.. (266/266)'),
    dict(record='graph_record', offset=0x60, size=8, name='scratch_pointer', label=PROVEN,
         note='0x70.. with scratch_flag, else 0; the block it names is frame_bytes of zeros (13/13)'),
    dict(record='graph_record_child', offset=0, size=4, name='prefix_zero', label=PROVEN,
         note='the loader reads 4 bytes before the frame; always 0 (266/266)'),
    # ---- NavPower frame -------------------------------------------------------------------------
    dict(record='frame', offset=0x00, size=4, name='endian_flag', label=PROVEN, note='0'),
    dict(record='frame', offset=0x04, size=4, name='frame_version', label=PROVEN,
         note='3 with NavSet 55, 2 with NavSet 53 (all 187 non-empty frames); 3 for empty frames'),
    dict(record='frame', offset=0x08, size=4, name='payload_bytes', label=PROVEN, note='payload length'),
    dict(record='frame', offset=0x0C, size=4, name='checksum', label=PROVEN,
         note='32-bit sum of all payload u32 words (266/266; 0 for an empty payload)'),
    dict(record='frame', offset=0x10, size=4, name='runtime_flags', label=PROVEN, note='0'),
    dict(record='frame', offset=0x14, size=4, name='constant_flags', label=PROVEN, note='0x01000001'),
    dict(record='payload', offset=0x00, size=4, name='section_id', label=PROVEN, note='0x00010000'),
    dict(record='payload', offset=0x04, size=4, name='section_bytes', label=PROVEN,
         note='payload length - 16 (NavSet 55, 113/113) or - 12 (NavSet 53, 74/74)'),
    dict(record='payload', offset=0x08, size=4, name='pointer_size', label=PROVEN, note='1'),
    dict(record='payload', offset=0x0C, size=0, name='navset', label=PROVEN,
         note='NavSet 55: {0, 0, 55, graph_count, 0} at 0x0C..0x20; NavSet 53: {0, 53, graph_count} at '
              '0x0C..0x18. Graphs follow immediately and end exactly on the payload end (187/187)'),
    # ---- graph header ---------------------------------------------------------------------------
    dict(record='graph', offset=0x00, size=4, name='version', label=PROVEN, note='= NavSet version'),
    dict(record='graph', offset=0x04, size=4, name='layer', label=INFERRED, note='small int 0..9'),
    dict(record='graph', offset=0x08, size=4, name='area_bytes', label=PROVEN,
         note='bytes of the area+edge block; the area walk ends exactly there (276/276)'),
    dict(record='graph', offset=0x0C, size=4, name='kd_bytes', label=PROVEN, note='28 + KD node bytes (276/276)'),
    dict(record='graph', offset=0x10, size=4, name='link_record_bytes', label=PROVEN, note='0 (276/276)'),
    dict(record='graph', offset=0x14, size=4, name='tail_bytes', label=PROVEN, note='0 or 56 (NavSet 55 only)'),
    dict(record='graph', offset=0x18, size=4, name='const_18', label=PROVEN, note='56'),
    dict(record='graph', offset=0x1C, size=4, name='has_tail', label=PROVEN, note='1 iff tail_bytes == 56'),
    dict(record='graph', offset=0x20, size=4, name='total_bytes', label=PROVEN,
         note='= header + area_bytes + kd_bytes + tail_bytes (276/276)'),
    dict(record='graph', offset=0x24, size=4, name='zero_24', label=PROVEN, note='0'),
    dict(record='graph', offset=0x28, size=20, name='agent', label=INFERRED,
         note='5 f32; first is always 72.0, then per-graph radius/step/height-like values '
              '(e.g. 72, 5, 15, 10, 72). The tuple is determined by layer within a zone; across srv '
              'ruby/hornet/scarab every layer has one tuple except layer 0, which has two '
              '(72, 3.5, 14, 10, 72) and (72, 5, 15, 10, 72). Exact meaning per slot UNKNOWN'),
    dict(record='graph', offset=0x3C, size=24, name='bbox', label=INFERRED,
         note='6 f32 min/max; equals the vertex bounding box within 0.05 (276/276), not bit-exact'),
    dict(record='graph', offset=0x54, size=4, name='up_axis', label=INFERRED, note='always 2 (Z up)'),
    dict(record='graph', offset=0x58, size=12, name='zero_58', label=PROVEN, note='0'),
    dict(record='graph', offset=0x64, size=4, name='scale_64', label=PROVEN, note='f32 1.0 (276/276)'),
    dict(record='graph', offset=0x68, size=0, name='zero_or_name', label=PROVEN,
         note='zeros up to the build block, except (NavSet 55) a 56-byte NUL-padded ASCII name at 0x6C '
              "('auto_inclusion i: .. j: ..', 'script_brushmodel: ...' or empty, 139/139)"),
    dict(record='graph', offset=0xD0, size=128, name='build_block', label=UNKNOWN,
         note='128 constant bytes (GRAPH_BUILD_BLOCK), 276/276; at 0xD4 in NavSet 53'),
    # ---- area, 72 bytes + edges -------------------------------------------------------------------
    dict(record='area', offset=0x00, size=24, name='runtime_pointers', label=PROVEN,
         note='zero (146,889/146,889); 32 bytes in NavSet 53'),
    dict(record='area', offset=0x18, size=12, name='center', label=INFERRED,
         note='f32x3 inside the polygon; NOT the vertex mean (only 72,392 match)'),
    dict(record='area', offset=0x24, size=4, name='radius', label=INFERRED,
         note='f32; arithmetic PROVEN: every vertex lies within radius of center (146,889/146,889)'),
    dict(record='area', offset=0x28, size=4, name='marker', label=PROVEN, note='0xFFFFFFFF'),
    dict(record='area', offset=0x2C, size=4, name='flags', label=UNKNOWN,
         note='u32, 0 or single high bits; 11 distinct values over 19 zones (bits 31, 30, 29, 28 seen in '
              'srv ruby/hornet/scarab). Bit meanings unknown; no correlation with edge_count, border share '
              'or usage found there (Muse probe 2026-12-15).'),
    dict(record='area', offset=0x30, size=4, name='packed', label=PROVEN,
         note='bits 0-6 edge_count (drives the walk), bits 7-24 always 0x3FFFF (INFERRED: unset island '
              'id), bits 25-31 always 0'),
    dict(record='area', offset=0x34, size=4, name='usage', label=UNKNOWN,
         note='u32, 68 distinct (0x02110000 ...). Structural decomposition (srv ruby/hornet/scarab): '
              'byte 2 (bits 16-23) always 0x11; low 16 bits always a multiple of 0x800 with '
              '(low16 >> 11) in {0, 4, 5, 9}; top byte mostly 2..6 (hornet also 130/131). No role for '
              'the subfields is proven; correlations vs layer, edge_count and interior-edge count were nil.'),
    dict(record='area', offset=0x38, size=16, name='zero_tail', label=PROVEN, note='0; 8 bytes in NavSet 53'),
    dict(record='edge', offset=0x00, size=8, name='adjacent_area', label=PROVEN,
         note='u64 graph-relative offset of the neighbouring area, or 0 (border). Always a real area '
              'offset; the neighbour has exactly one reciprocal edge with swapped endpoints pointing '
              'back (317,166/317,166)'),
    dict(record='edge', offset=0x08, size=12, name='vertex', label=INFERRED,
         note='f32x3 position; arithmetic PROVEN: edge i runs from vertex i to vertex i+1 and the '
              'neighbour stores the same two values bit-identically, reversed (317,166/317,166)'),
    dict(record='edge', offset=0x14, size=4, name='flags', label=UNKNOWN,
         note='0, 0x20000, 0x40000000, 0x80000000 (single bit or zero). Pooled srv ruby+hornet+scarab '
              '(172,186 edges): 0x20000 occurs only on interior edges, 0x80000000/0x40000000 only on border '
              'edges; flags are equal on both edges of a reciprocal pair (20,535 two-edge key groups, 0 '
              'differences) but a pair_key group holding several pairs may mix flags (2,833/31,155 groups). '
              'Which adjacency class each bit marks is UNKNOWN.'),
    dict(record='edge', offset=0x18, size=4, name='pair_key', label=PROVEN,
         note='non-zero iff adjacent_area != 0, and equal on both edges of a pair (317,166/317,166). '
              'Groups of 2k edges share one key (k reciprocal pairs; odd group sizes never occur in ruby). '
              'Observed range < 0x10000 over 99,476 interior edges of srv ruby/hornet/scarab (max 52,841). '
              'Generation UNKNOWN: refuted families (2026-12-15 probes, ~0 hits in 42k edges each) = area '
              'index min/max/xor/sum/own/neighbour, graph/KD-order indices, neighbour offsets, and '
              'fnv1/fnv1a/crc32/xor of the segment endpoint float bits (direct and %2k).'),
    dict(record='edge', offset=0x1C, size=4, name='packed', label=PROVEN,
         note='(edge index << 25) | 0x000FFFFF (572,531/572,531)'),
    # ---- KD tree ---------------------------------------------------------------------------------
    dict(record='kd', offset=0x00, size=24, name='bbox', label=INFERRED,
         note='f32 min/max = vertex bbox within 0.05 (276/276)'),
    dict(record='kd', offset=0x18, size=4, name='node_bytes', label=PROVEN, note='= kd_bytes - 28'),
    dict(record='kd_node', offset=0x00, size=4, name='data', label=PROVEN,
         note='bit 31 clear; bits 28-30 split axis (0,1,2 only); bits 0-27 byte offset of the right '
              'child = 12 + size of the left subtree (146,613/146,613)'),
    dict(record='kd_node', offset=0x04, size=8, name='split', label=INFERRED, note='two f32 split planes'),
    dict(record='kd_leaf', offset=0x00, size=4, name='area', label=PROVEN,
         note='0x80000000 | graph-relative area offset; every area is named by exactly one leaf'),
    dict(record='graph_tail', offset=0x00, size=56, name='tail', label=UNKNOWN,
         note='{-1, 0, 0, 0, 1, 0, code, code, 1.0, 288.0, 72.0, 0, 0, 0}; code 0x2004/0x2006/0x2007 '
              '(42/42). Meaning UNKNOWN'),
    # ---- BO7 side tables ---------------------------------------------------------------------------
    dict(record='hull_group', offset=0x00, size=8, name='pointer', label=PROVEN, note='0x70.. iff hull_count > 0'),
    dict(record='hull_group', offset=0x08, size=8, name='hull_count', label=PROVEN, note='i32 + zero dword'),
    dict(record='hull', offset=0x00, size=8, name='key', label=PROVEN,
         note='planes follow iff key & 0x9000000000000000 (top nibble 7 or 5); top nibble 0 = no planes '
              'here. The low 60 bits are UNKNOWN (per-hull key)'),
    dict(record='hull', offset=0x08, size=4, name='plane_count', label=PROVEN, note='u32'),
    dict(record='hull', offset=0x0C, size=12, name='extent', label=UNKNOWN,
         note='f32x3; non-zero only on kind-1 records (82), zero otherwise'),
    dict(record='hull', offset=0x18, size=12, name='origin', label=INFERRED, note='f32x3 position'),
    dict(record='hull', offset=0x24, size=4, name='kind', label=UNKNOWN, note='0 (planes) or 1 (no key, no planes)'),
    dict(record='plane', offset=0x00, size=16, name='plane', label=INFERRED,
         note='unit normal + distance: |normal| = 1.000 on 4,663/4,663 hull and 3,395/3,395 volume planes'),
    dict(record='hull_id', offset=0x00, size=16, name='id', label=UNKNOWN, note='16 high-entropy bytes per hull group'),
    dict(record='box', offset=0x00, size=8, name='pointer', label=PROVEN, note='0x70..'),
    dict(record='box', offset=0x08, size=4, name='plane_count', label=PROVEN, note='u32 (6 in all 7)'),
    dict(record='box', offset=0x0C, size=12, name='origin', label=INFERRED, note='f32x3'),
    dict(record='box', offset=0x18, size=4, name='index', label=UNKNOWN, note='u32 small'),
    dict(record='box', offset=0x1C, size=4, name='zero_1c', label=PROVEN, note='0'),
    dict(record='volume', offset=0x00, size=8, name='pointer', label=PROVEN, note='0x70..'),
    dict(record='volume', offset=0x08, size=4, name='plane_count', label=PROVEN, note='u32'),
    dict(record='volume', offset=0x0C, size=12, name='origin', label=INFERRED, note='f32x3'),
    dict(record='volume', offset=0x18, size=16, name='zero_18', label=PROVEN, note='0'),
    dict(record='volume', offset=0x28, size=4, name='v28', label=UNKNOWN, note='0, 2 or 16'),
    dict(record='volume', offset=0x2C, size=4, name='v2c', label=UNKNOWN, note='always 1'),
    dict(record='volume', offset=0x30, size=4, name='v30', label=UNKNOWN, note='f32, always 1.0'),
    dict(record='volume', offset=0x34, size=4, name='v34', label=UNKNOWN, note='always 1'),
    dict(record='volume_child', offset=0x00, size=16, name='trailer', label=PROVEN,
         note='four loader-read dwords after the planes, always 0 (566/566)'),
    dict(record='link', offset=0x00, size=48, name='points', label=INFERRED,
         note='f32x3 a, a, b, b: each point is stored twice, bit-identical (6,854/6,854)'),
    dict(record='link', offset=0x30, size=4, name='kind_hash', label=UNKNOWN, note='18 distinct values'),
    dict(record='link', offset=0x34, size=4, name='link_id', label=UNKNOWN, note='unique per link'),
    dict(record='link', offset=0x38, size=4, name='zero_38', label=PROVEN, note='0'),
    dict(record='link', offset=0x3C, size=4, name='link_type', label=UNKNOWN, note='0x2087, 4..7, ...'),
    dict(record='link', offset=0x40, size=4, name='flags', label=UNKNOWN, note='-1, 1, 0x10, 0x200, 0x210, 0x20'),
    dict(record='link', offset=0x44, size=4, name='weight', label=UNKNOWN, note='f32, always 1.0'),
    dict(record='link', offset=0x48, size=4, name='zero_48', label=PROVEN, note='0'),
    dict(record='link_trailer', offset=0x00, size=4, name='trailer_hash', label=UNKNOWN,
         note='a function of kind_hash (17/17 zones; identical mapping in srv ruby/hornet/scarab, 10 '
              'kind_hash values seen). Refuted derivations (2026-12-15): fnv1/fnv1a/crc32 of the kind_hash '
              'LE bytes or decimal string, kind_hash * 0x9E3779B1, xor-fold. The function itself is UNKNOWN'),
    dict(record='link_trailer', offset=0x04, size=4, name='trailer_id', label=UNKNOWN, note='unique'),
    dict(record='link_trailer', offset=0x08, size=4, name='zero_08', label=PROVEN, note='0'),
    dict(record='segment', offset=0x00, size=4, name='segment_class', label=UNKNOWN, note='0, 5, 8, 9'),
    dict(record='segment', offset=0x04, size=4, name='code', label=UNKNOWN,
         note='0x80002004/6/7 (= 0x80000000 | graph-tail code); srv ruby/hornet/scarab use only '
              '0x80002004, matching their graphs\' tail code 0x2004'),
    dict(record='segment', offset=0x08, size=48, name='points', label=INFERRED, note='four f32x3 points'),
)

#: What an authoring writer still needs. Kept next to the code so no session has to rediscover it.
WRITER_BLOCKERS = (
    'area.flags (+0x2C) and area.usage (+0x34): 11 / 68 distinct stock values, bit meanings unknown, '
    'so a writer cannot choose them for new walkable polygons.',
    'edge.flags (+0x14): values 0/0x20000/0x40000000/0x80000000 with unknown meaning.',
    'edge.pair_key: proven to be shared by both edges of an adjacency (and by whole even-sized groups of '
    'pairs), but how the value is generated is unknown - area/KD index formulas and fnv/crc endpoint '
    'hashes are refuted - so new adjacencies cannot be keyed.',
    'graph.agent (5 floats) and graph.layer: the tuple is layer-determined within a zone (layer 0 has two '
    'zone variants), but which slot is radius/step/height is not proven, and how graph_record.slot_04 '
    '(mask_4c bits are proven layer presence, see LAYOUT) participates in agent selection is unknown.',
    'graph.build_block: 128 constant bytes of unknown meaning (copying them is possible, explaining '
    'them is not).',
    'graph tail (56 bytes, code 0x2004/6/7) and when has_tail is required.',
    'KD-tree construction rule: the stored tree is decoded exactly, but the split heuristic the engine '
    'expects (and whether any valid tree is accepted) is untested.',
    'side tables: hull key low 60 bits, hull extent/kind, 16-byte hull ids, box index, volume '
    'v28/v2c/v30/v34, link kind_hash/link_id/link_type/flags/trailer_hash, segment class/code: '
    'all UNKNOWN.',
    'ai_group_key derivation (shared with tacgraph/aipaths/aimarkup_generated).',
    'the unexercised loader blocks (header 0x60..0xA7 pairs, 0xB8, the 8-byte external-pointer form) '
    'have no stock sample and are refused.',
    'no BO7 load test of any re-encoded or new navmesh exists; the engine acceptance of a modified '
    'asset is unproven.',
)


class NavmeshError(Exception):
    pass


# --------------------------------------------------------------------------- small helpers

def _require(cond, message):
    if not cond:
        raise NavmeshError(message)


def _f32(bits):
    """JSON-safe float for a 32-bit pattern; NaN keeps its exact bits as a string."""
    if (bits & 0x7F800000) == 0x7F800000 and bits & 0x007FFFFF:
        return 'nan:%08x' % bits
    return struct.unpack('<f', struct.pack('<I', bits))[0]


def _fbits(value):
    if isinstance(value, str):
        _require(value.startswith('nan:'), 'bad float token %r' % value)
        return int(value[4:], 16)
    return struct.unpack('<I', struct.pack('<f', value))[0]


def _floats(blob, off, n):
    return [_f32(w) for w in struct.unpack_from('<%dI' % n, blob, off)]


def _pack_floats(values):
    return struct.pack('<%dI' % len(values), *[_fbits(v) for v in values])


def _ptr(value, what, strict, allow_zero=True):
    if value == 0:
        _require(allow_zero, '%s is 0 but this block is required' % what)
        return False
    if value >> 63:
        raise NavmeshError('%s is 0x%016x: the external 8-byte pointer form never occurs in stock '
                           'navmesh assets, so its layout is not decoded' % (what, value))
    if strict:
        _require(value == HERE_PTR, '%s is 0x%016x, not 0x7000000000000000 or 0' % (what, value))
    return True


class _Cursor:
    """Bounded reader that records every consumed extent so the walk can be proven gap-free."""

    def __init__(self, blob):
        self.b = blob
        self.pos = 0
        self.sections = []

    def take(self, n, what):
        _require(n >= 0, '%s has a negative size %d at 0x%x' % (what, n, self.pos))
        _require(self.pos + n <= len(self.b), '%s needs %d bytes at 0x%x but the asset is %d bytes'
                 % (what, n, self.pos, len(self.b)))
        o = self.pos
        self.pos += n
        if n:
            self.sections.append((o, n, what))
        return o


def _zero(blob, off, n, what):
    _require(not any(blob[off:off + n]), '%s (0x%x, %d bytes) is not zero' % (what, off, n))


class _Acct:
    """Byte accounting by provenance label."""

    def __init__(self):
        self.d = {PROVEN: 0, INFERRED: 0, UNKNOWN: 0}

    def add(self, label, n):
        self.d[label] += n


# --------------------------------------------------------------------------- NavPower graph

def _parse_graph(p, g, navset, strict, acct, checks):
    info = NAVSET[navset]
    H = info['graph_header']
    mo = info['marker']
    (version, layer, area_bytes, kd_bytes, link_bytes, tail_bytes, const_18, has_tail,
     total_bytes, zero_24) = struct.unpack_from('<10I', p, g)
    _require(version == navset, 'graph at 0x%x has version %d inside NavSet %d' % (g, version, navset))
    _require(g + total_bytes <= len(p), 'graph at 0x%x claims %d bytes past the payload' % (g, total_bytes))
    _require(H + area_bytes + kd_bytes + tail_bytes == total_bytes,
             'graph at 0x%x: header %d + areas %d + kd %d + tail %d != total %d'
             % (g, H, area_bytes, kd_bytes, tail_bytes, total_bytes))
    _require(tail_bytes in (0, GRAPH_TAIL_SIZE), 'graph tail_bytes %d is not 0 or 56' % tail_bytes)
    if strict:
        _require(link_bytes == 0, 'graph link_record_bytes is %d; only 0 occurs in stock' % link_bytes)
        _require(const_18 == 56, 'graph const_18 is %d, expected 56' % const_18)
        _require(has_tail == (1 if tail_bytes else 0), 'graph has_tail %d disagrees with tail_bytes %d'
                 % (has_tail, tail_bytes))
        _require(zero_24 == 0, 'graph zero_24 is %d' % zero_24)
    agent = _floats(p, g + 0x28, 5)
    bbox = _floats(p, g + 0x3C, 6)
    up_axis, = struct.unpack_from('<I', p, g + 0x54)
    scale = struct.unpack_from('<I', p, g + 0x64)[0]
    build_at = H - len(GRAPH_BUILD_BLOCK)
    name = ''
    if strict:
        _require(up_axis == 2, 'graph up_axis is %d; only 2 occurs in stock' % up_axis)
        _require(scale == 0x3F800000, 'graph scale_64 is 0x%08x, expected 1.0' % scale)
        _zero(p, g + 0x58, 12, 'graph zero_58')
        _require(p[g + build_at:g + H] == GRAPH_BUILD_BLOCK, 'graph at 0x%x: build block differs from '
                 'the 128 bytes every stock graph carries' % g)
    if navset == 55:
        if strict:
            _zero(p, g + 0x68, 4, 'graph zero_68')
            _zero(p, g + GRAPH_NAME_OFFSET + GRAPH_NAME_SIZE, build_at - GRAPH_NAME_OFFSET - GRAPH_NAME_SIZE,
                  'graph zero after name')
        raw = p[g + GRAPH_NAME_OFFSET:g + GRAPH_NAME_OFFSET + GRAPH_NAME_SIZE]
        end = raw.find(b'\0')
        end = GRAPH_NAME_SIZE if end < 0 else end
        _require(not any(raw[end:]), 'graph name is not NUL padded')
        try:
            name = raw[:end].decode('ascii')
        except UnicodeDecodeError:
            raise NavmeshError('graph name is not ASCII: %r' % raw[:end])
    elif strict:
        _zero(p, g + 0x68, build_at - 0x68, 'graph zero_68')
    acct.add(PROVEN, 0x28 + 12 + 4)       # counts/sizes/consts + zero_58 + scale
    acct.add(INFERRED, 20 + 24 + 4)       # agent, bbox, up_axis
    acct.add(INFERRED if navset == 55 else PROVEN, GRAPH_NAME_SIZE)
    acct.add(PROVEN, H - 0x68 - GRAPH_NAME_SIZE - len(GRAPH_BUILD_BLOCK))
    acct.add(UNKNOWN, len(GRAPH_BUILD_BLOCK))

    # ---- areas and edges
    a0 = g + H
    a_end = a0 + area_bytes
    pre = 24 if navset == 55 else 32
    areas = dict(center_x=[], center_y=[], center_z=[], radius=[], flags=[], usage=[], edge_count=[])
    edges = dict(adjacent_area=[], x=[], y=[], z=[], flags=[], pair_key=[])
    offsets = []
    a = a0
    while a < a_end:
        _require(a + AREA_SIZE <= a_end, 'area at 0x%x runs past the area block' % a)
        _zero(p, a, pre, 'area runtime pointers')
        cx, cy, cz, rad, marker, flags, packed, usage = struct.unpack_from('<4I4I', p, a + pre)
        _require(marker == AREA_MARKER, 'area at 0x%x has no 0xFFFFFFFF marker' % a)
        nv = packed & EDGE_COUNT_MASK
        if strict:
            _require(packed & ~EDGE_COUNT_MASK == AREA_PACKED_HIGH,
                     'area at 0x%x packed word 0x%08x has unproven high bits' % (a, packed))
            _require(nv >= 3, 'area at 0x%x has %d edges' % (a, nv))
            _zero(p, a + pre + 32, AREA_SIZE - pre - 32, 'area zero tail')
        _require(a + AREA_SIZE + EDGE_SIZE * nv <= a_end, 'area at 0x%x edges run past the block' % a)
        offsets.append(a - g)
        areas['center_x'].append(_f32(cx))
        areas['center_y'].append(_f32(cy))
        areas['center_z'].append(_f32(cz))
        areas['radius'].append(_f32(rad))
        areas['flags'].append(flags)
        areas['usage'].append(usage)
        areas['edge_count'].append(nv)
        for i in range(nv):
            e = a + AREA_SIZE + EDGE_SIZE * i
            adj, vx, vy, vz, eflags, key, epacked = struct.unpack_from('<Q3I3I', p, e)
            _require(epacked == (i << EDGE_INDEX_SHIFT) | EDGE_LOW_CONST,
                     'edge %d of area 0x%x packed word 0x%08x is not (index<<25)|0xFFFFF' % (i, a, epacked))
            if strict:
                _require((adj == 0) == (key == 0), 'edge %d of area 0x%x: pair_key/adjacency mismatch' % (i, a))
            edges['adjacent_area'].append(adj)
            edges['x'].append(_f32(vx))
            edges['y'].append(_f32(vy))
            edges['z'].append(_f32(vz))
            edges['flags'].append(eflags)
            edges['pair_key'].append(key)
        a += AREA_SIZE + EDGE_SIZE * nv
    _require(a == a_end, 'area walk ended at 0x%x, area block ends at 0x%x' % (a, a_end))
    n_areas, n_edges = len(offsets), len(edges['x'])
    acct.add(PROVEN, n_areas * (pre + 4 + 4 + AREA_SIZE - pre - 32))   # pointers, marker, packed, zeros
    acct.add(INFERRED, n_areas * 16)                                 # center + radius
    acct.add(UNKNOWN, n_areas * 8)                                   # flags + usage
    acct.add(PROVEN, n_edges * (8 + 4 + 4))                          # adjacency, pair_key, packed
    acct.add(INFERRED, n_edges * 12)                                 # vertex
    acct.add(UNKNOWN, n_edges * 4)                                   # flags

    offset_set = set(offsets)
    index_of = {o: i for i, o in enumerate(offsets)}
    # adjacency: real area offsets, reciprocal edges, equal keys
    starts = []
    s = 0
    for nv in areas['edge_count']:
        starts.append(s)
        s += nv
    reciprocal_ok = 0
    if strict:
        for ai, off in enumerate(offsets):
            nv = areas['edge_count'][ai]
            s0 = starts[ai]
            for i in range(nv):
                adj = edges['adjacent_area'][s0 + i]
                if not adj:
                    continue
                _require(adj in offset_set, 'edge %d of area 0x%x names 0x%x, not an area of this graph'
                         % (i, off, adj))
                bj = index_of[adj]
                b0, bn = starts[bj], areas['edge_count'][bj]
                va = (edges['x'][s0 + i], edges['y'][s0 + i], edges['z'][s0 + i])
                j1 = s0 + (i + 1) % nv
                vb = (edges['x'][j1], edges['y'][j1], edges['z'][j1])
                hit = [j for j in range(bn)
                       if edges['adjacent_area'][b0 + j] == off
                       and (edges['x'][b0 + j], edges['y'][b0 + j], edges['z'][b0 + j]) == vb
                       and (edges['x'][b0 + (j + 1) % bn], edges['y'][b0 + (j + 1) % bn],
                            edges['z'][b0 + (j + 1) % bn]) == va]
                _require(len(hit) == 1, 'edge %d of area 0x%x has %d reciprocal edges in area 0x%x'
                         % (i, off, len(hit), adj))
                _require(edges['pair_key'][b0 + hit[0]] == edges['pair_key'][s0 + i],
                         'edge %d of area 0x%x: pair_key differs from its reciprocal' % (i, off))
                reciprocal_ok += 1

    # geometric reading checks (reported, INFERRED level)
    radius_ok = 0
    xs, ys, zs = [], [], []
    for ai in range(n_areas):
        s0, nv = starts[ai], areas['edge_count'][ai]
        c = (areas['center_x'][ai], areas['center_y'][ai], areas['center_z'][ai])
        r = areas['radius'][ai]
        far = 0.0
        for j in range(s0, s0 + nv):
            x, y, z = edges['x'][j], edges['y'][j], edges['z'][j]
            if isinstance(x, str) or isinstance(y, str) or isinstance(z, str) or any(isinstance(q, str) for q in c):
                far = float('inf')
                break
            xs.append(x)
            ys.append(y)
            zs.append(z)
            far = max(far, math.sqrt((x - c[0]) ** 2 + (y - c[1]) ** 2 + (z - c[2]) ** 2))
        if not isinstance(r, str) and far <= r * 1.0001 + 1e-3:
            radius_ok += 1
    if strict:
        _require(radius_ok == n_areas, '%d of %d areas have a vertex outside their radius'
                 % (n_areas - radius_ok, n_areas))
    vbox = [min(xs), min(ys), min(zs), max(xs), max(ys), max(zs)] if xs else None

    # ---- KD tree
    k = a_end
    _require(k + KD_HEADER_SIZE <= len(p), 'KD header runs past the payload')
    kd_bbox = _floats(p, k, 6)
    node_bytes, = struct.unpack_from('<I', p, k + 24)
    _require(node_bytes + KD_HEADER_SIZE == kd_bytes, 'KD node_bytes %d + 28 != kd_bytes %d'
             % (node_bytes, kd_bytes))
    kd = dict(bbox=kd_bbox, is_leaf=[], axis=[], split_a=[], split_b=[], leaf_area=[])
    pos, end = k + KD_HEADER_SIZE, k + kd_bytes
    stack = []
    if node_bytes:
        while True:
            _require(pos + 4 <= end, 'KD tree runs past its block at 0x%x' % pos)
            w, = struct.unpack_from('<I', p, pos)
            if w & KD_LEAF_FLAG:
                target = w & ~KD_LEAF_FLAG
                _require(target in offset_set, 'KD leaf names 0x%x, not an area' % target)
                kd['is_leaf'].append(1)
                kd['leaf_area'].append(target)
                pos += 4
                while stack:
                    top = stack[-1]
                    if not top[2]:
                        _require(pos == top[0] + top[1], 'KD node at 0x%x: left subtree ends at 0x%x but the '
                                 'right offset says 0x%x' % (top[0], pos, top[0] + top[1]))
                        top[2] = True
                        break
                    stack.pop()
                if not stack:
                    break
            else:
                axis = w >> KD_AXIS_SHIFT
                _require(axis <= 2, 'KD node axis %d' % axis)
                _require(pos + 12 <= end, 'KD node runs past its block')
                kd['is_leaf'].append(0)
                kd['axis'].append(axis)
                sa, sb = struct.unpack_from('<2I', p, pos + 4)
                kd['split_a'].append(_f32(sa))
                kd['split_b'].append(_f32(sb))
                stack.append([pos, w & KD_OFFSET_MASK, False])
                pos += 12
    _require(pos == end, 'KD tree ends at 0x%x, block ends at 0x%x' % (pos, end))
    leaves = kd['leaf_area']
    _require(len(leaves) == n_areas and set(leaves) == offset_set,
             'KD leaves (%d) do not name every area (%d) exactly once' % (len(leaves), n_areas))
    n_leaf = len(leaves)
    n_node = len(kd['axis'])
    acct.add(INFERRED, 24 + n_node * 8)
    acct.add(PROVEN, 4 + n_leaf * 4 + n_node * 4)

    # ---- tail
    tail = None
    if tail_bytes:
        t = end
        w = struct.unpack_from('<14I', p, t)
        code = w[6]
        if strict:
            _require(w[:6] == (0xFFFFFFFF, 0, 0, 0, 1, 0) and w[7] == code and w[11:] == (0, 0, 0),
                     'graph tail at 0x%x does not match the stock pattern' % t)
        tail = dict(code=code, floats=_floats(p, t + 32, 3))
        acct.add(UNKNOWN, GRAPH_TAIL_SIZE)

    def close(v, w):
        return v is not None and all(not isinstance(q, str) for q in v + w) and \
            max(abs(q - r) for q, r in zip(v, w)) < 0.05
    checks['areas'] += n_areas
    checks['edges'] += n_edges
    checks['radius_bounds'] += radius_ok
    checks['reciprocal_edges'] += reciprocal_ok
    checks['kd_leaves'] += n_leaf
    checks['kd_nodes'] += n_node
    checks['graph_bbox_matches_vertices'] += 1 if close(vbox, bbox) else 0
    checks['kd_bbox_matches_vertices'] += 1 if close(vbox, kd_bbox) else 0
    checks['graphs'] += 1
    return dict(layer=layer, has_tail_flag=has_tail, agent=agent, bbox=bbox, up_axis=up_axis,
                name=name, areas=areas, edges=edges, kd=kd, tail=tail,
                area_bytes=area_bytes, kd_bytes=kd_bytes, total_bytes=total_bytes)


def _parse_frame(blob, off, n, strict, acct, checks):
    _require(n >= FRAME_HEADER_SIZE, 'NavPower frame of %d bytes is shorter than its header' % n)
    endian, version, size, checksum, runtime, constant = struct.unpack_from('<6I', blob, off)
    _require(size == n - FRAME_HEADER_SIZE, 'frame payload_bytes %d != record frame_bytes %d - 24' % (size, n))
    _require(size % 4 == 0, 'frame payload is not a whole number of words')
    p = blob[off + FRAME_HEADER_SIZE:off + n]
    total = sum(struct.unpack('<%dI' % (size // 4), p)) & 0xFFFFFFFF if size else 0
    _require(total == checksum, 'frame at 0x%x checksum 0x%08x != word sum 0x%08x' % (off, checksum, total))
    if strict:
        _require(endian == 0 and runtime == 0 and constant == FRAME_CONSTANT_FLAGS,
                 'frame at 0x%x header flags differ from stock' % off)
    acct.add(PROVEN, FRAME_HEADER_SIZE)
    frame = dict(version=version, endian_flag=endian, runtime_flags=runtime, constant_flags=constant,
                 payload=None)
    checks['frames'] += 1
    if not size:
        checks['empty_frames'] += 1
        return frame
    sid, sbytes, psize = struct.unpack_from('<3I', p, 0)
    _require(sid == SECTION_ID and psize == 1, 'payload section header 0x%x/%d differs from stock' % (sid, psize))
    w3, w4, w5 = struct.unpack_from('<3I', p, 0x0C)
    if w3 == 0 and w4 == 0 and w5 == 55:
        navset = 55
        graph_count, pad = struct.unpack_from('<2I', p, 0x18)
        _require(pad == 0, 'NavSet 55 pad word is %d' % pad)
    elif w3 == 0 and w4 == 53:
        navset = 53
        graph_count = w5
    else:
        raise NavmeshError('frame at 0x%x: NavSet preamble %x/%x/%x is neither version 55 nor 53'
                           % (off, w3, w4, w5))
    info = NAVSET[navset]
    _require(sbytes == size - info['section_minus'], 'section_bytes %d != payload %d - %d'
             % (sbytes, size, info['section_minus']))
    if strict:
        _require(version == info['frame_version'], 'frame version %d with NavSet %d is not a stock pairing'
                 % (version, navset))
    acct.add(PROVEN, info['preamble'])
    g = info['preamble']
    graphs = []
    for _ in range(graph_count):
        gr = _parse_graph(p, g, navset, strict, acct, checks)
        graphs.append(gr)
        g += gr['total_bytes']
    _require(g == size, 'graphs end at 0x%x, payload is 0x%x bytes' % (g, size))
    for gr in graphs:                      # derived: recomputed by encode()
        for key in ('area_bytes', 'kd_bytes', 'total_bytes'):
            gr.pop(key)
    frame['payload'] = dict(navset_version=navset, graphs=graphs)
    return frame


# --------------------------------------------------------------------------- the asset

def parse(blob, strict=True):
    """Decode one navmesh asset into a JSON-safe model. Raises NavmeshError.

    strict=True enforces every PROVEN constant and relation in LAYOUT (including edge reciprocity,
    KD coverage and the area radius bound) so a placeholder or a foreign build fails loudly."""
    if isinstance(blob, (bytearray, memoryview)):
        blob = bytes(blob)
    _require(isinstance(blob, bytes), 'blob must be bytes')
    if blob[:4] in (b'NAVM', b'MVAN'):
        raise NavmeshError("this blob starts with the invented 'NAVM' marker of "
                           'tools/newnav_navmesh.py write_navmesh_flat(); it is a Blackwing placeholder, '
                           'not a stock navmesh asset')
    if blob[:8] == b'\0\0\0\0\3\0\0\0' or blob[:8] == b'\0\0\0\0\2\0\0\0':
        raise NavmeshError('this is a bare NavPower frame, not a whole navmesh asset; use parse_frame()')
    _require(len(blob) >= HEADER_SIZE, 'asset is %d bytes, shorter than the 0xC0 header' % len(blob))
    acct = _Acct()
    checks = {k: 0 for k in ('frames', 'empty_frames', 'graphs', 'areas', 'edges', 'radius_bounds',
                             'reciprocal_edges', 'kd_leaves', 'kd_nodes', 'graph_bbox_matches_vertices',
                             'kd_bbox_matches_vertices')}
    cur = _Cursor(blob)
    h = cur.take(HEADER_SIZE, 'header')
    key, c08, graph_count, graph_ptr = struct.unpack_from('<QIiQ', blob, h)
    hull_group_count, z1c, hull_group_ptr, hull_id_ptr = struct.unpack_from('<iIQQ', blob, h + 0x18)
    box_count, z34, box_ptr = struct.unpack_from('<iIQ', blob, h + 0x30)
    volume_count, z44, volume_ptr = struct.unpack_from('<iIQ', blob, h + 0x40)
    link_count, z54, link_ptr = struct.unpack_from('<iIQ', blob, h + 0x50)
    segment_count, zac, segment_ptr, ptr_b8 = struct.unpack_from('<iIQQ', blob, h + 0xA8)
    _zero(blob, h + 0x60, 0x48, 'header 0x60..0xA7 (loader blocks never used by stock zones)')
    _require(ptr_b8 == 0, 'header 0xB8 pointer is set; that nested block never occurs in stock')
    _require(z1c == z34 == z44 == z54 == zac == 0, 'header count high dwords are not zero')
    if strict:
        _require(c08 == 28, 'header const_08 is %d, expected 28' % c08)
    for nm, cnt in (('graph_count', graph_count), ('hull_group_count', hull_group_count),
                    ('box_count', box_count), ('volume_count', volume_count), ('link_count', link_count),
                    ('segment_count', segment_count)):
        _require(cnt >= 0, 'header %s is negative' % nm)
    acct.add(INFERRED, 8)
    acct.add(PROVEN, HEADER_SIZE - 8)
    model = dict(codec='newmap_codec_navmesh', model_version=1, asset_bytes=len(blob),
                 header=dict(ai_group_key=key, const_08=c08), graphs=[], hull_groups=[], hull_ids=[],
                 boxes=[], volumes=[], links=None, segments=None)

    # ---- graph records
    has = _ptr(graph_ptr, 'header.graph_pointer', strict)
    _require(has or graph_count == 0, 'graph_count %d without a pointer' % graph_count)
    recs = []
    if has:
        base = cur.take(graph_count * GRAPH_RECORD_SIZE, 'graph records')
        for i in range(graph_count):
            r = base + i * GRAPH_RECORD_SIZE
            z00, slot04, z08, frame_bytes = struct.unpack_from('<IIIi', blob, r)
            mask, z50, flag, fptr, sptr = struct.unpack_from('<IIIQQ', blob, r + 0x4C)
            _require(z00 == 0 and z08 == 0 and z50 == 0, 'graph record %d reserved words are not 0' % i)
            _zero(blob, r + 0x10, 0x3C, 'graph record %d 0x10..0x4B' % i)
            _require(flag in (0, 1), 'graph record %d scratch_flag dword is 0x%x' % (i, flag))
            _require(frame_bytes >= FRAME_HEADER_SIZE, 'graph record %d frame_bytes %d' % (i, frame_bytes))
            _ptr(fptr, 'graph record %d frame_pointer' % i, strict, allow_zero=False)
            scratch = _ptr(sptr, 'graph record %d scratch_pointer' % i, strict) and flag == 1
            if strict:
                _require(bool(sptr) == bool(flag), 'graph record %d scratch pointer/flag disagree' % i)
                _require((slot04 == 0xFFFFFFFF) == (not scratch), 'graph record %d slot_04 0x%x vs scratch'
                         % (i, slot04))
            recs.append(dict(slot_04=slot04, mask_4c=mask, scratch_flag=flag, scratch_pointer_set=bool(sptr),
                             frame_bytes=frame_bytes, scratch=scratch))
        acct.add(PROVEN, graph_count * (GRAPH_RECORD_SIZE - 8))
        acct.add(UNKNOWN, graph_count * 8)
        for i, rec in enumerate(recs):
            o = cur.take(4, 'graph %d prefix' % i)
            _require(struct.unpack_from('<I', blob, o)[0] == 0, 'graph %d prefix dword is not 0' % i)
            acct.add(PROVEN, 4)
            o = cur.take(rec['frame_bytes'], 'graph %d NavPower frame' % i)
            frame = _parse_frame(blob, o, rec['frame_bytes'], strict, acct, checks)
            if rec['scratch']:
                o = cur.take(rec['frame_bytes'], 'graph %d scratch block' % i)
                _zero(blob, o, rec['frame_bytes'], 'graph %d scratch block' % i)
                acct.add(PROVEN, rec['frame_bytes'])
            model['graphs'].append(dict(slot_04=rec['slot_04'], mask_4c=rec['mask_4c'],
                                        scratch_flag=rec['scratch_flag'],
                                        scratch_pointer_set=rec['scratch_pointer_set'], frame=frame))

    # ---- hull groups
    if _ptr(hull_group_ptr, 'header.hull_group_pointer', strict):
        base = cur.take(hull_group_count * HULL_GROUP_SIZE, 'hull groups')
        groups = []
        for i in range(hull_group_count):
            q, cnt, z = struct.unpack_from('<QiI', blob, base + i * HULL_GROUP_SIZE)
            _require(z == 0 and cnt >= 0, 'hull group %d reserved/count invalid' % i)
            present = _ptr(q, 'hull group %d pointer' % i, strict)
            _require(present == (cnt > 0) or not strict, 'hull group %d pointer/count disagree' % i)
            groups.append((present, cnt))
        acct.add(PROVEN, hull_group_count * HULL_GROUP_SIZE)
        for gi, (present, cnt) in enumerate(groups):
            hulls = []
            if present:
                hb = cur.take(cnt * HULL_SIZE, 'hull group %d records' % gi)
                for j in range(cnt):
                    r = hb + j * HULL_SIZE
                    hk, pc = struct.unpack_from('<QI', blob, r)
                    kind, = struct.unpack_from('<I', blob, r + 0x24)
                    if hk >> 63:
                        raise NavmeshError('hull key 0x%016x uses the external-pointer form; no stock sample'
                                           % hk)
                    hulls.append(dict(key=hk, plane_count=pc, extent=_floats(blob, r + 0x0C, 3),
                                      origin=_floats(blob, r + 0x18, 3), kind=kind, planes=None))
                acct.add(PROVEN, cnt * 12)
                acct.add(INFERRED, cnt * 12)
                acct.add(UNKNOWN, cnt * 16)
                for j, hull in enumerate(hulls):
                    if hull['key'] & HULL_PLANES_LOADED:
                        po = cur.take(hull['plane_count'] * PLANE_SIZE, 'hull %d.%d planes' % (gi, j))
                        hull['planes'] = _floats(blob, po, 4 * hull['plane_count'])
                        acct.add(INFERRED, hull['plane_count'] * PLANE_SIZE)
            model['hull_groups'].append(dict(pointer_set=present, hulls=hulls))
    else:
        _require(hull_group_count == 0 or not strict, 'hull_group_count without pointer')
        model['hull_group_count_without_pointer'] = hull_group_count
    if _ptr(hull_id_ptr, 'header.hull_id_pointer', strict):
        o = cur.take(hull_group_count * HULL_ID_SIZE, 'hull ids')
        model['hull_ids'] = [blob[o + i * 16:o + i * 16 + 16].hex() for i in range(hull_group_count)]
        acct.add(UNKNOWN, hull_group_count * HULL_ID_SIZE)
    else:
        model['hull_ids'] = None

    # ---- boxes
    if _ptr(box_ptr, 'header.box_pointer', strict):
        base = cur.take(box_count * BOX_SIZE, 'boxes')
        boxes = []
        for i in range(box_count):
            r = base + i * BOX_SIZE
            q, pc = struct.unpack_from('<QI', blob, r)
            idx, z = struct.unpack_from('<2I', blob, r + 0x18)
            _require(z == 0, 'box %d zero_1c is %d' % (i, z))
            boxes.append(dict(pointer_set=_ptr(q, 'box %d pointer' % i, strict), plane_count=pc,
                              origin=_floats(blob, r + 0x0C, 3), index=idx, planes=None))
        acct.add(PROVEN, box_count * 16)
        acct.add(INFERRED, box_count * 12)
        acct.add(UNKNOWN, box_count * 4)
        for i, bx in enumerate(boxes):
            if bx['pointer_set']:
                po = cur.take(bx['plane_count'] * PLANE_SIZE, 'box %d planes' % i)
                bx['planes'] = _floats(blob, po, 4 * bx['plane_count'])
                acct.add(INFERRED, bx['plane_count'] * PLANE_SIZE)
        model['boxes'] = boxes
    else:
        _require(box_count == 0, 'box_count %d without pointer' % box_count)
        model['boxes'] = None

    # ---- volumes
    if _ptr(volume_ptr, 'header.volume_pointer', strict):
        base = cur.take(volume_count * VOLUME_SIZE, 'volumes')
        vols = []
        for i in range(volume_count):
            r = base + i * VOLUME_SIZE
            q, pc = struct.unpack_from('<QI', blob, r)
            _zero(blob, r + 0x18, 16, 'volume %d zero_18' % i)
            v28, v2c, v30, v34 = struct.unpack_from('<4I', blob, r + 0x28)
            vols.append(dict(pointer_set=_ptr(q, 'volume %d pointer' % i, strict), plane_count=pc,
                             origin=_floats(blob, r + 0x0C, 3), v28=v28, v2c=v2c, v30=_f32(v30), v34=v34,
                             planes=None))
        acct.add(PROVEN, volume_count * 28)
        acct.add(INFERRED, volume_count * 12)
        acct.add(UNKNOWN, volume_count * 16)
        for i, v in enumerate(vols):
            if v['pointer_set']:
                po = cur.take(v['plane_count'] * PLANE_SIZE, 'volume %d planes' % i)
                v['planes'] = _floats(blob, po, 4 * v['plane_count'])
                acct.add(INFERRED, v['plane_count'] * PLANE_SIZE)
            o = cur.take(VOLUME_TRAILER_SIZE, 'volume %d trailer' % i)
            _zero(blob, o, VOLUME_TRAILER_SIZE, 'volume %d trailer' % i)
            acct.add(PROVEN, VOLUME_TRAILER_SIZE)
        model['volumes'] = vols
    else:
        _require(volume_count == 0, 'volume_count %d without pointer' % volume_count)
        model['volumes'] = None

    # ---- links (columnar)
    if _ptr(link_ptr, 'header.link_pointer', strict):
        base = cur.take(link_count * LINK_SIZE, 'links')
        cols = dict(ax=[], ay=[], az=[], bx=[], by=[], bz=[], kind_hash=[], link_id=[], link_type=[],
                    flags=[], weight=[], trailer_hash=[], trailer_id=[])
        for i in range(link_count):
            r = base + i * LINK_SIZE
            w = struct.unpack_from('<19I', blob, r)
            _require(w[0:3] == w[3:6] and w[6:9] == w[9:12],
                     'link %d does not store each point twice (stock: 6,854/6,854)' % i)
            _require(w[14] == 0 and w[18] == 0, 'link %d reserved words are not 0' % i)
            for nm, bits in zip(('ax', 'ay', 'az', 'bx', 'by', 'bz'), w[0:3] + w[6:9]):
                cols[nm].append(_f32(bits))
            cols['kind_hash'].append(w[12])
            cols['link_id'].append(w[13])
            cols['link_type'].append(w[15])
            cols['flags'].append(w[16])
            cols['weight'].append(_f32(w[17]))
        for i in range(link_count):
            o = cur.take(LINK_TRAILER_SIZE, 'link %d trailer' % i)
            th, tid, z = struct.unpack_from('<3I', blob, o)
            _require(z == 0, 'link %d trailer zero word is %d' % (i, z))
            cols['trailer_hash'].append(th)
            cols['trailer_id'].append(tid)
        acct.add(PROVEN, link_count * (24 + 8 + 4))       # duplicate point copies, zero words, trailer zero
        acct.add(INFERRED, link_count * 24)
        acct.add(UNKNOWN, link_count * (20 + 8))
        model['links'] = cols
    else:
        _require(link_count == 0, 'link_count %d without pointer' % link_count)

    # ---- segments (columnar)
    if _ptr(segment_ptr, 'header.segment_pointer', strict):
        base = cur.take(segment_count * SEGMENT_SIZE, 'segments')
        cols = dict(segment_class=[], code=[], points=[])
        for i in range(segment_count):
            r = base + i * SEGMENT_SIZE
            cls, code = struct.unpack_from('<2I', blob, r)
            cols['segment_class'].append(cls)
            cols['code'].append(code)
            cols['points'].append(_floats(blob, r + 8, 12))
        acct.add(UNKNOWN, segment_count * 8)
        acct.add(INFERRED, segment_count * 48)
        model['segments'] = cols
    else:
        _require(segment_count == 0, 'segment_count %d without pointer' % segment_count)

    _require(cur.pos == len(blob), 'the walk ended at 0x%x but the asset is 0x%x bytes (%d unexplained)'
             % (cur.pos, len(blob), len(blob) - cur.pos))
    # gap-free proof of the recorded extents
    pos = 0
    for o, n, what in cur.sections:
        _require(o == pos, 'section %s starts at 0x%x, expected 0x%x' % (what, o, pos))
        pos = o + n
    _require(pos == len(blob), 'sections end at 0x%x of 0x%x' % (pos, len(blob)))
    total = sum(acct.d.values())
    _require(total == len(blob), 'byte accounting covers %d of %d bytes' % (total, len(blob)))
    model['byte_accounting'] = dict(acct.d)
    model['checks'] = checks
    model['section_count'] = len(cur.sections)
    return model


decode = parse   # the newmap_gate contract: decode(bytes) -> dict


def parse_frame(frame, strict=True):
    """Decode one bare NavPower frame (24-byte header + payload), e.g. one cut out of a stock asset.
    Returns {'frame': ..., 'checks': ..., 'byte_accounting': ...}."""
    if isinstance(frame, (bytearray, memoryview)):
        frame = bytes(frame)
    _require(frame[:4] not in (b'NAVM', b'MVAN'), "invented 'NAVM' placeholder, not a NavPower frame")
    acct = _Acct()
    checks = {k: 0 for k in ('frames', 'empty_frames', 'graphs', 'areas', 'edges', 'radius_bounds',
                             'reciprocal_edges', 'kd_leaves', 'kd_nodes', 'graph_bbox_matches_vertices',
                             'kd_bbox_matches_vertices')}
    fr = _parse_frame(frame, 0, len(frame), strict, acct, checks)
    return dict(frame=fr, checks=checks, byte_accounting=dict(acct.d))


def encode_frame(frame_model):
    """Re-encode one decoded frame (sizes, checksum and KD offsets recomputed)."""
    return _encode_frame(frame_model)


# --------------------------------------------------------------------------- re-encoder (round-trip proof)

def _encode_graph(gr, navset):
    info = NAVSET[navset]
    H = info['graph_header']
    pre = 24 if navset == 55 else 32
    areas, edges = gr['areas'], gr['edges']
    n = len(areas['edge_count'])
    # area offsets first (adjacency and KD leaves name them)
    body = bytearray()
    s = 0
    for i in range(n):
        nv = areas['edge_count'][i]
        rec = bytearray(pre)
        rec += _pack_floats([areas['center_x'][i], areas['center_y'][i], areas['center_z'][i], areas['radius'][i]])
        rec += struct.pack('<4I', AREA_MARKER, areas['flags'][i], AREA_PACKED_HIGH | nv, areas['usage'][i])
        rec += bytes(AREA_SIZE - len(rec))
        body += rec
        for j in range(nv):
            k = s + j
            body += struct.pack('<Q', edges['adjacent_area'][k])
            body += _pack_floats([edges['x'][k], edges['y'][k], edges['z'][k]])
            body += struct.pack('<3I', edges['flags'][k], edges['pair_key'][k],
                                (j << EDGE_INDEX_SHIFT) | EDGE_LOW_CONST)
        s += nv
    kd = gr['kd']
    # subtree sizes in reverse pre-order
    is_leaf = kd['is_leaf']
    sizes = [0] * len(is_leaf)
    st = []
    for i in range(len(is_leaf) - 1, -1, -1):
        if is_leaf[i]:
            sizes[i] = 4
        else:
            left = st.pop()
            right = st.pop()
            sizes[i] = 12 + left + right
            sizes[i] = (sizes[i], 12 + left)
        st.append(sizes[i] if is_leaf[i] else sizes[i][0])
    nodes = bytearray()
    li = ni = 0
    for i, leaf in enumerate(is_leaf):
        if leaf:
            nodes += struct.pack('<I', KD_LEAF_FLAG | kd['leaf_area'][li])
            li += 1
        else:
            nodes += struct.pack('<I', (kd['axis'][ni] << KD_AXIS_SHIFT) | sizes[i][1])
            nodes += _pack_floats([kd['split_a'][ni], kd['split_b'][ni]])
            ni += 1
    kd_blob = _pack_floats(kd['bbox']) + struct.pack('<I', len(nodes)) + bytes(nodes)
    tail = b''
    if gr['tail'] is not None:
        c = gr['tail']['code']
        tail = struct.pack('<8I', 0xFFFFFFFF, 0, 0, 0, 1, 0, c, c) + _pack_floats(gr['tail']['floats']) + bytes(12)
    total = H + len(body) + len(kd_blob) + len(tail)
    head = bytearray(H)
    struct.pack_into('<10I', head, 0, navset, gr['layer'], len(body), len(kd_blob), 0, len(tail), 56,
                     gr['has_tail_flag'], total, 0)
    head[0x28:0x3C] = _pack_floats(gr['agent'])
    head[0x3C:0x54] = _pack_floats(gr['bbox'])
    struct.pack_into('<I', head, 0x54, gr['up_axis'])
    struct.pack_into('<I', head, 0x64, 0x3F800000)
    if navset == 55:
        nm = gr['name'].encode('ascii')
        _require(len(nm) <= GRAPH_NAME_SIZE, 'graph name longer than 56 bytes')
        head[GRAPH_NAME_OFFSET:GRAPH_NAME_OFFSET + len(nm)] = nm
    head[H - len(GRAPH_BUILD_BLOCK):H] = GRAPH_BUILD_BLOCK
    return bytes(head) + bytes(body) + kd_blob + tail


def _encode_frame(fr):
    payload = b''
    if fr['payload'] is not None:
        navset = fr['payload']['navset_version']
        info = NAVSET[navset]
        graphs = b''.join(_encode_graph(g, navset) for g in fr['payload']['graphs'])
        size = info['preamble'] + len(graphs)
        n = len(fr['payload']['graphs'])
        if navset == 55:
            pre = struct.pack('<8I', SECTION_ID, size - 16, 1, 0, 0, 55, n, 0)
        else:
            pre = struct.pack('<6I', SECTION_ID, size - 12, 1, 0, 53, n)
        payload = pre + graphs
    checksum = sum(struct.unpack('<%dI' % (len(payload) // 4), payload)) & 0xFFFFFFFF if payload else 0
    return struct.pack('<6I', fr['endian_flag'], fr['version'], len(payload), checksum,
                       fr['runtime_flags'], fr['constant_flags']) + payload


def encode(model):
    """Rebuild the asset bytes from a decoded model. Sizes, counts, checksums and KD offsets are
    recomputed from the fields; nothing is copied from the original blob. Used to PROVE the reader
    (byte-identical on every stock sample). Authoring new content is refused: see writer_status()."""
    _require(model.get('codec') == 'newmap_codec_navmesh' and model.get('model_version') == 1,
             'not a newmap_codec_navmesh model')
    out = bytearray(HEADER_SIZE)
    graphs = model['graphs']
    hg = model['hull_groups']
    hull_ids = model['hull_ids']
    hull_group_count = len(hg) if hg else model.get('hull_group_count_without_pointer', 0)
    boxes, vols, links, segs = model['boxes'], model['volumes'], model['links'], model['segments']
    struct.pack_into('<QIiQ', out, 0, model['header']['ai_group_key'], model['header']['const_08'],
                     len(graphs), HERE_PTR if graphs else 0)
    struct.pack_into('<iIQQ', out, 0x18, hull_group_count, 0, HERE_PTR if hg else 0,
                     HERE_PTR if hull_ids is not None else 0)
    struct.pack_into('<iIQ', out, 0x30, len(boxes) if boxes is not None else 0, 0,
                     HERE_PTR if boxes is not None else 0)
    struct.pack_into('<iIQ', out, 0x40, len(vols) if vols is not None else 0, 0,
                     HERE_PTR if vols is not None else 0)
    nl = len(links['kind_hash']) if links is not None else 0
    struct.pack_into('<iIQ', out, 0x50, nl, 0, HERE_PTR if links is not None else 0)
    ns = len(segs['code']) if segs is not None else 0
    struct.pack_into('<iIQ', out, 0xA8, ns, 0, HERE_PTR if segs is not None else 0)

    frames = [_encode_frame(g['frame']) for g in graphs]
    for g, fb in zip(graphs, frames):
        rec = bytearray(GRAPH_RECORD_SIZE)
        struct.pack_into('<IIIi', rec, 0, 0, g['slot_04'], 0, len(fb))
        struct.pack_into('<IIIQQ', rec, 0x4C, g['mask_4c'], 0, g['scratch_flag'], HERE_PTR,
                         HERE_PTR if g['scratch_pointer_set'] else 0)
        out += rec
    for g, fb in zip(graphs, frames):
        out += bytes(4) + fb
        if g['scratch_flag'] == 1 and g['scratch_pointer_set']:
            out += bytes(len(fb))
    if hg:
        for grp in hg:
            out += struct.pack('<QiI', HERE_PTR if grp['pointer_set'] else 0, len(grp['hulls']), 0)
        for grp in hg:
            if not grp['pointer_set']:
                continue
            for h in grp['hulls']:
                out += struct.pack('<QI', h['key'], h['plane_count']) + _pack_floats(h['extent']) + \
                    _pack_floats(h['origin']) + struct.pack('<I', h['kind'])
            for h in grp['hulls']:
                if h['key'] & HULL_PLANES_LOADED:
                    out += _pack_floats(h['planes'])
    if hull_ids is not None:
        for hx in hull_ids:
            out += bytes.fromhex(hx)
    if boxes is not None:
        for b in boxes:
            out += struct.pack('<QI', HERE_PTR if b['pointer_set'] else 0, b['plane_count']) + \
                _pack_floats(b['origin']) + struct.pack('<2I', b['index'], 0)
        for b in boxes:
            if b['pointer_set']:
                out += _pack_floats(b['planes'])
    if vols is not None:
        for v in vols:
            out += struct.pack('<QI', HERE_PTR if v['pointer_set'] else 0, v['plane_count']) + \
                _pack_floats(v['origin']) + bytes(16) + struct.pack('<2I', v['v28'], v['v2c']) + \
                _pack_floats([v['v30']]) + struct.pack('<I', v['v34'])
        for v in vols:
            if v['pointer_set']:
                out += _pack_floats(v['planes'])
            out += bytes(VOLUME_TRAILER_SIZE)
    if links is not None:
        for i in range(nl):
            a = _pack_floats([links['ax'][i], links['ay'][i], links['az'][i]])
            b = _pack_floats([links['bx'][i], links['by'][i], links['bz'][i]])
            out += a + a + b + b + struct.pack('<4I', links['kind_hash'][i], links['link_id'][i], 0,
                                               links['link_type'][i]) + \
                struct.pack('<I', links['flags'][i]) + _pack_floats([links['weight'][i]]) + bytes(4)
        for i in range(nl):
            out += struct.pack('<3I', links['trailer_hash'][i], links['trailer_id'][i], 0)
    if segs is not None:
        for i in range(ns):
            out += struct.pack('<2I', segs['segment_class'][i], segs['code'][i]) + _pack_floats(segs['points'][i])
    return bytes(out)


def roundtrip(blob):
    """(same, model): decode strictly, push the model through JSON, re-encode, compare bytes."""
    model = parse(blob)
    again = encode(json.loads(json.dumps(model, allow_nan=True)))
    return again == bytes(blob), model


# --------------------------------------------------------------------------- status / reporting

def writer_status():
    """No authoring writer. encode() is a re-serializer of decoded stock models only."""
    return dict(
        writer=False,
        level='reader_and_reserializer',
        reserializer=True,
        can=['decode every byte of a stock navmesh asset into named fields (19/19 stock zones)',
             'rebuild the asset byte-identically from those fields, recomputing frame sizes, NavPower '
             'checksums, section/graph sizes and KD-tree right offsets',
             'validate edge reciprocity, KD coverage, area radius bounds and every PROVEN constant'],
        cannot=['author a navmesh for a new map: the UNKNOWN fields below have no generation rule',
                'claim BO7 accepts a modified or new navmesh (never loaded in game)'],
        statement='Full read of the BO7 navmesh asset and its NavPower payload, proven by byte-identical '
                  'rebuild on 19 stock zones. Writing new navigation data stays refused until the named '
                  'fields are understood and an engine load test exists.',
        blockers=list(WRITER_BLOCKERS))


def summary(blob, strict=True):
    m = parse(blob, strict=strict)
    frames = [g['frame'] for g in m['graphs']]
    navsets = {}
    names = []
    for f in frames:
        if f['payload']:
            v = f['payload']['navset_version']
            navsets[v] = navsets.get(v, 0) + 1
            names += [g['name'] for g in f['payload']['graphs'] if g['name']]
    acct = m['byte_accounting']
    total = float(sum(acct.values()))
    return dict(asset_bytes=m['asset_bytes'], ai_group_key='0x%016x' % m['header']['ai_group_key'],
                graph_records=len(m['graphs']), frames_by_navset=navsets,
                empty_frames=m['checks']['empty_frames'],
                scratch_blocks=sum(1 for g in m['graphs'] if g['scratch_flag']),
                checks=m['checks'],
                hull_groups=len(m['hull_groups']), hulls=sum(len(g['hulls']) for g in m['hull_groups']),
                boxes=len(m['boxes'] or []), volumes=len(m['volumes'] or []),
                links=len(m['links']['kind_hash']) if m['links'] else 0,
                segments=len(m['segments']['code']) if m['segments'] else 0,
                graph_names=sorted(set(names))[:12],
                byte_accounting=acct,
                byte_share={k: round(v / total, 4) for k, v in acct.items()},
                sections=m['section_count'])


def blobs_from_zone(data):
    """[(offset, bytes)] for every navmesh asset in an unpacked .dec zone (via the shared walker)."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    try:
        import bo7_map_inspect as bmi
    except Exception as exc:                                    # pragma: no cover
        raise NavmeshError('locating navmesh inside a zone needs tools/bo7_map_inspect.py: %s' % exc)
    try:
        zone = bmi.Zone(data)
    except Exception as exc:
        raise NavmeshError('the shared zone walker could not walk this zone: %s' % exc)
    out = []
    for asset in zone.of(NAVMESH_TYPE_NAME):
        off, size = asset['offset'], asset['size']
        _require(0 < size and off + size <= len(data), 'navmesh at 0x%x has an impossible size' % off)
        nexts = [a['offset'] for a in zone.assets if a['offset'] > off]
        if nexts:
            _require(min(nexts) == off + size, 'navmesh at 0x%x walks to 0x%x but the next asset starts at '
                     '0x%x; the extent is not trusted' % (off, off + size, min(nexts)))
        out.append((off, bytes(data[off:off + size])))
    return out


def load_any(path):
    with open(path, 'rb') as fh:
        data = fh.read()
    if path.lower().endswith('.dec'):
        found = blobs_from_zone(data)
        _require(found, 'no navmesh asset in %s' % path)
        return [('%s @0x%x' % (os.path.basename(path), off), b) for off, b in found]
    return [(os.path.basename(path), data)]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd', choices=('verify', 'summary', 'status'))
    ap.add_argument('paths', nargs='*')
    ap.add_argument('--json')
    ap.add_argument('--lenient', action='store_true', help='only structural checks')
    a = ap.parse_args(argv)
    if a.cmd == 'status':
        print(json.dumps(writer_status(), indent=1))
        return 0
    results, bad = {}, 0
    for path in a.paths:
        for label, blob in load_any(path):
            try:
                if a.cmd == 'verify':
                    same, model = roundtrip(blob)
                    c = model['checks']
                    acct = model['byte_accounting']
                    print('%-44s %s %9d B  %3d graphs  %6d areas  %7d edges  unknown %.1f %%'
                          % (label, 'OK  ' if same else 'DIFF', len(blob), c['graphs'], c['areas'], c['edges'],
                             100.0 * acct[UNKNOWN] / len(blob)))
                    bad += 0 if same else 1
                else:
                    results[label] = summary(blob, strict=not a.lenient)
            except NavmeshError as exc:
                bad += 1
                results[label] = dict(error=str(exc))
                print('%-44s FAIL %s' % (label, exc), file=sys.stderr)
    if a.cmd == 'summary':
        text = json.dumps(results, indent=1)
        if a.json:
            with open(a.json, 'w', encoding='utf-8') as fh:
                fh.write(text)
            print('wrote', a.json)
        else:
            print(text)
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
