"""Native, sheet-positioned GD&T annotations. Inches, no inferred tolerances.

Syntax validation is deliberately conservative; this is not a Y14.5
compliance checker and does not establish feature-of-size applicability.
"""
import math
import re
from xml.etree import ElementTree as ET

NS = 'http://www.w3.org/2000/svg'
# Vector paths in a normalized 20 x 20 symbol cell (no font dependency).
SYMBOLS = {
    'straightness':'M2 10H18',
    'flatness':'M2 15L7 5H18L13 15Z',
    'circularity':'M10 3A7 7 0 1 0 10 17A7 7 0 1 0 10 3',
    'cylindricity':'M10 4A6 6 0 1 0 10 16A6 6 0 1 0 10 4 M1 13L7 1 M13 19L19 7',
    'profile_line':'M2 14A8 8 0 0 1 18 14',
    'profile_surface':'M2 14A8 8 0 0 1 18 14 M1 14H19',
    'parallelism':'M4 17L10 3 M10 17L16 3',
    'perpendicularity':'M3 16H17 M10 3V16',
    'angularity':'M3 16H18 M3 16L14 3',
    'position':'M10 4A6 6 0 1 0 10 16A6 6 0 1 0 10 4 M10 1V19 M1 10H19',
    'circular_runout':'M3 17L17 3 M10 3H17V10',
    'total_runout':'M2 17L12 3 M6 17L16 3 M9 3H16V10 M5 3H12V8',
}
FORM = {'straightness','flatness','circularity','cylindricity'}
REQUIRES_DATUM = {'parallelism','perpendicularity','angularity','circular_runout','total_runout'}
HEIGHT = .24
MANUFACTURING = {'note','general_tolerance','surface_finish'}


def _number(v, lo, hi):
    if type(v) not in (float,int) or not math.isfinite(v) or not lo <= v <= hi:
        raise ValueError('Invalid GD&T numeric value')
    return 0.0 if v == 0 else float(v)


def _point(v):
    if not isinstance(v,list) or len(v)!=2:
        raise ValueError('Expected sheet point [x,y] in inches')
    return [_number(n,0,100) for n in v]


def _datum(v):
    if not isinstance(v,str) or not re.fullmatch(r'[A-Z]{1,2}',v):
        raise ValueError('Expected uppercase datum identifier')
    return v


