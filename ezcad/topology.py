"""Conservative feature-provenance references for a single rectangular extrusion.

The role is a geometric boundary identity, never an OCCT enumeration index.
Only the explicitly supported history is eligible. Other geometry retains the
legacy exact-match behavior; no nearest-edge fallback is permitted.
"""
import math
from .modeling import reference, resolve

TOL = 1e-5


def _bounds(shape):
    b = shape.BoundingBox()
    return [[b.xmin,b.ymin,b.zmin],[b.xmax,b.ymax,b.zmax]]


def prism_context(features, shape):
    active = [f for f in features if not f.get('suppressed')]
    if len(active) != 2 or shape is None:
        return None
    sketch, extrusion = active
    if (sketch.get('type') != 'sketch' or sketch.get('kind') != 'rectangle'
            or extrusion.get('type') != 'extrude'
            or extrusion.get('sketch') != sketch.get('id')
            or extrusion.get('operation','join') != 'join'):
        return None
    bounds = _bounds(shape)
    lengths = [b-a for a,b in zip(*bounds)]
    if (min(lengths) <= 10*TOL or len(shape.Solids()) != 1
            or len(shape.Faces()) != 6 or len(shape.Edges()) != 12
            or not all(f.geomType() == 'PLANE' for f in shape.Faces())
            or not all(e.geomType() == 'LINE' for e in shape.Edges())
            or not math.isclose(shape.Volume(), math.prod(lengths), rel_tol=1e-7, abs_tol=TOL)):
        return None
    return {'source': {'sketch':sketch['id'], 'extrusion':extrusion['id'],
                       'plane':sketch.get('plane','XY'),
                       'direction':1 if float(extrusion['distance']) > 0 else -1},
            'bounds':bounds}


def _role(ref, bounds):
    try:
        if len(bounds) != 2 or any(len(v) != 3 for v in bounds) or len(ref['center']) != 3:
            return None
        lo,hi = [[float(x) for x in v] for v in bounds]
        center = [float(x) for x in ref['center']]
        measure = float(ref['measure'])
        if not all(math.isfinite(x) for x in lo+hi+center+[measure]):
            return None
        lengths = [b-a for a,b in zip(lo,hi)]
        if min(lengths) <= 10*TOL:
            return None
        role = []
        for a,b,c in zip(lo,hi,center):
            matches = [label for label,p in [('min',a),('mid',(a+b)/2),('max',b)]
                       if abs(c-p) < TOL]
            if len(matches) != 1:
                return None
            role.append(matches[0])
        varying = [n for n,v in zip(lengths,role) if v == 'mid']
        expected = {'LINE':1,'PLANE':2}.get(ref['kind'])
        if expected is None or len(varying) != expected:
            return None
        if not math.isclose(measure,math.prod(varying),rel_tol=1e-8,abs_tol=TOL):
            return None
        return role
    except (KeyError,TypeError,ValueError,OverflowError):
        return None


def persistent_reference(obj, context):
    ref = reference(obj)
    if context is not None:
        role = _role(ref,context['bounds'])
        if role is not None:
            ref['topology'] = {'scheme':'rect-extrusion-v1', 'source':context['source'],
                               'bounds':context['bounds'], 'role':role}
    return ref


def resolve_persistent(objects, ref, context):
    if not isinstance(ref,dict) or 'topology' not in ref:
        return resolve(objects,ref)
    topology = ref['topology']
    error = 'Selected geometry provenance changed or is ambiguous; reselect'
    if (not isinstance(topology,dict) or topology.get('scheme') != 'rect-extrusion-v1'
            or context is None or topology.get('source') != context['source']):
        raise ValueError(error)
    role = _role(ref,topology.get('bounds',[]))
    if role is None or role != topology.get('role'):
        raise ValueError(error)
    matches = [o for o in objects if reference(o)['kind'] == ref['kind']
               and _role(reference(o),context['bounds']) == role]
    if len(matches) != 1:
        raise ValueError(error)
    return matches[0]
