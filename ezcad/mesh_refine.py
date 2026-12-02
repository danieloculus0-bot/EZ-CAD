"""Conservative Taubin smoothing with protected edges and measured displacement."""
import math
import numpy as np
import trimesh
from scipy.sparse import coo_matrix
from .mesh_repair import load, digest, metrics


def refine(raw, *, iterations=4, feature_angle=35., size_mm=100., max_shift_mm=.25,
           max_volume_change=.02):
    if type(iterations) is not int or not 1<=iterations<=20:
        raise ValueError('Iterations must be 1 to 20')
    for v,lo,hi in ((feature_angle,5,85),(size_mm,.001,1e6),
                    (max_shift_mm,1e-6,size_mm*.02),(max_volume_change,.001,.05)):
        if type(v) not in (int,float) or not math.isfinite(v) or not lo<=v<=hi:
            raise ValueError('Invalid refinement limit')
    m=load(raw)
    m.merge_vertices(merge_tex=True,merge_norm=True,digits_vertex=8)
    before=metrics(m)
    if not m.is_volume or before['nonmanifold_edges'] or not m.nondegenerate_faces().all():
        raise ValueError('Repair the mesh before refinement')
    v=m.vertices.copy(); faces=m.faces.copy()
    extent=float(max(m.extents))
    if extent<=0:raise ValueError('Invalid mesh extent')
    cap=max_shift_mm*extent/size_mm
    frozen=np.zeros(len(v),dtype=bool)
    sharp=m.face_adjacency_angles>=np.deg2rad(feature_angle)
    frozen[m.face_adjacency_edges[sharp].ravel()]=True
    # Preserve bounding extrema and prevent uncontrolled physical rescaling.
    frozen|=np.any((v==v.min(axis=0))|(v==v.max(axis=0)),axis=1)
    edges=m.edges_unique
    a=coo_matrix((np.ones(2*len(edges)),(np.r_[edges[:,0],edges[:,1]],np.r_[edges[:,1],edges[:,0]])),shape=(len(v),len(v))).tocsr()
    degree=np.asarray(a.sum(axis=1)).ravel()
    frozen|=degree==0
    degree=np.maximum(degree,1)
    x=v.copy()
    for _ in range(iterations):
        for weight in (.5,-.53):
            x+=weight*(a@x/degree[:,None]-x)
            delta=x-v
            norms=np.linalg.norm(delta,axis=1)
            x=v+delta*np.minimum(1,cap/np.maximum(norms,1e-30))[:,None]
            x=np.clip(x,v.min(axis=0),v.max(axis=0))
            x[frozen]=v[frozen]
    # Retain every connected shell and constrain each shell's volume separately.
    groups=trimesh.graph.connected_components(m.face_adjacency,nodes=np.arange(len(faces)))
    def volumes(points):
        t=points[faces]
        # Translate each shell to its own origin for numerical stability.
        vals=[]
        for g in groups:
            z=t[g]-t[g[0],0]
            vals.append(float(np.einsum('ij,ij->i',z[:,0],np.cross(z[:,1],z[:,2])).sum()/6))
        return np.array(vals)
    old=volumes(v)
    if np.any(old<=0):raise ValueError('Each shell must have positive volume')
    original_normals=m.face_normals.copy()
    # Freeze neighborhoods that would invert under the proposed motion.
    # Protect the rest of the surface rather than rejecting an entire shell.
    for _ in range(8):
        tri=x[faces]
        cross=np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0])
        bad=np.einsum('ij,ij->i',original_normals,cross)<=0
        if not bad.any():break
        frozen[faces[bad].ravel()]=True
        x[frozen]=v[frozen]
    # A tiny disconnected shell must not veto useful work on the main shell.
    # Backtrack each shell independently; unchanged is an honest fallback.
    accepted=v.copy(); fractions=[]
    for g, original_volume in zip(groups,old):
        ids=np.unique(faces[g]); local_faces=np.searchsorted(ids,faces[g])
        for fraction in (1.,.5,.25,.125,.0625,.03125,.015625,.0078125,0.):
            points=(v[ids]+(x[ids]-v[ids])*fraction).astype(np.float32).astype(np.float64)
            tri=points[local_faces]
            cross=np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0])
            if np.any(np.einsum('ij,ij->i',original_normals[g],cross)<=0):continue
            z=tri-tri[0,0]
            volume=float(np.einsum('ij,ij->i',z[:,0],np.cross(z[:,1],z[:,2])).sum()/6)
            if abs(volume-original_volume)/original_volume>max_volume_change:continue
            accepted[ids]=points;fractions.append(fraction);break
        else:raise ValueError('No acceptable refinement candidate')
    out=m.copy();out.vertices=accepted
    if not out.is_volume or not out.nondegenerate_faces().all():raise ValueError('Refinement damaged topology')
    data=out.export(file_type='glb'); reopened=load(data)
    # GLB uses float32 coordinates. Verify correspondence and actual exported displacement.
    if not np.array_equal(reopened.faces,faces) or reopened.vertices.shape!=v.shape:
        raise ValueError('Export changed mesh connectivity')
    if m.visual.kind=='vertex' and (reopened.visual.kind!='vertex' or not np.array_equal(reopened.visual.vertex_colors,m.visual.vertex_colors)):
        raise ValueError('Export changed vertex colors')
    shift=np.linalg.norm(reopened.vertices-v,axis=1)*size_mm/extent
    tol=1e-4*size_mm/100
    after=metrics(reopened)
    if (float(shift.max())>max_shift_mm+tol or float(shift[frozen].max(initial=0))>tol or
        not reopened.is_volume or after['components']!=before['components'] or
        not np.allclose(reopened.bounds,m.bounds,rtol=0,atol=tol*extent/size_mm) or
        np.max(np.abs(volumes(reopened.vertices)-old)/old)>max_volume_change+1e-6 or
        np.any(np.einsum('ij,ij->i',original_normals,reopened.face_normals)<=0)):
        raise ValueError('Serialized mesh failed refinement limits')
    return data,{'schema':'ezcad.mesh-refinement.v1','source_sha256':digest(raw),'output_sha256':digest(data),
                 'before':before,'after':after,'iterations':iterations,'feature_angle_deg':feature_angle,
                 'reference_longest_dimension_mm':size_mm,'max_allowed_displacement_mm':max_shift_mm,
                 'actual_max_displacement_mm':float(shift.max()),'rms_displacement_mm':float(np.sqrt(np.mean(shift**2))),
                 'protected_vertices':int(frozen.sum()),'moved_vertices':int(np.sum(shift>tol)),
                 'max_shell_volume_change_fraction':float(np.max(np.abs(volumes(reopened.vertices)-old)/old)),
                 'accepted_step_fractions':fractions,'vertex_colors_preserved':m.visual.kind=='vertex',
                 'self_intersection_independently_checked':False,'visual_fidelity_independently_checked':False}
