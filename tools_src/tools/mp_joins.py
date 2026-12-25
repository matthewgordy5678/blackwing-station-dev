"""mp_joins.py - one map out of separate decks (12-23).

mp_to_zm.ramps() raises an old floor until zombies can walk it. Some parts of a map have no floor between them at all: the old mode used a
ladder, a lift, a jump, a gate that a script opened. joins() looks for the shortest NEW way through free air, a staircase or a catwalk three
cells wide, and gives it back as boxes. They go into the map like any other floor, so the grid, the zones, the doors, the zombies and the
converter's own walker need to know nothing about it.

A way never goes through a surface: every cell of it has 76 of air above it over the full width. It rises 16 per cell of 32 (a player steps up
18). Where old floor lies on the way it is used as it is. Nothing of the map is moved or cut here.

Which parts are worth a way: those where PLAYERS had something to do (loot, lockers, bombs, hives, traps, checkpoints). Roofs that only
Cryptids ran over have nothing of that and stay out.

Offline only: numbers in, boxes out."""
import collections

import numpy as np

C = 32
Q = 4                 # heights are searched in steps of 4
UP = 17.0             # the most a step may rise
HEAD = 76             # free height over the new floor
OVER = 12             # a new step this much over the old surface, or the grid takes the old floor for the floor
THICK = 16
ROOF = 1500           # a part with fewer player places than one per this many cells is a roof or a hill
DEBUG = False
FAR = 260             # longest way in cells
PLAYER = ("pillage", "locker_", "stronghold", "_hive", "hive_", "start_point", "trap_node", "trap_trigger", "intel_spot", "crafting", "fence_generator", "final_battle_player")
NOT_PLAYER = ("vo_", "_vo", "boss_", "delete_on_load", "pillage_area", "jumpspot")
N4 = ((1, 0), (-1, 0), (0, 1), (0, -1))


def player_spots(ents, num3):
    """where players of the old mode had something to do"""
    out = []
    for e in ents:
        t = e.get("targetname", "").lower()
        if (any(k in t for k in PLAYER) or e.get("classname") == "info_player_start" or t == "item" or e.get("classname") == "item") and not any(k in t for k in NOT_PLAYER):
            p = num3(e.get("origin"))
            if p:
                out.append(p)
    return out


