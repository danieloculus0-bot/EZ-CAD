"""Persistent constraints for line, circle and three-point arc sketch entities."""
import math
import copy
import numpy as np
from scipy.optimize import least_squares

TOL = 1e-6

def _vec(p):
    a=np.asarray(p,dtype=float)
    if a.shape!=(2,) or not np.isfinite(a).all() or np.max(np.abs(a))>1e6:
        raise ValueError('Invalid XY coordinate')
    return a

def _cross(a,b):return float(a[0]*b[1]-a[1]*b[0])
def _norm(a):return float(np.linalg.norm(a))
def _unit(a):return a/max(_norm(a),1e-12)

def _arc(points):
    a,b,c=map(_vec,points); u=b-a; v=c-a; d=2*_cross(u,v)
    if abs(d)<1e-10:raise ValueError('Arc points are collinear')
    o=a+np.array([np.dot(u,u)*v[1]-np.dot(v,v)*u[1],np.dot(v,v)*u[0]-np.dot(u,u)*v[0]])/d
    angles=[math.atan2(*(p-o)[::-1]) for p in (a,b,c)]
    mid,end=((angles[i]-angles[0])%(2*math.pi) for i in (1,2))
    sweep=end if mid<end else end-2*math.pi
    return [*o,_norm(a-o),angles[0],sweep]

