"""bw_gltf_transform -- ONE glTF 2.0 node-transform implementation (ZERO NATIVE RED batch7).

Before this, bw_make_cast / bw_bulk_cast / bo3_map_room_to_ff read a node's local
`matrix` only (TRS and parents silently ignored, and in the CAST tools normals and
tangents carried verbatim while positions moved), and bw_glb_to_cast read meshes
directly (no node transform, hierarchy, scene or mesh instance at all).

Spec semantics only, nothing invented:
  * `matrix` is column-major and mutually exclusive with TRS; TRS composes as
    T @ R @ S with `rotation` a quaternion in (x, y, z, w) order.
  * A node's world matrix is its parent chain's product (children arrays define
    the hierarchy; a node with two parents, a cycle, or a bad index refuses).
  * Positions take the full affine matrix. Normals take the inverse-transpose of
    the linear part (correct under non-uniform scale and shear). Tangent xyz is a
    surface direction, so it takes the linear part itself; both are renormalised.
  * A negative determinant (mirror / negative scale) flips triangle winding, so
    faces are re-wound (indices 1 and 2 swapped) AND a VEC4 tangent's handedness
    w changes sign -- bitangent = w * cross(n, t) stays the transformed bitangent.
    CAST `vt` is VEC3, so w still has no CAST home: the writers refuse a VEC4
    tangent unless the caller drops w explicitly (batch5/6 rule, unchanged).
  * Zero / singular linear parts, non-affine matrices, non-finite values, skinned
    or morph-weighted or GPU-instanced mesh nodes refuse by name, never silently.
Identity and translation-only linear parts return normals/tangents/faces verbatim,
so no-transform inputs stay byte-identical downstream. Interchange (CAST/manifest)
preservation is NOT native BO7 or linker support; no schema is invented here.
"""
import numpy as np


class TransformError(ValueError):
    pass


def _vec(node, key, n, default):
    v = np.asarray(node.get(key, default), dtype=np.float64)
    if v.shape != (n,) or not np.isfinite(v).all():
        raise TransformError("node %s must be %d finite numbers, got %r" % (key, n, node.get(key)))
    return v


