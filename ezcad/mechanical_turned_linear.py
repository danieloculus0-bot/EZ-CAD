"""Bounded piecewise-linear axial silhouette fitting."""
import numpy as np
import math


def linear_sections(mask,tolerance_px):
    if mask.ndim!=2 or min(mask.shape)<5 or mask.shape[1]>12000:
        raise ValueError('Invalid axial silhouette crop')
    widths=[]; centers=[]
    for col in mask.T:
        idx=np.flatnonzero(col)
        if len(idx)<5 or idx[-1]-idx[0]+1!=len(idx):
            raise ValueError('Unresolved opening or disconnected axial profile')
        widths.append(float(len(idx)));centers.append(float((idx[0]+idx[-1])/2))
    if max(abs(c-np.median(centers)) for c in centers)>tolerance_px:
        raise ValueError('Silhouette is not symmetric about a common straight axis')
    y=np.asarray(widths); n=len(y); x=np.arange(n,dtype=float)+.5
    minimum=max(8,math.ceil(4*tolerance_px)); runs=[]
    # Large one-pixel discontinuities are shoulders, not interpolated slopes.
    breaks=[0]+(np.flatnonzero(abs(np.diff(y))>2*tolerance_px)+1).tolist()+[n]
    def fit(a,b,depth=0):
        if depth>16 or b-a<minimum:raise ValueError('Unresolved short axial transition')
        slope,offset=np.polyfit(x[a:b],y[a:b],1)
        residual=abs(y[a:b]-(slope*x[a:b]+offset))
        if residual.max()<=tolerance_px:
            d0=float(slope*a+offset);d1=float(slope*b+offset)
            if abs(d1-d0)<=2*tolerance_px:
                d0=d1=float(np.median(y[a:b]))
            runs.append({'start':a,'end':b,'diameter_start_px':d0,'diameter_end_px':d1})
            if len(runs)>16:raise ValueError('Too many linear transitions')
            return
        chord=np.linspace(y[a],y[b-1],b-a)
        candidates=np.arange(a+minimum,b-minimum+1)
        if not len(candidates):raise ValueError('Unresolved curved or short transition')
        k=int(candidates[np.argmax(abs(y[candidates]-chord[candidates-a]))])
        fit(a,k,depth+1);fit(k,b,depth+1)
    for a,b in zip(breaks,breaks[1:]):fit(a,b)
    for a,b in zip(runs,runs[1:]):
        if b['start'] not in breaks:
            if abs(a['diameter_end_px']-b['diameter_start_px'])>2*tolerance_px:
                raise ValueError('Unresolved continuous transition')
            v=(a['diameter_end_px']+b['diameter_start_px'])/2
            a['diameter_end_px']=b['diameter_start_px']=v
    for run in runs:
        a,b=run.pop('start'),run.pop('end');d0,d1=run['diameter_start_px'],run['diameter_end_px']
        predicted=d0+(d1-d0)*(x[a:b]-a)/(b-a)
        residual=float(max(abs(predicted-y[a:b])))
        if min(d0,d1)<=2*tolerance_px or residual>2*tolerance_px:
            raise ValueError('Linear profile exceeds raster residual allowance')
        run['length_px']=b-a
        run['max_residual_px']=residual
        run['continuous_from_previous']=a not in breaks
    return runs
