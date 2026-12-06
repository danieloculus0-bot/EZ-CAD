"""Area-sampled mesh visibility and complementary capture ranking.
Visibility is conditional on the current mesh, not proof of measured depth.
"""
import numpy as np


class Visibility:
    def __init__(self,mesh):
        self.center=np.asarray(mesh.bounds).mean(0)
        self.scale=float(max(mesh.extents))
        if self.scale<=0:raise ValueError('Degenerate coverage mesh')
        self.tri=(np.asarray(mesh.triangles)-self.center)/self.scale
        self.lo=self.tri.min(1);self.hi=self.tri.max(1)
        self.mid=(self.lo+self.hi)*.5
        self.root=self._build(np.arange(len(self.tri)))

    def _build(self,ids):
        lo=self.lo[ids].min(0);hi=self.hi[ids].max(0)
        if len(ids)<=32:return (lo,hi,ids,None)
        axis=int(np.argmax(hi-lo));order=ids[np.argsort(self.mid[ids,axis],kind='stable')]
        n=len(order)//2
        return (lo,hi,self._build(order[:n]),self._build(order[n:]))

    def occluded(self,camera,points):
        o=(np.asarray(camera)-self.center)/self.scale
        d=(np.asarray(points)-camera)/self.scale
        hits=np.zeros(len(d),bool)
        def visit(node,ids):
            lo,hi,left,right=node
            ids=ids[~hits[ids]]
            if not len(ids):return
            ray=d[ids];parallel=abs(ray)<1e-12
            safe=np.where(parallel,1.,ray)
            t1=(lo-o)/safe;t2=(hi-o)/safe
            near=np.where(parallel,-np.inf,np.minimum(t1,t2)).max(1)
            far=np.where(parallel,np.inf,np.maximum(t1,t2)).min(1)
            outside=np.any(parallel&((o<lo)|(o>hi)),axis=1)
            ids=ids[(~outside)&(far>=np.maximum(near,0))&(near<1-1e-6)]
            if not len(ids):return
            if right is not None:
                visit(left,ids);visit(right,ids);return
            tri=self.tri[left];e1=tri[:,1]-tri[:,0];e2=tri[:,2]-tri[:,0]
            ray=d[ids,None,:];cross=np.cross(ray,e2)
            det=np.sum(e1*cross,axis=2);valid=abs(det)>1e-12
            inv=np.divide(1.,det,out=np.zeros_like(det),where=valid)
            rel=o-tri[:,0];u=np.sum(rel*cross,axis=2)*inv
            q=np.cross(rel,e1);v=np.sum(ray*q,axis=2)*inv
            t=np.sum(e2*q,axis=1)*inv
            hits[ids]|=np.any(valid&(u>=-1e-9)&(v>=-1e-9)&(u+v<=1+1e-9)&(t>1e-7)&(t<1-1e-6),axis=1)
        visit(self.root,np.arange(len(d)))
        return hits


def sample(mesh,budget=1024):
    area=np.asarray(mesh.area_faces,float);total=area.sum()
    if not np.isfinite(total) or total<=0 or not 16<=budget<=2048:raise ValueError('Invalid coverage sample budget')
    ids=np.searchsorted(np.cumsum(area),(np.arange(budget)+.5)*total/budget)
    faces,counts=np.unique(ids,return_counts=True)
    return faces,counts/budget


def rank(visibility,rays,weights):
    """Greedy area gain: unseen area first, then angularly diverse support."""
    ids=sorted(visibility);seen=np.zeros(len(weights),bool);multi=seen.copy();chosen=[]
    while ids:
        best=None
        for i in ids:
            visible=visibility[i];independent=np.zeros(len(weights),bool)
            for j in chosen:
                independent|=visibility[j]&(abs(np.einsum('ij,ij->i',rays[i],rays[j]))<np.cos(np.deg2rad(12)))
            fresh=visible&~seen;second=visible&seen&~multi&independent
            gain=float(weights[fresh].sum()+.5*weights[second].sum())
            key=(gain,-i)
            if best is None or key>best[0]:best=(key,i,fresh,second)
        _,i,fresh,second=best
        chosen.append(i);ids.remove(i);seen|=fresh;multi|=second
        yield {'view':i,'new_area_fraction':float(weights[fresh].sum()),'new_independent_area_fraction':float(weights[second].sum()),'visible_area_fraction':float(weights[visibility[i]].sum())},seen.copy(),multi.copy()


