"""Component-tagged visible face geometry and transient solved assembly preview."""
import copy


def inspect(model):
    from .kernel import rebuild,preview
    from .parameters import resolve
    from .mechanical_relationships import apply
    from .mechanical_face_datums import geometry,circular_frame
    from .topology import persistent_reference
    from .motion import Assembly,move,collisions
    if not isinstance(model,dict):raise ValueError('Select an assembly document')
    doc,_=resolve(model)
    doc,receipts=apply(doc)
    doc=copy.deepcopy(doc);doc.pop('mechanical_relationships',None)
    parts=[f for f in doc.get('features',[]) if not f.get('suppressed')]
    if not 2<=len(parts)<=24 or any(f.get('type')!='component' or f.get('parent') or (f.get('joint') or {}).get('kind','fixed')!='fixed' for f in parts):
        raise ValueError('Select two to twenty-four fixed root components')
    assembly=Assembly(doc,rebuild);frames,_=assembly.frames()
    meshes=[];rims=[];triangles=0
    for f in parts:
        shape,context,digest=geometry(f['document'],rebuild,resolve)
        for face in shape.Faces():
            if len(meshes)>=2000:raise ValueError('Assembly face selection exceeds face budget')
            kind=face.geomType();datum=None
            if kind in ('PLANE','CYLINDER'):
                ref=persistent_reference(face,context);datum={'face_ref':ref}
                if 'topology' not in ref:datum['document_sha256']=digest
            world=move(face,frames[f['id']]);v,t=world.tessellate(.12,.15)
            triangles+=len(t)
            if triangles>200000:raise ValueError('Assembly face selection exceeds triangle budget')
            meshes.append({'component':f['id'],'kind':kind,'datum':datum,
                           'vertices':[list(p.toTuple()) for p in v],'triangles':[list(i) for i in t]})
        for edge in shape.Edges():
            if edge.geomType()!='CIRCLE':continue
            try:circular_frame(edge)
            except ValueError:continue
            if len(rims)>=1000:raise ValueError('Assembly circular rim selection exceeds edge budget')
            ref=persistent_reference(edge,context);datum={'edge_ref':ref}
            if 'topology' not in ref:datum['document_sha256']=digest
            world=move(edge,frames[f['id']]);pts,_=world.sample(96)
            points=[list(p.toTuple()) for p in pts]
            if points and points[0]!=points[-1]:points.append(points[0])
            rims.append({'component':f['id'],'kind':'CIRCLE','datum':datum,'points':points})
    from .mechanical_joint_conversion import candidate
    joint_candidate=candidate(next((r for r in receipts if r['kind']=='simultaneous_placement'),None))
    return {'mesh':preview(doc),'face_meshes':meshes,'circular_rims':rims,'relationship_receipts':receipts,
            'joint_candidate':joint_candidate,
            'interferences':collisions(assembly.pose())}
