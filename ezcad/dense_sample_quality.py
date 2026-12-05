"""Deterministic spatial sampling and heuristic confidence for dense evidence."""
import numpy as np


def agreement_weights(distance,tolerance,pixel_spacing,span):
    d=np.asarray(distance,float)
    if not np.isfinite(d).all() or np.any(d<0) or not np.isfinite([tolerance,pixel_spacing,span]).all() or min(tolerance,pixel_spacing,span)<=0:
        raise ValueError('Invalid dense sample confidence inputs')
    agreement=np.clip(1-d/tolerance,0.,1.)
    resolution=min(1.,.005*span/pixel_spacing)
    return np.clip((.2+.8*agreement)*resolution,.05,1.)


def select(points,quality,ids,span):
    p=np.asarray(points,float);q=np.asarray(quality,float);ids=np.asarray(ids,int)
    if p.shape!=(len(ids),3) or q.shape!=(len(ids),) or not np.isfinite(p).all() or not np.isfinite(q).all() or np.any((q<=0)|(q>1)) or not np.isfinite(span) or span<=0:
        raise ValueError('Invalid adaptive sample candidates')
    if not len(ids):return np.empty(0,int),0
    budget=min(len(ids),int(np.clip(round(64+192*float(np.median(q))),64,256)))
    # Spatially stratify the actual geometry, not the arbitrary mesh index order.
    # Choose one high-confidence sample per cell, then progressively fill gaps.
    order=np.lexsort((ids,-q));picked=[];chosen=set()
    for cell_size in (.08,.04,.02,.01):
        occupied=set();cells=np.floor((p-p.min(0))/(span*cell_size)).astype(np.int64)
        for i in picked:occupied.add(tuple(cells[i]))
        for i in order:
            cell=tuple(cells[i])
            if int(i) in chosen or cell in occupied:continue
            picked.append(int(i));chosen.add(int(i));occupied.add(cell)
            if len(picked)>=budget:return np.asarray(picked),budget
    for i in order:
        if int(i) not in chosen:picked.append(int(i))
        if len(picked)>=budget:break
    return np.asarray(picked),budget
