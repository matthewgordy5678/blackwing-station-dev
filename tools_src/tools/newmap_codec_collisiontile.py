"""BO7 collisiontile for newmap_gate.py: tiles made of boxes are read and written with named fields (bo7_collision_boxes.py, byte for byte like the stock ones).

Not understood, and refused instead of guessed: compressed-mesh tiles (root 0x207), other convex shapes, and tiles with extra data before the Havok file.
Most stock tiles are such meshes, so the gate for ALL stock tiles still fails. That is right; only a box tile may be called working (offline, not loaded by BO7 yet).
"""
import bo7_collision_boxes as B

STATUS = "boxes_only"


def decode(data: bytes) -> dict:
    try:
        return B.decode(data)
    except B.NotBoxes as e:
        raise NotImplementedError("collisiontile: only tiles made of boxes are understood: %s" % e)


def encode(data: dict) -> bytes:
    if not data.get("bodies") or not data.get("tree"):
        raise NotImplementedError("collisiontile: only tiles made of boxes can be written")
    return B.encode(data)