def evaluate(mesh,rows,projections,selected,anchors=None,budget=1024):
    faces,weights=sample(mesh,budget);p=np.asarray(mesh.triangles_center)[faces];n=np.asarray(mesh.face_normals)[faces]
    visibility={};rays={};view_status={};engine=Visibility(mesh)
    for i in sorted(set(selected))[:24]:
        if i not in projections or rows[i]['mask'] is None:continue
        P=np.asarray(projections[i],float);mask=np.asarray(rows[i]['mask'],bool);h,w=mask.shape
        if P.shape!=(3,4) or not np.isfinite(P).all():continue
        camera=-np.linalg.solve(P[:,:3],P[:,3]);delta=camera-p;length=np.linalg.norm(delta,axis=1)
        ray=delta/np.maximum(length,1e-15)[:,None];q=p@P[:,:3].T+P[:,3]
        uv=q[:,:2]/np.maximum(q[:,2,None],1e-15)
        valid=(q[:,2]>1e-8)&(uv[:,0]>=0)&(uv[:,0]<w)&(uv[:,1]>=0)&(uv[:,1]<h)&(np.sum(n*ray,axis=1)>.15)
        ids=np.flatnonzero(valid);x,y=np.clip(np.rint(uv[ids]).astype(int),[0,0],[w-1,h-1]).T
        ids=ids[mask[y,x]];blocked=engine.occluded(camera,p[ids]);visible=np.zeros(len(p),bool);visible[ids[~blocked]]=True
        visibility[i]=visible;rays[i]=ray
        view_status[i]={'self_occluded_samples':int(blocked.sum()),'visible_area_fraction':float(weights[visible].sum())}
    seen=np.zeros(len(p),bool);multi=seen.copy();ranking=[]
    for entry,seen,multi in rank(visibility,rays,weights):ranking.append(entry)
    # Approximate anatomical neighborhoods, not semantic segmentation.
    region=np.full(len(p),'unassigned',dtype=object);distance=np.full(len(p),np.inf)
    anchors=anchors or {}
    segments={'head':('b0','b7','b8'),'torso':('b11','b12','b23','b24'),
              'left_upper_arm':('b11','b13'),'right_upper_arm':('b12','b14'),
              'left_forearm':('b13','b15'),'right_forearm':('b14','b16'),
              'left_hand':('b15','b17','b19','b21'),'right_hand':('b16','b18','b20','b22'),
              'left_thigh':('b23','b25'),'right_thigh':('b24','b26'),
              'left_shin':('b25','b27'),'right_shin':('b26','b28'),
              'left_foot':('b27','b29','b31'),'right_foot':('b28','b30','b32')}
    for name,keys in segments.items():
        a=np.asarray([anchors[k] for k in keys if k in anchors],float)
        if len(a)<2:continue
        span=np.linalg.norm(np.ptp(a,axis=0));local=np.full(len(p),np.inf)
        if span<=1e-8:continue
        for x,y in zip(a,a[1:]):
            d=y-x;length=float(d@d)
            if length<=1e-12:continue
            t=np.clip((p-x)@d/length,0,1);local=np.minimum(local,np.linalg.norm(p-x-t[:,None]*d,axis=1)/span)
        use=(local<distance)&(local<=.6);region[use]=name;distance[use]=local[use]
    def stats(use):
        area=float(weights[use].sum())
        return {'sampled_area_fraction':area,'unseen_fraction':float(weights[use&~seen].sum()/area) if area else None,
                'single_or_redundant_view_fraction':float(weights[use&seen&~multi].sum()/area) if area else None,
                'independent_view_fraction':float(weights[use&multi].sum()/area) if area else None}
    return {'method':'area_stratified_face_centroid_visibility','sample_budget':budget,'unique_faces':len(faces),
            'overall':stats(np.ones(len(p),bool)),'regions':{k:stats(region==k) for k in sorted(set(region))},
            'photo_ranking':ranking,'views':view_status,'depth_measured_by_this_check':False,
            'limitations':'Visibility conditional on current mesh and mask; sampled centroids, no external occluder detection or anatomical segmentation. Unseen does not prove missing anatomy.'}
