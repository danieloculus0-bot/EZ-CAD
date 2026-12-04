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
    if kind=='plate':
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


def plate_openings(region,pixel_error):
    """Use the long plate edge as +X; +Y is 90 degrees counterclockwise in image space."""
    corners=region['metrics']['corners_px']
    edges=[(b[0]-a[0],b[1]-a[1]) for a,b in zip(corners,corners[1:]+corners[:1])]
    dx,dy=max(edges,key=lambda e:math.hypot(*e))
    n=math.hypot(dx,dy)
    if n<=0:raise ValueError('Degenerate plate frame')
    ux,uy=dx/n,dy/n
    if ux < -1e-8 or (abs(ux)<=1e-8 and uy<0):
        ux,uy=-ux,-uy
    cx,cy=region['metrics']['center_px']
    openings=[]
    for hole in region['interior_contours']:
        a,b=hole['oriented_size_px']
        if hole['circularity']<.8 or abs(a-b)>2*pixel_error or min(a,b)<=2*pixel_error:
            raise ValueError('Unresolved noncircular or undersized plate opening')
        x,y=hole['center_px'];x-=cx;y-=cy
        openings.append({'x_px':x*ux+y*uy,'y_px':x*uy-y*ux,'diameter_px':(a+b)/2})
    if len(openings)>16:raise ValueError('At most sixteen independent plate openings')
    openings.sort(key=lambda p:(round(p['x_px'],6),round(p['y_px'],6)))
    for i,p in enumerate(openings,1):p['id']='opening-'+str(i)
    return openings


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
        if kind=='plate':chosen[rid]['openings_px']=plate_openings(region,error)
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
        if candidate['kind']=='plate':
            openings=[]
            for opening in candidate['openings_px']:
                values={}
                for key in ('x','y','diameter'):
                    pixels=opening[key+'_px']
                    products=[p*k for p in (pixels-error,pixels+error) for k in (lo,hi)]
                    values[key]={'raw_mm':pixels*scale,'interval_mm':[min(products),max(products)],'basis':'inferred'}
                openings.append({'id':opening['id'],'dimensions':values,'through_verified':False})
            candidate['openings']=openings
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
    result.update(kind='mechanical_native_candidates',limitations='Reviewed orthographic silhouettes only; depth and assembly placement are explicit inputs. Circular plate openings require explicit through confirmation and local center review. No automatic hidden features or fastener threads.')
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
        part={'id':rid,'kind':candidate['kind'],'dimensions':refs}
        detected=candidate.get('openings',[])
        reviewed=row.get('reviewed_openings',[])
        if not isinstance(reviewed,list) or len(reviewed)!=len(detected):
            raise ValueError('Review every detected plate opening')
        by_opening={p['id']:p for p in detected}; seen=set(); holes=[]
        for opening in reviewed:
            if not isinstance(opening,dict) or opening.get('through_confirmed') is not True:
                raise ValueError('Explicitly confirm through opening geometry')
            oid=opening.get('id')
            if not isinstance(oid,str) or oid not in by_opening or oid in seen:
                raise ValueError('Invalid or duplicate reviewed opening')
            seen.add(oid)
            values=opening.get('accepted_dimensions_mm')
            dims=by_opening[oid]['dimensions']
            if not isinstance(values,dict) or set(values)!=set(dims):
                raise ValueError('Review opening diameter and both center coordinates')
            hole={'kind':'plain'}
            for key,dim in dims.items():
                val=number(values[key],1e-9 if key=='diameter' else -1e6,1e6)
                if not dim['interval_mm'][0]<=val<=dim['interval_mm'][1]:
                    raise ValueError('Accepted opening dimension outside measured bounds')
                ref=prefix+'_h'+str(len(holes)+1)+'_'+key
                measures[ref]={'value':val,'unit':'mm','basis':'inferred','note':'Reviewed silhouette opening '+oid}
                hole[key]=ref
            holes.append(hole)
        if holes:part['holes']=holes
        parts.append(part)
        instances.append({'id':rid,'part':rid,'translation':translation,'rotation_deg':placement.get('rotation_deg'),
                          'placement_basis':placement.get('basis'),'placement_note':placement.get('note')})
    from .mechanical_reconstruct import compile_assembly
    result['native_assembly']=compile_assembly({'reviewed':True,'measurements':measures,'parts':parts,'instances':instances,
        'mechanical_relationships':req.get('mechanical_relationships')},receipt['source_sha256'])
    return result
