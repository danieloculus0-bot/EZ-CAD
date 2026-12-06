"""Small procedural beta hardware catalog and complete reviewed fastener stacks.

Nominal demonstration geometry, not certified product dimensions or modeled threads.
Optional installed data packs are read locally; no automatic downloads.
"""
import math
import hashlib
import json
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
    return _plan_hardware(model,component_id,feature_id,fastener,head_washer,nut_washer,protrusion_pitches,None,**matching)

def _plan_hardware(model, component_id, feature_id, fastener=None, head_washer=True,
                   nut_washer=True, protrusion_pitches=2, catalog_snapshot=None, **matching):
    if type(head_washer) is not bool or type(nut_washer) is not bool:
        raise ValueError('Washer selections must be boolean')
    extra=val(protrusion_pitches)
    if not 0<=extra<=10: raise ValueError('Choose 0–10 nominal thread pitches of protrusion')
    plan=plan_stack(model,component_id,feature_id,**matching)
    catalog=available_catalog()['entries'] if catalog_snapshot is None else [catalog_snapshot]
    supported=[e for e in catalog if e['system']==plan['system'] and
               e['designation'] in {c['designation'] for c in plan['candidates']} and
               (fastener is None or e['designation']==fastener)]
    # Do not let the limited starter catalog silently disambiguate a hole.
    if fastener is None and not plan['unique_size']:
        raise ValueError('Select a reviewed fastener from the hole size candidates')
    if len(supported)!=1:
        raise ValueError('Compatible size not available in installed hardware catalogs')
    e=deepcopy(supported[0])
    # Embedded catalog dimensions are document data, not executable code.
    # Require consistent nominal size and positive finite geometry on reopen.
    candidate=next(c for c in plan['candidates'] if c['designation']==e['designation'])
    for k in ('diameter_mm','pitch_mm','head_flats_mm','head_height_mm','nut_flats_mm',
              'nut_height_mm','washer_bore_mm','washer_od_mm','washer_thickness_mm'):
        if val(e[k])<=0: raise ValueError('Invalid embedded hardware dimension')
    if (abs(e['diameter_mm']-candidate['shank_diameter_mm'])>1e-7
            or not e['diameter_mm']<=e['washer_bore_mm']<e['washer_od_mm']
            or min(e['head_flats_mm'],e['nut_flats_mm'])<=e['diameter_mm']):
        raise ValueError('Embedded hardware size is inconsistent with selected fastener')
    if not isinstance(e['lengths_mm'],list) or not 1<=len(e['lengths_mm'])<=100 or any(val(x)<=0 for x in e['lengths_mm']):
        raise ValueError('Invalid embedded hardware length series')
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
    """Place a new associative stack and persist the reviewed source identity."""
    base=refresh_hardware(model) if model.get('hardware_mates') else model
    from .parameters import resolve
    resolved,_=resolve(base)
    receipt=_place_hardware(resolved,component_id,feature_id,hardware_prefix,None,**options)
    # Preserve user-owned expressions and native part documents.
    original=deepcopy(base)
    ids=set(receipt['hardware_ids'].values())
    original['features'].extend(f for f in receipt['model']['features'] if f['id'] in ids)
    original['hardware_mates']=receipt['model']['hardware_mates']
    receipt['model']=original
    return receipt

