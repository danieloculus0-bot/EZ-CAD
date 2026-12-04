"""Minor included angle between three exact projected model points (degrees).

Paper placement changes arc radius, never measurement. No topology guessing.
"""
import math
from decimal import Decimal
from xml.etree import ElementTree as ET

NS = '{http://www.w3.org/2000/svg}'


def _number(value):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError('Expected finite angular value')
    return float(value)


def _point(value):
    if not isinstance(value, (tuple, list)) or len(value) != 2:
        raise ValueError('Expected a two-dimensional point')
    return tuple(map(_number, value))


def _rays(vertex, first, second):
    v, a, b = map(_point, (vertex, first, second))
    u, w = [(p[0]-v[0], p[1]-v[1]) for p in (a, b)]
    if min(math.hypot(*u), math.hypot(*w)) <= 1e-9:
        raise ValueError('Angular dimension needs two distinct rays')
    start = math.atan2(u[1], u[0])
    delta = math.atan2(u[0]*w[1]-u[1]*w[0], u[0]*w[0]+u[1]*w[1])
    if not 1e-9 < abs(delta) < math.pi-1e-9:
        raise ValueError('Angular dimension requires a noncollinear included angle')
    return v, start, delta


def resolve_angle(vertex, first, second, spec):
    """Measure in projected model coordinates, never in paper inches."""
    _, _, delta = _rays(vertex, first, second)
    nominal = abs(math.degrees(delta))
    precision = spec.get('precision', 2)
    if type(precision) is not int or not 0 <= precision <= 6:
        raise ValueError('Invalid angular precision')
    plus, minus = (_number(spec.get(k, 0)) for k in ('plus', 'minus'))
    if min(plus, minus) < 0 or minus > nominal or nominal+plus > 180:
        raise ValueError('Angular limits must lie between 0 and 180 degrees')
    explicit = 'plus' in spec or 'minus' in spec
    n, p, m = (format(abs(v), f'.{precision}f') for v in (nominal, plus, minus))
    nd, pd, md = map(Decimal, (n, p, m))
    if not 0 < nd < 180:
        raise ValueError('Angle rounds to a collinear value; increase precision')
    if (plus and not pd) or (minus and not md):
        raise ValueError('Nonzero angular tolerance rounds to zero; increase precision')
    lower, upper = nd-md, nd+pd
    if lower < 0 or upper > 180:
        raise ValueError('Displayed angular limits must lie between 0 and 180 degrees')
    label = n+'°'
    if explicit:
        label += (' ±'+p+'°' if plus == minus else ' +'+p+'°/-'+m+'°')
    else:
        label += ' (REF)'
    return dict(kind='ANGULAR', units='deg', nominal_deg=nominal, plus_deg=plus,
                minus_deg=minus, notation='inline', label=label, nominal_text=n,
                plus_text='+'+p, minus_text='-'+m,
                lower_text=format(lower,f'.{precision}f'), upper_text=format(upper,f'.{precision}f'))


def render_angle(root, ident, view, measurement, paper_points, at, slot):
    """Draw sampled minor arc, extension rays and label in physical sheet inches."""
    vertex, first, second = map(_point, paper_points)
    v, start, delta = _rays(vertex, first, second)
    radius = math.dist(v, _point(at))
    if radius < .18 or radius*abs(delta) < .13:
        raise ValueError('Angular dimension too small at this placement')
    def arc(a, r=radius):
        return (v[0]+r*math.cos(a), v[1]+r*math.sin(a))
    count = max(8, math.ceil(abs(delta)*radius/.025))
    if count > 2048:
        raise ValueError('Angular dimension exceeds drawing budget')
    points = [arc(start+delta*i/count) for i in range(count+1)]
    label = arc(start+delta/2, radius+.075)
    x,y,w,h = slot
    if not all(x<=p[0]<=x+w and y<=p[1]<=y+h for p in [v,*points,label]):
        raise ValueError('Angular dimension must fit in its parent view')
    g = ET.SubElement(root,NS+'g',{'data-dimension':ident,'data-angle-dimension':ident,'data-view':view})
    def line(a,b):
        ET.SubElement(g,NS+'line',dict(x1=str(a[0]),y1=str(a[1]),x2=str(b[0]),y2=str(b[1]),stroke='black',**{'stroke-width':'.008'}))
    line(v,points[0]); line(v,points[-1])
    ET.SubElement(g,NS+'polyline',dict(points=' '.join(f'{a:.6f},{b:.6f}' for a,b in points),fill='none',stroke='black',**{'stroke-width':'.008'}))
    for p, a, sign in ((points[0],start,1),(points[-1],start+delta,-1)):
        direction=sign*(1 if delta>0 else -1)
        t=(-math.sin(a)*direction,math.cos(a)*direction)
        n=(math.cos(a),math.sin(a))
        q=(p[0]+.065*t[0],p[1]+.065*t[1])
        triangle=[p,(q[0]+.022*n[0],q[1]+.022*n[1]),(q[0]-.022*n[0],q[1]-.022*n[1])]
        ET.SubElement(g,NS+'polygon',dict(points=' '.join(f'{a:.6f},{b:.6f}' for a,b in triangle),fill='black'))
    ET.SubElement(g,NS+'text',dict(x=str(label[0]),y=str(label[1]),**{'font-size':'.105','font-family':'monospace','text-anchor':'middle','data-location-label':'true'})).text=measurement['label']
