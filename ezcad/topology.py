"""Conservative feature-provenance references for simple rectangular and circular extrusions.

The role is a geometric boundary identity, never an OCCT enumeration index.
Only the explicitly supported history is eligible. Other geometry retains the
legacy exact-match behavior; no nearest-edge fallback is permitted.
"""
import math
from .modeling import reference, resolve

TOL = 1e-5


def _bounds(shape):
    # Analytic bounds, independent of cached tessellation and shape tolerance.
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib
    b = Bnd_Box()
    BRepBndLib.AddOptimal_s(shape.wrapped,b,False,False)
    x,y,z,X,Y,Z = b.Get()
    return [[x,y,z],[X,Y,Z]]


def _simple_context(features, shape):
    active = [f for f in features if not f.get('suppressed')]
    if len(active) != 2 or shape is None:
        return None
    sketch, extrusion = active
    kind = sketch.get('kind')
    if (sketch.get('type') != 'sketch' or kind not in ('rectangle','circle')
            or extrusion.get('type') != 'extrude'
            or extrusion.get('sketch') != sketch.get('id')
            or extrusion.get('operation','join') != 'join'
            or sketch.get('tilt_x',0) or sketch.get('tilt_y',0) or sketch.get('_frame')
            or extrusion.get('taper',0)
            or extrusion.get('extent','one_side') in ('to_face','through_all')):
        return None
    bounds = _bounds(shape)
    lengths = [b-a for a,b in zip(*bounds)]
    if min(lengths) <= 10*TOL or len(shape.Solids()) != 1:
        return None
    plane = sketch.get('plane','XY')
    faces = sorted(f.geomType() for f in shape.Faces())
    edges = sorted(e.geomType() for e in shape.Edges())
    if kind == 'rectangle':
        if faces != ['PLANE']*6 or edges != ['LINE']*12:
            return None
        expected = math.prod(lengths)
        scheme = 'rect-extrusion-v1'
    else:
        axis = {'XY':2,'XZ':1,'YZ':0}[plane]
        radial = [lengths[i] for i in range(3) if i != axis]
        if (faces != ['CYLINDER','PLANE','PLANE'] or edges != ['CIRCLE','CIRCLE','LINE']
                or not math.isclose(radial[0],radial[1],rel_tol=1e-8,abs_tol=TOL)):
            return None
        expected = math.pi*(radial[0]/2)**2*lengths[axis]
        scheme = 'circle-extrusion-v1'
    if not math.isclose(shape.Volume(),expected,rel_tol=1e-7,abs_tol=TOL):
        return None
    return {'source': {'sketch':sketch['id'], 'extrusion':extrusion['id'],
                       'plane':plane,
                       'direction':1 if float(extrusion['distance']) > 0 else -1,
                       **({'extent':extrusion['extent']} if extrusion.get('extent','one_side')!='one_side' else {})},
            'bounds':bounds, 'scheme':scheme}


