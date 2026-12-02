"""Transactional body-local vertex/face translation in CAD millimetres.

Only STL is accepted in this first slice: flattening textured GLB would
discard material/UV information. Original source bytes are never replaced.
"""
import copy
import hashlib
import numpy as np

MAX_EDITS = 64

def topology_key(mesh):
    return hashlib.sha256(np.asarray(mesh.faces, dtype='<i8').tobytes() +
                          np.asarray(mesh.vertices, dtype='<f8').tobytes()).hexdigest()

def apply_edits(mesh, edits):
    if not isinstance(edits, list) or len(edits) > MAX_EDITS:
        raise ValueError("Invalid mesh edit list")
    out = mesh.copy()
    for edit in edits:
        if edit.get("type") != "translate_region" or edit.get("topology") != topology_key(out):
            raise ValueError("Invalid or stale mesh selection")
        kind = edit.get("selection")
        ids = edit.get("indices")
        if kind not in ("vertex", "face") or not isinstance(ids, list) or not ids:
            raise ValueError("Select vertices or faces")
        limit = len(out.vertices) if kind == "vertex" else len(out.faces)
        if len(ids) > limit or any(type(i) is not int or not 0 <= i < limit for i in ids):
            raise ValueError("Selection index out of range")
        indices = np.unique(ids)
        if kind == "face":
            indices = np.unique(out.faces[indices])
        delta = np.asarray(edit.get("delta_mm"), dtype=float)
        if delta.shape != (3,) or not np.isfinite(delta).all() or np.any(abs(delta) > 1e6):
            raise ValueError("Invalid translation")
        before = out.face_normals.copy()
        was_volume = out.is_volume
        vertices = out.vertices.copy()
        vertices[indices] += delta
        if not np.isfinite(vertices).all() or np.any(abs(vertices) > 1e6):
            raise ValueError("Edited vertices outside model bounds")
        out.vertices = vertices
        if np.any(out.area_faces <= 1e-12) or np.any(np.einsum('ij,ij->i', before, out.face_normals) <= 0):
            raise ValueError("Edit collapses or reverses a face")
        if was_volume and not out.is_volume:
            raise ValueError("Edit invalidates closed volume")
    return out

def translate_region(model, body_id, selection, indices, delta_mm):
    """Return validated candidate document; caller owns explicit save/undo."""
    from .hybrid import load_body, preview
    from .hybrid_bodies import active_bodies
    candidate = copy.deepcopy(model)
    matches = [f for f in active_bodies(candidate) if f["id"] == body_id]
    if len(matches) != 1:
        raise ValueError("Unknown active mesh body")
    body = matches[0]
    if body.get("format") != "stl":
        raise ValueError("Region editing currently supports STL only")
    mesh, _ = load_body(body)
    edits = body.setdefault("mesh_edits", [])
    edits.append({"type":"translate_region", "selection":selection,
                  "indices":list(indices), "delta_mm":list(delta_mm),
                  "topology":topology_key(mesh)})
    preview(candidate)
    return candidate
