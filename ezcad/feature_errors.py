"""Translate geometry-kernel failures into actionable messages.

Open CASCADE reports failed fillets, chamfers and shells with terse
messages such as ``BRep_API: command not done``. Users need to know which
value to change, expressed in the document's own length unit.
"""
import math

_KERNEL_FAILURES = ('command not done', 'StdFail', 'Standard_Failure',
                    'Standard_ConstructionError', 'BRepOffset', 'NotDone')


def length(value_mm, units):
    """Format a millimetre value in the document's display unit."""
    try:
        v = float(value_mm)
    except (TypeError, ValueError):
        return str(value_mm)
    if not math.isfinite(v):
        return str(value_mm)
    if units == 'mm':
        return f'{v:.4g} mm'
    return f'{v / 25.4:.4g} in'


def kernel_failure(exc):
    text = f'{type(exc).__name__}: {exc}'
    return any(token in text for token in _KERNEL_FAILURES)


def explain(feature, exc, units='in'):
    """Return a user-facing message for a failed feature."""
    kind = feature.get('type') if isinstance(feature, dict) else None
    if isinstance(exc, KeyError) and exc.args and isinstance(exc.args[0], str):
        # A bare KeyError prints as "'included_angle'", which tells the user
        # nothing. Name the missing input instead.
        field = exc.args[0].replace('_', ' ')
        return f'Missing required value: {field}. Edit the feature and enter it.'
    if isinstance(exc, (TypeError, ValueError)) and 'could not convert' in str(exc):
        return f'{exc}. Enter a number, a fraction such as 1/4, or an expression.'
    if not kernel_failure(exc):
        return str(exc)
    size = length(feature.get('size'), units) if isinstance(feature, dict) else '?'
    if kind == 'fillet':
        return (f'Fillet radius {size} could not be applied. It is probably larger '
                'than an adjacent face or edge allows; reduce the radius or select fewer edges.')
    if kind == 'chamfer':
        return (f'Chamfer distance {size} could not be applied. It is probably larger '
                'than an adjacent face or edge allows; reduce the distance or select fewer edges.')
    if kind == 'shell':
        return shell_too_thick(feature, units)
    return f'{exc} (the geometry kernel could not complete this operation)'


def shell_too_thick(feature, units='in'):
    size = length(feature.get('size'), units)
    return (f'Shell thickness {size} is too large for this solid: the walls would '
            'meet or cross in its narrowest section. Reduce the thickness.')
