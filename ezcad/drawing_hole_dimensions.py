"""Native diameter callouts with explicit paper-space label placement."""
import math
from xml.etree import ElementTree as ET
from .drawing_dimensions import format_size
from .drawing_hole_references import references

NS = '{http://www.w3.org/2000/svg}'
VIEWS = {(0,0,1):('TOP',(0,1)), (0,-1,0):('FRONT',(0,2)), (1,0,0):('RIGHT',(1,2))}


def visible_rim(ref,projected):
    axis=tuple(round(v,8) for v in ref['axis'])
    if axis not in VIEWS:
        raise ValueError('Hole axis does not face a supported drawing view')
    view,indices=VIEWS[axis]
    point=tuple(ref['center_mm'][i] for i in indices)
    radius_mm=ref['diameter_in']*25.4/2
    tol=max(1e-5,radius_mm*1e-5)
    if not any(len(path)>=5 and all(abs(math.dist(p,point)-radius_mm)<=tol for p in path)
               for path in projected[view][0]):
        raise ValueError('Hole rim is not visible in its drawing view')
    return view,point,radius_mm


def render_holes(root, model, pose, specs, projected, transforms, slots, scale, occupied):
    if not isinstance(specs,list) or len(specs)>40:
        raise ValueError('Expected up to 40 hole diameter callouts')
    if not specs:
        return []
    if set(pose)!={'part'}:
        raise ValueError('Hole callouts currently require a native part')
    refs = {(r['feature_id'],r['role']):r for r in references(model,pose['part'])['references']}
    used=set()
    centers=set()
    rows=[]
    for s in specs:
        if not isinstance(s,dict) or set(s)-{'id','feature_id','role','at','precision','plus','minus','measure','members','manufacturing'}:
            raise ValueError('Invalid hole callout specification')
        ident=s.get('id')
        key=(s.get('feature_id'),s.get('role','bore'))
        if not isinstance(ident,str) or not ident or ident in occupied or not all(isinstance(k,str) for k in key) or key in used:
            raise ValueError('Duplicate or invalid hole callout')
        measure=s.get('measure','diameter')
        if measure not in ('diameter','radius'):
            raise ValueError('Unsupported circular measurement')
        if key not in refs:
            raise ValueError('Stale or ambiguous hole callout')
        ref=refs[key]
        view,point,radius_mm=visible_rim(ref,projected)
        manufacturing=s.get('manufacturing')
        if manufacturing is not None and (not isinstance(manufacturing,dict) or key[1]!='bore' or measure!='diameter' or s.get('members') is not None or 'manufacturing' not in ref):
            raise ValueError('Verified manufacturing callout requires a single eligible bore')
        member_ids=s.get('members')
        members=[]
        if member_ids is not None:
            if measure!='diameter' or key[1]!='bore' or not isinstance(member_ids,list) or not 2<=len(member_ids)<=40 or not all(isinstance(v,str) and v for v in member_ids) or len(set(member_ids))!=len(member_ids) or member_ids[0]!=key[0]:
                raise ValueError('Grouped diameter requires 2–40 distinct bore features including the leader hole first')
            group_centers=[]
            for fid in member_ids:
                member_key=(fid,'bore')
                if member_key in used or member_key not in refs:
                    raise ValueError('Duplicate or stale grouped hole reference')
                other=refs[member_key]
                ov,op,orr=visible_rim(other,projected)
                if ov!=view or abs(orr-radius_mm)>1e-5:
                    raise ValueError('Grouped holes must have the same native diameter and view')
                # A complete visible rim is required for every grouped member.
                if not any(len(path)>=5 and math.dist(path[0],path[-1])<=1e-5 and all(abs(math.dist(p,op)-orr)<=max(1e-5,orr*1e-5) for p in path) for path in projected[ov][0]):
                    raise ValueError('Grouped hole requires a complete visible circular rim')
                if any(math.dist(op,p)<=1e-5 for p in group_centers):
                    raise ValueError('Grouped holes must have distinct projected centers')
                group_centers.append(op)
                members.append({'feature_id':fid,'role':'bore','center':list(transforms[ov](op))})
            used.update((fid,'bore') for fid in member_ids)
        else:
            used.add(key)
        occupied.add(ident)
        d=format_size(ref['diameter_in']/(2 if measure=='radius' else 1),s)
        d['label']=(str(len(members))+'X ' if members else '')+('R' if measure=='radius' else 'Ø')+d['label']
        additional=[]
        if manufacturing is not None:
            geo=ref['manufacturing']
            fields=[(k,{'depth_in':'DEPTH','head_diameter_in':'CBORE Ø' if geo['kind']=='counterbore' else 'CSINK Ø','head_depth_in':'CBORE DEPTH','included_angle_deg':'CSINK ANGLE'}[k])
                    for k in ('depth_in','head_diameter_in','head_depth_in','included_angle_deg') if k in geo]
            if set(manufacturing)!={k for k,_ in fields}:
                raise ValueError('Manufacturing tolerances must match the verified hole requirements')
            # THRU is a categorical requirement, not a dimensional limit.
            # Keep REF last so legacy exclusion rules still apply.
            if geo['termination']=='through':
                d['label']=d['label'].removesuffix(' (REF)')+' THRU'+(' (REF)' if d['label'].endswith(' (REF)') else '')
            for k,prefix in fields:
                spec=manufacturing[k]
                if not isinstance(spec,dict) or set(spec)-{'precision','plus','minus'}:
                    raise ValueError('Invalid independent hole requirement tolerance')
                if k=='included_angle_deg':
                    from .drawing_angles import resolve_angle
                    radians=math.radians(geo[k])
                    value=resolve_angle((0,0),(1,0),(math.cos(radians),math.sin(radians)),spec)
                else:
                    value=format_size(geo[k],spec)
                additional.append({**value,'requirement':k,'kind':'ANGULAR' if k=='included_angle_deg' else 'DIAMETER' if k=='head_diameter_in' else 'LINEAR','label':prefix+(' ' if not prefix.endswith('Ø') else '')+value['label']})
            if geo['kind']=='counterbore':
                head_key=(key[0],'head')
                if head_key in used:raise ValueError('Duplicate counterbore diameter requirement')
                used.add(head_key)
        at=s.get('at')
        if not isinstance(at,list) or len(at)!=2 or any(type(v) not in (int,float) or not math.isfinite(v) for v in at):
            raise ValueError('Expected diameter label position in sheet inches')
        tx,ty=at
        x,y,w,h=slots[view]
        text_width=max(.15,max(len(v['label']) for v in [d,*additional])*.065)
        if not (x<=tx and tx+text_width<=x+w and y+.13<=ty and ty+.15*len(additional)<=y+h):
            raise ValueError('Hole label must fit inside its parent view')
        cx,cy=transforms[view](point)
        dx,dy=tx-cx,ty-.045-cy
        distance=math.hypot(dx,dy)
        radius=radius_mm*scale/25.4
        if manufacturing is not None and 'head_diameter_in' in ref['manufacturing']:
            radius=ref['manufacturing']['head_diameter_in']*scale/2
        if distance<radius+.10:
            raise ValueError('Move hole callout outside the rim')
        ux,uy=dx/distance,dy/distance
        tip=(cx+radius*ux,cy+radius*uy)
        g=ET.SubElement(root,NS+'g',{'data-dimension':ident,'data-hole-dimension':ident,'data-view':view})
        def line(a,b,**attrs):
            return ET.SubElement(g,NS+'line',{'x1':str(a[0]),'y1':str(a[1]),'x2':str(b[0]),'y2':str(b[1]),'stroke':'black','stroke-width':'.008',**attrs})
        for member in members or [{'feature_id':key[0],'center':[cx,cy]}]:
            mx,my=member['center'];centerkey=(view,mx,my)
            if centerkey not in centers:
                centers.add(centerkey)
                span=min(radius*.65,.07)
                line((mx-span,my),(mx+span,my),**{'data-center-mark':'true','data-hole-member':member['feature_id']})
                line((mx,my-span),(mx,my+span),**{'data-center-mark':'true','data-hole-member':member['feature_id']})
        line(tip,(tx,ty-.045),**{'data-diameter-leader':'true'})
        a=(tip[0]+ux*.065-uy*.022,tip[1]+uy*.065+ux*.022)
        b=(tip[0]+ux*.065+uy*.022,tip[1]+uy*.065-ux*.022)
        ET.SubElement(g,NS+'polygon',{'points':' '.join(f'{a},{b}' for a,b in (tip,a,b)),'fill':'black'})
        ET.SubElement(g,NS+'text',{'x':str(tx),'y':str(ty),'font-size':'.105','font-family':'monospace',
                                  'data-diameter-label':'true'}).text=d['label']
        for i,value in enumerate(additional,1):
            pos=[tx,ty+.15*i]
            value['at']=pos
            ET.SubElement(g,NS+'text',{'x':str(pos[0]),'y':str(pos[1]),'font-size':'.105','font-family':'monospace',
                                      'data-hole-requirement':value['requirement']}).text=value['label']
        rows.append({**d,'id':ident,'kind':'RADIUS' if measure=='radius' else 'DIAMETER','feature_id':key[0],'role':key[1],
                     'view':view,'component_id':None,'at':list(at),**({'members':members,'quantity':len(members)} if members else {}),**({'manufacturing':ref['manufacturing'],'additional':additional} if manufacturing is not None else {})})
    return rows
