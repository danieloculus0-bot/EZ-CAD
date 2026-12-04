"""Subvoxel isosurface root refinement without smoothing or topology edits."""
import numpy as np


def refine_surface(vertices, faces, query, radius, resolution, threshold):
    original=np.asarray(vertices,dtype=np.float64).copy()
    faces=np.asarray(faces,dtype=np.int64)
    step=2*radius/(resolution-1)
    def sample(points):
        out=[]
        for start in range(0,len(points),65536):
            block=points[start:start+65536].astype(np.float32)
            values=np.asarray(query(block),dtype=np.float64).reshape(-1)
            if len(values)!=len(block) or not np.isfinite(values).all():
                raise ValueError('Invalid refinement density query')
            out.append(values)
        return np.concatenate(out) if out else np.empty(0)
    before=np.abs(sample(original)-threshold)
    grid=(original+radius)/step
    nearest=np.rint(grid)
    fractional=np.abs(grid-nearest)>0.001
    ids=np.flatnonzero(fractional.sum(axis=1)==1)
    axes=np.argmax(fractional[ids],axis=1)
    lo=nearest[ids].copy(); hi=lo.copy()
    ix=np.arange(len(ids))
    lo[ix,axes]=np.floor(grid[ids,axes]);hi[ix,axes]=lo[ix,axes]+1
    valid=np.all((lo>=0)&(hi<=resolution-1),axis=1)
    ids=ids[valid];lo=lo[valid]*step-radius;hi=hi[valid]*step-radius
    lv=sample(lo)-threshold;hv=sample(hi)-threshold
    bracket=(lv*hv<0)
    ids=ids[bracket];lo=lo[bracket];hi=hi[bracket];lv=lv[bracket]
    for _ in range(7):
        mid=(lo+hi)/2; mv=sample(mid)-threshold
        same=(lv*mv>0)
        lo[same]=mid[same];lv[same]=mv[same];hi[~same]=mid[~same]
    proposal=original.copy()
    candidate=(lo+hi)/2
    delta=candidate-original[ids]
    lengths=np.linalg.norm(delta,axis=1)
    candidate=original[ids]+delta*np.minimum(1.,.5*step/np.maximum(lengths,1e-30))[:,None]
    improve=np.abs(sample(candidate)-threshold)<before[ids]
    proposal[ids[improve]]=candidate[improve]
    def normals(v):
        a,b,c=np.moveaxis(v[faces],1,0)
        return np.cross(b-a,c-a)
    base=normals(original);base2=np.einsum('ij,ij->i',base,base)
    delta=proposal-original
    accepted=original;after=before;factor=0.
    # Freeze vertices incident to faces that would flip or collapse; do not
    # smooth, weld, change connectivity or force an invalid displacement.
    for _ in range(4):
        test=original+delta
        n=normals(test);dot=np.einsum('ij,ij->i',n,base)
        bad=(base2<=0)|(dot<.05*base2)
        if not bad.any():break
        delta[np.unique(faces[bad])]=0
    for f in (1.,.5,.25,.125):
        test=original+f*delta
        n=normals(test);dot=np.einsum('ij,ij->i',n,base)
        if np.any((base2<=0)|(dot<.05*base2)):continue
        residual=np.abs(sample(test)-threshold)
        if residual.mean()<before.mean() and np.percentile(residual,95)<=np.percentile(before,95):
            accepted=test;after=residual;factor=f;break
    displacement=np.linalg.norm(accepted-original,axis=1)
    return accepted,{'method':'bracketed_neural_grid_edge_roots','eligible_edges':int(len(ids)),
        'moved_vertices':int(np.count_nonzero(displacement>1e-10)), 'vertex_count':len(original),
        'mean_density_residual_before':float(before.mean()),'mean_density_residual_after':float(after.mean()),
        'p95_density_residual_before':float(np.percentile(before,95)),'p95_density_residual_after':float(np.percentile(after,95)),
        'max_displacement_engine_units':float(displacement.max()),'grid_spacing_engine_units':step,
        'accepted_step_factor':factor,'faces_unchanged':True,'physical_accuracy_verified':False}


def refinement_self_test():
    import trimesh
    from skimage.measure import marching_cubes
    size=32;axis=np.linspace(-1,1,size,dtype=np.float32)
    def query(p):return 25+10*(.65**2-(p*p).sum(axis=1))
    grid=np.stack(np.meshgrid(axis,axis,axis,indexing='ij'),axis=-1)
    field=query(grid.reshape(-1,3)).reshape(size,size,size)
    v,f,_,_=marching_cubes(field,level=25,spacing=(2/(size-1),)*3,gradient_direction='ascent',allow_degenerate=False)
    v-=1
    original=trimesh.Trimesh(vertices=v,faces=f,process=False)
    refined,receipt=refine_surface(v,f,query,1,size,25)
    result=trimesh.Trimesh(vertices=refined,faces=f,process=False)
    assert original.is_volume and result.is_volume and np.array_equal(original.faces,result.faces)
    assert receipt['mean_density_residual_after']<receipt['mean_density_residual_before']*.6
    assert receipt['max_displacement_engine_units']<=1/(size-1)+1e-9
    target=4/3*np.pi*.65**3
    assert abs(result.volume-target)<abs(original.volume-target)
    receipt['analytic_sphere_volume_error_before']=abs(original.volume-target)
    receipt['analytic_sphere_volume_error_after']=abs(result.volume-target)
    return receipt
