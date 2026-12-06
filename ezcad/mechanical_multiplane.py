"""Combine independently calibrated faces into reviewed native block geometry."""
import math
from statistics import median

AXES = {'XY': ('width','length'), 'XZ': ('width','height'),
        'YZ': ('length','height')}
DIMENSIONS = ('width','length','height')


def infer_planes(req,width,height,source_digest):
    from .engineering_scale import numeric, nominal_candidates, PROFILES
    from .mechanical_rectify import infer_rectified
    if req.get('reviewed_planar_geometry') is not True:
        raise ValueError('Confirm reviewed coplanar geometry on every face')
    if req.get('anchors') or 'rectification' in req or req.get('targets'):
        raise ValueError('Use plane-local calibration and targets only')
    planes=req['planes']
    if not isinstance(planes,list) or not 2<=len(planes)<=3:
        raise ValueError('Supply two or three independently calibrated orthogonal faces')
    profile=req.get('profile','fractional_in')
    if not isinstance(profile,str) or profile not in PROFILES:
        raise ValueError('Unknown engineering nominal profile')
    records=[]; by_dim={k:[] for k in DIMENSIONS}
    seen_planes=set(); seen_ids=set()
    for face in planes:
        if not isinstance(face,dict):
            raise ValueError('Invalid face')
        axis=face.get('plane')
        if not isinstance(axis,str) or axis not in AXES or axis in seen_planes:
            raise ValueError('Use distinct XY, XZ or YZ face labels')
        seen_planes.add(axis)
        targets=face.get('targets')
        if not isinstance(targets,list) or not 1<=len(targets)<=16:
            raise ValueError('Supply one to sixteen reviewed dimensions per face')
        labels={}
        clean=[]
        for row in targets:
            if not isinstance(row,dict) or row.get('dimension') not in AXES[axis]:
                raise ValueError('Dimension must belong to the reviewed face axes')
            tid=row.get('id')
            if not isinstance(tid,str) or tid in seen_ids:
                raise ValueError('Use unique target IDs across faces')
            if row.get('feature') is not None or row.get('profile',profile)!=profile:
                raise ValueError('Block dimensions require a common nominal profile, not hole features')
            seen_ids.add(tid)
            labels[tid]=row['dimension']
            clean.append({k:v for k,v in row.items() if k!='dimension'})
        receipt=infer_rectified({'reviewed_planar_geometry':True,
            'rectification':face.get('rectification'),'targets':clean,
            'profile':profile},width,height,source_digest)
        records.append({'plane':axis,'rectification':receipt['rectification'],
                        'measurements':receipt['measurements']})
        for m in receipt['measurements']:
            dim=labels[m['id']]; k=AXES[axis].index(dim)
            a,b=m['rectified_endpoints_mm']
            axial=abs(b[k]-a[k])
            transverse=abs(b[1-k]-a[1-k])
            allowance=max(m['raw_mm']-m['interval_mm'][0],
                          m['interval_mm'][1]-m['raw_mm'])
            if transverse>allowance+1e-9:
                raise ValueError('Target is not aligned to its reviewed dimension axis')
            if axial<=allowance:
                raise ValueError('Axial dimension is too short for its uncertainty')
            by_dim[dim].append({'id':m['id'],'plane':axis,'raw_mm':axial,
                                'interval_mm':[axial-allowance,axial+allowance],
                                'transverse_residual_mm':transverse})
    dimensions={}
    for dim,rows in by_dim.items():
        item={'observations':rows,'interval_mm':None,'suggested_nominal':None,
              'review_required':True}
        if not rows:
            item['status']='missing_dimension'
        else:
            lo=max(m['interval_mm'][0] for m in rows)
            hi=min(m['interval_mm'][1] for m in rows)
            if lo>hi:
                item.update(status='conflicting_face_dimensions',gap_mm=lo-hi)
            else:
                raw=min(hi,max(lo,median(m['raw_mm'] for m in rows)))
                item.update(interval_mm=[lo,hi],consensus_mm=raw,
                            **nominal_candidates(raw,lo,hi,profile))
        dimensions[dim]=item
    shared=[k for k,v in by_dim.items() if len({m['plane'] for m in v})>1]
    result={'kind':'mechanical_multiplane_inference','source_sha256':source_digest,
            'image_size_px':[width,height],'faces':records,'dimensions':dimensions,
            'cross_checked_dimensions':shared,'review_required':True,
            'limitations':'Caller-reviewed face labels and axis directions; no camera pose, hidden features or arbitrary shape inferred. Rectangular block only, no independent calibration proof.'}
    if 'accepted_dimensions_mm' in req:
        values=req['accepted_dimensions_mm']
        if req.get('reviewed_native_block') is not True:
            raise ValueError('Explicitly review the rectangular solid and dimensions before compiling')
        if not isinstance(values,dict) or set(values)!=set(DIMENSIONS):
            raise ValueError('Supply reviewed width, length and height')
        if not shared:
            raise ValueError('Cross-check at least one dimension on independent faces')
        measures={'zero':{'value':0.,'unit':'mm','basis':'assumed','note':'Centered native block origin'}}
        for dim in DIMENSIONS:
            interval=dimensions[dim]['interval_mm']
            if interval is None:
                raise ValueError('Cannot compile with missing or conflicting face dimensions')
            value=numeric(values[dim],1e-9,1e6)
            if not interval[0]<=value<=interval[1]:
                raise ValueError('Accepted dimension outside reviewed face bounds: '+dim)
            measures[dim]={'value':value,'unit':'mm','basis':'inferred',
                           'note':'Explicitly accepted dimension from calibrated face evidence'}
        from .mechanical_reconstruct import compile_assembly
        compiled=compile_assembly({'reviewed':True,'measurements':measures,
            'parts':[{'id':'block','kind':'plate','dimensions':{k:k for k in DIMENSIONS}}],
            'instances':[{'id':'block1','part':'block','translation':['zero']*3,
                          'rotation_deg':[0,0,0],'placement_basis':'assumed',
                          'placement_note':'Centered native block origin'}]},source_digest)
        result['native_block']={'model':compiled['part_definitions']['block'],
                                'bounds_mm':compiled['bounds_mm'],
                                'volume_mm3':compiled['bom'][0]['volume_mm3'],
                                'accepted_dimensions_mm':dict(values)}
    return result
