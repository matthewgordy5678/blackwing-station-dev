"""bw_gsc_pts -- read, compare and surgically rewrite the waypoint tables in zm_blackwing_own_maps.gsc.

WHY THIS EXISTS
The waypoints a player and a zombie actually walk on come from the compiled script, not from the
collision `.ff`. `bo3_own_map_script.data()` emits them as `bw_mN_ptsK()` tables of
`bw_a_pt("x,y,z,link,link,...")` strings: coordinates are `round(point - center)` in BO3 units, and the
trailing numbers are 1-based indices into the whole table (the first point of the first line is 1).

Two consequences, both measured on 2026-12-15:

  * A waypoint repair measured against `solid.json` is not a repair of the map unless the GSC came from
    that same plan. The installed GSC holds **611** Giant points and **175** Nacht points; the staged
    plans hold **601** and **177**, with coordinates that disagree by up to 8 units on 588 of the Giant's
    points. "Repaired" and "shipped" were never the same plan.
  * Editing the plan therefore cannot fix the shipped map. The shipped plan has to be recovered *from
    the GSC*, repaired, and written back -- and every other byte of the GSC must stay identical, because
    a full regeneration also rewrites collision rows, floor guards and zone lists.

So this tool recovers the plan the GSC actually ships, and writes back coordinate triples only. It
refuses to write unless it can prove, by re-parsing its own output, that exactly the intended triples
changed and nothing else did.

USAGE
    py -3.12 tools\\bw_gsc_pts.py plan   --gsc <gsc> --recipe <recipe.json> --out shipped.json
    py -3.12 tools\\bw_gsc_pts.py verify --gsc <gsc> --recipe <recipe.json> --solid <solid.json>
    py -3.12 tools\\bw_gsc_pts.py apply  --gsc <gsc> --recipe <recipe.json> --repair <repaired.json> --out <new.gsc>

`--recipe` is the map's `out/_own/<map>/recipe.json`: it supplies the index (by matching the recipe's
title against `level.bw_m_title`) and the numeric center (`bo3_own_map.center`), because the GSC may
emit `level.bw_m_c` symbolically as `level.bw_kia_z - 140`.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

PT = re.compile(r'bw_a_pt\("([^"]*)"\);')


# --------------------------------------------------------------------------------------------------
# reading
# --------------------------------------------------------------------------------------------------
def read(path):
    with open(path, 'r', encoding='utf-8', newline='') as f:
        return f.read()


def write(path, text):
    with open(path, 'w', encoding='utf-8', newline='') as f:
        f.write(text)


def set_body(src, i):
    m = re.search(r'^bw_m%d_set\(\)\s*\n\{(.*?)\n\}' % i, src, re.M | re.S)
    return m.group(1) if m else None


def center_of(src, i):
    """The numeric center in the GSC's own `level.bw_m_c`, or None if it is emitted kia_z-relative."""
    body = set_body(src, i) or ''
    m = re.search(r'level\.bw_m_c\s*=\s*\(([^)]*)\)', body)
    if not m:
        return None
    out = []
    for p in (q.strip() for q in m.group(1).split(',')):
        if not re.fullmatch(r'-?\d+(?:\.\d+)?', p):
            return None
        out.append(float(p))
    return out


def blocks(src, i):
    """[(k, body_start, body_end)] for each `bw_m<i>_ptsK()` in file order."""
    out = []
    for m in re.finditer(r'^bw_m%d_pts(\d+)\(\)\s*\n\{' % i, src, re.M):
        j = src.find('\n}', m.end())
        if j < 0:
            raise SystemExit('unterminated bw_m%d_pts%d() at offset %d' % (i, int(m.group(1)), m.start()))
        out.append((int(m.group(1)), m.end(), j))
    return out


