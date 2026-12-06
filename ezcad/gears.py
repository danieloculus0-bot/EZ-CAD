"""Parametric external spur gear. Spline-interpolated involute flanks; radial root transitions."""
import math
import cadquery as cq
from .modeling import val, pos

def dimensions(f):
    z=val(f['teeth'])
    if not z.is_integer() or not 12<=z<=160: raise ValueError('Choose 12–160 teeth')
    z=int(z); m=pos(f['pitch_size'])
    if f.get('pitch_system','module')=='dp': m=25.4/m
    elif f.get('pitch_system','module')!='module': raise ValueError('Unknown pitch system')
    a=math.radians(pos(f.get('pressure_angle',20)))
    if not math.radians(14.5)<=a<=math.radians(30): raise ValueError('Pressure angle 14.5–30 degrees')
    r=z*m/2; rb=r*math.cos(a); ra=r+m; rf=r-1.25*m
    b=val(f.get('backlash',0)); bore=val(f.get('bore',0)); width=pos(f['width'])
    if not 0<=b<math.pi*m/2 or not 0<=bore<2*rf: raise ValueError('Invalid backlash or bore')
    half=math.pi/(2*z)-b/(2*r); inv=lambda x:math.tan(x)-x
    tip=half+inv(a)-inv(math.acos(rb/ra))
    if tip<=0: raise ValueError('Tooth tip vanishes; reduce backlash')
    return dict(teeth=z,module=m,pressure_angle=math.degrees(a),pitch_diameter=2*r,base_diameter=2*rb,outer_diameter=2*ra,root_diameter=2*rf,width=width,bore=bore,half=half,undercut_risk=z<2/math.sin(a)**2)

def gear_solid(f):
    d=dimensions(f); z=d['teeth']; rb=d['base_diameter']/2; ra=d['outer_diameter']/2; rf=d['root_diameter']/2
    start=max(rb,rf); a=math.radians(d['pressure_angle']); step=2*math.pi/z
    def angle(r):
        q=math.acos(min(1,rb/r)); return d['half']+math.tan(a)-a-math.tan(q)+q
    def xy(r,t): return cq.Vector(r*math.cos(t),r*math.sin(t),0)
    edges=[]
    def line(a,b):
        if (a-b).Length>1e-9: edges.append(cq.Edge.makeLine(a,b))
    def arc(r,a,b):
        edges.append(cq.Edge.makeThreePointArc(xy(r,a),xy(r,(a+b)/2),xy(r,b)))
    for i in range(z):
        c=i*step; root=angle(start); tip=angle(ra)
        radii=[start+(ra-start)*j/24 for j in range(25)]
        left=[xy(r,c-angle(r)) for r in radii]
        right=[xy(r,c+angle(r)) for r in reversed(radii)]
        line(xy(rf,c-root),left[0]); edges.append(cq.Edge.makeSpline(left))
        arc(ra,c-tip,c+tip); edges.append(cq.Edge.makeSpline(right))
        line(right[-1],xy(rf,c+root)); arc(rf,c+root,c+step-root)
    wire=cq.Wire.assembleEdges(edges)
    inner=[cq.Wire.makeCircle(d['bore']/2,(0,0,0),(0,0,1))] if d['bore'] else []
    s=cq.Solid.extrudeLinear(wire,inner,(0,0,d['width']))
    if not s.isValid(): raise ValueError('Gear profile did not yield a valid solid')
    return s

def pair(f,g):
    a,b=dimensions(f),dimensions(g)
    if abs(a['module']-b['module'])>1e-8 or abs(a['pressure_angle']-b['pressure_angle'])>1e-8: raise ValueError('Gear pitch and pressure angle must match')
    return {'center_distance_mm':(a['pitch_diameter']+b['pitch_diameter'])/2,'driven_deg_per_driver_deg':-a['teeth']/b['teeth']}


def place_pair(model, gear, mate, parent, driver_id, driven_id, center_mm=(0,0,0), bearing_deg=0):
    """Return an editable external spur gear pair in an existing parent frame.

    Both axes are local +Z. The driver tooth faces the line of centers;
    the driven gap faces it. Face midplanes align even for unequal widths.
    Placement is nominal, not a collision or cutter-profile certification.
    """
    from copy import deepcopy
    from .motion import vector
    info=pair(gear,mate)
    a,b=dimensions(gear),dimensions(mate)
    if model.get('version')!=1: raise ValueError('Unsupported document version')
    features=model.get('features',[])
    if len(features)>198 or any(f.get('type')!='component' for f in features):
        raise ValueError('Gear placement requires an assembly with room for two components')
    ids={f['id'] for f in features}
    if len(ids)!=len(features): raise ValueError('Duplicate component ID')
    if not any(f['id']==parent and not f.get('suppressed') for f in features):
        raise ValueError('Select an active support component')
    if any(not isinstance(i,str) or not i.strip() or i in ids for i in (driver_id,driven_id)) or driver_id==driven_id:
        raise ValueError('Choose two new component IDs')
    x,y,z=vector(center_mm)
    bearing=val(bearing_deg)%360
    theta=math.radians(bearing)
    distance=info['center_distance_mm']
    angle=lambda v: (v+180)%360-180
    driver_phase=angle(bearing)
    driven_phase=angle(bearing+180-180/b['teeth'])
    locations=[(x,y,z),(val(x+distance*math.cos(theta)),val(y+distance*math.sin(theta)),val(z+(a['width']-b['width'])/2))]
    components=[]
    for i,spec,phase,xyz in zip((driver_id,driven_id),(gear,mate),(driver_phase,driven_phase),locations):
        f={**deepcopy(spec),'id':'gear','type':'gear','suppressed':False}
        component={'type':'component','id':i,'name':i,'parent':parent,
                   'document':{'version':1,'features':[f]},'tx':xyz[0],'ty':xyz[1],'tz':xyz[2],'rz':phase,
                   'joint':{'kind':'revolute','axis':[0,0,1],'pivot':list(xyz),'value':0,'min':-180,'max':180}}
        components.append(component)
    ratio=info['driven_deg_per_driver_deg']
    components[1]['joint'].update(min=-180*abs(ratio),max=180*abs(ratio),
        coupling={'kind':'gear','source':driver_id,'driver_teeth':a['teeth'],'driven_teeth':b['teeth']})
    result=deepcopy(model)
    result['features']=deepcopy(features)+components
    return {**info,'model':result,'driver_id':driver_id,'driven_id':driven_id,
            'centers_mm':[list(p) for p in locations],'phase_deg':[driver_phase,driven_phase],
            'placement_basis':'nominal_external_spur','collision_verified':False}
