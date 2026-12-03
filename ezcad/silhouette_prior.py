"""Conservative calibrated silhouette correction of an existing geometry prior."""
import numpy as np
from scipy.ndimage import distance_transform_edt, map_coordinates
import trimesh


def refine_prior(mesh, masks, cameras, max_shift_mm, iterations=6):
    """Move only outside-silhouette vertices, bounded in physical millimetres.

    Cameras are calibrated affine 2x4 or positive-depth pinhole 3x4 matrices.
    This is a one-sided evidence constraint, not a full reconstruction or
    self-intersection certification. Geometry already inside masks is retained.
    """
    if type(max_shift_mm) not in (int,float) or not np.isfinite(max_shift_mm) or not 0<max_shift_mm<=1000:
        raise ValueError('Invalid maximum correction distance')
    if type(iterations) is not int or not 1<=iterations<=12:raise ValueError('Choose 1–12 refinement iterations')
    if not 3<=len(masks)==len(cameras)<=12:raise ValueError('Require 3–12 calibrated views')
    if not mesh.is_volume or not 4<=len(mesh.faces)<=250000 or not np.isfinite(mesh.vertices).all():
        raise ValueError('Prior must be a finite closed positive-volume mesh within native limits')
    original=np.array(mesh.vertices,dtype=float);faces=np.array(mesh.faces,dtype=np.int64)
    prepared=[]
    for mask,P in zip(masks,cameras):
        mask=np.asarray(mask);P=np.asarray(P,dtype=float)
        if mask.ndim!=2 or min(mask.shape)<16 or max(mask.shape)>2048 or not np.isin(mask,[0,1]).all():raise ValueError('Invalid binary silhouette')
        mask=mask.astype(bool)
        if not mask.any() or mask[0].any() or mask[-1].any() or mask[:,0].any() or mask[:,-1].any():raise ValueError('Empty or clipped silhouette')
        if P.shape not in ((2,4),(3,4)) or not np.isfinite(P).all():raise ValueError('Invalid calibrated projection')
        if P.shape[0]==3:
            norm=np.linalg.norm(P[2,:3])
            if norm<=1e-12:raise ValueError('Invalid depth axis')
            P=P/norm
            normal=P[2,:3]
            if np.min(original@normal+P[2,3])<=max_shift_mm:raise ValueError('Prior too close to or behind camera')
            u=P[0,:3]-(P[0,:3]@normal)*normal;v=P[1,:3]-(P[1,:3]@normal)*normal
        else:u,v=P[:,:3]
        scale=np.linalg.norm(u)
        if not 1e-6<=scale<=1e6 or not np.isclose(np.linalg.norm(v),scale,rtol=1e-5,atol=0) or abs(u@v)>scale**2*1e-5:raise ValueError('Camera must have square pixels and zero skew')
        sdf=(distance_transform_edt(mask)-distance_transform_edt(~mask)).astype(np.float32)
        gy,gx=np.gradient(sdf)
        prepared.append((P,sdf,gx,gy))

    def evidence(vertices,gradient=False):
        losses=[];direction=np.zeros_like(vertices);weight=np.zeros(len(vertices))
        for P,sdf,gx,gy in prepared:
            q=vertices@P[:,:3].T+P[:,3]
            uv=q[:,:2]/q[:,2,None] if len(P)==3 else q
            clamped=np.clip(uv,[0,0],[sdf.shape[1]-1,sdf.shape[0]-1]);delta=uv-clamped
            outside=np.linalg.norm(delta,axis=1)
            coords=[clamped[:,1],clamped[:,0]]
            s=map_coordinates(sdf,coords,order=1,mode='nearest',prefilter=False)-outside
            violation=np.maximum(-s,0.);losses.append(violation)
            if gradient:
                g=np.column_stack([map_coordinates(gx,coords,order=1,mode='nearest',prefilter=False),map_coordinates(gy,coords,order=1,mode='nearest',prefilter=False)])
                out=outside>1e-12;g[out]=-delta[out]/outside[out,None]
                if len(P)==3:
                    J=(P[None,:2,:3]-uv[:,:,None]*P[None,2,:3])/q[:,2,None,None]
                    world=np.einsum('ni,nij->nj',g,J)
                else:world=g@P[:,:3]
                length2=np.einsum('ij,ij->i',world,world)
                valid=(violation>0)&(length2>1e-12)
                direction[valid]+=world[valid]*(violation[valid]/length2[valid])[:,None]
                weight[valid]+=1
        return np.stack(losses),direction/np.maximum(weight,1)[:,None]

    def normals(v):
        a,b,c=np.moveaxis(v[faces],1,0);return np.cross(b-a,c-a)
    base=normals(original);base2=np.einsum('ij,ij->i',base,base)
    if np.any(base2<=1e-24):raise ValueError('Prior contains degenerate triangles')
    before,_=evidence(original);current=original.copy();loss=before;accepted=0
    initially_violating=np.any(before>0,axis=0)
    for _ in range(iterations):
        _,delta=evidence(current,True);delta[~initially_violating]=0
        if not np.any(delta):break
        for factor in (1.,.5,.25,.125,.0625):
            candidate=current+factor*delta
            shift=candidate-original;length=np.linalg.norm(shift,axis=1)
            candidate=original+shift*np.minimum(1.,max_shift_mm/np.maximum(length,1e-30))[:,None]
            n=normals(candidate)
            if np.any(np.einsum('ij,ij->i',n,base)<.1*base2):continue
            after,_=evidence(candidate)
            if after.mean()>=loss.mean()-1e-8 or after.max()>loss.max()+1e-6:continue
            result=trimesh.Trimesh(vertices=candidate,faces=faces,process=False)
            if not result.is_volume or not .5<=result.volume/mesh.volume<=1.01:continue
            current,loss=candidate,after;accepted+=1;break
        else:break
    result=trimesh.Trimesh(vertices=current,faces=faces,process=False)
    moved=np.linalg.norm(current-original,axis=1)
    return result,{'method':'bounded_calibrated_silhouette_vertex_correction','iterations_accepted':accepted,
        'mean_outside_px_before':float(before.mean()),'mean_outside_px_after':float(loss.mean()),
        'max_outside_px_before':float(before.max()),'max_outside_px_after':float(loss.max()),
        'violating_vertices_before':int(initially_violating.sum()),'violating_vertices_after':int(np.any(loss>0,axis=0).sum()),
        'moved_vertices':int(np.count_nonzero(moved>1e-9)),'max_displacement_mm':float(moved.max()),
        'volume_before_mm3':float(mesh.volume),'volume_after_mm3':float(result.volume),
        'faces_unchanged':True,'physical_accuracy_verified':False,
        'limitations':'Vertex-only one-sided silhouette constraint; no hidden surface inference, missing material recovery or self-intersection certification.'}
