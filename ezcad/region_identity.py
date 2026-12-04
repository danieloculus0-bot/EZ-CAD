"""Conservative directed source-edge provenance for planar profile cells."""
import math
from collections import Counter

TOL=1e-7
TAU=2*math.pi

def _sub(a,b):return (a[0]-b[0],a[1]-b[1])
def _cross(a,b):return a[0]*b[1]-a[1]*b[0]
def _dot(a,b):return a[0]*b[0]+a[1]*b[1]
def _angle(p,c):return math.atan2(p[1]-c[1],p[0]-c[0])

def _circle_arc(a,m,b):
    u,v=_sub(m,a),_sub(b,a);d=2*_cross(u,v)
    if abs(d)<1e-12:raise ValueError('Degenerate arc')
    uu,vv=_dot(u,u),_dot(v,v)
    c=(a[0]+(uu*v[1]-vv*u[1])/d,a[1]+(vv*u[0]-uu*v[0])/d)
    r=math.dist(a,c);start=_angle(a,c)
    mid=(_angle(m,c)-start)%TAU;end=(_angle(b,c)-start)%TAU
    sweep=end if mid<end else end-TAU
    return c,r,start,sweep

def _source(e):
    if isinstance(e,list) and len(e)==2:
        return ('line',e[0],e[1])
    if isinstance(e,dict) and 'circle' in e:
        x,y,r=e['circle'];return ('circle',(x,y),r,0,TAU)
    if isinstance(e,dict) and 'arc' in e:
        return ('arc',*_circle_arc(*e['arc']))
    raise ValueError('Unsupported source edge')

def _on(p,s):
    if s[0]=='line':
        a,b=s[1:];d=_sub(b,a);l=math.hypot(*d)
        if l<TOL:return False
        t=_dot(_sub(p,a),d)/(l*l)
        return abs(_cross(d,_sub(p,a)))/l<=TOL and -TOL/l<=t<=1+TOL/l
    _,c,r,start,sweep=s
    if abs(math.dist(p,c)-r)>TOL:return False
    if s[0]=='circle':return True
    direction=1 if sweep>0 else -1
    q=(direction*(_angle(p,c)-start))%TAU
    return q<=abs(sweep)+TOL/r or TAU-q<=TOL/r

def _segments(loop):
    if isinstance(loop,list):
        return [('line',a,b) for a,b in zip(loop,loop[1:]+loop[:1])]
    if 'circle' in loop:
        x,y,r=loop['circle'];return [('circle',(x,y),r,0,TAU)]
    a=loop['start'];out=[]
    for s in loop['segments']:
        if 'line' in s:b=s['line'];out.append(('line',a,b))
        else:
            m,b=s['arc'];out.append(('arc',a,m,b))
        a=b
    return out

def _canonical(seq):
    return min(tuple(seq[i:]+seq[:i]) for i in range(len(seq)))

def _signatures(entities,rows):
    if not isinstance(entities,list) or not isinstance(rows,list) or not 1<=len(entities)<=500 or not 1<=len(rows)<=32:
        return {}
    try:sources=[_source(e) for e in entities]
    except (ValueError,TypeError,KeyError):return {}
    def nodes(p):return tuple(i for i,s in enumerate(sources) if _on(p,s))
    def boundary(loop,outer):
        seq=[];area=0.0
        for part in _segments(loop):
            kind=part[0]
            if kind=='circle':
                _,c,r,_,_=part
                matches=[i for i,s in enumerate(sources) if s[0]=='circle' and math.dist(c,s[1])<=TOL and abs(r-s[2])<=TOL]
                if len(matches)!=1:return None
                return (('full-circle',matches[0]),)
            if kind=='line':
                _,a,b=part;m=[(a[k]+b[k])/2 for k in range(2)]
                matches=[i for i,s in enumerate(sources) if s[0]=='line' and all(_on(p,s) for p in (a,m,b))]
                if len(matches)!=1:return None
                i=matches[0];s=sources[i];direction=1 if _dot(_sub(b,a),_sub(s[2],s[1]))>0 else -1
                area+=_cross(a,b)/2
            else:
                _,a,m,b=part;c,r,start,sweep=_circle_arc(a,m,b)
                matches=[i for i,s in enumerate(sources) if s[0] in ('circle','arc') and math.dist(c,s[1])<=TOL and abs(r-s[2])<=TOL and all(_on(p,s) for p in (a,m,b))]
                if len(matches)!=1:return None
                i=matches[0];s=sources[i];direction=1 if sweep*s[4]>0 else -1
                area+=(_cross(c,_sub(b,a))+r*r*sweep)/2
            seq.append((i,direction,nodes(a),nodes(b)))
        if not seq or abs(area)<1e-10:return None
        if (area>0)!=outer:seq=[(i,-d,b,a) for i,d,a,b in reversed(seq)]
        if len(set(seq))!=len(seq):return None
        return _canonical(seq)
    out={}
    try:
        for row in rows:
            outer=boundary(row['outer'],True)
            holes=[boundary(h,False) for h in row.get('holes',[])]
            if outer is not None and all(h is not None for h in holes):
                out[row['id']]=(outer,tuple(sorted(holes,key=repr)))
    except (ValueError,TypeError,KeyError,ZeroDivisionError):return {}
    return out

def retain_line_region_ids(old_entities,old_rows,new_entities,new_rows):
    """Transfer only unique directed boundary signatures with unchanged source ordering.

    The caller must preserve source entity identities and must not use this after
    trim, insertion, deletion or arbitrary replacement. No geometric proximity
    matching between old and new cells is performed.
    """
    if not isinstance(old_entities,list) or len(old_entities)!=len(new_entities):
        return new_rows
    try:
        if [_source(e)[0] for e in old_entities]!=[_source(e)[0] for e in new_entities]:return new_rows
    except (ValueError,TypeError,KeyError):return new_rows
    old=_signatures(old_entities,old_rows)
    new=_signatures(new_entities,new_rows)
    if not isinstance(old_rows,list) or len(old)!=len(old_rows) or len(new)!=len(new_rows):
        return new_rows
    if Counter(old.values())!=Counter(new.values()) or len(set(old.values()))!=len(old):
        return new_rows
    ids={signature:key for key,signature in old.items()}
    return [{**row,'id':ids[new[row['id']]]} for row in new_rows]
