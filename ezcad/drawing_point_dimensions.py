"""Projected straight-edge point references, without unstable topology indexes.

Exact geometric signatures survive changes to paper placement and scale.
A change to the referenced edge itself requires reselection; do not silently
reattach to a nearest edge or imply persistent topology naming.
"""
import math
from xml.etree import ElementTree as ET
from .drawing_dimensions import format_size
from .drawing_angles import resolve_angle, render_angle
from .drawing_hole_locations import AXES

NS = '{http://www.w3.org/2000/svg}'


def _edges(projected,view):
    edges=set()
    for path in projected[view][0]:
        if len(path)!=2 or math.dist(*path)<=1e-6:
            continue
        edges.add(tuple(sorted(tuple(round(v,7) for v in p) for p in path)))
    return sorted(edges)


def _arcs(projected,view):
    # Only true visible circular semicircles recognized by the projection kernel.
    result={}
    for path in projected[view][0]:
        if hasattr(path,'signature'):
            result[path.signature]={'arc_center':path.center,'arc_apex':path.apex}
    return result


def point_targets(projected,transforms,display_mode):
    if display_mode=='wireframe':
        return []
    targets=[]
    for view in AXES:
        if view not in projected:
            continue
        for edge in _edges(projected,view):
            for t,kind in ((0,'endpoint'),(.5,'midpoint'),(1,'endpoint')):
                point=tuple(a+(b-a)*t for a,b in zip(*edge))
                targets.append({'view':view,'edge':[list(p) for p in edge],'t':t,'kind':kind,
                                'point':list(transforms[view](point))})
        for signature,points in sorted(_arcs(projected,view).items()):
            for kind,point in points.items():
                targets.append({'view':view,'arc':[list(p) for p in signature],'t':kind,'kind':kind,
                                'point':list(transforms[view](point))})
    return targets


def _resolve(ref,edges,arcs=None):
    if isinstance(ref,dict) and set(ref)=={'arc','t'}:
        raw=ref['arc'];kind=ref['t']
        if kind not in ('arc_center','arc_apex') or not isinstance(raw,list) or len(raw)!=3 or any(not isinstance(p,list) or len(p)!=2 or any(type(v) not in (int,float) or not math.isfinite(v) for v in p) for p in raw):
            raise ValueError('Invalid projected semicircle reference')
        signature=tuple(tuple(round(v,7) for v in p) for p in raw)
        if signature not in (arcs or {}):
            raise ValueError('Stale projected semicircle reference; reselect geometry')
        return arcs[signature][kind]
    if not isinstance(ref,dict) or set(ref)!={'edge','t'}:
        raise ValueError('Invalid projected point reference')
    t=ref['t'];raw=ref['edge']
    if type(t) not in (int,float) or t not in (0,.5,1) or not isinstance(raw,list) or len(raw)!=2:
        raise ValueError('Invalid projected point reference')
    if any(not isinstance(p,list) or len(p)!=2 or any(type(v) not in (int,float) or not math.isfinite(v) for v in p) for p in raw):
        raise ValueError('Invalid projected edge coordinates')
    edge=tuple(tuple(round(v,7) for v in p) for p in raw)
    if edge not in edges:
        raise ValueError('Stale projected edge reference; reselect geometry')
    return tuple(a+(b-a)*t for a,b in zip(*edge))


