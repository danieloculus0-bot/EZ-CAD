"""Stable feature-ID targets for independent native solids.

Only unmodified, uniquely matched single-solid extrusions, revolutions, sweeps, lofts or converted solids are eligible.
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
    # An existing explicit target must survive suppression/deletion of an
    # unrelated solid. Keep the legacy implicit-single-solid picker behavior
    # for documents that do not yet carry an explicit target.
    if not 1 <= len(solids) <= 32 or (len(solids) == 1 and not targeted(model)):
        return {}
    fs = [f for f in doc["features"] if not f.get("suppressed")]
    extrudes = [f for f in fs if f.get("type") in ("extrude", "revolve", "sweep", "loft")
                and f.get("operation", "join") == "join"]
    # Modifiers on unrelated solids are allowed. Each candidate must still
    # match the final rebuilt solid exactly; a modifier that changes the
    # selected extrusion makes it ineligible. Avoid unknown feature graphs.
    converted = [f for f in fs if f.get("type") == "faceted_brep"]
    allowed = {"sketch", "extrude", "revolve", "sweep", "loft", "path", "hole", "fillet", "chamfer", "shell", "faceted_brep"}
    if len(extrudes) + len(converted) > 32 or any(f.get("type") not in allowed for f in fs):
        return {}
    sketches = {f["id"]: f for f in fs if f["type"] == "sketch"}
    paths = {f["id"]: f for f in fs if f["type"] == "path"}
    hits = {}
    sources = {}
    for f in extrudes + converted:
        try:
            kind = f["type"]
            if kind == "faceted_brep":
                features = [f]
            elif kind == "loft":
                features = [sketches[k] for k in dict.fromkeys(f["sections"])] + [f]
            else:
                features = [sketches[f["sketch"]]]
                if kind == "sweep" and f.get("path_id"):
                    features.append(paths[f["path_id"]])
                features.append(f)
            single = rebuild({"version": 1, "units": doc.get("units", "in"),
                              "features": features})
            if single is None or len(single.Solids()) != 1:
                continue
            v = single.Volume()
            sources[f["id"]] = single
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
        except (ValueError, RuntimeError, KeyError, TypeError):
            # A target which cannot be proven identical is never exposed.
            continue
    # A contained Join can leave the final solid identical to its first
    # source, but that does not make the feature an independent body.
    # Reject any candidate with positive-volume contribution from another
    # native source, including sources too small to match a final solid.
    def independent(fid, index):
        if len(sources) != len(extrudes) + len(converted):
            return False
        if list(hits.values()).count(index) != 1:
            return False
        target = solids[index]
        box = bounds(target)
        for other_id, other in sources.items():
            if other_id == fid:
                continue
            other_box = bounds(other)
            if any(min(box[k+3], other_box[k+3]) <=
                   max(box[k], other_box[k]) for k in range(3)):
                continue
            try:
                common = target.intersect(other).Volume()
                if not math.isfinite(common) or common > 1e-8:
                    return False
            except (ValueError, RuntimeError, TypeError):
                return False
        return True

    return {fid: (i, solids[i]) for fid, i in hits.items()
            if independent(fid, i)}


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
    others = [f for f in model["features"]
              if f.get("type") == "mesh_body" and not f.get("suppressed")
              and f.get("id") != body_id and f.get("mesh_operation", "separate") != "separate"]
    if any(not isinstance(f.get("native_target"), str) or not f["native_target"] for f in others):
        return []
    used = {f["native_target"] for f in others}
    return [choice for choice in choices if choice["id"] not in used]


def partition(model, part, target_id):
    import cadquery as cq
    if not isinstance(target_id, str) or not target_id:
        raise ValueError("Select a stable native solid target")
    hits = match_targets(model, part)
    if target_id not in hits:
        raise ValueError("Native target is missing, modified or ambiguous; select Separate bodies")
    index, target = hits[target_id]
    rest = [s for i, s in enumerate(part.Solids()) if i != index]
    remainder = cq.Compound.makeCompound(rest) if rest else None
    return target, remainder


def partition_many(model, part, features):
    """Resolve every operand against the same rebuilt native graph.

    Return body-ID -> exact solid and the unconsumed native compound.
    Reject implicit/explicit mixing and duplicate consumption before any
    Boolean execution. Never rely on serialized OCCT solid order.
    """
    import cadquery as cq
    features = list(features)
    ids = [f.get("native_target") for f in features]
    if any(not isinstance(i, str) or not i for i in ids):
        raise ValueError("Every simultaneous mesh Boolean requires an explicit native target")
    if len(set(ids)) != len(ids):
        raise ValueError("Native target already assigned to another mesh body")
    hits = match_targets(model, part)
    operands, used = {}, set()
    for f, target_id in zip(features, ids):
        if target_id not in hits:
            raise ValueError("Native target is missing, modified or ambiguous; select Separate bodies")
        index, solid = hits[target_id]
        if index in used:
            raise ValueError("Native target already assigned to another mesh body")
        operands[f["id"]] = solid
        used.add(index)
    rest = [s for i, s in enumerate(part.Solids()) if i not in used] if part is not None else []
    return operands, cq.Compound.makeCompound(rest) if rest else None
