"""Native reviewed through-hole stack planning and simplified bolt placement.

All geometry is mm. Fixed assembly occurrences only; no guessed threads,
hardware strength, catalog head sizes, or automatic persistent mate claims.
"""
import math
from copy import deepcopy
import cadquery as cq
from .modeling import val, pos
from .motion import Assembly
from .mechanisms import point_world
from .drawing_hole_references import references, _measure
from .parameters import resolve
from .hole_standards import INCH_CLEARANCE, INCH_SCREW_MAJOR, METRIC_CLEARANCE


def _static(a, ident):
    while ident is not None:
        item=a.parts[ident]
        if item[2]!='fixed':
            return False
        ident=item[1]
    return True


def _pattern_members(doc, pattern_id):
    """Resolve direct XY plain-hole patterns; use actual feature semantics.

    Returned candidates still require a surviving cylindrical B-rep face.
    IDs are deterministic occurrence references, never topology indices.
    """
    active={f['id']:f for f in doc['features'] if not f.get('suppressed')}
    p=active.get(pattern_id,{})
    seed=active.get(p.get('source'),{})
    if (p.get('type') not in ('linear_pattern','circular_pattern') or
            seed.get('type')!='hole' or seed.get('hole_kind','plain')!='plain' or seed.get('plane','XY')!='XY'):
        raise ValueError('Select a direct XY plain-hole linear or circular pattern')
    n=val(p['count'])
    if not n.is_integer() or not 2<=n<=100:
        raise ValueError('Invalid hole pattern count')
    if p['type']=='linear_pattern':
        axis=p.get('axis','X')
        spacing=val(p['spacing'])
        if axis not in ('X','Y') or spacing==0:
            raise ValueError('Bolt pattern must lie in the hole plane')
    else:
        angle=val(p['angle'])
        if p.get('axis','X')!='Z' or not 0<abs(angle)<=360:
            raise ValueError('Bolt circle must rotate around the hole normal')
        step=angle/(int(n) if abs(angle)==360 else int(n)-1)
    members=[seed]
    x,y=val(seed['x']),val(seed['y'])
    for i in range(1,int(n)):
        ident=f'{pattern_id}@{i}'
        if ident in active:
            raise ValueError('Pattern occurrence ID collides with existing feature')
        if p['type']=='linear_pattern':
            xx,yy=x+(i*spacing if axis=='X' else 0),y+(i*spacing if axis=='Y' else 0)
        else:
            t=math.radians(step*i)
            xx,yy=x*math.cos(t)-y*math.sin(t),x*math.sin(t)+y*math.cos(t)
        members.append({**seed,'id':ident,'x':val(xx),'y':val(yy)})
    return members


def _through_holes(a, model):
    frames,_=a.frames()
    holes=[]
    for f in model['features']:
        cid=f['id']
        if cid not in a.parts or not _static(a,cid):
            continue
        doc,_=resolve(f['document'])
        solid=a.parts[cid][0]
        plain={h['id'] for h in doc['features'] if h.get('type')=='hole' and not h.get('suppressed') and h.get('hole_kind','plain')=='plain'}
        if not plain:
            continue
        refs=[r for r in references(doc,solid)['references'] if r['role']=='bore' and r['feature_id'] in plain]
        for p in doc['features']:
            if p.get('suppressed') or p.get('type') not in ('linear_pattern','circular_pattern'):
                continue
            try:
                members=_pattern_members(doc,p['id'])
            except ValueError:
                continue
            for member in members[1:]:
                try:
                    refs.append(_measure(member,'bore',solid.Solids()))
                except ValueError:
                    # A requested instance may have been filled, clipped, or
                    # removed by later features. Do not invent a hole there.
                    continue
        for r in refs:
            c=cq.Vector(*r['center_mm'])
            outward=cq.Vector(*r['axis']).normalized()
            span=r['cylindrical_span_in']*25.4
            end=c-outward*span
            eps=min(span/10,0.001)
            # A blind hole still has material immediately beyond its floor.
            if any(s.isInside(p,1e-7) for s in solid.Solids() for p in (c+outward*eps,end-outward*eps)):
                continue
            start_world=point_world(c.toTuple(),frames[cid])
            end_world=point_world(end.toTuple(),frames[cid])
            holes.append(dict(component_id=cid,feature_id=r['feature_id'],
                start_mm=list(map(float,start_world)),end_mm=list(map(float,end_world)),
                diameter_mm=r['diameter_in']*25.4))
    return holes


