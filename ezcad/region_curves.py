"""Exact line, circle, ellipse, arc and cubic Bezier loops for planar regions."""
import math
import cadquery as cq

def xy(p):
    if not isinstance(p,list) or len(p)!=2 or any(type(x) not in (int,float) or not math.isfinite(x) or abs(x)>1e6 for x in p):
        raise ValueError('Invalid curve coordinate')
    return p

def wire(loop,plane):
    def v(p):
        x,y=xy(p)
        return plane.toWorldCoords((x,y,0))
    if isinstance(loop,list):
        if not 3<=len(loop)<=500:
            raise ValueError('Polygon requires 3–500 points')
        return cq.Wire.makePolygon([v(p) for p in loop],close=True)
    if not isinstance(loop,dict):
        raise ValueError('Invalid curve loop')
    if 'circle' in loop:
        raw=loop['circle']
        if not isinstance(raw,list) or len(raw)!=3:
            raise ValueError('Circle requires [center X, center Y, radius]')
        x,y,r=raw
        if type(r) not in (int,float) or not math.isfinite(r) or not 1e-6<r<=1e6:
            raise ValueError('Invalid circle radius')
        return cq.Wire.makeCircle(r,v([x,y]),plane.zDir)
    if 'ellipse' in loop:
        raw=loop['ellipse']
        if not isinstance(raw,list) or len(raw)!=5:
            raise ValueError('Ellipse requires [center X, center Y, X radius, Y radius, rotation degrees]')
        x,y,rx,ry,rotation=raw
        if any(type(a) not in (int,float) or not math.isfinite(a) or not 1e-6<a<=1e6 for a in (rx,ry)):
            raise ValueError('Invalid ellipse radii')
        if type(rotation) not in (int,float) or not math.isfinite(rotation) or abs(rotation)>360:
            raise ValueError('Invalid ellipse rotation')
        return cq.Wire.makeEllipse(rx,ry,v([x,y]),plane.zDir,plane.xDir,rotation_angle=rotation)
    start=xy(loop.get('start'))
    current=start
    segments=loop.get('segments')
    if not isinstance(segments,list) or not 2<=len(segments)<=500:
        raise ValueError('Arc loop requires 2–500 segments')
    edges=[]
    for seg in segments:
        if not isinstance(seg,dict) or len(seg)!=1:
            raise ValueError('Expected line, arc or cubic Bezier')
        if 'line' in seg:
            end=xy(seg['line'])
            edges.append(cq.Edge.makeLine(v(current),v(end)))
        elif 'arc' in seg:
            if not isinstance(seg['arc'],list) or len(seg['arc'])!=2:
                raise ValueError('Arc requires midpoint and endpoint')
            mid,end=map(xy,seg['arc'])
            edges.append(cq.Edge.makeThreePointArc(v(current),v(mid),v(end)))
        elif 'bezier' in seg:
            if not isinstance(seg['bezier'],list) or len(seg['bezier'])!=3:
                raise ValueError('Cubic spline requires two control points and endpoint')
            first,second,end=map(xy,seg['bezier'])
            if current==first or second==end or current==end:
                raise ValueError('Cubic spline requires distinct endpoints and nonzero endpoint tangents')
            edges.append(cq.Edge.makeBezier([v(current),v(first),v(second),v(end)]))
        else:
            raise ValueError('Unsupported curve segment')
        current=end
    if current!=start:
        raise ValueError('Curve loop must close exactly')
    result=cq.Wire.assembleEdges(edges)
    if not result.isValid() or not result.IsClosed():
        raise ValueError('Invalid closed curve wire')
    return result

def curved_solid(outer,holes,plane,distance):
    outside=wire(outer,plane)
    inside=[wire(h,plane) for h in holes]
    normal=plane.zDir
    def unit(w):
        s=cq.Solid.extrudeLinear(w,[],normal)
        if not s.isValid() or s.Volume()<=1e-9:
            raise ValueError('Invalid or self-intersecting curve loop')
        return s
    body=unit(outside)
    voids=[]
    for w in inside:
        hole=unit(w)
        if outside.distance(w)<=1e-7 or not math.isclose(body.intersect(hole).Volume(),hole.Volume(),rel_tol=1e-9,abs_tol=1e-8):
            raise ValueError('Inner curve must be strictly inside outer loop')
        if any(hole.distance(other)<=1e-7 for other in voids):
            raise ValueError('Inner curves overlap or touch')
        voids.append(hole)
    result=cq.Solid.extrudeLinear(outside,inside,normal.multiply(distance))
    expected=(body.Volume()-sum(h.Volume() for h in voids))*abs(distance)
    if not result.isValid() or expected<=1e-9 or not math.isclose(result.Volume(),expected,rel_tol=1e-8,abs_tol=1e-7):
        raise ValueError('Invalid curved region material')
    return result
