"""Local field-guided edge splits with bracketed root projection."""
import numpy as np
import trimesh


def refine_local(mesh, query, threshold, max_shift, min_shift, face_budget=1000000, batch=16384):
    if type(face_budget) is not int or not len(mesh.faces)<=face_budget<=1000000 or type(batch) is not int or not 1<=batch<=65536:
        raise ValueError('Invalid local refinement budget')
    if any(type(x) not in (int,float) or not np.isfinite(x) for x in (threshold,max_shift,min_shift)) or not 0<min_shift<max_shift or not mesh.is_volume:
        raise ValueError('Require closed mesh and valid root displacement limits')
    v=np.asarray(mesh.vertices);f=np.asarray(mesh.faces);e=mesh.edges_unique
    if not np.isfinite(v).all():raise ValueError('Invalid mesh vertices')
    def sample(p):
        y=np.asarray(query(p.astype(np.float32)),dtype=float).reshape(-1)
        if len(y)!=len(p) or not np.isfinite(y).all():raise ValueError('Invalid density samples')
        return y-threshold
    scores=np.zeros(len(e));targets=np.zeros((len(e),3));residual=np.zeros(len(e))
    for start in range(0,len(e),batch):
        end=min(start+batch,len(e));ids=e[start:end];p=v[ids].mean(axis=1);n=mesh.vertex_normals[ids].mean(axis=1);n/=np.maximum(np.linalg.norm(n,axis=1),1e-15)[:,None]
        old=np.abs(sample(p));lo=p-max_shift*n;hi=p+max_shift*n;a=sample(lo);b=sample(hi);good=(a*b<0)&(np.linalg.norm(n,axis=1)>.9)
        for _ in range(10):
            mid=(lo+hi)/2;z=sample(mid);same=a*z>0;lo[same]=mid[same];a[same]=z[same];hi[~same]=mid[~same]
        root=(lo+hi)/2;distance=np.linalg.norm(root-p,axis=1);better=good&(distance>=min_shift)&(np.abs(sample(root))<old)
        scores[start:end]=np.where(better,distance,0);targets[start:end]=root;residual[start:end]=old
    chosen=np.flatnonzero(scores>0);count=min(len(chosen),(face_budget-len(f))//2)
    report={'method':'local_density_root_subdivision','original_triangles':len(f),'refined_triangles':len(f),'selected_edges':0,'accepted':False,'physical_accuracy_verified':False}
    if not count:return mesh.copy(),report
    chosen=chosen[np.lexsort((chosen,-scores[chosen]))[:count]];chosen.sort()
    mid=np.full(len(e),-1,dtype=int);mid[chosen]=len(v)+np.arange(count)
    # Each face uses one consistent shared midpoint per split edge.
    mm=mid[mesh.faces_unique_edges];parts=[]
    for mask in range(8):
        select=np.flatnonzero(((mm>=0)*np.array([1,2,4])).sum(axis=1)==mask)
        if not len(select):continue
        a,b,c=f[select].T;d,g,h=mm[select].T
        patterns={0:[(a,b,c)],1:[(a,d,c),(d,b,c)],2:[(b,g,a),(g,c,a)],4:[(c,h,b),(h,a,b)],3:[(a,d,c),(d,b,g),(d,g,c)],5:[(a,d,h),(d,b,c),(d,c,h)],6:[(b,g,a),(g,c,h),(g,h,a)],7:[(a,d,h),(d,b,g),(h,g,c),(d,g,h)]}
        parts.extend(np.column_stack(p) for p in patterns[mask])
    faces=np.concatenate(parts);linear=np.vstack((v,v[e[chosen]].mean(axis=1)));delta=np.zeros_like(linear);delta[len(v):]=targets[chosen]-linear[len(v):]
    reference=trimesh.Trimesh(vertices=linear,faces=faces,process=False)
    if len(faces)!=len(f)+2*count or not reference.is_volume or reference.euler_number!=mesh.euler_number or reference.body_count!=mesh.body_count or not np.isclose(reference.volume,mesh.volume,rtol=1e-8):raise ValueError('Conforming subdivision failed topology gate')
    def face_gate(candidate):
        for start in range(0,len(faces),batch):
            ix=faces[start:start+batch];p=linear[ix];q=candidate[ix];a=np.cross(p[:,1]-p[:,0],p[:,2]-p[:,0]);b=np.cross(q[:,1]-q[:,0],q[:,2]-q[:,0]);a2=np.einsum('ij,ij->i',a,a)
            if np.any(a2<=0) or np.any(np.einsum('ij,ij->i',a,b)<.2*a2):return False
        return True
    before=residual[chosen];after=before
    for factor in (1.,.5,.25,.125):
        candidate=linear+factor*delta
        if not face_gate(candidate):continue
        err=np.concatenate([np.abs(sample(candidate[i:min(i+batch,len(candidate))])) for i in range(len(v),len(candidate),batch)])
        if err.mean()>=before.mean() or np.any(err>before+1e-8):continue
        out=trimesh.Trimesh(vertices=candidate,faces=faces,process=False)
        if not out.is_volume or out.euler_number!=mesh.euler_number or out.body_count!=mesh.body_count or not .85<=out.volume/mesh.volume<=1.15:continue
        report.update(refined_triangles=len(faces),selected_edges=count,accepted=True,accepted_factor=factor,mean_midpoint_residual_before=float(before.mean()),mean_midpoint_residual_after=float(err.mean()),max_displacement=float(np.linalg.norm(factor*delta,axis=1).max()))
        return out,report
    return mesh.copy(),report
