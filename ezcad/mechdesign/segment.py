"""Build-volume-aware segmentation of oversized parts.

A part that does not fit the selected printer in any axis-aligned
orientation is split by planes normal to its longest axis into the fewest
equal segments that fit. Each segment is an ordinary native document: the
original feature history plus two cut boxes, so every upstream dimension
stays editable. Dowel locations are found on the actual seam cross-section
(points whose clearance to the section boundary allows the dowel hole plus
two perimeters), and matching blind holes are cut on both sides.
"""
import copy
import math

import numpy as np

from ..kernel import rebuild
from .native import PartBuilder, digest
from .verify import best_orientation


def _section_points(shape, axis, at, dowel_d, min_wall, want=3):
    import cadquery as cq
    from OCP.BRepClass import BRepClass_FaceClassifier
    from OCP.gp import gp_Pnt
    from OCP.TopAbs import TopAbs_IN
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    i = 'XYZ'.index(axis)
    bb = shape.BoundingBox()
    lo = [bb.xmin - 1, bb.ymin - 1, bb.zmin - 1]
    size = [bb.xlen + 2, bb.ylen + 2, bb.zlen + 2]
    lo[i], size[i] = at - 0.005, 0.01
    sec = shape.intersect(cq.Solid.makeBox(*size, cq.Vector(*lo)))
    faces = [f for f in sec.Faces() if abs(f.normalAt().toTuple()[i]) > 0.99]
    need = dowel_d / 2 + min_wall
    cands = []
    for f in faces:
        fb = f.BoundingBox()
        axes = [k for k in range(3) if k != i]
        g = [np.linspace(getattr(fb, 'xyz'[k] + 'min'), getattr(fb, 'xyz'[k] + 'max'), 25) for k in axes]
        for u in g[0]:
            for v in g[1]:
                p = [0.0, 0.0, 0.0]
                p[i], p[axes[0]], p[axes[1]] = at, u, v
                cl = BRepClass_FaceClassifier(f.wrapped, gp_Pnt(*p), 1e-6)
                if cl.State() != TopAbs_IN:
                    continue
                d = BRepExtrema_DistShapeShape(cq.Vertex.makeVertex(*p).wrapped, f.outerWire().wrapped)
                d.Perform()
                dist = d.Value()
                for w in f.innerWires():
                    e = BRepExtrema_DistShapeShape(cq.Vertex.makeVertex(*p).wrapped, w.wrapped)
                    e.Perform()
                    dist = min(dist, e.Value())
                if dist >= need:
                    cands.append((dist, p))
    if not cands:
        return []
    # Farthest-point selection for well-spread dowels.
    pts = [max(cands)[1]]
    while len(pts) < want:
        best = max(cands, key=lambda c: min(np.linalg.norm(np.subtract(c[1], q)) for q in pts))
        if min(np.linalg.norm(np.subtract(best[1], q)) for q in pts) < 4 * dowel_d:
            break
        pts.append(best[1])
    return pts


