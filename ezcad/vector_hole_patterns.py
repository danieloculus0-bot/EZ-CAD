"""Reviewable engineering hole-pattern proposals from a scaled vector view."""
import math
import numpy as np
from .hole_callouts import parse_hole_callout


def pattern_from_centers(centers,tolerance_mm=.1):
    p=np.asarray(centers,dtype=float)
    if p.ndim!=2 or p.shape[1]!=2 or not 2<=len(p)<=100 or not np.isfinite(p).all():
        raise ValueError('Supply 2–100 finite 2D centers')
    if type(tolerance_mm) not in (int,float) or not math.isfinite(tolerance_mm) or not 0<tolerance_mm<=10:
        raise ValueError('Invalid pattern tolerance')
    if min(np.linalg.norm(p[i]-p[j]) for i in range(len(p)) for j in range(i))<=tolerance_mm:
        return {'status':'ambiguous_duplicate_centers','review_required':True}
    for axis in (0,1):
        q=p[np.argsort(p[:,axis])]
        spacing=float(np.mean(np.diff(q[:,axis])))
        ideal=q[0]+np.arange(len(q))[:,None]*np.eye(2)[axis]*spacing
        residual=float(np.max(np.linalg.norm(q-ideal,axis=1)))
        if spacing>2*tolerance_mm and residual<=tolerance_mm:
            return {'status':'candidate','type':'linear','axis':'XY'[axis],'count':len(q),
                    'seed_mm':q[0].tolist(),'spacing_mm':spacing,'max_residual_mm':residual,'review_required':True}
    if len(p)>=3:
        radii=np.linalg.norm(p,axis=1)
        radius=float(radii.mean())
        angles=np.arctan2(p[:,1],p[:,0])
        order=np.argsort(angles);angles=angles[order];q=p[order]
        target=angles[0]+np.arange(len(q))*2*np.pi/len(q)
        ideal=radius*np.column_stack((np.cos(target),np.sin(target)))
        residual=float(np.max(np.linalg.norm(q-ideal,axis=1)))
        if radius>2*tolerance_mm and residual<=tolerance_mm:
            return {'status':'candidate','type':'circular','count':len(q),'angle_deg':360.,
                    'seed_mm':ideal[0].tolist(),'radius_mm':radius,'max_residual_mm':residual,'review_required':True}
    return {'status':'no_supported_pattern','review_required':True}


