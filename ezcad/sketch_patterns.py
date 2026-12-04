"""Regenerate sketch pattern occurrences from explicit, persistent seed indices."""
import copy
import math

def expand_patterns(entities,patterns):
    if not isinstance(entities,list) or not 1<=len(entities)<=100 or not isinstance(patterns,list) or len(patterns)>32:
        raise ValueError('Invalid sketch pattern table')
    result=copy.deepcopy(entities)
    def finite(v):
        return type(v) in (int,float) and math.isfinite(v) and abs(v)<=1e6
    def count(v):
        if type(v) is not int or not 1<=v<=100:raise ValueError('Pattern count must be an integer from 1 to 100')
        return v
    def transform(e,p):
        def point(q):
            if not isinstance(q,list) or len(q)!=2 or not all(finite(v) for v in q):raise ValueError('Invalid seed point')
            out=p(q)
            if not all(finite(v) for v in out):raise ValueError('Pattern exceeds sketch bounds')
            return [0 if abs(v)<1e-12 else v for v in out]
        if isinstance(e,list) and len(e)==2:return [point(q) for q in e]
        if isinstance(e,dict) and set(e)=={'circle'}:
            return {'circle':point(e['circle'][:2])+[e['circle'][2]]}
        if isinstance(e,dict) and set(e)=={'arc'}:
            return {'arc':[point(q) for q in e['arc']]}
        raise ValueError('Unsupported pattern seed')
    for row in patterns:
        if not isinstance(row,dict):raise ValueError('Invalid sketch pattern')
        ids=row.get('indices')
        if not isinstance(ids,list) or not ids or any(type(i) is not int or not 0<=i<len(entities) for i in ids) or len(set(ids))!=len(ids):
            raise ValueError('Pattern must reference distinct existing seed entities')
        options=row.get('options')
        if not isinstance(options,dict):raise ValueError('Invalid pattern options')
        before=len(result)
        def add(p):
            if len(result)+len(ids)>100:raise ValueError('Pattern exceeds the 100-entity sketch limit')
            result.extend(transform(entities[i],p) for i in ids)
        if options.get('type')=='rectangular':
            nx,ny=count(options.get('nx')),count(options.get('ny'));dx,dy=options.get('dx'),options.get('dy')
            if not finite(dx) or not finite(dy) or (nx>1 and abs(dx)<1e-6) or (ny>1 and abs(dy)<1e-6):
                raise ValueError('Enter nonzero spacing along repeated axes')
            for j in range(ny):
                for i in range(nx):
                    if i or j:add(lambda p:[p[0]+i*dx,p[1]+j*dy])
        elif options.get('type')=='circular':
            n=count(options.get('count'));center,angle=options.get('center'),options.get('angle')
            if not isinstance(center,list) or len(center)!=2 or not all(finite(v) for v in center) or not finite(angle) or not 1e-6<=abs(angle)<=360:
                raise ValueError('Invalid rotation center or sweep')
            step=math.radians(angle)/(n if abs(angle)==360 else max(1,n-1))
            for i in range(1,n):
                c,s=math.cos(i*step),math.sin(i*step)
                add(lambda p:[center[0]+c*(p[0]-center[0])-s*(p[1]-center[1]),center[1]+s*(p[0]-center[0])+c*(p[1]-center[1])])
        else:raise ValueError('Unknown pattern type')
        if len(result)==before:raise ValueError('Pattern must add at least one occurrence')
    return result
