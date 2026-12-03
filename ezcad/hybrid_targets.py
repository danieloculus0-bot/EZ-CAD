"""Stable feature-ID targets for independent native extrusions.

Only unmodified, uniquely matched single-solid extrusions are eligible.
Unsupported or ambiguous feature graphs fail closed; no positional solid
index is persisted. All geometry is rebuilt from the native document.
"""
import math


def targeted(model):
    return any(f.get("type") == "mesh_body" and not f.get("suppressed")
               and f.get("mesh_operation", "separate") != "separate"
               and "native_target" in f for f in model.get("features", []))


def bounds(solid):
    b = solid.BoundingBox()
    return [b.xmin, b.ymin, b.zmin, b.xmax, b.ymax, b.zmax]


def match_targets(model, part=None):
    from .hybrid import native
    from .kernel import rebuild
    from .parameters import resolve
    doc, _ = resolve(native(model))
    if part is None:
        part = rebuild(doc)
    if part is None:
        return {}
    solids = part.Solids()
    if not 1 < len(solids) <= 32:
        return {}
    fs = [f for f in doc["features"] if not f.get("suppressed")]
    extrudes = [f for f in fs if f.get("type") == "extrude"
                and f.get("operation", "join") == "join"]
    # Modifiers on unrelated solids are allowed. Each candidate must still
    # match the final rebuilt solid exactly; a modifier that changes the
    # selected extrusion makes it ineligible. Avoid unknown feature graphs.
    allowed = {"sketch", "extrude", "hole", "fillet", "chamfer", "shell"}
    if len(extrudes) > 32 or any(f.get("type") not in allowed for f in fs):
        return {}
    sketches = {f["id"]: f for f in fs if f["type"] == "sketch"}
    hits = {}
    for f in extrudes:
        if f.get("sketch") not in sketches:
            continue
        try:
            single = rebuild({"version": 1, "units": doc.get("units", "in"),
                              "features": [sketches[f["sketch"]], f]})
            if single is None or len(single.Solids()) != 1:
                continue
            v = single.Volume()
            tol = max(1e-8, v * 1e-8)
            matched = []
            for i, solid in enumerate(solids):
                if not math.isclose(v, solid.Volume(), rel_tol=1e-8, abs_tol=1e-8):
                    continue
                if max(abs(a-b) for a,b in zip(bounds(single), bounds(solid))) > 1e-6:
                    continue
                common = single.intersect(solid).Volume()
                if math.isfinite(common) and abs(v-common) <= tol and abs(solid.Volume()-common) <= tol:
                    matched.append(i)
            if len(matched) == 1:
                hits[f["id"]] = matched[0]
        except (ValueError, RuntimeError):
            # A target which cannot be proven identical is never exposed.
            continue
    return {fid: (i, solids[i]) for fid, i in hits.items()
            if list(hits.values()).count(i) == 1}


def options(model, part=None):
    hits = match_targets(model, part)
    return [{"id": f["id"], "name": f.get("name") or f["id"],
             "volume_mm3": hits[f["id"]][1].Volume(),
             "bounds_mm": bounds(hits[f["id"]][1])}
            for f in model["features"] if f["id"] in hits]


def for_mesh(model, mesh, body_id, choices):
    import trimesh
    if not mesh.is_volume or not ("manifold" in trimesh.boolean.engines_available
                                  or len(mesh.faces) <= 2000):
        return []
    if any(f.get("type") == "mesh_body" and not f.get("suppressed")
           and f.get("id") != body_id and f.get("mesh_operation", "separate") != "separate"
           for f in model["features"]):
        return []
    return choices


def partition(model, part, target_id):
    import cadquery as cq
    if not isinstance(target_id, str) or not target_id:
        raise ValueError("Select a stable native extrusion target")
    hits = match_targets(model, part)
    if target_id not in hits:
        raise ValueError("Native target is missing, modified or ambiguous; select Separate bodies")
    index, target = hits[target_id]
    rest = [s for i, s in enumerate(part.Solids()) if i != index]
    remainder = cq.Compound.makeCompound(rest) if rest else None
    return target, remainder
