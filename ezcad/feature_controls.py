"""Explicit extent, axis, sweep and chamfer controls for native solids."""
import math
import itertools
import cadquery as cq
from .modeling import resolve, reference

def finite(x):
    x=float(x)
    if not math.isfinite(x) or abs(x)>1e6:raise ValueError('Invalid dimension')
    return x

def positive(x):
    x=finite(x)
    if x<=0:raise ValueError('Distance must be positive')
    return x

def extrusion(wp,f,shape):
    direction=f.get('direction','legacy')
    if direction=='legacy':
        d=finite(f['distance'])
        if not d:raise ValueError('Extrusion distance cannot be zero')
        return wp.extrude(d,combine=False).val()
    if direction not in ('forward','reverse','symmetric','two_sides'):raise ValueError('Invalid extrusion direction')
    extent=f.get('extent','distance')
    if extent=='through_all':
        if shape is None or f.get('operation')!='cut':raise ValueError('Through All requires an existing solid and Cut')
        if direction=='two_sides':raise ValueError('Through All uses forward, reverse or symmetric direction')
        b=shape.BoundingBox()
        z=[wp.plane.toLocalCoords(cq.Vector(*p)).z for p in itertools.product((b.xmin,b.xmax),(b.ymin,b.ymax),(b.zmin,b.zmax))]
        margin=max(1.,(max(z)-min(z))*.01)
        d=max(0.,max(z))+margin if direction=='forward' else max(0.,-min(z))+margin
        if direction=='symmetric':d=2*(max(abs(x) for x in z)+margin)
    elif extent=='distance':d=positive(f['distance'])
    else:raise ValueError('Unsupported extrusion extent')
    if direction=='forward':return wp.extrude(d,combine=False).val()
    if direction=='reverse':return wp.extrude(-d,combine=False).val()
    if direction=='symmetric':return wp.extrude(d/2,both=True,combine=False).val()
    second=positive(f['distance2'])
    return wp.extrude(d,combine=False).val().fuse(wp.extrude(-second,combine=False).val()).clean()

def revolution(wp,s,f):
    angle=positive(f['angle'])
    if angle>360:raise ValueError('Revolution angle cannot exceed 360 degrees')
    if s['kind'] in ('rectangle','circle','ellipse','slot'):
        wp=wp.center(-finite(s['x']),-finite(s['y']))
    axis=f.get('axis_mode','y')
    if axis=='x':a,b=(0,0),(1,0)
    elif axis=='y':a,b=(0,0),(0,1)
    elif axis=='construction':
        lines=s.get('construction',[]);i=f.get('axis_index',0)
        if type(i) is not int or not 0<=i<len(lines):raise ValueError('Select a construction line on the source sketch')
        a,b=lines[i]['a'],lines[i]['b']
    elif axis=='custom':a,b=f['axis_start'],f['axis_end']
    else:raise ValueError('Unsupported revolution axis')
    if len(a)!=2 or len(b)!=2:raise ValueError('Revolution axis requires two sketch XY points')
    a,b=tuple(map(finite,a)),tuple(map(finite,b))
    if math.dist(a,b)<1e-7:raise ValueError('Revolution axis has zero length')
    direction=f.get('direction','forward')
    if direction=='reverse':a,b=b,a
    elif direction not in ('forward','symmetric'):raise ValueError('Invalid revolution direction')
    result=wp.revolve(angle,a,b,combine=False).val()
    if direction=='symmetric' and angle<360:
        result=result.rotate(wp.plane.toWorldCoords(a),wp.plane.toWorldCoords(b),-angle/2)
    return result

def chamfer(shape,edges,f):
    from OCP.BRepFilletAPI import BRepFilletAPI_MakeChamfer
    from OCP.TopExp import TopExp
    from OCP.TopAbs import TopAbs_EDGE,TopAbs_FACE
    from OCP.TopTools import TopTools_IndexedDataMapOfShapeListOfShape
    from OCP.TopoDS import TopoDS
    mode=f.get('chamfer_mode','equal');d=positive(f['size'])
    if mode not in ('equal','two_distance','distance_angle'):raise ValueError('Unsupported chamfer mode')
    second=positive(f['size2']) if mode=='two_distance' else None
    angle=positive(f['chamfer_angle']) if mode=='distance_angle' else None
    if angle is not None and not 0<angle<90:raise ValueError('Chamfer angle must be between 0 and 90 degrees')
    selected=resolve(shape.Faces(),f['chamfer_face_ref']) if f.get('chamfer_face_ref') and mode!='equal' else None
    mapping=TopTools_IndexedDataMapOfShapeListOfShape()
    TopExp.MapShapesAndAncestors_s(shape.wrapped,TopAbs_EDGE,TopAbs_FACE,mapping)
    builder=BRepFilletAPI_MakeChamfer(shape.wrapped)
    for edge in edges:
        if mode=='equal':builder.Add(d,edge.wrapped);continue
        faces=[cq.Face(TopoDS.Face(x)) for x in mapping.FindFromKey(edge.wrapped)]
        unique=[]
        for face in faces:
            if not any(face.wrapped.IsSame(x.wrapped) for x in unique):unique.append(face)
        if len(unique)!=2:raise ValueError('Asymmetric chamfer requires two adjacent faces')
        if selected:
            matches=[x for x in unique if x.wrapped.IsSame(selected.wrapped)]
            if len(matches)!=1:raise ValueError('Selected reference face must touch every selected chamfer edge')
            face=matches[0]
        else:
            # Deterministic side selection for a given geometry, explicit face preferred.
            face=sorted(unique,key=lambda x:(tuple(reference(x)['center']),reference(x)['measure']))[0]
        if f.get('flip'):face=next(x for x in unique if not x.wrapped.IsSame(face.wrapped))
        if mode=='two_distance':builder.Add(d,second,edge.wrapped,face.wrapped)
        else:builder.AddDA(d,math.radians(angle),edge.wrapped,face.wrapped)
    builder.Build()
    if not builder.IsDone():raise ValueError('Chamfer failed for the selected edges and dimensions')
    result=cq.Shape.cast(builder.Shape()).clean()
    if not result.isValid() or not result.Solids() or not 0<result.Volume()<shape.Volume():raise ValueError('Chamfer did not produce a valid cut')
    return result
