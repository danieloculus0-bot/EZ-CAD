"""Validated section definition and paper-space cutting-plane indicators."""
import math

# view, parent view, parent axis for the cut coordinate, sign of look direction
# FRONT normal = -Y, RIGHT = +X, TOP = +Z. Offsets use world XYZ inches.
CUTS = {'FRONT': ('TOP', 1, -1), 'RIGHT': ('TOP', 0, 1), 'TOP': ('FRONT', 1, 1)}
HATCH_PITCH_IN = .10


def validate_section(spec):
    if spec is None:
        return None
    if not isinstance(spec, dict) or not {'view', 'offset_in'} <= set(spec) or set(spec)-{'view','offset_in','source_reference'}:
        raise ValueError('Invalid section definition')
    view, offset = spec['view'], spec['offset_in']
    if not isinstance(view, str) or view not in CUTS:
        raise ValueError('Unsupported section direction')
    if isinstance(offset, bool) or not isinstance(offset, (int, float)) or not math.isfinite(offset) or abs(offset) > 1e6:
        raise ValueError('Invalid section offset in inches')
    result={'view':view, 'offset_in':float(offset)}
    if 'source_reference' in spec:
        ref=spec['source_reference']
        if not isinstance(ref,dict) or set(ref) not in (
                {'native_edge','t'},{'native_slot','t'},{'feature_id','role','t'}):
            raise ValueError('Section source requires a persistent native point reference')
        result['source_reference']=ref
    return result


def resolve_section_source(spec, projected, native_points, prism_points):
    if spec is None or 'source_reference' not in spec:
        return spec
    from .drawing_point_dimensions import _edges, _arcs, _resolve
    parent,axis,_=CUTS[spec['view']]
    try:
        point=_resolve(spec['source_reference'],_edges(projected,parent),_arcs(projected,parent),
                       view=parent,native=native_points,prisms=prism_points)
    except (ValueError,TypeError,KeyError) as exc:
        raise ValueError('Stale section source reference: '+str(exc)) from exc
    return {**spec,'offset_in':point[axis]/25.4}


def cutting_plane(el, text, spec, projected, transforms, letter='A'):
    parent, axis, sign = CUTS[spec['view']]
    _, _, lo, hi = projected[parent]
    other = 1-axis
    points = []
    for end in (lo[other], hi[other]):
        p = [0,0]
        p[axis], p[other] = spec['offset_in']*25.4, end
        points.append(list(transforms[parent](p)))
    # Extend beyond the parent envelope in paper inches.
    direction = 1 if points[1][other] > points[0][other] else -1
    points[0][other] -= .07*direction
    points[1][other] += .07*direction
    a,b = points
    el('line',x1=a[0],y1=a[1],x2=b[0],y2=b[1],stroke='black',
       stroke_width=.018,stroke_dasharray='.16 .035 .035 .035',data_cutting_plane=letter+'-'+letter)
    # Looking opposite the normal; screen Y is inverted.
    delta = -sign if axis == 0 else sign
    for p in points:
        tip = p[:]
        tip[axis] += .12*delta
        base = tip[:]
        base[axis] -= .06*delta
        left,right = base[:],base[:]
        left[other] -= .035
        right[other] += .035
        el('line',x1=p[0],y1=p[1],x2=tip[0],y2=tip[1],stroke='black',
           stroke_width=.018,data_cutting_arrow=letter+'-'+letter)
        el('polygon',points=' '.join(f'{x:.6f},{y:.6f}' for x,y in (tip,left,right)),
           fill='black',data_cutting_arrowhead=letter+'-'+letter)
        label = tip[:]
        label[axis] += .07*delta
        text(label[0],label[1]+.035,letter,.11,text_anchor='middle',data_cutting_label=letter)
