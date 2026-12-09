"""EZ-CAD-only native drawing handoff to the bundled, unchanged EZ FAIR writer.

No extraction or OCR is necessary: use the displayed dimension requirements,
normalized title block and actual paper-space annotation geometry. Never infer
inspection results, tooling, general tolerances or administrative fields.
"""
from decimal import Decimal
import math
import hashlib
import io
import json
import re
import tempfile
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

NS = '{http://www.w3.org/2000/svg}'
TITLE_FIELDS = {
    'PARTNO': 'part_no', 'PARTNUMBER': 'part_no',
    'TITLE': 'part_name', 'PARTNAME': 'part_name',
    'DRAWINGNO': 'drawing_no', 'DRAWINGNUMBER': 'drawing_no',
    'REV': 'revision', 'REVISION': 'revision',
}
VIEW = {'X': 'TOP', 'Y': 'TOP', 'Z': 'RIGHT'}


def title_metadata(block):
    """Only explicitly displayed, recognized title-block fields are evidence."""
    values = {}
    if not block['visible']:
        return values
    for row in block['rows']:
        for cell in row['cells']:
            key = TITLE_FIELDS.get(re.sub(r'[^A-Z0-9]', '', cell['label'].upper()))
            value = cell['text'].strip()
            if key is None or not value:
                continue
            if value.startswith('='):
                raise ValueError('Formula text is not allowed in FAI title-block fields')
            if key in values and values[key] != value:
                raise ValueError('Conflicting drawing title-block field: '+key)
            values[key] = value
    return values


def _groups(root, attr):
    groups={}
    for g in root.iter(NS+'g'):
        ident=g.get(attr)
        if ident is None:continue
        if ident in groups:raise ValueError('Ambiguous drawing annotation identity: '+ident)
        groups[ident]=g
    return groups


def _point_rect(x, y, page_size):
    """Small PDF-point rectangle at an actual drawn dimension baseline."""
    w, h = page_size
    if not all(math.isfinite(v) for v in (x,y,w,h)) or w<=0 or h<=0 or not (0<=x*72<=w and 0<=y*72<=h):
        raise ValueError('Inspection characteristic anchor is outside the drawing sheet; reposition it')
    return (max(0, x*72-4), max(0, y*72-4), min(w, x*72+4), min(h, y*72+4))


def _dimension_rect(group, page_size):
    label=group.find(".//*[@data-diameter-label='true']")
    if label is None:
        label=group.find(".//*[@data-location-label='true']")
    if label is not None:
        return _point_rect(float(label.get('x')),float(label.get('y')),page_size)
    # The third direct line is the dimension baseline, after its two extensions.
    lines=group.findall(NS+'line')
    if len(lines)<3:raise ValueError('Missing drawing dimension baseline; regenerate the sheet')
    baseline=lines[2]
    x = (float(baseline.get('x1'))+float(baseline.get('x2')))/2
    y = (float(baseline.get('y1'))+float(baseline.get('y2')))/2
    return _point_rect(x, y, page_size)


def expanded_hole_requirements(dimensions):
    for d in dimensions:
        yield d
        for a in d.get('additional',[]):
            yield {**a,'id':d['id']+':'+a['requirement'],'parent_id':d['id'],
                   'feature_id':d['feature_id'],'role':a['requirement'],'view':d['view'],
                   'reference':d['view']+' '+d['feature_id']+' '+a['requirement'],
                   'component_id':None}


