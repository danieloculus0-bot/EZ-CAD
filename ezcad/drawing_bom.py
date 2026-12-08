"""Assembly parts lists and geometry-linked balloon anchors (model mm).

The item ledger belongs to an explicitly saved drawing, never global state.
Absent an explicit part number, each occurrence is a distinct BOM item.
"""
import csv
import hashlib
import io
import json
import math


def _digest(document):
    return hashlib.sha256(json.dumps(document, sort_keys=True, separators=(',', ':'),
                                     allow_nan=False).encode()).hexdigest()


def _anchor(shape, fid):
    points = [tuple(v.Center().toTuple()) for v in shape.Vertices()]
    if not points:
        points = [tuple(e.positionAt(t).toTuple())
                  for e in shape.Edges() for t in (0.0, .25, .5, .75)]
    if not points:
        for face in shape.Faces():
            vertices, _ = face.tessellate(.1)
            points.extend(tuple(v.toTuple()) for v in vertices)
    if not points or any(len(p) != 3 or not all(map(math.isfinite, p)) for p in points):
        raise ValueError('No valid geometry anchor for ' + fid)
    return min(points, key=lambda p: (p[1], -p[2], p[0]))


def build_bom(model, posed_shapes, prior_items=None, *, include_anchors=True):
    """Return rows, retained item ledger and one actual geometry point per occurrence.

    posed_shapes must be Assembly.pose() output in the current world frame.
    Deleted/suppressed item numbers are retained; never renumber on reorder.
    Explicit equal part numbers group only identical native documents.
    """
    if model.get('version') != 1:
        raise ValueError('Unsupported document version')
    if prior_items is not None and not isinstance(prior_items, dict):
        raise ValueError('Invalid drawing item ledger')
    ledger = dict(prior_items or {})
    if any(not isinstance(k, str) or not k or type(v) is not int or v < 1
           for k, v in ledger.items()) or len(set(ledger.values())) != len(ledger):
        raise ValueError('Invalid drawing item ledger')
    from .component_pattern import expand
    features = expand(model).get('features', [])
    ids = [f['id'] for f in features]
    if any(not isinstance(i, str) or not i for i in ids) or len(set(ids)) != len(ids):
        raise ValueError('Invalid or duplicate component ID')
    active = [f for f in features if not f.get('suppressed')]
    if not active or any(f['type'] != 'component' for f in active):
        raise ValueError('Parts list requires an assembly')
    if set(posed_shapes) != {f['id'] for f in active}:
        raise ValueError('Assembly pose does not match active components')
    groups = {}
    # The lowest active occurrence ID supplies the grouped description.
    # Assembly tree order must not change the exported parts list.
    for f in sorted(active, key=lambda feature: feature['id']):
        fid = f['id']
        part = f.get('part_number', '')
        if not isinstance(part, str):
            raise ValueError('Part number must be text')
        part = part.strip()
        key = 'part:' + part if part else 'component:' + f.get('pattern_source',fid)
        digest = _digest(f['document'])
        if key not in groups:
            groups[key] = {'part_number': part, 'description': f.get('name') or fid,
                           'component_ids': [], 'document_sha256': digest}
        row = groups[key]
        if row['document_sha256'] != digest:
            raise ValueError('Conflicting documents for part number ' + part)
        row['component_ids'].append(fid)
    next_item = max(ledger.values(), default=0) + 1
    for key in sorted(groups):
        if key not in ledger:
            ledger[key] = next_item
            next_item += 1
    rows, anchors = [], []
    for key, row in sorted(groups.items(), key=lambda pair: ledger[pair[0]]):
        item = ledger[key]
        row['component_ids'].sort()
        rows.append(dict(row, item=item, quantity=len(row['component_ids'])))
        for fid in row['component_ids'] if include_anchors else []:
            shape = posed_shapes[fid]
            point = _anchor(shape, fid)
            anchors.append({'component_id': fid, 'item': item, 'point_mm': list(point)})
    return {'rows': rows, 'item_ledger': ledger, 'anchors': anchors}


def assembly_bom(model, prior_items=None, *, include_anchors=True):
    """Resolve actual native assembly geometry, including current joint poses."""
    from .kernel import rebuild
    from .motion import Assembly
    from .parameters import resolve
    if model.get('closed_loop') is not None:
        from .closed_loop import refresh_loop
        model=refresh_loop(model)
    if model.get('assembly_mates'):
        from .persistent_mates import refresh_mates
        model=refresh_mates(model)
    if model.get('hardware_mates'):
        from .hardware import refresh_hardware
        model=refresh_hardware(model)
    resolved, _ = resolve(model)
    return build_bom(model, Assembly(resolved, rebuild).pose(), prior_items, include_anchors=include_anchors)


def bom_csv(rows):
    """Spreadsheet-safe CSV; quantity/item remain numeric, text stays text."""
    def safe(value):
        value = str(value)
        return "'" + value if value.lstrip().startswith(('=', '+', '-', '@')) or value.startswith(('\t', '\r', '\n')) else value
    stream = io.StringIO(newline='')
    writer = csv.writer(stream, lineterminator='\r\n')
    writer.writerow(['ITEM', 'PART NUMBER', 'DESCRIPTION', 'QTY'])
    for row in rows:
        writer.writerow([row['item'], safe(row['part_number']), safe(row['description']), row['quantity']])
    return stream.getvalue()
