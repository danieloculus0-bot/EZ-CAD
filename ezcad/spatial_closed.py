"""Coupled native 3D polylines. Plane-local variables, exact native anchors."""
import math
import numpy as np
from scipy.optimize import least_squares
import cadquery as cq

TOL = 1e-6

def solve_spatial_network(rows, seeds, frames, closing_length=None, *, closed=False, preserve_branch=False):
    """Solve all free endpoints together, with fixed references held constant.

    frames[i] is None for a fixed native reference, otherwise its CQ plane.
    Report numerical Jacobian mobility, not a proof of global rigidity.
    """
    if not (3 if closed else 2) <= len(rows) <= 40 or len(seeds)!=len(rows) or len(frames)!=len(rows):
        raise ValueError('Coupled 3D sketch requires 2–40 vertices (3 minimum for closure)')
    if not closed and closing_length is not None:
        raise ValueError('Closing length requires a closed 3D sketch')
    ids=[row['id'] for row in rows]
    index={key:i for i,key in enumerate(ids)}
    if len(index)!=len(rows):
        raise ValueError('Coupled 3D sketch requires unique vertices')
    coords=np.array([p.toTuple() for p in seeds],dtype=float)
    free=[i for i,p in enumerate(frames) if p is not None]
    origins={i:np.array(frames[i].origin.toTuple()) for i in free}
    bases={i:np.array([frames[i].xDir.toTuple(),frames[i].yDir.toTuple()]).T for i in free}
    x0=np.array([v for i in free for v in (bases[i].T@(coords[i]-origins[i]))])
    def positive(v):
        if type(v) not in (int,float) or not math.isfinite(v) or not TOL<v<=1e6:
            raise ValueError('Coupled 3D sketch length must be positive and finite')
        return float(v)
    rules=[]
    for i,row in enumerate(rows):
        if 'segment_constraint' not in row:continue
        c=row['segment_constraint']
        if i==0 or not isinstance(c,dict) or c.get('from')!=ids[i-1]:
            raise ValueError('Coupled 3D segment requires a valid start vertex')
        target=positive(c['length']) if 'length' in c else None
        direction=c.get('direction','free')
        axis=None; ref=None; angle=None
        if direction in ('parallel','antiparallel','perpendicular','angle'):
            ref=index.get(c.get('reference'),-1)
            if not 1<=ref<i:raise ValueError('Select an earlier reference segment')
            angle={'parallel':0.,'antiparallel':180.,'perpendicular':90.}.get(direction)
            if angle is None:angle=float(c.get('angle',float('nan')))
            if not math.isfinite(angle) or not 0<=angle<=180:
                raise ValueError('3D segment angle must be between 0 and 180 degrees')
        elif direction!='free':
            if not isinstance(direction,str) or len(direction)!=2 or direction[0] not in '+-' or direction[1] not in 'XYZUV':
                raise ValueError('Invalid signed 3D segment direction')
            if direction[1] in 'UV' and i not in bases:
                raise ValueError('Local direction requires a free endpoint plane')
            axis=(np.eye(3)['XYZ'.index(direction[1])] if direction[1] in 'XYZ' else bases[i][:,'UV'.index(direction[1])])*(1 if direction[0]=='+' else -1)
        if target is not None or axis is not None or ref is not None:
            rules.append((i,i-1,target,axis,ref,angle))
    if closing_length is not None:
        rules.append((0,len(rows)-1,positive(closing_length),None,None,None))
    scale=max(1.,float(np.max(np.ptp(coords,axis=0))),*(r[2] or 0. for r in rules))
    def positions(x):
        p=coords.copy()
        for j,i in enumerate(free):p[i]=origins[i]+bases[i]@x[2*j:2*j+2]
        return p
    # A seed-defined oriented bend in a free vertex's own plane distinguishes
    # mirror solutions without freezing distances or absolute coordinates.
    # At a singular straight bend the sign is undefined; never invent a side.
    def turn(p,i,j,k,n):
        a=p[j]-p[i];b=p[k]-p[j]
        return float(np.cross(a,b)@n)/max(1e-20,np.linalg.norm(a)*np.linalg.norm(b))
    guards=[]
    if preserve_branch:
        for j in range(len(rows)):
            if not closed and j in (0,len(rows)-1):continue
            i,k=(j-1)%len(rows),(j+1)%len(rows)
            frame=frames[j] or frames[k] or frames[i]
            if frame is None:continue
            n=np.array(frame.zDir.toTuple())
            sign=turn(coords,i,j,k,n)
            if abs(sign)>1e-4:guards.append((i,j,k,n,1. if sign>0 else -1.))
    def residual(x):
        p=positions(x);out=[]
        for i,j,target,axis,ref,angle in rules:
            d=p[i]-p[j];L=np.linalg.norm(d);u=d/max(L,1e-12)
            if target is not None:out.append((L-target)/scale)
            if axis is not None:
                if target is not None:
                    out.extend((d-target*axis)/scale)
                else:
                    out.extend(np.cross(d,axis)/scale);out.append(min(0.,float(d@axis))/scale)
            if ref is not None:
                v=p[ref]-p[ref-1];v=v/max(np.linalg.norm(v),1e-12)
                if angle in (0.,180.):
                    v=v*(1 if angle==0. else -1)
                    if target is not None:
                        out.extend((d-target*v)/scale)
                    else:
                        out.extend(np.cross(d,v)/scale);out.append(min(0.,float(d@v))/scale)
                else:
                    out.append(float(u@v)-math.cos(math.radians(angle)))
        out.extend(min(0.,sgn*turn(p,i,j,k,n)) for i,j,k,n,sgn in guards)
        return np.array(out)
    result=None
    if (rules or guards) and len(x0):
        result=least_squares(residual,x0,method='trf',ftol=1e-12,xtol=1e-12,gtol=1e-12,max_nfev=150)
        x=result.x
    else:x=x0
    p=positions(x)
    if not np.all(np.isfinite(p)) or np.max(np.abs(p))>1e6:
        raise ValueError('Coupled 3D sketch coordinates exceed valid bounds')
    if any(np.linalg.norm(p[i]-p[j])<=1e-7 for i in range(len(p)) for j in range(i)):
        raise ValueError('Coupled 3D sketch requires distinct vertices')
    if any(sgn*turn(p,i,j,k,n)<-1e-7 for i,j,k,n,sgn in guards):
        raise ValueError('Coupled 3D sketch would flip a preserved bend; adjust dimensions or disable Preserve bend side')
    for i,j,target,axis,ref,angle in rules:
        d=p[i]-p[j];L=np.linalg.norm(d);u=d/L
        if target is not None and abs(L-target)>TOL:
            raise ValueError('Coupled 3D sketch constraints conflict or did not converge')
        if axis is not None and (np.linalg.norm(np.cross(u,axis))>1e-7 or u@axis<0):
            raise ValueError('Coupled 3D sketch direction conflicts or did not converge')
        if ref is not None:
            v=p[ref]-p[ref-1];v=v/np.linalg.norm(v)
            actual=math.degrees(math.atan2(np.linalg.norm(np.cross(u,v)),float(u@v)))
            if abs(actual-angle)>1e-5:
                raise ValueError('Coupled 3D sketch angle conflicts or did not converge')
    rank=0
    if result is not None:
        # Inequality guards are branch selectors, not driving dimensions.
        jac=result.jac[:-len(guards)] if guards else result.jac
        singular=np.linalg.svd(jac,compute_uv=False)
        if len(singular):rank=int(np.sum(singular>max(1e-9,singular[0]*1e-7)))
    return [cq.Vector(*v) for v in p],int(len(x0)-rank)


def solve_closed_path(rows, seeds, frames, closing_length=None):
    """Compatibility wrapper for the existing closed-path API."""
    return solve_spatial_network(rows,seeds,frames,closing_length,closed=True)
