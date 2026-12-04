import math
import numpy as np


def discover_spans(mask,tol,circle,radial):
    """Bounded minimum-span search; returned proposals still require full fit validation."""
    if mask.ndim!=2 or min(mask.shape)<5 or mask.shape[1]>12000:
        raise ValueError('Invalid axial silhouette crop')
    n=mask.shape[1]; minimum=math.ceil(max(8,4*tol))
    if n<minimum:raise ValueError('Axial profile is too short')
    y=np.count_nonzero(mask,axis=0).astype(float)/2
    x=np.arange(n,dtype=float)+.5
    stride=max(1,math.ceil(n/64)); grid=sorted(set(range(0,n,stride))|{n})
    best={0:(0,0.,[])}
    for b in grid[1:]:
        options=[]
        for a in grid:
            if a>=b:break
            if a not in best or b-a<minimum or best[a][0]>=16:continue
            q=np.column_stack((x[a:b],y[a:b])); span=b-a
            m,k=np.polyfit(q[:,0],q[:,1],1)
            pred=m*q[:,0]+k; residual=float(np.max(abs(pred-q[:,1])))
            kind='line'
            if residual>tol*.8:
                try:
                    c=circle(q); v=radial(c,[a,(a+b)/2,b]); pred=radial(c,q[:,0]);residual=float(np.max(abs(pred-q[:,1])))
                    if abs(v[1]-(v[0]+v[2])/2)<=2*tol or min(v)<=0:continue
                    kind='arc'
                except (ValueError,np.linalg.LinAlgError):continue
            if residual>tol*.8:continue
            count,cost,path=best[a]
            options.append((count+1,cost+float(np.mean((pred-q[:,1])**2))*span, path+[{'end_px':b,'kind':kind}]))
        if options:best[b]=min(options,key=lambda p:(p[0],p[1]))
    if n not in best:raise ValueError('No bounded automatic line/arc partition; select reviewed spans')
    return best[n][2]


def junctions(fits,tolerance_deg):
    def angle(f,p):
        if f['kind']=='line':
            a,b=f['start'],f['end'];return math.atan2(b[1]-a[1],b[0]-a[0])
        z,r=p;cz,cr,_,sign=f['circle']
        return math.atan2(-sign*(z-cz),abs(r-cr))
    out=[]
    for i,(a,b) in enumerate(zip(fits,fits[1:]),1):
        delta=abs(math.degrees(angle(a,a['end'])-angle(b,b['start'])))
        out.append({'after_segment':i,'angle_mismatch_deg':delta,
                    'status':'tangent_candidate' if delta<=tolerance_deg else 'angular_junction'})
    return out
