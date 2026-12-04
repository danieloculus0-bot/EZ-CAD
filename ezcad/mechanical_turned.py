"""Reviewable orthographic stepped-shaft silhouette to native revolution."""
import io
import math
import numpy as np
from PIL import Image
from .mechanical_candidate_native import number


def axial_sections(mask, tolerance_px):
    """Columns run along the shaft axis; each occupied span is one solid section."""
    if mask.ndim!=2 or min(mask.shape)<5 or mask.shape[1]>12000:
        raise ValueError('Invalid axial silhouette crop')
    widths=[]; centers=[]
    for column in mask.T:
        indices=np.flatnonzero(column)
        if len(indices)<5 or indices[-1]-indices[0]+1!=len(indices):
            raise ValueError('Unresolved opening or disconnected axial profile')
        widths.append(float(len(indices)))
        centers.append(float((indices[0]+indices[-1])/2))
    center=float(np.median(centers))
    if max(abs(c-center) for c in centers)>tolerance_px:
        raise ValueError('Silhouette is not symmetric about a common straight axis')
    runs=[]; start=0
    for i in range(1,len(widths)+1):
        if i==len(widths) or abs(widths[i]-widths[start])>tolerance_px:
            segment=widths[start:i]
            if len(segment)<max(5,2*tolerance_px) or max(segment)-min(segment)>tolerance_px:
                raise ValueError('Unresolved short or tapered axial section')
            runs.append({'length_px':i-start,'diameter_px':float(np.median(segment))})
            start=i
    if not 1<=len(runs)<=16:
        raise ValueError('Too many axial steps; review profile manually')
    for a,b in zip(runs,runs[1:]):
        if abs(a['diameter_px']-b['diameter_px'])<=2*tolerance_px:
            raise ValueError('Adjacent diameter changes are not resolved')
    return runs


