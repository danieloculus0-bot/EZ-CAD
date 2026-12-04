"""Allocate full-figure surface samples to observed geometry, not empty space."""
import numpy as np


def remove_subvoxel_shells(mesh,coarse_count,spacing):
    """Discard only isolated closed shells smaller than one sampling cell.

    A finer grid can expose tiny positive islands or negative cavity shells
    along pixel-quantized silhouette intersections. Keep all larger components.
    Never silently collapse a real disconnected part to match the coarse hull.
    """
    import trimesh
    if mesh.body_count<=coarse_count:return mesh, []
    spacing=np.asarray(spacing,float)
    cell=float(np.prod(spacing))
    kept=[];removed=[]
    for part in mesh.split(only_watertight=False,repair=False):
        if (part.is_watertight and len(part.faces)<=12 and abs(float(part.volume))<cell
                and np.all(part.extents<=2*spacing)):
            removed.append({'triangles':len(part.faces),'signed_volume':float(part.volume),
                            'extents':part.extents.tolist()})
        else:kept.append(part)
    if len(kept)!=coarse_count or not removed:return mesh,[]
    result=trimesh.util.concatenate(kept)
    if not result.is_volume:return mesh,[]
    return result,removed


def tight_reconstruction(masks,projections,bounds,resolution,anchors=None):
    from .visual_hull import reconstruct
    bounds=np.asarray(bounds,dtype=float)
    # Coarse pass uses the exact selected view set, AFTER view rejection.
    # A hull made from rejected views would underestimate the subject extent.
    coarse,coarse_receipt=reconstruct(masks,projections,bounds,64)
    old_step=(bounds[1]-bounds[0])/63
    margin=3*old_step
    candidate=np.array([np.maximum(bounds[0],coarse.bounds[0]-margin),
                        np.minimum(bounds[1],coarse.bounds[1]+margin)])
    # Check every observed coarse component is represented and leave a
    # generous margin. The final solver independently rejects clipped fields.
    gain=(bounds[1]-bounds[0])/(candidate[1]-candidate[0])
    applied=False;reason=None;removed=[];failure_detail=None
    regional=None
    if anchors:
        from .body_region_coverage import evaluate,regressions
        regional={'coarse':evaluate(coarse,masks,projections,anchors)}
    if resolution==64 or float(np.max(gain))<1.1:
        mesh,receipt=(coarse,coarse_receipt) if resolution==64 else reconstruct(masks,projections,bounds,resolution)
        final=bounds
        reason='draft_or_limited_gain'
    else:
        try:
            mesh,receipt=reconstruct(masks,projections,candidate,resolution)
            mesh,removed=remove_subvoxel_shells(mesh,coarse.body_count,(candidate[1]-candidate[0])/(resolution-1))
            if mesh.body_count!=coarse.body_count or np.any(mesh.bounds[0]>coarse.bounds[0]+old_step) or np.any(mesh.bounds[1]<coarse.bounds[1]-old_step):
                raise ValueError('Tight hull changed coarse coverage')
            if regional is not None:
                regional['candidate']=evaluate(mesh,masks,projections,anchors)
                regional['regressed_regions']=regressions(regional['coarse'],regional['candidate'])
                if regional['regressed_regions']:
                    raise ValueError('Tight hull lost regional silhouette coverage: '+', '.join(regional['regressed_regions']))
            final=candidate;applied=True
        except ValueError as exc:
            mesh,receipt=reconstruct(masks,projections,bounds,resolution)
            final=bounds;reason='tight_bounds_failed_coverage_or_solver';failure_detail=str(exc);removed=[]
    if regional is not None:
        regional['final']=regional['candidate'] if applied else evaluate(mesh,masks,projections,anchors)
        regional['physical_accuracy_verified']=False
        receipt['regional_silhouette_coverage']=regional
    receipt.update(triangles=len(mesh.faces),bounds_mm=mesh.bounds.tolist(),volume_mm3=float(mesh.volume),watertight=bool(mesh.is_watertight))
    receipt.update(grid_allocation={
        'method':'selected_silhouette_coarse_bounds',
        'applied':applied,'fallback_reason':reason,'failure_detail':failure_detail,
        'removed_subvoxel_shells':removed,
        'initial_bounds':bounds.tolist(),'final_bounds':final.tolist(),
        'initial_spacing':((bounds[1]-bounds[0])/(resolution-1)).tolist(),
        'final_spacing':((final[1]-final[0])/(resolution-1)).tolist(),
        'coarse_margin_cells':3,'physical_scale_verified':False,
        'limitations':'Observed visual hull only. Narrow disconnected details below coarse sampling may be unresolved; no inferred hidden anatomy.'})
    return mesh,receipt
