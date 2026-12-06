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