def tables(src, i):
    """Every waypoint in emission order, with the exact character span of its coordinate triple."""
    out = []
    for no, b0, b1 in blocks(src, i):
        body = src[b0:b1]
        for tok in PT.finditer(body):
            content0 = b0 + tok.start(1)
            tok_text = tok.group(1)
            pieces = tok_text.split('|')
            pos = 0
            for piece in pieces:
                f = piece.split(',')
                if len(f) < 3:
                    raise SystemExit('malformed waypoint piece %r in bw_m%d_pts%d' % (piece, i, no))
                c0 = content0 + pos
                c1 = c0 + len(f[0]) + 1 + len(f[1]) + 1 + len(f[2])
                out.append({'k': len(out), 'block': no, 'off': [int(f[0]), int(f[1]), int(f[2])],
                            'links': [int(x) for x in f[3:] if x.strip() != ''],
                            'span': (c0, c1)})
                pos += len(piece) + 1
    return out


def world(P, c):
    return [[p['off'][0] + c[0], p['off'][1] + c[1], p['off'][2] + c[2]] for p in P]


def resolve_index(src, recipe):
    """The bw_mN index of this recipe, matched on the map title the GSC itself prints."""
    title = (recipe.get('title') or '').strip().upper()
    hits = []
    for m in re.finditer(r'^bw_m(\d+)_set\(\)\s*\n\{(.*?)\n\}', src, re.M | re.S):
        t = re.search(r'level\.bw_m_title\s*=\s*"([^"]*)"', m.group(2))
        if t and t.group(1).strip().upper() == title:
            hits.append(int(m.group(1)))
    if len(hits) != 1:
        raise SystemExit('map title %r matches %d bw_mN_set() blocks in the GSC (%s)'
                         % (title, len(hits), hits))
    return hits[0]


# --------------------------------------------------------------------------------------------------
# writing
# --------------------------------------------------------------------------------------------------
def apply_offsets(src, i, want):
    """Return `src` with the coordinate triples of `want` replaced. `want` maps k -> (x,y,z) offsets.

    Only the digits inside those triples change. Links, token order, line breaks, comments and every
    other function in the file are copied through untouched, which is why this is safe on a file that
    also carries collision rows and floor guards.
    """
    P = tables(src, i)
    edits = []
    for k, xyz in sorted(want.items()):
        if k < 0 or k >= len(P):
            raise SystemExit('waypoint %d does not exist: the table has %d' % (k, len(P)))
        a, b = P[k]['span']
        edits.append((a, b, '%d,%d,%d' % (int(round(xyz[0])), int(round(xyz[1])), int(round(xyz[2])))))
    out = src
    for a, b, text in sorted(edits, reverse=True):
        out = out[:a] + text + out[b:]
    return out


def diff_plan(P, worldpts, newpts):
    """{k: new_offsets} for every waypoint whose coordinates differ, and the list of link changes."""
    c = [[worldpts[k][j] - P[k]['off'][j] for j in range(3)] for k in range(len(P))]
    if any(abs(c[k][j] - c[0][j]) > 1e-9 for k in range(len(c)) for j in range(3)):
        raise SystemExit('internal: recovered points do not share one center')
    c0 = c[0]
    moves, links = {}, []
    for k, (old, new) in enumerate(zip(worldpts, newpts)):
        if [round(v) for v in old] != [round(v) for v in new]:
            moves[k] = [new[j] - c0[j] for j in range(3)]
        if list(P[k]['links']) != list(new[3] if len(new) > 3 else P[k]['links']):
            links.append(k)
    return moves, links