def prism_context(features, shape):
    """Keep intact base boundaries and full through-hole rims addressable.
    Unsupported history deliberately has no persistent context.
    """
    active = [f for f in features if not f.get('suppressed')]
    if len(active) <= 2:
        return _simple_context(active, shape)
    if shape is None or len(shape.Solids()) != 1:
        return None
    first, extrusion = active[:2]
    if (first.get('type') != 'sketch' or first.get('datum_ref') or first.get('profile_ref') or first.get('face_source')
            or extrusion.get('type') != 'extrude' or extrusion.get('operation','join')!='join'
            or first.get('kind') not in ('rectangle','circle')
            or first.get('tilt_x',0) or first.get('tilt_y',0)
            or extrusion.get('taper',0) or extrusion.get('extent','one_side')!='one_side'):
        return None
    from .kernel import profile
    from .modeling import hole_tool, copies
    base = profile(first).extrude(float(extrusion['distance']), combine=False).val()
    context = _simple_context(active[:2], base)
    if context is None:
        return None
    lo, hi = context['bounds']
    axis = {'XY':2,'XZ':1,'YZ':0}[context['source']['plane']]
    radial = [i for i in range(3) if i != axis]
    sketches = {first['id']: first}
    cut_tools, rings = {}, []
    def register(tool, identity):
        bounds = _bounds(tool)
        a,b = bounds
        lengths = [y-x for x,y in zip(a,b)]
        # Only full circular cylinders aligned with the base normal and
        # spanning both original caps qualify. Blind/stepped holes are not
        # assigned guessed identities.
        if sorted(f.geomType() for f in tool.Faces()) != ['CYLINDER','PLANE','PLANE']:
            return
        if a[axis] > lo[axis]+TOL or b[axis] < hi[axis]-TOL:
            return
        radius = lengths[radial[0]]/2
        if radius <= TOL or not math.isclose(lengths[radial[0]],lengths[radial[1]],abs_tol=TOL):
            return
        if not math.isclose(tool.Volume(),math.pi*radius**2*lengths[axis],rel_tol=1e-7,abs_tol=TOL):
            return
        for side, height in [('min',lo[axis]),('max',hi[axis])]:
            center = [(x+y)/2 for x,y in zip(a,b)]
            center[axis] = height
            if any(center[j]-radius <= lo[j]+TOL or center[j]+radius >= hi[j]-TOL for j in radial):
                continue
            low, high = center.copy(), center.copy()
            for j in radial:
                low[j]-=radius
                high[j]+=radius
            rings.append({'role':identity+[side], 'center':center,
                          'measure':2*math.pi*radius,'bounds':[low,high]})
    for f in active[2:]:
        t=f.get('type')
        if t=='sketch':
            sketches[f['id']]=f
            continue
        if t=='hole' and not f.get('body_target'):
            tool=hole_tool(f)
            cut_tools[f['id']]=tool
            register(tool,[f['id'],'hole',f.get('hole_kind','plain'),f.get('plane','XY'),0])
        elif t=='extrude' and f.get('operation')=='cut' and not f.get('body_target'):
            s=sketches.get(f.get('sketch'))
            if s is None or s.get('datum_ref') or s.get('profile_ref'):
                return None
            tool=profile(s).extrude(float(f['distance']),combine=False).val()
            cut_tools[f['id']]=tool
            register(tool,[f['id'],'cut',s['id'],s.get('plane','XY'),0])
        elif t in ('linear_pattern','circular_pattern','mirror') and f.get('source') in cut_tools and not f.get('body_target'):
            for i,tool in enumerate(copies(f,cut_tools[f['source']]),1):
                register(tool,[f['id'],t,f['source'],f.get('axis','X'),
                               int(f.get('count',2)) if t=='circular_pattern' else 0,i])
        else:
            return None
    context['cut_rings']=rings
    return context


def _ring_matches(ref, obj_bounds, ring):
    try:
        return (ref['kind']=='CIRCLE' and math.dist(ref['center'],ring['center'])<TOL
                and math.isclose(float(ref['measure']),ring['measure'],rel_tol=1e-8,abs_tol=TOL)
                and len(obj_bounds)==len(ring['bounds'])==2
                and all(math.dist(a,b)<TOL for a,b in zip(obj_bounds,ring['bounds'])))
    except (KeyError,ValueError,TypeError):
        return False


def _role(ref, bounds):
    try:
        if len(bounds) != 2 or any(len(v) != 3 for v in bounds) or len(ref['center']) != 3:
            return None
        lo,hi = [[float(x) for x in v] for v in bounds]
        center = [float(x) for x in ref['center']]
        measure = float(ref['measure'])
        if not all(math.isfinite(x) for x in lo+hi+center+[measure]):
            return None
        lengths = [b-a for a,b in zip(lo,hi)]
        if min(lengths) <= 10*TOL:
            return None
        role = []
        for a,b,c in zip(lo,hi,center):
            matches = [label for label,p in [('min',a),('mid',(a+b)/2),('max',b)]
                       if abs(c-p) < TOL]
            if len(matches) != 1:
                return None
            role.append(matches[0])
        varying = [n for n,v in zip(lengths,role) if v == 'mid']
        expected = {'LINE':1,'PLANE':2}.get(ref['kind'])
        if expected is None or len(varying) != expected:
            return None
        if not math.isclose(measure,math.prod(varying),rel_tol=1e-8,abs_tol=TOL):
            return None
        return role
    except (KeyError,TypeError,ValueError,OverflowError):
        return None


