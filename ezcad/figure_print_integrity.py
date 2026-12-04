"""Bounded geometric intersection and sampled opposing-wall checks in mm.

Not a slicer or a strength/support analysis. No geometry is changed.
"""
import numpy as np
from .surface_coverage import Visibility


def _sat(a,b,eps):
    """Triangle SAT, including coplanar in-plane separating axes."""
    e=np.roll(a,-1,axis=1)-a;f=np.roll(b,-1,axis=1)-b
    n=np.cross(e[:,0],e[:,1]);m=np.cross(f[:,0],f[:,1])
    axes=np.concatenate((n[:,None],m[:,None],
        np.cross(e[:,:,None,:],f[:,None,:,:]).reshape(-1,9,3),
        np.cross(n[:,None,:],e),np.cross(m[:,None,:],f)),axis=1)
    lengths=np.linalg.norm(axes,axis=2)
    valid=lengths>1e-18
    axes=np.divide(axes,lengths[:,:,None],out=np.zeros_like(axes),where=valid[:,:,None])
    pa=np.einsum('nvi,nai->nav',a,axes);pb=np.einsum('nvi,nai->nav',b,axes)
    separated=valid&((pa.max(2)<pb.min(2)-eps)|(pb.max(2)<pa.min(2)-eps))
    return ~separated.any(1)


def intersections(mesh,max_pairs=2_000_000):
    if not mesh.is_volume or len(mesh.faces)>250000:raise ValueError('Require bounded closed mesh')
    faces=np.asarray(mesh.faces)
    if len(np.unique(np.sort(faces,axis=1),axis=0))!=len(faces):return {'status':'intersection_found','reason':'duplicate_faces'}
    engine=Visibility(mesh);tri=engine.tri;eps=1e-10
    stack=[(engine.root,engine.root)];tested=0;hits=[];leaves=0
    while stack:
        a,b=stack.pop();al,ah,ai,aj=a;bl,bh,bi,bj=b
        if np.any(ah<bl-eps) or np.any(bh<al-eps):continue
        if a is b and aj is not None:
            stack.extend(((ai,ai),(ai,aj),(aj,aj)));continue
        if aj is not None and (bj is None or np.prod(ah-al)>=np.prod(bh-bl)):
            stack.extend(((ai,b),(aj,b)));continue
        if bj is not None:
            stack.extend(((a,bi),(a,bj)));continue
        leaves+=1
        if leaves>max_pairs:
            return {'status':'incomplete','reason':'BVH traversal budget','tested_pairs':tested}
        x,y=np.meshgrid(ai,bi,indexing='ij');x=x.ravel();y=y.ravel()
        if a is b:
            keep=x<y;x=x[keep];y=y[keep]
        keep=np.all((engine.hi[x]>=engine.lo[y]-eps)&(engine.hi[y]>=engine.lo[x]-eps),axis=1)
        x=x[keep];y=y[keep];tested+=len(x)
        if tested>max_pairs:return {'status':'incomplete','reason':'triangle pair budget','tested_pairs':tested}
        if not len(x):continue
        aa=tri[x].copy();bb=tri[y].copy()
        adjacent=np.any(faces[x,:,None]==faces[y,None,:],axis=(1,2))
        # Remove expected shared-edge/vertex contact from the test, but retain
        # overlap away from that topology. Tiny adjacent overlaps can be missed.
        if adjacent.any():
            for arr in (aa,bb):
                t=arr[adjacent];arr[adjacent]=t+(t.mean(1)[:,None]-t)*1e-5
        hit=_sat(aa,bb,eps)
        if hit.any():
            hits.extend([[int(i),int(j)] for i,j in zip(x[hit],y[hit])][:16-len(hits)])
            if len(hits)>=16:break
    return {'status':'intersection_found' if hits else 'no_intersection_detected',
            'tested_pairs':tested,'example_face_pairs':hits,
            'tolerance_relative':eps,'adjacent_contact_exclusion_relative_to_triangle':1e-5,
            'exact_arithmetic':False}


