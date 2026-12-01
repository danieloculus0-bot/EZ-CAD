"""Parametric external spur gear. Sampled involute flanks; radial root transitions."""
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
    def xy(r,t): return (r*math.cos(t),r*math.sin(t))
    points=[]
    def put(r,t):
        p=xy(r,t)
        if not points or math.dist(points[-1],p)>1e-9: points.append(p)
    for i in range(z):
        c=i*step; root=angle(start); tip=angle(ra)
        put(rf,c-root)
        for j in range(13):
            r=start+(ra-start)*j/12; put(r,c-angle(r))
        for j in range(1,5): put(ra,c-tip+2*tip*j/4)
        for j in range(12,-1,-1):
            r=start+(ra-start)*j/12; put(r,c+angle(r))
        put(rf,c+root)
        for j in range(1,5): put(rf,c+root+(step-2*root)*j/4)
    if math.dist(points[0],points[-1])<1e-9: points.pop()
    wp=cq.Workplane('XY').polyline(points).close().extrude(d['width'])
    if d['bore']: wp=wp.faces('>Z').workplane().hole(d['bore'])
    s=wp.val()
    if not s.isValid(): raise ValueError('Gear profile did not yield a valid solid')
    return s

def pair(f,g):
    a,b=dimensions(f),dimensions(g)
    if abs(a['module']-b['module'])>1e-8 or abs(a['pressure_angle']-b['pressure_angle'])>1e-8: raise ValueError('Gear pitch and pressure angle must match')
    return {'center_distance_mm':(a['pitch_diameter']+b['pitch_diameter'])/2,'driven_deg_per_driver_deg':-a['teeth']/b['teeth']}
