"""Explicit associative sketch-plane and parallel profile dependencies."""
import math
PLANES={'XY','XZ','YZ'}

def length(value):
    v=float(value)
    if not math.isfinite(v) or abs(v)>1e6:
        raise ValueError('Invalid datum distance')
    return v

def materialize(features):
    planes, sketches, out = {}, {}, []
    for f in features:
        if f.get('suppressed'):
            out.append(f)
            continue
        f=dict(f)
        if f.get('type')=='datum_plane':
            base=f.get('plane','XY')
            offset=length(f.get('offset',0))
            ref=f.get('datum_ref')
            if ref:
                if ref not in planes:
                    raise ValueError('Datum parent must be an earlier active construction plane')
                base,parent=planes[ref]
                offset=length(parent+offset)
            if base not in PLANES:
                raise ValueError('Invalid datum plane')
            planes[f['id']]=(base,offset)
        elif f.get('type')=='sketch':
            ref=f.get('datum_ref')
            if ref:
                if ref not in planes:
                    raise ValueError('Sketch datum must be an earlier active construction plane')
                base,parent=planes[ref]
                f['plane']=base
                f['offset']=length(parent+length(f.get('offset',0)))
            ref=f.get('profile_ref')
            if ref:
                source=sketches.get(ref)
                if (source is None or source.get('kind')!=f.get('kind')
                        or source.get('plane','XY')!=f.get('plane','XY')
                        or f.get('kind') not in ('rectangle','circle')):
                    raise ValueError('Projected profile requires an earlier active parallel rectangle or circle of the same kind')
                for key in (('x','y','r') if f['kind']=='circle' else ('x','y','w','h')):
                    f[key]=source[key]
            sketches[f['id']]=f
        out.append(f)
    return out,planes,sketches