def solve_entities(entities,constraints,drag=None,projected=None):
    if not isinstance(entities,list) or not 1<=len(entities)<=100 or not isinstance(constraints,list) or len(constraints)>200:
        raise ValueError('Invalid entity or constraint count')
    kinds=[]; slices=[]; values=[]; lo=[]; hi=[]
    for e in entities:
        if isinstance(e,list) and len(e)==2:
            kind='line'; raw=[*_vec(e[0]),*_vec(e[1])]; low=[-1e6]*4; high=[1e6]*4
            if _norm(np.array(raw[2:])-raw[:2])<TOL:raise ValueError('Collapsed line')
        elif isinstance(e,dict) and set(e)=={'circle'} and len(e['circle'])==3:
            kind='circle'; raw=[*_vec(e['circle'][:2]),float(e['circle'][2])];low=[-1e6,-1e6,TOL];high=[1e6]*3
        elif isinstance(e,dict) and set(e)=={'arc'} and len(e['arc'])==3:
            kind='arc';raw=_arc(e['arc']);low=[-1e6,-1e6,TOL,-np.inf,1e-7 if raw[4]>0 else -2*math.pi+1e-7];high=[1e6,1e6,1e6,np.inf,2*math.pi-1e-7 if raw[4]>0 else -1e-7]
        else:raise ValueError('Unsupported sketch entity')
        kinds.append(kind);slices.append(slice(len(values),len(values)+len(raw)));values.extend(raw);lo.extend(low);hi.extend(high)
    x0=np.asarray(values)
    if not np.isfinite(x0).all() or np.any(x0<lo) or np.any(x0>hi):raise ValueError('Invalid entity dimensions')
    def idx(c,key):
        i=c.get(key)
        if type(i) is not int or not 0<=i<len(kinds):raise ValueError('Constraint entity index out of range')
        return i
    def row(x,i):return x[slices[i]]
    def point(x,i,role):
        q=row(x,i);k=kinds[i]
        if k=='line' and role in ('start','end'):return q[:2] if role=='start' else q[2:]
        if k in ('circle','arc') and role=='center':return q[:2]
        if k=='arc' and role in ('start','mid','end'):
            a=q[3]+q[4]*{'start':0,'mid':.5,'end':1}[role]
            return q[:2]+q[2]*np.array([math.cos(a),math.sin(a)])
        raise ValueError('Invalid point role for entity')
    def direction(x,i,role):
        q=row(x,i)
        if kinds[i]=='line':return _unit(q[2:]-q[:2])
        if kinds[i]=='arc' and role in ('start','end'):
            p=point(x,i,role)-q[:2];return _unit(np.array([-p[1],p[0]]))
        raise ValueError('Tangent requires line or arc endpoint')
    def size(x,i):
        q=row(x,i);return _norm(q[2:]-q[:2]) if kinds[i]=='line' else q[2]
    def projected_target(c):
        if not isinstance(projected,list):raise ValueError('Projected constraint requires a linked source')
        i=c.get('projected_index')
        if type(i) is not int or not 0<=i<len(projected):raise ValueError('Projected reference missing; reselect')
        e=projected[i];role=c.get('point_b','start')
        if c['type']=='projected_radius':
            if isinstance(e,dict) and 'circle' in e:return float(e['circle'][2])
            if isinstance(e,dict) and 'arc' in e:return _arc(e['arc'])[2]
            raise ValueError('Projected radius requires a circular edge')
        if isinstance(e,list) and role in ('min','max'):return _vec(sorted(e)[0 if role=='min' else -1])
        if isinstance(e,list) and role in ('start','end'):raise ValueError('Use min/max endpoints for projected lines')
        if isinstance(e,dict) and 'circle' in e and role=='center':return _vec(e['circle'][:2])
        if isinstance(e,dict) and 'arc' in e:
            if role in ('start','end'):return _vec(e['arc'][0 if role=='start' else -1])
            if role=='center':return np.array(_arc(e['arc'])[:2])
        raise ValueError('Invalid projected point role')
    def residual(x):
        out=[]
        for c in constraints:
            if not isinstance(c,dict):raise ValueError('Invalid constraint')
            t=c.get('type');i=idx(c,'a');ra=c.get('point_a','start');rb=c.get('point_b','start');q=row(x,i)
            if t=='fixed':out.extend(point(x,i,ra)-_vec(c.get('target')))
            elif t=='projected_point':out.extend(point(x,i,ra)-projected_target(c))
            elif t=='projected_radius':
                if kinds[i]=='line':raise ValueError('Projected radius requires a local curve')
                out.append(size(x,i)-projected_target(c))
            elif t in ('horizontal','vertical','length','radius'):
                if t in ('horizontal','vertical','length') and kinds[i]!='line':raise ValueError('Constraint requires a line')
                if t=='radius' and kinds[i]=='line':raise ValueError('Radius requires a curve')
                if t=='horizontal':out.append(q[3]-q[1])
                elif t=='vertical':out.append(q[2]-q[0])
                else:
                    v=float(c.get('value'))
                    if not math.isfinite(v) or not TOL<v<=1e6:raise ValueError('Invalid dimension')
                    out.append(size(x,i)-v)
            elif t=='line_angle':
                if kinds[i]!='line':raise ValueError('Line direction requires a straight line')
                value=float(c.get('value'))
                if not math.isfinite(value) or not 0<=value<360:
                    raise ValueError('Line direction must be in [0, 360) degrees')
                target=math.radians(value)
                u=direction(x,i,'start')
                out.extend([u[0]-math.cos(target),u[1]-math.sin(target)])
            elif t=='centerline_diameter':
                # Construction lines are fixed sketch references, not material
                # entities. Store their endpoints with the dimension so the
                # solver and native regeneration use the same infinite axis.
                axis=c.get('axis')
                if not isinstance(axis,list) or len(axis)!=2:
                    raise ValueError('Select a construction centerline')
                start,end=map(_vec,axis)
                if _norm(end-start)<=TOL:
                    raise ValueError('Centerline must have nonzero length')
                value=float(c.get('value'))
                side=c.get('side',1)
                if not math.isfinite(value) or not TOL<value<=1e6 or side not in (-1,1):
                    raise ValueError('Invalid centerline diameter')
                out.append(_cross(_unit(end-start),point(x,i,ra)-start)-side*value/2)
            elif t=='parallel_distance':
                j=idx(c,'b')
                if i==j or kinds[i]!='line' or kinds[j]!='line':
                    raise ValueError('Parallel spacing requires two distinct lines')
                value=float(c.get('value'));side=c.get('side',1)
                if not math.isfinite(value) or not 0<=value<=1e6 or side not in (-1,1):
                    raise ValueError('Invalid parallel spacing')
                u,w=direction(x,i,'start'),direction(x,j,'start')
                out.extend([_cross(u,w),_cross(u,row(x,j)[:2]-q[:2])-side*value])
            elif t=='point_line_distance':
                j=idx(c,'b')
                if i==j or kinds[j]!='line':raise ValueError('Select a point and a separate straight line')
                value=float(c.get('value'))
                side=c.get('side',1)
                if not math.isfinite(value) or not 0<=value<=1e6 or side not in (-1,1):
                    raise ValueError('Invalid point-to-line distance')
                line=row(x,j)
                # Signed perpendicular distance to the infinite supporting line.
                # Preserving the selected side avoids a mirror solution.
                out.append(_cross(_unit(line[2:]-line[:2]),point(x,i,ra)-line[:2])-side*value)
            elif t in ('distance','distance_x','distance_y','angle'):
                j=idx(c,'b')
                v=float(c.get('value'))
                if t=='angle':
                    if i==j or kinds[i]!='line' or kinds[j]!='line':raise ValueError('Angle requires two distinct lines')
                    if not math.isfinite(v) or not 0<v<180:raise ValueError('Angle must be between 0 and 180 degrees')
                    u,w=direction(x,i,ra),direction(x,j,rb)
                    # Oriented angle, preserving the chosen side of the initial geometry.
                    side=c.get('side',1)
                    if side not in (-1,1):raise ValueError('Invalid angle side')
                    target=math.radians(v)*side
                    out.extend([_cross(u,w)-math.sin(target),float(np.dot(u,w))-math.cos(target)])
                else:
                    if i==j and ra==rb:raise ValueError('Select two distinct points')
                    if not math.isfinite(v) or v>1e6 or (v<=TOL if t=='distance' else v<0):raise ValueError('Invalid distance')
                    d=point(x,j,rb)-point(x,i,ra)
                    if t=='distance':out.append(_norm(d)-v)
                    else:
                        side=c.get('side',1)
                        if side not in (-1,1):raise ValueError('Invalid distance side')
                        out.append(d[0 if t=='distance_x' else 1]-side*v)
            else:
                j=idx(c,'b')
                if i==j:raise ValueError('Constraint requires two distinct entities')
                if t=='coincident':out.extend(point(x,i,ra)-point(x,j,rb))
                elif t=='concentric':out.extend(point(x,i,'center')-point(x,j,'center'))
                elif t=='symmetry':
                    axis=c.get('axis','Y')
                    if axis not in ('X','Y'):raise ValueError('Symmetry axis must be X or Y')
                    if kinds[i]!=kinds[j]:raise ValueError('Symmetry requires matching entity types')
                    reflect=np.array([1,-1] if axis=='X' else [-1,1])
                    roles=('start','end') if kinds[i]=='line' else ('center',) if kinds[i]=='circle' else ('start','mid','end')
                    for role in roles:out.extend(point(x,i,role)*reflect-point(x,j,role))
                    if kinds[i]=='circle':out.append(size(x,i)-size(x,j))
                elif t in ('parallel','perpendicular'):
                    if kinds[i]!='line' or kinds[j]!='line':raise ValueError('Constraint requires two lines')
                    u,v=direction(x,i,ra),direction(x,j,rb);out.append(_cross(u,v) if t=='parallel' else np.dot(u,v))
                elif t=='equal':
                    if (kinds[i]=='line')!=(kinds[j]=='line'):raise ValueError('Equal requires two lines or two curves')
                    out.append(size(x,i)-size(x,j))
                elif t=='tangent':
                    if 'circle' not in (kinds[i],kinds[j]):
                        if kinds[i]==kinds[j]=='line':raise ValueError('Tangent requires a curve')
                        out.extend(point(x,i,ra)-point(x,j,rb));out.append(_cross(direction(x,i,ra),direction(x,j,rb)))
                    elif kinds[i]==kinds[j]=='circle':
                        r,s=size(x,i),size(x,j);mode=c.get('mode','external')
                        if mode not in ('external','internal'):raise ValueError('Invalid tangency mode')
                        out.append(_norm(row(x,i)[:2]-row(x,j)[:2])-(r+s if mode=='external' else abs(r-s)))
                    else:
                        a,b=(i,j) if kinds[i]=='line' else (j,i)
                        if kinds[a]!='line' or kinds[b]!='circle':raise ValueError('Use endpoint tangency for arcs; circle/arc not supported')
                        u=row(x,a);v=row(x,b);side=c.get('side',1)
                        if side not in (-1,1):raise ValueError('Invalid tangent side')
                        out.append(_cross(_unit(u[2:]-u[:2]),v[:2]-u[:2])-side*v[2])
                else:raise ValueError('Unsupported entity constraint')
        return np.asarray(out,dtype=float)
    persistent=constraints
    if drag is not None:
        if not isinstance(drag,dict):raise ValueError('Invalid drag target')
        constraints=constraints+[{'type':'fixed','a':drag.get('a'),'point_a':drag.get('point_a'),'target':drag.get('target')}]
    initial=residual(x0)
    if not np.isfinite(initial).all():raise ValueError('Nonfinite constraint residual')
    x=x0
    if len(initial) and np.max(np.abs(initial))>1e-9:
        def solve(seed):
            return least_squares(residual,seed,bounds=(lo,hi),max_nfev=400,ftol=1e-12,xtol=1e-12,gtol=1e-12)
        def valid(fit):
            return fit.success and np.max(np.abs(residual(fit.x)),initial=0)<=TOL
        fit=solve(x0)
        if not valid(fit) and any(c.get('type')=='line_angle' for c in constraints):
            # A 180-degree reversal can be a stationary point of the unit-vector
            # residual. Retry with the requested direction as an initial seed.
            # Every constraint is still evaluated on the final solution.
            seed=x0.copy()
            for c in constraints:
                if c.get('type')!='line_angle':continue
                i=idx(c,'a')
                q=row(seed,i)
                theta=math.radians(float(c['value']))
                q[2:]=q[:2]+size(seed,i)*np.array([math.cos(theta),math.sin(theta)])
            if np.all(seed>=lo) and np.all(seed<=hi):fit=solve(seed)
        x=fit.x
        if not valid(fit):raise ValueError('Conflicting or unsolved entity constraints')
    for i,k in enumerate(kinds):
        if k=='line' and size(x,i)<TOL:raise ValueError('Constraint collapsed a line')
    for c in constraints:
        if c['type']=='tangent':
            i,j=idx(c,'a'),idx(c,'b')
            if {kinds[i],kinds[j]}=={'line','circle'}:
                a,b=(i,j) if kinds[i]=='line' else (j,i);u=row(x,a);v=row(x,b);d=u[2:]-u[:2]
                f=float(np.dot(v[:2]-u[:2],d)/np.dot(d,d))
                if not -TOL<=f<=1+TOL:raise ValueError('Tangency falls outside the line segment')
            if kinds[i]==kinds[j]=='circle' and _norm(row(x,i)[:2]-row(x,j)[:2])<TOL:raise ValueError('Coincident circles are not tangent')
    solved=copy.deepcopy(entities) if x is x0 else []
    if x is not x0:
        for i,k in enumerate(kinds):
            q=row(x,i)
            if k=='line':solved.append([q[:2].tolist(),q[2:].tolist()])
            elif k=='circle':solved.append({'circle':q.tolist()})
            else:solved.append({'arc':[point(x,i,r).tolist() for r in ('start','mid','end')]})
    # Merge a complete coincidence equivalence class, rather than applying
    # pairwise snaps in constraint order. This keeps a multi-edge vertex
    # exactly shared even for redundant or reordered constraints.
    parent={}
    def find(key):
        parent.setdefault(key,key)
        while parent[key]!=key:
            parent[key]=parent[parent[key]];key=parent[key]
        return key
    for c in constraints:
        if c['type'] not in ('coincident','tangent'):continue
        i,j=idx(c,'a'),idx(c,'b');a,b=c.get('point_a','start'),c.get('point_b','start')
        if a not in ('start','end') or b not in ('start','end') or 'circle' in (kinds[i],kinds[j]):continue
        p,q=find((i,a)),find((j,b))
        if p!=q:parent[max(p,q)]=min(p,q)
    classes={}
    for key in list(parent):classes.setdefault(find(key),[]).append(key)
    def endpoint(key):
        i,role=key;arr=solved[i] if kinds[i]=='line' else solved[i]['arc']
        return arr,0 if role=='start' else -1
    for keys in classes.values():
        xy=np.mean([endpoint(key)[0][endpoint(key)[1]] for key in keys],axis=0).tolist()
        for key in keys:
            arr,i=endpoint(key);arr[i]=xy[:]
    # Validate the actual serialized sketch, not the optimizer's pre-snap
    # vector. In particular, snapping arc endpoints can change its radius.
    actual=[]
    for e,k in zip(solved,kinds):
        if k=='line':
            if _norm(np.asarray(e[1])-e[0])<TOL:raise ValueError('Constraint snapping collapsed a line')
            actual.extend([*e[0],*e[1]])
        elif k=='circle':actual.extend(e['circle'])
        else:actual.extend(_arc(e['arc']))
    x=np.asarray(actual,float)
    final=residual(x)
    if not np.isfinite(final).all() or np.max(np.abs(final),initial=0)>TOL:
        raise ValueError('Conflicting constraints after exact endpoint snapping')
    constraints=persistent
    f=residual(x)
    if len(f):
        # Central differences reduce one-sided rank bias; reuse vectors
        # rather than allocating an identity matrix for each variable.
        jac=np.empty((len(f),len(x)))
        for i in range(len(x)):
            step=max(1e-6,abs(x[i])*1e-8)
            plus=x.copy();minus=x.copy();plus[i]+=step;minus[i]-=step
            jac[:,i]=(residual(plus)-residual(minus))/(2*step)
        _,singular,vh=np.linalg.svd(jac,full_matrices=True)
        rank=int(np.sum(singular>1e-5))
        null=vh[rank:]
        fixed=[bool(np.linalg.norm(null[:,s])<1e-5) for s in slices]
    else:
        rank=0;fixed=[False]*len(slices)
    return solved,{'rank':rank,'degrees_of_freedom':len(x)-rank,'max_residual':float(np.max(np.abs(f),initial=0)),'fixed_entities':fixed}


