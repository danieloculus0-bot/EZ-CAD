"""Regenerate exact turned profiles from native scalar length parameters."""
import math


RECIPE_FIELDS={
    'line_arc_tangent': {'turn_left_length','turn_arc_length','turn_start_diameter','turn_junction_diameter','turn_radius'},
    'parallel_axial_equal_radius_blend': {'turn_left_length','turn_blend_length','turn_right_length','turn_start_diameter','turn_radius'},
}


def fields(feature):
    mode=feature.get('turned_recipe')
    if feature.get('type')!='sketch' or feature.get('kind')!='polygon' or feature.get('plane')!='XZ' or not isinstance(mode,str) or mode not in RECIPE_FIELDS:
        raise ValueError('Invalid parametric turned sketch recipe')
    return RECIPE_FIELDS[mode]


def recipe_from_fits(fits,scale,mode):
    left=fits[0]; arc=fits[1]
    result={'turned_recipe':mode,'turn_left_length':left['end'][0]*scale,
            'turn_start_diameter':left['start'][1]*2*scale,'turn_radius':arc['radius_px']*scale}
    if mode=='line_arc_tangent':
        result.update(turn_arc_length=(arc['end'][0]-arc['start'][0])*scale,
                      turn_junction_diameter=left['end'][1]*2*scale,turn_branch=arc['circle'][3])
    elif mode=='parallel_axial_equal_radius_blend':
        result.update(turn_blend_length=(fits[2]['end'][0]-arc['start'][0])*scale,
                      turn_right_length=(fits[3]['end'][0]-fits[3]['start'][0])*scale,
                      turn_branch=1 if fits[3]['end'][1]>left['start'][1] else -1)
    else:raise ValueError('Unknown constrained turned recipe')
    return result


def regenerate(feature):
    """Update the resolved copy only; the recipe is the geometry authority."""
    keys=fields(feature)
    if feature.get('constraints') or feature.get('holes') or feature.get('offset',0)!=0:
        raise ValueError('Parametric turned sketch requires its original axial plane and no extra loops or point constraints')
    v={}
    for key in keys:
        x=feature.get(key)
        if type(x) not in (int,float) or not math.isfinite(x) or not 1e-7<=x<=1e6:
            raise ValueError('Invalid turned dimension: '+key)
        v[key]=float(x)
    sign=feature.get('turn_branch')
    if type(sign) is not int or sign not in (-1,1):raise ValueError('Invalid turned arc branch')
    a=v['turn_left_length']; r=v['turn_start_diameter']/2; R=v['turn_radius']
    def line(z0,r0,z1,r1):
        return {'kind':'line','start':[z0,r0],'mid':[(z0+z1)/2,(r0+r1)/2],'end':[z1,r1]}
    def arc(z0,z1,c,start_radius):
        cz,cr,R,branch=c
        def at(z):
            q=(z-cz)/R
            if abs(q)>=1:raise ValueError('Turned arc crosses a vertical tangent; reduce span or increase radius')
            return cr+branch*R*math.sqrt(1-q*q)
        middle=at((z0+z1)/2);end=at(z1)
        if min(start_radius,middle,end)<=1e-7 or abs(middle-(start_radius+end)/2)<=1e-8:
            raise ValueError('Turned arc is degenerate or crosses the axis')
        # Also check the internal radial extremum if present.
        if z0<cz<z1 and at(cz)<=1e-7:raise ValueError('Turned arc crosses the axis')
        if abs(at(z0)-start_radius)>1e-7:raise ValueError('Turned arc is disconnected')
        return {'kind':'arc','start':[z0,start_radius],'mid':[(z0+z1)/2,middle],
                'end':[z1,end],'circle':c,'radius_px':R}
    if feature['turned_recipe']=='line_arc_tangent':
        j=v['turn_junction_diameter']/2;m=(j-r)/a;q=math.hypot(1,m)
        c=[a+sign*R*m/q,j-sign*R/q,R,sign]
        b=a+v['turn_arc_length']; fits=[line(0.,r,a,j),arc(a,b,c,j)]
    else:
        d=v['turn_blend_length']/2;b=a+2*d;end_z=b+v['turn_right_length']
        if d>=R:raise ValueError('Half blend length must be smaller than the shared radius')
        sag=d*d/(R+math.sqrt(R*R-d*d));end=r+2*sign*sag
        if end<=1e-7:raise ValueError('Turned blend crosses the axis')
        first=arc(a,a+d,[a,r+sign*R,R,-sign],r)
        second=arc(a+d,b,[b,end-sign*R,R,sign],first['end'][1])
        fits=[line(0.,r,a,r),first,second,line(b,second['end'][1],end_z,second['end'][1])]
    if max(fits[-1]['end'])>1e6:raise ValueError('Turned profile exceeds model limits')
    from .mechanical_turned_curves import build_profile
    points,entities,volume=build_profile(fits,1.)
    feature['points']=points
    feature['curve_loops']=[{'anchors':points,'entities':entities}]
    return volume
