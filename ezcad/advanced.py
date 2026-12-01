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
    if pts[0] != (0, 0, 0) or pts[1][:2] != (0, 0) or pts[1][2] == 0:
        raise ValueError('Start at [0,0,0], first segment along local Z')
    if pts[0] == pts[-1] or any(a == b for a, b in zip(pts, pts[1:])):
        raise ValueError('Path must be open with distinct consecutive points')
    kind = feature.get('curve', 'polyline')
    if kind not in ('polyline', 'spline') or (kind == 'spline' and len(pts) < 3):
        raise ValueError('Spline requires at least three points')
    return pts


def path_wire(plane, feature):
    pts = path_points(feature)
    world = [plane.toWorldCoords(p) for p in pts]
    if feature.get('curve') == 'spline':
        return cq.Edge.makeSpline(world, tangents=[world[1]-world[0], world[-1]-world[-2]])
    return cq.Wire.makePolygon(world, close=False)


def loft_solid(sections, profile, ruled=False):
    if not 2 <= len(sections) <= 12:
        raise ValueError('Loft requires 2–12 sections')
    if len({s['id'] for s in sections}) != len(sections):
        raise ValueError('Loft sections must be distinct')
    return cq.Solid.makeLoft([profile(s).val() for s in sections], ruled=bool(ruled))
