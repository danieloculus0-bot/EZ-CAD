"""Transactional body-local vertex/edge/face translation in CAD millimetres.

STL and GLB are supported. GLB displacements are mapped back onto the
original scene. Original source bytes are never replaced.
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
        if not isinstance(edit, dict):
            raise ValueError("Invalid mesh edit record")
        if edit.get("type") not in ("translate_region", "smooth_region", "extrude_region", "fill_triangle", "fill_planar_loop", "extract_component", "reduce_planar", "refine_region", "plane_cut", "emboss") or edit.get("topology") != topology_key(out):
            raise ValueError("Invalid or stale mesh selection")
        kind = edit.get("selection")
        ids = edit.get("indices")
        if edit["type"] == "emboss":
            from .hybrid_emboss import emboss_from_source
            out = emboss_from_source(out, edit.get("tool"), edit.get("mode"))
            continue
        if edit["type"] == "plane_cut":
            from .hybrid_cut import cut_side
            if edit.get("connector_type", "plug") not in ("plug", "dowel"):
                raise ValueError("Unknown cut connector type")
            if edit.get("connector_type") == "dowel":
                from .hybrid_dowels import dowel_side
                out = dowel_side(out, edit.get("axis"), edit.get("offset_mm"),
                                 edit.get("connectors"), edit.get("side"), edit.get("pin_index"))
            elif "connectors" in edit:
                from .hybrid_connectors import connected_cut
                if edit.get("side") not in ("negative", "positive"):
                    raise ValueError("Invalid connector side")
                out = connected_cut(out, edit.get("axis"), edit.get("offset_mm"),
                                    edit["connectors"])[int(edit["side"] == "positive")]
            else:
                out = cut_side(out, edit.get("axis"), edit.get("offset_mm"), edit.get("side"))
            continue
        if edit["type"] == "refine_region":
            if kind != "face":
                raise ValueError("Refinement requires face selection")
            from .hybrid_refinement import refine_region
            out = refine_region(out, ids)
            continue
        if edit["type"] == "reduce_planar":
            from .hybrid_reduction import reduce_planar
            out = reduce_planar(out, edit.get("max_removals"))
            continue
        if edit["type"] == "extract_component":
            from .hybrid_components import extract_component
            out = extract_component(out, edit.get("seed"))
            continue
        if edit["type"] == "fill_planar_loop":
            if kind != "vertex":
                raise ValueError("Hole repair requires vertex selection")
            from .hybrid_planar_repair import fill_planar_loop
            out = fill_planar_loop(out, ids)
            continue
        if edit["type"] == "fill_triangle":
            if kind != "vertex":
                raise ValueError("Hole repair requires vertex selection")
            from .hybrid_repair import fill_triangle
            out = fill_triangle(out, ids)
            continue
        if edit["type"] == "extrude_region":
            if kind != "face":
                raise ValueError("Extrusion requires face selection")
            from .hybrid_extrusion import extrude_region
            out = extrude_region(out, ids, edit["distance_mm"])
            continue
        if kind not in ("vertex", "edge", "face") or not isinstance(ids, list) or not ids:
            raise ValueError("Select vertices, edges or faces")
        if kind == "edge":
            edges = {tuple(e) for e in np.sort(out.edges_unique, axis=1).tolist()}
            if len(ids) > len(edges) or any(
                not isinstance(e, list) or len(e) != 2 or
                any(type(i) is not int for i in e) or tuple(sorted(e)) not in edges
                for e in ids
            ):
                raise ValueError("Invalid selected mesh edge")
            indices = np.unique(ids)
        else:
            limit = len(out.vertices) if kind == "vertex" else len(out.faces)
            if len(ids) > limit or any(type(i) is not int or not 0 <= i < limit for i in ids):
                raise ValueError("Selection index out of range")
            indices = np.unique(ids)
            if kind == "face":
                indices = np.unique(out.faces[indices])
        before = out.face_normals.copy()
        was_volume = out.is_volume
        if edit["type"] == "smooth_region":
            from .hybrid_smoothing import smooth_vertices
            vertices = smooth_vertices(out, indices, float(edit["strength"]),
                                       edit["iterations"], float(edit["angle_deg"]),
                                       float(edit["max_mm"]))
        else:
            delta = np.asarray(edit.get("delta_mm"), dtype=float)
            if delta.shape != (3,) or not np.isfinite(delta).all() or np.any(abs(delta) > 1e6):
                raise ValueError("Invalid translation")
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

def selection_record(body, mesh, displayed, face_start=0, vertex_start=0):
    """Only uncombined preview triangles are selectable in source-body space."""
    editable = body.get('mesh_operation', 'separate') == 'separate'
    from .hybrid_components import split_options
    from .hybrid_conversion import conversion_error
    reason = conversion_error(mesh) if editable else "Set mesh operation to Separate before converting"
    return {'id': body['id'], 'editable': editable,
            'conversion_available': reason is None,
            'conversion_error': reason,
            'split_components': split_options(body, mesh) if editable else [],
            'topology': topology_key(mesh) if editable else None,
            'face_start': face_start, 'face_count': len(displayed.faces),
            'vertex_start': vertex_start, 'vertex_count': len(displayed.vertices)}


def translate_region(model, body_id, selection, indices, delta_mm):
    """Return validated candidate document; caller owns explicit save/undo."""
    from .hybrid import load_body, preview
    from .hybrid_bodies import active_bodies
    candidate = copy.deepcopy(model)
    matches = [f for f in active_bodies(candidate) if f["id"] == body_id]
    if len(matches) != 1:
        raise ValueError("Unknown active mesh body")
    body = matches[0]
    if body.get("mesh_operation", "separate") != "separate":
        raise ValueError("Set mesh operation to Separate before editing its source region")
    mesh, _ = load_body(body)
    edits = body.setdefault("mesh_edits", [])
    edits.append({"type":"translate_region", "selection":selection,
                  "indices":list(indices), "delta_mm":list(delta_mm),
                  "topology":topology_key(mesh)})
    preview(candidate)
    return candidate
