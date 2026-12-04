"""Exact projected-triangle candidate bins with bounded two-axis filtering."""
import numpy as np


def candidates(lo,hi,pixels,indices=None,tile=16,work_limit=30_000_000):
    """Yield (triangle indices, ray indices); inclusive tile boundaries.

    The previous implementation scanned every triangle for every occupied tile.
    Filter each horizontal strip once, then filter only its triangles per tile.
    Candidate sets and exact perspective intersection math are unchanged.
    """
    lo,hi,pixels=map(np.asarray,(lo,hi,pixels))
    if lo.shape!=hi.shape or lo.ndim!=2 or lo.shape[1]!=2 or pixels.ndim!=2 or pixels.shape[1]!=2:
        raise ValueError('Invalid projected bounds')
    if not all(np.isfinite(a).all() for a in (lo,hi,pixels)):
        raise ValueError('Nonfinite projected coordinates')
    rows={}
    ids=range(len(pixels)) if indices is None else indices
    for j in ids:
        x,y=map(int,np.floor(pixels[j]/tile))
        rows.setdefault(y,{}).setdefault(x,[]).append(j)
    work=0
    for y,columns in rows.items():
        work+=len(lo)
        if work>work_limit:raise ValueError('Projected visibility exceeds work budget; reduce mesh resolution')
        strip=np.flatnonzero((lo[:,1]<=tile*(y+1))&(hi[:,1]>=tile*y))
        for x,group in columns.items():
            work+=len(strip)
            if work>work_limit:raise ValueError('Projected visibility exceeds work budget; reduce mesh resolution')
            faces=strip[(lo[strip,0]<=tile*(x+1))&(hi[strip,0]>=tile*x)]
            work+=len(faces)*len(group)
            if work>work_limit:raise ValueError('Projected visibility exceeds work budget; reduce mesh resolution')
            yield faces,group
