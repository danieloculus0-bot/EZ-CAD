"""Fit reviewed line and circular-arc spans of a symmetric turned silhouette."""
import hashlib,json,math
import numpy as np
from scipy.integrate import quad
from .mechanical_candidate_native import number


def circle(points):
    p=np.asarray(points,dtype=float); origin=p.mean(axis=0); q=p-origin
    z,r=q.T; a=np.column_stack((2*z,2*r,np.ones(len(p))))
    if np.linalg.matrix_rank(a)<3 or np.linalg.cond(a)>1e6:
        raise ValueError('Circular radius is poorly resolved')
    cz,cr,k=np.linalg.lstsq(a,z*z+r*r,rcond=None)[0]
    radius=math.sqrt(max(0.,k+cz*cz+cr*cr)); c=origin+[cz,cr]
    sign=1 if np.mean(p[:,1]-c[1])>0 else -1
    return float(c[0]),float(c[1]),radius,sign


def radial(c,z):
    cz,cr,r,sign=c; term=r*r-(np.asarray(z)-cz)**2
    if np.any(term < -1e-7*r*r):raise ValueError('Arc extends beyond its resolved branch')
    return cr+sign*np.sqrt(np.maximum(term,0))


def fit_curves(mask,segments,tol):
    if mask.ndim!=2 or min(mask.shape)<5 or mask.shape[1]>12000:
        raise ValueError('Invalid axial silhouette crop')
    radii=[]; centers=[]
    for col in mask.T:
        idx=np.flatnonzero(col)
        if len(idx)<5 or idx[-1]-idx[0]+1!=len(idx):raise ValueError('Unresolved axial opening')
        radii.append(len(idx)/2); centers.append((idx[0]+idx[-1])/2)
    if max(abs(c-np.median(centers)) for c in centers)>tol:
        raise ValueError('Silhouette is not symmetric about a common axis')
    if not isinstance(segments,list) or not 1<=len(segments)<=16:raise ValueError('Review one to sixteen axial curve spans')
    y=np.asarray(radii); x=np.arange(len(y))+.5; a=0; fits=[]
    for row in segments:
        if not isinstance(row,dict) or set(row)!={'end_px','kind'}:raise ValueError('Specify curve kind and axial end pixel')
        b=row['end_px'];kind=row['kind']
        if type(b) is not int or not a+max(8,4*tol)<=b<=len(y) or kind not in ('line','arc'):
            raise ValueError('Invalid or too short axial curve span')
        q=np.column_stack((x[a:b],y[a:b])); middle=(a+b)/2
        if kind=='line':
            m,k=np.polyfit(q[:,0],q[:,1],1); vals=[float(m*z+k) for z in (a,middle,b)]
        else:
            c=circle(q); vals=radial(c,[a,middle,b]).tolist()
            if abs(vals[1]-(vals[0]+vals[2])/2)<=2*tol:
                raise ValueError('Arc sagitta is below raster resolution')
        fits.append({'kind':kind,'start':[float(a),vals[0]],'mid':[middle,vals[1]],'end':[float(b),vals[2]]})
        a=b
    if a!=len(y):raise ValueError('Curve spans must cover entire silhouette')
    for a,b in zip(fits,fits[1:]):
        if abs(a['end'][1]-b['start'][1])>2*tol:raise ValueError('Discontinuous curve junction')
        v=(a['end'][1]+b['start'][1])/2;a['end'][1]=b['start'][1]=v
    for f in fits:
        a,b=int(f['start'][0]),int(f['end'][0]); r0,r1=f['start'][1],f['end'][1]
        if f['kind']=='arc':
            c=circle([f['start'],f['mid'],f['end']]); pred=radial(c,x[a:b]); dense=radial(c,np.linspace(a,b,257))
            f['radius_px']=c[2];f['circle']=list(c)
        else:
            pred=r0+(r1-r0)*(x[a:b]-a)/(b-a);dense=[r0,r1]
        err=float(np.max(abs(pred-y[a:b])))
        if min(dense)<=0 or err>tol:raise ValueError('Curve exceeds raster fit allowance')
        f['max_radial_residual_px']=err
    return fits


def build_profile(fits,scale):
    def point(p):return [p[1]*scale,p[0]*scale]
    points=[[0.,0.],point(fits[0]['start'])];entities=[]
    def line(a,b):
        if a!=b:entities.append({'kind':'line','start':a,'end':b})
    line(*points);volume=0.
    for f in fits:
        a,b=point(f['start']),point(f['end']);points.append(b)
        if f['kind']=='arc':
            entities.append({'kind':'arc','start':a,'mid':point(f['mid']),'end':b})
            val=quad(lambda z:math.pi*float(radial(f['circle'],z))**2,f['start'][0],f['end'][0],epsabs=1e-7,epsrel=1e-10)[0]
            volume+=val*scale**3
        else:
            line(a,b);volume+=math.pi*(b[1]-a[1])*(a[0]**2+a[0]*b[0]+b[0]**2)/3
    end=[0.,points[-1][1]];line(points[-1],end);points.append(end);line(end,points[0])
    return points,entities,volume


