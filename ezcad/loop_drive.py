"""Sampled, explicitly driven native closed-loop motion.

The selected input is held at each requested pose; the remaining occurrences
are simultaneously solved from the preceding accepted configuration.
"""
from copy import deepcopy
import math
import warnings
from .assembly_mates import _context,_face,_world
from .closed_loop import refresh_loop,solve_loop
from .mate_motion_math import advance
from .mate_solver import transform
from .modeling import val


def _options(base):
    row=base.get('closed_loop')
    if not row:raise ValueError('Save a simultaneous mate graph first')
    ground=set(row['grounded_ids'])
    participants={s[k] for s in row['mates'] for k in ('moving_id','fixed_id')}
    _,resolved,a=_context(base)
    options=[]
    if len(participants-ground)<2:return options
    for index,s in enumerate(row['mates']):
        if s['kind'] not in ('coaxial','concentric'):continue
        i,j=s['moving_id'],s['fixed_id']
        if (i in ground)==(j in ground):continue
        fixed,moving=(i,j) if i in ground else (j,i)
        ref=s['moving_ref'] if fixed==i else s['fixed_ref']
        g=transform(_face(a,resolved,fixed,ref),*_world(a,fixed))
        if g['kind']!='cylinder':continue
        options.append({'mate_index':index,'moving_id':moving,'ground_id':fixed,
                        'axis':g['axis'].tolist(),'pivot_mm':g['point'].tolist(),
                        'modes':['rotate','slide'],'joint_kind':'coaxial driver candidate'})
    return options


def info(model):
    base=refresh_loop(model)
    return {'drivers':_options(base),'sampled_only':True,
            'motion_modes_are_candidates':True}


def drive(model,mate_index,mode,amount,samples=None):
    base=refresh_loop(model)
    choices=_options(base)
    if type(mate_index) is not int:raise ValueError('Select a grounded coaxial mate')
    option=next((s for s in choices if s['mate_index']==mate_index),None)
    if option is None or mode not in option['modes']:
        raise ValueError('Select a valid grounded coaxial driver and motion mode')
    amount=val(amount)
    limit=90 if mode=='rotate' else 40
    max_step=5 if mode=='rotate' else 2.5
    if not 0<abs(amount)<=limit:
        raise ValueError('Choose a nonzero increment up to '+str(limit)+(' degrees' if mode=='rotate' else ' mm'))
    minimum=math.ceil(abs(amount)/max_step)+1
    if samples is None:samples=minimum
    if type(samples) is not int or not max(2,minimum)<=samples<=19:
        raise ValueError('Sample count must cover the requested motion at the supported step size')
    row=deepcopy(base['closed_loop'])
    moving=option['moving_id']
    ground=row['grounded_ids']
    participants={s[k] for s in row['mates'] for k in ('moving_id','fixed_id')}
    affected=participants-set(ground)
    working=deepcopy(base)
    from .kernel import rebuild
    from .motion import Assembly,collisions
    from .parameters import resolve
    _,resolved,a=_context(base)
    initial_R,initial_t=_world(a,moving)
    frames=[]
    def failure(step,receipt,message):
        return {'passed':False,'model':None,'frames':frames,'blocked_sample':step,
                'reason':message,'diagnostics':{k:v for k,v in receipt.items() if k!='model'},
                'sampled_only':True,'continuous_path_verified':False,'atomic':True}
    for step in range(1,samples):
        value=amount*step/(samples-1)
        R,t=advance(initial_R,initial_t,mode,option['axis'],option['pivot_mm'],value)
        candidate=deepcopy(working)
        f=next(f for f in candidate['features'] if f['id']==moving)
        with warnings.catch_warnings():
            warnings.simplefilter('ignore',UserWarning)
            angles=R.as_euler('xyz',degrees=True)
        f.update(dict(zip(('rx','ry','rz','tx','ty','tz'),map(val,[*angles,*t]))))
        r=solve_loop(candidate,ground+[moving],row['mates'],True,row['tolerance_mm'])
        if r['model'] is None:return failure(step,r,'Loop closure or sampled interference failed')
        working=r['model']
        # The drive occurrence is temporarily grounded; include it in the
        # final collision gate, not just the other moving occurrences.
        evaluated,_=resolve(working)
        shapes=Assembly(evaluated,rebuild).pose()
        hits=[h for h in collisions(shapes) if h['a'] in affected or h['b'] in affected]
        if hits:return failure(step,{'interferences':hits},'Sampled interference')
        working['closed_loop']=deepcopy(row)
        frames.append({'sample':step,'amount':value,
                       'max_residual_mm_equivalent':r['max_residual_mm_equivalent'],
                       'remaining_dof_with_driver_fixed':r['remaining_dof']})
    return {'passed':True,'model':working,'frames':frames,'sample_count':samples,
            'amount':amount,'amount_unit':'deg' if mode=='rotate' else 'mm',
            'moving_id':moving,'sampled_only':True,'continuous_path_verified':False,
            'collision_verified_at_samples':True,'atomic':True}
