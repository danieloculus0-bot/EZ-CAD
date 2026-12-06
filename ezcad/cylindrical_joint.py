"""Two independent cylindrical joint coordinates, mm and degrees."""
from .modeling import val

KEYS=('translation_mm','rotation_deg')


def coordinates(value):
    if not isinstance(value,dict) or set(value)!=set(KEYS) or any(type(value[k]) not in (int,float) for k in KEYS):
        raise ValueError('Cylindrical joint requires translation_mm and rotation_deg')
    return {k:val(value[k]) for k in KEYS}


def checked(value,low,high):
    q=coordinates(value)
    if any(not low[k]<=q[k]<=high[k] for k in KEYS):
        raise ValueError('Cylindrical joint coordinate outside limits')
    return q


def interpolate(a,b,u):
    a,b=coordinates(a),coordinates(b)
    return {k:a[k]*(1-u)+b[k]*u for k in KEYS}