def normalize_annotations(items):
    if not isinstance(items,list) or len(items)>100:
        raise ValueError('Expected up to 100 GD&T annotations')
    result=[];seen=set()
    for item in items:
        if not isinstance(item,dict):
            raise ValueError('Invalid GD&T annotation')
        aid=item.get('id')
        if not isinstance(aid,str) or not aid or len(aid)>100 or aid in seen:
            raise ValueError('Invalid or duplicate GD&T ID')
        seen.add(aid)
        kind=item.get('kind')
        base={'id':aid,'kind':kind,'at':_point(item.get('at'))}
        if 'leader' in item:
            base['leader']=_point(item['leader'])
        if isinstance(kind,str) and kind in MANUFACTURING:
            if kind=='surface_finish':
                if set(item)-{'id','kind','at','leader','ra_uin','process'}:
                    raise ValueError('Invalid surface finish annotation')
                ra=_number(item.get('ra_uin'),.001,10000)
                process=item.get('process','unspecified')
                if process not in ('unspecified','removal_required','removal_prohibited'):
                    raise ValueError('Invalid surface finish process')
                base.update(ra_uin=ra,process=process)
            else:
                if set(item)-{'id','kind','at','leader','text'} or (kind=='general_tolerance' and 'leader' in item):
                    raise ValueError('Invalid manufacturing note')
                value=item.get('text')
                if not isinstance(value,str) or not value.strip() or len(value)>600:
                    raise ValueError('Enter note text, up to 600 characters')
                lines=value.strip().split('\n')
                if len(lines)>8 or any(not line.strip() or len(line)>80 or any(not c.isprintable() for c in line) for line in lines):
                    raise ValueError('Use up to eight nonempty printable lines, 80 characters each')
                base['text']='\n'.join(line.strip() for line in lines)
        elif kind=='datum':
            if set(item)-{'id','kind','at','leader','letter'}:
                raise ValueError('Invalid datum annotation')
            base['letter']=_datum(item.get('letter'))
        elif kind=='frame':
            if set(item)-{'id','kind','at','leader','characteristic','tolerance','precision','diameter','modifier','datums'}:
                raise ValueError('Invalid feature control frame')
            c=item.get('characteristic')
            if not isinstance(c, str) or c not in SYMBOLS:
                raise ValueError('Unsupported geometric characteristic')
            p=item.get('precision',3)
            if type(p) is not int or not 0<=p<=6:
                raise ValueError('Invalid tolerance precision')
            tol=_number(item.get('tolerance'),0,100)
            if tol > 0 and float(format(tol, f'.{p}f')) == 0:
                raise ValueError('Nonzero GD&T tolerance rounds to zero; increase precision')
            diameter=item.get('diameter',False)
            mod=item.get('modifier','')
            if type(diameter) is not bool or mod not in ('','M','L'):
                raise ValueError('Invalid tolerance zone or modifier')
            # First release supports cylindrical zones/material modifiers on position only.
            if (diameter or mod) and c!='position':
                raise ValueError('Zone diameter and material modifiers currently supported on position only')
            refs=item.get('datums',[])
            if not isinstance(refs,list) or len(refs)>3:
                raise ValueError('Up to three ordered datum references')
            clean=[]
            for d in refs:
                if not isinstance(d,dict) or set(d)-{'letter','modifier'}:
                    raise ValueError('Invalid datum reference')
                letter=_datum(d.get('letter'));m=d.get('modifier','')
                if m not in ('','M','L') or letter in [v['letter'] for v in clean]:
                    raise ValueError('Invalid or repeated datum reference')
                clean.append({'letter':letter,'modifier':m})
            if c in FORM and clean:
                raise ValueError('Form controls do not accept datum references')
            if c in REQUIRES_DATUM and not clean:
                raise ValueError('This control requires a datum reference')
            base.update(characteristic=c,tolerance=tol,precision=p,diameter=diameter,modifier=mod,datums=clean)
        else:
            raise ValueError('Unsupported GD&T annotation')
        result.append(base)
    return result


