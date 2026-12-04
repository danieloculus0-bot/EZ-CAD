"""Bounded positive/negative impressions using existing positioned STL geometry."""
import math
import numpy as np


def emboss(mesh, tool, mode):
    from .hybrid_conversion import faceted_solid
    from .hybrid import cad_mesh
    if mode not in ('raised','recessed'):
        raise ValueError('Choose raised or recessed Emboss')
    target, stamp = faceted_solid(mesh), faceted_solid(tool)
    v, tv = target.Volume(), stamp.Volume()
    overlap = target.intersect(stamp).Volume()
    tol = max(1e-7, v*1e-9, tv*1e-9)
    if not math.isfinite(overlap) or overlap <= tol:
        raise ValueError('Emboss tool must overlap the target body')
    if mode == 'raised':
        change = tv-overlap
        result = target.fuse(stamp).clean()
        expected = v+change
    else:
        change = overlap
        result = target.cut(stamp).clean()
        expected = v-change
    if (change <= tol or expected <= tol or not result.isValid() or
            len(result.Solids()) != 1 or not math.isclose(result.Volume(), expected, rel_tol=1e-7, abs_tol=tol)):
        raise ValueError('Emboss must change material and retain one valid solid')
    out = cad_mesh(result)
    if (not out.is_volume or len(out.faces)>250000 or np.any(abs(out.vertices)>1e6)
            or not math.isclose(out.volume,expected,rel_tol=1e-6,abs_tol=tol)):
        raise ValueError('Emboss failed closed-volume validation')
    return out


def emboss_from_source(mesh, snapshot, mode):
    from .hybrid import load_body
    # A bounded, unedited source snapshot prevents recursive edit graphs.
    if (not isinstance(snapshot,dict) or snapshot.get('type')!='mesh_body'
            or snapshot.get('format')!='stl' or snapshot.get('mesh_edits')
            or snapshot.get('mesh_operation','separate')!='separate'):
        raise ValueError('Emboss requires a separate unedited STL tool body')
    tool,_=load_body(snapshot)
    return emboss(mesh,tool,mode)
