"""Rigid-body tree kinematics, in mm and degrees. No dynamics or hardware control."""
import itertools
import math
import cadquery as cq
from .modeling import axis, val


def vector(x):
    if not isinstance(x, (list, tuple)) or len(x) != 3:
        raise ValueError('Expected XYZ triple')
    return tuple(val(v) for v in x)


def move(s, steps):
    for kind, a, b, c in steps:
        if kind == 'rotate':
            if c: s = s.rotate(a, b, c)
        elif any(a): s = s.translate(a)
    return s


def validate_occurrence_tree(model):
    """Reject recursive document identities and bound expanded occurrence cost.
    
    Repeated instances on separate branches are allowed. Identity, not filename,
    determines ancestry; legacy untyped nested definitions remain unsupported.
    """
    count = 0
    def visit(doc, ancestors, depth):
        nonlocal count
        if depth > 12:
            raise ValueError('Nested assembly depth exceeds 12')
        identity = doc.get('document_id')
        if identity is not None:
            if not isinstance(identity,str) or len(identity)!=32 or any(c not in '0123456789abcdef' for c in identity):
                raise ValueError('Invalid native source document identity')
            if identity in ancestors:
                raise ValueError('Circular assembly reference')
            ancestors = ancestors | {identity}
        features = doc.get('features', [])
        for f in features:
            if f.get('type')!='component':continue
            count += 1
            if count > 500:
                raise ValueError('Expanded assembly exceeds 500 occurrences')
            child = f.get('document')
            if not isinstance(child,dict):
                raise ValueError('Missing component definition')
            nested = child.get('document_kind')=='assembly' or any(x.get('type')=='component' for x in child.get('features',[]))
            if nested and (child.get('document_kind')!='assembly' or not f.get('source_link')):
                raise ValueError('Nested assemblies require a linked native assembly definition')
            visit(child, ancestors, depth+1)
    visit(model, set(), 0)