def _catalog(stack, system, tolerance):
    if system=='inch':
        rows=[(key,INCH_SCREW_MAJOR[key]*25.4,[v*25.4 for v in vals],('close','normal','loose')) for key,vals in INCH_CLEARANCE.items()]
    elif system=='metric':
        rows=[(f'M{key:g}',key,vals,('fine','medium','coarse')) for key,vals in METRIC_CLEARANCE.items()]
    else:
        raise ValueError('Fastener standard must be inch or metric')
    candidates=[]
    for designation,major,clearances,labels in rows:
        fits=[]
        for h in stack:
            choices=[label for diameter,label in zip(clearances,labels) if abs(h['diameter_mm']-diameter)<=tolerance and h['diameter_mm']>major]
            if not choices:
                break
            fits.append(choices)
        else:
            candidates.append(dict(designation=designation,shank_diameter_mm=major,clearance_fits=fits))
    return candidates


def plan_stack(model, component_id, feature_id, system='inch', axis_tolerance_mm=.05,
               gap_tolerance_mm=.05, diameter_tolerance_mm=.1):
    """Find a contiguous, coaxial stack from a selected actual entry hole."""
    from .kernel import rebuild
    axis_tol=val(axis_tolerance_mm);gap=val(gap_tolerance_mm);dia=val(diameter_tolerance_mm)
    if not 0<axis_tol<=1 or not 0<=gap<=1 or not 0<dia<=1:
        raise ValueError('Invalid hole matching tolerances')
    if len(model.get('features',[]))>30:
        raise ValueError('Bolt placement supports up to 30 assembly components')
    model,_=resolve(model)
    a=Assembly(model,rebuild)
    holes=_through_holes(a,model)
    anchors=[h for h in holes if h['component_id']==component_id and h['feature_id']==feature_id]
    if len(anchors)!=1:
        raise ValueError('Select a surviving plain through hole on a fixed component')
    anchor=anchors[0]
    origin=cq.Vector(*anchor['start_mm'])
    direction=(cq.Vector(*anchor['end_mm'])-origin).normalized()
    aligned=[]
    for h in holes:
        u,v=cq.Vector(*h['start_mm'])-origin,cq.Vector(*h['end_mm'])-origin
        if max(u.cross(direction).Length,v.cross(direction).Length)>axis_tol:
            continue
        lo,hi=sorted((u.dot(direction),v.dot(direction)))
        if hi<=0 or lo<-gap:
            continue
        aligned.append({**h,'entry_depth_mm':lo,'exit_depth_mm':hi})
    aligned.sort(key=lambda h:(h['entry_depth_mm'],h['component_id'],h['feature_id']))
    if not aligned or aligned[0]['component_id']!=component_id or aligned[0]['feature_id']!=feature_id:
        raise ValueError('Ambiguous entry hole')
    stack=[];seen=set();depth=0.;remaining=[]
    for i,h in enumerate(aligned):
        if h['entry_depth_mm']>depth+gap:
            remaining=aligned[i:]
            break
        if h['entry_depth_mm']<depth-gap or h['component_id'] in seen:
            raise ValueError('Ambiguous overlapping or repeated hole in bolt stack')
        stack.append(h);seen.add(h['component_id']);depth=h['exit_depth_mm']
    if len(stack)<2:
        raise ValueError('No contiguous coaxial through-hole stack across components')
    candidates=_catalog(stack,system,dia)
    return dict(stack=stack,origin_mm=list(origin.toTuple()),direction=list(direction.toTuple()),
        grip_mm=depth,system=system,candidates=candidates,unique_size=len(candidates)==1,
        separated_coaxial_holes=remaining,placement_basis='verified_native_through_holes',
        automatic_thread_or_nut=False)


