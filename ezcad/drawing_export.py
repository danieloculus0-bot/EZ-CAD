"""Explicit, stateless drawing export contract."""
from .drawing_sheet import assembly_sheet
from .drawing_inspection import inspection_csv
from .drawing_bom import assembly_bom, bom_csv

def execute(data):
    fmt = data.get('format')
    if fmt == 'HOLE_DIMENSION_REFERENCES':
        from .drawing_hole_references import references
        return references(data['model'])
    if fmt not in ('ANSI_A_SVG', 'ANSI_B_SVG', 'ANSI_A_PDF', 'ANSI_B_PDF', 'ANSI_A_DXF', 'ANSI_B_DXF', 'BOM_CSV', 'INSPECTION_CSV', 'DRAWING_PREVIEW', 'FAIR_NATIVE_ZIP'):
        raise ValueError('Unsupported drawing format')
    options = data.get('drawing', {})
    if not isinstance(options, dict) or set(options) - {'item_ledger', 'scale', 'title', 'revision', 'sheet', 'title_block', 'dimensions', 'annotations', 'display_mode', 'section', 'detail', 'break_view', 'hole_dimensions', 'hole_locations', 'point_dimensions', 'view_offsets', 'view_alignment', 'balloon_positions', 'auxiliary_views', 'drawing_sketch'}:
        raise ValueError('Invalid drawing options')
    options = dict(options)
    if 'diagnose_hole_specs' in data:
        if fmt!='DRAWING_PREVIEW' or options.get('hole_dimensions') or options.get('hole_locations'):
            raise ValueError('Hole diagnostics require a preview without rendered hole dimensions')
        options['diagnose_hole_specs']=data['diagnose_hole_specs']
    if 'diagnose_points' in data:
        if fmt!='DRAWING_PREVIEW' or options.get('point_dimensions'):
            raise ValueError('Reference diagnostics require a preview without rendered point dimensions')
        options['diagnose_points']=data['diagnose_points']
    if options.get('display_mode', 'visible') not in ('visible', 'hidden', 'wireframe'):
        raise ValueError('Unsupported drawing display mode')
    if fmt.startswith('ANSI_'):
        sheet = fmt[5]
        if 'sheet' in options and options['sheet'] != sheet:
            raise ValueError('Export format does not match sheet size')
        options['sheet'] = sheet
    if fmt == 'BOM_CSV' and any(f.get('type') == 'component' and not f.get('suppressed')
                                for f in data['model'].get('features', [])):
        # Parts lists are independent of graphical sheet capacity and annotations.
        bom = assembly_bom(data['model'], options.get('item_ledger'), include_anchors=False)
        return bom_csv(bom['rows']).encode('utf-8'), 'text/csv; charset=utf-8', 'assembly-bom.csv'
    result = assembly_sheet(data['model'], prior_items=options.get('item_ledger'),
                            **{k:v for k,v in options.items() if k != 'item_ledger'})
    if fmt == 'DRAWING_PREVIEW':
        return result
    if fmt in ('ANSI_A_SVG','ANSI_B_SVG'):
        return result['svg'].encode('utf-8'), 'image/svg+xml', f'drawing-ansi-{fmt[5].lower()}.svg'
    if fmt.endswith('_PDF'):
        from .drawing_vector_export import drawing_pdf
        return drawing_pdf(result), 'application/pdf', f'drawing-ansi-{fmt[5].lower()}.pdf'
    if fmt.endswith('_DXF'):
        from .drawing_vector_export import drawing_dxf
        return drawing_dxf(result), 'application/dxf', f'drawing-ansi-{fmt[5].lower()}.dxf'
    if fmt == 'FAIR_NATIVE_ZIP':
        from .drawing_fair import export_native_fai
        return export_native_fai(result), 'application/zip', 'drawing-FAI.zip'
    if fmt == 'INSPECTION_CSV':
        return inspection_csv(result['dimensions'], result['annotations']).encode('utf-8'), 'text/csv; charset=utf-8', 'drawing-inspection.csv'
    return result['csv'].encode('utf-8'), 'text/csv; charset=utf-8', 'assembly-bom.csv'
