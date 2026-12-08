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

def pattern_geometry_axis(obj):
    """Extract an exact line or cylinder axis, with deterministic sign."""
    if isinstance(obj,cq.Edge) and obj.geomType()=='LINE':
        origin=obj.Center()
        direction=obj.endPoint()-obj.startPoint()
    elif isinstance(obj,cq.Face) and obj.geomType()=='CYLINDER':
        from OCP.BRepAdaptor import BRepAdaptor_Surface
        ax=BRepAdaptor_Surface(obj.wrapped).Cylinder().Axis()
        p,d=ax.Location(),ax.Direction()
        origin=cq.Vector(p.X(),p.Y(),p.Z())
        direction=cq.Vector(d.X(),d.Y(),d.Z())
    else:
        raise ValueError('Pattern axis requires a straight edge or cylindrical face')
    if direction.Length<1e-9:raise ValueError('Degenerate pattern axis')
    direction=direction.normalized()
    v=direction.toTuple()
    # Stable sign even if OCCT reverses edge orientation.
    if next(x for x in v if abs(x)>1e-8)<0:direction=direction.multiply(-1)
    return {'origin':list(origin.toTuple()),'direction':list(direction.toTuple())}


def copies(f,tool,construction_axes=None,geometry_axes=None):
    t=f['type']; axes=construction_axes or {}
    def reference(which,default):
        key=f.get(which+'_ref')
        if f.get(which+'_geometry') is not None:
            if key:raise ValueError('Choose one pattern axis reference')
            if which not in (geometry_axes or {}):raise ValueError('Pattern geometry axis is missing; reselect it')
            row=geometry_axes[which]
            return tuple(row['origin']),tuple(row['direction'])
        if not key:return (0,0,0),axis(f.get(which,default))
        if not isinstance(key,str) or key not in axes:
            raise ValueError('Pattern axis must identify an earlier active construction axis; restore or reselect it')
        row=axes[key]
        return tuple(row['origin']),tuple(row['direction'])
    origin,a=reference('axis','X')
    if t=='mirror':
        if f.get('axis_ref') or f.get('axis_geometry'):raise ValueError('Mirror requires a principal plane')
        return [tool.mirror(a,tuple(v*val(f.get('offset',0)) for v in a))]
    count=val(f['count'])
    if not count.is_integer() or not 2<=count<=100: raise ValueError('Pattern count must be integer 2–100')
    n=int(count)
    if t=='linear_pattern':
        spacing=val(f['spacing'])
        if spacing==0: raise ValueError('Spacing cannot be zero')
        if not f.get('second_direction'):
            return [tool.translate(tuple(v*spacing*i for v in a)) for i in range(1,n)]
        _,b=reference('second_axis','Y')
        if abs(sum(x*y for x,y in zip(a,b)))>1-1e-9:raise ValueError('Rectangular pattern directions must be distinct (not parallel)')
        count2=val(f['second_count']);spacing2=val(f['second_spacing'])
        if not count2.is_integer() or not 2<=count2<=100 or spacing2==0:
            raise ValueError('Second direction requires 2–100 instances and nonzero spacing')
        if n*int(count2)>100:raise ValueError('Maximum 100 rectangular pattern instances')
        return [tool.translate(tuple(a[k]*spacing*i+b[k]*spacing2*j for k in range(3)))
                for j in range(int(count2)) for i in range(n) if i or j]
    angle=val(f['angle'])
    if not 0<abs(angle)<=360: raise ValueError('Pattern angle must be within ±360°')
    step=angle/(n if abs(angle)==360 else n-1)
    end=tuple(origin[i]+a[i] for i in range(3))
    return [tool.rotate(origin,end,step*i) for i in range(1,n)]

def combine(shape,tool,operation):
    if operation=='cut':
        if shape is None: raise ValueError('Cut requires existing solid')
        result=shape.cut(tool).clean()
        if shape.Volume()-result.Volume()<1e-9: raise ValueError('Cut does not intersect solid')
        return result
    if operation=='intersect':
        if shape is None:raise ValueError('Intersect requires an existing solid')
        result=shape.intersect(tool).clean()
        if not result.isValid() or not result.Solids() or result.Volume()<=1e-9:
            raise ValueError('Intersect requires positive-volume overlap')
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