def reconstruct_curves(crop,req,receipt,region,axis,tolerance):
    ref=req.get('reference_length')
    if not isinstance(ref,dict) or ref.get('unit') not in ('mm','in'):
        raise ValueError('Supply stated overall shaft length and units')
    factor=25.4 if ref['unit']=='in' else 1.
    length=number(ref.get('value'),1e-6,1e6/factor)*factor
    uncertainty=number(ref.get('uncertainty_mm',0),0,length*.1)
    scale=length/crop.shape[1]
    from .mechanical_turned_auto import discover_spans,junctions
    from .engineering_scale import nominal_candidates,PROFILES
    spans=req.get('reviewed_segments_px')
    automatic=spans is None
    if automatic:
        spans=discover_spans(crop,tolerance,circle,radial)
    fits=fit_curves(crop,spans,tolerance)
    tangent_limit=number(req.get('tangent_limit_deg',5),.01,15)
    exact=req.get('enforce_exact_tangent',False)
    if type(exact) is not bool:raise ValueError('Invalid exact tangency option')
    fixed=req.get('fixed_radius_mm')
    if fixed is not None:
        if not exact:raise ValueError('Fixed radius requires exact tangent fitting')
        fixed=number(fixed,1e-6,1e6)
    search=number(req.get('junction_search_px',12),1,100)
    constraint_mode=None
    if exact:
        if [f['kind'] for f in fits]==['line','arc','arc','line']:
            from .mechanical_turned_blend import parallel_blend
            fits=parallel_blend(crop,fits,tolerance,None if fixed is None else fixed/scale,search)
            constraint_mode='parallel_axial_equal_radius_blend'
        else:
            from .mechanical_turned_tangent import tangent_fit
            fits=tangent_fit(crop,fits,tolerance,None if fixed is None else fixed/scale,search)
            constraint_mode='line_arc_tangent'
    transitions=junctions(fits,tangent_limit)
    if exact and any(j['angle_mismatch_deg']>1e-7 for j in transitions):
        raise ValueError('Exact tangent constraint did not converge')
    require_tangent=req.get('require_tangent_junctions',False)
    if type(require_tangent) is not bool:raise ValueError('Invalid tangent review option')
    profile=req.get('profile','fractional_in' if ref['unit']=='in' else 'metric')
    if not isinstance(profile,str) or profile not in PROFILES:raise ValueError('Unknown engineering nominal profile')
    allowance=req.get('radius_nominal_search_mm')
    if allowance is not None:allowance=number(allowance,0,1e5)
    segments=[]
    for f in fits:
        radius=f['radius_px']*scale if f['kind']=='arc' else None
        item={'kind':f['kind'],'axial_span_mm':[f['start'][0]*scale,f['end'][0]*scale],
              'radius_mm':radius,'max_radial_residual_mm':f['max_radial_residual_px']*scale}
        if radius is not None and allowance is not None:
            item['radius_nominal_hypotheses']=nominal_candidates(radius,max(0,radius-allowance),min(1e6,radius+allowance),profile)
        segments.append(item)
    points,entities,expected=build_profile(fits,scale)
    payload={'source_sha256':receipt['source_sha256'],'region_id':region['id'],
             'bounds_px':region['bounds_px'],'axis':axis,'scale_mm_per_px':scale,
             'reference_uncertainty_mm':uncertainty,'tolerance_px':tolerance,
             'entities':entities,'proposed_segments_px':spans,'automatic_segmentation':automatic,
             'tangent_limit_deg':tangent_limit,'require_tangent_junctions':require_tangent,
             'radius_nominal_search_mm':allowance,'nominal_profile':profile,
             'enforce_exact_tangent':exact,'fixed_radius_mm':fixed,'junction_search_px':search,
             'constraint_mode':constraint_mode}
    digest=hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
    out={'kind':'mechanical_turned_profile','profile_mode':'circular_curves',**payload,
         'fit_sha256':digest,'segments':segments,'junctions':transitions,
         'review_required':True,'limitations':'Continuous line/arc candidates only. Automatic segmentation uses a bounded grid and may require manual span review. Exact tangent mode constrains one line followed by one arc, or a line-arc-arc-line S blend with parallel axial lands and equal arc radii, optionally with an explicitly fixed radius. Other junctions are measured, not constrained. Radius nominal search allowance is user supplied, not radius uncertainty; no implicit snapping. No vertical shoulders, hidden bores or threads inferred.'}
    if req.get('reviewed_native_revolve') is not True:return out
    if req.get('expected_fit_sha256')!=digest:
        raise ValueError('Curve fit changed since review')
    if require_tangent and any(j['status']!='tangent_candidate' for j in transitions):
        raise ValueError('Curve junction exceeds reviewed tangent angle limit')
    fit={'anchors':points,'entities':entities}
    model={'version':1,'units':'in','features':[
       {'id':'turned-profile','type':'sketch','name':'Circular axial profile','kind':'polygon',
        'plane':'XZ','points':points,'curve_loops':[fit]},
       {'id':'turned-revolve','type':'revolve','name':'Curved turned solid','sketch':'turned-profile',
        'angle':360,'operation':'join'}]}
    if constraint_mode is not None:
        from .mechanical_turned_parametric import recipe_from_fits, fields, regenerate
        sketch=model['features'][0]
        sketch.update(recipe_from_fits(fits,scale,constraint_mode))
        recipe_volume=regenerate(sketch)
        if abs(recipe_volume-expected)>max(1e-7,expected*1e-7):
            raise ValueError('Parametric recipe does not reproduce reviewed curve fit')
        model['parameters']={key.removeprefix('turn_'):{
            'feature':sketch['id'],'field':key,'expression':''} for key in sorted(fields(sketch))}
    from .kernel import rebuild
    shape=rebuild(model)
    if not shape.isValid() or len(shape.Solids())!=1 or abs(shape.Volume()-expected)>max(1e-7,expected*1e-7):
        raise ValueError('Native curved revolve failed independent volume integration')
    out.update(model=model,volume_mm3=shape.Volume(),integrated_volume_mm3=expected)
    return out