def local_matrix(node):
    """glTF node -> 4x4 local matrix (column-major `matrix`, or T @ R @ S)."""
    node = node or {}
    if "matrix" in node:
        if any(k in node for k in ("translation", "rotation", "scale")):
            raise TransformError("node carries both matrix and TRS; glTF makes them mutually exclusive, refusing to guess")
        m = np.asarray(node["matrix"], dtype=np.float64)
        if m.shape != (16,) or not np.isfinite(m).all():
            raise TransformError("node matrix must be 16 finite numbers (column-major)")
        m = m.reshape(4, 4).T                      # glTF stores matrices column-major
        if not np.allclose(m[3], (0.0, 0.0, 0.0, 1.0), atol=1e-9):
            raise TransformError("node matrix is not affine (last row %s); perspective node transforms have no carriage here" % (m[3].tolist(),))
        return m
    t = _vec(node, "translation", 3, (0.0, 0.0, 0.0))
    q = _vec(node, "rotation", 4, (0.0, 0.0, 0.0, 1.0))
    s = _vec(node, "scale", 3, (1.0, 1.0, 1.0))
    n = float(np.linalg.norm(q))
    if n < 1e-12:
        raise TransformError("node rotation quaternion (x,y,z,w) is zero; refusing")
    x, y, z, w = q / n                             # spec: normalised; renormalise export noise
    r = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                  [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                  [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    m = np.eye(4)
    m[:3, :3], m[:3, 3] = r * s, t                  # R @ diag(S): scale the columns
    return m


def parent_map(J):
    """{node index: parent index} from the children arrays; ambiguity refuses."""
    nodes = J.get("nodes") or []
    parents = {}
    for i, nd in enumerate(nodes):
        for c in nd.get("children") or []:
            if not isinstance(c, int) or isinstance(c, bool) or not 0 <= c < len(nodes):
                raise TransformError("node %d child %r is not a node index" % (i, c))
            if c in parents:
                raise TransformError("node %d has two parents (%d and %d); glTF hierarchy is a tree, refusing" % (c, parents[c], i))
            parents[c] = i
    return parents


def world_matrix(J, index, parents=None):
    """Parent-chain product for one node, root first. Cycles refuse."""
    nodes = J.get("nodes") or []
    if not isinstance(index, int) or isinstance(index, bool) or not 0 <= index < len(nodes):
        raise TransformError("node index %r out of range" % (index,))
    parents = parent_map(J) if parents is None else parents
    chain, seen, i = [], set(), index
    while True:
        if i in seen:
            raise TransformError("node hierarchy cycle through node %d; refusing" % i)
        seen.add(i)
        chain.append(i)
        if i not in parents:
            break
        i = parents[i]
    m = np.eye(4)
    for i in reversed(chain):
        m = m @ local_matrix(nodes[i])
    return m


def check_rigid_node(node, index):
    """A mesh node this rigid carriage cannot honour refuses by name."""
    if "skin" in node:
        raise TransformError("node %d is skinned (skin %r); a rigid node transform would misplace it, refusing" % (index, node["skin"]))
    if node.get("weights"):
        raise TransformError("node %d carries morph weights; no morph carriage here, refusing" % index)
    ext = sorted(node.get("extensions") or {})
    if ext:
        raise TransformError("node %d extensions %s (e.g. EXT_mesh_gpu_instancing) are unmodelled; refusing silent loss" % (index, ext))


def scene_nodes(J):
    """-> (node indices in scene DFS order, info). The default scene when scenes
    exist (several scenes with no default refuse -- which one is the model is the
    caller's decision, not a guess); with no scenes, the parentless roots in index
    order (the legacy merged-GLB shape). Nodes/meshes outside the traversal are
    named in info, never dropped silently."""
    nodes = J.get("nodes") or []
    parents = parent_map(J)
    scenes = J.get("scenes") or []
    scene = None
    if scenes:
        if "scene" in J:
            scene = J["scene"]
            if not isinstance(scene, int) or isinstance(scene, bool) or not 0 <= scene < len(scenes):
                raise TransformError("default scene %r out of range (%d scenes)" % (scene, len(scenes)))
        elif len(scenes) == 1:
            scene = 0
        else:
            raise TransformError("%d scenes and no default scene; refusing to guess which one is the model" % len(scenes))
        roots = list(scenes[scene].get("nodes") or [])
    else:
        roots = [i for i in range(len(nodes)) if i not in parents]
    order, seen = [], set()

    def walk(i):
        if not isinstance(i, int) or isinstance(i, bool) or not 0 <= i < len(nodes):
            raise TransformError("scene node %r is not a node index" % (i,))
        if i in seen:
            raise TransformError("node %d reached twice in the scene (cycle or duplicate root); refusing" % i)
        seen.add(i)
        order.append(i)
        for c in nodes[i].get("children") or []:
            walk(c)
    for r in roots:
        walk(r)
    used = {nodes[i]["mesh"] for i in order if "mesh" in nodes[i]}
    return order, {"scene": scene, "scenes": len(scenes),
                   "nodes_not_in_scene": [i for i in range(len(nodes)) if i not in seen],
                   "meshes_not_in_scene": [i for i in range(len(J.get("meshes") or [])) if i not in used]}


def _unit(rows):
    """Renormalise nonzero finite rows; zero rows stay zero, NaN rows (absent
    normals in bw_glb_to_cast) stay NaN so the caller's fallback still sees them."""
    ln = np.linalg.norm(rows, axis=1)
    ok = np.isfinite(ln) & (ln > 0)
    rows = rows.copy()
    rows[ok] /= ln[ok][:, None]
    return rows


def transform_geometry(M, pos, nrm=None, faces=None, tangent=None):
    """Apply one affine world matrix -> (pos, nrm, faces, tangent), None kept None.
    Faces may be (n, 3) or flat; the shape is kept. Tangent may be VEC3 or VEC4
    (w = handedness, sign-flipped under a mirror). Inputs are never mutated."""
    M = np.asarray(M, dtype=np.float64)
    if M.shape != (4, 4) or not np.isfinite(M).all():
        raise TransformError("world matrix must be finite 4x4, got %s" % (M.shape,))
    A = M[:3, :3]
    pos = np.asarray(pos, dtype=np.float64)
    nrm = None if nrm is None else np.asarray(nrm, dtype=np.float64).copy()
    tangent = None if tangent is None else np.asarray(tangent, dtype=np.float64).copy()
    if tangent is not None and (tangent.ndim != 2 or tangent.shape[1] not in (3, 4)):
        raise TransformError("tangent must be VEC3 or VEC4 rows, got %s" % (tangent.shape,))
    flat = faces is not None and np.asarray(faces).ndim == 1
    faces = None if faces is None else np.asarray(faces).reshape(-1, 3).copy()
    if np.array_equal(A, np.eye(3)):                # identity / translation only: directions and winding verbatim
        return pos + M[:3, 3], nrm, (None if faces is None else faces.reshape(-1) if flat else faces), tangent
    sv = np.linalg.svd(A, compute_uv=False)
    if sv[0] == 0 or sv[-1] <= 1e-12 * sv[0]:
        raise TransformError("node linear transform is singular (zero scale or degenerate shear, singular values %s); "
                             "the normal matrix does not exist, refusing" % (sv.tolist(),))
    det = float(np.linalg.det(A))
    pos = pos @ A.T + M[:3, 3]
    if nrm is not None:
        nrm = _unit(nrm @ np.linalg.inv(A))         # row form of inverse-transpose
    if tangent is not None:
        tangent[:, :3] = _unit(tangent[:, :3] @ A.T)
        if tangent.shape[1] == 4 and det < 0:
            tangent[:, 3] = -tangent[:, 3]         # mirror flips handedness
    if faces is not None and det < 0:
        faces[:, [1, 2]] = faces[:, [2, 1]]        # mirror flips winding; keep faces front-facing
    return pos, nrm, (None if faces is None else faces.reshape(-1) if flat else faces), tangent
