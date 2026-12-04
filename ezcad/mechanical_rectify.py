"""Metric planar measurement through a reviewed four-corner projective map.

No image persistence, inferred camera intrinsics, or off-plane dimensions.
Calibration uncertainty is an explicit caller-supplied per-point allowance;
four exact correspondences do not independently measure calibration accuracy.
"""
import math
import re
import numpy as np


def infer_rectified(req,width,height,source_digest):
    from .engineering_scale import (numeric, FACTORS, PROFILES,
                                    nominal_candidates, equal_dimension_hypotheses)
    if req.get('reviewed_planar_geometry') is not True:
        raise ValueError('Confirm reviewed coplanar reference and target endpoints')
    if req.get('anchors'):
        raise ValueError('Use either planar scale anchors or a rectangular perspective reference')
    cal=req['rectification']
    if not isinstance(cal,dict):
        raise ValueError('Supply rectangular perspective reference')
    unit=cal.get('unit')
    if unit not in ('in','mm','cm'):
        raise ValueError('Explicit reference units required')
    w=numeric(cal.get('width'),1e-6,1e6/FACTORS[unit])*FACTORS[unit]
    h=numeric(cal.get('height'),1e-6,1e6/FACTORS[unit])*FACTORS[unit]
    allowance=numeric(cal.get('calibration_allowance_mm'),0,min(w,h)*.1)

    def point(p):
        if not isinstance(p,list) or len(p)!=2:
            raise ValueError('Supply reviewed image point')
        return np.array([numeric(p[0],0,width-1),numeric(p[1],0,height-1)])

    corners=cal.get('corners_px')
    if not isinstance(corners,list) or len(corners)!=4:
        raise ValueError('Supply four ordered rectangular reference corners')
    src=np.array([point(p) for p in corners])
    edges=np.roll(src,-1,axis=0)-src
    def cross(a,b):
        return a[0]*b[1]-a[1]*b[0]
    turns=[cross(edges[i],edges[(i+1)%4]) for i in range(4)]
    if min(np.linalg.norm(edges,axis=1))<5 or not (min(turns)>0 or max(turns)<0):
        raise ValueError('Reference corners must form an ordered convex quadrilateral')
    # Normalize coordinates before solving so the conditioning test is
    # independent of image resolution and physical measurement units.
    origin=src.mean(axis=0)
    norm=float(np.max(np.linalg.norm(src-origin,axis=1)))
    q=(src-origin)/norm
    rows=[]; rhs=[]
    for (x,y),(u,v) in zip(q,[(0,0),(1,0),(1,1),(0,1)]):
        rows.extend([[x,y,1,0,0,0,-u*x,-u*y],
                     [0,0,0,x,y,1,-v*x,-v*y]])
        rhs.extend([u,v])
    if np.linalg.cond(rows)>1e5:
        raise ValueError('Perspective reference is too poorly conditioned')
    matrix=np.append(np.linalg.solve(rows,rhs),1.).reshape(3,3)
    denominators=np.column_stack((q,np.ones(4)))@matrix[2]
    if min(denominators)<=1e-6:
        raise ValueError('Perspective reference crosses a projective horizon')

    def mapped(p):
        z=matrix@np.append((p-origin)/norm,1.)
        if z[2]<=1e-6:
            raise ValueError('Point crosses a projective horizon')
        return z[:2]/z[2]*[w,h]

    sign=1 if turns[0]>0 else -1
    def inside(p):
        return all(sign*cross(e,p-a)>=-1e-7 for a,e in zip(src,edges))

    def endpoint(p,error):
        # A projective map of a convex rectangle with positive denominator
        # lies in the convex hull of its mapped corners. The largest
        # corner displacement therefore bounds endpoint pick error for
        # this fixed map. Add the separately stated calibration allowance.
        box=[p+np.array([dx,dy]) for dx in (-error,error) for dy in (-error,error)]
        if not all(inside(v) for v in box):
            raise ValueError('Target uncertainty extends outside the calibrated reference')
        center=mapped(p)
        radius=max(float(np.linalg.norm(mapped(v)-center)) for v in box)
        return center,radius+allowance

    targets=req.get('targets')
    if not isinstance(targets,list) or not 1<=len(targets)<=64:
        raise ValueError('Provide 1–64 target measurements')
    profile=req.get('profile','fractional_in' if unit=='in' else 'metric')
    if not isinstance(profile,str) or profile not in PROFILES:
        raise ValueError('Unknown engineering nominal profile')
    seen=set(); results=[]
    for row in targets:
        if not isinstance(row,dict) or not isinstance(row.get('id'),str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]{0,47}',row['id']) or row['id'] in seen:
            raise ValueError('Invalid or duplicate measurement ID')
        seen.add(row['id'])
        pts=row.get('endpoints_px')
        if not isinstance(pts,list) or len(pts)!=2:
            raise ValueError('Provide two reviewed image endpoints')
        p,q=[point(p) for p in pts]
        error=numeric(row.get('endpoint_error_px'),.01,20)
        if math.dist(p,q)<max(5,2*error):
            raise ValueError('Measurement span is too short for the endpoint uncertainty')
        a,ea=endpoint(p,error); b,eb=endpoint(q,error)
        raw=float(np.linalg.norm(a-b)); delta=ea+eb
        if raw<=delta:
            raise ValueError('Rectified measurement is too short for its uncertainty')
        lo,hi=raw-delta,raw+delta
        target_profile=row.get('profile',profile)
        ranking=nominal_candidates(raw,lo,hi,target_profile)
        suggested=ranking['suggested_nominal']
        feature=row.get('feature')
        if feature not in (None,'hole_diameter'):
            raise ValueError('Unknown target feature; use hole_diameter or omit')
        entry={'id':row['id'],'endpoints_px':pts,'rectified_endpoints_mm':[a.tolist(),b.tolist()],
               'endpoint_error_px':error,'raw_mm':raw,'interval_mm':[lo,hi],
               'basis':'inferred','review_required':True,'measurement_proposal':None,**ranking}
        if suggested is not None:
            entry['measurement_proposal']={'value':suggested['value'],'unit':suggested['unit'],
                  'basis':'inferred','note':'Rectified planar image nominal hypothesis; review required.'}
        if feature=='hole_diameter':
            from .hole_standards import match_hole_diameter
            entry['feature']=feature
            entry['hole_standard']=match_hole_diameter(raw,lo,hi,'metric' if target_profile=='metric' else 'inch')
        results.append(entry)
    return {'kind':'mechanical_scale_inference','source_sha256':source_digest,
            'image_size_px':[width,height],'method':'rectangular_perspective_reference',
            'rectification':{'corners_px':corners,'width_mm':w,'height_mm':h,
                'calibration_allowance_mm':allowance,'origin_px':origin.tolist(),
                'normalization_px':norm,'normalized_homography':matrix.tolist(),
                'independent_calibration_verified':False},
            'measurements':results,'review_required':True,
            'equal_dimension_groups':equal_dimension_hypotheses(req.get('equal_dimension_groups',[]),results),
            'limitations':'Only reviewed coplanar points inside the reference; no depth or hidden geometry. Endpoint bounds assume a fixed projective map plus the supplied calibration allowance. Four corners alone do not validate lens distortion or calibration uncertainty.'}