def render_points(root,specs,projected,transforms,slots,mode,occupied):
    if not isinstance(specs,list) or len(specs)>80:
        raise ValueError('Expected up to 80 projected point dimensions')
    if specs and mode=='wireframe':
        raise ValueError('Point dimensions require visible-edge projection')
    rows=[]
    for s in specs:
        if not isinstance(s,dict) or set(s)-{'id','view','first','second','vertex','direction','at','precision','plus','minus'}:
            raise ValueError('Invalid projected point dimension')
        ident=s.get('id');view=s.get('view');direction=s.get('direction')
        if not isinstance(ident,str) or not ident or ident in occupied or view not in AXES or direction not in ('horizontal','vertical','aligned','angular'):
            raise ValueError('Invalid or duplicate projected point dimension')
        edges=_edges(projected,view)
        arcs=_arcs(projected,view)
        a,b=(_resolve(s.get(k),edges,arcs) for k in ('first','second'))
        if direction == 'angular':
            vertex = _resolve(s.get('vertex'),edges,arcs)
            d = resolve_angle(vertex,a,b,s)
            render_angle(root,ident,view,d,list(map(transforms[view],(vertex,a,b))),s.get('at'),slots[view])
            occupied.add(ident)
            rows.append({**d,'id':ident,'view':view,'direction':direction,
                         'reference':f'{view} INCLUDED ANGLE','component_id':None})
            continue
        if 'vertex' in s:
            raise ValueError('Vertex is only valid for angular dimensions')
        delta=(b[0]-a[0],b[1]-a[1])
        nominal=(abs(delta[0]) if direction=='horizontal' else abs(delta[1]) if direction=='vertical' else math.hypot(*delta))/25.4
        d=format_size(nominal,s)
        at=s.get('at')
        if not isinstance(at,list) or len(at)!=2 or any(type(v) not in (float,int) or not math.isfinite(v) for v in at):
            raise ValueError('Invalid point dimension placement')
        a,b=map(transforms[view],(a,b))
        dx,dy=b[0]-a[0],b[1]-a[1]
        if direction=='horizontal': ux,uy=1.,0.
        elif direction=='vertical': ux,uy=0.,1.
        else:
            length=math.hypot(dx,dy);ux,uy=dx/length,dy/length
            if ux<0 or (abs(ux)<1e-10 and uy<0): ux,uy=-ux,-uy
        nx,ny=-uy,ux
        offset=at[0]*nx+at[1]*ny
        def project(p):
            v=offset-(p[0]*nx+p[1]*ny)
            return (p[0]+v*nx,p[1]+v*ny)
        u,v=project(a),project(b)
        tx,ty=(u[0]+v[0])/2-.045*nx,(u[1]+v[1])/2-.045*ny
        x,y,w,h=slots[view]
        if not all(x<=p[0]<=x+w and y<=p[1]<=y+h for p in (u,v,(tx,ty))):
            raise ValueError('Dimension line must fit in its parent view')
        if math.dist(u,v)<.13:
            raise ValueError('Dimension too small at this scale; increase view scale')
        g=ET.SubElement(root,NS+'g',{'data-dimension':ident,'data-point-dimension':ident,'data-view':view})
        def line(p,q):
            ET.SubElement(g,NS+'line',{'x1':str(p[0]),'y1':str(p[1]),'x2':str(q[0]),'y2':str(q[1]),'stroke':'black','stroke-width':'.008'})
        line(a,u);line(b,v);line(u,v)
        sign=1 if (v[0]-u[0])*ux+(v[1]-u[1])*uy>0 else -1
        for p,k in ((u,sign),(v,-sign)):
            q=(p[0]+.065*k*ux,p[1]+.065*k*uy)
            pts=(p,(q[0]+.022*nx,q[1]+.022*ny),(q[0]-.022*nx,q[1]-.022*ny))
            ET.SubElement(g,NS+'polygon',{'points':' '.join(f'{x},{y}' for x,y in pts),'fill':'black'})
        angle=math.degrees(math.atan2(uy,ux))
        ET.SubElement(g,NS+'text',{'x':str(tx),'y':str(ty),'font-size':'.105','font-family':'monospace',
            'text-anchor':'middle','transform':f'rotate({angle} {tx} {ty})','data-location-label':'true'}).text=d['label']
        occupied.add(ident)
        kinds=[s[k].get('t') for k in ('first','second')]
        # Distinguish inspection intent without asserting that arbitrary arcs form a slot.
        description='ARC APEX TO APEX' if kinds==['arc_apex']*2 else 'ARC CENTER TO CENTER' if kinds==['arc_center']*2 else 'POINT TO POINT'
        rows.append({**d,'id':ident,'kind':'PROJECTED_LINEAR','view':view,'direction':direction,
                     'reference':f'{view} {direction.upper()} {description}','component_id':None})
    return rows