def split_body(shape, plane):
    """Exact B-rep plane split of one native solid; conserve material."""
    if shape is None or len(shape.Solids())!=1:
        raise ValueError('Split Body currently requires exactly one solid')
    from itertools import product
    from .topology import _bounds
    lo,hi=_bounds(shape)
    local=[plane.toLocalCoords(cq.Vector(*v)) for v in product(*zip(lo,hi))]
    span=2*(max(max(abs(v.x),abs(v.y)) for v in local)+1)
    cutter=cq.Face.makePlane(span,span,plane.origin,plane.zDir)
    result=shape.split(cutter)
    solids=result.Solids()
    if len(solids)<2 or not result.isValid() or any(s.Volume()<=1e-9 for s in solids):
        raise ValueError('Construction plane must split the solid into valid pieces')
    if not math.isclose(sum(s.Volume() for s in solids),shape.Volume(),rel_tol=1e-8,abs_tol=1e-6):
        raise ValueError('Split failed material conservation')
    return cq.Compound.makeCompound(solids)

def press_pull(shape,face,distance,offset_only=False):
    """Move a planar face of a single prismatic solid along its outward normal.

    Signed offset is exact only when adjacent faces are planar and normal to
    the selected face. Press Pull uses the same validated local prism operation.
    Other surface treatments must use a future general offset kernel.
    """
    d=val(distance)
    if not d:raise ValueError('Face movement cannot be zero')
    if shape is None or len(shape.Solids())!=1 or face.geomType()!='PLANE':
        raise ValueError('Face movement requires one solid and a planar face')
    n=face.normalAt()
    adjacent=[f for f in shape.Faces() if not f.isSame(face) and any(e.isSame(a) for e in face.Edges() for a in f.Edges())]
    if not adjacent or any(f.geomType()!='PLANE' or abs(f.normalAt().dot(n))>1e-7 for f in adjacent):
        raise ValueError('Face movement requires perpendicular planar adjacent faces')
    tool=cq.Solid.extrudeLinear(face.outerWire(),face.innerWires(),n.multiply(d))
    result=(shape.fuse(tool) if d>0 else shape.cut(tool)).clean()
    if not result.isValid() or len(result.Solids())!=1:
        raise ValueError('Face movement must retain one valid solid')
    expected=shape.Volume()+d*face.Area()
    if expected<=1e-9 or not math.isclose(result.Volume(),expected,rel_tol=1e-8,abs_tol=1e-6):
        raise ValueError('Face movement intersects or extends beyond available material')
    return result

def reinforcement(shape, plane, feature):
    """Finite-width straight rib or multi-segment web on a construction plane."""
    if shape is None or len(shape.Solids())!=1:raise ValueError('Reinforcement requires one existing solid')
    segments=feature.get('segments',[])
    n=len(segments)
    if not 1<=n<=50 or feature['type']=='rib' and n!=1:
        raise ValueError('Rib requires one segment; Web requires 1–50 segments')
    thickness=pos(feature['thickness']);depth=val(feature['distance'])
    if not depth:raise ValueError('Reinforcement depth cannot be zero')
    strips=[]
    for a,b in segments:
        if len(a)!=2 or len(b)!=2:raise ValueError('Expected two local XY endpoints')
        a,b=tuple(map(val,a)),tuple(map(val,b))
        dx,dy=b[0]-a[0],b[1]-a[1];l=math.hypot(dx,dy)
        if l<1e-7:raise ValueError('Reinforcement segment is degenerate')
        u,v=-dy*thickness/(2*l),dx*thickness/(2*l)
        strip=cq.Workplane(plane).polyline([(a[0]+u,a[1]+v),(b[0]+u,b[1]+v),
            (b[0]-u,b[1]-v),(a[0]-u,a[1]-v)]).close().extrude(depth,combine=False).val()
        strips.append(strip)
    result=shape.fuse(*strips).clean()
    if not result.isValid() or len(result.Solids())!=1 or result.Volume()<=shape.Volume()+1e-7:
        raise ValueError('Reinforcement must add material connected to the existing body')
    return result

def planar_emboss(shape, wp, distance, mode):
    """Exact raised/recessed planar profile; reject detached or partial engraving."""
    if shape is None or len(shape.Solids())!=1:raise ValueError('Emboss requires one existing solid')
    if mode not in ('raise','recess'):raise ValueError('Invalid emboss mode')
    tool=wp.extrude(pos(distance)*(1 if mode=='raise' else -1),combine=False).val()
    result=(shape.fuse(tool) if mode=='raise' else shape.cut(tool)).clean()
    expected=shape.Volume()+(1 if mode=='raise' else -1)*tool.Volume()
    if expected<=1e-9 or not result.isValid() or len(result.Solids())!=1 or not math.isclose(result.Volume(),expected,rel_tol=1e-8,abs_tol=1e-6):
        raise ValueError('Emboss profile must add or remove its complete volume on the selected planar face')
    return result

