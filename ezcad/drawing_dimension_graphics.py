"""Associative envelope dimension graphics in physical sheet inches."""
from xml.etree import ElementTree as ET
from .drawing_dimensions import resolve_dimensions

NS = 'http://www.w3.org/2000/svg'
# One dimension per axis per view; reject ambiguous overlapping requests.
PLACEMENT = {'X': ('TOP', 0), 'Y': ('TOP', 1), 'Z': ('RIGHT', 1)}

def render_dimensions(root, pose, specs, transforms, slots):
    dims = resolve_dimensions(pose, specs)
    used = set()
    for d in dims:
        axis = d['axis']
        if axis in used:
            raise ValueError('Only one envelope dimension per axis is supported')
        used.add(axis)
        view, direction = PLACEMENT[axis]
        shapes = list(pose.values()) if d['component_id'] is None else [pose[d['component_id']]]
        boxes = [s.BoundingBox() for s in shapes]
        other = {'X':'y', 'Y':'x', 'Z':'y'}[axis]
        edge = min(getattr(b, other+'min') for b in boxes)
        lo, hi = d['bounds_mm']
        xy = transforms[view]
        a, b = (xy((lo,edge)),xy((hi,edge))) if direction == 0 else (xy((edge,lo)),xy((edge,hi)))
        x,y,w,h = slots[view]
        g = ET.SubElement(root,'{'+NS+'}g',{'data-dimension':d['id'],'data-view':view})
        def line(p,q):
            ET.SubElement(g,'{'+NS+'}line',dict(x1=str(p[0]),y1=str(p[1]),x2=str(q[0]),y2=str(q[1]),stroke='black',**{'stroke-width':'.008'}))
        def arrow(p,sign):
            dx,dy = (.065*sign,0) if direction==0 else (0,.065*sign)
            ox,oy = (0,.022) if direction==0 else (.022,0)
            points = [p,(p[0]+dx+ox,p[1]+dy+oy),(p[0]+dx-ox,p[1]+dy-oy)]
            ET.SubElement(g,'{'+NS+'}polygon',{'points':' '.join(f'{u},{v}' for u,v in points),'fill':'black'})
        if direction==0:
            level=y+h-.06
            p,q=(a[0],level),(b[0],level)
            line(a,(p[0],level+.035));line(b,(q[0],level+.035))
            tx,ty=(p[0]+q[0])/2,level-.045
        else:
            level=x+.045
            p,q=(level,a[1]),(level,b[1])
            line(a,(level-.035,p[1]));line(b,(level-.035,q[1]))
            tx,ty=level-.045,(p[1]+q[1])/2
        line(p,q)
        sign=1 if q[direction]>p[direction] else -1
        arrow(p,sign);arrow(q,-sign)
        attrs={'x':str(tx),'y':str(ty),'font-size':'.105','font-family':'Arial','text-anchor':'middle'}
        if direction: attrs['transform']=f'rotate(-90 {tx} {ty})'
        if d['notation']=='inline':
            ET.SubElement(g,'{'+NS+'}text',attrs).text=d['label']
        else:
            # Coordinates local to the dimension baseline; rotate the complete
            # annotation as a unit for vertical dimensions.
            label = ET.SubElement(g,'{'+NS+'}g',{'transform':
                f'translate({tx} {ty})'+(' rotate(-90)' if direction else ''),
                'data-notation':d['notation']})
            def text(value,px,py,size='.105',anchor='middle'):
                ET.SubElement(label,'{'+NS+'}text',{'x':str(px),'y':str(py),
                    'font-size':size,'font-family':'monospace','text-anchor':anchor}).text=value
            if d['notation']=='basic':
                width = max(.18,len(d['nominal_text'])*.065+.07)
                ET.SubElement(label,'{'+NS+'}rect',{'x':str(-width/2),'y':'-.105',
                    'width':str(width),'height':'.135','fill':'white','stroke':'black','stroke-width':'.008'})
                text(d['nominal_text'],0,0)
            elif d['notation']=='limits':
                text(d['upper_text'],0,-.105,'.085')
                text(d['lower_text'],0,-.01,'.085')
            else:
                nominal = d['nominal_text']
                tolerance_width = max(len(d['plus_text']),len(d['minus_text']))*.051
                nominal_width = len(nominal)*.063
                left = -(nominal_width+tolerance_width+.045)/2
                text(nominal,left,-.045,anchor='start')
                text(d['plus_text'],left+nominal_width+.045,-.105,'.085','start')
                text(d['minus_text'],left+nominal_width+.045,-.01,'.085','start')
    return dims
