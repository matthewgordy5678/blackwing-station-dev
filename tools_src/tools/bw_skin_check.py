"""Can BO7 bend and draw the models of a pack? Reads a finished mod.ff (never writes) and looks at every model with more than one bone:
    skin mark (xmodel +0x1C 0x40000), one scale above 0 for all its surfaces (+0x3C), and for every surface the bones its weights use (+0xA0).
BO7's own weighted models always have all three. Until 2026-12-23 ours had none of them: the game took the model and showed nothing.

    py -3.12 bw_skin_check.py <mod.ff or mod folder> ...        ends with 1 when a pack is not right
    py -3.12 bw_skin_check.py --game                            every pack in the game folder"""
import os
import re
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
for p in (HERE, os.path.join(HERE, 're')):
    if p not in sys.path:
        sys.path.insert(0, p)
import custom_ff_core as C  # noqa: E402

NAME = re.compile(rb'([a-zA-Z0-9_/\-]{3,100})\0')


MARK = bytes(7) + bytes([0x70])                                                           # behind the 8 bytes of its id, at the start of every asset of ours


def check(ff):
    """-> {'models': with a skeleton, 'plain': one bone, 'bad': {name: [what is wrong]}}. A zone of the linker has no list of its assets, so they are
    looked up: a model by its place of the name, its mesh by the id the model holds"""
    import bo7_ff_writer as W
    with open(ff, 'rb') as f:
        b = f.read()
    raw = bytes(W.raw_of(b, W.parse(b), os.path.join(C.cod25(), 'oo2core_8_win64.dll')))
    heads, at = {}, raw.find(MARK)
    while at >= 0:
        if at >= 8 and raw[at - 8:at] != bytes(8):
            heads.setdefault(raw[at - 8:at], []).append(at - 8)
        at = raw.find(MARK, at + 1)
    places = sorted(p for v in heads.values() for p in v)
    out = {'models': 0, 'plain': 0, 'bad': {}}
    for at in places:
        m = NAME.match(raw, at + 0xD8)
        if not m or raw[at + 0x24:at + 0x28] != struct.pack('<f', 1) or raw[at + 0xD0:at + 0xD8] != bytes(8):
            continue
        end = m.end()                                                              # behind the name's zero
        name, n = m.group(1).decode(), struct.unpack_from('<H', raw, at + 0x10)[0]
        if raw[end + 32] < 2:
            out['plain'] += 1
            continue
        out['models'] += 1
        bad = set() if struct.unpack_from('<I', raw, at + 0x1C)[0] & C.SKINNED else {'no skin mark'}
        mesh = None
        for k in range(end, min(len(raw), at + (1 << 18))):
            if mesh is not None:
                break                                                              # the first one is its own, the next model comes behind it
            if raw[k + 7:k + 8] >= bytes([0x80]):
                key = raw[k:k + 7] + bytes([raw[k + 7] & 0x7F])
                for q in heads.get(key, ()):
                    if struct.unpack_from('<H', raw, q + 0x20)[0] == n and raw[q + 0x24:q + 0x44].strip(bytes(1)):
                        try:                                                       # 8 bytes can look like an id by chance: only a mesh can be read as one
                            d = raw[q:q + (1 << 26)]
                            s = C.surface_bones(d)
                            if all(u and max(u) < raw[end + 32] for _q, u in s):
                                mesh = d, s
                        except (RuntimeError, struct.error):
                            pass
        if mesh is None:
            bad.add('mesh not found')
        else:
            d, scale = mesh[0], set()
            for q, used in mesh[1]:
                scale.add(struct.unpack_from('<f', d, q + 0x3C)[0])
                if d[q + 0xA0:q + 0xC0] != C.bone_mask(used):
                    bad.add('wrong list of bones')
            if min(scale) <= 0:
                bad.add('no skin radius')
            elif len(scale) > 1:
                bad.add('more than one skin radius')
        if bad:
            out['bad'][name] = sorted(bad)
    return out


def main(argv):
    files = [os.path.join(f, 'mod.ff') if os.path.isdir(f) else f for f in argv if f != '--game']
    if '--game' in argv:
        mods = C.kronos_mods()
        files += [os.path.join(mods, d, 'mod.ff') for d in sorted(os.listdir(mods)) if os.path.isfile(os.path.join(mods, d, 'mod.ff'))]
    if not files:
        print(__doc__)
        return 2
    worst = 0
    for f in files:
        try:
            r = check(f)
        except Exception as e:  # noqa: BLE001 - the next pack is looked at all the same
            print('%-34s CANNOT READ: %s' % (os.path.basename(os.path.dirname(f)), str(e)[:200]))
            worst = 1
            continue
        why = sorted({w for v in r['bad'].values() for w in v})
        print('%-34s %3d with a skeleton, %3d without%s' % (os.path.basename(os.path.dirname(f)), r['models'], r['plain'], '' if not r['models'] else ': all right' if not r['bad'] else
                                                            ': %d CANNOT BE SEEN IN BO7 (%s), for example %s' % (len(r['bad']), ', '.join(why), ', '.join(list(r['bad'])[:3]))), flush=True)
        worst = worst or bool(r['bad'])
    return int(worst)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
