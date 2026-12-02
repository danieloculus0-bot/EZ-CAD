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