def boundary_fill(shape, source, tool, seed):
    """Select one exact bounded cell of two independent solid tools."""
    from OCP.BRepClass3d import BRepClass3d_SolidClassifier
    from OCP.TopAbs import TopAbs_IN
    from OCP.gp import gp_Pnt
    if shape is None or len(seed)!=3:raise ValueError('Boundary Fill requires two solids and an interior XYZ point')
    bodies=shape.Solids()
    def find(original):
        solids=original.Solids()
        if len(solids)!=1:raise ValueError('Boundary Fill requires single-solid operands')
        matches=[i for i,b in enumerate(bodies) if b.isSame(solids[0])]
        if len(matches)!=1:raise ValueError('Boundary Fill operand changed; select an independent body')
        return matches[0]
    i,j=find(source),find(tool)
    if i==j:raise ValueError('Boundary Fill requires distinct bodies')
    a,b=bodies[i],bodies[j]
    cells=[s for region in (a.cut(b),a.intersect(b),b.cut(a)) for s in region.Solids() if s.Volume()>1e-9]
    point=gp_Pnt(*map(val,seed))
    matches=[s for s in cells if BRepClass3d_SolidClassifier(s.wrapped,point,1e-7).State()==TopAbs_IN]
    if len(matches)!=1:raise ValueError('Select a point strictly inside one bounded cell')
    result=matches[0]
    if not result.isValid():raise ValueError('Invalid bounded cell')
    remaining=[s for n,s in enumerate(bodies) if n not in (i,j)]+[result]
    return (remaining[0] if len(remaining)==1 else cq.Compound.makeCompound(remaining)),result

def tangent_edge_groups(shape, edges, station_axes=None):
    """Native OCCT tangent contours; indices are transient picker receipts."""
    from OCP.BRepFilletAPI import BRepFilletAPI_MakeFillet
    if len(edges)>160 or len(shape.Solids())!=1:return []
    groups=[]
    visited=set()
    for i,edge in enumerate(edges):
        if i in visited:continue
        try:
            maker=BRepFilletAPI_MakeFillet(shape.wrapped)
            maker.Add(edge.wrapped)
            contour=maker.Contour(edge.wrapped)
            if contour<=0:continue
            members=[maker.Edge(contour,j) for j in range(1,maker.NbEdges(contour)+1)]
            indices=[k for k,e in enumerate(edges) if any(e.wrapped.IsSame(m) for m in members)]
            if i in indices and len(indices)>1:
                groups.append(indices)
                visited.update(indices)
            elif station_axes is not None and indices==[i] and edge.geomType()=='LINE':
                first,last=maker.FirstVertex(contour),maker.LastVertex(contour)
                if not first.IsNull() and not last.IsNull():
                    from OCP.BRep import BRep_Tool
                    a,b=BRep_Tool.Pnt_s(first),BRep_Tool.Pnt_s(last)
                    station_axes[i]=[[a.X(),a.Y(),a.Z()],[b.X(),b.Y(),b.Z()]]
        except Exception:
            # Unavailable contour does not prevent ordinary edge selection.
            continue
    return groups


def variable_fillet(shape, edge, radius, end_radius, flip=False, stations=None):
    """Linear radius evolution on one straight native edge."""
    from OCP.BRepFilletAPI import BRepFilletAPI_MakeFillet
    if shape is None or len(shape.Solids())!=1 or edge.geomType()!='LINE':
        raise ValueError('Variable fillet requires one solid and one straight edge')
    r1,r2=pos(radius),pos(end_radius)
    maker=BRepFilletAPI_MakeFillet(shape.wrapped)
    if stations is None or stations==[]:
        if flip:r1,r2=r2,r1
        maker.Add(r1,r2,edge.wrapped)
    else:
        from OCP.TColgp import TColgp_Array1OfPnt2d
        from OCP.gp import gp_Pnt2d
        if not isinstance(stations,list) or len(stations)>16:
            raise ValueError('Variable fillet permits up to 16 intermediate radius stations')
        values=[(0.,r1)]
        for row in stations:
            if not isinstance(row,dict):raise ValueError('Invalid fillet radius station')
            u,r=val(row.get('position',-1)),pos(row.get('radius',0))
            if not values[-1][0]<u<1:raise ValueError('Fillet stations must be strictly increasing between 0 and 1')
            values.append((u,r))
        values.append((1.,r2))
        if flip:values=[(1-u,r) for u,r in reversed(values)]
        law=TColgp_Array1OfPnt2d(1,len(values))
        for i,(u,r) in enumerate(values,1):law.SetValue(i,gp_Pnt2d(u,r))
        maker.Add(law,edge.wrapped)
    maker.Build()
    if not maker.IsDone():raise ValueError('Variable-radius fillet failed')
    result=cq.Shape.cast(maker.Shape())
    if not result.isValid() or len(result.Solids())!=1 or result.Volume()>=shape.Volume():
        raise ValueError('Invalid variable-radius fillet')
    return result