def _place_hardware(model, component_id, feature_id, hardware_prefix, catalog_snapshot, **options):
    from .kernel import rebuild
    from .motion import Assembly
    plan=_plan_hardware(model,component_id,feature_id,catalog_snapshot=catalog_snapshot,**options)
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
        # Identical generated part documents receive identical part numbers;
        # differing bolt lengths necessarily receive distinct part numbers.
        digest=hashlib.sha256(json.dumps(doc,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
        label=plan['hardware']['thread_label']+' '+('washer' if kind.endswith('washer') else kind)
        if kind=='bolt':label+=' L='+format(plan['length_mm'],'.8g')+' mm'
        result['features'].append({'id':ids[kind],'type':'component','part_number':'EZHW-'+digest,
            'name':label,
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
    opts={**options,'system':plan['system'],'fastener':plan['hardware']['designation']}
    # Catalog snapshots stay with the document. The exact source feature and
    # stack occurrence sequence must still exist on every regeneration.
    record={'version':1,'prefix':hardware_prefix,'component_id':component_id,
            'feature_id':feature_id,'options':deepcopy(opts),
            'catalog':deepcopy(plan['hardware']),'ids':ids,
            'sources':[[h['component_id'],h['feature_id']] for h in plan['stack']]}
    result.setdefault('hardware_mates',[]).append(record)
    return {**plan,'model':result,'hardware_ids':ids,'volumes_mm3':volumes,
            'collision_verified':True,'atomic':True,'associative_mate':True}

def refresh_hardware(model):
    """Rebuild all recorded fixed stacks on a copy, or reject the whole edit.

    This is a document transaction: all old generated occurrences are removed
    before the first stack is replanned. Do not mutate the caller on failure.
    """
    mates=model.get('hardware_mates',[])
    if not mates:return model
    if not isinstance(mates,list) or len(mates)>15:raise ValueError('Invalid hardware mate table')
    features=model.get('features',[])
    by_id={f['id']:f for f in features}
    if len(by_id)!=len(features):raise ValueError('Duplicate component ID')
    generated=set()
    prefixes=set()
    for r in mates:
        if not isinstance(r,dict) or r.get('version')!=1:raise ValueError('Invalid hardware mate record')
        prefix=r.get('prefix')
        ids=r.get('ids')
        if (not isinstance(prefix,str) or not prefix or prefix in prefixes
                or not isinstance(ids,dict) or not {'bolt','nut'}<=set(ids)
                or set(ids)-{'bolt','nut','head_washer','nut_washer'}
                or any(v!=f'{prefix}-{k}' or v not in by_id or by_id[v].get('suppressed')
                       or by_id[v].get('type')!='component' for k,v in ids.items())
                or generated.intersection(ids.values())):
            raise ValueError('Hardware mate is incomplete; remove or detach the entire stack before editing its members')
        generated.update(ids.values());prefixes.add(prefix)
    for f in features:
        if f['id'] not in generated and (f.get('parent') in generated
                or ((f.get('joint') or {}).get('coupling') or {}).get('source') in generated):
            raise ValueError('A generated hardware component cannot drive an independent component')
    if any(row.get('feature') in generated for row in model.get('parameters',{}).values()):
        raise ValueError('Generated hardware dimensions are controlled by their source stack')
    base=deepcopy(model)
    base.pop('hardware_mates',None)
    base['features']=[f for f in base['features'] if f['id'] not in generated]
    from .parameters import resolve
    # Preserve the editable parameter table, but use resolved placements for
    # native planning and collision checks.
    resolved,_=resolve(base)
    for r in mates:
        if r.get('component_id') in generated:raise ValueError('Hardware mate source cannot be generated hardware')
        try:
            placed=_place_hardware(resolved,r['component_id'],r['feature_id'],r['prefix'],
                                   r['catalog'],**r['options'])
            receipt=placed['model']['hardware_mates'][-1]
            if receipt['sources']!=r['sources'] or receipt['ids']!=r['ids']:
                raise ValueError('Mating hole stack changed identity; reselect the original stack')
        except (KeyError,TypeError,ValueError) as exc:
            raise ValueError('Hardware mate '+r['prefix']+': '+str(exc)) from exc
        resolved=placed['model']
    # Keep user-owned features and parameter expressions exactly as supplied.
    base['features'].extend(f for f in resolved['features'] if f['id'] in generated)
    base['hardware_mates']=resolved['hardware_mates']
    return base


def plan_hardware_pattern(model, component_id, pattern_id, fastener=None, **options):
    """Review every actual hole in one native linear or circular hole pattern."""
    from .fasteners import _pattern_members
    from .parameters import resolve
    resolved,_=resolve(model)
    matches=[f for f in resolved['features'] if f['id']==component_id and f['type']=='component' and not f.get('suppressed')]
    if len(matches)!=1:raise ValueError('Select an active entry component')
    doc,_=resolve(matches[0]['document'])
    members=_pattern_members(doc,pattern_id)
    # Existing stack solver has a deliberately bounded assembly budget.
    size=2+int(options.get('head_washer',True))+int(options.get('nut_washer',True))
    if len(model['features'])+len(members)*size>30 or len(model.get('hardware_mates',[]))+len(members)>15:
        raise ValueError('Pattern exceeds current 30-component or 15-stack limit')
    matching={k:v for k,v in options.items() if k not in ('head_washer','nut_washer','protrusion_pitches')}
    plans=[plan_stack(resolved,component_id,m['id'],**matching) for m in members]
    common=set.intersection(*[{c['designation'] for c in p['candidates']} for p in plans])
    if fastener is not None:common &= {fastener}
    if len(common)!=1:raise ValueError('Select one compatible fastener size for all pattern holes')
    chosen=next(iter(common))
    rows=[]
    for m in members:
        try:rows.append(plan_hardware(resolved,component_id,m['id'],fastener=chosen,**options))
        except ValueError as exc:raise ValueError('Pattern hole '+m['id']+': '+str(exc)) from exc
    return {'pattern_id':pattern_id,'feature_ids':[m['id'] for m in members],
            'fastener':chosen,'hardware':rows[0]['hardware'],'stack_count':len(rows),
            'min_length_mm':min(p['length_mm'] for p in rows),'max_length_mm':max(p['length_mm'] for p in rows),
            'placements':rows,'associative_mate':True}

def place_hardware_pattern(model, component_id, pattern_id, hardware_prefix, fastener=None, **options):
    """Place complete reviewed stacks atomically, retaining each native hole identity."""
    if not isinstance(hardware_prefix,str) or not hardware_prefix.strip():raise ValueError('Enter a hardware pattern prefix')
    review=plan_hardware_pattern(model,component_id,pattern_id,fastener,**options)
    result=deepcopy(model);ids=[]
    for i,fid in enumerate(review['feature_ids']):
        try:
            placed=place_hardware(result,component_id,fid,f'{hardware_prefix}-{i+1}',
                                  fastener=review['fastener'],**options)
        except ValueError as exc:raise ValueError('Pattern hole '+fid+': '+str(exc)) from exc
        result=placed['model'];ids.append(placed['hardware_ids'])
    return {**review,'model':result,'hardware_ids':ids[0],'stack_ids':ids,'atomic':True,'collision_verified':True}

def detach_hardware(model, prefix, remove=False):
    """Explicitly detach a stack or delete it as one transaction."""
    if type(remove) is not bool:raise ValueError('Remove selection must be boolean')
    result=deepcopy(model)
    mates=result.get('hardware_mates',[])
    found=[r for r in mates if r.get('prefix')==prefix]
    if len(found)!=1:raise ValueError('Unknown hardware mate')
    if remove:
        ids=set(found[0]['ids'].values())
        if any(f['id'] not in ids and (f.get('parent') in ids or
                ((f.get('joint') or {}).get('coupling') or {}).get('source') in ids)
               for f in result['features']):
            raise ValueError('Hardware stack has dependent components')
        result['features']=[f for f in result['features'] if f['id'] not in ids]
    result['hardware_mates']=[r for r in mates if r.get('prefix')!=prefix]
    if not result['hardware_mates']:result.pop('hardware_mates',None)
    return result