def segment_component(design, cid, dowel_d=3.0, depth=6.0, clearance=0.1):
    """Split ``cid`` if it does not fit; returns a record or None if it fits."""
    import cadquery as cq
    comp = design.get(cid)
    if comp['print'].get('printed') is False or design.context.get('process') != 'fdm':
        return None
    prn = design.context['printer']
    rules = design.context['rules']
    shape = rebuild(comp['document'])
    if best_orientation(shape, prn['build_mm'], rules):
        return None
    bb = shape.BoundingBox()
    ext = {'X': bb.xlen, 'Y': bb.ylen, 'Z': bb.zlen}
    axis = max(ext, key=ext.get)
    i = 'XYZ'.index(axis)
    lo_ax = [bb.xmin, bb.ymin, bb.zmin][i]
    usable = min(prn['build_mm']) - 6.0
    n = max(2, math.ceil(ext[axis] / usable))
    while True:
        cuts = [lo_ax + ext[axis] * k / n for k in range(1, n)]
        docs = []
        for k in range(n):
            a = lo_ax - 1 if k == 0 else cuts[k - 1]
            b = lo_ax + ext[axis] + 1 if k == n - 1 else cuts[k]
            doc = copy.deepcopy(comp['document'])
            big = 4 * max(bb.xlen, bb.ylen, bb.zlen) + 10
            for side, (s0, s1) in (('below', (a - big, a)), ('above', (b, b + big))):
                if (side == 'below' and k == 0) or (side == 'above' and k == n - 1):
                    continue
                pb = PartBuilder('tmp', doc.get('units', 'in'))
                pb._n = 900 + len(doc['features'])
                c = [bb.center.x, bb.center.y, bb.center.z]
                size = [big, big, big]
                c[i] = (s0 + s1) / 2
                size[i] = s1 - s0
                z0 = c[2] - size[2] / 2
                pb.box((size[0], size[1], size[2]), (c[0], c[1]), z0, operation='cut', name=f'Segment trim ({side})')
                doc['features'] += pb.features
            docs.append(doc)
        if all(best_orientation(rebuild(d), prn['build_mm'], rules) for d in docs):
            break
        n += 1
        if n > 8:
            raise ValueError(f'{cid} cannot be segmented to fit {prn["name"]}')
    # Dowels across every seam, placed on the real section.
    dowels = []
    for k, at in enumerate(cuts):
        pts = _section_points(shape, axis, at, dowel_d + 2 * clearance, rules['min_wall_mm'])
        for p in pts:
            for d_i in (k, k + 1):
                pb = PartBuilder('tmp', docs[d_i].get('units', 'in'))
                pb._n = 950 + len(docs[d_i]['features'])
                start = list(p)
                start[i] = at - depth - 0.3
                pb.cylinder(dowel_d / 2 + clearance, 2 * depth + 0.6, tuple(start), axis, operation='cut', name='Dowel hole')
                docs[d_i]['features'] += pb.features
            dowels.append((k, p))
    # Replace the component with its segments (+ dowel pins).
    idx = design.components.index(comp)
    new = []
    for k, doc in enumerate(docs):
        doc['name'] = f"{comp['name']} segment {k + 1}/{n}"
        rebuild(doc)
        sid = f'{cid}_seg{k + 1}'
        row = copy.deepcopy(comp)
        row.update(id=sid, name=doc['name'], document=doc, sha256=digest(doc))
        if k > 0:
            row['parent'] = f'{cid}_seg1'
            row['joint'] = {'kind': 'fixed'}
        new.append(row)
    for j, (k, p) in enumerate(dowels):
        pb = PartBuilder('Dowel pin', comp['document'].get('units', 'in'), comp['document'].get('metadata', {}).get('material'))
        start = list(p)
        start[i] = at_ = cuts[k] - depth
        pb.cylinder(dowel_d / 2, 2 * depth - 0.4, tuple(np.add(start, [0.2 if i == q else 0 for q in range(3)])), axis, name='Dowel pin')
        doc, _ = pb.build()
        new.append({'id': f'{cid}_dowel{j + 1}', 'name': 'Dowel pin', 'document': doc, 'role': 'segment alignment dowel',
                    'parent': f'{cid}_seg1', 'joint': {'kind': 'fixed'}, 'placement': {}, 'print': {'orientation': 'auto'},
                    'quantity': 1, 'requirements': list(comp['requirements']) + ['R-segmentation'], 'sha256': digest(doc)})
        design.fit(f'{cid}_dowel{j + 1}', f'{cid}_seg{k + 1}', 'clearance', clearance, 'dowel in seam hole')
    design.components[idx:idx + 1] = new
    # Re-point children and fits at the first segment.
    for c in design.components:
        if c['parent'] == cid:
            c['parent'] = f'{cid}_seg1'
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    seg_shapes = {f'{cid}_seg{k + 1}': rebuild(d) for k, d in enumerate(docs)}
    for f in design.fits:
        for key, other in (('a', 'b'), ('b', 'a')):
            if f[key] != cid:
                continue
            try:
                partner = rebuild(design.get(f[other])['document'])
            except StopIteration:
                f[key] = f'{cid}_seg1'
                continue
            def gap(sid):
                d = BRepExtrema_DistShapeShape(seg_shapes[sid].wrapped, partner.wrapped)
                d.Perform()
                return d.Value()
            f[key] = min(seg_shapes, key=gap)     # the segment that actually carries this interface
    rec = {'component': cid, 'axis': axis, 'segments': n, 'seams_mm': [round(c, 3) for c in cuts], 'dowels': len(dowels),
           'printer': prn['name'], 'reason': f"{ext[axis]:.1f} mm exceeds the {prn['name']} build volume in every orientation"}
    design.history.append({'type': 'segmentation', **rec, 'revision': design.revision})
    return rec
