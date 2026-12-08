"""Ephemeral drawing snap targets; never written into the native model or SVG."""
from .drawing_hole_references import references
from .drawing_hole_locations import _center, _datum, AXES


def snap_targets(model, pose, projected, transforms, scale, display_mode, native_rims=None):
    # A wireframe view does not establish visibility.
    if set(pose) != {'part'} or display_mode == 'wireframe':
        return []
    if not any(f.get('type')=='hole' and not f.get('suppressed') for f in model.get('features',[])):
        return []
    targets=[]
    for ref in references(model,pose['part'])['references']:
        try:
            view,p,r=_center(ref,projected)
        except ValueError:
            continue
        if native_rims is not None:
            native_rims.setdefault(view,[]).append((ref['feature_id'],ref['role'],p,r))
        edges=[]
        for i,axis in enumerate(AXES[view]):
            for side in ('min','max'):
                try:
                    q=_datum(projected,view,i,p,side)
                except ValueError:
                    continue
                paths,_,lo,hi=projected[view]
                j=1-i
                boundary=(lo if side=='min' else hi)[i]
                for path in paths:
                    if len(path)==2 and all(abs(v[i]-boundary)<=1e-5 for v in path) and min(v[j] for v in path)-1e-5<=p[j]<=max(v[j] for v in path)+1e-5:
                        edges.append({'axis':axis,'datum':side,'points':[list(transforms[view](v)) for v in path]})
        targets.append({'feature_id':ref['feature_id'],'role':ref['role'],'view':view,
                        'center':list(transforms[view](p)),'radius':r*scale/25.4,
                        'diameter_in':ref['diameter_in'],**({'manufacturing':ref['manufacturing']} if 'manufacturing' in ref else {}),'axes':list(AXES[view]),'datum_edges':edges})
    return targets
