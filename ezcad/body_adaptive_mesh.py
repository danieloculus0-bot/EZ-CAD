"""Conforming geometry-only midpoint subdivision of local body regions."""
import numpy as np
import trimesh

MAX_FACES=250_000
# Each selected undirected edge receives one shared midpoint; the adjacent
# triangles use that same index. Entries reference a,b,c,ab,bc,ca.
PATTERNS={0:((0,1,2),),1:((0,3,2),(3,1,2)),
          2:((1,4,0),(4,2,0)),3:((1,4,3),(0,3,2),(3,4,2)),
          4:((2,5,1),(5,0,1)),5:((0,3,5),(3,1,2),(3,2,5)),
          6:((2,5,4),(1,4,0),(4,5,0)),
          7:((0,3,5),(3,1,4),(5,4,2),(3,4,5))}


def edge_table(mesh):
    f=np.asarray(mesh.faces,np.int64)
    edges=np.sort(f[:,[0,1,1,2,2,0]].reshape(-1,2),axis=1)
    unique,inverse,counts=np.unique(edges,axis=0,return_inverse=True,return_counts=True)
    return unique,inverse.reshape(-1,3),counts


def split_edges(mesh,selected):
    """Split explicit original edge pairs. Deterministic vertex/face ordering."""
    edges,ids,counts=edge_table(mesh)
    selected=np.asarray(selected,np.int64).reshape(-1,2)
    if not len(selected):return mesh
    if not mesh.is_volume or np.any(counts!=2):raise ValueError('Require closed two-manifold mesh')
    n=len(mesh.vertices)
    selected=np.sort(selected,axis=1)
    if np.any(selected<0) or np.any(selected>=n):raise ValueError('Invalid subdivision edge')
    keys=edges[:,0]*n+edges[:,1]
    query=selected[:,0]*n+selected[:,1]
    idx=np.searchsorted(keys,query)
    if np.any(idx>=len(keys)) or not np.array_equal(keys[idx],query) or len(set(idx))!=len(idx):
        raise ValueError('Unknown or repeated subdivision edge')
    if len(mesh.faces)+2*len(idx)>MAX_FACES:raise ValueError('Subdivision exceeds native face limit')
    mids=np.full(len(edges),-1,np.int64);mids[idx]=np.arange(n,n+len(idx))
    local=mids[ids];flags=(local>=0)@np.array([1,2,4])
    corners=np.column_stack((mesh.faces,local))
    faces=[]
    for flag,pattern in PATTERNS.items():
        rows=corners[flags==flag]
        if len(rows):faces.append(rows[:,np.asarray(pattern)].reshape(-1,3))
    vertices=np.vstack((mesh.vertices,np.asarray(mesh.vertices)[selected].mean(axis=1)))
    result=trimesh.Trimesh(vertices=vertices,faces=np.concatenate(faces),process=False)
    if (not result.is_volume or result.body_count!=mesh.body_count or result.euler_number!=mesh.euler_number or
        len(result.faces)!=len(mesh.faces)+2*len(idx) or
        not np.isclose(result.volume,mesh.volume,rtol=1e-8,atol=0) or
        not np.isclose(result.area,mesh.area,rtol=1e-8,atol=0)):
        raise ValueError('Conforming subdivision failed surface invariants')
    return result


def choose_edges(mesh,regions,extent,face_limit=MAX_FACES):
    """Rank long/high-curvature edges only in supported anatomical neighborhoods."""
    if not np.isfinite(extent) or extent<=0 or not 4<=face_limit<=MAX_FACES:
        raise ValueError('Invalid subdivision budget')
    edges,ids,counts=edge_table(mesh)
    if np.any(counts!=2):raise ValueError('Require two incident faces per edge')
    v=np.asarray(mesh.vertices,float)
    mid=v[edges].mean(axis=1);length=np.linalg.norm(v[edges[:,1]]-v[edges[:,0]],axis=1)
    order=np.argsort(ids.ravel(),kind='stable').reshape(-1,2)//3
    normals=np.asarray(mesh.face_normals)
    curvature=1-np.clip(np.einsum('ij,ij->i',normals[order[:,0]],normals[order[:,1]]),-1.,1.)
    score=np.zeros(len(edges))
    for name,points in regions.items():
        detail=name=='head' or name.endswith(('_hand','_foot','_detail'))
        radius=(.09 if detail else .12)*extent
        target=(.006 if name.endswith('_detail') else .012 if detail else .025)*extent
        for point in points:
            distance=np.linalg.norm(mid-np.asarray(point,float),axis=1)
            value=length/target*(1+np.minimum(curvature,1.))
            score=np.maximum(score,np.where(distance<=radius,value,0.))
    candidates=np.flatnonzero(score>1.)
    # At most 50% extra faces, and never exceed the native import face limit.
    budget=max(0,min((face_limit-len(mesh.faces))//2,len(mesh.faces)//4,12_000))
    ranked=candidates[np.lexsort((candidates,-score[candidates]))][:budget]
    return edges[np.sort(ranked)]


def subdivide(mesh,regions,extent,face_limit=MAX_FACES):
    selected=choose_edges(mesh,regions,extent,face_limit)
    result=split_edges(mesh,selected)
    return result,selected,{'faces_before':len(mesh.faces),'faces_after':len(result.faces),
                            'edges_split':len(selected),'vertices_added':len(selected),
                            'surface_changed':False,'detail_accuracy_verified':False}
