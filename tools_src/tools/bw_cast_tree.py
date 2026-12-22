"""Read the typed node tree shared by Blackwing's CAST and rig tools."""
import struct
from pathlib import Path
import numpy as np

NODE = struct.Struct("<IIQII")
PROPERTY = struct.Struct("<2sHI")
TYPES = {letter.encode()+b"\0": (np.dtype("<"+kind), 1) for letter,kind in
         zip("bhilfd", ("u1","u2","u4","u8","f4","f8"))}
TYPES.update({f"{n}v".encode(): (np.dtype("<f4"), n) for n in (2,3,4)})


def read_cast_tree(path, error=ValueError):
    """Decode the first root, retaining the array views needed for lossless export."""
    data = Path(path).read_bytes()
    if len(data) < 16 or not data.startswith(b"cast"):
        raise error("not a cast file")

    def read_node(start, limit):
        if start + NODE.size > limit:
            raise error("truncated CAST node")
        kind, length, key, properties, _ = NODE.unpack_from(data, start)
        stop = start + length
        pos = start + NODE.size
        if not pos <= stop <= limit:
            raise error("invalid CAST node length")
        record = dict(id=kind, hash=key, props={}, kids=[])
        for _ in range(properties):
            if pos + PROPERTY.size > stop:
                raise error("truncated CAST property")
            code, width, count = PROPERTY.unpack_from(data, pos)
            pos += PROPERTY.size
            if pos + width > stop:
                raise error("truncated CAST property name")
            label = data[pos:pos+width].decode()
            pos += width
            if code.startswith(b"s"):
                end = data.find(b"\0",pos,stop)
                if end < 0:
                    raise error("unterminated CAST string")
                value = data[pos:end].decode()
                pos = end+1
            else:
                if code not in TYPES:
                    raise error("unsupported CAST property type")
                dtype, components = TYPES[code]
                size = count * components * dtype.itemsize
                if pos + size > stop:
                    raise error("truncated CAST array")
                value = np.frombuffer(data,dtype,count*components,pos)
                if components > 1:
                    value = value.reshape(count,components)
                pos += size
            record["props"][label] = value
        while pos < stop:
            child, pos = read_node(pos,stop)
            record["kids"].append(child)
        return record, stop

    return read_node(16,len(data))[0]
