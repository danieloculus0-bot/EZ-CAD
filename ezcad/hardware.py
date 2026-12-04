"""Small procedural beta hardware catalog and complete reviewed fastener stacks.

Nominal demonstration geometry, not certified product dimensions or modeled threads.
Optional installed data packs are read locally; no automatic downloads.
"""
import math
from copy import deepcopy
from .modeling import val
from .fasteners import plan_stack

INCH=25.4
INCH_LENGTHS=tuple(x*INCH for x in (.375,.5,.625,.75,.875,1,1.25,1.5,1.75,2,2.5,3))
METRIC_LENGTHS=(10,12,16,20,25,30,35,40,45,50,60,70,80)
# diameter, pitch, head flats, head height, nut flats, nut height,
# washer bore, washer OD, washer thickness, and nominal stocked lengths.
def _entry(system, designation, thread, dims):
    scale=INCH if system=='inch' else 1
    keys=('diameter_mm','pitch_mm','head_flats_mm','head_height_mm','nut_flats_mm',
          'nut_height_mm','washer_bore_mm','washer_od_mm','washer_thickness_mm')
    return {'system':system,'designation':designation,'thread_label':thread,
            **dict(zip(keys,(x*scale for x in dims))),
            'lengths_mm':list(INCH_LENGTHS if system=='inch' else METRIC_LENGTHS)}

STARTER=(
    _entry('inch','1/4','1/4-20 UNC',(.25,1/20,7/16,5/32,7/16,7/32,9/32,5/8,.065)),
    _entry('inch','3/8','3/8-16 UNC',(.375,1/16,9/16,1/4,9/16,21/64,13/32,13/16,.065)),
    _entry('metric','M6','M6x1',(6,1,10,4,10,5,6.4,12,1.6)),
    _entry('metric','M8','M8x1.25',(8,1.25,13,5.3,13,6.5,8.4,16,1.6)),
)

def starter_catalog():
    return {'catalog_id':'ezcad-starter-v1','entries':deepcopy(list(STARTER)),
            'basis':'nominal_beta_demo_not_certified','procedural':True,
            'geometry':'simplified_unthreaded_hex_hardware'}

def available_catalog():
    from .component_library import entries
    base=starter_catalog()
    base['entries'].extend(entries())
    return base

def select_length(lengths_mm, required_mm):
    """Choose the shortest available under-head length meeting the requirement."""
    required=val(required_mm)
    if required<=0: raise ValueError('Required bolt length must be positive')
    choices=sorted({val(x) for x in lengths_mm if val(x)>0})
    eligible=[x for x in choices if x>=required-1e-9]
    if not eligible: raise ValueError('No available bolt length satisfies this grip')
    return eligible[0]

def plan_hardware(model, component_id, feature_id, fastener=None, head_washer=True,
                  nut_washer=True, protrusion_pitches=2, **matching):
    if type(head_washer) is not bool or type(nut_washer) is not bool:
        raise ValueError('Washer selections must be boolean')
    extra=val(protrusion_pitches)
    if not 0<=extra<=10: raise ValueError('Choose 0–10 nominal thread pitches of protrusion')
    plan=plan_stack(model,component_id,feature_id,**matching)
    supported=[e for e in available_catalog()['entries'] if e['system']==plan['system'] and
               e['designation'] in {c['designation'] for c in plan['candidates']} and
               (fastener is None or e['designation']==fastener)]
    # Do not let the limited starter catalog silently disambiguate a hole.
    if fastener is None and not plan['unique_size']:
        raise ValueError('Select a reviewed fastener from the hole size candidates')
    if len(supported)!=1:
        raise ValueError('Compatible size not available in installed hardware catalogs')
    e=deepcopy(supported[0])
    t=e['washer_thickness_mm']
    entry=t if head_washer else 0
    exit=t if nut_washer else 0
    grip=plan['grip_mm']
    # Check that the actual bearing faces have material outside the selected
    # hole. This diameter check is necessary but not full bearing-area proof.
    for h,washer,flats in ((plan['stack'][0],head_washer,e['head_flats_mm']),
                           (plan['stack'][-1],nut_washer,e['nut_flats_mm'])):
        bearing=e['washer_od_mm'] if washer else flats
        if bearing<=h['diameter_mm']:
            raise ValueError('Hardware bearing diameter does not span the clearance hole')
    required=entry+grip+exit+e['nut_height_mm']+extra*e['pitch_mm']
    length=select_length(e['lengths_mm'],required)
    # Axial locations relative to selected entry; positive points into stack.
    bearing_end=grip+exit+e['nut_height_mm']
    return {**plan,'catalog_id':e.get('catalog_id','ezcad-starter-v1'),'hardware':e,
            'head_washer':head_washer,'nut_washer':nut_washer,
            'required_length_mm':required,'length_mm':length,
            'minimum_protrusion_mm':extra*e['pitch_mm'],
            'protrusion_mm':length-entry-bearing_end,
            'positions_mm':{'bolt':-entry,'head_washer':-entry,
                            'nut_washer':grip,'nut':grip+exit},
            'automatic_thread_or_nut':True,'modeled_threads':False,
            'catalog_basis':'nominal_beta_demo_not_certified'}