class Space:
    """the map as two yes/no blocks: may the middle of a new step be here, may its side be here"""

    def __init__(self, g, wide=3, pad=24, used=()):
        """used: places of the old mode. Far scenery (a box 26000 under the map) must not make the block huge"""
        self.g, self.wide = g, wide
        ok = sorted(g.strict)
        at = np.array([g.at[n] for n in ok])
        if len(used):
            u = np.array(used, float) / (C, C, 1)
            w = ((at >= u.min(0) - (24, 24, 160)) & (at <= u.max(0) + (24, 24, 160))).all(1)
            ok, at = [n for n, q in zip(ok, w) if q], at[w]
        self.ids = np.array(ok)
        lo, hi = at.min(0), at.max(0)
        self.i0, self.j0, self.z0 = int(lo[0]) - pad, int(lo[1]) - pad, (int(lo[2]) // Q - 40) * Q
        self.shape = (int(hi[0]) + pad + 1 - self.i0, int(hi[1]) + pad + 1 - self.j0, int(hi[2] - self.z0) // Q + 80)
        s = np.zeros(self.shape, bool)
        for (i, j), o in g.occ.items():
            a, b = i - self.i0, j - self.j0
            if 0 <= a < s.shape[0] and 0 <= b < s.shape[1]:
                k = np.ceil((np.asarray(o, float) - self.z0) / Q).astype(np.int64)
                s[a, b, k[(k >= 0) & (k < s.shape[2])]] = True
        self.solid = s
        self.build()

    def build(self, at=None):
        """free[] for the whole block, or only round the columns that changed: at = (i0, i1, j0, j1)"""
        X, Y, n = self.shape
        if at is None:
            self.free = np.zeros(self.shape, bool)
            for a in range(0, X, 32):                                    # in slices, a big map does not fit twice
                self.build((a, min(X, a + 32), 0, Y))
            return
        p = self.wide
        i0, i1, j0, j1 = at
        a0, a1, b0, b1 = max(0, i0 - p), min(X, i1 + p), max(0, j0 - p), min(Y, j1 + p)
        s = self.solid[a0:a1, b0:b1]
        c = np.concatenate([np.zeros((*s.shape[:2], 1), np.int16), np.cumsum(s, 2, dtype=np.int16)], 2)
        k = np.arange(n)

        def none_in(a, b):                     # no sample with height in (h + a, h + b]
            return c[:, :, np.clip(k + b // Q + 1, 0, n)] == c[:, :, np.clip(k + a // Q + 1, 0, n)]
        free, side = none_in(-OVER, HEAD), none_in(18 // Q * Q, HEAD)
        r = range(-(self.wide // 2), self.wide - self.wide // 2)
        for x in r:
            for y in r:
                if x or y:
                    q = np.zeros_like(side)
                    q[max(0, -x):side.shape[0] - max(0, x), max(0, -y):side.shape[1] - max(0, y)] = side[max(0, x):side.shape[0] - max(0, -x), max(0, y):side.shape[1] - max(0, -y)]
                    free &= q
        free[:, :, :12], free[:, :, -24:] = False, False
        self.free[i0:i1, j0:j1] = free[i0 - a0:i1 - a0, j0 - b0:j1 - b0]
        self.free[:3], self.free[-3:], self.free[:, :3], self.free[:, -3:] = False, False, False, False

    def prepare(self):
        """what every search needs and nothing changes: the steps of the old floor, and which old place a new step leads to"""
        g, (X, Y, Z) = self.g, self.shape
        self.at = at = np.array(g.at, float)
        N = len(at)
        self.ci, self.cj = at[:, 0].astype(int) - self.i0, at[:, 1].astype(int) - self.j0
        ok = np.zeros(N, bool)
        ok[self.ids] = True
        self.kz = np.rint((at[:, 2] - self.z0) / Q).astype(int)
        self.near = np.full(X * Y * Z, -1, np.int32)
        ids = self.ids
        for r in (4, -4, 3, -3, 2, -2, 1, -1, 0):
            k = self.kz[ids] + r
            w = (abs(self.z0 + k * Q - at[ids, 2]) <= UP) & (k >= 0) & (k < Z)
            self.near[(self.ci[ids][w] * Y + self.cj[ids][w]) * Z + k[w]] = ids[w]
        self.first, flat = np.zeros(N + 1, np.int64), []
        for a in range(N):
            if ok[a]:
                flat += [b for b in g.foot[a] if ok[b]]
            self.first[a + 1] = len(flat)
        self.flat = np.array(flat, np.int64)
        self.no = np.zeros(N, bool)                              # old places no new step may touch: a rail or an edge lies there

    def shut(self, n):
        self.no[n] = True
        c = (self.ci[n] * self.shape[1] + self.cj[n]) * self.shape[2]
        q = self.near[c:c + self.shape[2]]
        q[q == n] = -1

    def top(self, k):
        return self.z0 + k * Q


def find(sp, main, goals, far=FAR):
    """layer by layer from main over old floor and free air to the first place of a goal part. -> list of ('n', node) / ('v', i, j, k), or None"""
    X, Y, Z = sp.shape
    at, ci, cj, near, start, flat = sp.at, sp.ci, sp.cj, sp.near, sp.first, sp.flat
    N = len(at)
    goal = np.zeros(N, bool)
    goal[list(goals)] = True
    free = sp.free.reshape(-1)
    fromv, fromn = np.full(X * Y * Z, -2, np.int32), np.full(N, -2, np.int32)      # -2 = not seen; >= 0 a cell of the block; -10 - n = a place of the old floor
    nodes, vox = np.array(sorted(main)), np.zeros(0, np.int64)
    fromn[nodes] = -1

    def back(x, node):
        way = []
        while True:
            if node:
                way.append(("n", int(x)))
                x = fromn[x]
                if x == -1:
                    return way[::-1]
            else:
                x = int(x)
                way.append(("v", x // (Y * Z), x // Z % Y, x % Z))
                x = fromv[x]
            node = x <= -10
            if node:
                x = -10 - x
    YZ, room = Y * Z, (HEAD + THICK) // Q

    def clear_of_itself(v, src):
        """would the new step v lie over or under one of the steps that lead to src? Only the last 18: a winding stair is higher than that by then"""
        a, b, k = v // YZ, v // Z % Y, v % Z
        good, up = np.ones(len(v), bool), src.astype(np.int64)
        for n in range(2, 20):                    # src itself is step 1
            up = np.where(up >= 0, fromv[np.maximum(up, 0)], -2).astype(np.int64)
            foot = up <= -10                      # the old floor the way starts from: a step on top of it would shut the way in
            if foot.any():
                m = np.where(foot, -10 - up, 0)
                dk = k - sp.kz[m]
                good &= ~(foot & (abs(ci[m] - a) < 2) & (abs(cj[m] - b) < 2) & (dk > 4) & (dk < room))
            on = up >= 0
            if not on.any():
                break
            q = np.maximum(up, 0)
            near_ = 1 if n == 2 else 2 if n < 5 else sp.wide
            dk = abs(q % Z - k)
            good &= ~(on & (abs(q // YZ - a) < near_) & (abs(q // Z % Y - b) < near_) & (dk > (18 // Q if n > 2 else 0)) & (dk < room))
        return good
    for _d in range(far):
        nn, nv = [], []
        if len(nodes):
            cnt = start[nodes + 1] - start[nodes]
            src = np.repeat(nodes, cnt)
            if len(src):
                off = np.arange(cnt.sum()) - np.repeat(np.cumsum(cnt) - cnt, cnt)
                dst = flat[start[src] + off]
                w = fromn[dst] == -2
                fromn[dst[w]] = -10 - src[w]
                nn.append(dst[w])
            nodes = nodes[~sp.no[nodes]]
            k0 = sp.kz[nodes]
            for dx, dy in N4:
                base = ((ci[nodes] + dx) * Y + cj[nodes] + dy) * Z
                for r in range(-5, 6):
                    k = k0 + r
                    v = base + k
                    w = (abs(sp.z0 + k * Q - at[nodes, 2]) <= UP) & free[v]
                    w[w] = fromv[v[w]] == -2
                    fromv[v[w]] = -10 - nodes[w]
                    nv.append(v[w])
        if len(vox):
            for dx, dy in N4:
                b = vox + (dx * Y + dy) * Z
                q = near[b]
                w = q >= 0
                w[w] = fromn[q[w]] == -2
                fromn[q[w]] = vox[w]
                nn.append(q[w].astype(np.int64))
                for r in (0, 4, -4, 3, -3, 2, -2, 1, -1):
                    v = b + r
                    w = free[v]
                    w = w & (fromv[v] == -2)
                    w[w] = clear_of_itself(v[w], vox[w])
                    fromv[v[w]] = vox[w]
                    nv.append(v[w])
        nodes = np.unique(np.concatenate(nn)) if nn else np.zeros(0, np.int64)
        vox = np.unique(np.concatenate(nv)) if nv else np.zeros(0, np.int64)
        hit = nodes[goal[nodes]]
        if len(hit):
            return back(hit[0], True)
        if not len(nodes) and not len(vox):
            return None
    return None


def steps(sp, way):
    """[(i, j, height, new)] in grid cells"""
    out = []
    for q in way:
        out.append((*sp.g.at[q[1]], False) if q[0] == "n" else (q[1] + sp.i0, q[2] + sp.j0, float(sp.top(q[3])), True))
    return out


def crossing(st, wide):
    """does the way pass under or over itself without room? -> the index of the later place"""
    for x in range(len(st)):
        if not st[x][3]:
            continue
        for y in range(x + wide + 1, len(st)):
            if st[y][3] and abs(st[y][0] - st[x][0]) < wide and abs(st[y][1] - st[x][1]) < wide and 18 < abs(st[y][2] - st[x][2]) < HEAD + THICK:
                return y
    return None


def tops(st, wide):
    """{(i, j): height} of the new floor, over its full width"""
    out, half = {}, range(-(wide // 2), wide - wide // 2)
    for i, j, h, new in st:                       # the middle first: it always keeps its own height
        if new:
            out.setdefault((i, j), []).append(h)
    mid = {k: list(v) for k, v in out.items()}
    for x, (i, j, h, new) in enumerate(st):
        if not new:
            continue
        ds = {(st[y][0] - i, st[y][1] - j) for y in (x - 1, x + 1) if 0 <= y < len(st)}
        ds = {(abs(a), abs(b)) for a, b in ds}
        for a, b in ds:
            for s in half:
                c = (i + b * s, j + a * s)
                if not any(abs(h - q) < HEAD + THICK for q in mid.get(c, ())):
                    q = out.setdefault(c, [])
                    if not any(abs(h - v) < HEAD + THICK for v in q):
                        q.append(h)
        if len(ds) > 1:                           # a corner: the whole square is a landing
            for s in half:
                for t in half:
                    c = (i + s, j + t)
                    if not any(abs(h - q) < HEAD + THICK for q in out.get(c, ())):
                        out.setdefault(c, []).append(h)
    return out


def widen(sp, st, t):
    """a third row of steps where there is only air: the search asks for 64, the width of a door"""
    for x in range(1, len(st) - 1):
        i, j, h, new = st[x]
        a, b = st[x + 1][0] - st[x - 1][0], st[x + 1][1] - st[x - 1][1]
        if not new or a and b:
            continue
        for c in ((i + (b != 0), j + (a != 0)),):
            q = sp.solid[c[0] - sp.i0, c[1] - sp.j0]
            k = int((h - sp.z0) // Q)
            if not q[max(0, k - 24):k + HEAD // Q + 1].any() and not any(abs(h - v) < HEAD + THICK for v in t.get(c, ())):
                t.setdefault(c, []).append(h)


def boxed(g, t):
    """the boxes of new floor {(i, j): [heights]}. An old floor closely under a step would be a crawl space: the box reaches down to it"""
    from mp_to_zm import cell_box                 # here, because mp_to_zm needs this file
    out = []
    for (i, j), hs in sorted(t.items()):
        for h in hs:
            under = [z for z in g.occ.get((i, j), ()) if h - 100 < z < h - THICK]
            out.append(cell_box(i, j, i, j, float(max(under) if under else h - THICK), float(h)))
            if any(h - 26 < z < h - 6 for z in g.occ.get((i, j), ())):      # old floor inside the step: the converter's walker would stand on it. A face 8 under the top hides it
                out.append(cell_box(i, j, i, j, float(h - THICK), float(h - 8)))
    return out


def joins(g, spots, players, log=print, wide=2, far=FAR, need=2, leads=None):
    """-> (boxes [(lo, hi)], report). g is the grid after the ramps. leads(steps, boxes) looks at a found way on the fine floor and names the
    first step of it no zombie makes; that place is not used again and another way is looked for"""
    ok = g.strict
    marks = collections.Counter(n for n in (g.near(s[0], up=64, ok=ok) for s in spots) if n is not None)
    ply = collections.Counter(n for n in (g.near(p, reach=2, up=100, ok=ok) for p in players) if n is not None)
    parts = g.level_parts(ok)
    old, use = [sum(marks[n] for n in q) for q in parts], [sum(ply[n] for n in q) for q in parts]
    here = max(range(len(parts)), key=lambda i: (old[i], len(parts[i])))
    goal = {i for i in range(len(parts)) if i != here and use[i] >= need and use[i] + old[i] >= 4 and use[i] * ROOF >= len(parts[i]) and len(parts[i]) >= 40}      # no crate tops, no roofs
    log("%d parts where players had something to do are not joined yet (%d of %d player places are in the main part)" % (len(goal), use[here], sum(use)))
    main, sp, made, rep, dead = set(parts[here]), Space(g, wide, used=[s[0] for s in spots] + list(players)), {}, [], set()
    of = {n: i for i, q in enumerate(parts) for n in q}
    log("search block %s" % (sp.shape,))
    here_in = set(sp.ids.tolist())
    sp.prepare()
    main &= here_in
    fails = 0
    while goal - dead:
        left = goal - dead
        kept, st = [], None
        for _try in range(24):
            way = find(sp, main, [n for i in left for n in parts[i] if n in here_in], far)
            if way is None:
                st = None
                break
            st = steps(sp, way)
            x = crossing(st, wide)
            if x is None:
                break
            log("    way of %d crosses itself at %d (%s), try %d" % (len(st), x, st[x][:3], _try)) if DEBUG else None
            for q in st[:x - wide]:               # the first half stays: nothing may come close over or under it, so the next try winds wider
                if q[3]:
                    i, j, k = q[0] - sp.i0, q[1] - sp.j0, int((q[2] - sp.z0) // Q)
                    r = wide - 1
                    for lo, hi in ((k - (HEAD + THICK) // Q + 1, k - 18 // Q), (k + 18 // Q + 1, k + (HEAD + THICK) // Q)):
                        w = (slice(max(0, i - r), i + r + 1), slice(max(0, j - r), j + r + 1), slice(max(0, lo), max(0, hi)))
                        kept.append((w, sp.free[w].copy()))
                        sp.free[w] = False
            st = None
        for w, q in reversed(kept):
            sp.free[w] = q
        if st is None:
            break
        end = of[way[-1][1]]
        t = tops(st, wide)
        if wide == 2:
            widen(sp, st, t)
        x = leads(st, boxed(g, t) + boxed(g, made)) if leads and fails < 400 else None
        if x is not None:
            fails += 1
            for y in (x, x - 1):
                if way[y][0] == "n":
                    sp.shut(way[y][1])
                else:
                    sp.free[way[y][1], way[y][2], way[y][3]] = False
                if st[x][3] != st[x - 1][3]:                     # between old and new floor: only the old place is at fault
                    y = x if way[x][0] == "n" else x - 1
                    sp.shut(way[y][1])
                    break
            continue
        new = sum(q[3] for q in st)
        rep.append({"old": old[end], "players": use[end], "cells": len(parts[end]), "steps": new, "from": [round(q) for q in g.xyz(way[0][1])],
                    "to": [round(q) for q in g.xyz(way[-1][1])], "way": [(q[0], q[1], round(q[2]), int(q[3])) for q in st]})
        log("  a way of %d new steps to a part with %d old places, %d of players: %s -> %s" % (new, old[end], use[end], rep[-1]["from"], rep[-1]["to"]))
        for c, hs in t.items():
            for h in hs:
                made.setdefault(c, []).append(h)
                a, b = c[0] - sp.i0, c[1] - sp.j0
                k = int(np.ceil((h - sp.z0) / Q))
                sp.solid[a, b, max(0, k - 4):k + 1] = True
        cs = [(c[0] - sp.i0, c[1] - sp.j0) for c in t]
        if cs:
            sp.build((max(0, min(a for a, _b in cs) - 2), max(a for a, _b in cs) + 3, max(0, min(b for _a, b in cs) - 2), max(b for _a, b in cs) + 3))
        main |= parts[end] & here_in | {q[1] for q in way if q[0] == "n"}
        for q in way:                             # floor of other parts it goes over belongs to the map now
            if q[0] == "n":
                main |= parts[of[q[1]]] & here_in
                goal.discard(of[q[1]])
        goal.discard(end)
    out = boxed(g, made)
    left = [(old[i], use[i], len(parts[i])) for i in goal]
    if fails:
        log("%d ways looked good on the big cells and a zombie would not have made them" % fails)
    log("%d ways, %d boxes; still apart: %s" % (len(rep), len(out), sorted(left, reverse=True)[:10]))
    return out, rep
