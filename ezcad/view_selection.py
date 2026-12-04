"""Calibrated silhouette coherence checks and hull-driven view selection.

Two measurable steps run before the visual hull, on the same camera
conventions as ezcad.visual_hull:

1. Leave-one-out silhouette coherence. With exact calibration and masks,
   every silhouette pixel's viewing ray must pass through the visual hull of
   the other views. For each view we cast rays through a deterministic sample
   of its silhouette pixels and measure how far each ray misses the other
   views' hull (in mm, from the same depth-scaled silhouette distance fields
   the hull uses). A view is incoherent when too many of its rays miss by
   more than the sampling and mask-quantisation tolerance. Blame is assigned
   by exclusion: the view whose removal leaves the remaining views most
   coherent is rejected, one at a time and at most a minority of views. This
   catches pose errors and over- or under-segmented masks; it cannot detect
   errors that keep all silhouettes mutually consistent (for example a common
   scale error).

2. Greedy carving selection. The visual hull of a subset is the bounds box
   minus the union of the volumes each view carves away, so maximising carved
   volume is a monotone submodular maximum-coverage problem and greedy
   selection is within (1 - 1/e) of the best subset of the same size on the
   sampled grid. Because every view's hull contains the true object when the
   silhouettes are coherent, carved volume is exactly the reduction of the
   hull's excess volume over the object.

No learned model, no image content beyond binary masks, no claim of
physical accuracy.
"""
import numpy as np
from scipy.ndimage import distance_transform_edt

MAX_CANDIDATES=24
OPTIONS={'count','resolution','reject_inconsistent','max_incoherent_fraction','tolerance_px'}


def _bounds(bounds):
    bounds=np.asarray(bounds,dtype=float)
    if bounds.shape!=(2,3) or not np.isfinite(bounds).all() or np.max(np.abs(bounds))>1e6 or np.any(bounds[1]<=bounds[0]):
        raise ValueError('Invalid reconstruction bounds')
    return bounds


def _grid(bounds, resolution):
    axes=[np.linspace(lo,hi,resolution) for lo,hi in zip(*bounds)]
    x,y,z=np.meshgrid(*axes,indexing='ij')
    return np.column_stack([x.ravel(),y.ravel(),z.ravel()])


def carving_occupancy(prepared, bounds, resolution=64):
    """Per-view boolean grid: True where the point projects inside that silhouette."""
    pts=_grid(bounds,resolution);occ=np.empty((len(prepared),len(pts)),bool)
    from .visual_hull import sample_view
    for i,view in enumerate(prepared):
        for start in range(0,len(pts),131072):
            occ[i,start:start+131072]=sample_view(view,pts[start:start+131072],bounds)>=0
    return occ


def greedy_carving(occupancy, count, candidates=None):
    """Greedy maximum-coverage order of views by additional carved grid volume."""
    candidates=list(range(len(occupancy))) if candidates is None else list(candidates)
    hull=np.ones(occupancy.shape[1],bool);order=[];remaining=list(candidates);counts=[]
    while remaining and len(order)<count:
        sizes=[int(np.count_nonzero(hull&occupancy[i])) for i in remaining]
        k=int(np.argmin(sizes))  # ties resolve to the earliest candidate
        i=remaining.pop(k);order.append(i);hull&=occupancy[i];counts.append(sizes[k])
    return order,counts


def _ray_points(view, mask, bounds, max_boundary, max_interior, samples):
    """World points along rays through a deterministic subset of silhouette pixels."""
    camera,_,perspective=view
    inside=distance_transform_edt(mask)
    def stride(flat,limit):
        if len(flat)<=limit:return flat
        return flat[np.linspace(0,len(flat)-1,limit).round().astype(int)]
    rim=stride(np.flatnonzero((inside>0)&(inside<=1.5)),max_boundary)
    core=stride(np.flatnonzero(inside>1.5),max_interior)
    flat=np.unique(np.concatenate([rim,core]))
    rows,cols=np.unravel_index(flat,mask.shape)
    if perspective:
        M=camera[:,:3];Minv=np.linalg.inv(M);origin=-Minv@camera[:,3]
        d=np.column_stack([cols,rows,np.ones(len(cols))])@Minv.T
        origins=np.broadcast_to(origin,d.shape)
    else:
        A=camera[:,:3];normal=np.cross(A[0],A[1]);origins=(np.column_stack([cols,rows])-camera[:,3])@np.linalg.pinv(A).T
        d=np.broadcast_to(normal,origins.shape)
    d=d/np.linalg.norm(d,axis=1)[:,None]
    with np.errstate(divide='ignore',invalid='ignore'):
        t0=(bounds[0]-origins)/d;t1=(bounds[1]-origins)/d
    near=np.nanmax(np.minimum(t0,t1),axis=1);far=np.nanmin(np.maximum(t0,t1),axis=1)
    if perspective:near=np.maximum(near,0)
    hits=far>near
    near=np.where(hits,near,0);far=np.where(hits,far,0)
    t=near[:,None]+(far-near)[:,None]*np.linspace(0,1,samples)[None,:]
    points=origins[:,None,:]+t[...,None]*d[:,None,:]
    return points,hits,(far-near)/(samples-1)


