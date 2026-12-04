"""EZ-CAD geometry engine. All model dimensions are in millimetres."""
import math
import cadquery as cq
from cadquery import exporters
from .advanced import path_points, path_wire, loft_solid
from .drafting import constrained_polygon, drawing_sheet
from .modeling import hole_tool, copies, combine, reference, resolve, sheet_solid, sheet_flat, component_solid

from .topology import prism_context, persistent_reference, resolve_persistent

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
    if kind == 'spline':
        from .sketch_spline import spline_profile
        return spline_profile(wp,s.get('spline_poles'))
    if kind == 'regions':
        raise ValueError('Multiple regions require explicit Extrude profile selection')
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

def materialize_constrained_regions(sketch):
    """Re-evaluate persistent constraints before using cached region geometry."""
    if not sketch.get('region_constraints') and not sketch.get('region_patterns'):
        return sketch
    from .entity_constraints import solve_entities
    from .region_arrangement import detect_regions
    entities=sketch['region_entities']
    if sketch.get('region_constraints'):
        entities, report = solve_entities(entities, sketch['region_constraints'], projected=sketch.get('region_projected_entities') if sketch.get('region_edge_source') else None)
    from .sketch_patterns import expand_patterns
    expanded=expand_patterns(entities,sketch.get('region_patterns',[]))
    if any(isinstance(e,dict) for e in expanded):
        from .curved_arrangement import detect_curved_regions
        rows=detect_curved_regions(expanded)
    else:
        rows=detect_regions(expanded)
    from .region_identity import retain_line_region_ids
    rows=retain_line_region_ids(sketch.get('region_materialized_entities',sketch['region_entities']),sketch['regions'],expanded,rows)
    return {**sketch,'region_entities':entities,'region_materialized_entities':expanded,'regions':rows,'region_partition':True}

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
    sketches = {}
    paths = {}
    projection_sources={f.get('region_edge_source') for f in features if f.get('region_edge_source') and not f.get('suppressed')}
    projection_states={}
    def dependency(mapping, key, kind):
        if not isinstance(key, str) or key not in mapping:
            raise ValueError(f"{kind} reference {key!r} must identify an earlier active feature; restore or reselect it")
        return mapping[key]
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
            if t == 'sketch':
                if f.get('region_edge_source'):
                    from .solid_edge_projection import materialize_edge_projection
                    if f.get('region_projection_source'):raise ValueError('Choose only one linked projection source')
                    source_shape,prefix=dependency(projection_states,f['region_edge_source'],'Projected solid')
                    f=materialize_edge_projection(source_shape,prefix,f)
                if f.get('kind') == 'regions':
                    from .regions import validate_regions
                    if f.get('region_projection_source'):
                        from .sketch_projection import project_profile
                        f=project_profile(dependency(sketches,f['region_projection_source'],'Projected sketch'),f)
                    elif f.get('region_edge_mode')!='profile':
                        f=materialize_constrained_regions(f)
                    validate_regions(f)
                    if f.get('plane','XY') not in PLANES:
                        raise ValueError('Invalid sketch plane')
                    number(f.get('offset',0))
                else:
                    profile(f)
                sketches[fid] = f
                continue
            if t == 'path':
                path_points(f)
                paths[fid] = f
                continue
            if t in ('extrude', 'revolve', 'sweep', 'loft'):
                if t != 'loft':
                    source_sketch = dependency(sketches, f.get('sketch'), 'Sketch')
                    if t != 'extrude' or source_sketch.get('kind') != 'regions':
                        if f.get('region_ids') is not None:
                            raise ValueError('Selected regions require a multi-region sketch; reselect profiles')
                        wp = profile(source_sketch)
                if t == 'loft':
                    solid = loft_solid([dependency(sketches, k, 'Loft section') for k in f['sections']], profile, f.get('ruled', False))
                elif t == 'extrude':
                    d = number(f['distance'])
                    if d == 0:
                        raise ValueError('Extrusion distance cannot be zero')
                    if source_sketch.get('kind') == 'regions':
                        from .regions import extrude_regions
                        solid = extrude_regions(source_sketch, f.get('region_ids'), d)
                    else:
                        solid = wp.extrude(d, combine=False).val()
                elif t == 'sweep':
                    path = dependency(paths, f['path_id'], 'Sweep path') if f.get('path_id') else {}
                    solid = sweep_profile(wp, {**f, **{k: path[k] for k in ('path', 'curve') if k in path}})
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
            elif t == 'faceted_brep':
                from .hybrid_conversion import build as convert_mesh
                solid, _ = convert_mesh(f)
                shape = combine(shape, solid, 'join')
                tools[fid] = (solid, 'join')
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
                tool, op = dependency(tools, f.get('source'), 'Pattern or mirror source')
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
                context = prism_context(features[:i], shape)
                wp = cq.Workplane('XY').newObject([shape])
                if t == 'shell':
                    side = f.get('side', 'top')
                    if side not in ('top', 'bottom'):
                        raise ValueError('Shell opening must be top or bottom')
                    faces = wp.newObject([resolve_persistent(shape.Faces(), f['face_ref'], context)]) if f.get('face_ref') else wp.faces(SELECTORS[side])
                    shape = faces.shell(-positive(f['size'])).val()
                else:
                    sel = SELECTORS[f.get('edges', 'all')]
                    edges = wp.newObject([resolve_persistent(shape.Edges(), r, context) for r in f['edge_refs']]) if f.get('edge_refs') else (wp.edges(sel) if sel else wp.edges())
                    if not edges.size():
                        raise ValueError('No edges match selector')
                    shape = getattr(edges, t)(positive(f['size'])).val()
            else:
                raise ValueError('Unsupported feature type')
            if not shape.isValid() or not shape.Solids() or shape.Volume() <= 1e-9:
                raise ValueError('Operation did not produce a valid positive-volume solid')
            if fid in projection_sources:projection_states[fid]=(shape,features[:i+1])
        except Exception as exc:
            raise ValueError(f"Feature {i+1} ({f.get('name', f.get('type', '?'))}): {exc}") from exc
    return shape

