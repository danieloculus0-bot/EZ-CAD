"""Fit native curves to raster contours, with sampled geometric error checks."""
import math
import cadquery as cq
import cv2
import numpy as np
from scipy.interpolate import splprep, splev
from shapely.geometry import LineString, Polygon

def wire(entities, plane):
    def v(p):
        if len(p)!=2 or any(not math.isfinite(float(x)) or abs(float(x))>1e6 for x in p):raise ValueError('Invalid curve point')
        return plane.toWorldCoords(tuple(map(float,p)))
    if not 1<=len(entities)<=500:raise ValueError('Invalid curve count')
    edges=[]
    for e in entities:
        k=e['kind']
        if k=='line':edges.append(cq.Edge.makeLine(v(e['start']),v(e['end'])))
        elif k=='arc':edges.append(cq.Edge.makeThreePointArc(v(e['start']),v(e['mid']),v(e['end'])))
        elif k=='circle':
            r=float(e['radius'])
            if not 0<r<=1e6:raise ValueError('Invalid circle radius')
            edges.append(cq.Edge.makeCircle(r,v(e['center']),plane.zDir))
        elif k=='ellipse':
            a,b=map(float,e['radii']);angle=math.radians(float(e['angle']))
            if not 0<b<=a<=1e6 or not math.isfinite(angle):raise ValueError('Invalid ellipse')
            direction=plane.xDir.multiply(math.cos(angle))+plane.yDir.multiply(math.sin(angle))
            edges.append(cq.Edge.makeEllipse(a,b,v(e['center']),plane.zDir,direction))
        elif k=='spline':
            p=e['points']
            if not 3<=len(p)<=128:raise ValueError('Invalid spline point count')
            edges.append(cq.Edge.makeSpline([v(x) for x in p],periodic=bool(e.get('periodic'))))
        else:raise ValueError('Unsupported fitted curve')
    w=cq.Wire.assembleEdges(edges)
    if not w.IsClosed() or not w.isValid():raise ValueError('Fitted loop is not closed and valid')
    return w

def _samples(entities,tol):
    w=wire(entities,cq.Plane.XY());points=[]
    from OCP.BRepTools import BRepTools_WireExplorer
    it=BRepTools_WireExplorer(w.wrapped)
    while it.More():
        e=cq.Edge(it.Current())
        n=2 if e.geomType()=='LINE' else min(4096,max(64,math.ceil(e.Length()/max(tol*.25,1e-8))))
        p,_=e.sample(n);p=[[float(x.x),float(x.y)] for x in p]
        start=cq.Vertex(it.CurrentVertex()).Center();start=[start.x,start.y]
        if math.dist(start,p[-1])<math.dist(start,p[0]):p.reverse()
        if points and math.dist(points[-1],p[0])<1e-8:p=p[1:]
        points.extend(p);it.Next()
    if math.dist(points[0],points[-1])>1e-8:points.append(points[0])
    return points

def _circle(p):
    c=p.mean(axis=0);q=p-c;x,y=q.T
    cx,cy,k=np.linalg.lstsq(np.column_stack((2*x,2*y,np.ones(len(p)))),x*x+y*y,rcond=None)[0]
    return c+[cx,cy],math.sqrt(max(0,k+cx*cx+cy*cy))

def _spline(p,tol,periodic=False):
    q=np.vstack((p,p[0])) if periodic else p
    if len(q)<5:return None
    tck,_=splprep(q.T,s=len(q)*(tol*.25)**2,per=periodic)
    count=min(96,max(6,int(math.ceil(LineString(q).length/max(4*tol,1e-9)))))
    coords=np.asarray(splev(np.linspace(0,1,count,endpoint=not periodic),tck)).T
    if not periodic:coords[0]=p[0];coords[-1]=p[-1]
    return {'kind':'spline','points':coords.tolist(),'periodic':periodic}

