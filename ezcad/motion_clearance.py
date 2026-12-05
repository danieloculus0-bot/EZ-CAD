"""Explicit monitored-pair minimum separation at native sampled poses."""
import math
from .modeling import val


def validate(a, minimum=0., pairs=None, trace_component=None):
    if type(minimum) not in (int,float) or not math.isfinite(minimum) or not 0<=minimum<=10000:
        raise ValueError('Invalid minimum clearance')
    if pairs is None:pairs=[]
    if not isinstance(pairs,list) or len(pairs)>32:
        raise ValueError('Invalid clearance pair list')
    seen=set();out=[]
    for pair in pairs:
        if not isinstance(pair,list) or len(pair)!=2 or any(not isinstance(k,str) or k not in a.parts for k in pair) or pair[0]==pair[1]:
            raise ValueError('Select two distinct active components for clearance')
        key=tuple(sorted(pair))
        if key in seen:raise ValueError('Duplicate clearance pair')
        seen.add(key);out.append(key)
    if minimum>0 and not out:raise ValueError('Positive clearance requires explicit monitored pairs')
    if trace_component is not None and (not isinstance(trace_component,str) or trace_component not in a.parts):
        raise ValueError('Invalid trace component')
    return float(minimum),out


def measure(shapes,minimum,pairs):
    distances=[];violations=[]
    for a,b in pairs:
        distance=float(shapes[a].distance(shapes[b]))
        if not math.isfinite(distance) or distance<0:raise ValueError('Native clearance calculation failed')
        row={'a':a,'b':b,'distance_mm':distance,'required_mm':minimum}
        distances.append(distance)
        if distance+1e-7<minimum:violations.append(row)
    return {'minimum_clearance_mm':min(distances) if distances else None,'clearance_violations':violations}
