"""Associative component occurrences; offsets are in the seed component's frame."""
import math
from .modeling import val, axis

def integer(n):
    if type(n) is not int or not 1<=n<=100:raise ValueError('Pattern count must be integer 1–100')
    return n

def expand(model):
    patterns=model.get('component_patterns',[])
    if not isinstance(patterns,list) or len(patterns)>100:raise ValueError('Invalid component patterns')
    if not patterns:return model
    features=list(model.get('features',[]))
    by_id={f['id']:f for f in features}
    if len(by_id)!=len(features):raise ValueError('Duplicate component ID')
    pattern_ids=set()
    out=list(features)
    for row in patterns:
        fid=row.get('id')
        if not isinstance(fid,str) or not fid or ':' in fid or fid in pattern_ids or fid in by_id:
            raise ValueError('Invalid or duplicate pattern ID')
        pattern_ids.add(fid)
        seed=by_id.get(row.get('source'))
        if seed is None or seed.get('type')!='component':raise ValueError('Pattern source must be an original component')
        if seed.get('suppressed') or row.get('suppressed'):continue
        a=row.get('axis','X')
        if a not in ('X','Y','Z'):raise ValueError('Invalid pattern axis')
        n=integer(row.get('count',3))
        kind=row.get('kind','rectangular')
        placements=[]
        if kind=='rectangular':
            b=row.get('axis2','Y');m=integer(row.get('count2',1))
            if b not in ('X','Y','Z') or (b==a and m>1):raise ValueError('Second axis must differ')
            dx=val(row.get('spacing',20));dy=val(row.get('spacing2',20))
            if n*m<2 or n*m>200 or (n>1 and not dx) or (m>1 and not dy):raise ValueError('Invalid pattern size or spacing')
            for i in range(n):
                for j in range(m):
                    if i or j:placements.append((f'{i}:{j}',tuple(i*dx*x+j*dy*y for x,y in zip(axis(a),axis(b))),0))
        elif kind=='circular':
            angle=val(row.get('angle',360));center=row.get('center',[0,0,0])
            if n<2 or not 0<abs(angle)<=360 or not isinstance(center,list) or len(center)!=3:raise ValueError('Invalid circular pattern')
            c=tuple(val(x) for x in center)
            step=angle/(n if abs(angle)==360 else n-1)
            for i in range(1,n):
                theta=step*i
                u=axis(a);r=math.radians(theta);co=math.cos(r);si=math.sin(r)
                dot=sum(x*y for x,y in zip(u,c))
                cross=(u[1]*c[2]-u[2]*c[1],u[2]*c[0]-u[0]*c[2],u[0]*c[1]-u[1]*c[0])
                rotated=tuple(x*co+y*si+z*dot*(1-co) for x,y,z in zip(c,cross,u))
                placements.append((str(i),tuple(x-y for x,y in zip(c,rotated)),theta))
        else:raise ValueError('Unsupported component pattern type')
        for key,xyz,theta in placements:
            occurrence=f'{fid}:{key}'
            if occurrence in by_id or any(f['id']==occurrence for f in out):raise ValueError('Pattern occurrence ID collision')
            f={'type':'component','id':occurrence,'name':seed.get('name',seed['id']),
               'document':seed['document'],'parent':seed['id'],'joint':{'kind':'fixed'},
               'pattern_source':seed['id'],'part_number':seed.get('part_number','')}
            f.update(zip(('tx','ty','tz'),xyz))
            f['r'+a.lower()]=theta
            out.append(f)
            if len(out)>200:raise ValueError('Expanded assembly exceeds 200 components')
    return {**model,'features':out}
