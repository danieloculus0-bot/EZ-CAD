"""Hole start and termination that follow the model.

A hole feature historically stored an absolute entry-plane ``offset`` and a
blind ``depth``. If an upstream extrusion changed thickness, the hole stayed
at the old plane: a thicker plate turned a through hole into a hidden blind
pocket. Two optional fields preserve design intent instead:

``start``  ``'plane'`` (default; legacy absolute ``offset``) or ``'surface'``:
           enter at the first solid surface met when drilling along the hole
           axis, found by intersecting the axis with the current B-rep.
``extent`` ``'distance'`` (default; ``depth`` is blind depth) or
           ``'through_all'``: cut through every solid below the entry.

The resolved feature carries concrete ``offset`` and ``depth`` values in
millimetres, so the hole tool, drawing hole references and callouts measure
the geometry that was actually cut. Documents without these keys are
unchanged.
"""
import math

import cadquery as cq
from OCP.BRepIntCurveSurface import BRepIntCurveSurface_Inter
from OCP.gp import gp_Dir, gp_Lin, gp_Pnt

STARTS = ('plane', 'surface')
EXTENTS = ('distance', 'through_all')
# Through-all cuts extend this far past the solid so the exit face is clean.
CLEARANCE = 1.0


def dynamic(feature):
    return feature.get('start', 'plane') != 'plane' or feature.get('extent', 'distance') != 'distance'


def _span(shape, plane):
    """Extent of the shape along the plane normal, in plane offset units."""
    bb = shape.BoundingBox()
    heights = [plane.zDir.dot(cq.Vector(x, y, z)) for x in (bb.xmin, bb.xmax)
               for y in (bb.ymin, bb.ymax) for z in (bb.zmin, bb.zmax)]
    return min(heights), max(heights)


def entry_height(shape, plane, x, y):
    """Highest intersection of the hole axis with the shape, along +normal."""
    origin = plane.toWorldCoords((x, y, 0))
    n = plane.zDir
    line = gp_Lin(gp_Pnt(origin.x, origin.y, origin.z), gp_Dir(n.x, n.y, n.z))
    hits = []
    inter = BRepIntCurveSurface_Inter()
    inter.Init(shape.wrapped, line, 1e-7)
    while inter.More():
        hits.append(inter.W())
        inter.Next()
    return max(hits) if hits else None


def resolve_hole(feature, shape):
    """Return a copy of ``feature`` with concrete ``offset`` and ``depth``."""
    start = feature.get('start', 'plane')
    extent = feature.get('extent', 'distance')
    if start not in STARTS:
        raise ValueError('Hole start must be a plane offset or the first surface')
    if extent not in EXTENTS:
        raise ValueError('Hole termination must be a distance or Through All')
    if not dynamic(feature):
        return feature
    if shape is None:
        raise ValueError('Create a solid before drilling')
    plane = cq.Plane.named(feature.get('plane', 'XY'))
    x, y = float(feature['x']), float(feature['y'])
    if not all(math.isfinite(v) for v in (x, y)):
        raise ValueError('Invalid hole center')
    out = dict(feature)
    if start == 'surface':
        top = entry_height(shape, plane, x, y)
        if top is None:
            raise ValueError('Hole center does not lie over the solid; move the hole onto the part')
        out['offset'] = top
    low, high = _span(shape, plane)
    entry = float(out['offset'])
    if extent == 'through_all':
        depth = entry - low + CLEARANCE
        if depth <= CLEARANCE:
            raise ValueError('Through All hole starts below the solid')
        out['depth'] = depth
        out['through'] = True
        if start == 'surface':
            # Nothing lies above the entry on this axis, so the shaft may
            # start above the part: patterned copies then also pass through
            # higher surfaces at their own locations.
            out['shaft_lead'] = max(0.0, high - entry) + CLEARANCE
    return out


def hole_solid(feature, shape):
    """Resolve ``feature`` against ``shape`` and build its cutting tool."""
    from .modeling import hole_tool
    resolved = resolve_hole(feature, shape)
    tool = hole_tool(resolved)
    lead = resolved.get('shaft_lead')
    if lead:
        plane = cq.Plane.named(resolved.get('plane', 'XY'))
        origin = plane.toWorldCoords((float(resolved['x']), float(resolved['y']), float(resolved['offset'])))
        shaft = cq.Solid.makeCylinder(float(resolved['diameter']) / 2, lead, origin, plane.zDir)
        tool = tool.fuse(shaft).clean()
    return resolved, tool


def patterned_instances(feature, pattern, shape, copies):
    """Cutting tools for each patterned copy of a surface-start hole.

    A rigid copy of the seed tool keeps the seed's entry height, so a
    counterbore patterned onto a raised boss became a buried void inside the
    boss instead of a recess at its top. Each copy is re-resolved at its own
    location instead: the hole centre is moved by the pattern transform and
    drilled from the local surface. Returns ``None`` when the transform
    changes the drilling direction (e.g. rotation about a horizontal axis);
    the caller then keeps the rigid copy.
    """
    if feature.get('start', 'plane') != 'surface':
        return None
    plane = cq.Plane.named(feature.get('plane', 'XY'))
    x, y = float(feature['x']), float(feature['y'])
    center = plane.toWorldCoords((x, y, 0))
    probe = cq.Compound.makeCompound([cq.Vertex.makeVertex(*center.toTuple()),
                                      cq.Vertex.makeVertex(*(center + plane.zDir).toTuple())])
    out = []
    for moved in copies(pattern, probe):
        a, b = (cq.Vector(*v.toTuple()) for v in moved.Vertices())
        if (b - a - plane.zDir).Length > 1e-9:
            return None
        local = plane.toLocalCoords(a)
        out.append(hole_solid(dict(feature, x=local.x, y=local.y), shape))
    return out
