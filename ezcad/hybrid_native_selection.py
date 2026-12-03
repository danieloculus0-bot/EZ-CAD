"""Preserve exact native CAD selection references in separate hybrid models."""


def native_selection(model, *, visible):
    # Native-only preview avoids recursive hybrid evaluation and uses the same
    # exact references as kernel feature rebuilding. Never expose references to
    # a consumed/Boolean operand that is not visible as an independent solid.
    result = {"edges": [], "edge_refs": [], "face_meshes": [], "conversions": []}
    if visible:
        from .hybrid import native
        from .kernel import preview
        data = preview(native(model))
        for key in result:
            result[key] = data.get(key, [])
    return result


def residual_selection(model):
    """Expose only still-visible native subshapes, with full-graph references.

    The CAD kernel replays native operations against the full native feature
    graph. References must therefore be unique in that graph, not merely in
    the displayed residual compound. Ambiguous references are omitted.
    """
    from .hybrid import native
    from .hybrid_targets import partition
    from .kernel import rebuild
    from .modeling import reference, resolve
    result = {"edges": [], "edge_refs": [], "face_meshes": [], "conversions": []}
    feature = next(f for f in model["features"]
                   if f.get("type") == "mesh_body" and not f.get("suppressed")
                   and f.get("mesh_operation", "separate") != "separate")
    full = rebuild(native(model))
    _, residual = partition(model, full, feature.get("native_target"))
    if residual is None:
        return result
    faces, edges = full.Faces(), full.Edges()

    def unique(obj, objects):
        ref = reference(obj)
        try:
            match = resolve(objects, ref)
        except ValueError:
            return None
        return ref if match.isSame(obj) else None

    for face in residual.Faces():
        ref = unique(face, faces)
        if ref is None:
            continue
        v, triangles = face.tessellate(0.12, 0.15)
        result["face_meshes"].append({"vertices": [list(p.toTuple()) for p in v],
                                     "triangles": [list(i) for i in triangles],
                                     "ref": ref})
    for edge in residual.Edges():
        ref = unique(edge, edges)
        if ref is None:
            continue
        pts, _ = edge.sample(2 if edge.geomType() == "LINE" else 36)
        result["edges"].append([list(p.toTuple()) for p in pts])
        result["edge_refs"].append(ref)
    return result
