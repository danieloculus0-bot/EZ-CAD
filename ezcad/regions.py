"""Explicitly identified planar polygon regions for native extrusion."""
import math
import re
import cadquery as cq
from shapely.geometry import Polygon
from .sketch_validation import validate_polygon

def _loop(raw):
    if not isinstance(raw,list) or not 3<=len(raw)<=500:
        raise ValueError('Region loop requires 3–500 vertices')
    out=[]
    for p in raw:
        if not isinstance(p,list) or len(p)!=2 or any(type(x) not in (int,float) or not math.isfinite(x) or abs(x)>1e6 for x in p):
            raise ValueError('Region vertex requires finite XY dimensions')
        out.append(tuple(p))
    return out

def validate_regions(sketch):
    rows=sketch.get('regions')
    if not isinstance(rows,list) or not 1<=len(rows)<=32:
        raise ValueError('Sketch requires 1–32 closed regions')
    accepted={}
    polygons=[]
    curved=any(isinstance(r,dict) and (isinstance(r.get('outer'),dict) or (isinstance(r.get('holes',[]),list) and any(isinstance(h,dict) for h in r.get('holes',[])))) for r in rows)
    unit_solids=[]
    for row in rows:
        if not isinstance(row,dict):
            raise ValueError('Invalid region')
        key=row.get('id')
        if not isinstance(key,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',key) or key in accepted:
            raise ValueError('Region IDs must be unique and stable')
        outer=row.get('outer')
        holes=row.get('holes',[])
        if not isinstance(holes,list) or len(holes)>30:
            raise ValueError('Maximum 30 inner loops per region')
        if curved:
            from .region_curves import curved_solid
            solid=curved_solid(outer,holes,cq.Plane.named('XY'),1)
            for other in unit_solids:
                if (solid.intersect(other).Volume()>1e-8 if sketch.get('region_partition') else solid.distance(other)<=1e-7):
                    raise ValueError('Closed regions overlap or touch; split or repair them')
            unit_solids.append(solid)
            accepted[key]=(outer,holes)
            continue
        outer=_loop(outer)
        holes=[_loop(h) for h in holes]
        validate_polygon(outer,holes)
        material=Polygon(outer,holes)
        for p in polygons:
            if not material.disjoint(p) and (not sketch.get('region_partition') or material.intersection(p).area>1e-9):
                raise ValueError('Closed regions overlap or touch; split or repair them')
        polygons.append(material)
        accepted[key]=(outer,holes)
    return accepted

def selected_regions(sketch,ids):
    regions=validate_regions(sketch)
    if not isinstance(ids,list) or not ids or any(not isinstance(x,str) for x in ids) or len(set(ids))!=len(ids):
        raise ValueError('Select one or more distinct closed region IDs')
    if any(x not in regions for x in ids):
        raise ValueError('Selected region is missing; explicitly reselect the extrusion profiles')
    return [regions[x] for x in ids]

def extrude_regions(sketch,ids,distance,taper=0):
    if not math.isfinite(distance) or not distance:
        raise ValueError('Extrusion distance cannot be zero')
    if not math.isfinite(taper) or abs(taper)>=89:
        raise ValueError('Taper angle must be between -89 and 89 degrees')
    solids=[]
    for outer,holes in selected_regions(sketch,ids):
        from .kernel import sketch_workplane
        wp=sketch_workplane(sketch)
        if taper:
            # OCCT draft extrusion does not guarantee correct treatment of
            # inner wires. Reject those cases rather than silently filling holes.
            if holes:
                raise ValueError('Tapered regions with inner loops are not yet supported')
            from .region_curves import wire
            boundary=wire(outer if isinstance(outer,dict) else [list(p) for p in outer],wp.plane)
            try:
                solid=cq.Solid.extrudeLinear(boundary,[],wp.plane.zDir.multiply(distance),taper)
            except Exception as exc:
                raise ValueError('Taper collapses or invalidates the selected profile') from exc
            if any(solid.distance(other)<=1e-7 for other in solids):
                raise ValueError('Tapered regions must stay separated; merge adjacent profiles or reduce taper')
        elif isinstance(outer,dict) or any(isinstance(h,dict) for h in holes):
            from .region_curves import curved_solid
            solid=curved_solid(outer,holes,wp.plane,distance)
        else:
            wp=wp.polyline(outer).close()
            for hole in holes:
                wp=wp.polyline(hole).close()
            solid=wp.extrude(distance,combine=False).val()
        if not solid.isValid() or len(solid.Solids())!=1 or solid.Volume()<=1e-9:
            raise ValueError('Region extrusion did not produce one valid solid')
        solids.append(solid)
    if len(solids)==1:
        return solids[0]
    if sketch.get('region_partition'):
        result=solids[0].fuse(*solids[1:]).clean()
        if not result.isValid():
            raise ValueError('Selected adjacent regions cannot form valid solids')
        return result
    return cq.Compound.makeCompound(solids)
