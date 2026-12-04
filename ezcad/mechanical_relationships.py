"""Persistent reviewed relationships for fixed reconstructed assemblies."""
import copy
import math
import numpy as np


def finite(v,lo=-1e6,hi=1e6):
    if type(v) not in (int,float) or not math.isfinite(v) or not lo<=v<=hi:
        raise ValueError('Invalid relationship dimension')
    return float(v)


def axis_frame(f,selector):
    if selector not in ('X','Y','Z'):raise ValueError('Select a local component datum axis')
    p=np.array([finite(f.get(k,0)) for k in ('tx','ty','tz')])
    d=np.eye(3)['XYZ'.index(selector)]
    for i,key in enumerate(('rx','ry','rz')):
        a=math.radians(finite(f.get(key,0),-360,360));u=np.eye(3)[i]
        d=d*math.cos(a)+np.cross(u,d)*math.sin(a)+u*np.dot(u,d)*(1-math.cos(a))
    return p,d


def apply(model,check_initial=False):
    """Return resolved copy and receipts. Relationships never mutate source docs."""
    from .parameters import resolve
    rel=model.get('mechanical_relationships')
    if rel is None:return model,[]
    if not isinstance(rel,dict) or not {'axes','dimensions'}<=set(rel)<={'axes','dimensions','placements','simultaneous'}:
        raise ValueError('Invalid mechanical relationship table')
    result=copy.deepcopy(model); by_id={}
    for f in result.get('features',[]):
        if f.get('suppressed'):continue
        if f.get('type')!='component' or f.get('parent') or (f.get('joint') or {}).get('kind','fixed')!='fixed':
            raise ValueError('Mechanical relationships require fixed root components')
        by_id[f['id']]=f
    axes,groups=rel['axes'],rel['dimensions']
    if not isinstance(axes,list) or len(axes)>64 or not isinstance(groups,list) or len(groups)>64:
        raise ValueError('Relationship count exceeds limit')
    def component(i):
        if not isinstance(i,str) or i not in by_id:raise ValueError('Relationship component missing or suppressed')
        return by_id[i]
    receipts=[];used=set();names=set()
    for g in groups:
        if not isinstance(g,dict) or set(g)!={'id','value_mm','members'}:raise ValueError('Invalid shared dimension group')
        name=g['id'];members=g['members'];value=finite(g['value_mm'])
        if not isinstance(name,str) or not name or len(name)>48 or name in names or not isinstance(members,list) or not 2<=len(members)<=64:
            raise ValueError('Invalid shared dimension group ID or members')
        names.add(name);distinct=set()
        for m in members:
            if not isinstance(m,dict) or set(m)!={'component','parameter','factor'}:raise ValueError('Invalid shared dimension member')
            f=component(m['component']);key=m['parameter'];factor=finite(m['factor'],.5,2)
            if factor not in (.5,1.,2.) or not isinstance(key,str):raise ValueError('Invalid shared dimension factor or parameter')
            identity=(f['id'],key)
            if identity in used:raise ValueError('Duplicate shared dimension target')
            used.add(identity);distinct.add(f['id'])
            doc=f['document']; row=doc.get('parameters',{}).get(key)
            if not isinstance(row,dict) or row.get('expression','').strip():raise ValueError('Shared dimension must target an independent named parameter')
            # Validate with the existing resolver before assigning a literal; reject stale targets.
            _,receipt=resolve(doc)
            target=finite(value*factor)
            if key not in receipt:raise ValueError('Unknown shared parameter')
            if check_initial and not math.isclose(receipt[key]['mm'],target,rel_tol=1e-9,abs_tol=1e-7):
                raise ValueError('Shared dimension disagrees with reviewed geometry')
            row['expression']='='+format(target,'.17g')+' mm'
        if len(distinct)<2:raise ValueError('Shared dimension must span separate components')
        receipts.append({'id':name,'kind':'shared_dimension','value_mm':value,'members':len(members)})
    if 'simultaneous' in rel:
        if rel.get('placements'):
            raise ValueError('Choose directed or simultaneous placements, not both')
        from .mechanical_multi_mates import solve as solve_simultaneous
        receipts.extend(solve_simultaneous(by_id,rel['simultaneous'],resolve))
    if 'placements' in rel:
        from .mechanical_mates import solve
        receipts.extend(solve(by_id,rel['placements'],resolve))
    for row in axes:
        if not isinstance(row,dict) or set(row)!={'kind','a','b','axis_a','axis_b'}:
            raise ValueError('Invalid axis relationship')
        a,b=component(row['a']),component(row['b']);kind=row['kind']
        if a is b or kind not in ('coaxial','parallel','perpendicular'):raise ValueError('Invalid axis pair')
        pa,da=axis_frame(a,row['axis_a']);pb,db=axis_frame(b,row['axis_b'])
        dot=float(abs(np.dot(da,db))); cross=float(np.linalg.norm(np.cross(da,db)))
        distance=float(np.linalg.norm(np.cross(pb-pa,da))) if kind=='coaxial' else None
        if (kind=='perpendicular' and dot>1e-9) or (kind!='perpendicular' and cross>1e-9) or (kind=='coaxial' and distance>1e-7):
            raise ValueError('Unsatisfied '+kind+' relationship: '+a['id']+' / '+b['id'])
        receipts.append({**row,'axis_angle_deg':math.degrees(math.atan2(cross,dot)), 'axis_offset_mm':distance})
    return result,receipts
