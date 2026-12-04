"""Allocate full-figure surface samples to observed geometry, not empty space."""
import numpy as np


def tight_reconstruction(masks,projections,bounds,resolution):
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
    applied=False;reason=None
    if resolution==64 or float(np.max(gain))<1.1:
        mesh,receipt=(coarse,coarse_receipt) if resolution==64 else reconstruct(masks,projections,bounds,resolution)
        final=bounds
        reason='draft_or_limited_gain'
    else:
        try:
            mesh,receipt=reconstruct(masks,projections,candidate,resolution)
            if mesh.body_count!=coarse.body_count or np.any(mesh.bounds[0]>coarse.bounds[0]+old_step) or np.any(mesh.bounds[1]<coarse.bounds[1]-old_step):
                raise ValueError('Tight hull changed coarse coverage')
            final=candidate;applied=True
        except ValueError:
            mesh,receipt=reconstruct(masks,projections,bounds,resolution)
            final=bounds;reason='tight_bounds_failed_coverage_or_solver'
    receipt.update(grid_allocation={
        'method':'selected_silhouette_coarse_bounds',
        'applied':applied,'fallback_reason':reason,
        'initial_bounds':bounds.tolist(),'final_bounds':final.tolist(),
        'initial_spacing':((bounds[1]-bounds[0])/(resolution-1)).tolist(),
        'final_spacing':((final[1]-final[0])/(resolution-1)).tolist(),
        'coarse_margin_cells':3,'physical_scale_verified':False,
        'limitations':'Observed visual hull only. Narrow disconnected details below coarse sampling may be unresolved; no inferred hidden anatomy.'})
    return mesh,receipt