def move_copy(shape, feature):
    """Rigid placement of the current native result, without tessellation.

    Copy is deliberately restricted to a single input solid and a strictly
    disjoint destination. Neither overlapping nor touching copies are silently
    fused, and multibody copies never guess which body the user meant.
    """
    import math
    import cadquery as cq
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    if shape is None or not shape.Solids():
        raise ValueError('Move/Copy requires native solid geometry')
    operation=feature.get('action','move')
    pivot=feature.get('pivot','origin')
    if operation not in ('move','copy') or pivot not in ('origin','center'):
        raise ValueError('Invalid Move/Copy operation or pivot')
    def number(key):
        v=float(feature.get(key,0))
        if not math.isfinite(v) or abs(v)>1e6:
            raise ValueError('Invalid Move/Copy dimension: '+key)
        return v
    origin=shape.Center() if pivot=='center' else cq.Vector(0,0,0)
    result=shape
    # Fixed world axes, X then Y then Z, then world translation.
    for key,axis in zip(('rx','ry','rz'),((1,0,0),(0,1,0),(0,0,1))):
        a=number(key)%360
        if a:
            result=result.rotate(origin,origin+cq.Vector(*axis),a)
    result=result.translate(cq.Vector(*(number(key) for key in ('tx','ty','tz'))))
    if not result.isValid() or len(result.Solids())!=len(shape.Solids()):
        raise ValueError('Invalid rigid transformation')
    if operation=='move':
        return result
    if len(shape.Solids())!=1:
        raise ValueError('Copy requires exactly one input solid; use a body-specific workflow for multibody parts')
    separation=BRepExtrema_DistShapeShape(shape.wrapped,result.wrapped)
    separation.Perform()
    if not separation.IsDone() or separation.Value()<=1e-6 or separation.InnerSolution():
        raise ValueError('Copy must be separated from its source; overlapping or touching solids are not copied')
    # Containment is rejected even if the nearest boundary is separated.
    if shape.intersect(result).Volume()>1e-9:
        raise ValueError('Copy overlaps its source')
    return cq.Compound.makeCompound([shape,result])

def extrusion_extent(plane, feature, shape=None, context=None):
    """Resolve a signed prism distance, rear translation and taper.

    The plane is the actual profile workplane, not a global XY assumption.
    Keep all termination validation identical for single and multiple regions.
    """
    mode=feature.get('extent','one_side')
    taper=val(feature.get('taper',0))
    if abs(taper)>=89:raise ValueError('Taper angle must be between -89 and 89 degrees')
    if taper and mode!='one_side':
        raise ValueError('Taper currently supports one-sided distance only')
    if mode=='one_side':
        d=val(feature['distance'])
        if d==0:raise ValueError('Extrusion distance cannot be zero')
        return d,0,taper
    if mode in ('through_all','to_face'):
        if shape is None:raise ValueError('Termination requires existing native solid geometry')
        if mode=='through_all':
            if feature.get('operation')!='cut':raise ValueError('Through All currently supports cuts only')
            from itertools import product
            from .topology import _bounds
            lo,hi=_bounds(shape)
            normal=plane.zDir
            direction=feature.get('direction','forward')
            if direction not in ('forward','reverse','both'):raise ValueError('Unknown Through All direction')
            values=[(cq.Vector(*xyz)-plane.origin).dot(normal) for xyz in product(*zip(lo,hi))]
            margin=1.0
            front=max(0,max(values)+margin)
            back=max(0,-min(values)+margin)
            if direction=='forward':return pos(front),0,0
            if direction=='reverse':return -pos(back),0,0
            return pos(front+back),back,0
        from .topology import resolve_persistent
        face=resolve_persistent(shape.Faces(),feature.get('termination_face'),context)
        if face.geomType()!='PLANE' or abs(abs(face.normalAt().dot(plane.zDir))-1)>1e-7:
            raise ValueError('To Face requires a planar face parallel to the sketch')
        d=(face.Center()-plane.origin).dot(plane.zDir)
        if abs(d)<1e-6:raise ValueError('Termination face lies on the sketch plane')
        # Planar extension only, not arbitrary curved-face trimming.
        return val(d),0,0
    if mode=='symmetric':
        d=pos(feature['distance'])
        back=d/2
    elif mode=='two_sided':
        front=pos(feature['distance'])
        back=pos(feature['back_distance'])
        d=pos(front+back)
    else:
        raise ValueError('Unknown extrusion extent')
    return d,back,0

