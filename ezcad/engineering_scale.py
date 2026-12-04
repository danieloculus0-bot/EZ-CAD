"""Reviewed planar image scale and engineering nominal dimension hypotheses."""
import math
import re
from statistics import median


PROFILES = {
    'fractional_in': ('in', (1., .5, .25, .125, .0625, .03125, .015625, .001)),
    'decimal_in': ('in', (1., .5, .25, .1, .05, .025, .01, .005, .001)),
    'metric': ('mm', (100., 50., 25., 10., 5., 2.5, 1., .5, .25, .1, .05, .01)),
}
FACTORS = {'mm': 1., 'cm': 10., 'in': 25.4}


def numeric(value, low, high):
    if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError('Invalid finite measurement')
    return float(value)


def nominal_candidates(raw_mm, low_mm, high_mm, profile):
    if not isinstance(profile, str) or profile not in PROFILES:
        raise ValueError('Unknown engineering nominal profile')
    raw_mm = numeric(raw_mm, 1e-9, 1e6)
    low_mm = numeric(low_mm, 0, raw_mm)
    high_mm = numeric(high_mm, raw_mm, 1e6)
    unit, increments = PROFILES[profile]; factor = FACTORS[unit]
    raw, lo, hi = raw_mm/factor, low_mm/factor, high_mm/factor
    options = []; seen = set(); preferred = None; ambiguous = False
    for step in increments:
        first = max(1, math.ceil(lo/step - 1e-10)); last = math.floor(hi/step + 1e-10)
        if last < first: continue
        nearest = min(last, max(first, math.floor(raw/step + .5)))
        if preferred is None and not ambiguous:
            if first == last: preferred = round(nearest*step, 12)
            else: ambiguous = True
        # Show nearest candidates without enumerating huge uncertainty intervals.
        for k in sorted({nearest, max(first, nearest-1), min(last, nearest+1)}, key=lambda k: (abs(k*step-raw), k)):
            value = round(k*step, 12)
            if value in seen: continue
            seen.add(value); options.append({'value': value, 'unit': unit, 'value_mm': value*factor, 'increment': step, 'deviation_mm': value*factor-raw_mm})
    return {'profile': profile, 'suggested_nominal': next((c for c in options if c['value']==preferred), None),
            'nominal_candidates': options[:16], 'status': 'ambiguous_nominal' if ambiguous else 'nominal_candidate' if preferred is not None else 'no_nominal_in_interval'}


def equal_dimension_hypotheses(groups, measurements):
    """Intersect bounds of explicitly reviewed equal-size features.

    Groups are evidence about nominal equality, not an automatic constraint
    or proof that as-built dimensions are identical. Keep individual evidence.
    """
    if not isinstance(groups,list) or len(groups)>32:
        raise ValueError('Supply up to 32 reviewed equal-dimension groups')
    by_id={m['id']:m for m in measurements}
    assigned=set(); group_ids=set(); results=[]
    for group in groups:
        if not isinstance(group,dict) or set(group)!={'id','members'}:
            raise ValueError('Each equal-dimension group needs an ID and member IDs')
        gid=group['id']; members=group['members']
        if not isinstance(gid,str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]{0,47}',gid) or gid in group_ids or gid in by_id:
            raise ValueError('Invalid or duplicate group ID')
        if not isinstance(members,list) or not 2<=len(members)<=64 or any(not isinstance(k,str) or k not in by_id for k in members) or len(set(members))!=len(members) or assigned.intersection(members):
            raise ValueError('Equal-dimension groups require distinct, nonoverlapping target IDs')
        group_ids.add(gid); assigned.update(members)
        rows=[by_id[k] for k in members]
        profile=rows[0]['profile']; feature=rows[0].get('feature')
        if any(m['profile']!=profile or m.get('feature')!=feature for m in rows):
            raise ValueError('Equal-dimension groups must use the same nominal profile and feature kind')
        lo=max(m['interval_mm'][0] for m in rows)
        hi=min(m['interval_mm'][1] for m in rows)
        result={'id':gid,'members':list(members),'profile':profile,
                'review_required':True,'measurement_proposal':None,
                'member_raw_mm':{m['id']:m['raw_mm'] for m in rows},
                'interval_mm':None,'suggested_nominal':None,'nominal_candidates':[]}
        if lo>hi:
            result.update(status='conflicting_equal_dimensions',gap_mm=lo-hi)
        else:
            raw=min(hi,max(lo,median(m['raw_mm'] for m in rows)))
            ranking=nominal_candidates(raw,lo,hi,profile)
            result.update(interval_mm=[lo,hi],consensus_mm=raw,**ranking)
            suggestion=ranking['suggested_nominal']
            if suggestion is not None:
                result['measurement_proposal']={'value':suggestion['value'],'unit':suggestion['unit'],
                    'basis':'inferred','note':'Common nominal hypothesis from reviewed equal-size image spans; not an observed dimension.'}
            if feature=='hole_diameter':
                from .hole_standards import match_hole_diameter
                result['hole_standard']=match_hole_diameter(raw,lo,hi,'metric' if profile=='metric' else 'inch')
        results.append(result)
    return results

