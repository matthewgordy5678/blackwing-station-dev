"""newnav_navmesh.py - Read, validate, and write BO7 navmesh (srv_*.ff navmesh asset).

NavPower format per bo7_map_inspect.py:
- 24-byte header
- Version 2 or 3 (version at byte 4)
- Size at bytes 4-7 (little-endian u32, equals total_size - 24)
- Checksum at bytes 12-15 (u32, sum of all 32-bit words after header)
- Version 3 has agent params at offset 0x60: 5 floats (agent) + 6 floats (box)

Usage:
  py -3 tools/newnav_navmesh.py read <srv_ff> --json out.json
  py -3 tools/newnav_navmesh.py parse <srv_ff|graph.bin> [--json out.json]
  py -3 tools/newnav_navmesh.py validate <srv_ff|graph.bin>
  py -3 tools/newnav_navmesh.py blockers
  py -3 tools/newnav_navmesh.py write-byte-for-byte <srv_ff> <out_ff>
  py -3 tools/newnav_navmesh.py make-flat --size 2000 --height 0 --out out.navmesh
  py -3 tools/newnav_navmesh.py make-hole --size 2000 --hole-radius 500 --height 0 --out out.navmesh
  py -3 tools/newnav_navmesh.py make-stairs --size 2000 --floor-height 0 --step-height 16 --out out.navmesh

`parse`/`validate` use the genuine evidence-based payload reader (see the
"Genuine NavPower v3 payload reader" section, which labels every field
PROVEN / INFERRED / UNKNOWN). `make-*` output is a non-genuine placeholder.
"""
import argparse
import json
import os
import struct
import sys
import tempfile
import subprocess

ACTS = os.environ.get('BO7_ACTS', r'E:\zm_bo7_custom_ff\_mapres\acts\acts.exe')
PROFILE = os.environ.get('BO7_ZONE_TABLES', r'C:\Tools\GrayWolf\app\zonekit\profiles\bo7')

# Import the Zone class from bo7_map_inspect
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bo7_map_inspect as bmi


def unpack_ff(path, acts=None):
    """Unpack .ff to bytes using Atian tools."""
    if not path.lower().endswith('.ff'):
        with open(path, 'rb') as fh:
            return fh.read()
    acts = acts or ACTS
    if not os.path.isfile(acts):
        raise RuntimeError('Atian tools not found: ' + acts)
    tmp = tempfile.mkdtemp(prefix='bo7map_', dir=os.path.dirname(os.path.dirname(os.path.abspath(acts))))
    try:
        r = subprocess.run([acts, 'fastfile', '-r', 'assets', '-p', '-i', '--gameId', 'bo7', '-d', '-l', '-o', tmp, os.path.abspath(path)],
                           capture_output=True, text=True, errors='replace', timeout=900)
        out = os.path.join(tmp, os.path.basename(path) + '.dec')
        if not os.path.isfile(out):
            raise RuntimeError('could not unpack %s: %s' % (path, (r.stdout + r.stderr)[-300:]))
        with open(out, 'rb') as fh:
            return fh.read()
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)


