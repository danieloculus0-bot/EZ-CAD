"""EZ-CAD geometry engine. All model dimensions are in millimetres."""
import math
import hashlib
import json
from collections import OrderedDict
from threading import RLock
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

def sketch_workplane(s):
    from .datum import from_frame
    if s.get('_frame'):
        return cq.Workplane(from_frame(s['_frame']))
    plane=cq.Plane.named(PLANES[s.get('plane','XY')]).rotated((number(s.get('tilt_x',0)),number(s.get('tilt_y',0)),0))
    return cq.Workplane(plane).workplane(offset=number(s.get('offset',0)))

def profile(s):
    wp=sketch_workplane(s)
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
            fitted=fitted_profile(sketch_workplane(s),s,points,inner)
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

# Keep the first cache deliberately conservative. Assembly/surface/sheet/hybrid
# engines and imported geometry have their own dependencies and are not cached.
_CACHE_NATIVE_TYPES = frozenset({
    'sketch', 'path', 'datum_plane', 'datum_point', 'datum_axis',
    'extrude', 'revolve', 'sweep', 'loft', 'rib', 'web', 'emboss',
    'boundary_fill', 'split_body', 'press_pull', 'offset_face', 'body_boolean',
    'hole', 'linear_pattern', 'circular_pattern', 'mirror', 'move_copy',
    'scale', 'draft', 'fillet', 'chamfer', 'shell',
})
_REBUILD_CACHE_MAX = 32
_REBUILD_CACHE = OrderedDict()
_REBUILD_CACHE_LOCK = RLock()


def _rebuild_cache_key(model):
    """Return a content key only for self-contained, ordinary native parts."""
    if model.get('version') != 1 or any(model.get(k) for k in (
            'closed_loop', 'assembly_mates', 'hardware_mates', 'sheet_flat_view')):
        return None
    features = model.get('features', [])
    if not isinstance(features, list) or any(
            not isinstance(f, dict) or f.get('type') not in _CACHE_NATIVE_TYPES
            for f in features):
        return None
    try:
        payload = json.dumps(model, sort_keys=True, separators=(',', ':'),
                             allow_nan=False).encode('utf-8')
    except (ValueError, TypeError):
        return None
    return hashlib.sha256(payload).digest()


def clear_rebuild_cache():
    """Clear cached BREP snapshots (also used by cold benchmark tests)."""
    with _REBUILD_CACHE_LOCK:
        _REBUILD_CACHE.clear()


def _cached_rebuild(model, key):
    # Never return the cached OCCT object itself. Tessellation, placement and
    # other downstream consumers can mutate a Shape's wrapped geometry.
    with _REBUILD_CACHE_LOCK:
        if key in _REBUILD_CACHE:
            snapshot = _REBUILD_CACHE[key]
            _REBUILD_CACHE.move_to_end(key)
            return None if snapshot is None else snapshot.copy()
    shape = _rebuild_resolved(model)
    snapshot = None if shape is None else shape.copy()
    with _REBUILD_CACHE_LOCK:
        _REBUILD_CACHE[key] = snapshot
        _REBUILD_CACHE.move_to_end(key)
        while len(_REBUILD_CACHE) > _REBUILD_CACHE_MAX:
            _REBUILD_CACHE.popitem(last=False)
    return shape


def rebuild(model, projection_receipts=None, holes=None):
    """Regenerate the model. ``holes``, if a dict, receives each hole
    feature resolved to the concrete entry offset and depth actually cut."""
    from .parameters import resolve as resolve_parameters
    if model.get('closed_loop') is not None:
        from .closed_loop import refresh_loop
        model=refresh_loop(model)
    if model.get('assembly_mates'):
        from .persistent_mates import refresh_mates
        model=refresh_mates(model)
    if model.get('hardware_mates'):
        from .hardware import refresh_hardware
        model=refresh_hardware(model)
    model, _ = resolve_parameters(model)
    # Only receipt-free, deterministic native documents are eligible. Resolve
    # parameters before keying so linked dimensions cannot return stale shapes.
    if projection_receipts is None and holes is None:
        key = _rebuild_cache_key(model)
        if key is not None:
            return _cached_rebuild(model, key)
    return _rebuild_resolved(model, projection_receipts, holes)