def render_annotations(root, items, width, height):
    items=normalize_annotations(items)
    def el(parent,tag,**attrs):
        return ET.SubElement(parent,'{'+NS+'}'+tag,{k.replace('_','-'):str(v) for k,v in attrs.items()})
    def line(g,x1,y1,x2,y2):
        el(g,'line',x1=x1,y1=y1,x2=x2,y2=y2,stroke='black',stroke_width=.009)
    def text(g,x,y,value):
        el(g,'text',x=x,y=y,font_family='Arial',font_size=.12,text_anchor='middle',fill='black').text=value
    def mod(g,x,y,m):
        el(g,'circle',cx=x,cy=y,r=.067,stroke='black',stroke_width=.009,fill='none')
        text(g,x,y+.041,m)
    for item in items:
        x,y=item['at']
        if item['kind'] in MANUFACTURING:
            kind=item['kind']
            if kind=='surface_finish':
                value=f"Ra {item['ra_uin']:g} µin"
                w=.40+len(value)*.084
                h=.32
            else:
                lines=item['text'].split('\n')
                if kind=='general_tolerance':
                    lines=['GENERAL TOLERANCES (units as stated)']+lines
                w=max(len(v) for v in lines)*.084
                h=.10+.18*len(lines)
            if x<.25 or y<.25 or x+w>width-.25 or y+h>height-1.50:
                raise ValueError('Manufacturing annotation outside drawing area')
            if 'leader' in item:
                lx,ly=item['leader']
                if not .25<=lx<=width-.25 or not .25<=ly<=height-1.50:
                    raise ValueError('Manufacturing leader outside drawing area')
                dx,dy=x-lx,y+.12-ly
                length=math.hypot(dx,dy)
                if length<.10:
                    raise ValueError('Manufacturing leader too short')
            g=el(root,'g',data_gdt=item['id'],data_kind=kind)
            if 'leader' in item:
                line(g,x,y+.12,lx,ly)
                ux,uy=dx/length,dy/length
                points=[(lx,ly),(lx+ux*.085-uy*.025,ly+uy*.085+ux*.025),
                        (lx+ux*.085+uy*.025,ly+uy*.085-ux*.025)]
                el(g,'polygon',points=' '.join(f'{a},{b}' for a,b in points),fill='black')
            if kind=='surface_finish':
                line(g,x,y+.12,x+.09,y+.28)
                line(g,x+.09,y+.28,x+.26,y)
                if item['process']=='removal_required':
                    line(g,x,y+.12,x+.19,y+.12)
                elif item['process']=='removal_prohibited':
                    el(g,'circle',cx=x+.095,cy=y+.15,r=.055,stroke='black',stroke_width=.009,fill='none')
                el(g,'text',x=x+.32,y=y+.13,font_family='monospace',font_size=.12,fill='black').text=value
            else:
                for i,value in enumerate(lines):
                    el(g,'text',x=x,y=y+.12+i*.18,font_family='monospace',font_size=.12,fill='black').text=value
            continue
        if item['kind']=='datum':
            widths=[.28 if len(item['letter'])==1 else .40]
        else:
            value=f"{item['tolerance']:.{item['precision']}f}"
            widths=[.27,max(.30,len(value)*.075+.14*bool(item['diameter'])+.16*bool(item['modifier'])+.08)]
            widths.extend(max(.25,len(d['letter'])*.09+.08+.16*bool(d['modifier'])) for d in item['datums'])
        w=sum(widths)
        if x<.25 or y<.25 or x+w>width-.25 or y+HEIGHT>height-1.50:
            raise ValueError('GD&T annotation outside drawing area')
        if 'leader' in item:
            lx,ly=item['leader']
            if not .25<=lx<=width-.25 or not .25<=ly<=height-1.50:
                raise ValueError('GD&T leader outside drawing area')
        g=el(root,'g',data_gdt=item['id'],data_kind=item['kind'])
        if 'leader' in item:
            line(g,x,y+HEIGHT/2,lx,ly)
            # Manually placed endpoints, not associative feature references.
            dx,dy=x-lx,y+HEIGHT/2-ly
            length=math.hypot(dx,dy)
            if length<.10:
                raise ValueError('GD&T leader is too short')
            ux,uy=dx/length,dy/length
            depth,half=(.10,.065) if item['kind']=='datum' else (.085,.025)
            points=[(lx,ly),(lx+ux*depth-uy*half,ly+uy*depth+ux*half),
                    (lx+ux*depth+uy*half,ly+uy*depth-ux*half)]
            el(g,'polygon',points=' '.join(f'{a},{b}' for a,b in points),fill='black')
        el(g,'rect',x=x,y=y,width=w,height=HEIGHT,fill='white',stroke='black',stroke_width=.009)
        if item['kind']=='datum':
            text(g,x+w/2,y+.16,item['letter'])
            continue
        el(g,'path',d=SYMBOLS[item['characteristic']],transform=f'translate({x+.035} {y+.02}) scale(.01)',
           fill='none',stroke='black',stroke_width=1.1,stroke_linejoin='round')
        px=x+widths[0]
        line(g,px,y,px,y+HEIGHT)
        tx=px+.04
        if item['diameter']:
            el(g,'circle',cx=tx+.045,cy=y+.12,r=.045,fill='none',stroke='black',stroke_width=.009)
            line(g,tx,y+.17,tx+.09,y+.07)
            tx+=.12
        el(g,'text',x=tx,y=y+.16,font_family='monospace',font_size=.12,fill='black').text=value
        if item['modifier']:
            mod(g,px+widths[1]-.085,y+.12,item['modifier'])
        px+=widths[1]
        for dw,d in zip(widths[2:],item['datums']):
            line(g,px,y,px,y+HEIGHT)
            text(g,px+dw/2-(.06 if d['modifier'] else 0),y+.16,d['letter'])
            if d['modifier']:
                mod(g,px+dw-.08,y+.12,d['modifier'])
            px+=dw
    return items
