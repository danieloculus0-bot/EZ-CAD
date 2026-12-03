"""Source-replayed cut plugs and sockets; bounded exact faceted OCCT Booleans."""
import math
import numpy as np


def connected_cut(mesh, axis, offset, connectors):
    import cadquery as cq
    from .hybrid_cut import cut_parts
    from .hybrid_conversion import faceted_solid
    from .hybrid import cad_mesh
    if not isinstance(connectors, list) or not 1 <= len(connectors) <= 8:
        raise ValueError('Choose 1–8 plug positions')
    negative, positive = cut_parts(mesh, axis, offset)
    a, b = faceted_solid(negative), faceted_solid(positive)
    axes = [i for i in range(3) if i != axis]
    direction = np.eye(3)[axis]
    offset = float(offset)
    used = []
    for spec in connectors:
        center = np.asarray(spec.get('center_mm'), dtype=float)
        diameter, depth, clearance = (float(spec[k]) for k in ('diameter_mm','depth_mm','clearance_mm'))
        if (center.shape != (2,) or not np.isfinite(center).all() or np.any(abs(center)>1e6)
                or not all(math.isfinite(x) for x in (diameter,depth,clearance))
                or not 0.01 <= diameter <= 1e5 or not 0.01 <= depth <= 1e5
                or not 0 <= clearance <= diameter/2):
            raise ValueError('Invalid connector dimensions or position')
        sections = 32
        radius = diameter/2
        socket_radius = radius + clearance/math.cos(math.pi/sections)
        if any(np.linalg.norm(center-c) <= socket_radius+r for c,r in used):
            raise ValueError('Connector sockets overlap')
        used.append((center,socket_radius))
        embed = depth/4
        # Extend both tools through the seam by a finite overlap.
        def prism(r, lo, hi):
            pts=[]
            for j in range(sections):
                theta=2*math.pi*j/sections
                p=np.zeros(3)
                p[axis]=lo
                p[axes]=center+r*np.array([math.cos(theta),math.sin(theta)])
                pts.append(cq.Vector(*p))
            wire=cq.Wire.makePolygon(pts,close=True)
            return cq.Solid.extrudeLinear(wire, [], cq.Vector(*(direction*(hi-lo))))
        anchor=prism(radius,offset-embed,offset)
        recess=prism(socket_radius,offset,offset+depth+clearance)
        for solid, tool in ((a,anchor),(b,recess)):
            # Full containment proves the connector does not break through a wall.
            if not math.isclose(solid.intersect(tool).Volume(),tool.Volume(),rel_tol=1e-7,abs_tol=1e-7):
                raise ValueError('Connector extends outside the mating material; adjust position or size')
        pin=prism(radius,offset-embed,offset+depth)
        socket=prism(socket_radius,offset-embed,offset+depth+clearance)
        va,vb=a.Volume(),b.Volume()
        a=a.fuse(pin).clean()
        b=b.cut(socket).clean()
        if (not a.isValid() or not b.isValid() or len(a.Solids())!=1 or len(b.Solids())!=1
                or not math.isclose(a.Volume()-va,pin.Volume()-anchor.Volume(),rel_tol=1e-7,abs_tol=1e-7)
                or not math.isclose(vb-b.Volume(),recess.Volume(),rel_tol=1e-7,abs_tol=1e-7)):
            raise ValueError('Connector Boolean failed volume validation')
    if a.intersect(b).Volume()>max(1e-7,mesh.volume*1e-9):
        raise ValueError('Mating connector geometry intersects')
    parts=tuple(cad_mesh(s) for s in (a,b))
    if any(len(p.faces)>250000 or not p.is_volume for p in parts):
        raise ValueError('Connector result is not a bounded closed mesh')
    return parts
