"""Compile reviewed product-image dimensions into editable native assemblies.

No image-to-dimension inference is performed by this compiler.
"""
import hashlib
import math
import re


HOLE_KEYS={'x','y','diameter','kind','depth','head_diameter','head_depth','included_angle_deg','thread','pattern'}
KIND_KEYS={'plain':set(),'counterbore':{'head_diameter','head_depth'},'countersink':{'head_diameter','included_angle_deg'},'tapped':{'thread'}}


def literal(value,low,high,integer=False):
    if type(value) not in ((int,) if integer else (int,float)) or not math.isfinite(value) or not low<=value<=high:
        raise ValueError('Invalid literal hole or pattern value')
    return value


def plate_hole(hole,index,dims,dim):
    """Native hole (plus optional pattern) features cut from the top face of a plate.

    Returns (features, [(x, y, clearance_radius)] for every instance, analytic
    removed volume per instance, report summary). Every length is a reviewed
    measurement reference; counts and angles are reviewed literals.
    """
    if not isinstance(hole,dict) or not {'x','y','diameter'}<=set(hole) or not set(hole)<=HOLE_KEYS:
        raise ValueError('Supply through-hole center and diameter references')
    kind=hole.get('kind','plain')
    if kind not in KIND_KEYS or set(hole)&set().union(*KIND_KEYS.values())!=KIND_KEYS[kind]:
        raise ValueError('Hole kind and its head or thread references do not match')
    h=dims['height'];x,y=dim(hole['x'],False),dim(hole['y'],False);dia=dim(hole['diameter']);r=dia/2
    depth=dim(hole['depth']) if 'depth' in hole else h
    if depth>h+1e-9:raise ValueError('Hole depth exceeds plate thickness')
    depth=min(depth,h);through=abs(depth-h)<=1e-9
    fid=f'hole-{index+1}'
    f={'id':fid,'type':'hole','name':f"{'Through' if through else 'Blind'} {'' if kind=='plain' else kind+' '}hole {index+1}",'plane':'XY','offset':h,'x':x,'y':y,'diameter':dia,'depth':depth,'hole_kind':kind}
    volume=math.pi*r*r*depth;clearance=r;summary={'id':fid,'kind':kind,'through':through,'diameter_mm':dia,'depth_mm':depth}
    if kind=='counterbore':
        R=dim(hole['head_diameter'])/2;hb=dim(hole['head_depth'])
        if R<=r or hb>=depth:raise ValueError('Counterbore must be wider and shallower than hole')
        f.update(head_diameter=2*R,head_depth=hb);volume+=math.pi*(R*R-r*r)*hb;clearance=R
        summary.update(head_diameter_mm=2*R,head_depth_mm=hb)
    elif kind=='countersink':
        R=dim(hole['head_diameter'])/2;angle=literal(hole['included_angle_deg'],1,179)
        hc=(R-r)/math.tan(math.radians(angle/2))
        if R<=r or hc>=depth:raise ValueError('Invalid countersink diameter, angle or depth')
        f.update(head_diameter=2*R,included_angle=angle);volume+=math.pi*hc/3*(R*R+R*r+r*r)-math.pi*r*r*hc;clearance=R
        summary.update(head_diameter_mm=2*R,included_angle_deg=angle,countersink_depth_mm=hc)
    elif kind=='tapped':
        t=hole['thread']
        if not isinstance(t,dict) or not {'major_diameter','pitch'}<=set(t)<= {'major_diameter','pitch','designation'}:raise ValueError('Supply thread major diameter and pitch references')
        designation=t.get('designation')
        if designation is not None and (not isinstance(designation,str) or not 1<=len(designation)<=40):raise ValueError('Invalid thread designation')
        major=dim(t['major_diameter']);pitch=dim(t['pitch'])
        if major<=dia or pitch>=dia:raise ValueError('Tap drill must be smaller than the thread major diameter and wider than the pitch')
        f.update(major_diameter=major,pitch=pitch);clearance=major/2
        summary.update(thread=designation,major_diameter_mm=major,pitch_mm=pitch,thread_geometry='nominal_drill_only')
    features=[f];centers=[(x,y)]
    pattern=hole.get('pattern')
    if pattern is not None:
        if not isinstance(pattern,dict):raise ValueError('Invalid hole pattern')
        count=literal(pattern.get('count'),2,100,True);ptype=pattern.get('type')
        if ptype=='linear' and set(pattern)=={'type','count','axis','spacing'}:
            ax={'X':(1,0),'Y':(0,1)}.get(pattern['axis'])
            if ax is None:raise ValueError('Linear hole pattern axis must be X or Y')
            spacing=dim(pattern['spacing'],False)
            if spacing==0:raise ValueError('Pattern spacing cannot be zero')
            centers+=[(x+ax[0]*spacing*k,y+ax[1]*spacing*k) for k in range(1,count)]
            features.append({'id':fid+'-pattern','type':'linear_pattern','name':f'Hole {index+1} linear pattern','source':fid,'axis':pattern['axis'],'count':count,'spacing':spacing})
            summary['pattern']={'type':'linear','axis':pattern['axis'],'count':count,'spacing_mm':spacing}
        elif ptype=='circular' and {'type','count'}<=set(pattern)<= {'type','count','angle_deg'}:
            angle=literal(pattern.get('angle_deg',360),-360,360)
            if angle==0:raise ValueError('Pattern angle cannot be zero')
            if math.hypot(x,y)<=1e-9:raise ValueError('Circular hole pattern seed must be off the plate center')
            step=math.radians(angle/(count if abs(angle)==360 else count-1))
            centers+=[(x*math.cos(step*k)-y*math.sin(step*k),x*math.sin(step*k)+y*math.cos(step*k)) for k in range(1,count)]
            features.append({'id':fid+'-pattern','type':'circular_pattern','name':f'Hole {index+1} bolt circle','source':fid,'axis':'Z','count':count,'angle':angle})
            summary['pattern']={'type':'circular','axis':'Z','center_mm':[0.,0.],'count':count,'angle_deg':angle,'radius_mm':math.hypot(x,y)}
        else:raise ValueError('Unsupported hole pattern; use linear X/Y or circular about the plate center')
    summary.update(instances_mm=[list(c) for c in centers],removed_volume_mm3=volume*len(centers))
    return features,[(a,b,clearance) for a,b in centers],volume,summary


