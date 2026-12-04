"""Straight-bend sheet metal: folded B-rep and developed neutral-axis pattern."""
import math
import cadquery as cq
from cadquery import exporters

TYPES={'sheet_face','sheet_flange','sheet_tab','sheet_slot','sheet_hole','sheet_cut'}
def active(model):
    return any(f.get('type') in TYPES and not f.get('suppressed') for f in model.get('features',[]))
def num(x):
    v=float(x)
    if not math.isfinite(v) or abs(v)>1e6:raise ValueError('Invalid sheet dimension')
    return v
def pos(x):
    v=num(x)
    if v<=0:raise ValueError('Sheet dimension must be positive')
    return v
def add(p,q):return (p[0]+q[0],p[1]+q[1])
def mul(p,s):return (p[0]*s,p[1]*s)
def direction(a):return (math.cos(a),math.sin(a))
def normal(a):return (-math.sin(a),math.cos(a))

def layout(model):
    fs=[f for f in model['features'] if not f.get('suppressed')]
    if not fs or fs[0]['type']!='sheet_face' or len(fs)>100 or any(f['type'] not in TYPES for f in fs):raise ValueError('Start a dedicated sheet metal document with Face; use sheet-specific operations')
    if len({f['id'] for f in fs})!=len(fs):raise ValueError('Duplicate sheet feature ID')
    root=fs[0];t,w=pos(root['thickness']),pos(root['width']);k=num(root.get('k_factor',.4))
    if not 0<=k<=1:raise ValueError('K factor must be 0–1')
    panels=[{'id':root['id'],'length':pos(root['length']),'p':(0,0),'theta':0.,'flat':0.,'ops':[]}];bends=[]
    for f in fs[1:]:
        typ=f['type']
        if typ=='sheet_flange':
            if len(bends)>=12:raise ValueError('Maximum 12 straight bends')
            a=math.radians(num(f['angle']));r=pos(f['radius']);kk=num(f.get('k_factor',k))
            if not math.radians(1)<=abs(a)<=math.radians(165) or not 0<=kk<=1:raise ValueError('Bend angle must be ±1–165° and K factor 0–1')
            prev=panels[-1];th=prev['theta'];p=add(prev['p'],mul(direction(th),prev['length']));sign=1 if a>0 else -1;R=r+t/2
            center=add(p,mul(normal(th),sign*R));end=add(center,mul(normal(th+a),-sign*R));start=prev['flat']+prev['length'];ba=abs(a)*(r+kk*t)
            bends.append({'id':f['id'],'p':p,'center':center,'theta':th,'angle':a,'radius':r,'k_factor':kk,'allowance':ba,'flat_start':start,'flat_end':start+ba,'angle_deg':math.degrees(a),'direction':'UP' if a>0 else 'DOWN','outside_setback':(r+t)*math.tan(abs(a)/2),'bend_deduction':2*(r+t)*math.tan(abs(a)/2)-ba,'flat_center':start+ba/2})
            panels.append({'id':f['id'],'length':pos(f['length']),'p':end,'theta':th+a,'flat':start+ba,'ops':[]})
        elif typ=='sheet_face':raise ValueError('Only one base Face')
        else:
            panel=next((p for p in panels if p['id']==f.get('panel')),None)
            if panel is None:raise ValueError('Select an existing planar panel')
            panel['ops'].append(f)
    return t,w,panels,bends

def panel_shape(panel,t,w,flat=False,first=False,last=False):
    L=panel['length'];p=(panel['flat'],0) if flat else panel['p'];a=0 if flat else panel['theta'];d=direction(a);n=normal(a)
    origin=add(p,mul(n,-t/2));plane=cq.Plane(origin=(origin[0],0,origin[1]),xDir=(d[0],0,d[1]),normal=(n[0],0,n[1]))
    def rect(x,y,u,v):return cq.Workplane(plane).center(x,y).rect(u,v).extrude(t).val()
    shape=rect(L/2,0,L,w)
    for f in panel['ops']:
        typ=f['type']
        if typ=='sheet_tab':
            edge=f['edge'];span,depth=pos(f['span']),pos(f['depth']);at=num(f['position'])
            if edge in ('start','end'):
                if (edge=='start' and not first) or (edge=='end' and not last):raise ValueError('Tabs cannot extend into a bend')
                if abs(at)+span/2>w/2+1e-8:raise ValueError('Tab extends beyond panel edge')
                tool=rect(-depth/2 if edge=='start' else L+depth/2,at,depth,span)
            elif edge in ('left','right'):
                if at-span/2<0 or at+span/2>L:raise ValueError('Tab extends into neighboring bend')
                tool=rect(at,(-1 if edge=='left' else 1)*(w+depth)/2,span,depth)
            else:raise ValueError('Invalid tab edge')
            prev=shape.Volume();shape=shape.fuse(tool).clean()
            if not math.isclose(shape.Volume()-prev,tool.Volume(),rel_tol=1e-7,abs_tol=1e-6):raise ValueError('Tabs overlap')
        else:
            x,y=num(f['x']),num(f['y']);u=pos(f['length']);v=u if typ=='sheet_hole' else pos(f['width'])
            if x-u/2<=0 or x+u/2>=L or abs(y)+v/2>=w/2:raise ValueError('Cut must remain within the planar panel, clear of bend and edges')
            wp=cq.Workplane(plane).center(x,y)
            if typ=='sheet_hole':wp=wp.circle(u/2)
            elif typ=='sheet_slot':
                if u<=v:raise ValueError('Slot length must exceed width')
                wp=wp.slot2D(u,v)
            elif typ=='sheet_cut':wp=wp.rect(u,v)
            else:raise ValueError('Unsupported sheet cut')
            tool=wp.extrude(t).val();prev=shape.Volume();shape=shape.cut(tool).clean()
            if not math.isclose(prev-shape.Volume(),tool.Volume(),rel_tol=1e-7,abs_tol=1e-6):raise ValueError('Cut overlaps an earlier cut')
        if not shape.isValid() or len(shape.Solids())!=1:raise ValueError('Invalid panel geometry')
    return shape