def history_prefix(model, feature_id):
    """Return an unsuppressed-history slice of an already resolved native part.
    
    No document flags or suppression states are changed.
    """
    features = model.get('features', [])
    unsupported = {'component', 'mesh_body', 'sheet_face', 'sheet_flange',
                   'sheet_tab', 'sheet_slot', 'sheet_cut', 'sheet_hole', 'sheet_metal'}
    if model.get('sheet_flat_view') or any(f.get('type') in unsupported for f in features):
        raise ValueError('History preview requires a native solid part')
    ids = [i for i, f in enumerate(features) if f['id'] == feature_id]
    if len(ids) != 1:
        raise ValueError('Unknown or ambiguous history marker')
    return {**model, 'features': features[:ids[0]]}

def preview(model, before_feature=None, history_before=None):
    from .parameters import resolve as resolve_parameters
    model, _ = resolve_parameters(model)
    if history_before is not None:
        if before_feature is not None:
            raise ValueError('Choose only one history preview position')
        model = history_prefix(model, history_before)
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
    if shape is None:
        return {'vertices': [], 'triangles': [], 'edges': [], 'properties': None}
    conversions = []
    for f in model.get('features', []):
        if f.get('type') == 'faceted_brep' and not f.get('suppressed'):
            from .hybrid_conversion import build as convert_mesh
            _, receipt = convert_mesh(f)
            conversions.append({'id': f['id'], **receipt})
    bb = shape.BoundingBox()
    context = prism_context(model.get('features', []), shape) if not model.get('sheet_flat_view') else None
    verts, faces = shape.tessellate(0.12, 0.15)
    edges = []
    edge_refs = []
    face_meshes = []
    for face in shape.Faces():
        v,t = face.tessellate(0.12, 0.15)
        face_meshes.append({'vertices':[list(p.toTuple()) for p in v], 'triangles':[list(i) for i in t], 'ref':persistent_reference(face, context)})
    for e in shape.Edges():
        edge_refs.append(persistent_reference(e, context))
        pts, _ = e.sample(2 if e.geomType() == 'LINE' else 36)
        edges.append([list(p.toTuple()) for p in pts])
    return {'conversions':conversions,'sheet':sheet_info(model) if sheet else None,'sheet_flat_view':bool(model.get('sheet_flat_view')), 'vertices': [list(v.toTuple()) for v in verts], 'triangles': [list(t) for t in faces], 'edges': edges, 'edge_refs': edge_refs, 'face_meshes': face_meshes,
            'properties': {'volume': shape.Volume(), 'area': shape.Area(), 'solids': len(shape.Solids()),
                           'bounds': [bb.xlen, bb.ylen, bb.zlen], 'center': list(bb.center.toTuple())}}

def export_model(model, path, fmt, sketch_id=None, view='iso', body_id=None):
    from .parameters import resolve as resolve_parameters
    model, _ = resolve_parameters(model)
    if body_id is not None:
        from .hybrid_export_body import export_body
        return export_body(model, body_id, path, fmt)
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
