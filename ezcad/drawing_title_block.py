"""Editable drawing title-block data and SVG rendering, in sheet inches."""
import base64
import binascii
import io
import math
from xml.etree import ElementTree as ET


def scale_label(scale):
    """Drafting scale notation: 2:1 for enlargements, 1:2 for reductions."""
    scale = float(scale)
    return f'{scale:g}:1' if scale >= 1 else f'1:{1/scale:g}'


NS = 'http://www.w3.org/2000/svg'
SIZES = {'A': (11, 8.5), 'B': (17, 11)}
MIN_CELL = .20
MAX_HEIGHT = 1.25


def default_block(title='Assembly', revision='', scale=1, sheet='A'):
    return {'visible': True, 'logo': None, 'rows': [
        {'height': .34, 'cells': [
            {'weight': 2, 'kind': 'logo', 'text': 'EZ-CAD'},
            {'weight': 3, 'label': 'TITLE', 'text': str(title)},
            {'weight': 2, 'label': 'PART NO.', 'text': ''},
            {'weight': 2, 'label': 'DRAWING NO.', 'text': ''},
            {'weight': 1, 'label': 'REV', 'text': str(revision)}]},
        {'height': .31, 'cells': [
            {'weight': 2, 'label': 'DRAWN BY', 'text': ''},
            {'weight': 2, 'label': 'DATE', 'text': ''},
            {'weight': 2, 'label': 'SCALE', 'text': scale_label(scale), 'binding':'scale'},
            {'weight': 2, 'label': 'UNITS / SIZE', 'text': f'IN / ANSI {sheet}', 'binding':'sheet'},
            {'weight': 2, 'label': 'SHEET', 'text': '1 / 1'}]}]}


def _num(value, minimum, maximum):
    if type(value) not in (int, float) or not math.isfinite(value) or not minimum <= value <= maximum:
        raise ValueError('Invalid title-block dimension')
    return float(value)


def _logo(value):
    if value is None:
        return None
    if not isinstance(value, str) or len(value) > 1_400_000:
        raise ValueError('Logo must be a small PNG or JPEG data URL')
    prefix, sep, encoded = value.partition(',')
    if not sep or prefix not in ('data:image/png;base64', 'data:image/jpeg;base64'):
        raise ValueError('Logo must be PNG or JPEG; external links are not supported')
    from PIL import Image
    try:
        raw = base64.b64decode(encoded, validate=True)
        with Image.open(io.BytesIO(raw)) as im:
            if im.format != {'data:image/png;base64':'PNG','data:image/jpeg;base64':'JPEG'}[prefix] or max(im.size) > 2048:
                raise ValueError('Invalid logo format or dimensions')
            im.verify()
    except (OSError, binascii.Error, Image.DecompressionBombError) as exc:
        raise ValueError('Invalid logo image') from exc
    return value


def normalize(block, width):
    if not isinstance(block, dict) or set(block) - {'visible','logo','rows'}:
        raise ValueError('Invalid title block')
    visible = block.get('visible', True)
    if type(visible) is not bool:
        raise ValueError('Invalid title-block visibility')
    rows = block.get('rows')
    if not isinstance(rows, list) or not 1 <= len(rows) <= 6:
        raise ValueError('Title block requires 1 to 6 rows')
    result = []
    for row in rows:
        if not isinstance(row, dict) or set(row) != {'height','cells'}:
            raise ValueError('Invalid title-block row')
        height = _num(row['height'], MIN_CELL, MAX_HEIGHT)
        cells = row['cells']
        if not isinstance(cells, list) or not 1 <= len(cells) <= 16:
            raise ValueError('Invalid title-block columns')
        clean = []
        for cell in cells:
            if not isinstance(cell, dict) or set(cell) - {'weight','label','text','kind','binding'}:
                raise ValueError('Invalid title-block cell')
            kind = cell.get('kind','text')
            label, text = cell.get('label',''), cell.get('text','')
            if kind not in ('text','logo') or not all(isinstance(x,str) and len(x)<=200 for x in (label,text)):
                raise ValueError('Invalid title-block text')
            binding = cell.get('binding')
            if binding not in (None,'scale','sheet') or (binding and kind!='text'):
                raise ValueError('Invalid title-block field binding')
            if any(ord(ch)<32 and ch not in '\t\n\r' for ch in label+text):
                raise ValueError('Invalid title-block control character')
            clean.append({'kind':kind,'label':label,'text':text,'weight':_num(cell.get('weight',1),.001,10000), **({'binding':binding} if binding else {})})
        total = sum(c['weight'] for c in clean)
        if any(width*c['weight']/total < MIN_CELL for c in clean):
            raise ValueError('Title-block column too narrow')
        result.append({'height':height,'cells':clean})
    if sum(row['height'] for row in result) > MAX_HEIGHT + 1e-9:
        raise ValueError('Title block exceeds reserved footer height')
    return {'visible':visible,'logo':_logo(block.get('logo')),'rows':result}


def render(root, block, width, bottom, left=.25, scale=1, sheet='A'):
    """Append a self-contained footer. Suppression preserves its editable data."""
    block = normalize(block, width)
    for row in block['rows']:
        for cell in row['cells']:
            if cell.get('binding')=='scale': cell['text'] = scale_label(scale)
            if cell.get('binding')=='sheet': cell['text'] = f'IN / ANSI {sheet}'
    if not block['visible']:
        return block
    group = ET.SubElement(root, '{'+NS+'}g', {'data-title-block':'true'})
    def el(parent,tag,**attrs):
        return ET.SubElement(parent,'{'+NS+'}'+tag,{k.replace('_','-'):str(v) for k,v in attrs.items()})
    y = bottom - sum(r['height'] for r in block['rows'])
    for ri,row in enumerate(block['rows']):
        total = sum(c['weight'] for c in row['cells'])
        x = left
        for ci,c in enumerate(row['cells']):
            w = width*c['weight']/total
            h = row['height']
            el(group,'rect',x=x,y=y,width=w,height=h,fill='white',stroke='black',stroke_width=.009,
               data_row=ri,data_col=ci)
            # A nested viewport clips text and image to its own cell.
            cell = el(group,'svg',x=x+.025,y=y+.015,width=w-.05,height=h-.03,
                      overflow='hidden',data_cell=f'{ri}:{ci}')
            if c['kind']=='logo' and block['logo']:
                el(cell,'image',x=0,y=0,width=w-.05,height=h-.03,href=block['logo'],
                   preserveAspectRatio='xMidYMid meet')
            elif c['kind']=='logo':
                el(cell,'text',x=(w-.05)/2,y=(h-.03)/2+.045,text_anchor='middle',
                   font_family='Arial',font_size=min(.17,h*.55),font_weight='bold').text=c['text']
            else:
                el(cell,'text',x=.025,y=.085,font_family='Arial',font_size=.075).text=c['label']
                el(cell,'text',x=.025,y=min(h-.055,.22),font_family='Arial',font_size=.12).text=c['text']
            x += w
        y += row['height']
    return block
