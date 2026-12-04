"""Native OCCT splitting of bounded planar line, circle and arc arrangements."""
import hashlib
import json
import math
import cadquery as cq
from OCP.BRepAlgoAPI import BRepAlgoAPI_Splitter
from OCP.BRepTools import BRepTools_WireExplorer
from OCP.TopTools import TopTools_ListOfShape
from .region_curves import xy

def _point(p):
    return cq.Vector(*xy(p),0)

def _edge(entity):
    if isinstance(entity,list) and len(entity)==2:
        return cq.Edge.makeLine(*map(_point,entity))
    if not isinstance(entity,dict) or len(entity)!=1:
        raise ValueError('Expected line, circle or three-point arc')
    if 'line' in entity:
        return _edge(entity['line'])
    if 'arc' in entity and isinstance(entity['arc'],list) and len(entity['arc'])==3:
        return cq.Edge.makeThreePointArc(*map(_point,entity['arc']))
    if 'circle' in entity and isinstance(entity['circle'],list) and len(entity['circle'])==3:
        x,y,r=entity['circle']
        if type(r) not in (int,float) or not math.isfinite(r) or not 1e-6<r<=1e6:
            raise ValueError('Invalid circle radius')
        return cq.Edge.makeCircle(r,_point([x,y]))
    raise ValueError('Invalid curve entity')

def _xy(v):
    return [round(v.x,9) or 0,round(v.y,9) or 0]

def _loop(w):
    explorer=BRepTools_WireExplorer(w.wrapped)
    edges=[]
    while explorer.More():
        edges.append(cq.Edge(explorer.Current()))
        explorer.Next()
    if len(edges)==1 and edges[0].geomType()=='CIRCLE' and edges[0].IsClosed():
        e=edges[0]
        return {'circle':_xy(e.arcCenter())+[round(e.radius(),9)]}
    if len(edges)<2:
        raise ValueError('Unsupported region boundary')
    start=_xy(edges[0].startPoint())
    previous=start
    segments=[]
    for e in edges:
        if math.dist(previous,_xy(e.startPoint()))>1e-7:
            raise ValueError('Unordered native region boundary')
        end=_xy(e.endPoint())
        if e.geomType()=='LINE':
            segments.append({'line':end})
        elif e.geomType()=='CIRCLE':
            segments.append({'arc':[_xy(e.positionAt(.5)),end]})
        else:
            raise ValueError('Unsupported boundary curve')
        previous=end
    if math.dist(previous,start)>1e-7:
        raise ValueError('Native region is not closed')
    last=segments[-1]
    if 'line' in last:last['line']=start
    else:last['arc'][-1]=start
    return {'start':start,'segments':segments}

def _signature(loop):
    if 'circle' in loop:return ['circle',loop['circle']]
    start=loop['start']
    edges=[]
    for s in loop['segments']:
        if 'line' in s:
            end=s['line']; edges.append(['line',sorted([start,end])])
        else:
            mid,end=s['arc'];edges.append(['arc',sorted([start,end]),mid])
        start=end
    return sorted(edges,key=lambda e:json.dumps(e))

def detect_curved_regions(entities):
    if not isinstance(entities,list) or not 1<=len(entities)<=100:
        raise ValueError('Enter 1–100 planar curve entities')
    # Deterministic ordering independent of incoming entity order.
    entities=sorted(entities,key=lambda e:json.dumps(e,sort_keys=True))
    edges=[_edge(e) for e in entities]
    if any(not e.isValid() or e.Length()<1e-6 for e in edges):
        raise ValueError('Invalid or collapsed curve')
    if any(sum(e.Length() for e in a.intersect(b).Edges())>1e-7 for i,a in enumerate(edges) for b in edges[:i]):
        raise ValueError('Coincident or overlapping entities must be trimmed')
    bounds=[e.BoundingBox() for e in edges]
    xmin=min(b.xmin for b in bounds);xmax=max(b.xmax for b in bounds)
    ymin=min(b.ymin for b in bounds);ymax=max(b.ymax for b in bounds)
    pad=max(xmax-xmin,ymax-ymin,1)*2
    frame=cq.Face.makeFromWires(cq.Wire.makePolygon([(xmin-pad,ymin-pad,0),(xmax+pad,ymin-pad,0),(xmax+pad,ymax+pad,0),(xmin-pad,ymax+pad,0)],close=True))
    args=TopTools_ListOfShape();args.Append(frame.wrapped)
    tools=TopTools_ListOfShape()
    for edge in edges:tools.Append(edge.wrapped)
    splitter=BRepAlgoAPI_Splitter()
    splitter.SetArguments(args);splitter.SetTools(tools);splitter.Build()
    if not splitter.IsDone():raise ValueError('Native planar split failed')
    faces=sorted(cq.Shape.cast(splitter.Shape()).Faces(),key=lambda f:f.Area(),reverse=True)
    # Padded frame's exterior component is strictly larger than all interior cells.
    faces=faces[1:]
    if not 1<=len(faces)<=32:raise ValueError('Expected 1–32 bounded regions')
    boundaries=[]
    rows=[]
    for face in faces:
        if not face.isValid() or face.Area()<=1e-9:raise ValueError('Invalid planar cell')
        outer=_loop(face.outerWire())
        holes=[_loop(w) for w in face.innerWires()]
        signature=[_signature(outer),sorted((_signature(h) for h in holes),key=lambda x:json.dumps(x))]
        key='curve_'+hashlib.sha256(json.dumps(signature,separators=(',',':')).encode()).hexdigest()[:24]
        rows.append({'id':key,'outer':outer,'holes':holes})
        for e in face.Edges():
            if not any(e.isSame(b) for b in boundaries):boundaries.append(e)
    boundary=cq.Compound.makeCompound(boundaries)
    for e in edges:
        used=sum(x.Length() for x in e.intersect(boundary).Edges())
        if not math.isclose(used,e.Length(),rel_tol=1e-8,abs_tol=1e-6):
            raise ValueError('Open or unused curve segments remain; trim before detecting regions')
    if len({r['id'] for r in rows})!=len(rows):raise ValueError('Ambiguous region identity')
    return sorted(rows,key=lambda r:r['id'])
