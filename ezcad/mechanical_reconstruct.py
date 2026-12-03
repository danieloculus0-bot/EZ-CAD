"""Compile reviewed product-image dimensions into editable native assemblies.

No image-to-dimension inference is performed by this compiler.
"""
import hashlib
import math
import re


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
        circles=[]
        for i,hole in enumerate(holes):
            if not isinstance(hole,dict) or set(hole)!= {'x','y','diameter'}:raise ValueError('Supply through-hole center and diameter references')
            x,y,dia=dim(hole['x'],False),dim(hole['y'],False),dim(hole['diameter']);rad=dia/2
            if abs(x)+rad>=dims['width']/2 or abs(y)+rad>=dims['length']/2 or any(math.hypot(x-a,y-b)<=rad+c for a,b,c in circles):raise ValueError('Hole intersects another hole or plate edge')
            circles.append((x,y,rad));area-=math.pi*rad**2
            features.append({'id':f'hole-{i+1}','type':'hole','name':f'Through hole {i+1}','plane':'XY','offset':h,'x':x,'y':y,'diameter':dia,'depth':h,'hole_kind':'plain'})
        doc={'version':1,'units':'in','features':features}
        solid=rebuild(doc);expected=area*h
        if not solid.isValid() or len(solid.Solids())!=1 or abs(solid.Volume()-expected)>max(1e-7,expected*1e-7):raise ValueError('Part failed native solid volume verification')
        defs[pid]=doc;report.append({'part_id':pid,'name':name,'volume_mm3':solid.Volume(),'dimensions_mm':dims,'dimension_references':d.copy(),'quantity':0})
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
    assembly=Assembly(model,rebuild);pose=assembly.pose();shape=assembly.compound()
    if not shape.isValid() or len(shape.Solids())!=len(instances):raise ValueError('Assembly did not preserve distinct native solids')
    bb=shape.BoundingBox()
    return {'kind':'mechanical_assembly_plan','model':model,'part_definitions':defs,'bom':report,'measurements':{k:evidence[k] for k in sorted(used)},'placement_evidence':[{'id':i['id'],'part':i['part'],'translation':i['translation'],'rotation_deg':i['rotation_deg'],'basis':i['placement_basis'],'note':i['placement_note']} for i in instances],'source_sha256':source_digest,'native_solids':len(shape.Solids()),'bounds_mm':[bb.xlen,bb.ylen,bb.zlen],'interferences':collisions(pose),'review_required':True,'automatic_image_interpretation':False,'limitations':'Reviewed dimensions and fixed placements only. Observed means caller-reviewed, not OCR-verified. Hidden features, tolerances and motion constraints are not inferred.'}