def extrusion_solid(wp, feature, shape=None, context=None):
    """Build one exact prism, preserving legacy signed depth semantics."""
    distance,back,taper=extrusion_extent(wp.plane,feature,shape,context)
    solid=wp.extrude(distance,combine=False,taper=taper).val()
    return solid.translate(wp.plane.zDir.multiply(-back)) if back else solid


def unequal_chamfer(shape, edge, face, size, second):
    """Exact two-distance chamfer with explicit adjacent planar reference face."""
    from OCP.BRepFilletAPI import BRepFilletAPI_MakeChamfer
    if edge.geomType()!='LINE' or face.geomType()!='PLANE':
        raise ValueError('Two-distance chamfer requires a straight edge and planar reference face')
    adjacent=[f for f in shape.Faces() if any(e.isSame(edge) for e in f.Edges())]
    if len(adjacent)!=2 or any(f.geomType()!='PLANE' for f in adjacent) or not any(f.isSame(face) for f in adjacent):
        raise ValueError('Select one of the two adjacent planar faces for the chamfer')
    maker=BRepFilletAPI_MakeChamfer(shape.wrapped)
    maker.Add(pos(size),pos(second),edge.wrapped,face.wrapped)
    maker.Build()
    if not maker.IsDone():raise ValueError('Two-distance chamfer could not be built')
    result=cq.Shape.cast(maker.Shape())
    if not result.isValid():raise ValueError('Two-distance chamfer produced invalid geometry')
    return result


def grouped_fillet(shape, assignments):
    """Apply independent constant radii in one OCCT operation on input edges."""
    from OCP.BRepFilletAPI import BRepFilletAPI_MakeFillet
    if len(shape.Solids())!=1 or not 1<=len(assignments)<=100:
        raise ValueError('Independent radii require one solid and 1 to 100 edges')
    maker=BRepFilletAPI_MakeFillet(shape.wrapped)
    seen=[]
    for edge,radius in assignments:
        if any(edge.isSame(other) for other in seen):
            raise ValueError('Duplicate fillet edge')
        seen.append(edge)
        maker.Add(pos(radius),edge.wrapped)
    # OCCT propagates tangent contours. Reject conflicting radii on a
    # shared contour rather than silently applying the last radius.
    contours={}
    for edge,radius in assignments:
        contour=maker.Contour(edge.wrapped)
        if contour<=0:
            raise ValueError('Unable to resolve fillet contour')
        radius=pos(radius)
        if contour in contours and abs(contours[contour]-radius)>1e-9:
            raise ValueError('Tangent-connected edges require the same radius')
        contours[contour]=radius
    maker.Build()
    if not maker.IsDone():
        raise ValueError('Independent-radius fillet failed')
    result=cq.Shape.cast(maker.Shape())
    if not result.isValid() or len(result.Solids())!=1 or not 0<result.Volume()<shape.Volume():
        raise ValueError('Independent-radius fillet produced invalid geometry')
    return result


def grouped_fillet(shape, assignments):
    """Apply individually specified constant radii in one native OCCT operation.

    A tangent contour is indivisible: different radii on the same contour are
    rejected instead of letting the last assignment silently replace another.
    """
    from OCP.BRepFilletAPI import BRepFilletAPI_MakeFillet
    if not 1<=len(assignments)<=100:
        raise ValueError('Select 1–100 edges for individual radii')
    maker=BRepFilletAPI_MakeFillet(shape.wrapped)
    seen=[]
    for edge,radius in assignments:
        radius=pos(radius)
        if any(edge.isSame(previous) for previous in seen):
            raise ValueError('Individual fillet edges must be distinct')
        seen.append(edge)
        if maker.Contour(edge.wrapped):
            raise ValueError('Selected edges share a tangent contour; select one edge per contour')
        maker.Add(radius,edge.wrapped)
        if not maker.Contour(edge.wrapped):
            raise ValueError('Selected edge cannot form a fillet contour')
    maker.Build()
    if not maker.IsDone():raise ValueError('Individual-radius fillet failed; reduce radii or change edge selection')
    result=cq.Shape.cast(maker.Shape())
    if not result.isValid() or len(result.Solids())!=len(shape.Solids()) or result.Volume()<=1e-9:
        raise ValueError('Individual-radius fillet produced invalid solid geometry')
    return result
