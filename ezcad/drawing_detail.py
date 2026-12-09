"""Circular detail views clipped from model-projected polylines, in mm."""
import math


def validate_detail(spec):
    if spec is None:
        return None
    if not isinstance(spec, dict) or not {'view', 'center_in', 'radius_in', 'scale'} <= set(spec) or set(spec)-{'view', 'center_in', 'radius_in', 'scale', 'at'}:
        raise ValueError('Invalid detail definition')
    view, center, radius, scale = (spec[k] for k in ('view', 'center_in', 'radius_in', 'scale'))
    if view not in ('TOP', 'FRONT', 'RIGHT'):
        raise ValueError('Unsupported detail parent view')
    def valid(v):
        return type(v) in (int, float) and math.isfinite(v) and abs(v) <= 1e6
    if not isinstance(center, list) or len(center) != 2 or not all(map(valid, center)):
        raise ValueError('Invalid detail center in projected inches')
    if not valid(radius) or radius <= 0 or not valid(scale) or scale <= 0:
        raise ValueError('Detail radius and scale must be positive finite numbers')
    result = dict(view=view, center_in=list(map(float, center)), radius_in=float(radius), scale=float(scale))
    if 'at' in spec:
        at = spec['at']
        if not isinstance(at,list) or len(at)!=2 or not all(map(valid,at)):
            raise ValueError('Invalid detail placement in sheet inches')
        result['at'] = list(map(float,at))
    return result


def clip_paths(paths, center, radius):
    """Clip each sampled line segment analytically to the circular boundary.

    Never connect separate paths across an excluded region.
    """
    cx, cy = center
    result = []
    for path in paths:
        for a, b in zip(path, path[1:]):
            x, y = a[0]-cx, a[1]-cy
            dx, dy = b[0]-a[0], b[1]-a[1]
            aa = dx*dx+dy*dy
            if aa <= 1e-24:
                continue
            bb = x*dx+y*dy
            cc = x*x+y*y-radius*radius
            disc = bb*bb-aa*cc
            if disc <= 0:
                continue
            t = math.sqrt(disc)
            lo, hi = max(0, (-bb-t)/aa), min(1, (-bb+t)/aa)
            if hi-lo <= 1e-12:
                continue
            result.append([(a[0]+u*dx, a[1]+u*dy) for u in (lo, hi)])
    return result


def draw_detail(el, text, spec, projected, transforms, slots, parent_scale, mode, label='B'):
    """Draw the source callout and independent-scale circular detail in ISO slot."""
    parent = spec['view']
    center = tuple(v*25.4 for v in spec['center_in'])
    radius = spec['radius_in']*25.4
    visible, hidden, _, _ = projected[parent]
    groups = [('wireframe' if mode == 'wireframe' else 'visible', clip_paths(visible, center, radius))]
    if mode == 'hidden':
        groups.insert(0, ('hidden', clip_paths(hidden, center, radius)))
    if not any(paths for _, paths in groups):
        raise ValueError('Detail circle contains no displayed model edges')
    scale = spec['scale']
    r = spec['radius_in']*scale
    x, y, w, h = slots['ISO']
    if 2*r > min(w-.20, h-.30):
        raise ValueError('Detail scale does not fit drawing slot')
    px, py = transforms[parent](center)
    pr = spec['radius_in']*parent_scale
    sx, sy, sw, sh = slots[parent]
    if px-pr < sx or px+pr > sx+sw or py-pr < sy or py+pr > sy+sh:
        raise ValueError('Detail callout does not fit parent view')
    el('circle', cx=px, cy=py, r=pr, fill='none', stroke='black', stroke_width=.009,
       stroke_dasharray='.08 .04', data_detail_callout=label)
    text(px+pr+.035, py-pr, label, .11, data_detail_label=label)
    cx, cy = x+w/2, y+h/2
    text(x,y-.12, f'DETAIL {label} ({scale:g}:1)', .13, data_detail_scale=scale)
    el('circle', cx=cx, cy=cy, r=r, fill='none', stroke='black', stroke_width=.009,
       data_detail_boundary=label)
    for kind, paths in groups:
        for path in paths:
            points = [(cx+(a-center[0])*scale/25.4, cy-(b-center[1])*scale/25.4) for a,b in path]
            style = {'stroke_dasharray': '.09 .045'} if kind == 'hidden' else {}
            el('polyline', points=' '.join(f'{a:.6f},{b:.6f}' for a,b in points),
               fill='none', stroke='black', stroke_width=.008 if kind == 'hidden' else .012,
               data_view='DETAIL '+label, data_edge=kind, **style)
