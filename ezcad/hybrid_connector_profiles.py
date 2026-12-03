"""Deterministic polygon connector sections and ruled tapered tools."""
import math
import numpy as np

PROFILES = {'round': 32, 'triangle': 3, 'square': 4, 'hexagon': 6}


def profile(spec, *, allow_taper):
    name = spec.get('profile', 'round')
    if not isinstance(name, str) or name not in PROFILES:
        raise ValueError('Unknown connector profile')
    angle = float(spec.get('rotation_deg', 0))
    taper = float(spec.get('taper_deg', 0))
    if not math.isfinite(angle) or not -360 <= angle <= 360:
        raise ValueError('Invalid connector rotation')
    if not math.isfinite(taper) or not 0 <= taper <= 30 or (taper and not allow_taper):
        raise ValueError('Taper must be 0–30 degrees and is supported on plugs only')
    return PROFILES[name], math.radians(angle), math.tan(math.radians(taper))


def section_tool(axis, center, sections, rotation, radius, lo, hi, *, slope=0., seam=0.):
    import cadquery as cq
    axes = [i for i in range(3) if i != axis]
    direction = np.eye(3)[axis]
    def wire(z):
        r = radius - slope*(z-seam)
        if not math.isfinite(r) or r < .005:
            raise ValueError('Taper collapses connector tip; reduce taper or depth')
        points = []
        for j in range(sections):
            theta = 2*math.pi*j/sections + rotation
            p = np.zeros(3)
            p[axis] = z
            p[axes] = center+r*np.array([math.cos(theta),math.sin(theta)])
            points.append(cq.Vector(*p))
        return cq.Wire.makePolygon(points,close=True)
    base = wire(lo)
    if slope == 0:
        return cq.Solid.extrudeLinear(base, [], cq.Vector(*(direction*(hi-lo))))
    solid = cq.Solid.makeLoft([base, wire(hi)], ruled=True)
    if not solid.isValid() or len(solid.Solids()) != 1:
        raise ValueError('Invalid tapered connector solid')
    return solid