class Assembly:
    """Child zero pose and joint pivot/axis are expressed in parent coordinates.
    Parents must precede children. Root components are fixed in world coordinates.
    """
    def __init__(self, model, rebuild):
        if model.get('version') != 1: raise ValueError('Unsupported document version')
        if model.get('component_patterns'):
            from .parameters import resolve
            from .component_patterns import refresh_patterns
            model=refresh_patterns(resolve(model)[0])
        validate_occurrence_tree(model)
        if model.get('mechanical_relationships') is not None:
            from .mechanical_relationships import apply
            model,_=apply(model)
        features = model.get('features', [])
        if len(features) > 200: raise ValueError('Maximum 200 features')
        if len({f['id'] for f in features}) != len(features): raise ValueError('Duplicate feature ID')
        self.parts = {}
        self.couplings = {}
        for f in features:
            if f.get('suppressed'): continue
            if f['type'] != 'component': raise ValueError('Assembly supports components only')
            parent = f.get('parent') or None
            if parent is not None and parent not in self.parts: raise ValueError('Parent must be an earlier active component')
            joint = f.get('joint') or {'kind':'fixed'}
            kind = joint.get('kind','fixed')
            if kind not in ('fixed','revolute','slider','cylindrical'): raise ValueError('Unsupported joint type')
            if kind != 'fixed' and parent is None: raise ValueError('Moving joint requires a parent')
            p = vector(joint.get('pivot',[0,0,0])); d = vector(joint.get('axis',[0,0,1])); length=math.hypot(*d)
            if length < 1e-9: raise ValueError('Joint axis cannot be zero')
            d = tuple(x/length for x in d)
            # Sliders use millimetres, not an angular default. Unspecified
            # travel is unconstrained within the kernel's numeric domain.
            # Explicit limits from existing documents retain their meaning.
            default_limit = 1e6 if kind == 'slider' else 180 if kind == 'revolute' else 0
            if kind=='cylindrical':
                from .cylindrical_joint import coordinates,checked
                if joint.get('coupling'):raise ValueError('Cylindrical joints do not support scalar coupling')
                lo=coordinates(joint.get('min'));hi=coordinates(joint.get('max'))
                q=checked(joint.get('value'),lo,hi)
            else:
                q=val(joint.get('value',0))
                lo=val(joint.get('min',-default_limit))
                hi=val(joint.get('max',default_limit))
                if lo>hi or not lo<=q<=hi: raise ValueError('Joint value outside limits')
                if kind=='fixed' and q!=0: raise ValueError('Fixed joint must have zero value')
            coupling=joint.get('coupling')
            if coupling:
                from .mechanisms import coupling_factor
                source=coupling['source']
                if source not in self.parts or self.parts[source][2]=='fixed' or kind=='fixed': raise ValueError('Coupling requires an earlier moving source and moving driven joint')
                factor=coupling_factor(coupling,self.parts[source][2],kind)
                self.couplings[f['id']]=(source,factor,val(coupling.get('offset',0)))
            doc=f['document']
            link=f.get('source_link')
            if link is not None:
                if (not isinstance(link,dict) or set(link)!={'document_id','filename'}
                        or not isinstance(link['document_id'],str)
                        or len(link['document_id'])!=32
                        or any(c not in '0123456789abcdef' for c in link['document_id'])
                        or not isinstance(link['filename'],str) or not link['filename']
                        or doc.get('document_id')!=link['document_id']
                        or doc.get('document_kind') not in ('part','assembly')):
                    raise ValueError('Linked source identity is missing or mismatched; locate the original native document')
            if 'grounded' in f and type(f['grounded']) is not bool:
                raise ValueError('Invalid occurrence grounding state')
            if f.get('grounded') and (parent is not None or kind!='fixed'):
                raise ValueError('Grounded occurrences must be rigid root components')
            s=rebuild(doc)
            if s is None: raise ValueError('Empty component')
            base=[('rotate',(0,0,0),axis(a),val(f.get(k,0))) for a,k in [('X','rx'),('Y','ry'),('Z','rz')]]
            base.append(('translate',tuple(val(f.get(k,0)) for k in ('tx','ty','tz')),None,None))
            self.parts[f['id']]=(s,parent,kind,p,d,q,lo,hi,base)
        if not self.parts: raise ValueError('Empty assembly')
        self.closure=None
        if 'loop_closure' in model:
            from .loop_closure import Closure
            self.closure=Closure(self,model['loop_closure'])

    def travel_limits(self, driver):
        """Intersect independent travel with all affine downstream constraints.

        Propagate intervals backward through the acyclic coupling graph.
        Values use each joint's native units (degrees or millimetres).
        """
        if driver not in self.parts or driver in self.couplings or self.parts[driver][2]=='fixed':
            raise ValueError('Select an independent movable joint')
        limits = {fid: (item[6], item[7]) for fid, item in self.parts.items()}
        # Only descendants of this driver can restrict its travel.
        affected = {driver}
        for fid, (source, factor, offset) in self.couplings.items():
            if source in affected:
                affected.add(fid)
        for fid, (source, factor, offset) in reversed(list(self.couplings.items())):
            if fid not in affected:
                continue
            lo, hi = limits[fid]
            if factor == 0:
                if not lo <= offset <= hi:
                    raise ValueError('No feasible coupled joint travel')
                continue
            a, b = sorted(((lo-offset)/factor, (hi-offset)/factor))
            lower, upper = limits[source]
            limits[source] = max(lower, a), min(upper, b)
            if limits[source][0] > limits[source][1]:
                raise ValueError('No feasible coupled joint travel')
        return limits[driver]

    def frames(self, overrides=None):
        if self.closure is not None:
            frames,values,_=self.closure.solve(overrides);return frames,values
        return self._tree_frames(overrides)

    def _tree_frames(self, overrides=None):
        overrides=overrides or {}; frames={}; values={}
        if set(overrides)-self.parts.keys(): raise ValueError('Unknown driven component')
        for fid,(s,parent,kind,p,d,q,lo,hi,base) in self.parts.items():
            if kind=='cylindrical':
                from .cylindrical_joint import checked
                q=checked(overrides.get(fid,q),lo,hi);values[fid]=q
                local=list(base)
                local.append(('rotate',p,tuple(a+b for a,b in zip(p,d)),q['rotation_deg']))
                local.append(('translate',tuple(x*q['translation_mm'] for x in d),None,None))
                frames[fid]=local+frames.get(parent,[])
                continue
            if fid in self.couplings:
                if fid in overrides: raise ValueError('Cannot independently drive a coupled joint')
                source,factor,offset=self.couplings[fid]; q=val(values[source]*factor+offset)
            else: q=val(overrides.get(fid,q))
            values[fid]=q
            if not lo<=q<=hi or (kind=='fixed' and q!=0): raise ValueError('Joint value outside limits')
            local=list(base)
            if kind=='revolute': local.append(('rotate',p,tuple(a+b for a,b in zip(p,d)),q))
            elif kind=='slider': local.append(('translate',tuple(x*q for x in d),None,None))
            frames[fid]=local+frames.get(parent,[])
        return frames,values

    def pose(self, overrides=None):
        frames,_=self.frames(overrides)
        return {fid:move(part[0],frames[fid]) for fid,part in self.parts.items()}

    def compound(self, overrides=None):
        return cq.Compound.makeCompound(list(self.pose(overrides).values()))