def reconstruct(raw,req):
    from .mechanical_segment import inspect
    from .mechanical_background import color_mask
    from .engineering_scale import nominal_candidates, PROFILES
    if req.get('reviewed_orthographic') is not True:
        raise ValueError('Confirm a reviewed orthographic shaft side view')
    axis=req.get('axis')
    if axis not in ('X','Y'):
        raise ValueError('Select horizontal X or vertical Y shaft axis')
    tolerance=number(req.get('pixel_tolerance',1),1,5)
    receipt=inspect(raw)
    if req.get('expected_source_sha256')!=receipt['source_sha256']:
        raise ValueError('Source image changed since review')
    region=next((r for r in receipt['regions'] if r['id']==req.get('region_id')),None)
    if region is None or region['clipped'] or region['bounds_px']!=req.get('bounds_px'):
        raise ValueError('Select reviewed unclipped silhouette bounds')
    if region['interior_contours'] or region.get('ignored_small_holes',0):
        raise ValueError('Unresolved interior geometry in turned profile')
    with Image.open(io.BytesIO(raw)) as im:
        rgba=np.asarray(im.convert('RGBA'))
    if receipt['foreground']=='alpha':
        mask=rgba[:,:,3]>receipt['threshold']
    else:
        _,mask,_=color_mask(rgba,receipt['threshold'])
    x0,y0,x1,y1=region['bounds_px']
    crop=mask[y0:y1,x0:x1]>0
    if axis=='Y':crop=crop.T
    if req.get('profile_mode')=='circular_curves':
        from .mechanical_turned_curves import reconstruct_curves
        return reconstruct_curves(crop,req,receipt,region,axis,tolerance)
    mode=req.get('profile_mode','stepped')
    if mode not in ('stepped','linear_transitions'):
        raise ValueError('Unknown turned profile mode')
    if mode=='linear_transitions':
        from .mechanical_turned_linear import linear_sections
        runs=linear_sections(crop,tolerance)
        keys=('length','diameter_start','diameter_end')
    else:
        runs=axial_sections(crop,tolerance)
        keys=('length','diameter')
    ref=req.get('reference_length')
    if not isinstance(ref,dict) or ref.get('unit') not in ('mm','in'):
        raise ValueError('Supply stated overall shaft length and units')
    factor=25.4 if ref['unit']=='in' else 1.
    length=number(ref.get('value'),1e-6,1e6/factor)*factor
    uncertainty=number(ref.get('uncertainty_mm',0),0,length*.1)
    pixels=crop.shape[1]; error=2*tolerance
    if pixels<=error:raise ValueError('Reference too short')
    scale=length/pixels; lo=(length-uncertainty)/(pixels+error);hi=(length+uncertainty)/(pixels-error)
    profile=req.get('profile','fractional_in' if ref['unit']=='in' else 'metric')
    if not isinstance(profile,str) or profile not in PROFILES:
        raise ValueError('Unknown engineering nominal profile')
    sections=[]
    for i,run in enumerate(runs,1):
        dims={}
        for key in keys:
            p=run[key+'_px']
            if p<=error:raise ValueError('Section below measurement resolution')
            raw_mm=p*scale
            bounds=[(p-error)*lo,(p+error)*hi]
            dims[key]={'raw_mm':raw_mm,'interval_mm':bounds,
                       **nominal_candidates(raw_mm,*bounds,profile)}
        section={'id':'section-'+str(i),'dimensions':dims}
        if mode=='linear_transitions':
            section.update(continuous_from_previous=run['continuous_from_previous'],
                           max_residual_px=run['max_residual_px'])
        sections.append(section)
    out={'kind':'mechanical_turned_profile','source_sha256':receipt['source_sha256'],
         'region_id':region['id'],'axis':axis,'reference_length_mm':length,'profile_mode':mode,
         'scale_mm_per_px':scale,'sections':sections,'review_required':True,
         'limitations':'Reviewed solid axis-aligned silhouette; straight steps or linear transitions only. No true fillet, bore, thread or hidden feature inferred.'}
    if req.get('reviewed_native_revolve') is not True:return out
    accepted=req.get('accepted_sections_mm')
    if not isinstance(accepted,list) or len(accepted)!=len(sections):
        raise ValueError('Review all axial sections')
    reviewed=[]
    for row,section in zip(accepted,sections):
        if not isinstance(row,dict) or set(row)!= {'id',*keys} or row['id']!=section['id']:
            raise ValueError('Review ordered section IDs and dimensions')
        values={}
        for key in keys:
            value=number(row[key],1e-9,1e6)
            low,high=section['dimensions'][key]['interval_mm']
            if not low<=value<=high:raise ValueError('Accepted section dimension outside measured bounds')
            values[key]=value
        if mode=='linear_transitions' and section['continuous_from_previous'] and abs(reviewed[-1]['diameter_end']-values['diameter_start'])>1e-7:
            raise ValueError('Accepted continuous transition diameters must agree')
        reviewed.append(values)
    total=sum(s['length'] for s in reviewed)
    if abs(total-length)>uncertainty+1e-7:
        raise ValueError('Accepted section lengths disagree with overall reference')
    points=[[0.,0.]]; axial=0.; expected=0.
    for row in reviewed:
        r0=row.get('diameter_start',row.get('diameter'))/2
        r1=row.get('diameter_end',row.get('diameter'))/2
        p=[r0,axial]
        if p!=points[-1]:points.append(p)
        axial+=row['length'];points.append([r1,axial])
        expected+=math.pi*row['length']*(r0*r0+r0*r1+r1*r1)/3
    points.append([0.,axial])
    model={'version':1,'units':'in','features':[
        {'id':'turned-profile','type':'sketch','name':'Axial turned profile','kind':'polygon','plane':'XZ','points':points},
        {'id':'turned-revolve','type':'revolve','name':'Turned solid','sketch':'turned-profile','angle':360,'operation':'join'}]}
    from .kernel import rebuild
    shape=rebuild(model)
    if not shape.isValid() or len(shape.Solids())!=1 or abs(shape.Volume()-expected)>max(1e-7,expected*1e-7):
        raise ValueError('Native revolve failed analytical volume verification')
    out.update(model=model,volume_mm3=shape.Volume(),expected_volume_mm3=expected)
    return out
