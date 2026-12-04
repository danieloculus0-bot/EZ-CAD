"""Exact modeling operations; reusable feature tools and explicit selection references."""
import math
import cadquery as cq

def val(v):
    v=float(v)
    if not math.isfinite(v) or abs(v)>1e6: raise ValueError('Invalid dimension')
    return v

def pos(v):
    v=val(v)
    if v<=0: raise ValueError('Dimension must be positive')
    return v

def axis(a):
    return {'X':(1,0,0),'Y':(0,1,0),'Z':(0,0,1)}[a]

def hole_tool(f):
    plane=cq.Plane.named(f.get('plane','XY'))
    origin=plane.toWorldCoords((val(f['x']),val(f['y']),val(f['offset'])))
    direction=plane.zDir.multiply(-1)
    r=pos(f['diameter'])/2; depth=pos(f['depth'])
    tool=cq.Solid.makeCylinder(r,depth,origin,direction)
    kind=f.get('hole_kind','plain')
    if kind=='counterbore':
        R=pos(f['head_diameter'])/2; h=pos(f['head_depth'])
        if R<=r or h>=depth: raise ValueError('Counterbore must be wider and shallower than hole')
        tool=tool.fuse(cq.Solid.makeCylinder(R,h,origin,direction)).clean()
    elif kind=='countersink':
        R=pos(f['head_diameter'])/2; angle=pos(f['included_angle'])
        if R<=r or angle>=180: raise ValueError('Invalid countersink diameter or angle')
        h=(R-r)/math.tan(math.radians(angle/2))
        if h>=depth: raise ValueError('Countersink deeper than hole')
        tool=tool.fuse(cq.Solid.makeCone(R,r,h,origin,direction)).clean()
    elif kind=='tapped':
        pitch=pos(f['pitch'])
        if pitch>=2*r: raise ValueError('Thread pitch exceeds drill diameter')
        if pos(f['major_diameter'])<=2*r: raise ValueError('Major diameter must exceed drill diameter')
    elif kind!='plain': raise ValueError('Unsupported hole type')
    return tool

def copies(f,tool):
    t=f['type']; a=axis(f.get('axis','X'))
    if t=='mirror':
        return [tool.mirror(a,tuple(v*val(f.get('offset',0)) for v in a))]
    count=val(f['count'])
    if not count.is_integer() or not 2<=count<=100: raise ValueError('Pattern count must be integer 2–100')
    n=int(count)
    if t=='linear_pattern':
        spacing=val(f['spacing'])
        if spacing==0: raise ValueError('Spacing cannot be zero')
        return [tool.translate(tuple(v*spacing*i for v in a)) for i in range(1,n)]
    angle=val(f['angle'])
    if not 0<abs(angle)<=360: raise ValueError('Pattern angle must be within ±360°')
    step=angle/(n if abs(angle)==360 else n-1)
    return [tool.rotate((0,0,0),a,step*i) for i in range(1,n)]

def combine(shape,tool,operation):
    if operation=='cut':
        if shape is None: raise ValueError('Cut requires existing solid')
        result=shape.cut(tool).clean()
        if shape.Volume()-result.Volume()<1e-9: raise ValueError('Cut does not intersect solid')
        return result
    if operation=='new_body':
        return tool if shape is None else cq.Compound.makeCompound(shape.Solids()+tool.Solids())
    if operation!='join': raise ValueError('Invalid operation')
    return tool if shape is None else shape.fuse(tool).clean()

def targeted_cut(shape, tool, source):
    """Select a body by exact positive-volume overlap with its additive origin.
    Never select by solid index, centroid proximity, or enumeration order.
    """
    if shape is None:
        raise ValueError('Targeted cut requires an existing solid')
    bodies=shape.Solids()
    matches=[i for i,b in enumerate(bodies) if b.intersect(source).Volume()>1e-7]
    if len(matches)!=1:
        raise ValueError('Body target is missing or ambiguous; restore or reselect its additive feature')
    i=matches[0]
    cut=combine(bodies[i],tool,'cut')
    remaining=[b for j,b in enumerate(bodies) if j!=i]+cut.Solids()
    if not cut.Solids():
        raise ValueError('Targeted cut would remove the complete target body')
    return remaining[0] if len(remaining)==1 else cq.Compound.makeCompound(remaining)


