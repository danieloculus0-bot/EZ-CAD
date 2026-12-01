"""EZ-CAD geometry engine. All model dimensions are in millimetres."""
import math
import cadquery as cq
from cadquery import exporters

PLANES = {'XY': 'XY', 'XZ': 'XZ', 'YZ': 'YZ'}
SELECTORS = {'all': None, 'vertical': '|Z', 'top': '>Z', 'bottom': '<Z', 'x': '|X', 'y': '|Y'}

def number(x):
    v = float(x)
    if not math.isfinite(v) or abs(v) > 1e6:
        raise ValueError('Dimension must be finite and within ±1,000,000 mm')
    return v

def positive(x):
    v = number(x)
    if v <= 0:
        raise ValueError('Dimension must be greater than zero')
    return v

def profile(s):
    wp = cq.Workplane(PLANES[s.get('plane', 'XY')]).workplane(offset=number(s.get('offset', 0)))
    kind = s['kind']
    if kind == 'rectangle':
        return wp.center(number(s['x']), number(s['y'])).rect(positive(s['w']), positive(s['h']))
    if kind == 'circle':
        return wp.center(number(s['x']), number(s['y'])).circle(positive(s['r']))
    if kind == 'polygon':
        points = [(number(p[0]), number(p[1])) for p in s['points']]
        if not 3 <= len(points) <= 500:
            raise ValueError('Closed profile requires 3–500 points')
        return wp.polyline(points).close()
    raise ValueError('Unsupported profile type')

def sweep_profile(wp, f):
    """Sweep along points in the sketch's local XYZ frame."""
    pts = f['path']
    if not isinstance(pts, list) or not 2 <= len(pts) <= 200:
        raise ValueError('Sweep path requires 2–200 points')
    if any(not isinstance(p, list) or len(p) != 3 for p in pts):
        raise ValueError('Sweep path requires XYZ triples')
    pts = [tuple(number(v) for v in p) for p in pts]
    if pts[0] != (0, 0, 0):
        raise ValueError('Sweep path must start at [0,0,0]')
    if pts[1][0] != 0 or pts[1][1] != 0 or pts[1][2] == 0:
        raise ValueError('Initial sweep segment must follow sketch normal')
    if any(a == b for a, b in zip(pts, pts[1:])):
        raise ValueError('Sweep path contains repeated consecutive points')
    if pts[0] == pts[-1]:
        raise ValueError('Closed sweep paths are not supported yet')
    transition = f.get('transition', 'right')
    if transition not in ('right', 'round'):
        raise ValueError('Unsupported sweep corner transition')
    wire = cq.Wire.makePolygon([wp.plane.toWorldCoords(p) for p in pts], close=False)
    return wp.sweep(wire, makeSolid=True, combine=False, transition=transition).val()

def rebuild(model):
    if model.get('version') != 1:
        raise ValueError('Unsupported document version')
    features = model.get('features', [])
    if len(features) > 200:
        raise ValueError('Maximum 200 features in this prototype')
    sketches = {}
    shape = None
    used = set()
    for i, f in enumerate(features):
        try:
            fid = f['id']
            if fid in used:
                raise ValueError('Duplicate feature ID')
            used.add(fid)
            if f.get('suppressed'):
                continue
            t = f['type']
            if t == 'sketch':
                profile(f)
                sketches[fid] = f
                continue
            if t in ('extrude', 'revolve', 'sweep'):
                wp = profile(sketches[f['sketch']])
                if t == 'extrude':
                    d = number(f['distance'])
                    if d == 0:
                        raise ValueError('Extrusion distance cannot be zero')
                    solid = wp.extrude(d, combine=False).val()
                elif t == 'sweep':
                    solid = sweep_profile(wp, f)
                else:
                    angle = positive(f['angle'])
                    if angle > 360:
                        raise ValueError('Revolution angle cannot exceed 360°')
                    s = sketches[f['sketch']]
                    if s['kind'] in ('rectangle', 'circle'):
                        wp = wp.center(-number(s['x']), -number(s['y']))
                    solid = wp.revolve(angle, (0, 0), (0, 1), combine=False).val()
                op = f.get('operation', 'join')
                if op == 'cut':
                    if shape is None:
                        raise ValueError('Cut requires an existing solid')
                    result = shape.cut(solid).clean()
                    if abs(result.Volume() - shape.Volume()) < 1e-9:
                        raise ValueError('Cut does not intersect the existing solid')
                    shape = result
                elif op == 'join':
                    shape = solid if shape is None else shape.fuse(solid).clean()
                else:
                    raise ValueError('Unsupported boolean operation')
            elif t in ('fillet', 'chamfer', 'shell'):
                if shape is None:
                    raise ValueError('Feature requires a solid')
                wp = cq.Workplane('XY').newObject([shape])
                if t == 'shell':
                    side = f.get('side', 'top')
                    if side not in ('top', 'bottom'):
                        raise ValueError('Shell opening must be top or bottom')
                    shape = wp.faces(SELECTORS[side]).shell(-positive(f['size'])).val()
                else:
                    sel = SELECTORS[f.get('edges', 'all')]
                    edges = wp.edges(sel) if sel else wp.edges()
                    if not edges.size():
                        raise ValueError('No edges match selector')
                    shape = getattr(edges, t)(positive(f['size'])).val()
            else:
                raise ValueError('Unsupported feature type')
            if not shape.isValid() or not shape.Solids() or shape.Volume() <= 1e-9:
                raise ValueError('Operation did not produce a valid positive-volume solid')
        except Exception as exc:
            raise ValueError(f"Feature {i+1} ({f.get('name', f.get('type', '?'))}): {exc}") from exc
    return shape

def preview(model):
    shape = rebuild(model)
    if shape is None:
        return {'vertices': [], 'triangles': [], 'edges': [], 'properties': None}
    bb = shape.BoundingBox()
    verts, faces = shape.tessellate(0.12, 0.15)
    edges = []
    for e in shape.Edges():
        pts, _ = e.sample(2 if e.geomType() == 'LINE' else 36)
        edges.append([list(p.toTuple()) for p in pts])
    return {'vertices': [list(v.toTuple()) for v in verts], 'triangles': [list(t) for t in faces], 'edges': edges,
            'properties': {'volume': shape.Volume(), 'area': shape.Area(), 'solids': len(shape.Solids()),
                           'bounds': [bb.xlen, bb.ylen, bb.zlen], 'center': list(bb.center.toTuple())}}

def export_model(model, path, fmt, sketch_id=None, view='iso'):
    if fmt == 'DXF':
        s = next((f for f in model['features'] if f['id'] == sketch_id and f['type'] == 'sketch' and not f.get('suppressed')), None)
        if s is None:
            raise ValueError('Select a sketch for DXF export')
        wp = profile({**s, 'plane': 'XY', 'offset': 0})
        exporters.export(wp, str(path), exportType='DXF')
        return
    shape = rebuild(model)
    if shape is None:
        raise ValueError('No solid to export')
    if fmt == 'SVG':
        directions = {'iso': (1,-1,1), 'front': (0,-1,0), 'top': (0,0,1), 'right': (1,0,0)}
        exporters.export(shape, str(path), exportType='SVG', opt={'projectionDir': directions[view], 'showHidden': False, 'showAxes': False})
    elif fmt in ('STEP', 'STL'):
        exporters.export(shape, str(path), exportType=fmt)
    else:
        raise ValueError('Unsupported export format')