def collisions(shapes,tolerance=1e-6):
    tol=val(tolerance)
    if tol<0: raise ValueError('Negative interference tolerance')
    hits=[]
    for (a,s),(b,t) in itertools.combinations(shapes.items(),2):
        x,y=s.BoundingBox(),t.BoundingBox()
        if any(getattr(x,k+'max')<=getattr(y,k+'min') or getattr(y,k+'max')<=getattr(x,k+'min') for k in ('x','y','z')): continue
        volume=s.intersect(t).Volume()
        if not math.isfinite(volume) or volume<0:raise ValueError('Invalid interference volume; scan cannot certify clearance')
        if volume>tol: hits.append({'a':a,'b':b,'volume_mm3':volume})
    return hits


def scan(assembly,driver,start,end,samples,tolerance=1e-6):
    if driver not in assembly.parts or assembly.parts[driver][2] not in ('slider','revolute'): raise ValueError('Select a movable joint')
    if type(samples) is not int or not 2<=samples<=101: raise ValueError('Choose 2–101 samples')
    if len(assembly.parts)>30 or samples*len(assembly.parts)*(len(assembly.parts)-1)//2>10000: raise ValueError('Motion scan exceeds pair budget')
    start,end=val(start),val(end); frames=[]
    lo,hi=assembly.travel_limits(driver)
    if not (lo<=start<=hi and lo<=end<=hi):
        raise ValueError('Motion scan outside limits of coupled joints')
    # Validate the requested endpoints before any geometry/intersection work.
    assembly.frames({driver:start}); assembly.frames({driver:end})
    for i in range(samples):
        q=start if i==0 else end if i==samples-1 else start+(end-start)*i/(samples-1)
        shapes=assembly.pose({driver:q}); hits=collisions(shapes,tolerance)
        frames.append({'value':q,'interferences':hits,'centers_mm':{k:list(s.Center().toTuple()) for k,s in shapes.items()}})
    overlaps=[(f['value'],h) for f in frames for h in f['interferences']]
    worst=max(overlaps,key=lambda x:x[1]['volume_mm3']) if overlaps else None
    return {'driver':driver,'frames':frames,'passed':not overlaps,'sampled_only':True,
            'interfering_frames':sum(bool(f['interferences']) for f in frames),
            'worst_interference':({'value':worst[0],**worst[1]} if worst else None)}
