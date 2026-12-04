"""EZ-CAD geometry engine. All model dimensions are in millimetres."""
import math
import cadquery as cq
from cadquery import exporters
from .advanced import path_points, path_wire, loft_solid
from .drafting import constrained_polygon, drawing_sheet
from .modeling import hole_tool, copies, combine, reference, resolve, sheet_solid, sheet_flat, component_solid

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
    if kind in ('ellipse', 'slot'):
        wp = wp.center(number(s['x']), number(s['y']))
        a, b = positive(s['w']), positive(s['h'])
        angle = number(s.get('rotation', 0))
        if kind == 'ellipse':
            return wp.ellipse(a/2, b/2, angle)
        if a <= b:
            raise ValueError('Slot length must exceed width')
        return wp.slot2D(a, b, angle)
    if kind == 'polygon':
        points = [(number(p[0]), number(p[1])) for p in s['points']]
        if not 3 <= len(points) <= 500:
            raise ValueError('Closed profile requires 3–500 points')
        points=constrained_polygon(points,s.get('constraints',[]))
        holes=s.get('holes',[])
        if not isinstance(holes,list) or len(holes)>30:raise ValueError('Maximum 30 inner loops')
        inner=[]
        for loop in holes:
            if not 3<=len(loop)<=500:raise ValueError('Inner loop requires 3–500 points')
            inner.append([(number(x),number(y)) for x,y in loop])
        from .sketch_validation import validate_polygon
        validate_polygon(points, inner)
        wp=wp.polyline(points).close()
        for loop in inner:
            wp=wp.polyline(loop).close()
        if s.get('curve_loops') is not None:
            from .contour_fit import fitted_profile
            fitted=fitted_profile(cq.Workplane(PLANES[s.get('plane','XY')]).workplane(offset=number(s.get('offset',0))),s,points,inner)
            if fitted is not None:return fitted
        return wp
    raise ValueError('Unsupported profile type')

def sweep_profile(wp, f):
    """Sweep along points in the sketch's local XYZ frame."""
    transition = f.get('transition', 'right')
    if transition not in ('right', 'round'):
        raise ValueError('Unsupported sweep corner transition')
    wire = path_wire(wp.plane, f)
    return wp.sweep(wire, makeSolid=True, combine=False, transition=transition).val()

