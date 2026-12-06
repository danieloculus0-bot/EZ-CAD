"""Paper-space exports of the native drawing, not model manufacturing profiles."""
import io
import math
import re
from xml.etree import ElementTree as ET

NS = '{http://www.w3.org/2000/svg}'
SIZES = {'A': (11, 8.5), 'B': (17, 11)}
NUMBER = r'[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?'


def drawing_pdf(result):
    try:
        import pymupdf
    except ImportError as exc:
        raise ValueError('PDF export requires the bundled PDF engine') from exc
    with pymupdf.open(stream=result['svg'].encode('utf-8'), filetype='svg') as svg:
        raw = svg.convert_to_pdf()
    with pymupdf.open(stream=raw, filetype='pdf') as doc:
        expected = tuple(x*72 for x in SIZES[result['sheet']])
        if len(doc) != 1 or any(abs(a-b)>1e-5 for a,b in zip((doc[0].rect.width,doc[0].rect.height),expected)):
            raise ValueError('Native PDF page does not match drawing sheet size')
    return raw


def _numbers(s):
    return [float(v) for v in re.findall(NUMBER,s)]


def _transform(parent, spec):
    # SVG transforms are applied right-to-left; compose them in written order.
    funcs = []
    for name, args in re.findall(r'(\w+)\(([^)]*)\)',spec):
        a = _numbers(args)
        if name == 'translate' and len(a) in (1,2):
            x,y = a[0], a[1] if len(a)==2 else 0
            funcs.append(lambda p,x=x,y=y:(p[0]+x,p[1]+y))
        elif name == 'scale' and len(a)==1 and a[0]>0:
            funcs.append(lambda p,k=a[0]:(p[0]*k,p[1]*k))
        elif name == 'rotate' and len(a) in (1,3):
            c,s = math.cos(math.radians(a[0])),math.sin(math.radians(a[0]))
            x,y = a[1:] if len(a)==3 else (0,0)
            funcs.append(lambda p,c=c,s=s,x=x,y=y:(x+c*(p[0]-x)-s*(p[1]-y),y+s*(p[0]-x)+c*(p[1]-y)))
        else:
            raise ValueError('Unsupported drawing transform: '+name)
    def apply(p):
        for f in reversed(funcs):
            p=f(p)
        return parent(p)
    return apply


def _symbol_paths(d):
    """Parse the native GD&T path vocabulary, including circular SVG arcs."""
    tokens = re.findall(r'[A-Z]|'+NUMBER,d)
    i=0; p=(0,0); start=None; paths=[]; path=[]
    def take(n):
        nonlocal i
        out=tuple(float(v) for v in tokens[i:i+n])
        if len(out)!=n:
            raise ValueError('Incomplete GD&T path')
        i+=n
        return out
    while i<len(tokens):
        cmd=tokens[i];i+=1
        if cmd=='M':
            if len(path)>1: paths.append(path)
            p=take(2);start=p;path=[p]
            continue
        if not path: raise ValueError('Invalid GD&T path')
        if cmd=='L': p=take(2)
        elif cmd=='H': p=(take(1)[0],p[1])
        elif cmd=='V': p=(p[0],take(1)[0])
        elif cmd=='Z': p=start
        elif cmd=='A':
            rx,ry,rotation,large,sweep,x,y=take(7)
            if rx!=ry or rx<=0 or rotation!=0 or large not in (0,1) or sweep not in (0,1):
                raise ValueError('Unsupported GD&T arc')
            q=(x,y);dx=(p[0]-x)/2;dy=(p[1]-y)/2
            length=math.hypot(dx,dy)
            if length<=1e-12: raise ValueError('Degenerate GD&T arc')
            radius=max(rx,length)
            factor=math.sqrt(max(0,radius*radius-length*length))/length
            if large==sweep: factor=-factor
            cx,cy=(p[0]+x)/2+factor*dy,(p[1]+y)/2-factor*dx
            angle=math.atan2(p[1]-cy,p[0]-cx)
            delta=(math.atan2(y-cy,x-cx)-angle)%(2*math.pi)
            if not sweep: delta-=2*math.pi
            n=max(4,math.ceil(abs(delta)/(math.pi/32)))
            path.extend((cx+radius*math.cos(angle+delta*j/n),cy+radius*math.sin(angle+delta*j/n)) for j in range(1,n))
            p=q
        else: raise ValueError('Unsupported GD&T path command: '+cmd)
        path.append(p)
    if len(path)>1: paths.append(path)
    return paths


