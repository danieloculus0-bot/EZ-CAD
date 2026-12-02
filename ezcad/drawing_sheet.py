"""ANSI B drawing preview with common physical scale and linked BOM leaders.

Projected sampled B-rep edges are wireframe references, not hidden-line removal.
No files are written; callers explicitly export the returned SVG and save ledger.
"""
import math
from xml.etree import ElementTree as ET
from .drawing_bom import build_bom, bom_csv

NS = 'http://www.w3.org/2000/svg'
VIEWS = {'TOP': ((1,0,0),(0,1,0)), 'FRONT': ((1,0,0),(0,0,1)),
         'RIGHT': ((0,1,0),(0,0,1)),
         'ISO': ((2**-.5,2**-.5,0),(-6**-.5,6**-.5,2/6**.5))}
SCALES = (10, 5, 2, 1, .5, .25, .2, .1, .05, .02, .01, .005)


def project(point, basis):
    return tuple(sum(a*b for a,b in zip(point, axis)) for axis in basis)


def render_sheet(model, posed_shapes, prior_items=None, scale=None, title='Assembly', revision=''):
    bom = build_bom(model, posed_shapes, prior_items)
    if len(bom['rows']) > 19 or len(bom['anchors']) > 20:
        raise ValueError('ANSI B preview supports 19 BOM rows and 20 occurrences; split the drawing')
    curves = []
    for shape in posed_shapes.values():
        for edge in shape.Edges():
            if len(curves) >= 4000:
                raise ValueError('Drawing edge budget exceeded')
            count = 1 if edge.geomType() == 'LINE' else 64
            points = [edge.positionAt(i/count).toTuple() for i in range(count+1)]
            if not all(math.isfinite(v) for p in points for v in p):
                raise ValueError('Nonfinite drawing geometry')
            curves.append(points)
    if not curves:
        raise ValueError('No drawing edges')
    # ANSI B landscape, SVG coordinates in physical inches.
    slots = {'TOP': (.45,.6,7.3,3.6), 'FRONT': (.45,5.1,7.3,4.1),
             'RIGHT': (8.1,5.1,3.5,4.1), 'ISO': (8.1,.6,3.5,3.6)}
    projected = {}
    limit = math.inf
    for name,basis in VIEWS.items():
        lines = [[project(p,basis) for p in line] for line in curves]
        pts = [p for line in lines for p in line]
        lo = tuple(min(p[i] for p in pts) for i in (0,1))
        hi = tuple(max(p[i] for p in pts) for i in (0,1))
        x,y,w,h = slots[name]
        limit = min(limit, (w-.4)*25.4/max(hi[0]-lo[0],1e-9),
                    (h-.7)*25.4/max(hi[1]-lo[1],1e-9))
        projected[name] = (lines,lo,hi)
    if scale is None:
        scale = next((s for s in SCALES if s <= limit), None)
    if scale is None or not math.isfinite(scale) or scale <= 0 or scale > limit:
        raise ValueError('Requested scale does not fit ANSI B')
    ET.register_namespace('', NS)
    root = ET.Element('{'+NS+'}svg', width='17in', height='11in', viewBox='0 0 17 11')
    def el(tag, **attrs):
        return ET.SubElement(root,'{'+NS+'}'+tag,{k.replace('_','-'):str(v) for k,v in attrs.items()})
    def text(x,y,value,size=.13,**attrs):
        el('text',x=x,y=y,font_size=size,font_family='monospace',**attrs).text=str(value)
    def line(x1,y1,x2,y2,**attrs):
        el('line',x1=x1,y1=y1,x2=x2,y2=y2,stroke='black',stroke_width=.012,**attrs)
    el('rect',x=0,y=0,width=17,height=11,fill='white')
    el('rect',x=.25,y=.25,width=16.5,height=10.5,fill='none',stroke='black',stroke_width=.02)
    transforms = {}
    for name,(lines,lo,hi) in projected.items():
        x,y,w,h = slots[name]
        cx,cy = x+w/2,y+h/2
        mx,my = (lo[0]+hi[0])/2,(lo[1]+hi[1])/2
        def xy(p,cx=cx,cy=cy,mx=mx,my=my):
            return (cx+(p[0]-mx)*scale/25.4,cy-(p[1]-my)*scale/25.4)
        transforms[name] = xy
        text(x,y-.12,name)
        for curve in lines:
            el('polyline',points=' '.join(f'{a:.6f},{b:.6f}' for a,b in map(xy,curve)),
               fill='none',stroke='black',stroke_width=.012,data_view=name)
        if name != 'ISO':
            text(x,y+h+.12,f'{(hi[0]-lo[0])/25.4:.3f} x {(hi[1]-lo[1])/25.4:.3f} in (REF)')
    # Separate leader rail below front view. Anchors are real model vertices;
    # occlusion and leader crossing are not solved by this preview.
    anchors = sorted(bom['anchors'],key=lambda a:(a['point_mm'][0],a['component_id']))
    for i,a in enumerate(anchors):
        px,py = transforms['FRONT'](project(a['point_mm'],VIEWS['FRONT']))
        bx,by = .65+(i+.5)*6.9/len(anchors),9.65
        line(px,py,bx,by-.14,data_component=a['component_id'])
        el('circle',cx=bx,cy=by,r=.14,fill='white',stroke='black',stroke_width=.012)
        text(bx,by+.045,a['item'],.12,text_anchor='middle')
    text(12,.55,'PARTS LIST',.18)
    text(12,.85,'ITEM  PART / DESCRIPTION          QTY',.12)
    for i,row in enumerate(bom['rows']):
        label = (str(row['part_number'])+' '+str(row['description'])).strip()
        if len(label)>26: label=label[:23]+'...'
        text(12,1.12+i*.36,f"{row['item']:>4}  {label:<26} {row['quantity']:>3}",.12)
    line(11.8,.4,11.8,10.75)
    line(11.8,8.3,16.75,8.3)
    text(12,8.6,str(title)[:45],.16)
    text(12,8.9,'REV '+str(revision)[:20])
    text(12,9.2,f'ANSI B | IN | SCALE {scale:g}:1')
    text(12,9.5,'THIRD ANGLE | SHEET 1 / 1')
    text(12,9.8,'WIREFRAME REFERENCE PREVIEW')
    text(12,10.1,'Sampled edges; occlusion not resolved',.11)
    text(12,10.35,'Full part descriptions in CSV',.11)
    return {'svg':ET.tostring(root,encoding='unicode'), 'csv':bom_csv(bom['rows']),
            'item_ledger':bom['item_ledger'], 'scale':scale,
            'projection':'sampled_wireframe_reference'}


def assembly_sheet(model, prior_items=None, **options):
    from .kernel import rebuild
    from .motion import Assembly
    from .parameters import resolve
    resolved,_ = resolve(model)
    return render_sheet(model,Assembly(resolved,rebuild).pose(),prior_items,**options)
