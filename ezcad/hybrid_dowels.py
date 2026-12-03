"""Replayable loose dowels with matching blind sockets in both cut bodies."""
import math
import numpy as np


def dowel_cut(mesh, axis, offset, connectors):
    import cadquery as cq
    from .hybrid_cut import cut_parts
    from .hybrid_conversion import faceted_solid
    from .hybrid import cad_mesh
    if not isinstance(connectors, list) or not 1 <= len(connectors) <= 8:
        raise ValueError('Choose 1–8 dowel positions')
    halves = [faceted_solid(p) for p in cut_parts(mesh, axis, offset)]
    axes = [i for i in range(3) if i != axis]
    direction = np.eye(3)[axis]
    offset = float(offset)
    used, pins = [], []
    cursor = float(mesh.bounds[1, axes[0]])
    for spec in connectors:
        center = np.asarray(spec.get('center_mm'), dtype=float)
        diameter, depth, clearance = (float(spec[k]) for k in ('diameter_mm','depth_mm','clearance_mm'))
        if (center.shape != (2,) or not np.isfinite(center).all() or np.any(abs(center)>1e6)
                or not all(math.isfinite(x) for x in (diameter,depth,clearance))
                or not 0.01 <= diameter <= 1e5 or not 0.01 <= depth <= 1e5
                or not 0 <= clearance <= diameter/2):
            raise ValueError('Invalid dowel dimensions or position')
        radius = diameter/2
        socket_radius = radius + clearance/math.cos(math.pi/32)
        if any(np.linalg.norm(center-c) <= socket_radius+r for c,r in used):
            raise ValueError('Dowel sockets overlap')
        used.append((center,socket_radius))
        def prism(r, lo, hi):
            points = []
            for j in range(32):
                theta = 2*math.pi*j/32
                p = np.zeros(3)
                p[axis] = lo
                p[axes] = center+r*np.array([math.cos(theta),math.sin(theta)])
                points.append(cq.Vector(*p))
            wire = cq.Wire.makePolygon(points,close=True)
            return cq.Solid.extrudeLinear(wire,[],cq.Vector(*(direction*(hi-lo))))
        recess = depth+clearance
        epsilon = min(depth/4, .1)
        for i, (lo, hi, tool_lo, tool_hi) in enumerate([
                (offset-recess,offset,offset-recess,offset+epsilon),
                (offset,offset+recess,offset-epsilon,offset+recess)]):
            solid = halves[i]
            socket = prism(socket_radius,lo,hi)
            if not math.isclose(solid.intersect(socket).Volume(),socket.Volume(),rel_tol=1e-7,abs_tol=1e-7):
                raise ValueError('Dowel socket extends outside mating material')
            result = solid.cut(prism(socket_radius,tool_lo,tool_hi)).clean()
            if (not result.isValid() or len(result.Solids()) != 1 or
                    not math.isclose(solid.Volume()-result.Volume(),socket.Volume(),rel_tol=1e-7,abs_tol=1e-7)):
                raise ValueError('Dowel socket Boolean failed volume validation')
            halves[i] = result
        pin = prism(radius,offset-depth,offset+depth)
        if any(s.intersect(pin).Volume()>max(1e-7,pin.Volume()*1e-9) for s in halves):
            raise ValueError('Dowel intersects mating material')
        # Place loose printable pins alongside the original body, not inside
        # its sockets. All dimensions and relative cut geometry stay intact.
        gap = max(diameter,1.0)
        shift = np.zeros(3)
        shift[axes[0]] = cursor+gap+radius-center[0]
        cursor += gap+diameter
        pin = pin.translate(cq.Vector(*shift))
        pins.append(pin)
    parts = tuple(cad_mesh(s) for s in halves+pins)
    if any(not p.is_volume or len(p.faces)>250000 or np.any(abs(p.vertices)>1e6) for p in parts):
        raise ValueError('Dowel result is not a bounded closed mesh')
    return parts


def dowel_side(mesh, axis, offset, connectors, side, pin_index=None):
    if side not in ('negative','positive','dowel'):
        raise ValueError('Invalid dowel cut side')
    parts = dowel_cut(mesh,axis,offset,connectors)
    if side == 'dowel':
        if type(pin_index) is not int or not 0 <= pin_index < len(parts)-2:
            raise ValueError('Invalid dowel index')
        return parts[pin_index+2]
    return parts[int(side == 'positive')]