def _footprint(prepared, bounds):
    """Largest world size (mm) of one silhouette pixel anywhere inside the bounds."""
    from itertools import product
    corners=np.asarray(list(product(*zip(bounds[0],bounds[1]))));out=0.
    for camera,_,perspective in prepared:
        normal=camera[2,:3] if perspective else None
        u=camera[0,:3]-((camera[0,:3]@normal)*normal if perspective else 0)
        scale=np.linalg.norm(u)
        out=max(out,float(np.max(corners@normal+camera[2,3]))/scale if perspective else 1/scale)
    return out


class Coherence:
    """Precomputed leave-one-out ray evidence for every view against every other view."""

    def __init__(self, prepared, masks, bounds, tolerance_px=1., max_boundary=256, max_interior=128, samples=80):
        from .visual_hull import sample_view
        self.n=len(prepared);self.evidence=[];self.hits=[];self.tolerance=[]
        footprint=_footprint(prepared,bounds)
        for i,(view,mask) in enumerate(zip(prepared,masks)):
            points,hits,spacing=_ray_points(view,np.asarray(mask,bool),bounds,max_boundary,max_interior,samples)
            flat=points.reshape(-1,3);rows=np.full((self.n,)+points.shape[:2],np.inf,np.float32)
            for j,other in enumerate(prepared):
                if j!=i:rows[j]=sample_view(other,flat,bounds).reshape(points.shape[:2])
            self.evidence.append(rows);self.hits.append(hits)
            # The field is close to 1-Lipschitz in mm, so half the ray step bounds the sampling miss.
            self.tolerance.append(.5*spacing+tolerance_px*footprint)
        self.footprint_mm=footprint

    def misses(self, i, active):
        """Per-ray distance (mm) by which view i's silhouette rays miss the hull of active views other than i."""
        others=[j for j in active if j!=i]
        if not others:return np.zeros(len(self.hits[i]))
        best=np.max(np.min(self.evidence[i][others],axis=0),axis=1)
        return np.where(self.hits[i],-best,np.inf)

    def score(self, i, active):
        miss=self.misses(i,active)
        return float(np.mean(miss>self.tolerance[i]))

    def exclusion_scores(self, active):
        """scores[a,b]: incoherent fraction of view active[b] once view active[a] is also excluded.

        Uses the smallest and second-smallest other-view evidence per ray sample,
        so one pass per view covers every single-view exclusion.
        """
        active=list(active);n=len(active);out=np.zeros((n,n))
        for b,i in enumerate(active):
            others=[j for j in active if j!=i]
            if len(others)<2:continue
            E=self.evidence[i][others];part=np.partition(E,1,axis=0);arg=np.argmin(E,axis=0)
            for a,k in enumerate(active):
                if k==i:continue
                values=np.where(arg==others.index(k),part[1],part[0])
                miss=np.where(self.hits[i],-values.max(axis=1),np.inf)
                out[a,b]=np.mean(miss>self.tolerance[i])
        return out

    def report(self, i, active):
        miss=self.misses(i,active);bad=miss>self.tolerance[i];finite=np.where(np.isfinite(miss),miss,np.nan)
        return {'view':i,'sampled_rays':int(len(miss)),'incoherent_ray_fraction':float(np.mean(bad)),
                'max_miss_mm':float(np.nanmax(np.maximum(finite,0))) if np.isfinite(finite).any() else None,
                'rays_outside_bounds':int(np.count_nonzero(~self.hits[i]))}


