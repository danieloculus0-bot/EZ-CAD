"""Node straight sketch segments into explicitly identified planar cells."""
import hashlib
import math
from shapely.geometry import LineString
from shapely.ops import polygonize_full, unary_union

def detect_regions(segments):
    if not isinstance(segments,list) or not 3<=len(segments)<=500:
        raise ValueError('Enter 3–500 line segments')
    lines=[]
    for seg in segments:
        if not isinstance(seg,list) or len(seg)!=2:
            raise ValueError('Each line requires two XY endpoints')
        for p in seg:
            if not isinstance(p,list) or len(p)!=2 or any(type(x) not in (int,float) or not math.isfinite(x) or abs(x)>1e6 for x in p):
                raise ValueError('Invalid segment endpoint')
        if math.dist(*seg)<1e-6:
            raise ValueError('Collapsed segment')
        lines.append(LineString(seg))
    faces,cuts,dangles,invalid=polygonize_full(unary_union(lines))
    if not cuts.is_empty or not dangles.is_empty or not invalid.is_empty:
        raise ValueError('Open or unused segments remain; close or trim them before detecting regions')
    if not 1<=len(faces.geoms)<=32:
        raise ValueError('Expected 1–32 closed regions')
    rows=[]
    for p in faces.geoms:
        if not p.is_valid or p.area<=1e-10:
            raise ValueError('Invalid closed region')
        p=p.normalize()
        key='cell_'+hashlib.sha256(p.wkb).hexdigest()[:24]
        rows.append({'id':key,'outer':[list(x) for x in list(p.exterior.coords)[:-1]],
                     'holes':[[list(x) for x in list(h.coords)[:-1]] for h in p.interiors]})
    return sorted(rows,key=lambda row:row['id'])