def nav_checksum(blob):
    """Checksum = sum of all 32-bit words after 24-byte header."""
    d = blob[24:24 + (len(blob) - 24) // 4 * 4]
    return sum(struct.unpack('<%dI' % (len(d) // 4), d)) & 0xFFFFFFFF


def read_navmesh(srv_ff):
    """Read navmesh from srv_*.ff file using bo7_map_inspect's Zone."""
    data = unpack_ff(srv_ff)
    zone = bmi.Zone(data)
    out = []
    for asset in zone.of('navmesh'):
        # Find the valid navmesh part within the asset
        found = False
        for kind, o, n, t, cnt, _ in zone.parts(asset):
            if kind == 'read' and n >= 0x90:
                b = data[o:o+n]
                if len(b) >= 24:
                    version, size_field = struct.unpack_from('<II', b, 4)
                    expected = n - 24
                    if version in (2, 3) and size_field == expected:
                        x = dict(offset=o, size=n, version=version,
                                 checksum_ok=nav_checksum(b) == struct.unpack_from('<I', b, 12)[0],
                                 stored_checksum=struct.unpack_from('<I', b, 12)[0],
                                 computed_checksum=nav_checksum(b))
                        if version == 3 and len(b) >= 0x60 + 44:
                            w = struct.unpack_from('<11f', b, 0x60)
                            x['agent'] = [round(v, 2) for v in w[:5]]
                            x['box'] = [round(v, 1) for v in w[5:]]
                        out.append(x)
                        found = True
                        break
        if not found:
            # Fallback: report raw asset
            b = data[asset['offset']:asset['offset'] + asset['size']]
            if len(b) >= 24:
                version, size_field = struct.unpack_from('<II', b, 4)
                expected = len(b) - 24
                if version in (2, 3) and size_field == expected:
                    x = dict(offset=asset['offset'], size=asset['size'], version=version,
                             checksum_ok=nav_checksum(b) == struct.unpack_from('<I', b, 12)[0],
                             stored_checksum=struct.unpack_from('<I', b, 12)[0],
                             computed_checksum=nav_checksum(b))
                    out.append(x)
    return out


def extract_navmesh_blobs(srv_ff, out_prefix):
    """Extract raw navmesh blobs from srv_ff for byte-for-byte verification.
    
    The navmesh asset is a container with multiple parts. The actual navmesh data
    is a 'read' part with version 2 or 3 where size_field matches payload size.
    """
    data = unpack_ff(srv_ff)
    zone = bmi.Zone(data)
    
    navmeshes = zone.of('navmesh')
    if not navmeshes:
        raise RuntimeError('No navmesh found in ' + srv_ff)
    
    blobs = []
    for i, asset in enumerate(navmeshes):
        # Find the valid navmesh part within the asset
        found = False
        for kind, o, n, t, cnt, _ in zone.parts(asset):
            if kind == 'read' and n >= 0x90:
                b = data[o:o+n]
                if len(b) >= 24:
                    version, size_field = struct.unpack_from('<II', b, 4)
                    expected = n - 24
                    if version in (2, 3) and size_field == expected:
                        blob = b
                        blobs.append(blob)
                        out_path = '%s_navmesh%d.bin' % (out_prefix, i)
                        with open(out_path, 'wb') as fh:
                            fh.write(blob)
                        print('Wrote navmesh %d (%d bytes, version %d) to %s' % (i, len(blob), version, out_path))
                        found = True
                        break
        if not found:
            print('WARNING: No valid navmesh part found in asset %d' % i)
            # Fallback: write the raw asset for manual inspection
            blob = data[asset['offset']:asset['offset'] + asset['size']]
            blobs.append(blob)
            out_path = '%s_navmesh%d_rawasset.bin' % (out_prefix, i)
            with open(out_path, 'wb') as fh:
                fh.write(blob)
            print('Wrote raw asset (%d bytes) to %s' % (len(blob), out_path))
    
    return blobs


PLACEHOLDER_MAGIC = 0x4E41564D  # b'NAVM' - guessed marker used only by the placeholder writer


def is_placeholder(blob):
    """True when blob was produced by write_navmesh_flat (NOT a genuine navmesh).

    Genuine NavPower v3 graphs never start with PLACEHOLDER_MAGIC; they start
    with the framed marker b'\\0\\0\\0\\0\\3\\0\\0\\0'.
    """
    return len(blob) >= 4 and struct.unpack_from('<I', blob, 0)[0] == PLACEHOLDER_MAGIC


def write_navmesh_flat(size=2000, height=0, version=3, agent_params=None):
    """Create a flat square navmesh placeholder with valid checksum.

    STATUS: NON-GENUINE PLACEHOLDER. Do not present output of this function as
    a NavPower navmesh. It writes a made-up 'NAVM' magic, a size field and a
    zero payload; it is accepted by nothing that reads NavPower v3 structure.

    The genuine payload reader below (:func:`parse_payload`) rejects this
    output. Real authoring is blocked on the fields listed by
    :func:`writer_blockers`; generation also requires the NavPower SDK.

    Kept byte-identical on purpose: callers such as build_own_map_package.py
    write these bytes into packages and gate results depend on them.
    """
    if agent_params is None:
        agent_params = [72.0, 3.5, 14.0, 10.0, 72.0]
    
    # Minimal placeholder: header + empty payload
    payload = b'\x00' * 1000
    blob = bytearray()
    blob += struct.pack('<I', 0x4E41564D)  # 'NAVM' magic (guess)
    blob += struct.pack('<I', version)
    blob += struct.pack('<I', len(payload))  # size field
    blob += struct.pack('<I', 0)  # checksum placeholder
    blob += b'\x00' * 16  # reserved
    blob += payload
    
    # Fix checksum
    chk = nav_checksum(blob)
    blob[12:16] = struct.pack('<I', chk)
    
    return bytes(blob)


# ===========================================================================
# Genuine NavPower v3 payload reader / validator
# ===========================================================================
#
# EVIDENCE BASE (byte evidence only; nothing below is guessed):
#   36 genuine NavPower version-3 payloads holding 38 subgraph records, all
#   taken from stock zones: srv_zm_sat_ruby (4), srv_zm_sat_hornet (12) and
#   srv_zm_sat_scarab (19) navmesh assets, plus the single graph of
#   srv_mp_sat_green_screen.ff (unpacked with acts). Every claim marked
#   PROVEN holds on all 38 subgraph records (45,190 polygons / 172,302 vertex
#   records) unless a narrower scope is stated in the note.
#
# Confidence labels used everywhere in this module:
#   PROVEN   - byte identical behaviour on 100% of the evidence set
#   INFERRED - consistent on the evidence set but with counter-examples or a
#              semantic interpretation that is not itself provable offline
#   UNKNOWN  - bytes are present and preserved, meaning not established
#
# The reader is deliberately strict: it walks the polygon table using the
# declared per-polygon vertex count and requires the table to end exactly at
# 0x188 + section_a_bytes where a trailing 6-float bounding box sits. That
# end condition holds on 38/38 subgraphs, so a mismatch is treated as corrupt
# input rather than silently tolerated.

FRAME_MARKER = b'\x00\x00\x00\x00\x03\x00\x00\x00'
FRAME_HEADER_BYTES = 24
FRAME_TAIL_BYTES = 8

HEADER_BYTES = 0x150            # fixed header, shared by every subgraph
PREFIX_BLOCK_OFFSET = 0x150     # 56-byte block between header and polygons
PREFIX_BLOCK_BYTES = 0x38
POLY_TABLE_OFFSET = 0x188       # first polygon header
POLY_HEADER_WORDS = 14
POLY_HEADER_BYTES = POLY_HEADER_WORDS * 4
VERTEX_BYTES = 32
VERTEX_WORDS = VERTEX_BYTES // 4
POLY_PAD_BYTES = 16
BBOX_BYTES = 24
BBOX_OFFSET_IN_HEADER = 0x5C
AGENT_OFFSET_IN_HEADER = 0x48
NAME_OFFSET_IN_HEADER = 0x8C
NAME_BYTES = 56

POLY_MARKER = 0xFFFFFFFF
POLY_PACKED_CONST = 0x01FFFF80
POLY_PACKED_MASK = 0xFFFFFF80
VERTEX_COUNT_MASK = 0x7F
NO_NEIGHBOUR = 0x000FFFFF
VERTEX_INDEX_SHIFT = 25
MAX_VERTICES_PER_POLY = 32

# Byte-identical in every subgraph of every stock zone (3,244 occurrences).
PREFIX_SIGNATURE = struct.pack(
    '<8I', 0xDA927018, 0xB1CE5464, 0x15693E85, 0x046A46F8,
    0xD90E7396, 0x68672F16, 0x4A4AF7D4, 0x766857D0)

FIELD_CONFIDENCE = {
    'version_word': ('PROVEN', 'u32 @0x00 == 0x00010000 on 38/38 (v3 graphs)'),
    'end_minus_16': ('PROVEN', 'u32 @0x04 == payload_len - 16 on 38/38'),
    'subgraph_index': ('INFERRED', 'u32 @0x24, small counter (0-9); meaning not proven'),
    'section_a_bytes': ('PROVEN', 'u32 @0x28 == polygon table + bbox length measured from 0x188'),
    'section_b_bytes': ('INFERRED', 'u32 @0x2c, bytes of undecoded second table; over-counts by 56 in 9 subgraphs'),
    'flags_0x34': ('INFERRED', 'u32 @0x34 is 0 or 56 on 38/38 subgraphs; no other values seen, meaning unknown (it shifts whether the prefix block is billed to the header or to section A)'),
    'flags_0x38': ('PROVEN', 'u32 @0x38 == 56 on 38/38'),
    'agent_params': ('PROVEN', '5 floats @0x48: 72.0 first and last on 38/38; middle three vary per zone (3.5/14/10, 3.0/24/10, 5.0/15/10, 5.0/15/15, 10/55/38)'),
    'bbox': ('PROVEN', '6 floats @0x5c equal the vertex bounding box within 0.05 on 38/38'),
    'island_count': ('PROVEN', 'u32 @0x74 == 2 on 38/38'),
    'scale_1': ('PROVEN', 'float @0x84 == 1.0 on 38/38'),
    'auto_inclusion_name': ('INFERRED', "56-byte field @0x8c: 'auto_inclusion i: %d j: %d' or zeros; tile label, not required for geometry"),
    'fixed_block_0xf0': ('UNKNOWN', '16 constant bytes, purpose unknown'),
    'fixed_block_0x100': ('UNKNOWN', '80 constant bytes, purpose unknown'),
    'prefix_signature': ('UNKNOWN', '8 constant words @0x150, purpose unknown; used only as a subgraph locator'),
    'poly_center': ('PROVEN', 'float3 @+0x00, polygon centre'),
    'poly_radius': ('PROVEN', 'float @+0x0c; contains every vertex of the polygon (0/45,190 violations)'),
    'poly_marker': ('PROVEN', 'u32 @+0x10 == 0xffffffff on 45,190/45,190'),
    'poly_flags': ('UNKNOWN', 'u32 @+0x14: 0 or one of 0x10000000/0x20000000/0x30000000/0x40000000/0x60000000/0x80000000'),
    'poly_packed': ('PROVEN', 'u32 @+0x18 == 0x01FFFF80 | vertex_count; count is 3..17 in stock data'),
    'poly_aux': ('UNKNOWN', 'u32 @+0x1c: 50 distinct values (0x02110000, 0x03114800, ...)'),
    'poly_zero_words': ('PROVEN', 'u32 @+0x20..+0x2c == 0 on 45,190/45,190'),
    'poly_child_ref': ('UNKNOWN', 'u32 @+0x30: 20,393 distinct, 32,067 nonzero, never a polygon offset (0/32,067)'),
    'poly_zero_tail': ('PROVEN', 'u32 @+0x34 == 0 on 45,190/45,190'),
    'poly_pad': ('PROVEN', 'exactly 16 zero bytes between polygons on 45,152/45,152 junctions'),
    'vertex_position': ('PROVEN', 'float3 @+0x00, polygon-local vertex position'),
    'vertex_f0': ('UNKNOWN', 'u32 @+0x0c: {0, 0x20000, 0x40000000, 0x80000000} in stock data'),
    'vertex_f1': ('UNKNOWN', 'u32 @+0x10: 4,872 distinct values, almost certainly an id/offset into section B'),
    'vertex_f2': ('PROVEN', 'u32 @+0x14 == (vertex_index << 25) | 0x000FFFFF on 172,302/172,302'),
    'vertex_f3': ('UNKNOWN', 'u32 @+0x18: 0 or a 24-bit-ish value (66,057 nonzero)'),
    'vertex_f4': ('PROVEN', 'u32 @+0x1c == 0 on all fully present records'),
    'section_b': ('UNKNOWN', 'second table after the bbox: 32-bit tokens (0x10000010, 0x8000xxxx) plus float pairs; no written spec found and none decoded here'),
    'graph_tail': ('UNKNOWN', 'trailing bytes after section B (usually 32); content varies per subgraph'),
}

WRITER_STATUS = 'no genuine writer implemented: see writer_blockers()'

# Header words that are read out verbatim for reporting (offset, name).
HEADER_WORD_FIELDS = (
    (0x00, 'version_word'), (0x04, 'end_minus_16'), (0x08, 'one_a'),
    (0x0C, 'zero_a'), (0x10, 'zero_b'), (0x14, 'value_55_a'),
    (0x18, 'one_b'), (0x1C, 'zero_c'), (0x20, 'value_55_b'),
    (0x24, 'subgraph_index'), (0x28, 'section_a_bytes'),
    (0x2C, 'section_b_bytes'), (0x30, 'zero_d'), (0x34, 'flags_0x34'),
    (0x38, 'flags_0x38'), (0x3C, 'zero_e'), (0x40, 'tail_ref'),
    (0x44, 'zero_f'), (0x74, 'island_count'),
)


class NavPayloadError(ValueError):
    """Raised when bytes do not follow the proven NavPower v3 layout."""


def _u32(buf, off):
    return struct.unpack_from('<I', buf, off)[0]


def _f32(buf, off):
    return struct.unpack_from('<f', buf, off)[0]


def _words(buf, off, count):
    return list(struct.unpack_from('<%dI' % count, buf, off))


def _sum_words(buf):
    n = len(buf) // 4 * 4
    return sum(struct.unpack_from('<%dI' % (n // 4), buf, 0)) & 0xFFFFFFFF


def split_graphs(blob):
    """Split a navmesh asset into framed NavPower v3 graphs.

    Framing itself (24-byte header, size @+8, checksum @+12, 8-byte tail) was
    already proven by nav_graph_frame.py over 38/38 stock graphs; this helper
    only wraps it so the payload reader can be fed from a .ff/.bin directly.
    """
    out = []
    pos = 0
    while True:
        i = blob.find(FRAME_MARKER, pos)
        if i < 0:
            break
        size = _u32(blob, i + 8)
        stored = _u32(blob, i + 12)
        if size and i + FRAME_HEADER_BYTES + size <= len(blob):
            payload = blob[i + FRAME_HEADER_BYTES:i + FRAME_HEADER_BYTES + size]
            out.append(dict(
                offset=i, size=size, stored_checksum=stored,
                checksum_ok=_sum_words(payload) == stored, payload=payload))
            pos = i + FRAME_HEADER_BYTES + size
        else:
            pos = i + 4
    return out


def _prefix_offsets(payload):
    """Offsets of the constant 56-byte prefix block (subgraph locator)."""
    found = []
    i = payload.find(PREFIX_SIGNATURE)
    while i >= 0:
        found.append(i)
        i = payload.find(PREFIX_SIGNATURE, i + 1)
    return found


def _walk_polygons(payload, table_offset, table_bytes):
    """Walk the polygon table. Returns (polygons, table_end, bbox_words)."""
    pos = table_offset
    expected_end = table_offset + table_bytes
    polys = []
    while True:
        if pos + POLY_HEADER_BYTES > len(payload):
            raise NavPayloadError('polygon table runs past payload at 0x%x' % pos)
        head = _words(payload, pos, POLY_HEADER_WORDS)
        if head[4] != POLY_MARKER:
            raise NavPayloadError('missing 0xffffffff polygon marker at 0x%x' % pos)
        packed = head[6]
        nv = packed & VERTEX_COUNT_MASK
        if not 1 <= nv <= MAX_VERTICES_PER_POLY:
            raise NavPayloadError('declared vertex count %d out of range at 0x%x' % (nv, pos))
        vstart = pos + POLY_HEADER_BYTES
        end = vstart + VERTEX_BYTES * nv
        if end > len(payload):
            raise NavPayloadError('vertex array runs past payload at 0x%x' % pos)
        truncated = False
        if end + BBOX_BYTES - 8 == expected_end:
            # Final polygon: the bbox's first two floats occupy the last 8
            # bytes of the final vertex record, so that record is 24 bytes and
            # its f3/f4 words are not present (proven on 38/38 subgraphs).
            truncated = True
        elif any(payload[end:end + POLY_PAD_BYTES]):
            raise NavPayloadError('non-zero polygon pad at 0x%x' % end)
        verts = []
        for i in range(nv):
            voff = vstart + VERTEX_BYTES * i
            w = _words(payload, voff, VERTEX_WORDS)
            present = not (truncated and i == nv - 1)
            verts.append(dict(
                offset=voff,
                position=[_f32(payload, voff), _f32(payload, voff + 4), _f32(payload, voff + 8)],
                f0=w[3], f1=w[4], f2=w[5],
                f3=w[6] if present else None,
                f4=w[7] if present else None,
                index=(w[5] >> VERTEX_INDEX_SHIFT) & 0x7F,
                no_neighbour=(w[5] & NO_NEIGHBOUR) == NO_NEIGHBOUR,
                truncated=not present,
                words=w))
        polys.append(dict(
            offset=pos,
            center=[_f32(payload, pos), _f32(payload, pos + 4), _f32(payload, pos + 8)],
            radius=_f32(payload, pos + 12),
            flags=head[5], packed=packed, aux=head[7],
            zero_words=head[8:12], child_ref=head[12], vertex_count=nv,
            vertices=verts, header_words=head,
            pad_bytes=0 if truncated else POLY_PAD_BYTES,
            truncated=truncated))
        if truncated:
            bbox_off = end - 8
            if bbox_off + BBOX_BYTES != expected_end:
                raise NavPayloadError('bbox not at expected table end (0x%x)' % bbox_off)
            return polys, expected_end, _words(payload, bbox_off, 6), bbox_off
        pos = end + POLY_PAD_BYTES


def _record(payload, record_start, prefix_offset):
    header = {}
    for off, name in HEADER_WORD_FIELDS:
        header[name] = _u32(payload, record_start + off)
    header['agent'] = [_f32(payload, record_start + AGENT_OFFSET_IN_HEADER + 4 * i) for i in range(5)]
    header['bbox'] = [_f32(payload, record_start + BBOX_OFFSET_IN_HEADER + 4 * i) for i in range(6)]
    section_a = header['section_a_bytes']
    section_b = header['section_b_bytes']
    table_offset = prefix_offset + PREFIX_BLOCK_BYTES
    polys, table_end, bbox_words, bbox_off = _walk_polygons(payload, table_offset, section_a)
    bbox = [struct.unpack('<f', struct.pack('<I', w))[0] for w in bbox_words]
    return dict(
        start=record_start, prefix_offset=prefix_offset, header=header,
        section_a_bytes=section_a, section_b_bytes=section_b,
        section_a_start=table_offset, table_end=table_end,
        bbox_offset=bbox_off,
        bbox_declared=header['bbox'], bbox_stored=bbox,
        polygons=polys)


def parse_payload(payload):
    """Decode a NavPower v3 payload (the bytes after the 24-byte frame header).

    Returns a dict of subgraphs with decoded polygons, vertices, bounding
    boxes and the opaque regions that follow them. Every byte range is
    recorded so :func:`roundtrip_bytes` can rebuild the exact input.
    """
    if len(payload) < POLY_TABLE_OFFSET + POLY_HEADER_BYTES:
        raise NavPayloadError('payload too small: %d bytes' % len(payload))
    prefixes = _prefix_offsets(payload)
    if not prefixes:
        raise NavPayloadError('no NavPower v3 prefix block found')
    prefixes = [p for p in prefixes if p >= HEADER_BYTES]
    if not prefixes:
        raise NavPayloadError('prefix block overlaps the header')
    records = []
    for prefix in prefixes:
        rec = _record(payload, prefix - HEADER_BYTES, prefix)
        if records and rec['start'] <= records[-1]['table_end']:
            continue  # overlapping false positive, not a real subgraph
        records.append(rec)
    if not records or records[0]['start'] != 0:
        raise NavPayloadError('payload does not start with a subgraph header')

    for i, rec in enumerate(records):
        nxt = records[i + 1]['start'] if i + 1 < len(records) else len(payload)
        rec['opaque_end'] = nxt
        rec['opaque_bytes'] = nxt - rec['table_end']
        rec['tail_bytes'] = 0
        if i + 1 == len(records) and rec['opaque_bytes'] >= FRAME_TAIL_BYTES:
            rec['tail_bytes'] = FRAME_TAIL_BYTES

    stats = dict(
        subgraphs=len(records),
        polygons=sum(len(r['polygons']) for r in records),
        vertices=sum(p['vertex_count'] for r in records for p in r['polygons']))
    return dict(payload_len=len(payload), records=records, stats=stats)


def _decode_regions(payload, parsed):
    """Byte ranges of the payload, classified. Must tile [0, len(payload))."""
    regions = []
    n = len(payload)
    for rec in parsed['records']:
        start = rec['start']
        regions.append((start, start + PREFIX_BLOCK_OFFSET, 'header'))
        regions.append((start + PREFIX_BLOCK_OFFSET, start + PREFIX_BLOCK_OFFSET + 32, 'prefix_signature'))
        regions.append((start + PREFIX_BLOCK_OFFSET + 32, rec['section_a_start'], 'prefix_zero'))
        polys = rec['polygons']
        for poly in polys:
            regions.append((poly['offset'], poly['offset'] + POLY_HEADER_BYTES, 'poly_header'))
            v0 = poly['offset'] + POLY_HEADER_BYTES
            if poly['truncated']:
                # Final vertex record is 24 bytes; the bounding box fills the
                # remaining 8 bytes of its 32-byte slot (proven 38/38).
                last = v0 + VERTEX_BYTES * poly['vertex_count'] - 8
                regions.append((v0, last, 'vertices'))
            else:
                end = v0 + VERTEX_BYTES * poly['vertex_count']
                regions.append((v0, end, 'vertices'))
                regions.append((end, end + POLY_PAD_BYTES, 'poly_pad'))
        regions.append((rec['bbox_offset'], rec['bbox_offset'] + BBOX_BYTES, 'bbox'))
        regions.append((rec['table_end'], rec['opaque_end'], 'section_b_and_tail'))
    ordered = sorted(regions)
    cursor = 0
    for lo, hi, kind in ordered:
        if lo != cursor:
            raise NavPayloadError('region gap/overlap at 0x%x (expected 0x%x, %s)' % (lo, cursor, kind))
        cursor = hi
    if cursor != n:
        raise NavPayloadError('regions end at 0x%x, payload is 0x%x bytes' % (cursor, n))
    return ordered


def roundtrip_bytes(payload, parsed=None):
    """Rebuild the payload from decoded values; must be byte identical.

    Every byte is written from a decoded field value, a proven constant, a
    proven zero pad, or a labelled opaque region - never copied implicitly
    except for the regions this reader explicitly reports as opaque.
    """
    parsed = parsed or parse_payload(payload)
    out = bytearray(len(payload))
    regions = _decode_regions(payload, parsed)
    poly_at = {}
    verts_at = {}
    bbox_at = {}
    for rec in parsed['records']:
        bbox_at[rec['bbox_offset']] = rec['bbox_stored']
        for poly in rec['polygons']:
            poly_at[poly['offset']] = poly['header_words']
            verts_at[poly['offset'] + POLY_HEADER_BYTES] = poly['vertices']
    for lo, hi, kind in regions:
        if kind == 'header':
            out[lo:hi] = payload[lo:hi]          # opaque header image (fields reported separately)
        elif kind in ('prefix_zero', 'poly_pad'):
            out[lo:hi] = b'\x00' * (hi - lo)     # proven zero fill
        elif kind == 'prefix_signature':
            out[lo:hi] = PREFIX_SIGNATURE
        elif kind == 'poly_header':
            out[lo:hi] = struct.pack('<14I', *poly_at[lo])
        elif kind == 'vertices':
            for v in verts_at[lo]:
                words = v['words'][:6] if v['truncated'] else v['words']
                voff = v['offset']
                out[voff:voff + 4 * len(words)] = struct.pack('<%dI' % len(words), *words)
        elif kind == 'bbox':
            out[lo:hi] = struct.pack('<6f', *bbox_at[lo])
        else:
            out[lo:hi] = payload[lo:hi]          # labelled opaque region
    return bytes(out)


def _check(checks, name, ok, detail, confidence='PROVEN', fatal=True):
    checks.append(dict(name=name, ok=bool(ok), detail=detail,
                       confidence=confidence, fatal=fatal))
    return ok


def validate_payload(payload):
    """Structural validation with confidence labels. Returns a dict report."""
    checks = []
    errors = []
    try:
        parsed = parse_payload(payload)
    except NavPayloadError as exc:
        return dict(ok=False, error=str(exc), checks=[], parsed=None, stats=None)

    n = len(payload)
    for i, rec in enumerate(parsed['records']):
        h = rec['header']
        tag = 'sg%d' % i
        if i == 0:
            _check(checks, tag + '.version_word', h['version_word'] == 0x00010000,
                   '0x%08x' % h['version_word'])
            _check(checks, tag + '.end_minus_16', h['end_minus_16'] == n - 16,
                   'declared %d, expected %d' % (h['end_minus_16'], n - 16))
        _check(checks, tag + '.flags_0x34',
               h['flags_0x34'] in (0, PREFIX_BLOCK_BYTES),
               '0x%x (observed {0, 56})' % h['flags_0x34'], 'INFERRED')
        _check(checks, tag + '.flags_0x38', h['flags_0x38'] == 0x38, '0x%x' % h['flags_0x38'])
        _check(checks, tag + '.island_count', h['island_count'] == 2, '0x%x' % h['island_count'])
        _check(checks, tag + '.scale_1', abs(parsed_float(payload, rec['start'] + 0x84) - 1.0) < 1e-6,
               'value %.6f' % parsed_float(payload, rec['start'] + 0x84), 'PROVEN', False)
        _check(checks, tag + '.section_a_end', rec['table_end'] == rec['section_a_start'] + rec['section_a_bytes'],
               'table end 0x%x' % rec['table_end'])
        dev = max(abs(a - b) for a, b in zip(rec['bbox_declared'], rec['bbox_stored']))
        _check(checks, tag + '.bbox_matches_vertices', dev <= 0.05,
               'max deviation %.4f' % dev)

        polys = rec['polygons']
        _check(checks, tag + '.polygons_present', bool(polys), '%d polygons' % len(polys))
        bad_marker = sum(1 for p in polys if p['header_words'][4] != POLY_MARKER)
        bad_packed = sum(1 for p in polys if (p['packed'] & POLY_PACKED_MASK) != POLY_PACKED_CONST)
        bad_zero = sum(1 for p in polys if any(p['zero_words']) or p['header_words'][13])
        bad_radius = 0
        bad_index = 0
        bad_sentinel = 0
        checked = 0
        for p in polys:
            cx, cy, cz = p['center']
            for vi, v in enumerate(p['vertices']):
                checked += 1
                vx, vy, vz = v['position']
                d = ((vx - cx) ** 2 + (vy - cy) ** 2 + (vz - cz) ** 2) ** 0.5
                if d > p['radius'] + 0.05:
                    bad_radius += 1
                if v['index'] != vi:
                    bad_index += 1
                if not v['no_neighbour']:
                    bad_sentinel += 1
        _check(checks, tag + '.poly_marker', bad_marker == 0, '%d bad of %d' % (bad_marker, len(polys)))
        _check(checks, tag + '.poly_packed_const', bad_packed == 0, '%d bad' % bad_packed)
        _check(checks, tag + '.poly_zero_words', bad_zero == 0, '%d bad' % bad_zero)
        _check(checks, tag + '.radius_contains_vertices', bad_radius == 0,
               '%d/%d outside' % (bad_radius, checked))
        _check(checks, tag + '.vertex_index_pattern', bad_index == 0, '%d/%d bad' % (bad_index, checked))
        _check(checks, tag + '.no_neighbour_sentinel', bad_sentinel == 0,
               '%d/%d bad' % (bad_sentinel, checked))

        b_accounting = rec['opaque_bytes'] - rec['section_b_bytes']
        _check(checks, tag + '.section_b_accounting',
               abs(b_accounting) in (0, 24, 32, 56),
               'opaque %d vs declared %d (delta %d)' % (rec['opaque_bytes'], rec['section_b_bytes'], b_accounting),
               'INFERRED', False)

    rt_ok = roundtrip_bytes(payload, parsed) == payload
    _check(checks, 'roundtrip_byte_identical', rt_ok, 'rebuilt from decoded fields')
    for c in checks:
        if not c['ok'] and c['fatal']:
            errors.append('%s: %s' % (c['name'], c['detail']))
    return dict(ok=not errors, error=None, checks=checks, errors=errors,
                parsed=parsed, stats=parsed['stats'])


def parsed_float(payload, off):
    return _f32(payload, off)


def is_genuine_v3_payload(payload):
    """True only when payload parses and validates with no fatal findings."""
    try:
        return bool(validate_payload(payload)['ok'])
    except (NavPayloadError, struct.error):
        return False


def writer_blockers():
    """Exact fields still missing for a genuine writer, with evidence status.

    Nothing here is estimated: each entry names bytes that exist in real stock
    graphs but whose meaning or generation rule has not been established from
    byte evidence, so no writer can reproduce them.
    """
    return [
        dict(field='section_b', status='UNKNOWN',
             offset='0x2c length, immediately after the bounding box',
             evidence='Undecoded bit-packed table (tokens 0x10000010, 0x8000xxxx, float pairs). '
                      'Present in all 36 subgraphs and clearly referenced by vertex/polygon ids, '
                      'but no spec and no cross-map invariant identifies its records.'),
        dict(field='vertex.f1', status='UNKNOWN', offset='vertex +0x10',
             evidence='4,872 distinct u32 values across 172,302 records; almost certainly an id into '
                      'section B. Cannot be generated without section B.'),
        dict(field='vertex.f3', status='UNKNOWN', offset='vertex +0x18',
             evidence='0 or a value with low 24 bits set in 66,057 records; no invariant found.'),
        dict(field='vertex.f0', status='UNKNOWN', offset='vertex +0x0c',
             evidence='Only {0, 0x20000, 0x40000000, 0x80000000} observed; per-vertex rule unknown.'),
        dict(field='polygon.flags', status='UNKNOWN', offset='polygon +0x14',
             evidence='0 or one of 0x10000000/0x20000000/0x30000000/0x40000000/0x60000000/0x80000000; '
                      'selection rule unknown.'),
        dict(field='polygon.aux', status='UNKNOWN', offset='polygon +0x1c',
             evidence='50 distinct values with bit patterns (0x02110000, 0x03114800 ...) of unknown meaning.'),
        dict(field='polygon.child_ref', status='UNKNOWN', offset='polygon +0x30',
             evidence='20,393 distinct values, 32,067 nonzero, never equal to a polygon offset '
                      '(0/32,067), so it is not a simple pointer and its target table is unidentified.'),
        dict(field='header.constants', status='UNKNOWN', offset='0x0f0..0x100, 0x100..0x150, 0x150..0x188',
             evidence='16 + 80 + 32 constant bytes identical in every stock subgraph. They can be copied '
                      'byte-for-byte but their purpose (probably compiled-in defaults/hashes) is unproven, '
                      'so a writer can only reproduce, not derive, them.'),
        dict(field='header.unknown_words', status='UNKNOWN', offset='0x18, 0x1c, 0x30, 0x3c, 0x40, 0x44',
             evidence='Constant in the evidence set only because all 36 subgraphs are stock; the rule '
                      'that keeps them consistent with a newly authored table is not proven.'),
        dict(field='container.accounting', status='INFERRED',
             offset='0x04, 0x28, 0x2c and subgraph boundaries',
             evidence='Section A length is exact on 38/38, but the section B length over-counts by 56 '
                      'bytes in 9 subgraphs and one stock payload is a 3-subgraph container whose '
                      'records start 56 bytes before the previous record\'s declared section B end. '
                      'Layout rule for multi-subgraph payloads is therefore not fully proven.'),
        dict(field='engine_acceptance', status='UNKNOWN', offset='n/a',
             evidence='No authored payload has ever been loaded by BO7. Proving a writer needs an '
                      'authorised live test (BO7 launch + install approval), which this task excludes.'),
    ]


def describe(payload):
    """Human-readable summary used by the CLI."""
    rep = validate_payload(payload)
    lines = ['payload: %d bytes' % len(payload)]
    if not rep['parsed']:
        lines.append('PARSE FAILED: ' + rep['error'])
        return '\n'.join(lines)
    st = rep['stats']
    lines.append('subgraphs=%d polygons=%d vertices=%d' % (st['subgraphs'], st['polygons'], st['vertices']))
    for i, rec in enumerate(rep['parsed']['records']):
        h = rec['header']
        lines.append('  sg%d @0x%x: section_a=%d section_b=%d polys=%d islands=%d agent=%s' % (
            i, rec['start'], rec['section_a_bytes'], rec['section_b_bytes'],
            len(rec['polygons']), h['island_count'], ['%.2f' % v for v in h['agent']]))
        lines.append('        bbox=%s stored=%s' % (
            ['%.2f' % v for v in rec['bbox_declared']],
            ['%.2f' % v for v in rec['bbox_stored']]))
        lines.append('        opaque after table=%d bytes (declared section_b=%d)' % (
            rec['opaque_bytes'], rec['section_b_bytes']))
    fails = [c for c in rep['checks'] if not c['ok']]
    lines.append('checks: %d run, %d failed' % (len(rep['checks']), len(fails)))
    for c in fails:
        lines.append('  FAIL[%s] %s: %s' % (c['confidence'], c['name'], c['detail']))
    return '\n'.join(lines)


def _load_payloads(path):
    """Yield (label, payload, frame) from a zone, a framed blob or a bare payload.

    Zones are read through the navmesh assets that bo7_map_inspect identifies,
    so unrelated version-3-looking byte runs elsewhere in the zone are not
    mistaken for walking meshes. Bare files fall back to frame scanning.
    """
    data = unpack_ff(path)
    base = os.path.basename(path)
    blobs = []
    try:
        zone = bmi.Zone(data)
        for asset in zone.of('navmesh'):
            for kind, off, size, _t, _c, _h in zone.parts(asset):
                if kind != 'read' or size < 0x90:
                    continue
                blob = data[off:off + size]
                if _u32(blob, 4) == 3 and _u32(blob, 8) == size - 24:
                    blobs.append(blob)
    except Exception:
        blobs = []
    if blobs:
        for ai, blob in enumerate(blobs):
            for gi, g in enumerate(split_graphs(blob)):
                yield '%s navmesh%d graph%d' % (base, ai, gi), g['payload'], g
        return
    graphs = split_graphs(data)
    if graphs:
        for i, g in enumerate(graphs):
            yield '%s graph%d' % (base, i), g['payload'], g
        return
    yield base, data, None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd', choices=['read', 'extract', 'make-flat', 'make-hole', 'make-stairs',
                                    'checksum', 'parse', 'validate', 'blockers'])
    ap.add_argument('input', nargs='?')
    ap.add_argument('output', nargs='?')
    ap.add_argument('--json', help='write JSON output')
    ap.add_argument('--size', type=int, default=2000)
    ap.add_argument('--height', type=float, default=0)
    ap.add_argument('--hole-radius', type=int, default=500)
    ap.add_argument('--step-height', type=int, default=16)
    a = ap.parse_args()

    if a.cmd in ('parse', 'validate'):
        if not a.input:
            print('Usage: newnav_navmesh.py %s <srv_ff|graph.bin> [--json out.json]' % a.cmd)
            return 1
        rows = []
        failed = 0
        for label, payload, frame in _load_payloads(a.input):
            rep = validate_payload(payload)
            row = dict(label=label, payload_bytes=len(payload),
                       frame_checksum_ok=None if frame is None else frame['checksum_ok'],
                       ok=rep['ok'], stats=rep['stats'],
                       failures=[dict(name=c['name'], confidence=c['confidence'], detail=c['detail'])
                                 for c in rep['checks'] if not c['ok']])
            rows.append(row)
            failed += 0 if rep['ok'] else 1
            print('%s: %s' % (label, 'OK' if rep['ok'] else 'FAILED'))
            print('  ' + describe(payload).replace('\n', '\n  '))
        if a.json:
            with open(a.json, 'w') as fh:
                json.dump(rows, fh, indent=2)
            print('Wrote JSON to', a.json)
        print('%d graph(s), %d failed' % (len(rows), failed))
        return 0 if failed == 0 else 2

    if a.cmd == 'blockers':
        print('genuine writer status: ' + WRITER_STATUS)
        for b in writer_blockers():
            print('- %-22s %-9s %s' % (b['field'], b['status'], b['offset']))
            print('    %s' % b['evidence'])
        return 0
    
    if a.cmd == 'read':
        if not a.input:
            print('Usage: newnav_navmesh.py read <srv_ff> [--json out.json]')
            return 1
        res = read_navmesh(a.input)
        for x in res:
            print(x)
        if a.json:
            with open(a.json, 'w') as fh:
                json.dump(res, fh, indent=2)
            print('Wrote JSON to', a.json)
        return 0
    
    elif a.cmd == 'extract':
        if not a.input or not a.output:
            print('Usage: newnav_navmesh.py extract <srv_ff> <out_prefix>')
            return 1
        blobs = extract_navmesh_blobs(a.input, a.output)
        print('Extracted %d navmesh blobs' % len(blobs))
        return 0
    
    elif a.cmd == 'checksum':
        if not a.input:
            print('Usage: newnav_navmesh.py checksum <navmesh.bin>')
            return 1
        with open(a.input, 'rb') as fh:
            blob = fh.read()
        print('Size:', len(blob))
        print('Version:', blob[4] if len(blob) > 4 else '?')
        print('Size field:', struct.unpack_from('<I', blob, 4)[0] if len(blob) > 8 else '?')
        print('Stored checksum:', struct.unpack_from('<I', blob, 12)[0] if len(blob) > 16 else '?')
        print('Computed checksum:', nav_checksum(blob))
        print('OK' if nav_checksum(blob) == struct.unpack_from('<I', blob, 12)[0] else 'CHECKSUM MISMATCH')
        return 0
    
    elif a.cmd in ('make-flat', 'make-hole', 'make-stairs'):
        print('WARNING: Real navmesh generation requires NavPower SDK.')
        print('This creates a placeholder with valid checksum only.')
        blob = write_navmesh_flat(a.size, a.height)
        out = a.output or 'navmesh_%s.bin' % a.cmd
        with open(out, 'wb') as fh:
            fh.write(blob)
        print('Wrote placeholder to', out)
        return 0
    
    return 1


if __name__ == '__main__':
    sys.exit(main())