def fit_loop(raw,anchors,tolerance):
    p=np.asarray(raw,dtype=float);a=np.asarray(anchors,dtype=float);tol=float(tolerance)
    if len(p)<5 or not 0<tol<=1e6:return None
    original=LineString(np.vstack((p,p[0])))
    def accept(es):
        try:
            samples=_samples(es,tol);line=LineString(samples);poly=Polygon(samples)
            error=original.hausdorff_distance(line)
            if not poly.is_valid or poly.area<=0 or error>tol:return None
            preview=samples[::max(1,math.ceil(len(samples)/512))]
            if preview[-1]!=samples[-1]:preview.append(samples[-1])
            return {'anchors':a.tolist(),'entities':es,'preview':preview,'sampled_deviation_mm':error,'tolerance_mm':tol}
        except Exception:return None
    center,r=_circle(p)
    if r>2*tol and np.max(np.abs(np.linalg.norm(p-center,axis=1)-r))<=tol:
        found=accept([{'kind':'circle','center':center.tolist(),'radius':r}])
        if found:return found
    try:
        (x,y),(d1,d2),angle=cv2.fitEllipse(p.astype('float32').reshape(-1,1,2))
        if d2>d1:d1,d2,angle=d2,d1,angle+90
        if d2>4*tol:
            found=accept([{'kind':'ellipse','center':[x,y],'radii':[d1/2,d2/2],'angle':angle}])
            if found:return found
    except (ValueError,cv2.error):pass
    prev=a-np.roll(a,1,axis=0);nxt=np.roll(a,-1,axis=0)-a
    lengths=np.linalg.norm(prev,axis=1)*np.linalg.norm(nxt,axis=1)
    turn=np.degrees(np.arccos(np.clip(np.sum(prev*nxt,axis=1)/np.maximum(lengths,1e-12),-1,1)))
    corners=np.flatnonzero((turn>=45)&(np.linalg.norm(prev,axis=1)>2*tol)&(np.linalg.norm(nxt,axis=1)>2*tol))
    if len(corners)==0:
        try:
            e=_spline(p,tol,True)
            return accept([e]) if e else None
        except Exception:return None
    if len(corners)<2:return None
    indices=sorted(set(int(np.argmin(np.linalg.norm(p-a[i],axis=1))) for i in corners))
    if len(indices)<2:return None
    es=[]
    for i,j in zip(indices,indices[1:]+[indices[0]+len(p)]):
        q=np.take(p,np.arange(i,j+1),axis=0,mode='wrap');start,end=q[0],q[-1]
        line=LineString([start,end]);segment=LineString(q)
        if segment.hausdorff_distance(line)<=tol:
            es.append({'kind':'line','start':start.tolist(),'end':end.tolist()});continue
        arc={'kind':'arc','start':start.tolist(),'mid':q[len(q)//2].tolist(),'end':end.tolist()}
        try:
            edge=cq.Edge.makeThreePointArc(*[cq.Vector(*v,0) for v in (start,q[len(q)//2],end)])
            vv,_=edge.sample(min(2048,max(64,math.ceil(edge.Length()/max(tol*.25,1e-8)))))
            if segment.hausdorff_distance(LineString([(v.x,v.y) for v in vv]))<=tol:es.append(arc);continue
        except Exception:pass
        try:e=_spline(q,tol)
        except Exception:e=None
        if not e:return None
        es.append(e)
    return accept(es) if any(e['kind']!='line' for e in es) else None

def fitted_profile(wp,s,points,holes):
    fits=s.get('curve_loops')
    if fits is None:return None
    loops=[points]+holes
    if not isinstance(fits,list) or len(fits)!=len(loops):raise ValueError('Curve loop count changed; retrace or clear stale curve fitting')
    wires=[]
    for points,fit in zip(loops,fits):
        if fit is None:
            v=[wp.plane.toWorldCoords(tuple(p)) for p in points]
            wires.append(cq.Wire.makePolygon(v,close=True));continue
        if np.asarray(fit['anchors']).shape!=np.asarray(points).shape or not np.allclose(fit['anchors'],points,rtol=0,atol=1e-8):raise ValueError('Curve anchors changed; retrace or clear the edited loop fit')
        wires.append(wire(fit['entities'],wp.plane))
    face=cq.Face.makeFromWires(wires[0],wires[1:])
    if not face.isValid() or face.Area()<=0:raise ValueError('Fitted curves or nested cutouts are invalid')
    return wp.newObject(wires).toPending()
