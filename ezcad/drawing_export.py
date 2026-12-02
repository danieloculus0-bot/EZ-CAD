"""Explicit, stateless drawing export contract."""
from .drawing_sheet import assembly_sheet
from .drawing_inspection import inspection_csv

def execute(data):
    fmt = data.get('format')
    if fmt not in ('ANSI_A_SVG', 'ANSI_B_SVG', 'BOM_CSV', 'INSPECTION_CSV', 'DRAWING_PREVIEW'):
        raise ValueError('Unsupported drawing format')
    options = data.get('drawing', {})
    if not isinstance(options, dict) or set(options) - {'item_ledger', 'scale', 'title', 'revision', 'sheet', 'title_block', 'dimensions', 'annotations'}:
        raise ValueError('Invalid drawing options')
    options = dict(options)
    if fmt in ('ANSI_A_SVG','ANSI_B_SVG'):
        sheet = fmt[5]
        if 'sheet' in options and options['sheet'] != sheet:
            raise ValueError('Export format does not match sheet size')
        options['sheet'] = sheet
    result = assembly_sheet(data['model'], prior_items=options.get('item_ledger'),
                            **{k:v for k,v in options.items() if k != 'item_ledger'})
    if fmt == 'DRAWING_PREVIEW':
        return result
    if fmt in ('ANSI_A_SVG','ANSI_B_SVG'):
        return result['svg'].encode('utf-8'), 'image/svg+xml', f'drawing-ansi-{fmt[5].lower()}.svg'
    if fmt == 'INSPECTION_CSV':
        return inspection_csv(result['dimensions'], result['annotations']).encode('utf-8'), 'text/csv; charset=utf-8', 'drawing-inspection.csv'
    return result['csv'].encode('utf-8'), 'text/csv; charset=utf-8', 'assembly-bom.csv'