def _rebuild_resolved(model, projection_receipts=None, holes=None):
    from .surfaces import active as surface_active, rebuild as surface_rebuild
    if surface_active(model):return surface_rebuild(model)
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
    from .datum import materialize
    features, datum_planes, _ = materialize(features)
    sketches = {}
    paths = {}
    projection_sources={}
    region_source_ids={f.get('region_edge_source') for f in features if f.get('region_edge_source') and not f.get('suppressed')}
    projection_states={}
    requested={key for f in features if f.get('type')=='sketch' and not f.get('suppressed')
               for key in (f.get('projection_source'),f.get('face_source')) if key}
    def dependency(mapping, key, kind):
        if not isinstance(key, str) or key not in mapping:
            raise ValueError(f"{kind} reference {key!r} must identify an earlier active feature; restore or reselect it")
        return mapping[key]
    shape = None
    used = set()
    tools = {}
    targets = {}
    from .modeling import targeted_cut
    def apply_tool(shape, tool, operation, target):
        if target:
            if operation!='cut':
                raise ValueError('Body target is available only for cuts')
            source, op = dependency(tools,target,'Body target')
            if op not in ('join','new_body'):
                raise ValueError('Body target must identify an additive feature')
            return targeted_cut(shape,tool,source)
        return combine(shape,tool,operation)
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
            if t in ('datum_plane','datum_point','datum_axis'):
                continue
            if t == 'sketch':
                if f.get('face_source'):
                    from .datum import face_frame,frame
                    if f.get('datum_ref') or f.get('profile_ref'):
                        raise ValueError('Choose one sketch plane reference')
                    source,context=dependency(projection_sources,f['face_source'],'Sketch face source')
                    face=resolve_persistent(source.Faces(),f.get('sketch_face'),context)
                    f['_frame']=frame(face_frame(face,f.get('offset',0)))
                if f.get('projected_edges') or f.get('projection_profile'):
                    from .projection import project_edges, linked_profile
                    source, context = dependency(projection_sources,f.get('projection_source'),'Projection source')
                    plane=sketch_workplane(f).plane
                    curves=project_edges(source,context,f.get('projected_edges'),plane)
                    if f.get('projection_profile'):
                        if f.get('profile_ref'):
                            raise ValueError('Choose either projected edges or a linked sketch profile')
                        f=linked_profile(f,curves)
                    if projection_receipts is not None:
                        projection_receipts[fid]={'curves':curves,'profile':f}
                if f.get('region_edge_source'):
                    from .solid_edge_projection import materialize_edge_projection
                    if f.get('region_projection_source') or f.get('projection_profile') or f.get('projected_edges'):
                        raise ValueError('Choose only one linked projection source')
                    source_shape,prefix=dependency(projection_states,f['region_edge_source'],'Projected solid')
                    f=materialize_edge_projection(source_shape,prefix,f)
                if f.get('kind')=='regions':
                    from .regions import validate_regions
                    if f.get('region_projection_source'):
                        from .sketch_projection import project_profile
                        if f.get('projection_profile') or f.get('profile_ref'):raise ValueError('Choose only one linked projection source')
                        f=project_profile(dependency(sketches,f['region_projection_source'],'Projected sketch'),f)
                    elif f.get('region_edge_mode')!='profile':
                        f=materialize_constrained_regions(f)
                    validate_regions(f)
                    sketch_workplane(f)
                else:
                    profile(f)
                if projection_receipts is not None and fid not in projection_receipts:
                    projection_receipts[fid]={'curves':[],'profile':f}
                sketches[fid] = f
                continue
            if t == 'path':
                path_points(f)
                paths[fid] = f
                continue
            if t in ('extrude', 'revolve', 'sweep', 'loft'):
                if t != 'loft':
                    source_sketch=dependency(sketches,f.get('sketch'),'Sketch')
                    if t!='extrude' or source_sketch.get('kind')!='regions':
                        if f.get('region_ids') is not None:raise ValueError('Selected regions require a multi-region sketch; reselect profiles')
                        wp=profile(source_sketch)
                if t == 'loft':
                    solid = loft_solid([dependency(sketches, k, 'Loft section') for k in f['sections']], profile, f.get('ruled', False))
                elif t == 'extrude':
                    from .modeling import extrusion_solid
                    context=None
                    if f.get('extent')=='to_face':
                        prefix=features[:i]
                        while prefix and (prefix[-1].get('suppressed') or prefix[-1]['type'] in ('sketch','path','datum_plane','datum_axis','datum_point')):
                            prefix=prefix[:-1]
                        context=prism_context(prefix,shape)
                    if source_sketch.get('kind')=='regions':
                        from .regions import extrude_regions
                        if f.get('taper',0) or f.get('extent','one_side') in ('to_face','through_all'):
                            raise ValueError('Selected regions currently support one-sided, symmetric and two-sided untapered extrusion')
                        extent=f.get('extent','one_side')
                        if extent=='one_side':
                            distance=number(f['distance']);back=0
                        elif extent=='symmetric':
                            distance=positive(f['distance']);back=distance/2
                        elif extent=='two_sided':
                            back=positive(f['back_distance']);distance=positive(f['distance'])+back
                        else:raise ValueError('Unknown extrusion extent')
                        solid=extrude_regions(source_sketch,f.get('region_ids'),distance)
                        if back:solid=solid.translate(sketch_workplane(source_sketch).plane.zDir.multiply(-back))
                    else:
                        solid=extrusion_solid(wp,f,shape,context)
                elif t == 'sweep':
                    path = dependency(paths, f['path_id'], 'Sweep path') if f.get('path_id') else {}
                    solid = sweep_profile(wp, {**f, **{k: path[k] for k in ('path', 'curve') if k in path}})
                else:
                    angle = positive(f['angle'])
                    if angle > 360:
                        raise ValueError('Revolution angle cannot exceed 360°')
                    s = sketches[f['sketch']]
                    from .modeling import revolve_axis_check
                    revolve_axis_check(s)
                    if s['kind'] in ('rectangle', 'circle', 'ellipse', 'slot'):
                        wp = wp.center(-number(s['x']), -number(s['y']))
                    solid = wp.revolve(angle, (0, 0), (0, 1), combine=False).val()
                op = f.get('operation', 'join')
                shape = apply_tool(shape, solid, op, f.get('body_target'))
                tools[fid] = (solid, op)
                targets[fid] = f.get('body_target')
            elif t in ('rib','web'):
                from .modeling import reinforcement
                from .datum import offset_plane
                if f.get('datum_ref'):
                    _,_,plane=dependency(datum_planes,f['datum_ref'],'Reinforcement plane')
                    if not any(x['id']==f['datum_ref'] and not x.get('suppressed') for x in features[:i]):
                        raise ValueError('Reinforcement plane must precede the feature')
                else:
                    plane=cq.Plane.named(PLANES[f.get('plane','XY')])
                shape=reinforcement(shape,offset_plane(plane,f.get('offset',0)),f)
            elif t == 'emboss':
                from .modeling import planar_emboss
                s=dependency(sketches,f.get('sketch'),'Emboss sketch')
                if not s.get('face_source') or abs(number(s.get('offset',0)))>1e-7:
                    raise ValueError('Emboss requires a sketch linked directly to a planar face without offset')
                shape=planar_emboss(shape,profile(s),f['distance'],f.get('emboss_mode','raise'))
            elif t == 'boundary_fill':
                from .modeling import boundary_fill
                a,op=dependency(tools,f.get('target'),'Boundary Fill target')
                b,bop=dependency(tools,f.get('tool'),'Boundary Fill tool')
                if op not in ('join','new_body') or bop not in ('join','new_body'):
                    raise ValueError('Boundary Fill requires additive bodies')
                shape,result=boundary_fill(shape,a,b,f['seed'])
                tools[fid]=(result,'new_body')
            elif t == 'split_body':
                from .modeling import split_body
                from .datum import offset_plane
                if f.get('datum_ref'):
                    _,_,plane=dependency(datum_planes,f['datum_ref'],'Split plane')
                    if not any(x['id']==f['datum_ref'] and not x.get('suppressed') for x in features[:i]):
                        raise ValueError('Split plane must be an earlier active construction plane')
                else:
                    plane=cq.Plane.named(PLANES[f.get('plane','XY')])
                shape=split_body(shape,offset_plane(plane,f.get('offset',0)))
            elif t in ('press_pull','offset_face'):
                from .modeling import press_pull
                prefix=features[:i]
                while prefix and (prefix[-1].get('suppressed') or prefix[-1]['type'] in ('sketch','datum_plane','datum_axis','datum_point','path')):
                    prefix=prefix[:-1]
                context=prism_context(prefix,shape)
                if shape is None:raise ValueError('Face movement requires solid geometry')
                face=resolve_persistent(shape.Faces(),f.get('face_ref'),context)
                shape=press_pull(shape,face,f['distance'],t=='offset_face')
            elif t == 'body_boolean':
                from .modeling import body_boolean
                source,op=dependency(tools,f.get('target'),'Boolean target')
                tool,tool_op=dependency(tools,f.get('tool'),'Boolean tool')
                if op not in ('join','new_body') or tool_op not in ('join','new_body'):
                    raise ValueError('Boolean references must identify additive bodies')
                shape,result=body_boolean(shape,source,tool,f.get('operation','union'))
                tools[fid]=(result,'new_body')
            elif t == 'imported_solid':
                from .interchange import imported_shape
                solid = imported_shape(f)
                shape = combine(shape, solid, 'new_body')
                tools[fid] = (solid, 'new_body')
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
                from .hole_extent import hole_solid
                resolved_hole, solid = hole_solid(f, shape)
                if holes is not None:
                    holes[fid] = resolved_hole
                shape = apply_tool(shape, solid, 'cut', f.get('body_target'))
                tools[fid] = (solid, 'cut')
                targets[fid] = f.get('body_target')
            elif t in ('linear_pattern','circular_pattern','mirror'):
                tool, op = dependency(tools, f.get('source'), 'Pattern or mirror source')
                if t=='circular_pattern' and 'axis' not in f:
                    from .modeling import default_pattern_axis
                    source=next((x for x in features[:i] if x.get('id')==f.get('source')),{})
                    src=sketches.get(source.get('sketch'),source)
                    f={**f,'axis':default_pattern_axis(src)}
                for solid in copies(f, tool):
                    shape = apply_tool(shape,solid,op,f.get('body_target') or targets.get(f.get('source')))
            elif t == 'sheet_metal':
                solid = sheet_solid(f)
                shape = combine(shape, solid, 'join')
                tools[fid] = (solid, 'join')
            elif t == 'component':
                if shape is not None and not components:
                    raise ValueError('Components belong in an assembly document')
                components.append(component_solid(f, rebuild))
                shape = cq.Compound.makeCompound(components)
            elif t == 'move_copy':
                from .modeling import move_copy
                shape=move_copy(shape,f)
            elif t == 'scale':
                if shape is None:
                    raise ValueError('Scale requires a solid')
                factor = positive(f['factor'])
                pivot = f.get('pivot', 'origin')
                if pivot not in ('origin', 'center'):
                    raise ValueError('Unknown scale pivot')
                center = shape.Center() if pivot == 'center' else cq.Vector(0, 0, 0)
                shape = shape.translate(-center).scale(factor).translate(center)
            elif t == 'draft':
                from .modeling import draft_faces
                if shape is None:
                    raise ValueError('Draft requires a solid')
                picked=None
                if f.get('face_refs'):
                    context = prism_context(features[:i], shape)
                    picked=[resolve_persistent(shape.Faces(),r,context) for r in f['face_refs']]
                shape = draft_faces(shape, f, picked)
            elif t in ('fillet', 'chamfer', 'shell'):
                if shape is None:
                    raise ValueError('Feature requires a solid')
                context = prism_context(features[:i], shape)
                wp = cq.Workplane('XY').newObject([shape])
                if t == 'shell':
                    side = f.get('side', 'top')
                    if side not in ('top', 'bottom'):
                        raise ValueError('Shell opening must be top or bottom')
                    refs=f.get('face_refs')
                    if refs:
                        opened=[resolve_persistent(shape.Faces(),r,context) for r in refs]
                        if len(opened)>20 or any(a.isSame(b) for i,a in enumerate(opened) for b in opened[:i]):
                            raise ValueError('Shell requires unique opening faces (maximum 20)')
                        faces=wp.newObject(opened)
                    else:
                        faces = wp.newObject([resolve_persistent(shape.Faces(), f['face_ref'], context)]) if f.get('face_ref') else wp.faces(SELECTORS[side])
                    direction=f.get('shell_direction','inward')
                    kind=f.get('shell_join','arc')
                    if direction not in ('inward','outward') or kind not in ('arc','intersection'):
                        raise ValueError('Invalid shell direction or corner style')
                    before = shape.Volume()
                    shape = faces.shell(positive(f['size'])*(1 if direction=='outward' else -1),kind=kind).val()
                    # OCCT can return the unshelled solid when the wall is too
                    # thick. An inward shell must always remove material.
                    if direction=='inward' and not shape.Volume() < before * (1 - 1e-9):
                        from .feature_errors import shell_too_thick
                        raise ValueError(shell_too_thick(f, model.get('units', 'in')))
                else:
                    sel = SELECTORS[f.get('edges', 'all')]
                    edges = wp.newObject([resolve_persistent(shape.Edges(), r, context) for r in f['edge_refs']]) if f.get('edge_refs') else (wp.edges(sel) if sel else wp.edges())
                    if not edges.size():
                        raise ValueError('No edges match selector')
                    if t=='chamfer' and f.get('chamfer_mode','equal')=='two_distance':
                        from .modeling import unequal_chamfer
                        if len(f.get('edge_refs',[]))!=1:raise ValueError('Two-distance chamfer requires one explicitly selected edge')
                        face=resolve_persistent(shape.Faces(),f.get('chamfer_face'),context)
                        shape=unequal_chamfer(shape,edges.val(),face,f['size'],f['second_size'])
                    elif t=='fillet' and f.get('fillet_mode')=='variable':
                        from .modeling import variable_fillet
                        if len(f.get('edge_refs',[]))!=1:raise ValueError('Variable fillet requires one explicitly selected edge')
                        shape=variable_fillet(shape,edges.val(),f['size'],f['end_radius'],f.get('flip_radius',False))
                    else:
                        shape = getattr(edges, t)(positive(f['size'])).val()
            else:
                raise ValueError('Unsupported feature type')
            if not shape.isValid() or not shape.Solids() or shape.Volume() <= 1e-9:
                raise ValueError('Operation did not produce a valid positive-volume solid')
            if fid in region_source_ids:projection_states[fid]=(shape,features[:i+1])
            if fid in requested:
                projection_sources[fid]=(shape,prism_context(features[:i+1],shape))
        except Exception as exc:
            from .feature_errors import explain
            raise ValueError(f"Feature {i+1} ({f.get('name', f.get('type', '?'))}): {explain(f, exc, model.get('units', 'in'))}") from exc
    return shape

