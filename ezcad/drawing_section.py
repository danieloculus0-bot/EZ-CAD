"""Full planar section geometry, in model millimetres, without document mutation.

The viewer is on the positive side of the view normal. The retained half
space is behind the cut plane. Hatching is clipped to exact planar cut faces,
not to projected bounding boxes or sampled polygon approximations.
"""
import math
import cadquery as cq
from OCP.BRepPrimAPI import BRepPrimAPI_MakeHalfSpace
from .drawing_projection import project_edges


def section_geometry(shapes, basis, offset_mm):
    """Return native cut faces and projected paths for deferred paper-scale hatching."""
    x, y = (cq.Vector(*axis) for axis in basis)
    if (not all(math.isfinite(v) for axis in (x, y) for v in axis.toTuple())
            or abs(x.Length-1) > 1e-8 or abs(y.Length-1) > 1e-8 or abs(x.dot(y)) > 1e-8):
        raise ValueError('Section basis must be orthonormal')
    if not math.isfinite(offset_mm):
        raise ValueError('Invalid section offset')
    n = x.cross(y)
    origin = n * offset_mm
    plane = cq.Face.makePlane(basePnt=origin, dir=n)
    half = cq.Shape.cast(BRepPrimAPI_MakeHalfSpace(plane.wrapped, (origin-n).toPnt()).Solid())
    retained, faces = [], []
    for shape in shapes:
        solids = shape.Solids()
        if not solids:
            raise ValueError('Section requires native solids')
        for solid in solids:
            clipped = solid.intersect(half)
            volume = solid.Volume()
            kept = clipped.Volume()
            eps = max(1e-9, volume*1e-10)
            if kept <= eps:
                continue
            retained.extend(clipped.Solids())
            if volume-kept > eps:
                faces.extend(f for f in solid.intersect(plane).Faces() if f.Area() > 1e-10)
    if not faces:
        raise ValueError('Cut plane does not cross solid material')
    return project_edges(retained, basis), faces


def hatch_faces(faces, basis, offset_mm, spacing_mm, max_hatch_lines=2000):
    if not math.isfinite(spacing_mm) or spacing_mm <= 0:
        raise ValueError('Invalid section hatch spacing')
    if not isinstance(max_hatch_lines, int) or max_hatch_lines < 1:
        raise ValueError('Invalid hatch budget')
    x, y = (cq.Vector(*axis) for axis in basis)
    origin = x.cross(y) * offset_mm
    # Use a global 45 degree hatch basis for repeatable geometry. Bounds only
    # enumerate candidate lines; the native boolean trims them to material.
    along = (x+y).normalized()
    across = (y-x).normalized()
    hatch = []
    count = 0
    for face in faces:
        bb = face.BoundingBox()
        corners = [cq.Vector(a,b,c) for a in (bb.xmin,bb.xmax)
                   for b in (bb.ymin,bb.ymax) for c in (bb.zmin,bb.zmax)]
        lo, hi = min(p.dot(across) for p in corners), max(p.dot(across) for p in corners)
        start, end = min(p.dot(along) for p in corners)-spacing_mm, max(p.dot(along) for p in corners)+spacing_mm
        first, last = math.ceil(lo/spacing_mm-.5), math.floor(hi/spacing_mm-.5)
        count += max(0,last-first+1)
        if count > max_hatch_lines:
            raise ValueError('Section hatch budget exceeded')
        for i in range(first,last+1):
            base = origin + across*((i+.5)*spacing_mm)
            edge = cq.Edge.makeLine(base+along*start, base+along*end)
            for segment in face.intersect(edge).Edges():
                if segment.Length() <= 1e-8:
                    continue
                hatch.append([tuple(p.dot(axis) for axis in (x,y))
                              for p in (segment.startPoint(),segment.endPoint())])
                if len(hatch) > max_hatch_lines:
                    raise ValueError('Section hatch segment budget exceeded')
    return hatch


def section_view(shapes, basis, offset_mm, *, spacing_mm=2.54, max_hatch_lines=2000):
    """Full section with hatch pitch in model mm, perpendicular to the strokes."""
    paths, faces = section_geometry(shapes, basis, offset_mm)
    hatch = hatch_faces(faces, basis, offset_mm, spacing_mm, max_hatch_lines)
    return {**paths, 'hatch':hatch, 'cut_area_mm2':sum(f.Area() for f in faces)}
