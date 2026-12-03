"""Multiple independent mesh bodies; legacy feature IDs are stable body IDs.

The feature document remains the source of truth. No implicit file writes,
no derived mesh archives, and no mutation during evaluation.
"""
import trimesh


def active_bodies(model):
    features = model.get("features", [])
    ids = [f.get("id") for f in features]
    if any(not isinstance(i, str) or not i for i in ids) or len(set(ids)) != len(ids):
        raise ValueError("Missing or duplicate feature ID")
    return [f for f in features if f.get("type") == "mesh_body" and not f.get("suppressed")]


def evaluate_bodies(model):
    from .hybrid import load_body, native, cad_mesh, occt_boolean, require_single_boolean_operand
    from .kernel import rebuild
    from .hybrid_targets import targeted, partition_many

    features = active_bodies(model)
    if not features:
        raise ValueError("No active mesh bodies")
    if any(f.get("type") == "component" and not f.get("suppressed")
           for f in model["features"]):
        raise ValueError("Mesh bodies cannot be used in a motion assembly yet")
    modes = [f.get("mesh_operation", "separate") for f in features]
    if any(m not in ("separate", "union", "difference", "intersection") for m in modes):
        raise ValueError("Invalid mesh operation")
    consuming = [f for f, mode in zip(features, modes) if mode != "separate"]
    explicit = targeted(model)
    if not explicit and len(consuming) > 1:
        raise ValueError("Select at most one mesh to combine with the implicit native CAD operand")
    part = rebuild(native(model))
    remainder = part
    operands = {}
    if explicit:
        operands, remainder = partition_many(model, part, consuming)
    elif consuming:
        require_single_boolean_operand(part)
        if part is None:
            raise ValueError("Create a CAD solid before combining")
        operands[consuming[0]["id"]] = part
    cad = cad_mesh(remainder) if remainder is not None else None
    results = []
    consumed = False
    for f, mode in zip(features, modes):
        mesh, digest = load_body(f)
        out, engine = mesh, None
        if mode != "separate":
            operand = operands[f["id"]]
            operand_mesh = cad_mesh(operand) if explicit else cad
            if operand_mesh is None:
                raise ValueError("Create a CAD solid before combining")
            if not mesh.is_volume:
                raise ValueError("Mesh Boolean requires a closed positive volume")
            if "manifold" in trimesh.boolean.engines_available:
                fn = {"union": trimesh.boolean.union,
                      "difference": trimesh.boolean.difference,
                      "intersection": trimesh.boolean.intersection}[mode]
                out = fn([mesh, operand_mesh], engine="manifold", check_volume=True)
                engine = "manifold3d"
            else:
                out = occt_boolean(mesh, operand, mode)
                engine = "occt_faceted"
            if not isinstance(out, trimesh.Trimesh) or not out.is_volume:
                raise ValueError("Mesh Boolean did not produce a valid printable volume")
            if mode == "union" and len(out.split(only_watertight=False)) != 1:
                raise ValueError("Union did not connect mesh and CAD body")
            consumed = True
        results.append((f, mesh, out, digest, mode, engine))
    return results, cad, consumed


def preview_bodies(model):
    from .hybrid_targets import targeted, options, for_mesh
    explicit = targeted(model)
    results, cad, consumed = evaluate_bodies(model)
    choices = options(model)
    visible = [r[2] for r in results]
    native_visible = cad is not None and (not consumed or explicit)
    if native_visible:
        visible.append(cad)
    merged = trimesh.util.concatenate(visible)
    # Independent bodies may overlap; their summed volume is not a union.
    known = len(visible) == 1 and merged.is_volume
    records, colors = [], []
    from .hybrid_edits import selection_record
    from .hybrid import boolean_available
    face_start = vertex_start = 0
    for f, source, out, digest, mode, engine in results:
        records.append({**selection_record(f, source, out, face_start, vertex_start), "source_sha256": digest,
                        "bounds": out.bounds.tolist(), "source_bounds": source.bounds.tolist(),
                        "triangles": len(out.faces), "watertight": bool(out.is_watertight),
                        "volume": float(out.volume) if out.is_volume else None,
                        "face_start": face_start, "face_count": len(out.faces),
                        "mode": mode, "engine": engine,
                        "mesh_boolean_available": boolean_available(model, source, f["id"]),
                        "native_targets": for_mesh(model, source, f["id"], choices),
                        "native_target": f.get("native_target") if mode != "separate" else None})
        face_start += len(out.faces)
        vertex_start += len(out.vertices)
        colors.extend(out.visual.face_colors[:, :3].tolist() if out.visual.kind == "vertex"
                      else [[154, 179, 188]] * len(out.faces))
    if native_visible:
        colors.extend([[154, 179, 188]] * len(cad.faces))
    first = records[0]
    from .hybrid_native_selection import native_selection, residual_selection
    native_refs = residual_selection(model) if explicit else native_selection(
        model, visible=cad is not None and not consumed)
    from .hybrid_conversion import conversion_receipts
    return {**native_refs, "conversions": conversion_receipts(model), "vertices": merged.vertices.tolist(), "triangles": merged.faces.tolist(),
            "face_colors": colors,
            "properties": {"volume": float(merged.volume) if known else None,
                           "area": float(merged.area),
                           "solids": len(merged.split(only_watertight=False)) if known else None,
                           "bounds": merged.extents.tolist(), "center": merged.bounds.mean(axis=0).tolist()},
            "hybrid": {"bodies": records, "source_sha256": first["source_sha256"],
                       "mesh_bounds": first["source_bounds"], "mesh_watertight": first["watertight"],
                       "mesh_triangles": first["triangles"], "has_cad": cad is not None or explicit, "has_residual_cad": native_visible,
                       "cad_bounds": cad.bounds.tolist() if cad is not None else None,
                       "combined": consumed, "targeted": explicit, "mode": "multiple_bodies",
                       "mesh_boolean_engine": next((r[5] for r in results if r[5]), None),
                       "mesh_boolean_available": any(r["mesh_boolean_available"] for r in records)}}


def export_bodies(model, path, fmt):
    from pathlib import Path
    from .hybrid import load_body
    import math

    if fmt != "GLB":
        raise ValueError("Export independent hybrid bodies as GLB; combine before STL/OBJ; no mesh STEP")
    results, cad, consumed = evaluate_bodies(model)
    scenes = []
    for f, _, out, _, mode, _ in results:
        if mode == "separate":
            # Keep original scene/material/texture data rather than flattening.
            _, _, scene = load_body(f, retain_scene=True)
        else:
            scene = trimesh.Scene(out)
        scenes.append(scene)
    from .hybrid_targets import targeted
    if cad is not None and (not consumed or targeted(model)):
        scenes.append(trimesh.Scene(cad))
    scene = trimesh.scene.scene.append_scenes(scenes)
    scene.apply_scale(.001)
    scene.apply_transform(trimesh.transformations.rotation_matrix(-math.pi / 2, [1, 0, 0]))
    Path(path).write_bytes(scene.export(file_type="glb"))
