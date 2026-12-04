"""Evidence-driven conforming refinement of a closed triangle mesh."""
import numpy as np
import trimesh
from scipy.spatial import cKDTree


def subdivide_edges(mesh, marked):
    """Split shared edges once; preserve winding and planar geometry exactly."""
    vertices=mesh.vertices.tolist();mid={};faces=[]
    for a,b in sorted(marked):
        mid[a,b]=len(vertices);vertices.append(((mesh.vertices[a]+mesh.vertices[b])/2).tolist())
    for face in mesh.faces:
        a,b,c=map(int,face);pieces=[(a,b,c)]
        for u,w in ((a,b),(b,c),(c,a)):
            k=tuple(sorted((u,w)))
            if k not in mid:continue
            for i,p in enumerate(pieces):
                for j in range(3):
                    x,y,z=p[j],p[(j+1)%3],p[(j+2)%3]
                    if tuple(sorted((x,y)))==k:
                        pieces[i:i+1]=[(x,mid[k],z),(mid[k],y,z)];break
                else:continue
                break
            else:raise ValueError('Conforming edge split failed')
        faces.extend(pieces)
    result=trimesh.Trimesh(vertices=vertices,faces=faces,process=False)
    if not result.is_volume or result.body_count!=mesh.body_count or result.euler_number!=mesh.euler_number or not np.isclose(result.volume,mesh.volume,rtol=1e-8,atol=1e-8):
        raise ValueError('Subdivision changed prior geometry or topology')
    return result


def adapt(mesh, patch, focal, cx, cy, max_shift_mm, step=2, passes=2, face_budget=250000, residual_mm=.25):
    if type(passes) is not int or not 1<=passes<=3 or type(face_budget) is not int or not len(mesh.faces)<=face_budget<=250000:
        raise ValueError('Invalid adaptive refinement budget')
    if any(type(x) not in (int,float) or not np.isfinite(x) for x in (focal,cx,cy,max_shift_mm,residual_mm)) or focal<=0 or not 0<residual_mm<max_shift_mm<=10 or type(step) is not int or step not in (1,2,3,4):
        raise ValueError('Invalid refinement geometry or tolerance')
    p=np.asarray(patch.vertices,dtype=float)
    if not mesh.is_volume or not np.isfinite(mesh.vertices).all() or np.any(mesh.vertices[:,2]<=1) or len(p)<4 or not np.isfinite(p).all() or np.any(p[:,2]<=1):raise ValueError('Require positive-depth closed prior and measured patch')
    def project(v):return v[:,:2]*focal/v[:,2,None]+[cx,cy]
    tree=cKDTree(project(p));out=mesh.copy();counts=[]
    for _ in range(passes):
        v=out.vertices;e=out.edges_unique;midpoint=v[e].mean(axis=1);uv=project(v)
        length=np.linalg.norm(uv[e[:,0]]-uv[e[:,1]],axis=1)
        dist,idx=tree.query(project(midpoint),k=4);z=p[idx,2];target=np.median(z,axis=1)
        residual=np.abs(target-midpoint[:,2]);normal=out.vertex_normals[e].mean(axis=1)
        facing=np.einsum('ij,ij->i',out.face_normals,out.triangles_center)<-.1*np.linalg.norm(out.triangles_center,axis=1)
        facing_edge=np.zeros(len(e),bool);np.logical_or.at(facing_edge,out.faces_unique_edges.ravel(),np.repeat(facing,3))
        eligible=facing_edge&(length>4*step)&(dist[:,-1]<=2*step)&(np.ptp(z,axis=1)<=np.maximum(.5,2.5*step*target/focal))&(residual>=residual_mm)&(residual<=max_shift_mm)&(np.einsum('ij,ij->i',normal,midpoint)<-.1*np.linalg.norm(midpoint,axis=1))
        ids=np.flatnonzero(eligible)
        # Every edge of a closed manifold has two incident faces; each split adds two triangles.
        count=min(len(ids),(face_budget-len(out.faces))//2)
        if not count:break
        ids=ids[np.lexsort((ids,-length[ids],-residual[ids]))[:count]]
        out=subdivide_edges(out,{tuple(sorted(map(int,e[i]))) for i in ids});counts.append(count)
    return out,{'method':'evidence_guided_conforming_subdivision','original_triangles':len(mesh.faces),'refined_triangles':len(out.faces),'split_edges_per_pass':counts,'geometry_unchanged_before_fusion':True,'residual_threshold_mm':residual_mm,'face_budget':face_budget}