def native_rows(result):
    """Return exact characteristic fields and explicitly excluded reference items."""
    root = ET.fromstring(result['svg'])
    page_size = tuple(float(root.get(k).removesuffix('in'))*72 for k in ('width','height'))
    dims = _groups(root, 'data-dimension')
    title = title_metadata(result['title_block'])
    rows, excluded = [], []
    identities=set()
    def add(kind, ident, reference, nominal, lower, upper, raw, rect, extra, units='in'):
        if kind in ('LINEAR','DIAMETER','RADIUS','ANGULAR') and (not all(math.isfinite(v) for v in (nominal,lower,upper)) or lower>upper):
            raise ValueError('Invalid numeric inspection requirement: '+ident)
        # The human-facing balloon number can change when requirements are added
        # or reordered. Identity belongs to the authored dimension and, for
        # grouped holes, the member feature, not its enumeration index.
        key=json.dumps([ident,extra.get('member_feature_id')],ensure_ascii=False,separators=(',',':'))
        if key in identities:
            raise ValueError('Duplicate native inspection characteristic identity: '+key)
        identities.add(key)
        rows.append(dict(char_number=len(rows)+1, reference_location=reference,
                         nominal=nominal, lsl=lower, usl=upper, type=kind,
                         page_index=0, rect=rect, raw_text=raw, actual='',
                         tooling='', comments='', metadata={**title, **extra,
                         'native_drawing_id':ident, 'native_characteristic_key':key, 'units':units}))
    for d in expanded_hole_requirements(result['dimensions']):
        if d.get('manufacturing',{}).get('termination')=='through':
            excluded.append({'id':d['id']+':termination','requirement':'THRU','reason':'categorical hole termination; manual verification required, no numeric limits'})
        if d['notation'] == 'basic' or d['label'].endswith(' (REF)'):
            excluded.append({'id':d['id'], 'requirement':d['label'],
                             'reason':'basic or reference dimension; not independently toleranced'})
            continue
        if d.get('members'):
            for i,member in enumerate(d['members'],1):
                reference=f"{d['view']} {member['feature_id']} {member['role']} (hole {i} of {d['quantity']})"
                add('DIAMETER',d['id'],reference,float(d['nominal_text']),float(d['lower_text']),
                    float(d['upper_text']),d['label'],_point_rect(*member['center'],page_size),
                    {'tolerance_status':'explicit','tolerance_source':'native_drawing',
                     'notation':d['notation'],'nominal_text':d['nominal_text'],
                     'lower_text':d['lower_text'],'upper_text':d['upper_text'],
                     'group_id':d['id'],'member_feature_id':member['feature_id'],
                     'member_index':i,'group_quantity':d['quantity']})
            continue
        kind=d.get('kind','LINEAR')
        if d.get('parent_id'):
            reference=d['reference']+(' (deg)' if kind=='ANGULAR' else '')
        elif kind.startswith('HOLE_') or kind=='PROJECTED_LINEAR':
            reference=d['reference']
            kind='LINEAR'
        elif kind == 'PROJECTED_DIAMETER':
            reference=d['reference'];kind='DIAMETER'
        elif kind == 'ANGULAR':
            reference = d['reference']+' (deg)'
        elif kind in ('DIAMETER','RADIUS'):
            reference=d['view']+' '+d['feature_id']+' '+d['role']
        else:
            view = VIEW[d['axis']]
            reference = view+' '+d['axis']+' '+(d['component_id'] or 'ALL')
        add(kind,d['id'],reference,float(d['nominal_text']),float(d['lower_text']),
            float(d['upper_text']),d['label'],_point_rect(*d['at'],page_size) if d.get('parent_id') else _dimension_rect(dims[d['id']],page_size),
            {'tolerance_status':'review_required' if d.get('manual_reference') else 'explicit','tolerance_source':'native_drawing',
             **({'review_required':True,'manual_reference':True} if d.get('manual_reference') else {}),
             'notation':d['notation'],'nominal_text':d['nominal_text'],
             'lower_text':d['lower_text'],'upper_text':d['upper_text']},
            units='deg' if kind=='ANGULAR' else 'in')
    for a in result['annotations']:
        if a['kind'] in ('note','general_tolerance','surface_finish'):
            requirement = (f"Ra {a['ra_uin']:g} µin ({a['process']})" if a['kind']=='surface_finish' else a['text'])
            excluded.append({'id':a['id'],'requirement':requirement,'reason':'manual review required; no automatic characteristic or tolerance assignment','annotation':a})
            continue
        if a['kind'] != 'frame':
            continue
        value = format(a['tolerance'],'.'+str(a['precision'])+'f')
        raw = a['characteristic']+' '+('DIAMETER ' if a['diameter'] else '')+value
        if a['modifier']:
            raw += ' '+a['modifier']
        raw += ''.join(' | '+d['letter']+(' '+d['modifier'] if d['modifier'] else '') for d in a['datums'])
        x,y = a['at']
        add('GD&T',a['id'],'SHEET GD&T',raw,None,None,raw,_point_rect(x,y,page_size),
            {'tolerance_status':'review_required','review_required':True,
             'tolerance_source':'native_drawing','annotation':a})
    return rows, excluded


