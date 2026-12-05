"""Locally dense, evidence-driven head refinement without cutting the neck."""
import cv2
import numpy as np
from scipy.ndimage import map_coordinates
from .body_adaptive_mesh import edge_table,split_edges
from .human_fidelity import SurfaceIndex
from .body_contour_refine import geometry_ok,split_views,normal_steps
from .body_region_coverage import raster


def region(anchors,R,span):
    ear=(np.asarray(anchors['b7'],float)+anchors['b8'])/2
    shoulders=(np.asarray(anchors['b11'],float)+anchors['b12'])/2
    up=R[2]
    lower=max(float((shoulders-ear)@up)+.15*span,-.75*span)
    if lower>-.25*span:raise ValueError('Cannot establish a protected neck boundary')
    def weight(v):
        d=np.asarray(v,float)-ear;z=d@up
        radius=np.linalg.norm(d-z[:,None]*up,axis=1)/span
        t=np.minimum(np.clip((z-lower)/(.35*span),0.,1.),np.clip((1.35-radius)/.25,0.,1.))
        t=np.minimum(t,np.clip((2.-z/span)/.25,0.,1.))
        return t*t*(3.-2.*t)
    return ear,weight,lower


def subdivide_head(mesh,weight,span):
    work=mesh
    counts=[]
    for _ in range(3):
        edges,_,incidence=edge_table(work)
        if np.any(incidence!=2):raise ValueError('Head subdivision requires closed two-manifold edges')
        v=np.asarray(work.vertices);length=np.linalg.norm(v[edges[:,0]]-v[edges[:,1]],axis=1)
        w=weight(v);score=length*np.minimum(w[edges[:,0]],w[edges[:,1]])
        ids=np.flatnonzero(score>.018*span)
        budget=max(0,min((250000-len(work.faces))//2,14000))
        ids=ids[np.lexsort((ids,-score[ids]))][:budget]
        if not len(ids):break
        work=split_edges(work,edges[np.sort(ids)])
        counts.append(len(ids))
    return work,counts


def _views(rows,projections,selected,limit=1536):
    masks=[];matrices=[]
    for i in selected:
        m=np.asarray(rows[i]['mask'],bool);P=np.asarray(projections[i],float)
        h,w=m.shape;s=min(1.,limit/max(h,w));nw,nh=max(1,round(w*s)),max(1,round(h*s))
        if (nh,nw)!=(h,w):
            sx,sy=nw/w,nh/h
            m=cv2.resize(m.astype(np.uint8),(nw,nh),interpolation=cv2.INTER_NEAREST_EXACT)>0
            P=np.array([[sx,0,(sx-1)/2],[0,sy,(sy-1)/2],[0,0,1.]])@P
        masks.append(m);matrices.append(P)
    return masks,matrices


def _scores(mesh,masks,matrices,ear,span):
    """Full silhouette plus local head window, same window for both candidates."""
    out=[]
    for m,P in zip(masks,matrices):
        q=raster(mesh,P,m.shape);union=int((m|q).sum())
        xy=P@np.r_[ear,1.]
        if xy[2]<=0:raise ValueError('Head behind camera')
        center=xy[:2]/xy[2]
        focal=np.linalg.norm(P[0,:3]-(P[0,:3]@P[2,:3])/float(P[2,:3]@P[2,:3])*P[2,:3])
        radius=max(8.,1.65*span*focal/xy[2])
        lo=np.maximum(0,np.floor(center-radius).astype(int));hi=np.minimum([m.shape[1],m.shape[0]],np.ceil(center+radius).astype(int)+1)
        if np.any(hi<=lo):raise ValueError('Head window outside image')
        a=m[lo[1]:hi[1],lo[0]:hi[0]];b=q[lo[1]:hi[1],lo[0]:hi[0]]
        local=int((a|b).sum())
        if local<32 or union<32:raise ValueError('Insufficient observed head pixels')
        out.append({'iou':float((m&q).sum()/union),'head_iou':float((a&b).sum()/local),
            'missing_fraction':float((m&~q).sum()/max(1,m.sum())),
            'excess_fraction':float((q&~m).sum()/max(1,m.sum()))})
    return out


def _feature_step(mesh,points,span,w):
    v=np.asarray(mesh.vertices,float);n=np.asarray(mesh.vertex_normals,float)
    d,_,closest,faces=SurfaceIndex(mesh).query(points)
    numerator=np.zeros(len(v));denominator=np.zeros(len(v))
    for p,c,f,dist in zip(points,closest,faces,d):
        if dist>.15*span:continue
        normal=mesh.face_normals[f]
        if abs(float((p-c)@normal))<.65*dist:continue
        if w(c[None,:])[0]<.3:continue
        t=np.clip(1-np.linalg.norm(v-c,axis=1)/(.24*span),0.,1.)
        influence=t**4*(5.-4.*t)*np.clip(n@normal,0.,1.)
        numerator+=influence*((p-c)@n.T);denominator+=influence
    return np.divide(numerator,np.maximum(1.,denominator))


def refine(mesh,rows,projections,selected,anchors,R,span,points):
    receipt={'accepted':False,'reason':'no_independent_head_improvement','estimated':True,
             'source_mesh_modified':False,'neck_cut':False,'generic_geometry_added':False}
    ear,weight,lower=region(anchors,R,span)
    masks,matrices=_views(rows,projections,selected)
    split=split_views(matrices,ear)
    if split is None:return mesh,{**receipt,'reason':'insufficient_independent_head_views'}
    train,hold=split
    # Deduplicate equivalent anatomical points (e.g. shared chin).
    names=[];unique=[]
    for k in sorted(points):
        p=np.asarray(points[k],float)
        if p.shape!=(3,) or not np.isfinite(p).all() or weight(p[None,:])[0]<.3:continue
        if any(np.linalg.norm(p-q)<.002*span for q in unique):continue
        names.append(k);unique.append(p)
    if len(unique)<6:return mesh,{**receipt,'reason':'insufficient_distinct_face_landmarks'}
    validation=np.arange(len(unique))%4==0
    training=np.asarray(unique)[~validation];held=np.asarray(unique)[validation]
    if len(training)<4 or len(held)<2:return mesh,{**receipt,'reason':'insufficient_face_holdout'}
    work,edges=subdivide_head(mesh,weight,span)
    v0=np.asarray(work.vertices,float).copy();w0=weight(v0);fixed=w0==0
    before=_scores(mesh,masks,matrices,ear,span)
    baseline,_,_,_=SurfaceIndex(mesh).query(np.asarray(unique))
    current=work;levels=[]
    for cap in (.025,.015,.008):
        v=np.asarray(current.vertices,float);n=np.asarray(current.vertex_normals,float)
        num=np.zeros(len(v));den=np.zeros(len(v))
        for i in train:
            a,b=normal_steps(v,n,raster(current,matrices[i],masks[i].shape),masks[i],matrices[i])
            num+=a;den+=b
        contour=np.divide(num,den,out=np.zeros_like(num),where=den>1e-10)
        features=_feature_step(current,training,span,weight)
        step=np.clip(.45*contour+.7*features,-cap*span,cap*span)*w0
        vertices=v+n*step[:,None];vertices[fixed]=v0[fixed]
        if np.max(np.linalg.norm(vertices-v0,axis=1))>.048*span+1e-8*span:continue
        trial=current.copy();trial.vertices=vertices
        accepted=geometry_ok(current,trial) and geometry_ok(work,trial)
        levels.append({'cap_relative_to_head_span':cap,'accepted_geometry':bool(accepted),'changed_vertices':int(np.count_nonzero(abs(step)>1e-9*span))})
        if accepted:current=trial
    delta=np.linalg.norm(current.vertices-v0,axis=1)
    receipt.update(training_views=[selected[i] for i in train],validation_view=selected[hold],
        training_landmarks=[k for k,h in zip(names,validation) if not h],validation_landmarks=[k for k,h in zip(names,validation) if h],
        subdivision_edges=edges,faces_before=len(mesh.faces),faces_after=len(current.faces),
        protected_vertices=int(fixed.sum()),protected_vertex_displacement=float(delta[fixed].max()) if fixed.any() else 0.,
        max_displacement_relative_to_head_span=float(delta.max()/span),levels=levels,
        head_boundary_relative_to_ears=float(lower/span),maximum_image_dimension=1536)
    if not fixed.any() or not np.array_equal(current.vertices[fixed],v0[fixed]) or not np.any(delta>1e-9*span):
        return mesh,{**receipt,'reason':'no_protected_head_update'}
    after=_scores(current,masks,matrices,ear,span)
    final,_,_,_=SurfaceIndex(current).query(np.asarray(unique))
    receipt.update(before_scores=before,after_scores=after,face_error_before=baseline.tolist(),face_error_after=final.tolist())
    if any(b['iou']<a['iou']-.001 or b['head_iou']<a['head_iou']-.003 or any(b[k]>a[k]+.001 for k in ('missing_fraction','excess_fraction')) for a,b in zip(before,after)):
        return mesh,{**receipt,'reason':'silhouette_regression'}
    if np.any(final>baseline+.003*span) or float(final.mean())>float(baseline.mean())+.001*span:
        return mesh,{**receipt,'reason':'face_landmark_regression'}
    if not (after[hold]['head_iou']-before[hold]['head_iou']>=.001 or
            float(np.mean(baseline[validation]-final[validation]))>=.002*span):
        return mesh,receipt
    receipt.update(accepted=True,reason='held_out_head_evidence_gain',independent_likeness_verified=False,
        limitations='Locally dense connected surface refinement; no separately reconstructed full head, hidden concavities or self-intersection certification.')
    return current,receipt
