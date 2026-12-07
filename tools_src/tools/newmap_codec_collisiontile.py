"""BO7 collisiontile for newmap_gate.py.

Box tiles are read and written with named fields (bo7_collision_boxes.py, Gauty's proven system, byte for byte like
the stock ones). Compressed-mesh tiles (Havok root 0x207, most stock tiles) are READ by
newmap_codec_collisiontile_mesh.py: 26/26 stock mesh tiles decode, round-trip byte for byte and give triangles inside
their tile. They are only re-written from a decoder dict; authoring a new mesh tile is refused (node_frame_code,
triangle flag, run-value table, wrapper block and non-box compound shapes are not understood).
Anything else (other convex shapes, unknown headers) is refused instead of guessed. Nothing here was loaded by BO7.
"""
import bo7_collision_boxes as B

STATUS = "boxes_and_mesh_read"
_MESH_MARKER = (0x7000000000000000).to_bytes(8, "little")


def decode(data: bytes) -> dict:
    try:
        return B.decode(data)
    except B.NotBoxes as e:
        if len(data) >= 0x30 and data[0x28:0x30] == _MESH_MARKER:
            import newmap_codec_collisiontile_mesh as M
            try:
                return M.decode_tile(data)
            except Exception as me:  # noqa: BLE001 - refuse, never guess
                raise NotImplementedError("collisiontile: not boxes (%s) and not a readable mesh tile (%s)" % (e, me))
        raise NotImplementedError("collisiontile: only box tiles and 0x207 mesh tiles are understood: %s" % e)


def encode(data: dict) -> bytes:
    if data.get("format") == "bo7_collisiontile_mesh_tile":
        import newmap_codec_collisiontile_mesh as M
        return M.rebuild_tile(data)          # re-writes a decoder dict only; new meshes are refused there
    if not data.get("bodies") or not data.get("tree"):
        raise NotImplementedError("collisiontile: only box tiles (or decoded mesh tiles) can be written")
    return B.encode(data)
