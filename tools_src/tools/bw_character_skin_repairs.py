"""bw_character_skin_repairs -- the two labelled, OPT-IN skinning repairs as one pure, tested module (numpy only).

Both repairs are the same operation on different bone sets: diffuse the weight vectors of vertices that live ENTIRELY on a
set of bones over mesh edges, so a seam where neighbouring vertices sit on different bones blends instead of tearing.
    SPINE_CHAIN = rest-pose seams (head/neck/spine/pelvis): fixed 14 of 14 non-Dempsey stretch_rest cases (README)
    LEG_PANEL   = robe/coat panels rigid-skinned one leg per vertex: posed tears 3,111 -> 411 over 13 characters
LABEL: this changes the original skinning (not original fidelity). Offline evidence only; runtime effect on BO7 unknown.
Vertices NOT wholly on the bone set, and vertices with no neighbour on the set, are never changed.

    W2, moved = diffuse(W, faces, bone_ids, iters=8)        W: (n verts, n bones) dense weights
    wb, wv    = top4(W2)                                     the cast's (n,4) bones / weights
    p2        = reskin(v, W2, transforms)                    positions from the same per-bone transforms
"""
from __future__ import annotations

import numpy as np

SPINE_CHAIN = ("j_mainroot", "j_spinelower", "j_spineupper", "j_spine4", "j_neck", "j_head")
LEG_PANEL = ("j_mainroot", "j_hip_le", "j_hip_ri", "j_knee_le", "j_knee_ri")
LABEL = "skinning repair (non-original); offline evidence only"


def diffuse(W, faces, bone_ids, iters=8, threshold=0.99):
    """-> (new dense weights, number of vertices re-weighted). Input is never modified."""
    W = np.array(W, float, copy=True)
    n = len(W)
    f = np.asarray(faces, int).reshape(-1, 3)
    if not len(bone_ids) or not n:
        return W, 0
    on = W[:, list(bone_ids)].sum(1) > threshold
    e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    e = e[on[e[:, 0]] & on[e[:, 1]]]
    e = np.concatenate([e, e[:, ::-1]])
    deg = np.bincount(e[:, 0], minlength=n).astype(float)
    move = on & (deg > 0)
    for _ in range(int(iters)):
        acc = np.zeros_like(W)
        np.add.at(acc, e[:, 0], W[e[:, 1]])
        W[move] = 0.5 * W[move] + 0.5 * (acc / np.maximum(deg, 1)[:, None])[move]
    return W, int(move.sum())


def top4(W):
    """dense (n, nb) -> (bones (n,4) int, weights (n,4) float, rows sum to 1)"""
    o = np.argsort(-W, axis=1)[:, :4]
    w = np.take_along_axis(W, o, 1)
    w[w < 0.01] = 0
    s = w.sum(1, keepdims=True)
    w = np.where(s > 0, w / np.maximum(s, 1e-12), 0.0)
    w[:, 0] = np.where(s[:, 0] > 0, w[:, 0], 1.0)
    return np.where(w > 0, o, o[:, :1]), w


def reskin(v, W, tf):
    """positions from dense weights and tf[bone] = (R 3x3, T 3)"""
    out = np.zeros_like(np.asarray(v, float))
    for b in np.nonzero(W.sum(0) > 0)[0]:
        R, t = tf[b]
        out += W[:, [b]] * (np.asarray(v, float) @ R.T + t)
    return out
