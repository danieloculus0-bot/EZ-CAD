"""Coarse-to-fine scalar sampling with exact crossing-cell verification.

This is an experimental heuristic for unknown neural fields, not a certified
bound on unseen features. It reduces queries, not dense lattice storage.
"""
import numpy as np


def sample_field(resolution, query, threshold, stride=8, margin=1., block_size=65536, audit=True):
    """Query accepts Nx3 float32 positions on [0,1]^3, returns N densities."""
    if type(resolution) is not int or not 32 <= resolution <= 384:
        raise ValueError('Adaptive resolution must be 32–384')
    if type(stride) is not int or stride not in (4,8) or type(block_size) is not int or not 1<=block_size<=65536:
        raise ValueError('Invalid adaptive sampling bounds')
    if any(type(x) not in (float,int) or not np.isfinite(x) for x in (threshold,margin)) or not 0<margin<=10:
        raise ValueError('Invalid adaptive density tolerance')
    if type(audit) is not bool:raise ValueError('Invalid independent probe audit flag')
    n=resolution;axis=np.linspace(0,1,n,dtype=np.float32)
    knots=np.unique(np.r_[np.arange(0,n,stride),n-1]);centers=(knots[:-1]+knots[1:])//2
    queries=0;max_batch=0
    def evaluate(i,j,k):
        nonlocal queries,max_batch
        points=np.column_stack((axis[i],axis[j],axis[k]))
        y=np.asarray(query(points),dtype=np.float32).reshape(-1)
        if len(y)!=len(points) or not np.isfinite(y).all():raise ValueError('Invalid density query')
        queries+=len(y);max_batch=max(max_batch,len(y));return y
    def lattice(indices):
        m=len(indices);out=np.empty(m**3,np.float32)
        for start in range(0,len(out),block_size):
            ids=np.arange(start,min(start+block_size,len(out)))
            out[start:start+len(ids)]=evaluate(indices[ids//(m*m)],indices[ids//m%m],indices[ids%m])
        return out.reshape((m,)*3)
    coarse=lattice(knots);mid=lattice(centers)
    corners=[coarse[i:i+len(centers),j:j+len(centers),k:k+len(centers)] for i in (0,1) for j in (0,1) for k in (0,1)]
    lo=np.minimum.reduce([mid,*corners]);hi=np.maximum.reduce([mid,*corners])
    seed=(lo<=threshold+margin)&(hi>=threshold-margin)
    # One coarse-cell halo around possible crossings. Exact samples on shared boundaries.
    def halo(seeds):
        padded=np.pad(seeds,1);m=len(centers);active=np.zeros_like(seeds)
        for i in range(3):
            for j in range(3):
                for k in range(3):active|=padded[i:i+m,j:j+m,k:k+m]
        return active
    active=halo(seed);audit_queries=0;discovered=0;audited_cells=0;observed=[]
    if audit:
        # Sample eight distinct quarter-cell positions outside the original halo.
        # Skip short terminal cells; full boundary sampling still applies.
        widths=np.diff(knots);full=widths>=4
        cells=np.argwhere(~active & full[:,None,None] & full[None,:,None] & full[None,None,:])
        audited_cells=len(cells);old_queries=queries
        for start in range(0,len(cells),block_size):
            c=cells[start:start+block_size];key=tuple(c.T)
            low=lo[key].copy();high=hi[key].copy()
            for a in (1,3):
                for b in (1,3):
                    for d in (1,3):
                        ijk=knots[c]+widths[c]*np.array([a,b,d])//4
                        values=evaluate(*ijk.T)
                        low=np.minimum(low,values);high=np.maximum(high,values)
                        observed.append((ijk,values))
            found=(low<=threshold+margin)&(high>=threshold-margin)
            seed[tuple(c[found].T)]=True;discovered+=int(found.sum())
        audit_queries=queries-old_queries;active=halo(seed)
    # Nearest lower coarse corner gives a same-sign placeholder in inactive cells.
    lower=np.searchsorted(knots,np.arange(n),side='right')-1
    field=coarse[lower[:,None,None],lower[None,:,None],lower[None,None,:]]
    exact=np.zeros((n,n,n),bool);needed=np.zeros_like(exact)
    field[np.ix_(knots,knots,knots)]=coarse;exact[np.ix_(knots,knots,knots)]=True
    field[np.ix_(centers,centers,centers)]=mid;exact[np.ix_(centers,centers,centers)]=True
    for ijk,values in observed:
        field[tuple(ijk.T)]=values;exact[tuple(ijk.T)]=True
    for i,j,k in np.argwhere(active):needed[knots[i]:knots[i+1]+1,knots[j]:knots[j+1]+1,knots[k]:knots[k+1]+1]=True
    # Always evaluate all outer lattice faces to detect domain clipping.
    needed[[0,-1],:,:]=True;needed[:,[0,-1],:]=True;needed[:,:,[0,-1]]=True
    def fill(all_points=False):
        values=field.ravel();known=exact.ravel();wanted=needed.ravel()
        for start in range(0,len(values),block_size):
            end=min(start+block_size,len(values));mask=~known[start:end]
            if not all_points:mask &= wanted[start:end]
            ids=start+np.flatnonzero(mask)
            if not len(ids):continue
            values[ids]=evaluate(ids//(n*n),ids//n%n,ids%n);known[ids]=True
    fill()
    # Require all eight corners of every represented crossing cell to be exact.
    # This does not prove that an unprobed inactive cell contains no hidden surface.
    def unresolved():
        for start in range(0,n-1,8):
            end=min(start+8,n-1);shape=(end-start,n-1,n-1)
            inside=np.zeros(shape,bool);outside=np.zeros(shape,bool);all_exact=np.ones(shape,bool)
            for i in (0,1):
                for j in (0,1):
                    for k in (0,1):
                        sl=(slice(start+i,end+i),slice(j,n-1+j),slice(k,n-1+k));a=field[sl]
                        inside|=a>=threshold;outside|=a<=threshold;all_exact&=exact[sl]
            if np.any(inside&outside&~all_exact):return True
        return False
    fallback=unresolved()
    if fallback:fill(True)
    if unresolved():raise ValueError('Unresolved surface crossing')
    return field,{'method':'coarse_to_fine_exact_crossing_cells','grid_resolution':n,'uniform_samples':n**3,'query_samples':queries,'exact_lattice_samples':int(exact.sum()),'query_savings_fraction':1-queries/n**3,'seed_cells':int(seed.sum()),'active_cells':int(active.sum()),'coarse_cells':int(active.size),'coarse_stride':stride,'independent_probe_audit':audit,'audited_cells':audited_cells,'audit_queries':audit_queries,'audit_discovered_cells':discovered,'density_margin':margin,'max_query_batch':max_batch,'uniform_fallback':bool(fallback),'represented_crossing_cells_exact':True,'hidden_features_certified':False,'dense_field_bytes':field.nbytes,'limitation':'Unprobed features may be missed; represented crossing cells have exact sampled corners. Not a certified neural-field approximation.'}