def drawing_dxf(result):
    """R2013 DXF, editable paper-scale 2D entities in modelspace inches.

    Verified complete circles and semicircles use native CIRCLE/ARC entities.
    Native HLR elliptical arcs use exact ELLIPSE entities with trimmed parameters.
    Other projected curves and GD&T arcs are sampled polylines; dimensions
    are drawing linework/text, not associative DXF DIMENSION entities.
    Raster logos are rejected explicitly (use PDF/SVG instead).
    """
    import ezdxf
    from ezdxf.enums import TextEntityAlignment
    root=ET.fromstring(result['svg'])
    width,height=SIZES[result['sheet']]
    if root.find('.//'+NS+'image') is not None:
        raise ValueError('DXF does not support embedded raster logos; suppress the logo or export PDF/SVG')
    doc=ezdxf.new('R2013')
    doc.units=1
    doc.header['$MEASUREMENT']=0
    doc.header['$LTSCALE']=1
    doc.linetypes.new('EZ_HIDDEN',dxfattribs={'description':'Hidden edges','pattern':[.135,.09,-.045]})
    doc.linetypes.new('EZ_CENTER',dxfattribs={'description':'Centerline','pattern':[.265,.16,-.035,.035,-.035]})
    doc.linetypes.new('EZ_CUT',dxfattribs={'description':'Cutting plane','pattern':[.265,.16,-.035,.035,-.035]})
    for layer in ('SHEET','VISIBLE','HIDDEN','WIREFRAME','DIMENSIONS','GDT','TITLE_BLOCK',
                  'HATCH','CUTTING_PLANE','DETAIL','BREAK','BOM','NOTES','DRAWING_SKETCH'):
        doc.layers.new(layer,dxfattribs={'color':7,'linetype':'EZ_HIDDEN' if layer=='HIDDEN' else 'Continuous'})
    msp=doc.modelspace()
    def walk(e,fn,layer='NOTES'):
        tag=e.tag.removeprefix(NS)
        a=e.attrib
        if 'data-title-block' in a: layer='TITLE_BLOCK'
        if 'data-dimension' in a: layer='DIMENSIONS'
        if 'data-gdt' in a: layer='GDT'
        if 'data-drawing-sketch' in a: layer='DRAWING_SKETCH'
        if any(k.startswith('data-cutting') for k in a): layer='CUTTING_PLANE'
        if 'data-section-hatch' in a: layer='HATCH'
        if any(k.startswith('data-detail') for k in a): layer='DETAIL'
        if any(k.startswith('data-break') for k in a): layer='BREAK'
        if 'data-component' in a: layer='BOM'
        if a.get('data-edge') in ('visible','hidden','wireframe'): layer=a['data-edge'].upper()
        if tag=='rect' and layer=='NOTES': layer='SHEET'
        fn=_transform(fn,a.get('transform',''))
        f=lambda k,default='0':float(a.get(k,default))
        attr={'layer':layer}
        if a.get('stroke-dasharray'):
            attr['linetype']='EZ_CUT' if layer=='CUTTING_PLANE' else 'EZ_CENTER' if layer=='DRAWING_SKETCH' and a['stroke-dasharray']=='.16 .035 .035 .035' else 'EZ_HIDDEN'
        def points(s):
            vals=_numbers(s)
            if len(vals)%2: raise ValueError('Invalid drawing polyline')
            return [fn(p) for p in zip(vals[::2],vals[1::2])]
        if tag in ('g','svg'):
            if e is not root:
                ox,oy=f('x'),f('y')
                base=fn
                fn=lambda p:base((p[0]+ox,p[1]+oy))
            for child in e: walk(child,fn,layer)
        elif tag=='line':
            msp.add_line(fn((f('x1'),f('y1'))),fn((f('x2'),f('y2'))),dxfattribs=attr)
        elif tag=='polyline' and a.get('data-conic')=='ellipse':
            cx,cy=_numbers(a['data-conic-center'])
            mx,my=_numbers(a['data-conic-major'])
            c=fn((cx,cy));q=fn((cx+mx,cy+my))
            major=(q[0]-c[0],q[1]-c[1])
            length=math.hypot(*major);ratio=f('data-conic-ratio')
            if not (length>0 and 0<ratio<=1):
                raise ValueError('Invalid exact ellipse axes')
            u,v=major[0]/length,major[1]/length
            vals=_numbers(a['data-conic-witnesses'])
            if len(vals)!=6:
                raise ValueError('Invalid exact ellipse witnesses')
            def param(p):
                x,y=p[0]-c[0],p[1]-c[1]
                return math.atan2((-x*v+y*u)/(length*ratio),(x*u+y*v)/length)%(2*math.pi)
            start,mid,end=map(param,[fn(p) for p in zip(vals[::2],vals[1::2])])
            if a.get('data-conic-full')=='1':
                start,end=0.,2*math.pi
            else:
                if (mid-start)%(2*math.pi)>(end-start)%(2*math.pi):
                    start,end=end,start
                if (end-start)%(2*math.pi)<1e-8:
                    raise ValueError('Degenerate trimmed ellipse')
            msp.add_ellipse(c,major_axis=major,ratio=ratio,start_param=start,end_param=end,dxfattribs=attr)
        elif tag=='polyline' and a.get('data-conic') in ('circle','arc'):
            cx,cy=_numbers(a['data-conic-center']);r=f('data-conic-radius')
            c=fn((cx,cy));radius=math.dist(c,fn((cx+r,cy)))
            if a['data-conic']=='circle':
                msp.add_circle(c,radius,dxfattribs=attr)
            else:
                vals=_numbers(a['data-conic-witnesses'])
                if len(vals)!=6: raise ValueError('Invalid exact circular arc witnesses')
                start,mid,end=[fn(p) for p in zip(vals[::2],vals[1::2])]
                def angle(p):return math.degrees(math.atan2(p[1]-c[1],p[0]-c[0]))%360
                sa,ma,ea=map(angle,(start,mid,end))
                if (ma-sa)%360>(ea-sa)%360:sa,ea=ea,sa
                msp.add_arc(c,radius,sa,ea,dxfattribs=attr)
        elif tag in ('polyline','polygon'):
            p=points(a['points'])
            if tag=='polygon' and a.get('fill')=='black' and len(p)==3:
                msp.add_solid(p,dxfattribs=attr)
            else:
                msp.add_lwpolyline(p,close=tag=='polygon',dxfattribs=attr)
        elif tag=='rect':
            if a.get('stroke','none')=='none': return # white sheet background
            x,y,w,h=f('x'),f('y'),f('width'),f('height')
            msp.add_lwpolyline([fn(p) for p in ((x,y),(x+w,y),(x+w,y+h),(x,y+h))],close=True,dxfattribs=attr)
        elif tag=='circle':
            x,y,r=f('cx'),f('cy'),f('r')
            c=fn((x,y));rad=math.dist(c,fn((x+r,y)))
            msp.add_circle(c,rad,dxfattribs=attr)
        elif tag=='path':
            for p in _symbol_paths(a['d']):
                msp.add_lwpolyline([fn(v) for v in p],dxfattribs=attr)
        elif tag=='text':
            value=e.text or ''
            if not value: return
            x,y=f('x'),f('y');pos=fn((x,y));end=fn((x+1,y))
            factor=math.dist(pos,end)
            angle=math.degrees(math.atan2(end[1]-pos[1],end[0]-pos[0]))
            align={'start':TextEntityAlignment.LEFT,'middle':TextEntityAlignment.CENTER,
                   'end':TextEntityAlignment.RIGHT}[a.get('text-anchor','start')]
            msp.add_text(value,dxfattribs={**attr,'height':f('font-size','.13')*.75*factor,
                'rotation':angle}).set_placement(pos,align=align)
        else:
            raise ValueError('Unsupported drawing DXF element: '+tag)
    walk(root,lambda p:(p[0],height-p[1]))
    doc.set_modelspace_vport(height*1.1,center=(width/2,height/2))
    buffer=io.StringIO()
    doc.write(buffer)
    return buffer.getvalue().encode('utf-8')
