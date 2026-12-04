"""Reviewed radial support and shaft placement in fixed native through-bores.

A bearing envelope is a single annular representation, not races or rolling
contact. All dimensions are mm. Interference/press fits are not supported.
"""
import hashlib
import json
import math
from copy import deepcopy
from .modeling import val, pos
from .motion import Assembly
from .parameters import resolve
from .fasteners import _through_holes


def _fit(outer, hole, clearance, label):
    if outer > hole+1e-7 or hole-outer > clearance+1e-7:
        raise ValueError(label+' outside nominal clearance range')
    return hole-outer


def plan_radial(model, component_id, feature_id, kind='bushing',
                outer_diameter_mm=None, bore_diameter_mm=None, width_mm=None,
                seat_offset_mm=0, shaft_diameter_mm=None,
                entry_overhang_mm=0, exit_overhang_mm=0,
                max_diametral_clearance_mm=.1):
    from .kernel import rebuild
    if kind not in ('shaft','bushing','bearing_envelope'):
        raise ValueError('Choose shaft, bushing or bearing envelope')
    if len(model.get('features',[]))>28:
        raise ValueError('Radial placement exceeds component budget')
    clearance=val(max_diametral_clearance_mm)
    seat,entry,exit=map(val,(seat_offset_mm,entry_overhang_mm,exit_overhang_mm))
    if not 0<=clearance<=1 or min(seat,entry,exit)<0:
        raise ValueError('Invalid radial clearance, seat or overhang')
    if model.get('hardware_mates'):
        from .hardware import refresh_hardware
        model=refresh_hardware(model)
    resolved,_=resolve(model)
    a=Assembly(resolved,rebuild)
    found=[h for h in _through_holes(a,resolved)
           if h['component_id']==component_id and h['feature_id']==feature_id]
    if len(found)!=1:
        raise ValueError('Select a surviving plain through-bore on a fixed component')
    h=found[0]; start=h['start_mm']; end=h['end_mm']
    span=math.dist(start,end)
    if span<=1e-7:raise ValueError('Bore has no axial span')
    direction=[(b-a)/span for a,b in zip(start,end)]
    hole=pos(h['diameter_mm'])
    result={'component_id':component_id,'feature_id':feature_id,'kind':kind,
            'origin_mm':start,'direction':direction,'housing_diameter_mm':hole,
            'housing_span_mm':span,'items':[],
            'placement_basis':'verified_native_through_bore','associative_mate':False}
    inner=hole
    if kind!='shaft':
        if any(x is None for x in (outer_diameter_mm,bore_diameter_mm,width_mm)):
            raise ValueError('Enter support OD, bore and width')
        outer,inner,width=map(pos,(outer_diameter_mm,bore_diameter_mm,width_mm))
        if inner>=outer:raise ValueError('Support bore must be smaller than OD')
        if seat+width>span+1e-7:raise ValueError('Support seat exceeds housing bore span')
        result['housing_clearance_mm']=_fit(outer,hole,clearance,'Support OD')
        result['items'].append(dict(kind=kind,diameter_mm=outer,bore_mm=inner,
                                    length_mm=width,offset_mm=seat))
    elif seat or any(x is not None for x in (outer_diameter_mm,bore_diameter_mm,width_mm)):
        raise ValueError('Shaft-only placement does not accept support dimensions')
    if kind=='shaft' or shaft_diameter_mm is not None:
        shaft=inner if shaft_diameter_mm is None else pos(shaft_diameter_mm)
        result['shaft_clearance_mm']=_fit(shaft,inner,clearance,'Shaft diameter')
        result['items'].append(dict(kind='shaft',diameter_mm=shaft,bore_mm=0,
                                    length_mm=pos(span+entry+exit),offset_mm=-entry))
    elif entry or exit:
        raise ValueError('Shaft overhang requires a shaft')
    return result


def _document(item):
    length=item['length_mm']
    features=[{'type':'sketch','id':'profile','kind':'circle','x':0,'y':0,'r':item['diameter_mm']/2},
              {'type':'extrude','id':'body','sketch':'profile','distance':length}]
    if item['bore_mm']:
        features.append({'type':'hole','id':'bore','plane':'XY','x':0,'y':0,
                         'offset':length,'diameter':item['bore_mm'],'depth':length})
    return {'version':1,'features':features}


def place_radial(model, component_id, feature_id, prefix, **options):
    from .kernel import rebuild
    if not isinstance(prefix,str) or not prefix.strip():raise ValueError('Enter a component ID prefix')
    plan=plan_radial(model,component_id,feature_id,**options)
    result=deepcopy(model)
    if result.get('hardware_mates'):
        from .hardware import refresh_hardware
        result=refresh_hardware(result)
    ids=[prefix+'-'+item['kind'] for item in plan['items']]
    if set(ids)&{f['id'] for f in result['features']}:
        raise ValueError('Radial component ID already exists')
    x,y,z=plan['direction']
    rx=math.degrees(math.atan2(-y,math.hypot(x,z)))
    ry=math.degrees(math.atan2(x,z))
    for ident,item in zip(ids,plan['items']):
        doc=_document(item)
        digest=hashlib.sha256(json.dumps(doc,sort_keys=True,separators=(',',':')).encode()).hexdigest()
        ox,oy,oz=[val(p+item['offset_mm']*d) for p,d in zip(plan['origin_mm'],plan['direction'])]
        result['features'].append({'id':ident,'type':'component','document':doc,
            'name':item['kind'].replace('_',' ')+' '+format(item['diameter_mm'],'.8g')+' mm',
            'part_number':'EZRAD-'+item['kind']+'-'+digest,
            'tx':ox,'ty':oy,'tz':oz,'rx':rx,'ry':ry,'joint':{'kind':'fixed'}})
    if result.get('hardware_mates'):
        result=refresh_hardware(result)
    resolved,_=resolve(result)
    pose=Assembly(resolved,rebuild).pose();volumes={}
    for ident in ids:
        solid=pose[ident]
        if not solid.isValid() or len(solid.Solids())!=1:
            raise ValueError('Invalid radial support solid')
        volumes[ident]=solid.Volume()
        for other,shape in pose.items():
            if ident==other or (other in ids and other<ident):continue
            if solid.intersect(shape).Volume()>1e-6:
                raise ValueError('Radial placement interference: '+ident+' and '+other)
    return {**plan,'model':result,'component_ids':ids,'volumes_mm3':volumes,
            'collision_verified':True,'atomic':True,'bearing_internals_modeled':False}
