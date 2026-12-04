"""Bounded subvoxel refinement for export-sized indexed isosurfaces."""
import numpy as np


def refine_large(vertices, faces, query, radius, resolution, threshold, batch=16384):
    if type(batch) is not int or not 1 <= batch <= 65536 or type(resolution) is not int or not 2 <= resolution <= 384:
        raise ValueError('Invalid refinement batch or resolution')
    if any(type(x) not in (int,float) or not np.isfinite(x) for x in (radius,threshold)) or radius<=0:
        raise ValueError('Invalid density domain')
    v=np.asarray(vertices,dtype=np.float64);f=np.asarray(faces)
    if v.ndim!=2 or v.shape[1]!=3 or not 4<=len(v)<=1_000_000 or not np.isfinite(v).all() or f.ndim!=2 or f.shape[1]!=3 or not 4<=len(f)<=1_000_000 or f.dtype.kind not in 'iu' or f.min()<0 or f.max()>=len(v):
        raise ValueError('Invalid or over-budget indexed surface')
    step=2*radius/(resolution-1);queries=0;largest_batch=0;eligible=0
    def sample(p):
        nonlocal queries,largest_batch
        if len(p)>batch:raise ValueError('Query batch exceeded')
        y=np.asarray(query(p.astype(np.float32)),dtype=np.float64).reshape(-1)
        if len(y)!=len(p) or not np.isfinite(y).all():raise ValueError('Invalid refinement density query')
        queries+=len(y);largest_batch=max(largest_batch,len(y));return y-threshold
    def slices(n):
        for i in range(0,n,batch):yield slice(i,min(i+batch,n))
    before=np.empty(len(v));delta=np.zeros_like(v)
    for s in slices(len(v)):
        p=v[s];old=np.abs(sample(p));before[s]=old
        grid=(p+radius)/step;nearest=np.rint(grid);fractional=np.abs(grid-nearest)>.001
        ids=np.flatnonzero(fractional.sum(axis=1)==1)
        if not len(ids):continue
        axes=np.argmax(fractional[ids],axis=1);lo=nearest[ids].copy();hi=lo.copy();ix=np.arange(len(ids))
        lo[ix,axes]=np.floor(grid[ids,axes]);hi[ix,axes]=lo[ix,axes]+1
        valid=np.all((lo>=0)&(hi<=resolution-1),axis=1)
        ids=ids[valid];lo=lo[valid]*step-radius;hi=hi[valid]*step-radius
        if not len(ids):continue
        lv=sample(lo);hv=sample(hi);bracket=lv*hv<0
        ids,lo,hi,lv=ids[bracket],lo[bracket],hi[bracket],lv[bracket];eligible+=len(ids)
        if not len(ids):continue
        for _ in range(7):
            mid=(lo+hi)/2;mv=sample(mid);same=lv*mv>0
            lo[same]=mid[same];lv[same]=mv[same];hi[~same]=mid[~same]
        proposal=(lo+hi)/2;d=proposal-p[ids];length=np.linalg.norm(d,axis=1)
        d*=np.minimum(1,.5*step/np.maximum(length,1e-30))[:,None]
        better=np.abs(sample(p[ids]+d))<old[ids];delta[s.start+ids[better]]=d[better]
    def bad_vertices(factor):
        bad=np.zeros(len(v),bool)
        for s in slices(len(f)):
            ix=f[s];p=v[ix];q=p+factor*delta[ix]
            a=np.cross(p[:,1]-p[:,0],p[:,2]-p[:,0]);b=np.cross(q[:,1]-q[:,0],q[:,2]-q[:,0]);a2=np.einsum('ij,ij->i',a,a)
            if np.any(a2<=0):raise ValueError('Degenerate input triangle')
            fail=np.einsum('ij,ij->i',a,b)<.05*a2
            bad[ix[fail].ravel()]=True
        return bad
    for _ in range(4):
        bad=bad_vertices(1.)
        if not bad.any():break
        delta[bad]=0
    accepted=v.copy();after=before;factor=0.;p95=float(np.percentile(before,95))
    for scale in (1.,.5,.25,.125):
        if bad_vertices(scale).any():continue
        residual=np.empty(len(v))
        for s in slices(len(v)):residual[s]=np.abs(sample(v[s]+scale*delta[s]))
        if residual.mean()<before.mean() and np.percentile(residual,95)<=p95:
            accepted=v+scale*delta;after=residual;factor=scale;break
    displacement=np.linalg.norm(accepted-v,axis=1)
    return accepted,{'method':'batched_bracketed_grid_edge_roots','eligible_edges':eligible,'moved_vertices':int(np.count_nonzero(displacement>1e-10)), 'vertex_count':len(v),'triangle_count':len(f),'mean_density_residual_before':float(before.mean()),'mean_density_residual_after':float(after.mean()),'p95_density_residual_before':p95,'p95_density_residual_after':float(np.percentile(after,95)),'max_displacement_engine_units':float(displacement.max()),'grid_spacing_engine_units':step,'accepted_step_factor':factor,'faces_unchanged':True,'query_samples':queries,'max_query_batch':largest_batch,'max_triangle_batch':min(batch,len(f)),'physical_accuracy_verified':False}
