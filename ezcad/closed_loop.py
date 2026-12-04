"""Native simultaneous mate graph, persisted separately from directed mates."""
from copy import deepcopy
import warnings
from .assembly_mates import _context,_face,_world,_types
from .modeling import val
from .loop_solver import fit_loop


def solve_loop(model,grounded_ids,mates,accept_underconstrained=False,tolerance_mm=1e-5):
    if model.get('assembly_mates') or model.get('hardware_mates'):
        raise ValueError('Detach directed mates and managed hardware before using a simultaneous graph')
    if (not isinstance(grounded_ids,list) or not grounded_ids or
            any(not isinstance(i,str) for i in grounded_ids) or len(set(grounded_ids))!=len(grounded_ids)):
        raise ValueError('Select explicit grounded component IDs')
    if not isinstance(mates,list) or not 1<=len(mates)<=32:
        raise ValueError('Select 1–32 loop mates')
    if type(accept_underconstrained) is not bool:raise ValueError('Invalid acceptance selection')
    tol=val(tolerance_mm)
    if not 1e-7<=tol<=.01:raise ValueError('Invalid mate tolerance')
    original=deepcopy(model);original.pop('closed_loop',None)
    _,resolved,a=_context(original)
    ground=set(grounded_ids);participants=set();adj={};pairs=[]
    for s in mates:
        if not isinstance(s,dict) or set(s)-{'kind','moving_id','moving_ref','fixed_id','fixed_ref','opposed','offset_mm','angle_deg','side'}:
            raise ValueError('Invalid loop mate')
        i,j=s['moving_id'],s['fixed_id']
        if i==j or i not in a.parts or j not in a.parts:raise ValueError('Select distinct active occurrences')
        participants.update((i,j));adj.setdefault(i,set()).add(j);adj.setdefault(j,set()).add(i)
        g,h=_face(a,resolved,i,s['moving_ref']),_face(a,resolved,j,s['fixed_ref'])
        kind=s.get('kind')
        if kind not in _types(g,h):raise ValueError('Incompatible loop mate geometry')
        if 'opposed' in s and type(s['opposed']) is not bool:raise ValueError('Invalid mate orientation')
        if 'offset_mm' in s and kind!='offset':raise ValueError('Offset only applies to offset mates')
        if kind=='offset':val(s['offset_mm'])
        if kind=='angle' and not 0<=val(s['angle_deg'])<=180:raise ValueError('Angle must be 0–180 degrees')
        if 'side' in s and (kind!='tangent' or g['kind']==h['kind'] or s['side'] not in (-1,1)):
            raise ValueError('Invalid tangent side')
        pairs.append((i,g,j,h,s))
    if not ground<=participants:raise ValueError('Grounded component must participate in the graph')
    reached=set(ground);todo=list(ground)
    while todo:
        for j in adj[todo.pop()]:
            if j not in reached:reached.add(j);todo.append(j)
    if reached!=participants:raise ValueError('Every connected mate group must have a ground')
    moving=sorted(participants-ground)
    if not 1<=len(moving)<=8:raise ValueError('Choose 1–8 movable occurrences')
    for f in original['features']:
        ident=f['id']
        if ident in participants and (f.get('parent') or (f.get('joint') or {}).get('kind','fixed')!='fixed'):
            raise ValueError('Loop solver currently supports fixed-root occurrences only')
        if f.get('parent') in moving:raise ValueError('Detach child joints before loop solving')
    if any(row.get('feature') in moving for row in original.get('parameters',{}).values()):
        raise ValueError('Remove driven placement equations before loop solving')
    poses={i:_world(a,i) for i in participants}
    scale=max([1.]+[max(a.parts[i][0].BoundingBox().xlen,a.parts[i][0].BoundingBox().ylen,
                       a.parts[i][0].BoundingBox().zlen) for i in participants])
    solved,r=fit_loop(poses,moving,pairs,scale,tol)
    r.update(model=None,grounded_ids=list(grounded_ids),moving_ids=moving,
             persistent_mate=False,collision_verified=False)
    if not r['passed']:return r
    if r['remaining_dof'] and not accept_underconstrained:
        r['requires_underconstrained_acceptance']=True;return r
    for f in original['features']:
        if f['id'] not in moving:continue
        R,t=solved[f['id']]
        with warnings.catch_warnings():
            warnings.simplefilter('ignore',UserWarning)
            angles=R.as_euler('xyz',degrees=True)
        f.update(dict(zip(('rx','ry','rz','tx','ty','tz'),map(val,[*angles,*t]))))
    from .kernel import rebuild
    from .motion import Assembly,collisions
    from .parameters import resolve
    evaluated,_=resolve(original)
    shapes=Assembly(evaluated,rebuild).pose()
    hits=[h for h in collisions(shapes) if h['a'] in moving or h['b'] in moving]
    r.update(interferences=hits,collision_verified=not hits)
    if hits:return r
    original['closed_loop']={'version':1,'grounded_ids':list(grounded_ids),'mates':deepcopy(mates),
                              'accept_underconstrained':accept_underconstrained,'tolerance_mm':tol}
    r.update(model=original,persistent_mate=True,atomic=True)
    return r


def refresh_loop(model):
    row=model.get('closed_loop')
    if row is None:return model
    if not isinstance(row,dict) or set(row)!={'version','grounded_ids','mates','accept_underconstrained','tolerance_mm'} or row['version']!=1:
        raise ValueError('Invalid simultaneous mate graph')
    r=solve_loop(model,**{k:v for k,v in row.items() if k!='version'})
    if r['model'] is None:
        if r.get('interferences'):raise ValueError('Closed-loop assembly interference')
        raise ValueError('Closed-loop mates unsolved, conflicting or underconstrained')
    return r['model']


def remove_loop(model):
    r=deepcopy(model);r.pop('closed_loop',None)
    return {'model':r,'persistent_mate':False}
