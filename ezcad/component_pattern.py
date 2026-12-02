"""Associative component patterns in assembly world coordinates."""
import math
from .modeling import val,axis

def count(n):
    if type(n) is not int or not 1<=n<=100:raise ValueError('Pattern count must be integer 1–100')
    return n

def validate(f,parts):
    source=f.get('source')
    if source not in parts:raise ValueError('Pattern source must be an earlier active component')
    kind=f.get('kind','rectangular');a=f.get('axis','X')
    if a not in 'XYZ' or len(a)!=1:raise ValueError('Invalid pattern axis')
    n=count(f.get('count',3));result={'source':source,'kind':kind,'axis':a,'count':n}
    if kind=='rectangular':
        b=f.get('axis2','Y');m=count(f.get('count2',1))
        if b not in ('X','Y','Z') or b==a and m>1:raise ValueError('Second pattern axis must differ')
        spacing=val(f.get('spacing',20));spacing2=val(f.get('spacing2',20))
        if (n>1 and not spacing) or (m>1 and not spacing2) or n*m<2 or n*m>200:raise ValueError('Invalid rectangular pattern count or spacing')
        result.update(axis2=b,count2=m,spacing=spacing,spacing2=spacing2,occurrences=n*m-1)
    elif kind=='circular':
        angle=val(f.get('angle',360));center=f.get('center',[0,0,0])
        if n<2 or not 0<abs(angle)<=360 or not isinstance(center,list) or len(center)!=3:raise ValueError('Invalid circular pattern')
        result.update(angle=angle,center=tuple(val(x) for x in center),occurrences=n-1)
    else:raise ValueError('Unsupported pattern type')
    return result

def occurrences(fid,spec,shape):
    a=axis(spec['axis']);out={}
    if spec['kind']=='rectangular':
        b=axis(spec['axis2'])
        for i in range(spec['count']):
            for j in range(spec['count2']):
                if i or j:
                    out[f'{fid}:{i}:{j}']=shape.translate(tuple(x*i*spec['spacing']+y*j*spec['spacing2'] for x,y in zip(a,b)))
    else:
        c=spec['center'];end=tuple(x+y for x,y in zip(c,a))
        step=spec['angle']/(spec['count'] if abs(spec['angle'])==360 else spec['count']-1)
        for i in range(1,spec['count']):out[f'{fid}:{i}']=shape.rotate(c,end,step*i)
    return out