def infer(req, width, height, source_digest):
    if req.get('reviewed_planar_geometry') is not True:
        raise ValueError('Confirm reviewed endpoints on the same orthographic or metric-rectified plane')
    if 'components' in req:
        from .mechanical_photo_assembly import infer_components
        return infer_components(req,width,height,source_digest)
    if 'planes' in req:
        from .mechanical_multiplane import infer_planes
        return infer_planes(req,width,height,source_digest)
    if 'rectification' in req:
        from .mechanical_rectify import infer_rectified
        return infer_rectified(req,width,height,source_digest)
    anchors, targets = req.get('anchors'), req.get('targets')
    if not isinstance(anchors, list) or not 1 <= len(anchors) <= 8 or not isinstance(targets, list) or not 1 <= len(targets) <= 64:
        raise ValueError('Provide 1–8 scale anchors and 1–64 target measurements')
    ids=set()
    def span(row):
        if not isinstance(row, dict) or not isinstance(row.get('id'), str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]{0,47}', row['id']) or row['id'] in ids:
            raise ValueError('Invalid or duplicate measurement ID')
        ids.add(row['id']); pts=row.get('endpoints_px')
        if not isinstance(pts,list) or len(pts)!=2 or any(not isinstance(p,list) or len(p)!=2 for p in pts):
            raise ValueError('Provide two reviewed image endpoints')
        points=[[numeric(p[0],0,width-1),numeric(p[1],0,height-1)] for p in pts]
        length=math.dist(*points); error=2*numeric(row.get('endpoint_error_px'),.01,20)
        if length<=error or length<5: raise ValueError('Measurement span is too short for the endpoint uncertainty')
        return points,length,error
    scales=[]; evidence=[]; units=set()
    for row in anchors:
        points,length,error=span(row);unit=row.get('unit')
        if not isinstance(unit,str) or unit not in FACTORS: raise ValueError('Explicit anchor units required')
        value=numeric(row.get('value'),1e-9,1e6/FACTORS[unit]);mm=value*FACTORS[unit]
        uncertainty=numeric(row.get('reference_uncertainty_mm',0),0,mm*.1)
        scales.append((mm/length,(mm-uncertainty)/(length+error),(mm+uncertainty)/(length-error)))
        units.add(unit)
        evidence.append({'id':row['id'],'value':value,'unit':unit,'value_mm':mm,'basis':'observed','endpoints_px':points,'span_px':length,'endpoint_error_px':error/2,'reference_uncertainty_mm':uncertainty})
    lower=max(s[1] for s in scales);upper=min(s[2] for s in scales)
    if lower>upper:raise ValueError('Scale anchors disagree; check perspective, endpoints or stated dimensions')
    scale=min(upper,max(lower,median(s[0] for s in scales)))
    profile=req.get('profile')
    if profile is None:profile='metric' if units<= {'mm','cm'} else 'fractional_in'
    if not isinstance(profile,str) or profile not in PROFILES:raise ValueError('Unknown engineering nominal profile')
    results=[]
    for row in targets:
        feature=row.get('feature')
        if feature not in (None,'hole_diameter'):raise ValueError('Unknown target feature; use hole_diameter or omit')
        points,length,error=span(row);raw=length*scale;lo=(length-error)*lower;hi=(length+error)*upper
        target_profile=row.get('profile',profile)
        ranking=nominal_candidates(raw,lo,hi,target_profile);suggestion=ranking['suggested_nominal']
        proposal=None
        if suggestion is not None:
            proposal={'value':suggestion['value'],'unit':suggestion['unit'],'basis':'inferred','note':f"Image scale estimate {raw:.6g} mm; nominal hypothesis, not a stated dimension; review required."}
        entry={'id':row['id'],'endpoints_px':points,'span_px':length,'endpoint_error_px':error/2,'raw_mm':raw,'interval_mm':[lo,hi],'basis':'inferred','review_required':True,'measurement_proposal':proposal,**ranking}
        if feature=='hole_diameter':
            # Drill, tap-drill and clearance series inside the same propagated interval; never widened.
            from .hole_standards import match_hole_diameter
            entry['feature']=feature
            entry['hole_standard']=match_hole_diameter(raw,lo,hi,'metric' if target_profile=='metric' else 'inch')
        results.append(entry)
    return {'kind':'mechanical_scale_inference','source_sha256':source_digest,'image_size_px':[width,height],
            'anchors':evidence,'scale_mm_per_px':scale,'scale_interval_mm_per_px':[lower,upper],'measurements':results,
            'equal_dimension_groups':equal_dimension_hypotheses(req.get('equal_dimension_groups',[]),results),'review_required':True,
            'limitations':'Same metric-rectified plane only; no unmeasured depth, hidden features or manufacturing tolerance inferred. Intervals propagate supplied endpoint and anchor bounds, not statistical confidence. Nominals and standard hole sizes are hypotheses, never replacements for observed dimensions.'}