def bend_shape(b,t,w,flat=False):
    if flat:return cq.Workplane('XY').center((b['flat_start']+b['flat_end'])/2,0).rect(b['allowance'],w).extrude(t).translate((0,0,-t/2)).val()
    a=b['angle'];th=b['theta'];sign=1 if a>0 else -1;R=b['radius']+t/2
    def pt(q,offset):return add(b['center'],mul(normal(th+q*a),-sign*R+offset))
    return (cq.Workplane('XZ').moveTo(*pt(0,-t/2)).threePointArc(pt(.5,-t/2),pt(1,-t/2)).lineTo(*pt(1,t/2)).threePointArc(pt(.5,t/2),pt(0,t/2)).close().extrude(w).translate((0,w/2,0)).val())

def build(model,flat=False):
    t,w,panels,bends=layout(model)
    parts=[panel_shape(p,t,w,flat,i==0,i==len(panels)-1) for i,p in enumerate(panels)]+[bend_shape(b,t,w,flat) for b in bends]
    total=sum(s.Volume() for s in parts);shape=parts[0].fuse(*parts[1:]).clean() if len(parts)>1 else parts[0]
    if not shape.isValid() or len(shape.Solids())!=1 or not math.isclose(shape.Volume(),total,rel_tol=1e-7,abs_tol=1e-5):raise ValueError('Sheet overlaps itself or cannot form one continuous body')
    return shape

def info(model):
    t,w,p,b=layout(model);flat=build(model,True);bb=flat.BoundingBox()
    return {'thickness':t,'width':w,'developed_length':p[-1]['flat']+p[-1]['length'],'bounds':[bb.xlen,bb.ylen],'area':flat.Volume()/t,'panels':[{'id':v['id'],'length':v['length'],'flat_start':v['flat']} for v in p],'bends':[{k:v for k,v in x.items() if k not in ('p','center','theta')} for x in b]}

def export_flat(model,path,bend_lines=False):
    # Only accept a complete continuous top face. Exporting the largest face
    # alone can silently omit planar material or cutouts if the kernel failed
    # to unify the developed surface.
    import ezdxf
    from pathlib import Path
    import tempfile
    import os
    shape=build(model,True);t,w,p,b=layout(model)
    faces=[f for f in shape.Faces() if f.geomType()=='PLANE' and f.normalAt().z>.99]
    if len(faces)!=1 or not math.isclose(faces[0].Area(),shape.Volume()/t,rel_tol=1e-7,abs_tol=1e-6):
        raise ValueError('Developed sheet top face is incomplete; refusing partial DXF')
    target=Path(path)
    # Stage and validate before replacing the user's existing output.
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        staged=Path(tmp)/'flat.dxf'
        exporters.export(cq.Workplane('XY').newObject(faces[0].Wires()),str(staged),exportType='DXF')
        doc=ezdxf.readfile(staged);m=doc.modelspace()
        doc.units=ezdxf.units.MM
        if not list(m):raise ValueError('Developed DXF contains no geometry')
        if bend_lines:
            doc.layers.new('BEND_UP',dxfattribs={'color':3});doc.layers.new('BEND_DOWN',dxfattribs={'color':1})
            for v in b:
                x=v['flat_center'];m.add_line((x,-w/2),(x,w/2),dxfattribs={'layer':'BEND_'+v['direction']})
        doc.saveas(staged)
        checked=ezdxf.readfile(staged)
        if checked.units!=ezdxf.units.MM:raise ValueError('Developed DXF unit verification failed')
        if bend_lines and sum(e.dxf.layer in ('BEND_UP','BEND_DOWN') for e in checked.modelspace())!=len(b):
            raise ValueError('Developed DXF bend table does not match bend lines')
        os.replace(staged,target)
