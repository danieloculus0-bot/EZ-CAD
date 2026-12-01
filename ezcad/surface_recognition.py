"""Conservative reverse engineering of straight circular solids from triangle meshes."""
import math
import numpy as np
import trimesh
import cadquery as cq


def recognize_circular(mesh, tolerance_mm=.05, max_volume_error=.005):
    """Return analytic cylinder or coaxial tube plus a bounded fit report.

    Only complete straight-sided, two-cap, single-shell meshes qualify. The
    fit is inferred geometry, not recovered original design intent.
    """
    if not math.isfinite(tolerance_mm) or not 0<tolerance_mm<=1:
        raise ValueError('Tolerance must be positive and at most 1 mm')
    if not math.isfinite(max_volume_error) or not 0<max_volume_error<=.02:
        raise ValueError('Volume error limit must be positive and at most 2%')
    m=mesh.copy();m.merge_vertices(digits_vertex=8)
    if len(m.faces)>250000 or not m.is_volume or len(m.split(only_watertight=False,repair=False))!=1:
        raise ValueError('Recognition requires one closed positive-volume mesh under 250,000 faces')
    if not np.isfinite(m.vertices).all() or not m.nondegenerate_faces().all():
        raise ValueError('Invalid source triangles')
    v=m.vertices; normals=m.face_normals; extent=float(max(m.extents)); eps=max(1e-7,extent*1e-6)
    # Candidate axes are dominant actual facet normals, not arbitrary PCA axes.
    canonical=normals.copy(); idx=np.argmax(abs(canonical),axis=1)
    canonical*=np.sign(canonical[np.arange(len(idx)),idx])[:,None]
    _,inv=np.unique(np.round(canonical,5),axis=0,return_inverse=True)
    inv=inv.ravel(); areas=np.bincount(inv,weights=m.area_faces)
    first=np.full(len(areas),len(normals));np.minimum.at(first,inv,np.arange(len(normals)))
    candidates=[]
    for g in np.argsort(areas)[-16:][::-1]:
        axis=canonical[first[g]]; z=v@axis; lo,hi=float(z.min()),float(z.max()); height=hi-lo
        if height<=eps:continue
        dot=abs(normals@axis); cap=dot>1-1e-6; side=dot<1e-5
        if not np.all(cap|side) or not cap.any() or not side.any():continue
        zf=z[m.faces]; bottom=np.all(abs(zf-lo)<=eps,axis=1);top=np.all(abs(zf-hi)<=eps,axis=1)
        if not np.array_equal(cap,bottom|top) or not bottom.any() or not top.any():continue
        if np.any(np.minimum(abs(zf[side]-lo),abs(zf[side]-hi))>eps):continue
        # Separate cylindrical sidewalls using adjacency restricted to side faces.
        adj=m.face_adjacency; adj=adj[np.all(side[adj],axis=1)]
        groups=trimesh.graph.connected_components(adj,nodes=np.flatnonzero(side))
        if len(groups) not in (1,2):continue
        u=np.cross(axis,np.eye(3)[np.argmin(abs(axis))]);u/=np.linalg.norm(u);w=np.cross(axis,u)
        xy=np.column_stack((v@u,v@w)); rings=[]; valid=True
        for group in groups:
            ids=np.unique(m.faces[group]); pts=xy[ids]; origin=pts.mean(axis=0); q=pts-origin
            fit,_,rank,_=np.linalg.lstsq(np.column_stack((2*q,np.ones(len(q)))),np.sum(q*q,axis=1),rcond=None)
            if rank!=3:valid=False;break
            center=origin+fit[:2];rad=np.linalg.norm(pts-center,axis=1);r=float(rad.mean())
            residual=float(max(abs(rad-r)))
            if r<=eps or residual>tolerance_mm:valid=False;break
            angles=np.mod(np.arctan2(*(pts-center)[:,::-1].T),2*math.pi)
            # Verify matching top/bottom complete rings, including closure gap.
            a=np.sort(angles[abs(z[ids]-lo)<=eps]);b=np.sort(angles[abs(z[ids]-hi)<=eps])
            if len(a)<12 or len(a)!=len(b):valid=False;break
            # Compare in Cartesian coordinates to avoid angle branch ambiguity.
            from scipy.spatial import cKDTree
            ringlo=pts[abs(z[ids]-lo)<=eps];ringhi=pts[abs(z[ids]-hi)<=eps]
            if max(cKDTree(ringlo).query(ringhi)[0].max(),cKDTree(ringhi).query(ringlo)[0].max())>eps:valid=False;break
            gap=float(np.diff(np.r_[a,a[0]+2*math.pi]).max())
            if gap>=math.pi/2:valid=False;break
            # Each side triangle must span only neighboring angular stations.
            # This rejects chords crossing the interior and incomplete walls.
            p=xy[m.faces[group]]-center; ang=np.arctan2(p[:,:,1],p[:,:,0]);delta=np.angle(np.exp(1j*(ang[:,:,None]-ang[:,None,:])))
            span=float(np.max(abs(delta)))
            if span>gap+1e-5:valid=False;break
            bound=residual+(r+residual)*(1-math.cos(span/2))+eps
            rings.append((r,center,bound,residual,len(a)))
        if not valid:continue
        rings.sort(key=lambda x:x[0],reverse=True);outer=rings[0];inner=rings[1] if len(rings)==2 else None
        if inner and (np.linalg.norm(outer[1]-inner[1])>eps or outer[0]-inner[0]<=eps):continue
        bound=max(r[2] for r in rings)+(float(np.linalg.norm(outer[1]-inner[1])) if inner else 0.)
        if bound>tolerance_mm:continue
        start=u*outer[1][0]+w*outer[1][1]+axis*lo
        radius=outer[0];inside=inner[0] if inner else 0.
        volume=math.pi*(radius**2-inside**2)*height;error=abs(volume-m.volume)/m.volume
        if error>max_volume_error:continue
        # Check cap area against polygonal ring areas to guard against false positives.
        caparea=math.pi*(radius**2-inside**2)
        if any(abs(float(m.area_faces[mask].sum())-caparea)/caparea>max_volume_error for mask in (top,bottom)):continue
        solid=cq.Solid.makeCylinder(radius,height,cq.Vector(*start),cq.Vector(*axis))
        if inner:solid=solid.cut(cq.Solid.makeCylinder(inside,height,cq.Vector(*start),cq.Vector(*axis))).clean()
        if not solid.isValid() or len(solid.Solids())!=1 or not math.isclose(solid.Volume(),volume,rel_tol=1e-8):continue
        candidates.append((solid,{'kind':'tube' if inner else 'cylinder','axis':axis.tolist(),'base_mm':start.tolist(),'outer_radius_mm':radius,'inner_radius_mm':inside,'height_mm':height,'source_faces':len(m.faces),'analytic_faces':len(solid.Faces()),'surface_chord_error_bound_mm':bound,'tolerance_mm':tolerance_mm,'source_volume_mm3':float(m.volume),'analytic_volume_mm3':volume,'volume_error_fraction':error,'original_feature_history_recovered':False,'full_surface_hausdorff_verified':False}))
    if not candidates:raise ValueError('No complete circular extrusion meets the selected tolerance; retain the mesh or use faceted conversion')
    return min(candidates,key=lambda p:p[1]['surface_chord_error_bound_mm'])