def rebuild(model):
    from .parameters import resolve as resolve_parameters
    model, _ = resolve_parameters(model)
    from .sheetmetal import active as sheet_active, build as sheet_build
    if model.get('version')==1 and sheet_active(model):return sheet_build(model)
    if model.get('version') != 1:
        raise ValueError('Unsupported document version')
    features = model.get('features', [])
    if len(features) > 200:
        raise ValueError('Maximum 200 features in this prototype')
    if any(f.get("type")=="component" and not f.get("suppressed") for f in features):
        from .motion import Assembly
        return Assembly(model, rebuild).compound()
    from .datum import register_plane, linked_sketch
    planes = {}
    sketches = {}
    paths = {}
    shape = None
    used = set()
    tools = {}
    components = []
    for i, f in enumerate(features):
        try:
            fid = f['id']
            if fid in used:
                raise ValueError('Duplicate feature ID')
            used.add(fid)
            if f.get('suppressed'):
                continue
            t = f['type']
            if components and t != 'component':
                raise ValueError('Assembly supports component placement only')
            if t == 'mesh_body':raise ValueError('Use hybrid preview/export for mesh documents')
            if t == 'datum_plane':
                register_plane(f, planes)
                continue
            if t == 'sketch':
                sketch = linked_sketch(f, planes)
                profile(sketch)
                sketches[fid] = sketch
                continue
            if t == 'path':
                path_points(f)
                paths[fid] = f
                continue
            if t in ('extrude', 'revolve', 'sweep', 'loft'):
                if t != 'loft':
                    wp = profile(sketches[f['sketch']])
                if t == 'loft':
                    solid = loft_solid([sketches[k] for k in f['sections']], profile, f.get('ruled', False))
                elif t == 'extrude':
                    d = number(f['distance'])
                    if d == 0:
                        raise ValueError('Extrusion distance cannot be zero')
                    extent = f.get('extent', 'one_side')
                    taper = number(f.get('taper', 0))
                    if abs(taper) >= 90:
                        raise ValueError('Extrusion taper must be between -90 and 90 degrees')
                    if extent == 'symmetric':
                        if d < 0:
                            raise ValueError('Symmetric extrusion total distance must be positive')
                        solid = wp.extrude(d / 2, combine=False, both=True, taper=taper).val()
                    elif extent == 'one_side':
                        solid = wp.extrude(d, combine=False, taper=taper).val()
                    elif extent == 'two_sides':
                        if d < 0:
                            raise ValueError('Two-sided forward distance must be positive')
                        reverse = positive(f['reverse_distance'])
                        forward_solid = wp.extrude(d, combine=False, taper=taper).val()
                        backward_solid = profile(sketches[f['sketch']]).extrude(
                            -reverse, combine=False, taper=taper).val()
                        solid = forward_solid.fuse(backward_solid).clean()
                    else:
                        raise ValueError('Unsupported extrusion extent')
                elif t == 'sweep':
                    solid = sweep_profile(wp, {**f, **({k: paths[f['path_id']][k] for k in ('path', 'curve') if k in paths[f['path_id']]} if f.get('path_id') else {})})
                else:
                    angle = positive(f['angle'])
                    if angle > 360:
                        raise ValueError('Revolution angle cannot exceed 360°')
                    s = sketches[f['sketch']]
                    if s['kind'] in ('rectangle', 'circle', 'ellipse', 'slot'):
                        wp = wp.center(-number(s['x']), -number(s['y']))
                    solid = wp.revolve(angle, (0, 0), (0, 1), combine=False).val()
                op = f.get('operation', 'join')
                shape = combine(shape, solid, op)
                tools[fid] = (solid, op)
            elif t == 'gear':
                from .gears import gear_solid
                solid = gear_solid(f)
                shape = combine(shape, solid, 'join')
                tools[fid] = (solid, 'join')
            elif t == 'hole':
                solid = hole_tool(f)
                shape = combine(shape, solid, 'cut')
                tools[fid] = (solid, 'cut')
            elif t in ('linear_pattern','circular_pattern','mirror'):
                tool, op = tools[f['source']]
                if op == 'intersect':
                    raise ValueError('Intersection features cannot be patterned or mirrored yet')
                for solid in copies(f, tool):
                    shape = combine(shape, solid, op)
            elif t == 'sheet_metal':
                solid = sheet_solid(f)
                shape = combine(shape, solid, 'join')
                tools[fid] = (solid, 'join')
            elif t == 'component':
                if shape is not None and not components:
                    raise ValueError('Components belong in an assembly document')
                components.append(component_solid(f, rebuild))
                shape = cq.Compound.makeCompound(components)
            elif t == 'scale':
                if shape is None:
                    raise ValueError('Scale requires a solid')
                factor = positive(f['factor'])
                pivot = f.get('pivot', 'origin')
                if pivot not in ('origin', 'center'):
                    raise ValueError('Unknown scale pivot')
                center = shape.Center() if pivot == 'center' else cq.Vector(0, 0, 0)
                shape = shape.translate(-center).scale(factor).translate(center)
            elif t in ('fillet', 'chamfer', 'shell'):
                if shape is None:
                    raise ValueError('Feature requires a solid')
                wp = cq.Workplane('XY').newObject([shape])
                if t == 'shell':
                    side = f.get('side', 'top')
                    if side not in ('top', 'bottom'):
                        raise ValueError('Shell opening must be top or bottom')
                    faces = wp.newObject([resolve(shape.Faces(), f['face_ref'])]) if f.get('face_ref') else wp.faces(SELECTORS[side])
                    shape = faces.shell(-positive(f['size'])).val()
                else:
                    sel = SELECTORS[f.get('edges', 'all')]
                    edges = wp.newObject([resolve(shape.Edges(), r) for r in f['edge_refs']]) if f.get('edge_refs') else (wp.edges(sel) if sel else wp.edges())
                    if not edges.size():
                        raise ValueError('No edges match selector')
                    if t == 'chamfer' and f.get('chamfer_mode', 'equal') != 'equal':
                        if len(f.get('edge_refs') or []) != 1:
                            raise ValueError('Asymmetric chamfer requires one explicitly selected edge')
                        from .chamfer import asymmetric_chamfer
                        shape = asymmetric_chamfer(shape, edges.val(), f, resolve)
                    else:
                        shape = getattr(edges, t)(positive(f['size'])).val()
            else:
                raise ValueError('Unsupported feature type')
            if not shape.isValid() or not shape.Solids() or shape.Volume() <= 1e-9:
                raise ValueError('Operation did not produce a valid positive-volume solid')
        except Exception as exc:
            raise ValueError(f"Feature {i+1} ({f.get('name', f.get('type', '?'))}): {exc}") from exc
    return shape

