"""Hole center locations from real projected datum edges or other hole centers.

All distances are projected model-space distances, not scaled paper distances.
Ordinate zero is explicit; a maximum-edge datum increases inward.
"""
import math
from xml.etree import ElementTree as ET
from .drawing_dimensions import format_size
from .drawing_hole_references import references
from .drawing_hole_dimensions import VIEWS

NS = '{http://www.w3.org/2000/svg}'
AXES = {'TOP':('X','Y'),'FRONT':('X','Z'),'RIGHT':('Y','Z')}


def _center(ref, projected):
    axis=tuple(round(v,8) for v in ref['axis'])
    if axis not in VIEWS:
        raise ValueError('Hole center requires a supported normal view')
    view,indices=VIEWS[axis]
    p=tuple(ref['center_mm'][i] for i in indices)
    r=ref['diameter_in']*25.4/2
    tol=max(1e-5,r*1e-5)
    if not any(len(path)>=5 and all(abs(math.dist(q,p)-r)<=tol for q in path)
               for path in projected[view][0]):
        raise ValueError('Hole rim is not visible in its drawing view')
    return view,p,r


def _datum(projected,view,i,p,side):
    paths,_,lo,hi=projected[view]
    j=1-i
    boundary=(lo if side=='min' else hi)[i]
    tol=1e-5
    # Require a continuous straight edge at the chosen envelope limit, not
    # a bounding-box corner floating in empty space or a curved silhouette.
    for path in paths:
        if len(path)!=2 or any(abs(q[i]-boundary)>tol for q in path):
            continue
        if min(q[j] for q in path)-tol <= p[j] <= max(q[j] for q in path)+tol:
            q=list(p);q[i]=boundary
            return tuple(q)
    raise ValueError('No straight datum edge spanning the hole center at this envelope limit')


def render_locations(root, model, pose, specs, projected, transforms, slots, occupied):
    if not isinstance(specs,list) or len(specs)>80:
        raise ValueError('Expected up to 80 hole location dimensions')
    if not specs:
        return []
    if set(pose)!={'part'}:
        raise ValueError('Hole locations currently require a native part')
    refs={(r['feature_id'],r['role']):r for r in references(model,pose['part'])['references']}
    rows=[]
    used=set()
    centers=set()
    for s in specs:
        if not isinstance(s,dict) or set(s)-{'id','feature_id','role','kind','axis','datum','target_id','target_role','line_in','plus','minus','precision'}:
            raise ValueError('Invalid hole location specification')
        ident=s.get('id');kind=s.get('kind');axis=s.get('axis')
        if not isinstance(ident,str) or not ident or ident in occupied or kind not in ('baseline','ordinate','spacing'):
            raise ValueError('Invalid or duplicate hole location')
        def get(fid,role):
            if not isinstance(fid,str) or not isinstance(role,str) or (fid,role) not in refs:
                raise ValueError('Stale or ambiguous hole center reference')
            return _center(refs[(fid,role)],projected)
        fid=s.get('feature_id');role=s.get('role','bore')
        view,p,r=get(fid,role)
        if axis not in AXES[view]:
            raise ValueError('Location axis must lie in the hole drawing view')
        i=AXES[view].index(axis);j=1-i
        if kind=='spacing':
            if 'datum' in s:
                raise ValueError('Spacing cannot specify an edge datum')
            target=s.get('target_id');target_role=s.get('target_role','bore')
            target_view,q,qr=get(target,target_role)
            if target_view!=view or target==fid:
                raise ValueError('Spacing requires two distinct holes in the same view')
            signature=('spacing',axis,tuple(sorted((fid,target))))
            reference=f'{view} {axis} CENTER {fid} TO {target}'
            extra={'target_id':target,'target_role':target_role}
        else:
            if 'target_id' in s or 'target_role' in s or s.get('datum') not in ('min','max'):
                raise ValueError('Select a minimum or maximum datum edge')
            side=s['datum'];q=_datum(projected,view,i,p,side)
            signature=(kind,axis,fid,side)
            reference=f'{view} {axis} {side.upper()} EDGE TO {fid}'
            extra={'datum':side}
        if signature in used:
            raise ValueError('Duplicate hole location dimension')
        used.add(signature);occupied.add(ident)
        nominal=abs(p[i]-q[i])/25.4
        d=format_size(nominal,s)
        if kind=='ordinate':
            # Explicit inward direction and origin avoid signed-coordinate ambiguity.
            d['label']=axis+' '+d['label']
        level=s.get('line_in')
        if type(level) not in (int,float) or not math.isfinite(level):
            raise ValueError('Enter a finite paper-space dimension line coordinate')
        x,y,w,h=slots[view]
        lower,upper=(y+.12,y+h-.10) if j==1 else (x+.10,x+w-.12)
        if not lower<=level<=upper:
            raise ValueError('Dimension line must fit in its parent view')
        a,b=map(transforms[view],(q,p))
        if min(abs(level-a[j]),abs(level-b[j]))<.06:
            raise ValueError('Move dimension line away from its witness points')
        u,v=list(a),list(b);u[j]=v[j]=level
        tx,ty=(u[0]+v[0])/2,(u[1]+v[1])/2
        if kind=='ordinate':
            tx,ty=v
        # Ensure room for the actual text including its tolerances.
        if not (x+.04<=tx<=x+w-.04 and y+.04<=ty<=y+h-.04):
            raise ValueError('Location label outside parent view')
        g=ET.SubElement(root,NS+'g',{'data-dimension':ident,'data-hole-location':ident,'data-view':view})
        def line(a,b,**attrs):
            ET.SubElement(g,NS+'line',{'x1':str(a[0]),'y1':str(a[1]),'x2':str(b[0]),'y2':str(b[1]),
                'stroke':'black','stroke-width':'.008',**attrs})
        def mark(center):
            key=(view,*center)
            if key in centers:
                return
            centers.add(key)
            cx,cy=center
            line((cx-.045,cy),(cx+.045,cy),**{'data-center-mark':'true'})
            line((cx,cy-.045),(cx,cy+.045),**{'data-center-mark':'true'})
        def arrow(p,sign):
            q=list(p);q[i]+=.065*sign
            left,right=q[:],q[:];left[j]-=.022;right[j]+=.022
            ET.SubElement(g,NS+'polygon',{'points':' '.join(f'{x},{y}' for x,y in (p,left,right)),'fill':'black'})
        def label(value,point,attr):
            lx,ly=point
            attrs={'x':str(lx),'y':str(ly),'font-size':'.105','font-family':'monospace','text-anchor':'middle',attr:'true'}
            if i==1: attrs['transform']=f'rotate(-90 {lx} {ly})'
            ET.SubElement(g,NS+'text',attrs).text=value
        mark(b)
        if kind=='spacing': mark(a)
        line(a,u,**{'data-location-extension':'true'})
        line(b,v,**{'data-location-extension':'true'})
        line(u,v,**{'data-location-baseline':'true'})
        sign=1 if v[i]>u[i] else -1
        arrow(u,sign);arrow(v,-sign)
        if kind=='ordinate':
            zero=list(u);zero[j]-=.055
            label('0',zero,'data-ordinate-zero')
        label(d['label'],(tx,ty-.045) if i==0 else (tx-.045,ty),'data-location-label')
        rows.append({**d,**extra,'id':ident,'kind':'HOLE_'+kind.upper(),'view':view,'axis':axis,
                     'component_id':None,'feature_id':fid,'role':role,'reference':reference})
    return rows