def proposals(profiles, text, outer_id, reference_width_mm, drawing_units, tolerance_mm=.1, reference_length_mm=None, reviewed_associations=None):
    if drawing_units not in ('in','mm'):
        raise ValueError('Confirm drawing units')
    if type(reference_width_mm) not in (int,float) or not math.isfinite(reference_width_mm) or not 0<reference_width_mm<=1e6:
        raise ValueError('Confirm physical reference width')
    if type(tolerance_mm) not in (int,float) or not math.isfinite(tolerance_mm) or not 0<tolerance_mm<=10:
        raise ValueError('Invalid association tolerance')
    if not isinstance(profiles,list) or any(not isinstance(p,dict) or type(p.get('id')) is not int for p in profiles) or len({p['id'] for p in profiles})!=len(profiles):
        raise ValueError('Invalid or duplicate vector profile identities')
    outer=next((p for p in profiles if p['id']==outer_id),None)
    if outer is None or outer['kind']!='rectangle':
        raise ValueError('Select rectangular plate outline')
    x0,y0,x1,y1=outer['bounds_pt']
    if not all(math.isfinite(v) for v in (x0,y0,x1,y1)) or x1<=x0 or y1<=y0:raise ValueError('Invalid plate outline')
    scale=reference_width_mm/(x1-x0)
    inferred_length=(y1-y0)*scale
    scale_check={'status':'single_reference','reference_width_mm':reference_width_mm,
                 'inferred_length_mm':inferred_length}
    if reference_length_mm is not None:
        if type(reference_length_mm) not in (int,float) or not math.isfinite(reference_length_mm) or not 0<reference_length_mm<=1e6:
            raise ValueError('Confirm physical reference length')
        residual=abs(inferred_length-reference_length_mm)
        scale_check.update(status='consistent' if residual<=tolerance_mm else 'conflicting_references',
                           reference_length_mm=reference_length_mm,residual_mm=residual,
                           tolerance_mm=tolerance_mm)
    cx,cy=(x0+x1)/2,(y0+y1)/2
    circles=[]
    for p in profiles:
        if p['kind']!='circle' or p['id']==outer_id:continue
        a,b,c,d=p['bounds_pt']
        if not all(math.isfinite(v) for v in (a,b,c,d)) or c<=a or d<=b:raise ValueError('Invalid circular profile bounds')
        if a<=x0 or b<=y0 or c>=x1 or d>=y1:continue
        if abs((c-a)-(d-b))*scale>tolerance_mm:
            raise ValueError('Circular profile is distorted or not orthographic; verify drawing scale')
        circles.append({'profile_id':p['id'],'diameter_mm':((c-a)+(d-b))*.5*scale,
            'center_mm':[((a+c)/2-cx)*scale,(cy-(b+d)/2)*scale]})
    results=[]
    for line in text.splitlines()[:500]:
        callout=parse_hole_callout(line.strip(),drawing_units)
        if not callout or callout.get('status')!='candidate':continue
        diameter=callout['diameter']['value_mm']
        matches=[c for c in circles if abs(c['diameter_mm']-diameter)<=tolerance_mm]
        count=callout['quantity']
        report={'callout':callout,'circle_candidates':matches,'review_required':True,
                'status':'candidate_count_match' if len(matches)==count else 'ambiguous_count_mismatch',
                'pattern':None,'association_basis':'diameter_count'}
        if len(matches)==count and count>=2:
            report['pattern']=pattern_from_centers([c['center_mm'] for c in matches],tolerance_mm)
        results.append(report)
    # A review is a selection of existing diameter-compatible circles, never
    # a way to supply invented positions or override a callout's quantity.
    if reviewed_associations is not None:
        if not isinstance(reviewed_associations,list) or len(reviewed_associations)>len(results):
            raise ValueError('Invalid reviewed circle associations')
        used_callouts=set(); used_circles=set()
        for entry in reviewed_associations:
            if not isinstance(entry,dict) or set(entry)!={'callout_index','profile_ids'}:
                raise ValueError('Association requires callout index and circle IDs')
            i=entry['callout_index']; ids=entry['profile_ids']
            if type(i) is not int or not 0<=i<len(results) or i in used_callouts:
                raise ValueError('Invalid or repeated callout index')
            report=results[i]
            candidates={c['profile_id']:c for c in report['circle_candidates']}
            if not isinstance(ids,list) or len(ids)!=report['callout']['quantity'] or any(type(k) is not int or k not in candidates for k in ids) or len(set(ids))!=len(ids):
                raise ValueError('Reviewed circles must match stated quantity and diameter')
            if used_circles.intersection(ids):
                raise ValueError('A circle cannot belong to multiple reviewed callouts')
            used_callouts.add(i); used_circles.update(ids)
            matches=[candidates[k] for k in ids]
            report.update(circle_candidates=matches,status='candidate_count_match',
                          association_basis='reviewed_selection',
                          pattern=pattern_from_centers([c['center_mm'] for c in matches],tolerance_mm) if len(matches)>=2 else None)
        # Explicit associations reserve their own circles. Remaining automatic
        # candidates may only use unreserved circles; shared ambiguity still fails closed.
        for i,report in enumerate(results):
            if i in used_callouts:
                continue
            matches=[c for c in report['circle_candidates'] if c['profile_id'] not in used_circles]
            count=report['callout']['quantity']
            report.update(circle_candidates=matches,
                          status='candidate_count_match' if len(matches)==count else 'ambiguous_count_mismatch',
                          pattern=pattern_from_centers([c['center_mm'] for c in matches],tolerance_mm) if len(matches)==count and count>=2 else None)
    for i,a in enumerate(results):
        ids={c['profile_id'] for c in a['circle_candidates']}
        if any(ids & {c['profile_id'] for c in b['circle_candidates']} for j,b in enumerate(results) if j!=i):
            a.update(status='ambiguous_shared_circle_candidates',pattern=None)
    assigned={c['profile_id'] for r in results if r['status']=='candidate_count_match' for c in r['circle_candidates']}
    return {'proposals':results,'unassigned_circle_candidates':[c for c in circles if c['profile_id'] not in assigned],
            'scale_mm_per_pt':scale,'plate_width_mm':reference_width_mm,'plate_length_mm':inferred_length,'scale_check':scale_check,
            'review_required':True,'positions_verified':False,
            'limitations':'Single scaled orthographic vector view only. Diameter/count association is not leader-line proof. No missing features invented; review before native compilation.'}