def _first_hits(engine,origins,directions):
    """First forward triangle intersection for each inward-normal ray."""
    o=(np.asarray(origins)-engine.center)/engine.scale;d=np.asarray(directions)
    best=np.full(len(o),np.inf);face=np.full(len(o),-1,np.int64)
    stack=[(engine.root,np.arange(len(o)))]
    while stack:
        node,ids=stack.pop()
        if not len(ids):continue
        lo,hi,left,right=node;ray=d[ids];origin=o[ids]
        parallel=abs(ray)<1e-12;safe=np.where(parallel,1.,ray)
        x=(lo-origin)/safe;y=(hi-origin)/safe
        near=np.where(parallel,-np.inf,np.minimum(x,y)).max(1)
        far=np.where(parallel,np.inf,np.maximum(x,y)).min(1)
        outside=np.any(parallel&((origin<lo-1e-12)|(origin>hi+1e-12)),axis=1)
        ids=ids[(~outside)&(far>=np.maximum(near,0))&(near<=best[ids])]
        if not len(ids):continue
        if right is not None:
            stack.extend(((left,ids),(right,ids)));continue
        t=engine.tri[left];e=t[:,1]-t[:,0];f=t[:,2]-t[:,0]
        for start in range(0,len(ids),256):
            ix=ids[start:start+256];ray=d[ix,None,:];cross=np.cross(ray,f)
            det=np.sum(e*cross,axis=2);valid=abs(det)>1e-15
            inv=np.divide(1.,det,out=np.zeros_like(det),where=valid)
            rel=o[ix,None,:]-t[:,0];u=np.sum(rel*cross,axis=2)*inv
            q=np.cross(rel,e);v=np.sum(ray*q,axis=2)*inv
            dist=np.sum(f*q,axis=2)*inv
            hit=valid&(u>=-1e-9)&(v>=-1e-9)&(u+v<=1+1e-9)&(dist>1e-9)
            dist=np.where(hit,dist,np.inf);k=np.argmin(dist,axis=1);values=dist[np.arange(len(ix)),k]
            take=values<best[ix];best[ix[take]]=values[take];face[ix[take]]=left[k[take]]
    return best*engine.scale,face


def thickness(mesh,minimum_mm=.8,budget=4096,*,repair_samples=None,sample_faces=None):
    if not .1<=minimum_mm<=5 or not 128<=budget<=8192:raise ValueError('Invalid thickness options')
    area=np.asarray(mesh.area_faces,float);n=len(area)
    if n==0 or not np.isfinite(area).all() or np.any(area<=0):raise ValueError('Degenerate thickness surface')
    # Area-weighted coverage plus face-count coverage for small detailed regions.
    k=budget//2;ids=np.unique(np.r_[np.searchsorted(np.cumsum(area),(np.arange(k)+.5)*area.sum()/k),
        np.linspace(0,n-1,min(n,budget-k),dtype=int)])
    if sample_faces is not None:
        ids=np.unique(np.asarray(sample_faces,dtype=np.int64))
        if ids.ndim!=1 or not 1<=len(ids)<=8192 or ids[0]<0 or ids[-1]>=n:
            raise ValueError('Invalid fixed thickness sample face IDs')
    normals=np.asarray(mesh.face_normals);p=np.asarray(mesh.triangles_center)[ids];direction=-normals[ids]
    engine=Visibility(mesh);offset=max(engine.scale*1e-8,1e-7)
    distance,hit=_first_hits(engine,p+offset*direction,direction)
    good=hit>=0
    opposed=np.zeros(len(ids),bool)
    opposed[good]=np.einsum('ij,ij->i',normals[ids[good]],normals[hit[good]])<-.65
    valid=good&opposed&np.isfinite(distance)
    values=distance[valid]+offset;thin=values<minimum_mm
    thin_ids=ids[valid][thin];thin_values=values[thin];order=np.argsort(thin_values)[:24]
    if repair_samples is not None:
        # Internal full sample records for a bounded repair proposal. Never
        # reconstruct a target from just the 24 displayed diagnostic examples.
        if not isinstance(repair_samples,list):raise ValueError('Invalid repair sample sink')
        for face_id,opposite,value in zip(thin_ids,hit[valid][thin],thin_values):
            start=np.asarray(mesh.triangles_center[face_id],float)
            end=start-normals[face_id]*value
            repair_samples.append((int(face_id),int(opposite),float(value),start,end))
    examples=[{'face':int(i),'point_mm':np.asarray(mesh.triangles_center[i]).tolist(),'thickness_mm':float(t)}
              for i,t in zip(thin_ids[order],thin_values[order])]
    return {'status':'thin_features_detected' if thin.any() else ('no_thin_features_detected' if valid.mean()>=.65 else 'insufficient_samples'),
            'minimum_requested_mm':float(minimum_mm),'sample_count':len(ids),'opposing_wall_samples':int(valid.sum()),
            'ambiguous_samples':int((~valid).sum()),'thin_sample_count':int(thin.sum()),
            'minimum_sampled_mm':float(values.min()) if len(values) else None,
            'p05_sampled_mm':float(np.percentile(values,5)) if len(values) else None,
            'examples':examples,'continuous_minimum_verified':False,
            'limitations':'Inward face-normal rays with opposing exit normals; not exhaustive thickness, strength or print support verification.'}


def inspect(mesh,minimum_mm=.8):
    cross=intersections(mesh)
    if cross['status']!='no_intersection_detected':
        return {'accepted':False,'reason':cross['status'],'self_intersection':cross,'thickness':{'status':'not_run'}}
    walls=thickness(mesh,minimum_mm)
    return {'accepted':walls['status']=='no_thin_features_detected',
            'reason':walls['status'],'self_intersection':cross,'thickness':walls,'geometry_modified':False}
