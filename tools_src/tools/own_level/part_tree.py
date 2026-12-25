"""part_tree.py: a part of a BO7 file with all its pointers as a tree, and the same part written again for a file that knows other texts. Read only library.
A pointer either brings its block along (flag in the top bits, the bytes follow) or only names a block that came earlier in the same file."""
import struct
import bo7_block_keys as BK
I, M60, FLAGS = BK.I, BK.M60, BK.FLAGS


class Node:
    __slots__ = ('key', 'value', 'start', 'end', 'kids')

    def __init__(s, key, value, start): s.key, s.value, s.start, s.end, s.kids = key, value, start, None, []


def walk(raw):
    """-> zone, {index of the part: Node}, {key: Node that defines it first}"""
    tops, first, st = {}, {}, []
    def here(self):
        i = len(self._n)
        return st[-1] if st else tops.setdefault(i, Node(0, 0, 0))
    def ptr(self, v):
        if v & FLAGS:
            n = Node(v & M60, v, self.c)
            if v >> 63: self.defs.append(n.key)
            here(self).kids.append(n); st.append(n)
            if n.key: first.setdefault(n.key, n)
            return True
        if v: self.refs.append(v & M60); here(self).kids.append((v, self.c))
        return False
    def pend(self): st.pop().end = self.c
    o = I.Walker.ptr, I.Walker.pend, I.Zone._load
    def load(self, t, off): self.W._n = self.assets; return o[2](self, t, off)
    I.Walker.ptr, I.Walker.pend, I.Zone._load = ptr, pend, load
    try: z = I.Zone(raw)
    finally: I.Walker.ptr, I.Walker.pend, I.Zone._load = o
    if st: raise ValueError('open blocks')
    for i, a in enumerate(z.assets):
        if i in tops: tops[i].start, tops[i].end = a['offset'], a['offset'] + a['size']
    return z, tops, first


def render(raw, node, first, have):
    """the bytes of the block with every inner pointer right for a file in which the keys `have` came before; `have` grows"""
    base = node.start; d = bytearray(raw[base:node.end]); used = set(); out = []; last = 0; inside = []
    def spot(v, before):
        at = -1
        while True:
            at = d.find(struct.pack('<Q', v), at + 1)
            if at < 0 or at + 8 > before: raise ValueError('pointer %016x not found' % v)
            if at not in used and not any(s <= at < e for s, e in inside): used.add(at); return at
    todo = []
    for k in node.kids:
        if isinstance(k, Node):
            at = spot(k.value, k.start - base)
            inside.append((k.start - base, k.end - base))
            if k.key and k.key in have: struct.pack_into('<Q', d, at, k.key); new = b''
            else:
                if k.key: have.add(k.key)
                new = render(raw, k, first, have)
            todo.append((k.start - base, k.end - base, new))
        else:
            v, c = k; key = v & M60; at = spot(v, c - base)
            if key in have: continue
            f = first[key]; have.add(key); struct.pack_into('<Q', d, at, f.value); todo.append((c - base, c - base, render(raw, f, first, have)))
    for s, e, new in todo:
        if s < last: raise ValueError('places go back')
        out += [bytes(d[last:s]), new]; last = e
    return b''.join(out) + bytes(d[last:])


def plain(raw, node, first):
    """the content without file numbers: own bytes with every pointer blanked, then what each pointer leads to; the same for the same content in any file"""
    base = node.start; d = bytearray(raw[base:node.end]); cut = [(k.start - base, k.end - base) for k in node.kids if isinstance(k, Node)]; own = b''; last = 0
    for s, e in cut: own += bytes(d[last:s]); last = e
    own += bytes(d[last:]); kids = []
    for k in node.kids:
        n = k if isinstance(k, Node) else first[k[0] & M60]
        v = struct.pack('<Q', k.value if isinstance(k, Node) else k[0]); own = own.replace(v, struct.pack('<Q', n.key), 1) if v != struct.pack('<Q', n.key) else own
        kids.append((n.key, plain(raw, n, first)))
    return own, tuple(kids)