def compile_assembly(req, source_digest):
    from .kernel import rebuild
    from .motion import Assembly, collisions
    if req.get('reviewed') is not True:
        raise ValueError('Confirm reviewed dimensions and component plan')
    measures=req.get('measurements');parts=req.get('parts');instances=req.get('instances')
    if not isinstance(measures,dict) or not 1<=len(measures)<=128 or not isinstance(parts,list) or not 1<=len(parts)<=12 or not isinstance(instances,list) or not 1<=len(instances)<=24:
        raise ValueError('Supply bounded reviewed dimensions, part definitions and instances')
    def identifier(k):
        if not isinstance(k,str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]{0,47}',k):raise ValueError('Invalid identifier')
        return k
    values={};evidence={}
    for k,m in measures.items():
        identifier(k)
        if not isinstance(m,dict) or type(m.get('value')) not in (int,float) or m.get('unit') not in ('mm','in') or m.get('basis') not in ('observed','inferred','assumed') or not isinstance(m.get('note'),str) or not 1<=len(m['note'])<=240:
            raise ValueError('Every measurement needs a value, unit, evidence basis and note')
        value=m['value']*(25.4 if m['unit']=='in' else 1.)
        if not math.isfinite(value) or abs(value)>1e6:raise ValueError('Invalid measurement')
        values[k]=value;evidence[k]={**m,'value_mm':value}
    used=set()
    def dim(k,positive=True):
        if not isinstance(k,str) or k not in values:raise ValueError('Missing reviewed measurement reference')
        used.add(k);x=values[k]
        if positive and x<=0:raise ValueError('Positive dimension required')
        return x
    defs={};report=[]
    for p in parts:
        if not isinstance(p,dict):raise ValueError('Invalid part definition')
        pid=identifier(p.get('id'));name=p.get('name',pid)
        if pid in defs or not isinstance(name,str) or not 1<=len(name)<=100:raise ValueError('Duplicate or invalid part')
        kind=p.get('kind');d=p.get('dimensions')
        allowed={'plate':{'width','length','height'},'cylinder':{'diameter','height'},'tube':{'diameter','bore','height'}}
        if kind not in allowed or not isinstance(d,dict) or set(d)!=allowed[kind]:raise ValueError('Unsupported or incomplete native part primitive')
        dims={k:dim(v) for k,v in d.items()};h=dims['height']
        sketch={'id':'profile','type':'sketch','name':'Base profile','plane':'XY','x':0,'y':0}
        if kind=='plate':sketch.update(kind='rectangle',w=dims['width'],h=dims['length']);area=dims['width']*dims['length']
        else:sketch.update(kind='circle',r=dims['diameter']/2);area=math.pi*sketch['r']**2
        features=[sketch,{'id':'body','type':'extrude','name':'Base solid','sketch':'profile','distance':h,'operation':'join'}]
        holes=p.get('holes',[])
        if not isinstance(holes,list) or len(holes)>16 or (kind!='plate' and holes):raise ValueError('This compiler supports additional holes on plates only')
        if kind=='tube':
            bore=dims['bore']
            if bore>=dims['diameter']:raise ValueError('Bore must fit inside outside diameter')
            features.append({'id':'bore','type':'hole','name':'Through bore','plane':'XY','offset':h,'x':0,'y':0,'diameter':bore,'depth':h,'hole_kind':'plain'})
            area-=math.pi*(bore/2)**2
        circles=[];hole_report=[];removed=0.
        for i,hole in enumerate(holes):
            hole_features,centers,tool_volume,summary=plate_hole(hole,i,dims,dim)
            if len(circles)+len(centers)>128:raise ValueError('Maximum 128 hole instances per plate')
            for x,y,rad in centers:
                if abs(x)+rad>=dims['width']/2 or abs(y)+rad>=dims['length']/2 or any(math.hypot(x-a,y-b)<=rad+c for a,b,c in circles):raise ValueError('Hole intersects another hole or plate edge')
                circles.append((x,y,rad))
            features.extend(hole_features);removed+=tool_volume*len(centers);hole_report.append(summary)
        from .mechanical_parameters import part_parameters
        doc={'version':1,'units':'in','features':features,
             'parameters':part_parameters(p,features)}
        solid=rebuild(doc);expected=area*h-removed
        if not solid.isValid() or len(solid.Solids())!=1 or abs(solid.Volume()-expected)>max(1e-7,expected*1e-7):raise ValueError('Part failed native solid volume verification')
        defs[pid]=doc;report.append({'part_id':pid,'name':name,'volume_mm3':solid.Volume(),'expected_volume_mm3':expected,'dimensions_mm':dims,'dimension_references':d.copy(),'holes':hole_report,'quantity':0})
    assembled=[];ids=set()
    for inst in instances:
        if not isinstance(inst,dict):raise ValueError('Invalid instance')
        iid=identifier(inst.get('id'));pid=inst.get('part');place=inst.get('translation')
        if iid in ids or not isinstance(pid,str) or pid not in defs or not isinstance(place,list) or len(place)!=3:raise ValueError('Invalid component instance or placement')
        ids.add(iid)
        xyz=[dim(k,False) for k in place]
        rotation=inst.get('rotation_deg')
        if not isinstance(rotation,list) or len(rotation)!=3 or any(type(x) not in (int,float) or not math.isfinite(x) or abs(x)>360 for x in rotation):raise ValueError('Supply explicit reviewed XYZ rotations')
        basis=inst.get('placement_basis')
        if basis not in ('observed','inferred','assumed') or not isinstance(inst.get('placement_note'),str) or not 1<=len(inst['placement_note'])<=240:raise ValueError('Supply placement evidence')
        import copy
        part=next(p for p in report if p['part_id']==pid);part['quantity']+=1
        assembled.append({'id':iid,'type':'component','name':part['name'],'document':copy.deepcopy(defs[pid]),'tx':xyz[0],'ty':xyz[1],'tz':xyz[2],'rx':rotation[0],'ry':rotation[1],'rz':rotation[2],'joint':{'kind':'fixed'}})
    if any(p['quantity']==0 for p in report):raise ValueError('Every defined part must have an instance')
    model={'version':1,'units':'in','features':assembled}
    relationship_receipts=[]
    if req.get('mechanical_relationships') is not None:
        from .mechanical_relationships import apply
        model['mechanical_relationships']=copy.deepcopy(req['mechanical_relationships'])
        _,relationship_receipts=apply(model,check_initial=True)
    assembly=Assembly(model,rebuild);pose=assembly.pose();shape=assembly.compound()
    if not shape.isValid() or len(shape.Solids())!=len(instances):raise ValueError('Assembly did not preserve distinct native solids')
    bb=shape.BoundingBox()
    return {'kind':'mechanical_assembly_plan','model':model,'part_definitions':defs,'bom':report,'measurements':{k:evidence[k] for k in sorted(used)},'placement_evidence':[{'id':i['id'],'part':i['part'],'translation':i['translation'],'rotation_deg':i['rotation_deg'],'basis':i['placement_basis'],'note':i['placement_note']} for i in instances],'source_sha256':source_digest,'native_solids':len(shape.Solids()),'bounds_mm':[bb.xlen,bb.ylen,bb.zlen],'interferences':collisions(pose),'relationship_receipts':relationship_receipts,'review_required':True,'automatic_image_interpretation':False,'limitations':'Reviewed dimensions and fixed placements only. Plate holes support plain, counterbore, countersink and nominal-drill tapped kinds (no helical thread geometry), blind or through from the top face, with linear X/Y or plate-centred circular patterns. Observed means caller-reviewed, not OCR-verified. Hidden features, tolerances and motion constraints are not inferred.'}
