"""Associative entire-profile projection onto parallel sketch planes."""
import copy
from .drafting import constrained_polygon

def project_profile(source,target):
    if source.get('type')!='sketch' or source.get('suppressed'):
        raise ValueError('Projection source must be an earlier active sketch')
    if source.get('plane','XY')!=target.get('plane','XY'):
        raise ValueError('Linked profile projection currently requires parallel sketch planes')
    if any(s.get(key) for s in (source,target) for key in ('datum_ref','reference','face_source','tilt_x','tilt_y','_frame')):
        raise ValueError('Linked profile projection currently requires origin-based sketch planes')
    kind=source.get('kind')
    if kind=='regions':
        rows=copy.deepcopy(source['regions'])
        partition=bool(source.get('region_partition'))
    else:
        if kind=='rectangle':
            x,y,w,h=(float(source[k]) for k in ('x','y','w','h'))
            outer=[[x-w/2,y-h/2],[x+w/2,y-h/2],[x+w/2,y+h/2],[x-w/2,y+h/2]]
        elif kind=='circle':
            outer={'circle':[float(source[k]) for k in ('x','y','r')]}
        elif kind=='polygon' and not source.get('curve_loops'):
            outer=[list(p) for p in constrained_polygon(source['points'],source.get('constraints',[]))]
        else:
            raise ValueError('Linked projection supports rectangles, circles, plain polygons and detected regions')
        rows=[{'id':'linked_profile','outer':outer,'holes':copy.deepcopy(source.get('holes',[])) if kind=='polygon' else []}]
        partition=False
    from .regions import validate_regions
    projected={**target,'kind':'regions','regions':rows,'region_partition':partition}
    validate_regions(projected)
    return projected

def projection_preview(model,target,source_id):
    from .parameters import resolve
    from .kernel import materialize_constrained_regions
    resolved,_=resolve(model)
    previous={}
    for f in resolved.get('features',[]):
        if f['id']==target.get('id'):break
        if f.get('suppressed') or f.get('type')!='sketch':continue
        if f.get('region_projection_source'):
            parent=previous.get(f['region_projection_source'])
            if parent is None:raise ValueError('Missing earlier projected sketch source')
            f=project_profile(parent,f)
        elif f.get('kind')=='regions':
            f=materialize_constrained_regions(f)
        previous[f['id']]=f
    source=previous.get(source_id)
    if source is None:raise ValueError('Select an earlier active sketch')
    return project_profile(source,target)