def history_prefix(model, feature_id):
    """Return an unsuppressed-history slice of an already resolved native part.
    
    No document flags or suppression states are changed.
    """
    features = model.get('features', [])
    unsupported = {'component', 'mesh_body', 'sheet_face', 'sheet_flange',
                   'sheet_tab', 'sheet_slot', 'sheet_cut', 'sheet_hole', 'sheet_metal', 'sheet_edge_flange'}
    if model.get('sheet_flat_view') or any(f.get('type') in unsupported or f.get('type','').startswith('surface_') for f in features):
        raise ValueError('History preview requires a native solid part')
    ids = [i for i, f in enumerate(features) if f['id'] == feature_id]
    if len(ids) != 1:
        raise ValueError('Unknown or ambiguous history marker')
    return {**model, 'features': features[:ids[0]]}

def preview(model, before_feature=None, history_before=None):
    from .parameters import resolve as resolve_parameters
    model, _ = resolve_parameters(model)
    if history_before is not None:
        if before_feature is not None:raise ValueError('Choose only one history preview position')
        model=history_prefix(model,history_before)
    if before_feature is not None:
        # Resolve the complete parameter graph before slicing feature history:
        # an earlier dimension may depend on a later named dimension.
        ids = [i for i, f in enumerate(model.get('features', []))
               if f['id'] == before_feature and f['type'] in ('fillet', 'chamfer', 'shell', 'sketch','press_pull','offset_face','extrude')]
        if len(ids) != 1:
            raise ValueError('Unknown edge or face treatment feature')
        model = {**model, 'features': model['features'][:ids[0]]}
    from .hybrid import active, preview as hybrid_preview
    if active(model):return hybrid_preview(model)
    from .sheetmetal import active as sheet_active, build as sheet_build, info as sheet_info
    sheet=sheet_active(model)
    projections={}
    holes = {}
    shape = rebuild(model, projection_receipts=projections, holes=holes)
    if model.get('sheet_flat_view'):
        if sheet:shape=sheet_build(model,True)
        elif len([f for f in model['features'] if not f.get('suppressed')])==1 and any(f['type']=='sheet_metal' and not f.get('suppressed') for f in model['features']):
            f=next(f for f in model['features'] if f['type']=='sheet_metal' and not f.get('suppressed'));shape=sheet_flat(f).extrude(float(f['thickness'])).val()
        else:raise ValueError('Flat pattern requires a native sheet metal document')
    from .surfaces import active as surface_active
    surface=surface_active(model)
    from .datum import materialize
    resolved_features, planes, sketch_frames = materialize(model.get('features',[])) if not sheet and not surface else ([],{}, {})
    from .datum import frame
    datums=[{'id':key,'plane':base,'offset':distance,**frame(p)} for key,(base,distance,p) in planes.items()]
    construction=[{'id':f['id'],**f['_construction']} for f in resolved_features if '_construction' in f]
    frames={key:{k:f[k] for k in ('plane','offset','kind','x','y','w','h','r','points') if k in f}
            for key,f in sketch_frames.items()}
    for key,receipt in projections.items():
        frames[key].update({k:receipt['profile'][k] for k in ('x','y','w','h','r','points') if k in receipt['profile']})
    for key,receipt in projections.items():
        frames[key].update(frame(sketch_workplane(receipt['profile']).plane))
    projected={key:r['curves'] for key,r in projections.items() if r['curves']}
    source_features=[f for f in model.get('features',[]) if not f.get('suppressed') and f.get('type') not in ('sketch','datum_plane','datum_point','datum_axis','path')]
    source_id=source_features[-1]['id'] if source_features and not sheet and not surface else None
    if shape is None:
        return {'vertices': [], 'triangles': [], 'edges': [], 'properties': None,'construction':construction,'datums':datums,'sketch_frames':frames}
    conversions = []
    for f in model.get('features', []):
        if f.get('type') == 'faceted_brep' and not f.get('suppressed'):
            from .hybrid_conversion import build as convert_mesh
            _, receipt = convert_mesh(f)
            conversions.append({'id': f['id'], **receipt})
    bb = shape.BoundingBox()
    # Use exactly the solid-producing prefix that rebuild stores for projected
    # geometry. Trailing datums and unused sketches must not erase provenance.
    source_index=next((i for i,f in enumerate(resolved_features) if f['id']==source_id),-1)
    context = prism_context(resolved_features[:source_index+1], shape) if source_index>=0 and not model.get('sheet_flat_view') else None
    verts, faces = shape.tessellate(0.12, 0.15)
    edges = []
    edge_refs = []
    face_meshes = []
    for face in shape.Faces():
        v,t = face.tessellate(0.12, 0.15)
        record={'vertices':[list(p.toTuple()) for p in v], 'triangles':[list(i) for i in t], 'ref':persistent_reference(face, context)}
        if face.geomType()=='PLANE':
            from .datum import face_frame
            record['plane_frame']=frame(face_frame(face))
        face_meshes.append(record)
    rebase_unnamed_faces(model, resolved_features, source_index, face_meshes)
    for e in shape.Edges():
        edge_refs.append(persistent_reference(e, context))
        pts, _ = e.sample(2 if e.geomType() == 'LINE' else 36)
        edges.append([list(p.toTuple()) for p in pts])
    callouts = []
    if holes and not model.get('sheet_flat_view') and not surface:
        try:
            from .native_hole_callouts import model_callouts
            callouts = model_callouts(model, shape, holes)
        except Exception:
            callouts = []
    return {'hole_callouts':callouts,'surface_document':surface,'projected_geometry':projected,'projection_source':source_id,'construction':construction,'datums':datums,'sketch_frames':frames,'conversions':conversions,'sheet':sheet_info(model) if sheet else None,'sheet_flat_view':bool(model.get('sheet_flat_view')), 'vertices': [list(v.toTuple()) for v in verts], 'triangles': [list(t) for t in faces], 'edges': edges, 'edge_refs': edge_refs, 'face_meshes': face_meshes,
            'properties': {'volume': sum(s.Volume() for s in shape.Solids()) if surface else shape.Volume(), 'area': shape.Area(), 'solids': len(shape.Solids()),
                           'bounds': [bb.xlen, bb.ylen, bb.zlen], 'center': list(bb.center.toTuple())}}