def place_bolt(model, component_id, feature_id, bolt_id, head_flats_mm, head_height_mm,
               length_mm, fastener=None, **matching):
    """Build editable shank and hex head from reviewed dimensions; check overlap."""
    from .kernel import rebuild
    plan=plan_stack(model,component_id,feature_id,**matching)
    if not isinstance(bolt_id,str) or not bolt_id.strip() or any(f['id']==bolt_id for f in model['features']):
        raise ValueError('Choose a new bolt component ID')
    candidates=[c for c in plan['candidates'] if fastener is None or c['designation']==fastener]
    if len(candidates)!=1:
        raise ValueError('No unique compatible fastener size; review stack and select a candidate')
    selected=candidates[0];diameter=selected['shank_diameter_mm']
    flats,height,length=map(pos,(head_flats_mm,head_height_mm,length_mm))
    if flats<=diameter or length+1e-7<plan['grip_mm']:
        raise ValueError('Bolt head or length incompatible with stack grip')
    radius=flats/math.sqrt(3)
    points=[[radius*math.cos(i*math.pi/3),radius*math.sin(i*math.pi/3)] for i in range(6)]
    doc={'version':1,'features':[
        {'id':'shaft_profile','type':'sketch','kind':'circle','x':0,'y':0,'r':diameter/2},
        {'id':'shaft','type':'extrude','sketch':'shaft_profile','distance':length},
        {'id':'head_profile','type':'sketch','kind':'polygon','points':points},
        {'id':'head','type':'extrude','sketch':'head_profile','distance':-height}]}
    x,y,z=plan['direction']
    rx=math.degrees(math.asin(max(-1,min(1,-y))))
    ry=math.degrees(math.atan2(x,z)) if abs(y)<1-1e-12 else 0
    ox,oy,oz=plan['origin_mm']
    bolt={'id':bolt_id,'name':selected['designation']+' hex bolt','type':'component','document':doc,
          'tx':ox,'ty':oy,'tz':oz,'rx':rx,'ry':ry,'joint':{'kind':'fixed'}}
    result=deepcopy(model);result['features'].append(bolt)
    a=Assembly(result,rebuild);pose=a.pose();solid=pose[bolt_id]
    if not solid.isValid() or len(solid.Solids())!=1:
        raise ValueError('Placed bolt did not yield a valid single solid')
    # Boundary contact is allowed. Any material overlap beyond numerical noise
    # rejects the placement, including a head hitting another component.
    for ident,other in pose.items():
        if ident!=bolt_id and solid.intersect(other).Volume()>1e-6:
            raise ValueError('Bolt interferes with component '+ident)
    return {**plan,'model':result,'selected':selected,'bolt_id':bolt_id,
        'length_mm':length,'protrusion_mm':length-plan['grip_mm'],
        'bolt_volume_mm3':solid.Volume(),'collision_verified':True,
        'geometry':'simplified_unthreaded_hex_bolt','associative_mate':False}


def place_bolt_pattern(model, component_id, pattern_id, bolt_prefix, head_flats_mm,
                       head_height_mm, length_mm, fastener=None, **matching):
    """Populate one selected native pattern atomically with one hardware size.

    Verify every stack and each bolt against all existing and earlier added
    components. The input document is never modified, even on late failure.
    """
    if not isinstance(bolt_prefix,str) or not bolt_prefix.strip():
        raise ValueError('Enter a bolt ID prefix')
    selected=[f for f in model.get('features',[]) if f.get('id')==component_id and not f.get('suppressed') and f.get('type')=='component']
    if len(selected)!=1:
        raise ValueError('Select an active component')
    doc,_=resolve(selected[0]['document'])
    members=_pattern_members(doc,pattern_id)
    if len(members)>20 or len(model['features'])+len(members)>30:
        raise ValueError('Bolt pattern exceeds placement budget (20 bolts, 30 components)')
    ids=[f'{bolt_prefix}-{i+1}' for i in range(len(members))]
    if set(ids)&{f['id'] for f in model['features']}:
        raise ValueError('Bolt pattern component ID already exists')
    # Preflight all stacks against the original assembly and intersect the
    # catalog candidates; never silently mix hardware sizes across a pattern.
    plans=[]
    for member in members:
        try:
            plans.append(plan_stack(model,component_id,member['id'],**matching))
        except ValueError as exc:
            raise ValueError(f"Pattern hole {member['id']}: {exc}") from exc
    common=set.intersection(*[{c['designation'] for c in plan['candidates']} for plan in plans])
    if fastener is not None:
        common &= {fastener}
    if len(common)!=1:
        raise ValueError('No unique common compatible fastener size for entire pattern')
    size=next(iter(common))
    result=deepcopy(model); receipts=[]
    for member,ident in zip(members,ids):
        try:
            placed=place_bolt(result,component_id,member['id'],ident,head_flats_mm,
                              head_height_mm,length_mm,fastener=size,**matching)
        except ValueError as exc:
            raise ValueError(f"Pattern hole {member['id']}: {exc}") from exc
        result=placed.pop('model')
        receipts.append(placed)
    return {'model':result,'pattern_id':pattern_id,'fastener':size,'bolt_ids':ids,
            'bolt_count':len(ids),'placements':receipts,'collision_verified':True,
            'associative_mate':False,'atomic':True}
