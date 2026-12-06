"""Reusable profile and path operations; coordinates in millimetres."""
import math
import cadquery as cq


def path_points(feature):
    pts = feature.get('path')
    if not isinstance(pts, list) or not 2 <= len(pts) <= 200:
        raise ValueError('Path requires 2–200 XYZ points')
    if any(not isinstance(p, list) or len(p) != 3 for p in pts):
        raise ValueError('Path requires XYZ triples')
    pts = [tuple(float(v) for v in p) for p in pts]
    if any(not math.isfinite(v) or abs(v) > 1e6 for p in pts for v in p):
        raise ValueError('Path coordinates must be finite and within ±1,000,000 mm')
    space=feature.get('path_space','local')
    if space not in ('local','world'):
        raise ValueError('Unknown path coordinate space')
    if space=='local' and (pts[0] != (0, 0, 0) or pts[1][:2] != (0, 0) or pts[1][2] == 0):
        raise ValueError('Start at [0,0,0], first segment along local Z')
    closed=feature.get('path_closed',False)
    if type(closed) is not bool or (closed and (space!='world' or len(pts)<3 or feature.get('curve','polyline')!='polyline')):
        raise ValueError('Closed path requires at least three world-space polyline vertices')
    if math.dist(pts[0],pts[-1])<1e-7 or any(math.dist(a,b)<1e-7 for a,b in zip(pts,pts[1:])):
        raise ValueError('Path requires distinct consecutive vertices and an implicit closing edge')
    kind = feature.get('curve', 'polyline')
    if kind not in ('polyline', 'spline') or (kind == 'spline' and len(pts) < 3):
        raise ValueError('Spline requires at least three points')
    return pts


def path_wire(plane, feature):
    pts = path_points(feature)
    if feature.get('path_space')=='world':
        world=[cq.Vector(*p) for p in pts]
        direction=(world[1]-world[0]).normalized()
        if (world[0]-plane.origin).Length>1e-6 or abs(abs(direction.dot(plane.zDir))-1)>1e-7:
            raise ValueError('3D sweep path must start at the profile origin with its first segment normal to the profile plane')
    else:
        world = [plane.toWorldCoords(p) for p in pts]
    if feature.get('curve') == 'spline':
        return cq.Edge.makeSpline(world, tangents=[world[1]-world[0], world[-1]-world[-2]])
    return cq.Wire.makePolygon(world, close=feature.get('path_closed',False))


def loft_solid(sections, profile, ruled=False):
    if not 2 <= len(sections) <= 12:
        raise ValueError('Loft requires 2–12 sections')
    if len({s['id'] for s in sections}) != len(sections):
        raise ValueError('Loft sections must be distinct')
    return cq.Solid.makeLoft([profile(s).val() for s in sections], ruled=bool(ruled))


def loft_to_point(sections, profile, point, ruled=False):
    """Terminate a closed, single-outer-wire loft at an actual OCCT vertex."""
    from OCP.BRepOffsetAPI import BRepOffsetAPI_ThruSections
    from .kernel import sketch_workplane
    if not 1<=len(sections)<=11 or len({s['id'] for s in sections})!=len(sections):
        raise ValueError('Point loft requires 1–11 distinct closed sections')
    apex=cq.Vector(*point)
    maker=BRepOffsetAPI_ThruSections(True,bool(ruled),1e-7)
    for section in sections:
        plane=sketch_workplane(section).plane
        if section.get('kind')=='regions':
            from .regions import validate_regions
            from .region_curves import wire
            rows=validate_regions(section)
            if len(rows)!=1:raise ValueError('Point loft requires one closed region per section')
            outer,holes=next(iter(rows.values()))
            if holes:raise ValueError('Point loft sections cannot contain inner loops')
            boundary=wire(outer if isinstance(outer,dict) else [list(p) for p in outer],plane)
        else:
            if section.get('holes'):raise ValueError('Point loft sections cannot contain inner loops')
            boundary=profile(section).val()
        if not isinstance(boundary,cq.Wire) or not boundary.IsClosed():
            raise ValueError('Point loft requires closed wire sections')
        if abs((apex-plane.origin).dot(plane.zDir))<=1e-7:
            raise ValueError('Loft point must be off the section planes')
        maker.AddWire(boundary.wrapped)
    maker.AddVertex(cq.Vertex.makeVertex(*apex.toTuple()).wrapped)
    try:
        maker.Build()
        if not maker.IsDone():raise ValueError('Cannot build loft to point')
        result=cq.Shape.cast(maker.Shape())
    except Exception as exc:
        raise ValueError('Cannot build loft to point; check section and point placement') from exc
    if not result.isValid() or len(result.Solids())!=1 or result.Volume()<=1e-9:
        raise ValueError('Point loft did not produce one valid solid')
    return result


def open_line(sketch):
    """Validate a native two-point open sketch without converting it to a face."""
    if sketch.get('kind')!='open_line':
        raise ValueError('Reinforcement requires an open-line sketch')
    points=sketch.get('points')
    if not isinstance(points,list) or len(points)!=2 or any(
        not isinstance(p,list) or len(p)!=2 or any(
            type(x) not in (float,int) or not math.isfinite(x) or abs(x)>1e6 for x in p)
        for p in points):
        raise ValueError('Open line requires two finite XY endpoints')
    if math.dist(*points)<1e-7:
        raise ValueError('Open-line endpoints must be distinct')
    return points