def export_model(model, path, fmt, sketch_id=None, view='iso', body_id=None):
    if fmt == '3MF':
        from .threemf import export_model_3mf
        return export_model_3mf(model, path, body_id=body_id)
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
        from .datum import materialize
        _, _, sketches = materialize(model['features'])
        s = sketches.get(sketch_id)
        if s and (s.get('projection_profile') or s.get('face_source')):
            receipts={}
            rebuild(model, projection_receipts=receipts)
            s=receipts[sketch_id]['profile']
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


def rebase_unnamed_faces(model, resolved_features, source_index, face_meshes, limit=12):
    """Give unchanged faces the persistent name they had at an earlier stage.

    A face picked on the final solid often has no persistent context because
    later features (bosses, holes) are outside the supported naming schemes,
    even though that face itself is untouched since an earlier stage that is
    named (a shelled box wall, a prism face). Such a face is identified at
    the earliest named stage where it already exists unchanged, and the
    record carries ``source_feature`` so a sketch placed on it follows that
    stage's dimensions. Only faces that are identical at both stages are
    rebased; nothing is matched by proximity.
    """
    from .modeling import reference
    pending = [r for r in face_meshes if r['ref'].get('kind') == 'PLANE' and 'topology' not in r['ref']]
    if not pending or source_index < 0:
        return
    solid_types = {'extrude','revolve','sweep','loft','hole','shell','fillet','chamfer','linear_pattern',
                   'circular_pattern','mirror','draft'}
    stages = [i for i, f in enumerate(resolved_features[:source_index]) if f.get('type') in solid_types and not f.get('suppressed')]
    named_seen = False
    for i in stages[:limit]:
        prefix = resolved_features[:i+1]
        try:
            stage = rebuild({**model, 'features': [{k: v for k, v in f.items() if not k.startswith('_')} for f in prefix]})
            context = prism_context(prefix, stage)
        except Exception:
            context = None
        if context is None:
            if named_seen:
                break
            continue
        named_seen = True
        faces = [(face, reference(face)) for face in stage.Faces() if face.geomType() == 'PLANE']
        for record in list(pending):
            ref = record['ref']
            same = [face for face, r in faces if abs(r['measure'] - ref['measure']) < 1e-6
                    and sum((a - b) ** 2 for a, b in zip(r['center'], ref['center'])) < 1e-12]
            if len(same) != 1:
                continue
            named = persistent_reference(same[0], context)
            if 'topology' in named:
                record['ref'] = named
                record['source_feature'] = resolved_features[i]['id']
                pending.remove(record)
        if not pending:
            return