def compiled(a):
    """Does the compiled artifact carry this source's waypoint tables, and not the previous ones?

    The string pool stores each `bw_a_pt("...")` token verbatim -- verified 2026-12-15: all 403 tokens of
    the installed source are byte-identical inside the installed `.gscc`. That makes the compiled artifact
    checkable without decompiling anything, and it is the only claim made here.
    """
    if not (a.gscc and a.source):
        raise SystemExit('--gscc and --source are required')
    nb = open(a.gscc, 'rb').read()
    new_toks = PT.findall(read(a.source))
    miss = [t for t in new_toks if t.encode() not in nb]
    print('  source tokens %d, present verbatim in %s: %d'
          % (len(new_toks), os.path.basename(a.gscc), len(new_toks) - len(miss)))
    ok = not miss
    if a.old_gscc and a.old_source:
        ob = open(a.old_gscc, 'rb').read()
        old_toks = set(PT.findall(read(a.old_source)))
        changed = [t for t in new_toks if t not in old_toks]
        leaked = [t for t in changed if t.encode() in ob]
        print('  changed tokens %d; of those still in the OLD .gscc: %d' % (len(changed), len(leaked)))
        if leaked:
            print('  a changed token is byte-identical in the old artifact -- those coordinates did not move: %s'
                  % leaked[:2])
            ok = False
    if miss:
        print('  MISSING from the compiled artifact:')
        for t in miss[:5]:
            print('    %s' % t[:110])
    print('  VERIFIED: %s' % ('the compiled artifact carries this source\'s waypoint tables' if ok
                              else 'NOT verified'))
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    for name in ('dump', 'plan', 'verify', 'apply', 'compiled'):
        s = sub.add_parser(name)
        s.add_argument('--gsc')
        s.add_argument('--recipe')
        s.add_argument('--index', type=int, default=None)
        s.add_argument('--center', default=None, help='x,y,z override when the GSC names the center symbolically')
        s.add_argument('--solid', help='verify): the plan to compare against')
        s.add_argument('--repair', help='apply): the plan holding the corrected coordinates')
        s.add_argument('--out')
        s.add_argument('--gscc')
        s.add_argument('--source')
        s.add_argument('--old-gscc')
        s.add_argument('--old-source')
        s.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)

    if a.cmd == 'compiled':
        return compiled(a)
    if not (a.gsc and a.recipe):
        raise SystemExit('--gsc and --recipe are required')

    src = read(a.gsc)
    recipe = json.load(open(a.recipe, encoding='utf-8'))
    i = a.index if a.index is not None else resolve_index(src, recipe)

    if a.center:
        c = [float(v) for v in a.center.split(',')]
    else:
        c = center_of(src, i)
        if c is None:
            f = recipe['floor_box']
            c = [round((f[0] + f[3]) / 2.0), round((f[1] + f[4]) / 2.0), round(recipe['start_floor'])]
            print('center: the GSC emits level.bw_m_c symbolically; using bo3_own_map.center() = %s' % c)
    P = tables(src, i)
    W = world(P, c)
    print('%s -> bw_m%d | %d waypoints | center %s | %s'
          % (recipe.get('title'), i, len(P), c, os.path.basename(a.gsc)))

    if a.cmd == 'dump':
        print(json.dumps({'center': c, 'points': W, 'links': [p['links'] for p in P]}, indent=1)
              if a.json else '\n'.join('  %4d  %-22s links %s' % (k, W[k], P[k]['links']) for k in range(min(8, len(P)))))
        return 0

    if a.cmd == 'plan':
        if not a.out:
            raise SystemExit('--out is required')
        json.dump({'map': recipe.get('map'), 'title': recipe.get('title'), 'center': c,
                   'points': W, 'links': [p['links'] for p in P],
                   'source': os.path.abspath(a.gsc), 'note':
                   'recovered from the compiled-script waypoint tables, NOT from solid.json'},
                  open(a.out, 'w', encoding='utf-8'), indent=1)
        print('wrote', a.out)
        return 0

    if a.cmd == 'verify':
        if not a.solid:
            raise SystemExit('--solid is required')
        plan = json.load(open(a.solid, encoding='utf-8'))
        S = [[int(v) for v in q[:3]] for q in plan['points']]
        print('  GSC %d points, plan %d points' % (len(W), len(S)))
        n = min(len(W), len(S))
        bad = [k for k in range(n) if [round(v) for v in W[k]] != S[k]]
        link_bad = [k for k in range(n) if list(P[k]['links']) != list(plan['links'][k])]
        print('  coordinate mismatches: %d of %d' % (len(bad), n), bad[:8])
        print('  link mismatches      : %d of %d' % (len(link_bad), n), link_bad[:8])
        same = len(W) == len(S) and not bad and not link_bad
        print('  SAME PLAN: %s' % same)
        if bad:
            print('  first differences (gsc -> plan):')
            for k in bad[:6]:
                print('    %4d  %-20s -> %s' % (k, [round(v) for v in W[k]], S[k]))
        return 0 if same else 1

    if a.cmd == 'compiled':
        # The string pool stores each `bw_a_pt("...")` token verbatim, so the compiled artifact can be
        # checked against the source without decompiling anything: a token that is in the source and not
        # in the .gscc is a waypoint the compiler did not carry, and that is the only claim this makes.
        if not (a.gscc and a.source):
            raise SystemExit('--gscc and --source are required')
        nb = open(a.gscc, 'rb').read()
        new_toks = PT.findall(read(a.source))
        miss = [t for t in new_toks if t.encode() not in nb]
        print('  source tokens %d, present verbatim in %.60s: %d' % (len(new_toks), os.path.basename(a.gscc),
                                                                    len(new_toks) - len(miss)))
        out_ok = not miss
        if a.old_gscc and a.old_source:
            ob = open(a.old_gscc, 'rb').read()
            old_toks = PT.findall(read(a.old_source))
            changed = [t for t in new_toks if t not in set(old_toks)]
            leaked = [t for t in changed if t.encode() in ob]
            print('  changed tokens %d; of those still in the OLD .gscc: %d' % (len(changed), len(leaked)))
            if leaked:
                print('  a changed waypoint is still byte-identical in the old artifact -- the coordinates '
                      'did not actually move: %s' % leaked[:3])
                out_ok = False
        if miss:
            print('  MISSING from the compiled artifact:')
            for t in miss[:5]:
                print('    %s' % t[:110])
        print('  VERIFIED: %s' % ('the compiled artifact carries the waypoint tables of this source' if out_ok
                                  else 'NOT verified'))
        return 0 if out_ok else 1

    if a.cmd == 'apply':
        if not (a.repair and a.out):
            raise SystemExit('--repair and --out are required')
        rep = json.load(open(a.repair, encoding='utf-8'))
        R = [[int(v) for v in q[:3]] for q in rep['points']]
        if len(R) != len(W):
            raise SystemExit('refusing to apply: the repaired plan has %d points, the GSC ships %d. '
                             'A different point count means these are not the same plan.' % (len(R), len(W)))
        moves = {}
        for k in range(len(W)):
            if [round(v) for v in W[k]] != R[k]:
                moves[k] = [R[k][j] - c[j] for j in range(3)]
        links = [k for k in range(len(W)) if list(P[k]['links']) != list(rep['links'][k])]
        print('  moving %d waypoint(s): %s' % (len(moves), sorted(moves)))
        if links:
            print('  REFUSING: %d link list(s) differ (%s). This tool rewrites coordinates only; a link '
                  'change needs a full regeneration, which rewrites collision too.' % (len(links), links[:8]))
            return 2
        if not moves:
            print('  nothing to do: the GSC already ships these coordinates')
            return 0
        out = apply_offsets(src, i, moves)
        # prove it: re-parse the output and compare against the input, waypoint by waypoint
        Q = tables(out, i)
        W2 = world(Q, c)
        if len(Q) != len(P):
            raise SystemExit('refusing to write: the edit changed the waypoint count %d -> %d' % (len(P), len(Q)))
        after = [k for k in range(len(Q)) if [round(v) for v in W2[k]] != R[k]]
        wrong = [k for k in range(len(Q)) if (k not in moves) and Q[k]['off'] != P[k]['off']]
        linkbad = [k for k in range(len(Q)) if Q[k]['links'] != P[k]['links']]
        if after or wrong or linkbad:
            raise SystemExit('refusing to write: verify failed (not corrected %s, unintended moves %s, '
                             'links changed %s)' % (after[:8], wrong[:8], linkbad[:8]))
        # every byte outside the edited triples must be identical
        span = {}
        for k in moves:
            span[k] = P[k]['span']
        keep = []
        last = 0
        for a0, b0 in sorted(span.values()):
            keep.append(src[last:a0])
            last = b0
        keep.append(src[last:])
        keep2 = []
        last = 0
        for a0, b0 in sorted(Q[k]['span'] for k in moves):
            keep2.append(out[last:a0])
            last = b0
        keep2.append(out[last:])
        if ''.join(keep) != ''.join(keep2):
            raise SystemExit('refusing to write: bytes outside the edited triples changed')
        write(a.out, out)
        print('  wrote %s' % a.out)
        print('  verified: %d of %d waypoints read exactly the repaired plan; every other byte identical'
              % (len(Q), len(R)))
        return 0

    raise SystemExit('unknown command')


if __name__ == '__main__':
    sys.exit(main())
