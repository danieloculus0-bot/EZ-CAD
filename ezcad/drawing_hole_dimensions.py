"""Native diameter callouts with explicit paper-space label placement."""
import math
from xml.etree import ElementTree as ET
from .drawing_dimensions import format_size
from .drawing_hole_references import references

NS = '{http://www.w3.org/2000/svg}'
VIEWS = {(0,0,1):('TOP',(0,1)), (0,-1,0):('FRONT',(0,2)), (1,0,0):('RIGHT',(1,2))}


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
        if not isinstance(s,dict) or set(s)-{'id','feature_id','role','at','precision','plus','minus','measure'}:
            raise ValueError('Invalid hole callout specification')
        ident=s.get('id')
        key=(s.get('feature_id'),s.get('role','bore'))
        if not isinstance(ident,str) or not ident or ident in occupied or not all(isinstance(k,str) for k in key) or key in used:
            raise ValueError('Duplicate or invalid hole callout')
        occupied.add(ident);used.add(key)
        if key not in refs:
            raise ValueError('Stale or ambiguous hole callout')
        ref=refs[key]
        axis=tuple(round(v,8) for v in ref['axis'])
        if axis not in VIEWS:
            raise ValueError('Hole axis does not face a supported drawing view')
        view,indices=VIEWS[axis]
        point=tuple(ref['center_mm'][i] for i in indices)
        radius_mm=ref['diameter_in']*25.4/2
        # Require a projected circular edge at this location. Never attach
        # a visible diameter leader to an obscured or removed feature.
        paths=projected[view][0]
        tol=max(1e-5,radius_mm*1e-5)
        if not any(len(path)>=5 and all(abs(math.dist(p,point)-radius_mm)<=tol for p in path)
                   for path in paths):
            raise ValueError('Hole rim is not visible in its drawing view')
        measure=s.get('measure','diameter')
        if measure not in ('diameter','radius'):
            raise ValueError('Unsupported circular measurement')
        d=format_size(ref['diameter_in']/(2 if measure=='radius' else 1),s)
        d['label']=('R' if measure=='radius' else 'Ø')+d['label']
        at=s.get('at')
        if not isinstance(at,list) or len(at)!=2 or any(type(v) not in (int,float) or not math.isfinite(v) for v in at):
            raise ValueError('Expected diameter label position in sheet inches')
        tx,ty=at
        x,y,w,h=slots[view]
        text_width=max(.15,len(d['label'])*.065)
        if not (x<=tx and tx+text_width<=x+w and y+.13<=ty<=y+h):
            raise ValueError('Hole label must fit inside its parent view')
        cx,cy=transforms[view](point)
        dx,dy=tx-cx,ty-.045-cy
        distance=math.hypot(dx,dy)
        radius=radius_mm*scale/25.4
        if distance<radius+.10:
            raise ValueError('Move hole callout outside the rim')
        ux,uy=dx/distance,dy/distance
        tip=(cx+radius*ux,cy+radius*uy)
        g=ET.SubElement(root,NS+'g',{'data-dimension':ident,'data-hole-dimension':ident,'data-view':view})
        def line(a,b,**attrs):
            return ET.SubElement(g,NS+'line',{'x1':str(a[0]),'y1':str(a[1]),'x2':str(b[0]),'y2':str(b[1]),'stroke':'black','stroke-width':'.008',**attrs})
        centerkey=(view,cx,cy)
        if centerkey not in centers:
            centers.add(centerkey)
            span=min(radius*.65,.07)
            line((cx-span,cy),(cx+span,cy),**{'data-center-mark':'true'})
            line((cx,cy-span),(cx,cy+span),**{'data-center-mark':'true'})
        line(tip,(tx,ty-.045),**{'data-diameter-leader':'true'})
        a=(tip[0]+ux*.065-uy*.022,tip[1]+uy*.065+ux*.022)
        b=(tip[0]+ux*.065+uy*.022,tip[1]+uy*.065-ux*.022)
        ET.SubElement(g,NS+'polygon',{'points':' '.join(f'{a},{b}' for a,b in (tip,a,b)),'fill':'black'})
        ET.SubElement(g,NS+'text',{'x':str(tx),'y':str(ty),'font-size':'.105','font-family':'monospace',
                                  'data-diameter-label':'true'}).text=d['label']
        rows.append({**d,'id':ident,'kind':'RADIUS' if measure=='radius' else 'DIAMETER','feature_id':key[0],'role':key[1],
                     'view':view,'component_id':None,'at':list(at)})
    return rows