def reject_incoherent(coherence, candidates, max_fraction=.02, max_rejections=None):
    """Remove views one at a time by exclusion blame until all remaining views are coherent."""
    active=list(candidates);rejected=[]
    if max_rejections is None:max_rejections=(len(active)-1)//3
    while True:
        scores=[coherence.score(i,active) for i in active]
        if max(scores)<=max_fraction or len(rejected)>=max_rejections or len(active)<=3:
            return active,rejected,scores
        best=None;table=coherence.exclusion_scores(active)
        for a,k in enumerate(active):
            s=np.delete(table[a],a)
            key=(float(s.max()),float(s.sum()))
            if best is None or key<best[0]:best=(key,k)
        if best[0][0]>=max(scores):
            return active,rejected,scores  # no single exclusion improves agreement
        active.remove(best[1]);rejected.append({'view':best[1],'worst_remaining_fraction_after':best[0][0],'worst_fraction_before':max(scores)})


def select_views(masks, cameras, bounds, count=None, resolution=64, reject_inconsistent=True,
                 max_incoherent_fraction=.02, tolerance_px=1.):
    """Return (selected indices in input order, receipt) for calibrated silhouettes."""
    from .visual_hull import prepare_views
    if not 3<=len(masks)==len(cameras)<=MAX_CANDIDATES:raise ValueError(f'Require 3–{MAX_CANDIDATES} calibrated candidate views')
    if count is None:count=min(12,len(masks))
    if type(count) is not int or not 3<=count<=12:raise ValueError('Select 3–12 views')
    if type(resolution) is not int or resolution not in (32,48,64,96):raise ValueError('Choose selection grid 32, 48, 64 or 96')
    if type(reject_inconsistent) is not bool:raise ValueError('Invalid incoherent view rejection flag')
    for value,lo,hi in ((max_incoherent_fraction,0,.5),(tolerance_px,.25,8)):
        if type(value) not in (int,float) or not np.isfinite(value) or not lo<=value<=hi:raise ValueError('Invalid coherence tolerance')
    bounds=_bounds(bounds)
    prepared,normals,camera_types=prepare_views(masks,cameras,bounds)
    candidates=list(range(len(masks)))
    coherence=Coherence(prepared,masks,bounds,tolerance_px)
    if reject_inconsistent:
        candidates,rejected,_=reject_incoherent(coherence,candidates,max_incoherent_fraction)
    else:rejected=[]
    per_view=[coherence.report(i,candidates) for i in candidates]
    incoherent=[r['view'] for r in per_view if r['incoherent_ray_fraction']>max_incoherent_fraction]
    if reject_inconsistent and incoherent:
        raise ValueError('Calibrated silhouettes disagree beyond tolerance after rejecting a minority of views; check camera poses and masks')
    occupancy=carving_occupancy(prepared,bounds,resolution)
    order,counts=greedy_carving(occupancy,count,candidates)
    if np.linalg.matrix_rank(np.asarray([normals[i] for i in order]),tol=.05)<3:
        raise ValueError('Selected views lack three independent camera directions')
    _,all_counts=greedy_carving(occupancy,len(candidates),candidates)
    cell=float(np.prod((bounds[1]-bounds[0])/(resolution-1)));box=occupancy.shape[1]
    carved_all=box-all_counts[-1];carved_selected=box-counts[-1]
    selected=sorted(order)
    return selected,{'method':'leave_one_out_silhouette_coherence_and_greedy_carving',
        'candidates':len(masks),'selected':selected,'selection_order':order,
        'rejected_incoherent':rejected,'coherence':per_view,
        'coherence_tolerance_mm':float(np.max([coherence.tolerance[i].max() for i in range(len(masks))])),
        'pixel_footprint_mm':coherence.footprint_mm,'max_incoherent_fraction':max_incoherent_fraction,
        'grid_resolution':resolution,'hull_volume_by_step_mm3':[c*cell for c in counts],
        'hull_volume_all_coherent_mm3':all_counts[-1]*cell,
        'carved_fraction_of_all_coherent':1. if carved_all==0 else carved_selected/carved_all,
        'camera_types':[camera_types[i] for i in selected],
        'limitations':'Grid-sampled carving and ray-sampled coherence on supplied calibration; coherent silhouettes can still share a common calibration or scale error. Not physical accuracy verification.'}
