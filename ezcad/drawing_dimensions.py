"""Regenerated overall dimensions from native posed B-rep bounds.

References identify an occurrence (or whole assembly) and world axis.
No cached measurement is persisted; tolerances are explicit inch values.
These are envelope dimensions, not arbitrary topology-linked dimensions.
"""
import math
from decimal import Decimal

AXES = {'X': 'x', 'Y': 'y', 'Z': 'z'}


def _finite(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError('Expected finite numeric tolerance')
    return 0.0 if value == 0 else float(value)


def resolve_dimensions(pose, specs):
    if not isinstance(specs, list) or len(specs) > 100:
        raise ValueError('Expected up to 100 dimension specifications')
    result = []
    seen = set()
    for spec in specs:
        if not isinstance(spec, dict) or set(spec) - {'id', 'component_id', 'axis', 'plus', 'minus', 'precision', 'notation'}:
            raise ValueError('Invalid dimension specification')
        fid = spec.get('id')
        if not isinstance(fid, str) or not fid or fid in seen:
            raise ValueError('Invalid or duplicate dimension ID')
        seen.add(fid)
        axis = AXES.get(spec.get('axis'))
        if axis is None:
            raise ValueError('Expected X, Y or Z axis')
        component = spec.get('component_id')
        if component is not None and component not in pose:
            raise ValueError('Dimension references missing component')
        shapes = list(pose.values()) if component is None else [pose[component]]
        if not shapes:
            raise ValueError('Dimension requires geometry')
        boxes = [s.BoundingBox() for s in shapes]
        lo = min(getattr(b, axis+'min') for b in boxes)
        hi = max(getattr(b, axis+'max') for b in boxes)
        nominal = (hi-lo)/25.4
        if not math.isfinite(nominal) or nominal <= 0:
            raise ValueError('Invalid dimension extent')
        result.append({'id':fid,'component_id':component,'axis':axis.upper(),
                       'bounds_mm':[lo,hi],**format_size(nominal,spec)})
    return result


def format_size(nominal, spec):
    """Single decimal tolerance contract for all linear size dimensions."""
    if not math.isfinite(nominal) or nominal <= 0:
        raise ValueError('Invalid dimension size')
    precision = spec.get('precision', 3)
    if type(precision) is not int or not 0 <= precision <= 6:
        raise ValueError('Invalid dimension precision')
    plus = _finite(spec.get('plus', 0))
    minus = _finite(spec.get('minus', 0))
    if min(plus, minus) < 0 or minus > nominal:
        raise ValueError('Invalid bilateral tolerance')
    notation = spec.get('notation','inline')
    if notation not in ('inline','stacked','limits','basic'):
        raise ValueError('Unsupported dimension notation')
    explicit = 'plus' in spec or 'minus' in spec
    if notation in ('stacked','limits') and not explicit:
        raise ValueError('Stacked or limit notation requires explicit tolerances')
    if notation == 'basic' and explicit:
        raise ValueError('Basic dimensions cannot carry direct plus/minus tolerances')
    nominal_text = f'{nominal:.{precision}f}'
    if Decimal(nominal_text) == 0:
        raise ValueError('Positive dimension rounds to zero; increase dimension precision')
    label = nominal_text
    if 'plus' in spec or 'minus' in spec:
        label += (f' ±{plus:.{precision}f}' if plus == minus else
                  f' +{plus:.{precision}f}/-{minus:.{precision}f}')
    elif notation != 'basic':
        label += ' (REF)'
    # Derive acceptance limits from the same displayed decimal values
    # used by bilateral notation and inspection export.
    plus_text = f'+{plus:.{precision}f}'
    minus_text = f'-{minus:.{precision}f}'
    upper = format(Decimal(nominal_text) + Decimal(plus_text), f'.{precision}f')
    lower = format(Decimal(nominal_text) + Decimal(minus_text), f'.{precision}f')
    if explicit and Decimal(lower) < 0:
        raise ValueError('Displayed lower size limit cannot be negative; increase precision or revise tolerance')
    if explicit and (plus > 0 and Decimal(plus_text) == 0 or minus > 0 and Decimal(minus_text) == 0):
        raise ValueError('Nonzero tolerance rounds to zero; increase dimension precision')
    if notation=='limits': label = upper+' / '+lower
    return {'nominal_in':nominal,'plus_in':plus,'minus_in':minus,
            'label':label,'notation':notation,'nominal_text':nominal_text,
            'upper_text':upper,'lower_text':lower,'plus_text':plus_text,'minus_text':minus_text}
