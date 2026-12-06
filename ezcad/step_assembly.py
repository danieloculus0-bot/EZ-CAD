"""STEP assembly structure to editable native leaf occurrences.

Hierarchy is retained as source metadata; kinematics use flat world placements.
"""
import base64
import math
import tempfile
from pathlib import Path
import cadquery as cq
import numpy as np
from .interchange import decode, sha, read_brep, stats, step_bytes, MAX_EMBEDDED

def compare(a,b):
    x,y=stats(a),stats(b)
    return (x['solid_count']==y['solid_count'] and
            math.isclose(x['volume_mm3'],y['volume_mm3'],rel_tol=1e-6,abs_tol=1e-7) and
            np.allclose(x['bounds_mm']+x['center_mm'],y['bounds_mm']+y['center_mm'],rtol=1e-6,atol=1e-6))

def read_assembly(raw):
    exact=read_brep(raw,'step')
    with tempfile.TemporaryDirectory(prefix='ezcad-step-assembly-') as d:
        path=Path(d)/'assembly.step'
        path.write_bytes(raw)
        try:
            root=cq.Assembly.importStep(str(path),unit='MM')
        except ValueError as exc:
            if str(exc)=='Step file does not contain an assembly':return None
            raise
    if not root.children:
        return None
    from .motion import move
    from .modeling import axis
    features=[]
    total=len(raw)
    def walk(node,parent,path,depth):
        nonlocal total
        if depth>32:raise ValueError('STEP assembly hierarchy exceeds 32 levels')
        world=parent*node.loc
        label=str(node.name or 'Unnamed')
        lineage=path+[label]
        row={'name':label,'children':[]}
        shapes=node.shapes
        if shapes:
            if len(features)>=200:raise ValueError('STEP assembly exceeds 200 occurrences')
            shape=shapes[0] if len(shapes)==1 else cq.Compound.makeCompound(shapes)
            step=step_bytes(shape)
            total+=2*len(step)
            if total>MAX_EMBEDDED:raise ValueError('Embedded assembly exceeds 10 MB source budget')
            source=base64.b64encode(step).decode()
            digest=sha(step)
            fid='step_occ_'+str(len(features)+1)
            xyz,angles=world.toTuple()
            steps=[('rotate',(0,0,0),axis(a),v) for a,v in zip('XYZ',angles)]
            steps.append(('translate',xyz,None,None))
            if not compare(shape.moved(world),move(shape,steps)):
                raise ValueError('STEP occurrence placement cannot be represented faithfully')
            f={'id':fid,'type':'component','name':label,'source_path':lineage,
               'joint':{'kind':'fixed'},'document':{'version':1,'units':'in','features':[
               {'id':'source','type':'imported_solid','name':'STEP part','source':source,
                'source_sha256':digest,'original_source':source,'original_sha256':digest,
                'original_format':'step','faceted':False}]}}
            f.update(zip(('tx','ty','tz','rx','ry','rz'),(*xyz,*angles)))
            features.append(f)
            row['component_id']=fid
        for child in node.children:
            row['children'].append(walk(child,world,lineage,depth+1))
        return row
    tree=walk(root,cq.Location(),[],0)
    if not features:raise ValueError('No solid occurrences in STEP assembly')
    model={'version':1,'units':'in','features':features,'step_assembly':{
        'source':base64.b64encode(raw).decode(),'source_sha256':sha(raw),
        'hierarchy':tree,'placement':'world_flattened'}}
    from .kernel import rebuild
    if not compare(exact,rebuild(model)):
        raise ValueError('STEP assembly failed full geometry reconciliation')
    return {'model':model,'receipt':{**stats(exact),'source_sha256':sha(raw),
             'occurrences':len(features),'hierarchy_preserved_as_metadata':True,
             'original_feature_history_recovered':False,'step_roundtrip_verified':True}}