def preview(model, before_feature=None, timeline_count=None):
    from .parameters import resolve as resolve_parameters
    model, _ = resolve_parameters(model)
    if timeline_count is not None:
        if before_feature is not None:
            raise ValueError('Choose one history preview mode')
        features = model.get('features', [])
        native_types = {'datum_plane', 'sketch', 'path', 'extrude', 'revolve', 'sweep', 'loft',
                        'gear', 'hole', 'linear_pattern', 'circular_pattern',
                        'mirror', 'scale', 'fillet', 'chamfer', 'shell'}
        if any(f.get('type') not in native_types for f in features):
            raise ValueError('Timeline preview currently supports native solid part history')
        if type(timeline_count) is not int or not 0 <= timeline_count <= len(features):
            raise ValueError('Invalid timeline position')
        model = {**model, 'features': features[:timeline_count]}
    if before_feature is not None:
        # Resolve the complete parameter graph before slicing feature history:
        # an earlier dimension may depend on a later named dimension.
        ids = [i for i, f in enumerate(model.get('features', []))
               if f['id'] == before_feature and f['type'] in ('fillet', 'chamfer', 'shell')]
        if len(ids) != 1:
            raise ValueError('Unknown edge or face treatment feature')
        model = {**model, 'features': model['features'][:ids[0]]}
    from .hybrid import active, preview as hybrid_preview
    if active(model):return hybrid_preview(model)
    from .sheetmetal import active as sheet_active, build as sheet_build, info as sheet_info
    sheet=sheet_active(model)
    shape = rebuild(model)
    if model.get('sheet_flat_view'):
        if sheet:shape=sheet_build(model,True)
        elif len([f for f in model['features'] if not f.get('suppressed')])==1 and any(f['type']=='sheet_metal' and not f.get('suppressed') for f in model['features']):
            f=next(f for f in model['features'] if f['type']=='sheet_metal' and not f.get('suppressed'));shape=sheet_flat(f).extrude(float(f['thickness'])).val()
        else:raise ValueError('Flat pattern requires a native sheet metal document')
    from .datum import plane_receipts
    datums = plane_receipts(model.get('features', []))
    if shape is None:
        return {'vertices': [], 'triangles': [], 'edges': [], 'properties': None, 'datums': datums}
    bb = shape.BoundingBox()
    verts, faces = shape.tessellate(0.12, 0.15)
    edges = []
    edge_refs = []
    face_meshes = []
    for face in shape.Faces():
        v,t = face.tessellate(0.12, 0.15)
        face_meshes.append({'vertices':[list(p.toTuple()) for p in v], 'triangles':[list(i) for i in t], 'ref':reference(face)})
    for e in shape.Edges():
        edge_refs.append(reference(e))
        pts, _ = e.sample(2 if e.geomType() == 'LINE' else 36)
        edges.append([list(p.toTuple()) for p in pts])
    return {'datums': datums,'sheet':sheet_info(model) if sheet else None,'sheet_flat_view':bool(model.get('sheet_flat_view')), 'vertices': [list(v.toTuple()) for v in verts], 'triangles': [list(t) for t in faces], 'edges': edges, 'edge_refs': edge_refs, 'face_meshes': face_meshes,
            'properties': {'volume': shape.Volume(), 'area': shape.Area(), 'solids': len(shape.Solids()),
                           'bounds': [bb.xlen, bb.ylen, bb.zlen], 'center': list(bb.center.toTuple())}}

def export_model(model, path, fmt, sketch_id=None, view='iso'):
    from .parameters import resolve as resolve_parameters
    model, _ = resolve_parameters(model)
    from .hybrid import active, export as hybrid_export
    if active(model) and fmt!='DXF':return hybrid_export(model,path,fmt)
    if fmt in ('FLAT_DXF','FLAT_DXF_BENDS'):
        from .sheetmetal import active as sheet_active, export_flat
        if sheet_active(model):
            rebuild(model)
            return export_flat(model,path,fmt=='FLAT_DXF_BENDS')
        if fmt=='FLAT_DXF_BENDS':raise ValueError('Bend lines require a native sheet metal Face')
        f = next((f for f in model['features'] if f['type']=='sheet_metal' and not f.get('suppressed')),None)
        if f is None or len([x for x in model['features'] if not x.get('suppressed')]) != 1:
            raise ValueError('Flat export supports a single unmodified sheet metal feature')
        exporters.export(sheet_flat(f),str(path),exportType='DXF')
        return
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
    if fmt == 'SHEET_SVG':
        from pathlib import Path
        Path(path).write_text(drawing_sheet(shape), encoding='utf-8')
    elif fmt == 'SVG':
        directions = {'iso': (1,-1,1), 'front': (0,-1,0), 'top': (0,0,1), 'right': (1,0,0)}
        exporters.export(shape, str(path), exportType='SVG', opt={'projectionDir': directions[view], 'showHidden': False, 'showAxes': False})
    elif fmt in ('STEP', 'STL'):
        exporters.export(shape, str(path), exportType=fmt)
    else:
        raise ValueError('Unsupported export format')