def export_native_fai(result):
    """Use the actual pinned FAIR engine and neutral template, not another writer."""
    try:
        from .fair_engine import verify_fair_engine
        engine = verify_fair_engine()
    except (ImportError, OSError, ValueError, KeyError, TypeError) as exc:
        raise ValueError('Native FAI requires the verified owner-approved FAIR engine: '+str(exc)) from exc
    try:
        import pymupdf
        from ez_fai_builder import Characteristic
        from extractor_active import add_pdf_balloons
        from fai_template_writer import fill_fai_template_pages
        from default_fai_template import create_neutral_fai_template
    except ImportError as exc:
        raise ValueError('Bundled EZ FAIR engine is required for native FAI export') from exc
    rows, excluded = native_rows(result)
    if not rows:
        raise ValueError('Drawing contains no explicit inspection characteristics')
    characteristics = [Characteristic(**row) for row in rows]
    from .drawing_vector_export import drawing_pdf
    raw = drawing_pdf(result)
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        source = root/'drawing.pdf'
        source.write_bytes(raw)
        template = create_neutral_fai_template(root/'template.xlsx')
        ballooned = add_pdf_balloons(source,characteristics,root/'drawing_BALLOONED.pdf')
        books = fill_fai_template_pages(template,characteristics,root/'drawing_FAI.xlsx')
        if len(books)!=1:
            raise ValueError('Unexpected native FAI workbook count')
        # Preserve all six supported drawing decimals in the native FAI form.
        # The bundled neutral template displays only four by default.
        from openpyxl import load_workbook
        book = load_workbook(books[0])
        try:
            for i, row in enumerate(rows):
                if row['type'] not in ('LINEAR','DIAMETER','RADIUS','ANGULAR'):
                    continue
                tab, offset = divmod(i,25)
                sheet = book['FAI FORM' if tab == 0 else f'FAI FORM {tab+1}']
                nominal = row['metadata']['nominal_text']
                precision = len(nominal.partition('.')[2])
                fmt = '0'+('.'+'0'*precision if precision else '')
                # Build exact decimal offsets from the displayed requirements,
                # rather than the upstream writer's binary float subtraction.
                # Preserve formulas and numeric cells for inspection evaluation.
                n = Decimal(nominal)
                lower = n - Decimal(row['metadata']['lower_text'])
                upper = Decimal(row['metadata']['upper_text']) - n
                index = 24 + offset
                if row['type'] == 'ANGULAR':
                    sheet[f'D{index}'] = float(n)
                    sheet[f'F{index}'] = 'ANGULAR'
                    fmt += '"°"'
                sheet[f'C{index}'] = f'=D{index}-{lower.normalize():f}'
                sheet[f'E{index}'] = f'=D{index}+{upper.normalize():f}'
                for col in ('C','D','E'):
                    sheet[f'{col}{index}'].number_format = fmt
            book.save(books[0])
        finally:
            book.close()
        units = {row['metadata']['units'] for row in rows}
        receipt = {'schema':'ezcad-native-fai-v1','source_sha256':hashlib.sha256(raw).hexdigest(),
                   'units':next(iter(units)) if len(units)==1 else 'mixed','fair_engine':engine,'title_block':title_metadata(result['title_block']),
                   'rows':rows,'excluded':excluded,
                   'projection_angle':result.get('projection_angle','third'),
                   'status':'drawing requirements only; inspection actuals not generated'}
        output = io.BytesIO()
        with zipfile.ZipFile(output,'w',zipfile.ZIP_DEFLATED) as archive:
            archive.write(source,source.name)
            archive.write(ballooned,'drawing_BALLOONED.pdf')
            archive.write(books[0],'drawing_FAI.xlsx')
            archive.writestr('review.json',json.dumps(receipt,ensure_ascii=False,allow_nan=False,indent=2))
        return output.getvalue()
