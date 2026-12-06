"""Project selected native solid edges onto an origin-based sketch plane."""
import math
import json
import cadquery as cq
from .topology import prism_context, persistent_reference, resolve_persistent

def _plane(target):
    if any(target.get(key) for key in ('datum_ref','reference','face_source','tilt_x','tilt_y','_frame')):
        raise ValueError('Solid edge projection currently requires an origin-based sketch plane')
    plane=target.get('plane','XY')
    if plane not in ('XY','XZ','YZ'):raise ValueError('Invalid projection plane')
    return cq.Workplane(plane).workplane(offset=float(target.get('offset',0))).plane

def _entity(edge,plane):
    def local(p):
        q=plane.toLocalCoords(p)
        return [round(q.x,9) or 0,round(q.y,9) or 0]
    kind=edge.geomType()
    if kind=='LINE':
        a,b=local(edge.startPoint()),local(edge.endPoint())
        if math.dist(a,b)<=1e-6:raise ValueError('Edge projects to a point')
        return [a,b]
    if kind=='CIRCLE':
        center=edge.arcCenter()
        # A tilted circle becomes an ellipse: never substitute a circle.
        points=[edge.positionAt(i/8) for i in range(8)]
        depths=[plane.toLocalCoords(p).z for p in points]
        if max(depths)-min(depths)>1e-7:
            raise ValueError('Tilted circular projection requires ellipse support')
        if edge.IsClosed():
            return {'circle':local(center)+[float(edge.radius())]}
        return {'arc':[local(edge.startPoint()),local(edge.positionAt(.5)),local(edge.endPoint())]}
    raise ValueError('Projection currently supports lines and parallel circular edges')

def edge_candidates(shape,features,target):
    plane=_plane(target);context=prism_context(features,shape);rows=[]
    if shape is None:raise ValueError('No solid exists at source feature')
    for edge in shape.Edges():
        try:
            entity=_entity(edge,plane)
            ref=persistent_reference(edge,context)
            # Verify that this reference resolves uniquely now.
            resolve_persistent(shape.Edges(),ref,context)
        except (ValueError,RuntimeError):
            continue
        rows.append({'ref':ref,'entity':entity,'kind':edge.geomType()})
    return rows

def project_selected_edges(shape,features,target,refs):
    if shape is None:raise ValueError('Projected source solid is missing')
    if not isinstance(refs,list) or not 1<=len(refs)<=100 or any(not isinstance(r,dict) for r in refs):
        raise ValueError('Select 1–100 explicit edge references')
    if len({json.dumps(r,sort_keys=True) for r in refs})!=len(refs):
        raise ValueError('Duplicate projection references')
    plane=_plane(target);context=prism_context(features,shape)
    entities=[_entity(resolve_persistent(shape.Edges(),r,context),plane) for r in refs]
    return entities

def materialize_edge_projection(shape,features,target):
    entities=project_selected_edges(shape,features,target,target['region_edge_refs'])
    mode=target.get('region_edge_mode','reference')
    if mode=='reference':
        return {**target,'region_projected_entities':entities}
    if mode!='profile':raise ValueError('Invalid solid edge projection mode')
    if any(isinstance(e,dict) for e in entities):
        from .curved_arrangement import detect_curved_regions
        rows=detect_curved_regions(entities)
    else:
        from .region_arrangement import detect_regions
        rows=detect_regions(entities)
    from .region_identity import retain_line_region_ids
    rows=retain_line_region_ids(target.get('region_projected_entities'),target.get('regions'),entities,rows)
    return {**target,'region_projected_entities':entities,'regions':rows,'region_partition':True}

def projection_source(model,target,source):
    from .kernel import rebuild
    from .parameters import resolve
    resolved,_=resolve(model)
    features=resolved['features']
    stop=next((i for i,f in enumerate(features) if f['id']==target.get('id')),len(features))
    matches=[i for i,f in enumerate(features[:stop]) if f['id']==source and not f.get('suppressed') and f['type'] not in ('sketch','path','component','mesh_body','sheet_metal')]
    if len(matches)!=1:raise ValueError('Select an earlier active native solid feature')
    prefix=features[:matches[0]+1]
    shape=rebuild({**resolved,'features':prefix})
    return shape,prefix
