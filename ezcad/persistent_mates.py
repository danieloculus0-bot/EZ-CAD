"""Persistent acyclic assembly mates; staged, atomic document regeneration.

This is a directed solve, not a simultaneous closed-loop mechanism solver.
Each moving root has one record containing all its constraints.
"""
from copy import deepcopy

def _ordered(records):
    if not isinstance(records,list) or len(records)>20:
        raise ValueError('Invalid assembly mate table (maximum 20 records)')
    by={}
    for row in records:
        if not isinstance(row,dict) or set(row)!={'version','moving_id','mates','accept_underconstrained','tolerance_mm'} or row['version']!=1:
            raise ValueError('Invalid assembly mate record')
        moving=row['moving_id']
        if not isinstance(moving,str) or not moving or moving in by:
            raise ValueError('Duplicate or invalid moving component')
        if not isinstance(row['mates'],list) or not 1<=len(row['mates'])<=12:
            raise ValueError('Select 1–12 mates per component')
        if any(not isinstance(s,dict) or not isinstance(s.get('fixed_id'),str) for s in row['mates']):
            raise ValueError('Invalid mate target')
        by[moving]=row
    visiting=set();done=set();order=[]
    def visit(ident):
        if ident in visiting:raise ValueError('Circular assembly mate dependency')
        if ident in done:return
        visiting.add(ident)
        for spec in by[ident]['mates']:
            target=spec['fixed_id']
            if target in by:visit(target)
        visiting.remove(ident);done.add(ident);order.append(by[ident])
    for ident in by:visit(ident)
    return order

def refresh_mates(model, *, diagnostics=None):
    records=model.get('assembly_mates',[])
    if not records:return model
    from .assembly_mates import solve
    order=_ordered(records)
    working=deepcopy(model)
    working.pop('assembly_mates',None)
    # Temporarily strip the hardware mate table, retain existing solids, and
    # reject overlapping ownership. Refresh independent hardware at the end.
    hardware=working.pop('hardware_mates',[])
    generated={v for row in hardware for v in row.get('ids',{}).values()}
    if hardware:
        # Conservative first pass: do not detach or relocate hardware silently.
        involved={row['moving_id'] for row in records}
        involved.update(s['fixed_id'] for row in records for s in row['mates'])
        source_ids={s[0] for row in hardware for s in row.get('sources',[])}
        if involved & (generated|source_ids):
            raise ValueError('Detach dependent hardware before using general assembly mates')
    for row in order:
        try:
            r=solve(working,row['moving_id'],row['mates'],
                    tolerance_mm=row['tolerance_mm'],
                    accept_underconstrained=row['accept_underconstrained'],
                    check_interference=False)
            if r['model'] is None:
                raise ValueError('Conflicting, unsolved or unaccepted underconstrained mate')
            working=r['model']
            if diagnostics is not None:
                diagnostics.append({k:v for k,v in r.items() if k!='model'})
        except (KeyError,TypeError,ValueError) as exc:
            raise ValueError('Assembly mate '+row['moving_id']+': '+str(exc)) from exc
    if hardware:
        working['hardware_mates']=hardware
        from .hardware import refresh_hardware
        working=refresh_hardware(working)
    from .kernel import rebuild
    from .motion import Assembly,collisions
    from .parameters import resolve
    posed,_=resolve(working)
    shapes=Assembly(posed,rebuild).pose()
    moving={row['moving_id'] for row in records}
    hits=[h for h in collisions(shapes) if h['a'] in moving or h['b'] in moving]
    if hits:
        raise ValueError('Assembly mate interference: '+hits[0]['a']+' and '+hits[0]['b'])
    working['assembly_mates']=deepcopy(records)
    return working

def set_mates(model,moving_id,mates,tolerance_mm=1e-5,accept_underconstrained=False):
    """Replace one component's full constraint set; keep all other records."""
    if model.get('closed_loop') is not None:raise ValueError('Remove the simultaneous mate graph first')
    if type(accept_underconstrained) is not bool:raise ValueError('Invalid acceptance selection')
    next_model=deepcopy(model)
    records=next_model.get('assembly_mates',[])
    _ordered(records)
    records=[r for r in records if r['moving_id']!=moving_id]
    records.append({'version':1,'moving_id':moving_id,'mates':deepcopy(mates),
                    'tolerance_mm':tolerance_mm,'accept_underconstrained':accept_underconstrained})
    next_model['assembly_mates']=records
    diagnostics=[]
    result=refresh_mates(next_model,diagnostics=diagnostics)
    return {'model':result,'moving_id':moving_id,'persistent_mate':True,
            'diagnostics':diagnostics,
            'mate_count':len(mates),'record_count':len(records),'atomic':True}

def remove_mates(model,moving_id):
    result=deepcopy(model)
    rows=result.get('assembly_mates',[])
    _ordered(rows)
    remaining=[r for r in rows if r['moving_id']!=moving_id]
    if len(remaining)==len(rows):raise ValueError('Component has no saved mates')
    if remaining:result['assembly_mates']=remaining
    else:result.pop('assembly_mates',None)
    return {'model':refresh_mates(result),'moving_id':moving_id,'persistent_mate':False}
