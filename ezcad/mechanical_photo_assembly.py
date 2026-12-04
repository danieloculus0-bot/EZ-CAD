"""Reviewed component regions in a calibrated photograph to native assembly.

Component segmentation, plane labels and assembly placement are supplied by
the operator. Dimensions come from the existing independent face estimator.
No source images, unobserved features or invented placements are persisted.
"""
import re

from .mechanical_multiplane import DIMENSIONS, infer_planes


def infer_components(req,width,height,source_digest):
    from .engineering_scale import numeric, PROFILES
    if req.get('reviewed_planar_geometry') is not True:
        raise ValueError('Confirm reviewed planar component geometry')
    if any(k in req for k in ('planes','rectification','anchors','targets')):
        raise ValueError('Use component-local faces and targets')
    components=req['components']
    if not isinstance(components,list) or not 2<=len(components)<=12:
        raise ValueError('Supply two to twelve reviewed component regions')
    profile=req.get('profile','fractional_in')
    if not isinstance(profile,str) or profile not in PROFILES:
        raise ValueError('Unknown engineering nominal profile')
    ids=set(); receipts=[]; measures={}; parts=[]; instances=[]
    compile_requested=req.get('reviewed_native_assembly') is True
    for index,component in enumerate(components):
        if not isinstance(component,dict):
            raise ValueError('Invalid component region')
        cid=component.get('id')
        if not isinstance(cid,str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]{0,47}',cid) or cid in ids:
            raise ValueError('Invalid or duplicate component ID')
        ids.add(cid)
        name=component.get('name',cid)
        if not isinstance(name,str) or not 1<=len(name)<=100:
            raise ValueError('Invalid component name')
        receipt=infer_planes({'reviewed_planar_geometry':True,
                              'profile':profile,'planes':component.get('planes')},
                             width,height,source_digest)
        receipts.append({'id':cid,'name':name,'face_evidence':receipt})
        if not compile_requested:
            continue
        values=component.get('accepted_dimensions_mm')
        if not isinstance(values,dict) or set(values)!=set(DIMENSIONS):
            raise ValueError('Supply accepted width, length and height for '+cid)
        if not receipt['cross_checked_dimensions']:
            raise ValueError('Cross-check a shared dimension on independent faces for '+cid)
        prefix='c'+str(index+1)
        refs={}
        for dim in DIMENSIONS:
            interval=receipt['dimensions'][dim]['interval_mm']
            if interval is None:
                raise ValueError('Missing or conflicting component dimension: '+cid+' '+dim)
            value=numeric(values[dim],1e-9,1e6)
            if not interval[0]<=value<=interval[1]:
                raise ValueError('Accepted component dimension outside reviewed bounds: '+cid+' '+dim)
            ref=prefix+'_'+dim
            refs[dim]=ref
            measures[ref]={'value':value,'unit':'mm','basis':'inferred',
                           'note':'Accepted calibrated photo dimension of '+cid}
        placement=component.get('placement')
        if not isinstance(placement,dict) or placement.get('reviewed') is not True:
            raise ValueError('Explicitly review assembly placement for '+cid)
        xyz=placement.get('translation_mm')
        if not isinstance(xyz,list) or len(xyz)!=3:
            raise ValueError('Supply explicit XYZ translation for '+cid)
        translation=[]
        for axis,value in zip('xyz',xyz):
            ref=prefix+'_t'+axis; translation.append(ref)
            measures[ref]={'value':numeric(value,-1e6,1e6),'unit':'mm',
                           'basis':placement.get('basis'),'note':placement.get('note')}
        parts.append({'id':cid,'name':name,'kind':'plate','dimensions':refs})
        instances.append({'id':cid,'part':cid,'translation':translation,
                          'rotation_deg':placement.get('rotation_deg'),
                          'placement_basis':placement.get('basis'),
                          'placement_note':placement.get('note')})
    result={'kind':'mechanical_photo_components','source_sha256':source_digest,
            'components':receipts,'review_required':True,
            'automatic_component_recognition':False,
            'limitations':'Reviewed rectangular component regions only. Each component needs independent face calibration; placement is explicitly reviewed, not inferred from the image. No hidden features or automatic assembly constraints.'}
    if compile_requested:
        from .mechanical_reconstruct import compile_assembly
        result['native_assembly']=compile_assembly({'reviewed':True,
            'measurements':measures,'parts':parts,'instances':instances,
            'mechanical_relationships':req.get('mechanical_relationships')},source_digest)
    return result
