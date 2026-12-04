"""Bounded, visibility-protected deformation toward an accepted reference."""
import numpy as np
from scipy.spatial import cKDTree
from .surface_coverage import Visibility


def protected_vertices(mesh, masks, projections):
    """Conservative vertex and face-centroid visibility, without a normal gate.

    Even a visible point outside the foreground mask is protected. The mask
    disagreement must not be turned into permission to invent anatomy.
    """
    if not 3<=len(masks)==len(projections)<=12:raise ValueError('Require qualified canonical cameras')
    if len(mesh.vertices)>20000 or len(mesh.faces)>40000:
        raise ValueError('Full vertex visibility exceeds completion budget')
    v=np.asarray(mesh.vertices,float);f=np.asarray(mesh.faces)
    p=np.vstack((v,mesh.triangles_center));engine=Visibility(mesh)
    protected=np.zeros(len(v),bool);centers=[]
    for mask,P in zip(masks,projections):
        P=np.asarray(P,float);m=np.asarray(mask,bool)
        if P.shape!=(3,4) or not np.isfinite(P).all() or m.ndim!=2 or not m.any():
            raise ValueError('Invalid canonical visibility view')
        camera=-np.linalg.solve(P[:,:3],P[:,3]);centers.append(camera)
        q=p@P[:,:3].T+P[:,3];h,w=m.shape
        if np.any(q[:,2]<=1e-8):raise ValueError('Completion mesh crosses camera plane')
        uv=q[:,:2]/q[:,2,None]
        # Protect points near the image edge as well as those within it.
        ids=np.flatnonzero((uv[:,0]>=-1)&(uv[:,0]<=w)&(uv[:,1]>=-1)&(uv[:,1]<=h))
        visible=ids[~engine.occluded(camera,p[ids])]
        protected[visible[visible<len(v)]]=True
        faces=visible[visible>=len(v)]-len(v)
        protected[f[faces].ravel()]=True
    if len(np.unique(np.round(centers,8),axis=0))<3 or not protected.any():
        raise ValueError('Insufficient distinct camera visibility')
    return protected


def complete(mesh,reference,masks,projections,anchors):
    from .body_contour_refine import geometry_ok
    from .body_prior_fit import silhouette_scores
    report={'accepted':False,'reason':'no_unsupported_surface','estimated':True,
            'observed_reconstruction_replaced':False,'physical_accuracy_verified':False}
    if not mesh.is_volume or not reference.is_volume:
        report['reason']='invalid_closed_geometry';return mesh,report
    extent=float(max(mesh.extents));origin=np.asarray(mesh.vertices,float)
    if not np.isfinite(extent) or extent<=0:raise ValueError('Invalid completion extent')
    protected=protected_vertices(mesh,masks,projections)
    report.update(protected_vertices=int(protected.sum()),unsupported_vertices=int((~protected).sum()))
    if protected.all():return mesh,report
    ids=np.flatnonzero(~protected);v=origin[ids]
    # Freeze a whole one-ring around protected triangles, then use a smooth
    # distance taper. The reference may guide only nearby, similarly oriented
    # surface points, not create disconnected pieces or absent limbs.
    f=np.asarray(mesh.faces);boundary=protected.copy()
    boundary[f[protected[f].any(1)].ravel()]=True
    distance=cKDTree(origin[boundary]).query(v)[0]
    taper=np.clip(distance/(.03*extent),0.,1.);taper=taper*taper*(3-2*taper)
    taper[boundary[ids]]=0.
    d,j=cKDTree(reference.vertices).query(v)
    n=np.asarray(mesh.vertex_normals)[ids];rn=np.asarray(reference.vertex_normals)[j]
    delta=np.asarray(reference.vertices)[j]-v
    normal=np.einsum('ij,ij->i',delta,n)
    tangential=np.linalg.norm(delta-normal[:,None]*n,axis=1)
    good=(d<=.03*extent)&(np.einsum('ij,ij->i',n,rn)>.8)&(tangential<=.01*extent)
    step=np.clip(normal,-.005*extent,.005*extent)*taper*good
    shift=np.zeros_like(origin);shift[ids]=n*step[:,None]
    changed=np.linalg.norm(shift,axis=1)>extent*1e-10
    report.update(transition_protected_vertices=int(boundary.sum()),changed_vertices=int(changed.sum()),
                  max_displacement_relative=float(np.linalg.norm(shift,axis=1).max()/extent))
    if not changed.any():report['reason']='no_qualified_reference_correction';return mesh,report
    trial=mesh.copy();trial.vertices=origin+shift
    if not np.array_equal(trial.vertices[protected],origin[protected]) or not geometry_ok(mesh,trial):
        report['reason']='geometry_integrity';return mesh,report
    if np.any(protected_vertices(trial,masks,projections)&changed):
        report['reason']='correction_became_visible';return mesh,report
    before=silhouette_scores(mesh,masks,projections,anchors)
    after=silhouette_scores(trial,masks,projections,anchors)
    for a,b in zip(before,after):
        if (b['iou']<a['iou']-.002 or any(b[k]>a[k]+.002 for k in ('missing_fraction','excess_fraction'))
            or set(a.get('regions',{}))!=set(b.get('regions',{}))):
            report['reason']='canonical_silhouette_regression';return mesh,report
        for key,x in a.get('regions',{}).items():
            y=b['regions'][key]
            if y['iou']<x['iou']-.005 or any(y[k]>x[k]+.005 for k in ('missing_fraction','excess_fraction')):
                report['reason']='regional_silhouette_regression';return mesh,report
    report.update(accepted=True,reason='bounded_unseen_reference_estimate',topology_changed=False,
                  protected_vertex_displacement=0.,hidden_geometry_verified=False,
                  limitations='Local deformation only; no new topology or missing appendages. Visibility is conditional on the reconstructed mesh.')
    return trial,report