def reference(obj):
    measure=obj.Length() if isinstance(obj,cq.Edge) else obj.Area()
    return {'kind':obj.geomType(),'center':list(obj.Center().toTuple()),'measure':measure}

def resolve(objects,ref):
    if not isinstance(ref,dict): raise ValueError('Invalid selection reference')
    matches=[]
    for o in objects:
        r=reference(o)
        if r['kind']==ref['kind'] and abs(r['measure']-float(ref['measure']))<1e-5 and math.dist(r['center'],ref['center'])<1e-5:
            matches.append(o)
    if len(matches)!=1: raise ValueError('Selected geometry changed or is ambiguous; reselect')
    return matches[0]

def sheet_dimensions(f):
    t=pos(f['thickness']); r=pos(f['radius']); w=pos(f['width']); a=pos(f['base']); b=pos(f['flange']); k=val(f['k_factor'])
    if not 0<=k<=1: raise ValueError('K factor must be 0–1')
    return t,r,w,a,b,k

def sheet_solid(f):
    t,r,w,a,b,k=sheet_dimensions(f); R=r+t; q=math.sqrt(.5)
    return (cq.Workplane('XZ').moveTo(-a,0).lineTo(0,0)
        .threePointArc((R*q,R*(1-q)),(R,R)).lineTo(R,R+b).lineTo(r,R+b).lineTo(r,R)
        .threePointArc((r*q,R-r*q),(0,t)).lineTo(-a,t).close().extrude(w).val())

def sheet_flat(f):
    t,r,w,a,b,k=sheet_dimensions(f)
    return cq.Workplane('XY').rect(a+b+math.pi/2*(r+k*t),w)

def component_solid(f,rebuild):
    doc=f['document']
    if any(x.get('type')=='component' for x in doc.get('features',[])): raise ValueError('Nested assemblies not supported')
    s=rebuild(doc)
    if s is None: raise ValueError('Empty component')
    for a,key in [('X','rx'),('Y','ry'),('Z','rz')]:
        s=s.rotate((0,0,0),axis(a),val(f.get(key,0)))
    return s.translate(tuple(val(f.get(k,0)) for k in ('tx','ty','tz')))

def body_boolean(shape, source, tool, operation):
    """Resolve still-independent bodies by exact OCCT identity, not overlap."""
    if shape is None or operation not in ('union','cut','intersection'):
        raise ValueError('Invalid body Boolean')
    bodies=shape.Solids()
    def find(original):
        original=original.Solids()
        if len(original)!=1:raise ValueError('Boolean operand must be a single solid')
        matches=[i for i,b in enumerate(bodies) if b.isSame(original[0])]
        if len(matches)!=1:raise ValueError('Boolean body identity changed; select an independent body')
        return matches[0]
    i,j=find(source),find(tool)
    if i==j:raise ValueError('Boolean operands must be distinct bodies')
    a,b=bodies[i],bodies[j]
    result={'union':a.fuse,'cut':a.cut,'intersection':a.intersect}[operation](b).clean()
    if not result.isValid() or not result.Solids() or result.Volume()<=1e-9:
        raise ValueError('Boolean produced no valid solid')
    if operation=='cut' and a.Volume()-result.Volume()<1e-9:
        raise ValueError('Boolean cut does not intersect target')
    remaining=[v for index,v in enumerate(bodies) if index not in (i,j)]+result.Solids()
    return (remaining[0] if len(remaining)==1 else cq.Compound.makeCompound(remaining)),result
