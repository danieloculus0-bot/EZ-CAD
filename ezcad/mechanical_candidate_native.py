"""Turn reviewed, scaled silhouette candidates into native primitives."""
import math


def number(value, low, high):
    if type(value) not in (int,float) or not math.isfinite(value) or not low<=value<=high:
        raise ValueError('Invalid finite measurement')
    return float(value)


def outline_dimensions(region, kind, pixel_error):
    if region['clipped'] or kind not in region['primitive_candidates']:
        raise ValueError('Select a compatible unclipped primitive candidate')
    holes=region['interior_contours']
    if region.get('ignored_small_holes',0):
        raise ValueError('Unresolved small interior contours; refine segmentation')
    m=region['metrics']
    def diameter(metrics):
        a,b=metrics['oriented_size_px']
        if abs(a-b)>2*pixel_error:
            raise ValueError('Round contour axes disagree; review perspective or shape')
        return (a+b)/2
    if kind=='plate' and not holes:
        a,b=m['oriented_size_px']
        return {'width':a,'length':b}
    if kind=='cylinder' and not holes:
        return {'diameter':diameter(m)}
    if kind=='tube' and region['outline_class']=='annular_outline' and len(holes)==1:
        if math.dist(m['center_px'],holes[0]['center_px'])>pixel_error:
            raise ValueError('Bore center does not agree with the outside diameter')
        d,b=diameter(m),diameter(holes[0])
        if d-b<=2*pixel_error:
            raise ValueError('Tube wall is too thin for reliable silhouette measurement')
        return {'diameter':d,'bore':b}
    raise ValueError('Unsupported or unresolved interior geometry; review manually')


def candidate_dimensions(receipt,req):
    if req.get('reviewed_orthographic') is not True:
        raise ValueError('Confirm a shared orthographic plane and scale')
    if req.get('expected_source_sha256')!=receipt['source_sha256']:
        raise ValueError('Source image changed since candidate review')
    error=number(req.get('span_error_px',2),1,20)
    selections=req.get('selections')
    if not isinstance(selections,list) or not 1<=len(selections)<=12:
        raise ValueError('Select one to twelve primitive candidates')
    by_id={r['id']:r for r in receipt['regions']}; chosen={}
    for row in selections:
        if not isinstance(row,dict):raise ValueError('Invalid selection')
        rid,kind=row.get('region_id'),row.get('kind')
        if not isinstance(rid,str) or rid not in by_id or rid in chosen or kind not in ('plate','cylinder','tube'):
            raise ValueError('Invalid or duplicate native candidate selection')
        region=by_id[rid]
        if row.get('bounds_px')!=region['bounds_px']:
            raise ValueError('Candidate bounds changed since review')
        spans=outline_dimensions(region,kind,error)
        if min(spans.values())<=2*error:
            raise ValueError('Contour span too short for measurement uncertainty')
        chosen[rid]={'kind':kind,'spans_px':spans}
    ref=req.get('reference')
    if not isinstance(ref,dict):raise ValueError('Supply one measured reference dimension')
    rid,key=ref.get('region_id'),ref.get('dimension')
    if not isinstance(rid,str) or rid not in chosen or not isinstance(key,str) or key not in chosen[rid]['spans_px']:
        raise ValueError('Reference must identify a selected visible span')
    unit=ref.get('unit')
    if unit not in ('mm','in'):raise ValueError('Explicit reference units required')
    value=number(ref.get('value'),1e-6,1e6/(25.4 if unit=='in' else 1))*(25.4 if unit=='in' else 1)
    u=number(ref.get('uncertainty_mm',0),0,value*.1)
    span=chosen[rid]['spans_px'][key]
    scale=value/span; lo=(value-u)/(span+error); hi=(value+u)/(span-error)
    for candidate_id,candidate in chosen.items():
        dims={}
        for dim,pixels in candidate['spans_px'].items():
            is_ref=(candidate_id,dim)==(rid,key)
            raw=value if is_ref else pixels*scale
            bounds=[value-u,value+u] if is_ref else [(pixels-error)*lo,(pixels+error)*hi]
            dims[dim]={'raw_mm':raw,'interval_mm':bounds,'basis':'observed' if is_ref else 'inferred'}
        candidate['dimensions']=dims
    return {'source_sha256':receipt['source_sha256'],'scale_mm_per_px':scale,
            'scale_interval_mm_per_px':[lo,hi],'span_error_px':error,
            'candidates':chosen,'review_required':True}


def reconstruct(raw,req):
    from .mechanical_segment import inspect
    from .engineering_scale import nominal_candidates, PROFILES
    receipt=inspect(raw,req.get('foreground','auto'),req.get('threshold'),req.get('minimum_area_px',64))
    result=candidate_dimensions(receipt,req)
    profile=req.get('profile','fractional_in')
    if not isinstance(profile,str) or profile not in PROFILES:
        raise ValueError('Unknown engineering nominal profile')
    for candidate in result['candidates'].values():
        for dim in candidate['dimensions'].values():
            if dim['basis']=='inferred':
                dim.update(nominal_candidates(dim['raw_mm'],*dim['interval_mm'],profile))
    result.update(kind='mechanical_native_candidates',limitations='Reviewed orthographic silhouettes only; depth and assembly placement are explicit inputs. No automatic hidden features or fastener threads.')
    if req.get('reviewed_native_assembly') is not True:
        return result
    measures={}; parts=[]; instances=[]
    for index,row in enumerate(req['selections']):
        rid=row['region_id']; candidate=result['candidates'][rid]; dims=candidate['dimensions']
        accepted=row.get('accepted_dimensions_mm')
        if not isinstance(accepted,dict) or set(accepted)!=set(dims):
            raise ValueError('Review every visible dimension for '+rid)
        prefix='c'+str(index+1); refs={}
        for key,dim in dims.items():
            value=number(accepted[key],1e-9,1e6)
            if not dim['interval_mm'][0]<=value<=dim['interval_mm'][1]:
                raise ValueError('Accepted dimension outside measured bounds: '+rid+' '+key)
            ref=prefix+'_'+key; refs[key]=ref
            measures[ref]={'value':value,'unit':'mm','basis':dim['basis'],'note':'Reviewed scaled silhouette '+rid}
        refs['height']=prefix+'_height'
        measures[refs['height']]={'value':number(row.get('height_mm'),1e-9,1e6),'unit':'mm','basis':'observed','note':'Explicit user-supplied physical depth'}
        placement=row.get('placement')
        if not isinstance(placement,dict) or placement.get('reviewed') is not True:
            raise ValueError('Explicitly review component placement')
        xyz=placement.get('translation_mm')
        if not isinstance(xyz,list) or len(xyz)!=3:raise ValueError('Supply reviewed XYZ translation')
        translation=[]
        for axis,v in zip('xyz',xyz):
            key=prefix+'_t'+axis;translation.append(key)
            measures[key]={'value':number(v,-1e6,1e6),'unit':'mm','basis':placement.get('basis'),'note':placement.get('note')}
        parts.append({'id':rid,'kind':candidate['kind'],'dimensions':refs})
        instances.append({'id':rid,'part':rid,'translation':translation,'rotation_deg':placement.get('rotation_deg'),
                          'placement_basis':placement.get('basis'),'placement_note':placement.get('note')})
    from .mechanical_reconstruct import compile_assembly
    result['native_assembly']=compile_assembly({'reviewed':True,'measurements':measures,'parts':parts,'instances':instances},receipt['source_sha256'])
    return result
