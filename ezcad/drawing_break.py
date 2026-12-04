"""Independent-scale broken orthographic view; source paths remain unchanged."""
import math

GAP_IN = .16


def validate_break(spec):
    if spec is None:
        return None
    if not isinstance(spec, dict) or set(spec) != {'view', 'start_in', 'end_in', 'scale'}:
        raise ValueError('Invalid break definition')
    view = spec['view']
    if view not in ('TOP', 'FRONT', 'RIGHT'):
        raise ValueError('Unsupported break parent view')
    a, b, scale = (spec[k] for k in ('start_in', 'end_in', 'scale'))
    if any(type(v) not in (int, float) or not math.isfinite(v) or abs(v) > 1e6
           for v in (a, b, scale)) or a >= b or scale <= 0:
        raise ValueError('Break requires increasing finite coordinates and positive scale')
    return dict(view=view, start_in=float(a), end_in=float(b), scale=float(scale))


def clip_side(paths, cut, left):
    """Clip projected line segments to one retained half-plane without joining gaps."""
    result = []
    for path in paths:
        for a, b in zip(path, path[1:]):
            ia, ib = ((p[0] <= cut if left else p[0] >= cut) for p in (a, b))
            if not ia and not ib:
                continue
            if ia != ib:
                t = (cut-a[0])/(b[0]-a[0])
                hit = (cut, a[1]+t*(b[1]-a[1]))
                a, b = (a, hit) if ia else (hit, b)
            if math.dist(a, b) > 1e-9:
                result.append([a, b])
    return result


def draw_break(el, text, spec, projected, slots, mode):
    """Render a supplemental broken view in the fourth slot, at its own scale."""
    visible, hidden, lo, hi = projected[spec['view']]
    start, end = spec['start_in']*25.4, spec['end_in']*25.4
    scale = spec['scale']
    if not lo[0] < start < end < hi[0]:
        raise ValueError('Break must lie strictly inside the source view extent')
    if (end-start)*scale/25.4 <= GAP_IN:
        raise ValueError('Break must shorten the view at the selected scale')
    x,y,w,h = slots['ISO']
    width = ((start-lo[0])+(hi[0]-end))*scale/25.4 + GAP_IN
    height = (hi[1]-lo[1])*scale/25.4
    if width > w-.20 or height > h-.45:
        raise ValueError('Break scale does not fit drawing slot')
    left_x, cy = x+(w-width)/2, y+(h-.15)/2
    cut_x = left_x+(start-lo[0])*scale/25.4
    mid_y = (lo[1]+hi[1])/2
    groups = [('wireframe' if mode == 'wireframe' else 'visible', visible)]
    if mode == 'hidden':
        groups.insert(0, ('hidden', hidden))
    retained = [[], []]
    for kind, paths in groups:
        for i, cut in enumerate((start, end)):
            clipped = clip_side(paths, cut, i == 0)
            retained[i].extend(clipped)
            for segment in clipped:
                points = [(left_x+(a-lo[0])*scale/25.4 if i == 0 else cut_x+GAP_IN+(a-end)*scale/25.4,
                           cy-(b-mid_y)*scale/25.4) for a,b in segment]
                style = {'stroke_dasharray': '.09 .045'} if kind == 'hidden' else {}
                el('polyline', points=' '.join(f'{a:.6f},{b:.6f}' for a,b in points),
                   fill='none', stroke='black', stroke_width=.008 if kind == 'hidden' else .012,
                   data_view='BREAK', data_edge=kind, **style)
    if not all(retained):
        raise ValueError('Break must retain displayed geometry on both sides')
    # Paper-space break marks span the retained profile, not model geometry.
    for bx in (cut_x, cut_x+GAP_IN):
        ys = [cy-height/2-.04, cy-height/4, cy, cy+height/4, cy+height/2+.04]
        pts = [(bx+d, yy) for d,yy in zip((0,.035,-.035,.035,0),ys)]
        el('polyline', points=' '.join(f'{a:.6f},{b:.6f}' for a,b in pts),
           fill='none', stroke='black', stroke_width=.009, data_break_mark='true')
    text(x,y-.12,f'BREAK {spec["view"]} ({scale:g}:1)',.13,data_break_scale=scale)
    text(x,y+h+.12,f'{(hi[0]-lo[0])/25.4:.3f} in FULL (REF)',.10,data_break_full='true')
