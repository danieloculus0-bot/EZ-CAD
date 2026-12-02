"""Explicit, stateless drawing export contract."""
from .drawing_sheet import assembly_sheet

def execute(data):
    fmt = data.get('format')
    if fmt not in ('ANSI_B_SVG', 'BOM_CSV', 'DRAWING_PREVIEW'):
        raise ValueError('Unsupported drawing format')
    options = data.get('drawing', {})
    if not isinstance(options, dict) or set(options) - {'item_ledger', 'scale', 'title', 'revision'}:
        raise ValueError('Invalid drawing options')
    result = assembly_sheet(data['model'], prior_items=options.get('item_ledger'),
                            **{k:v for k,v in options.items() if k != 'item_ledger'})
    if fmt == 'DRAWING_PREVIEW':
        return result
    if fmt == 'ANSI_B_SVG':
        return result['svg'].encode('utf-8'), 'image/svg+xml', 'assembly-ansi-b.svg'
    return result['csv'].encode('utf-8'), 'text/csv; charset=utf-8', 'assembly-bom.csv'