def _circle(ident,radius):
    return {'id':ident,'type':'sketch','kind':'circle','x':0,'y':0,'r':radius}

def _hex(ident,flats):
    radius=flats/math.sqrt(3)
    return {'id':ident,'type':'sketch','kind':'polygon','points':[
        [radius*math.cos(i*math.pi/3),radius*math.sin(i*math.pi/3)] for i in range(6)]}

def _extrude(ident,sketch,distance):
    return {'id':ident,'type':'extrude','sketch':sketch,'distance':distance}

def _ring(profile,thickness,bore):
    return {'version':1,'features':[profile,_extrude('body',profile['id'],thickness),
        {'id':'bore','type':'hole','plane':'XY','x':0,'y':0,'offset':thickness,
         'diameter':bore,'depth':thickness}]}

def hardware_documents(plan):
    """Native editable part documents; no external model assets."""
    e=plan['hardware']
    bolt={'version':1,'features':[_circle('shaft_profile',e['diameter_mm']/2),
        _extrude('shaft','shaft_profile',plan['length_mm']),
        _hex('head_profile',e['head_flats_mm']),
        _extrude('head','head_profile',-e['head_height_mm'])]}
    washer=_ring(_circle('profile',e['washer_od_mm']/2),
                 e['washer_thickness_mm'],e['washer_bore_mm'])
    # Major-diameter bore permits a nominal smooth shaft without modeling threads.
    nut=_ring(_hex('profile',e['nut_flats_mm']),e['nut_height_mm'],e['diameter_mm'])
    docs={'bolt':bolt}
    if plan['head_washer']: docs['head_washer']=deepcopy(washer)
    if plan['nut_washer']: docs['nut_washer']=deepcopy(washer)
    docs['nut']=nut
    return docs

def place_hardware(model, component_id, feature_id, hardware_prefix, **options):
    from .kernel import rebuild
    from .motion import Assembly
    plan=plan_hardware(model,component_id,feature_id,**options)
    if not isinstance(hardware_prefix,str) or not hardware_prefix.strip():
        raise ValueError('Enter a hardware component ID prefix')
    docs=hardware_documents(plan)
    ids={kind:f'{hardware_prefix}-{kind}' for kind in docs}
    if set(ids.values())&{f['id'] for f in model['features']}:
        raise ValueError('Hardware component ID already exists')
    if len(model['features'])+len(docs)>30:
        raise ValueError('Hardware stack exceeds 30-component budget')
    x,y,z=plan['direction']
    rx=math.degrees(math.asin(max(-1,min(1,-y))))
    ry=math.degrees(math.atan2(x,z)) if abs(y)<1-1e-12 else 0
    result=deepcopy(model)
    for kind,doc in docs.items():
        d=plan['positions_mm'][kind]
        ox,oy,oz=[p+d*u for p,u in zip(plan['origin_mm'],plan['direction'])]
        result['features'].append({'id':ids[kind],'type':'component',
            'name':plan['hardware']['thread_label']+' '+kind.replace('_',' '),
            'document':doc,'tx':ox,'ty':oy,'tz':oz,'rx':rx,'ry':ry,
            'joint':{'kind':'fixed'}})
    pose=Assembly(result,rebuild).pose()
    added=set(ids.values())
    volumes={}
    for ident in ids.values():
        solid=pose[ident]
        if not solid.isValid() or len(solid.Solids())!=1:
            raise ValueError('Invalid hardware solid '+ident)
        volumes[ident]=solid.Volume()
        for other,shape in pose.items():
            if ident==other or (other in added and other<ident): continue
            if solid.intersect(shape).Volume()>1e-6:
                raise ValueError(f'Hardware interference: {ident} and {other}')
    return {**plan,'model':result,'hardware_ids':ids,'volumes_mm3':volumes,
            'collision_verified':True,'atomic':True,'associative_mate':False}