def solve_sketch_entities(entities, constraints, construction=None, drag=None, projected=None):
    """Resolve dimensioned reference lines before solving material geometry.

    A construction line is an anchored reference: its first endpoint stays
    fixed, and its undimensioned length/direction is preserved. Indexed
    centerline constraints follow the resulting reference, not a stale copy.
    Construction lines never participate in material-region detection.
    """
    axes=copy.deepcopy(construction or [])
    if not isinstance(axes,list) or len(axes)>100:
        raise ValueError('Invalid construction geometry')
    if not isinstance(constraints,list) or len(constraints)>200:
        raise ValueError('Invalid constraint count')
    material=[]
    settings={}
    for c in constraints:
        if not isinstance(c,dict):raise ValueError('Invalid constraint')
        kind=c.get('type')
        if kind not in ('construction_length','construction_angle'):
            material.append(copy.deepcopy(c));continue
        i=c.get('axis_index')
        if type(i) is not int or not 0<=i<len(axes):
            raise ValueError('Construction reference missing; reselect')
        values=settings.setdefault(i,{})
        if kind in values:raise ValueError('Duplicate construction dimension')
        value=float(c.get('value'))
        if not math.isfinite(value) or not (TOL<value<=1e6 if kind=='construction_length' else 0<=value<360):
            raise ValueError('Invalid construction dimension')
        values[kind]=value
    for i,values in settings.items():
        axis=axes[i]
        if not isinstance(axis,list) or len(axis)!=2:raise ValueError('Invalid construction line')
        a,b=map(_vec,axis);v=b-a
        if _norm(v)<=TOL:raise ValueError('Collapsed construction line')
        length=values.get('construction_length',_norm(v))
        theta=math.radians(values['construction_angle']) if 'construction_angle' in values else math.atan2(v[1],v[0])
        end=a+length*np.array([math.cos(theta),math.sin(theta)])
        axes[i]=[a.tolist(),_vec(end).tolist()]
    for c in material:
        if c.get('type')=='centerline_diameter' and 'axis_index' in c:
            i=c['axis_index']
            if type(i) is not int or not 0<=i<len(axes):raise ValueError('Centerline reference missing; reselect')
            c['axis']=copy.deepcopy(axes[i])
    if not entities and not material and drag is None:
        return [],axes,{'rank':0,'degrees_of_freedom':0,'max_residual':0.0,'fixed_entities':[]}
    solved,report=solve_entities(entities,material,drag=drag,projected=projected)
    return solved,axes,report
