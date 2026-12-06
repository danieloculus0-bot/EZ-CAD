"""True orthographic auxiliary view perpendicular to a selected straight edge."""
import math
from .drawing_projection import project_edges, conic_attributes


def validate_inclined(spec):
    if not isinstance(spec,dict) or set(spec)!={'view','edge','reverse'}:
        raise ValueError('Invalid inclined auxiliary view')
    view,edge,reverse=spec['view'],spec['edge'],spec['reverse']
    if view not in ('TOP','FRONT','RIGHT') or type(reverse) is not bool:
        raise ValueError('Select an orthographic parent and auxiliary direction')
    if (not isinstance(edge,list) or len(edge)!=2 or any(not isinstance(q,list) or len(q)!=2
            or any(type(v) not in (float,int) or not math.isfinite(v) for v in q) for q in edge)
            or math.dist(*edge)<1e-6):
        raise ValueError('Select a nonzero visible straight edge')
    edge=sorted([list(round(v,7) for v in q) for q in edge])
    return {'view':view,'edge':edge,'reverse':reverse}


def cross(a,b):
    return (a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0])


def inclined_basis(spec,projected,views):
    spec=validate_inclined(spec)
    parent=spec['view']
    edge=tuple(tuple(q) for q in spec['edge'])
    if not any(len(path)==2 and tuple(sorted(tuple(round(v,7) for v in p) for p in path))==edge
               for path in projected[parent][0]):
        raise ValueError('Stale inclined auxiliary edge; reselect the source geometry')
    dx,dy=(b-a for a,b in zip(*edge))
    length=math.hypot(dx,dy)
    a,b=views[parent]
    x=tuple((dx*u+dy*v)/length for u,v in zip(a,b))
    n=cross(a,b)
    y=tuple(v*(1 if spec['reverse'] else -1) for v in n)
    return x,y


def draw_inclined(el,text,spec,projected,transforms,views,shapes,region,scale,mode,label):
    if mode=='wireframe':
        raise ValueError('Inclined auxiliary requires visible-edge projection')
    basis=inclined_basis(spec,projected,views)
    paths=project_edges(shapes,basis)
    points=[p for path in paths['visible']+paths['hidden'] for p in path]
    lo=[min(p[i] for p in points) for i in (0,1)]
    hi=[max(p[i] for p in points) for i in (0,1)]
    x,y,w,h=region
    if (hi[0]-lo[0])*scale/25.4>w-.20 or (hi[1]-lo[1])*scale/25.4>h-.30:
        raise ValueError('Inclined auxiliary scale does not fit its slot')
    def xy(p):
        return (x+w/2+(p[0]-(lo[0]+hi[0])/2)*scale/25.4,
                y+h/2-(p[1]-(lo[1]+hi[1])/2)*scale/25.4)
    name='AUXILIARY '+label
    text(x,y-.12,f'{name} ({scale:g}:1)',.13,data_auxiliary_label=label)
    groups=['hidden','visible'] if mode=='hidden' else ['visible']
    for kind in groups:
        for curve in paths[kind]:
            el('polyline',points=' '.join(f'{u:.6f},{v:.6f}' for u,v in map(xy,curve)),
               fill='none',stroke='black',stroke_width=.008 if kind=='hidden' else .012,
               data_view=name,data_edge=kind,**({'stroke_dasharray':'.09 .045'} if kind=='hidden' else {}),**conic_attributes(curve,xy))
    # Projection direction indicator in the parent, perpendicular to the selected edge.
    a,b=map(transforms[spec['view']],spec['edge'])
    dx,dy=b[0]-a[0],b[1]-a[1]
    length=math.hypot(dx,dy)
    ux,uy=dy/length,-dx/length
    if spec['reverse']:
        ux,uy=-ux,-uy
    m=((a[0]+b[0])/2,(a[1]+b[1])/2)
    tail=(m[0]+ux*.24,m[1]+uy*.24)
    tip=(m[0]+ux*.07,m[1]+uy*.07)
    el('line',x1=tail[0],y1=tail[1],x2=tip[0],y2=tip[1],stroke='black',stroke_width=.012,data_auxiliary_direction=label)
    l=(tip[0]+ux*.06-uy*.025,tip[1]+uy*.06+ux*.025)
    r=(tip[0]+ux*.06+uy*.025,tip[1]+uy*.06-ux*.025)
    el('polygon',points=' '.join(f'{u:.6f},{v:.6f}' for u,v in (tip,l,r)),fill='black',data_auxiliary_direction=label)
    text(tail[0],tail[1],label,.12,data_auxiliary_direction=label)
    return {'label':label,'parent':spec['view'],'basis':[list(v) for v in basis],
            'normal':list(cross(*basis)),'extent_in':[(hi[i]-lo[i])/25.4 for i in (0,1)],
            'selected_edge_length_in':math.dist(*spec['edge'])/25.4,'scale':scale,
            'region':list(region),'origin':list(xy((0,0)))},(paths['visible'],paths['hidden'],lo,hi),xy