def native_plate_plan(result, thickness_mm, reviewed=False):
    """Compile only complete, explicitly reviewed plain THRU patterns."""
    if reviewed is not True:raise ValueError('Review all proposed dimensions and positions first')
    if type(thickness_mm) not in (int,float) or not math.isfinite(thickness_mm) or thickness_mm<=0:
        raise ValueError('Confirm plate thickness')
    if result.get('scale_check',{}).get('status')=='conflicting_references':
        raise ValueError('Width and length references disagree; select a correctly scaled orthographic view')
    if result['unassigned_circle_candidates'] or not result['proposals']:
        raise ValueError('Unassigned or missing circles; review the drawing manually')
    from .hole_callouts import hole_plan
    def m(v,basis='inferred'):
        return {'value':float(v),'unit':'mm','basis':basis,'note':'Reviewed scaled vector drawing geometry'}
    measures={'zero':m(0),'length':m(result['plate_length_mm']),'width':m(result['plate_width_mm'],'observed'),'height':m(thickness_mm,'observed')}
    holes=[]
    for i,r in enumerate(result['proposals']):
        call=r['callout']
        if r['status']!='candidate_count_match' or call['hole_kind']!='plain' or not call['through']:
            raise ValueError('Only unambiguous plain through-hole groups supported')
        prefix=f'group{i+1}'
        hp=hole_plan(call,prefix)
        measures.update(hp['measurements'])
        pattern=r['pattern']
        if pattern and pattern['status']=='candidate':
            x,y=pattern['seed_mm']
            hole=hp['hole'];hole.update(x=prefix+'_x',y=prefix+'_y')
            measures[hole['x']]=m(x);measures[hole['y']]=m(y)
            if pattern['type']=='linear':
                measures[prefix+'_spacing']=m(pattern['spacing_mm'])
                hole['pattern']={'type':'linear','count':pattern['count'],'axis':pattern['axis'],'spacing':prefix+'_spacing'}
            else:
                hole['pattern']={'type':'circular','count':pattern['count'],'angle_deg':360}
            holes.append(hole)
        else:
            # Preserve reviewed independent centers; do not invent a pattern.
            for j,c in enumerate(r['circle_candidates']):
                x,y=c['center_mm'];key=f'{prefix}_{j}'
                measures[key+'_x']=m(x);measures[key+'_y']=m(y)
                holes.append({**hp['hole'],'x':key+'_x','y':key+'_y'})
    return {'reviewed':True,'measurements':measures,
            'parts':[{'id':'plate','kind':'plate','dimensions':{'width':'width','length':'length','height':'height'},'holes':holes}],
            'instances':[{'id':'p1','part':'plate','translation':['zero']*3,'rotation_deg':[0,0,0],
                          'placement_basis':'assumed','placement_note':'Centered plate at origin'}]}