def _circle_role(ref,bounds,source):
    try:
        axis = {'XY':2,'XZ':1,'YZ':0}[source['plane']]
        if len(bounds)!=2 or any(len(v)!=3 for v in bounds) or len(ref['center'])!=3:
            return None
        lo,hi = [[float(x) for x in v] for v in bounds]
        center = [float(x) for x in ref['center']]
        measure = float(ref['measure'])
        if not all(math.isfinite(x) for x in lo+hi+center+[measure]):
            return None
        lengths = [b-a for a,b in zip(lo,hi)]
        radial = [i for i in range(3) if i!=axis]
        if min(lengths)<=10*TOL or not math.isclose(lengths[radial[0]],lengths[radial[1]],rel_tol=1e-8,abs_tol=TOL):
            return None
        if any(abs(center[i]-(lo[i]+hi[i])/2)>TOL for i in radial):
            return None
        radius=lengths[radial[0]]/2
        kind=ref['kind']
        if kind=='CYLINDER':
            if abs(center[axis]-(lo[axis]+hi[axis])/2)>TOL:
                return None
            role,expected='wall',2*math.pi*radius*lengths[axis]
        elif kind in ('PLANE','CIRCLE'):
            sides=[name for name,x in [('min',lo[axis]),('max',hi[axis])] if abs(center[axis]-x)<TOL]
            if len(sides)!=1:
                return None
            role=('cap-' if kind=='PLANE' else 'ring-')+sides[0]
            expected=math.pi*radius**2 if kind=='PLANE' else 2*math.pi*radius
        else:
            # A cylinder's seam is not a physical treatment edge.
            return None
        return [role] if math.isclose(measure,expected,rel_tol=1e-8,abs_tol=TOL) else None
    except (KeyError,TypeError,ValueError,OverflowError):
        return None


def _context_role(ref,context):
    if context['scheme']=='rect-extrusion-v1':
        return _role(ref,context['bounds'])
    if context['scheme']=='circle-extrusion-v1':
        return _circle_role(ref,context['bounds'],context['source'])
    return None


def persistent_reference(obj, context):
    ref = reference(obj)
    if context is not None:
        if ref['kind']=='CIRCLE' and context.get('cut_rings'):
            matches=[r for r in context['cut_rings'] if _ring_matches(ref,_bounds(obj),r)]
            if len(matches)==1:
                ref['topology']={'scheme':'through-cut-ring-v1','source':context['source'],
                                 'ring':matches[0]}
                return ref
        role = _context_role(ref,context)
        if role is not None:
            ref['topology'] = {'scheme':context['scheme'], 'source':context['source'],
                               'bounds':context['bounds'], 'role':role}
    return ref


def resolve_persistent(objects, ref, context):
    if not isinstance(ref,dict) or 'topology' not in ref:
        return resolve(objects,ref)
    topology = ref['topology']
    error = 'Selected geometry provenance changed or is ambiguous; reselect'
    if isinstance(topology,dict) and topology.get('scheme')=='through-cut-ring-v1':
        saved=topology.get('ring',{})
        if (context is None or topology.get('source')!=context['source']
                or not isinstance(saved,dict) or not _ring_matches(ref,saved.get('bounds',[]),saved)):
            raise ValueError(error)
        candidates=[r for r in context.get('cut_rings',[]) if r['role']==saved.get('role')]
        if len(candidates)!=1:
            raise ValueError(error)
        ring=candidates[0]
        # A coincident candidate from a second feature is ambiguous, even
        # if the Boolean result contains just one physical edge.
        if sum(_ring_matches({'kind':'CIRCLE','center':ring['center'],'measure':ring['measure']},ring['bounds'],r)
               for r in context['cut_rings'])!=1:
            raise ValueError(error)
        matches=[o for o in objects if _ring_matches(reference(o),_bounds(o),ring)]
        if len(matches)!=1:
            raise ValueError(error)
        return matches[0]
    if (not isinstance(topology,dict) or context is None
            or topology.get('scheme') != context['scheme']
            or topology.get('source') != context['source']):
        raise ValueError(error)
    role = _context_role(ref,{'scheme':topology['scheme'],'source':context['source'],'bounds':topology.get('bounds',[])})
    if role is None or role != topology.get('role'):
        raise ValueError(error)
    matches = [o for o in objects if reference(o)['kind'] == ref['kind']
               and _context_role(reference(o),context) == role]
    if len(matches) != 1:
        raise ValueError(error)
    return matches[0]
