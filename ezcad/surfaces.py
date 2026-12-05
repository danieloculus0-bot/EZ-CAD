"""Native B-rep surface documents. Tessellation is for display only."""
import math
import cadquery as cq
from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism, BRepPrimAPI_MakeRevol
from OCP.BRepOffsetAPI import BRepOffsetAPI_ThruSections, BRepOffsetAPI_MakePipe
from OCP.BRepBuilderAPI import BRepBuilderAPI_Sewing
from OCP.BRepTools import BRepTools
from OCP.gp import gp_Vec, gp_Ax1, gp_Pnt, gp_Dir

def active(model):
    return any(f.get('type','').startswith('surface_') and not f.get('suppressed') for f in model.get('features',[]))

def scalar(v):
    v=float(v)
    if not math.isfinite(v) or abs(v)>1e6:raise ValueError('Invalid surface dimension')
    return v

def vector(p):
    if not isinstance(p,(list,tuple)) or len(p)!=3:raise ValueError('Expected XYZ triples')
    return cq.Vector(*map(scalar,p))

def wire(points,closed=False):
    if not isinstance(points,list) or not (3 if closed else 2)<=len(points)<=100:
        raise ValueError('Invalid surface profile point count')
    pts=list(map(vector,points))
    if any((b-a).Length<1e-7 for a,b in zip(pts,pts[1:])) or (pts[-1]-pts[0]).Length<1e-7:
        raise ValueError('Use distinct consecutive points, without repeated closing point')
    return cq.Wire.makePolygon(pts,close=closed)

def rectangular_face(shape):
    faces=shape.Faces()
    if len(faces)!=1 or shape.Solids() or faces[0].geomType()!='PLANE':
        raise ValueError('Trim/Extend requires one rectangular planar surface')
    face=faces[0]
    u0,u1,v0,v1=BRepTools.UVBounds_s(face.wrapped)
    if len(face.Edges())!=4 or any(e.geomType()!='LINE' for e in face.Edges()) or not math.isclose(face.Area(),(u1-u0)*(v1-v0),rel_tol=1e-8,abs_tol=1e-7):
        raise ValueError('Trim/Extend requires a rectangular UV domain')
    return face,(u0,u1,v0,v1)

def rebuild(model):
    if model.get('version')!=1:raise ValueError('Unsupported document version')
    if len(model.get('features',[]))>200:raise ValueError('Maximum 200 features')
    shapes={};used=set()
    def source(fid):
        if not isinstance(fid,str) or fid not in shapes:raise ValueError('Select an earlier active, unconsumed surface feature')
        return shapes[fid]
    for i,f in enumerate(model.get('features',[])):
        fid=f['id']
        if fid in used:raise ValueError('Duplicate feature ID')
        used.add(fid)
        if f.get('suppressed'):continue
        t=f['type'];consume=[]
        try:
            if t=='surface_patch':
                result=cq.Face.makeFromWires(wire(f['points'],True))
            elif t=='surface_extrude':
                w=wire(f['points']);v=vector(f['direction'])
                if v.Length<1e-7:raise ValueError('Surface extrusion requires a nonzero direction')
                result=cq.Shape.cast(BRepPrimAPI_MakePrism(w.wrapped,gp_Vec(*v.toTuple())).Shape())
            elif t=='surface_revolve':
                w=wire(f['points']);angle=scalar(f['angle'])
                if not 0<abs(angle)<=360:raise ValueError('Revolve angle must be nonzero and at most 360 degrees')
                origin=vector(f.get('axis_origin',[0,0,0]));axis=vector(f.get('axis_direction',[0,0,1]))
                if axis.Length<1e-7:raise ValueError('Invalid revolution axis')
                result=cq.Shape.cast(BRepPrimAPI_MakeRevol(w.wrapped,gp_Ax1(gp_Pnt(*origin.toTuple()),gp_Dir(*axis.toTuple())),math.radians(angle)).Shape())
            elif t=='surface_sweep':
                result=cq.Shape.cast(BRepOffsetAPI_MakePipe(wire(f['path']).wrapped,wire(f['points']).wrapped).Shape())
            elif t=='surface_loft':
                sections=f['sections']
                if not isinstance(sections,list) or not 2<=len(sections)<=12:raise ValueError('Surface loft requires 2–12 open sections')
                if len({len(s) for s in sections})!=1:raise ValueError('Use corresponding section vertex counts')
                builder=BRepOffsetAPI_ThruSections(False,bool(f.get('ruled',True)))
                for s in sections:builder.AddWire(wire(s).wrapped)
                builder.Build()
                if not builder.IsDone():raise ValueError('Surface loft failed')
                result=cq.Shape.cast(builder.Shape())
            elif t in ('surface_trim','surface_extend'):
                consume=[f['source']]
                face,(u0,u1,v0,v1)=rectangular_face(source(consume[0]))
                margins=f['margins']
                if not isinstance(margins,list) or len(margins)!=4:raise ValueError('Enter four UV boundary distances')
                a,b,c,d=map(scalar,margins)
                if min(a,b,c,d)<0:raise ValueError('Use nonnegative margins')
                sign=1 if t=='surface_trim' else -1
                bounds=(u0+sign*a,u1-sign*b,v0+sign*c,v1-sign*d)
                if bounds[0]>=bounds[1] or bounds[2]>=bounds[3]:raise ValueError('Trim eliminates the surface')
                result=face.trim(*bounds)
            elif t=='surface_stitch':
                consume=f['sources']
                if not isinstance(consume,list) or not 2<=len(consume)<=30 or len(set(consume))!=len(consume):
                    raise ValueError('Select 2–30 distinct surfaces')
                tolerance=scalar(f.get('tolerance',1e-5))
                if not 1e-7<=tolerance<=0.01:raise ValueError('Sewing tolerance outside 0.0000001–0.01 mm')
                sewing=BRepBuilderAPI_Sewing(tolerance)
                for key in consume:
                    s=source(key)
                    if s.Solids():raise ValueError('Stitch accepts surfaces, not solids')
                    for face in s.Faces():sewing.Add(face.wrapped)
                sewing.Perform()
                result=cq.Shape.cast(sewing.SewedShape())
                if not isinstance(result,cq.Shell):raise ValueError('Stitch did not produce one connected shell')
                if f.get('make_solid'):
                    if not result.Closed():raise ValueError('Only a closed shell can become a solid')
                    result=cq.Solid.makeSolid(result)
                    if result.Volume()<0:result=cq.Shape.cast(result.wrapped.Reversed())
            elif t=='surface_thicken':
                consume=[f['source']];s=source(consume[0])
                if s.Solids() or len(s.Faces())!=1:raise ValueError('Thicken currently accepts one surface face')
                thickness=scalar(f['thickness'])
                if abs(thickness)<1e-7:raise ValueError('Thicken requires nonzero thickness')
                result=s.Faces()[0].thicken(thickness)
            else:raise ValueError('Surface workbench currently uses a separate native surface document')
            if not result.isValid() or not result.Faces() or result.Area()<=1e-9:
                raise ValueError('Operation did not produce valid B-rep geometry')
            if result.Solids():
                if t not in ('surface_thicken','surface_stitch') or result.Volume()<=1e-9:
                    raise ValueError('Unexpected or invalid solid')
            for key in consume:del shapes[key]
            shapes[fid]=result
        except Exception as exc:raise ValueError(f"Surface feature {i+1} ({t}): {exc}") from exc
    if not shapes:return None
    return next(iter(shapes.values())) if len(shapes)==1 else cq.Compound.makeCompound(list(shapes.values()))
