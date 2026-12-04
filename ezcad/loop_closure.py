"""Bounded local closure of native joint trees using component-local datums."""
import math
import numpy as np
from scipy.optimize import least_squares
from .modeling import val
from .mechanisms import point_world
from .joint_ik import frame_rotation


class ClosureFailure(ValueError):
    def __init__(self, receipt):
        super().__init__('Unresolved closed-loop constraints')
        self.receipt=receipt


class Closure:
    def __init__(self, assembly, spec):
        from .motion import vector
        if not isinstance(spec,dict) or set(spec)!={'passive_joints','constraints'}:
            raise ValueError('Invalid loop closure specification')
        passive,rows=spec['passive_joints'],spec['constraints']
        if not isinstance(passive,list) or not 1<=len(passive)<=12 or any(not isinstance(j,str) or j not in assembly.parts or assembly.parts[j][2] not in ('slider','revolute') for j in passive) or len(set(passive))!=len(passive):
            raise ValueError('Closure requires independent passive scalar joints')
        if assembly.couplings:raise ValueError('Closed-loop scalar couplings are not supported yet')
        if not isinstance(rows,list) or not 1<=len(rows)<=32:raise ValueError('Invalid loop constraint count')
        self.passive=passive.copy();self.rows=[]
        for row in rows:
            if not isinstance(row,dict) or row.get('kind') not in ('point','parallel','coaxial'):
                raise ValueError('Invalid loop constraint')
            kind=row['kind'];keys={'kind','a','b'}
            if kind in ('point','coaxial'):keys|={'point_a','point_b'}
            if kind in ('parallel','coaxial'):keys|={'axis_a','axis_b'}
            if set(row)!=keys or any(not isinstance(row[k],str) or row[k] not in assembly.parts for k in ('a','b')) or row['a']==row['b']:
                raise ValueError('Invalid loop datum pair')
            points=[np.array(vector(row[k])) for k in ('point_a','point_b')] if kind!='parallel' else None
            axes=None
            if kind!='point':
                axes=[np.array(vector(row[k])) for k in ('axis_a','axis_b')]
                if any(np.linalg.norm(v)<1e-9 for v in axes):raise ValueError('Loop axis cannot be zero')
                axes=[v/np.linalg.norm(v) for v in axes]
            self.rows.append((kind,row['a'],row['b'],points,axes))
        self.low=np.array([assembly.parts[j][6] for j in passive]);self.high=np.array([assembly.parts[j][7] for j in passive])
        if np.any(self.high-self.low<=1e-12):raise ValueError('Passive joint has no travel')
        self.initial=np.array([assembly.parts[j][5] for j in passive]);self.assembly=assembly

    def solve(self, overrides=None, seed=None):
        overrides=dict(overrides or {})
        if set(overrides)&set(self.passive):raise ValueError('Cannot independently drive a passive closure joint')
        a=self.assembly
        def unpack(x):return {**overrides,**dict(zip(self.passive,map(float,x)))}
        def errors(x):
            frames,_=a._tree_frames(unpack(x));out=[]
            for kind,u,v,points,axes in self.rows:
                fu,fv=frames[u],frames[v];p=np.empty(0);r=np.empty(0)
                if axes is not None:
                    du=frame_rotation(fu).apply(axes[0]);dv=frame_rotation(fv).apply(axes[1]);r=np.cross(du,dv)
                if points is not None:
                    p=point_world(points[1],fv)-point_world(points[0],fu)
                    if kind=='coaxial':p-=np.dot(p,du)*du
                out.append((p,r))
            return out
        def residual(x):return np.concatenate([np.r_[p,10*r] for p,r in errors(x)])
        def metrics(x):
            blocks=errors(x)
            return max(float(np.linalg.norm(p)) for p,r in blocks),max(float(np.linalg.norm(r)) for p,r in blocks)
        x=self.initial.copy() if seed is None else np.array([seed[j] for j in self.passive],float)
        if np.any(x<self.low) or np.any(x>self.high):raise ValueError('Invalid passive closure seed')
        ep,er=metrics(x)
        if ep>1e-6 or er>1e-8:
            fit=least_squares(residual,x,bounds=(self.low,self.high),x_scale=np.clip(self.high-self.low,1e-3,360),max_nfev=300,ftol=1e-12,xtol=1e-12,gtol=1e-12)
            if np.linalg.norm(residual(fit.x))<np.linalg.norm(residual(x)):x=fit.x
            snapped=x.copy()
            for i,(l,h) in enumerate(zip(self.low,self.high)):
                bound=l if x[i]-l<h-x[i] else h
                if abs(x[i]-bound)<=max(1e-6,(h-l)*1e-6):snapped[i]=bound
            if np.linalg.norm(residual(snapped))<np.linalg.norm(residual(x)):x=snapped
        ep,er=metrics(x);receipt={'passed':ep<=1e-6 and er<=1e-8,'passive_values':dict(zip(self.passive,map(float,x))),
                                 'position_residual_mm':ep,'axis_cross_residual':er,'local_solution_only':True}
        if not receipt['passed']:raise ClosureFailure(receipt)
        # Rank of the passive Jacobian is a local diagnostic, not a branch guarantee.
        step=1e-5;basis=np.eye(len(x));J=np.column_stack([(residual(x+v*step)-residual(x-v*step))/(2*step) if np.all(x+v*step<=self.high) and np.all(x-v*step>=self.low) else (residual(np.minimum(x+v*step,self.high))-residual(np.maximum(x-v*step,self.low)))/(min(x[i]+step,self.high[i])-max(x[i]-step,self.low[i])) for i,v in enumerate(basis)])
        sv=np.linalg.svd(J,compute_uv=False);rank=int(np.sum(sv>max(1e-9,sv[0]*1e-7)))
        receipt.update(passive_rank=rank,remaining_passive_dof=len(x)-rank)
        frames,values=a._tree_frames(unpack(x));return frames,values,receipt


def scan(assembly,driver,start,end,samples=11,tolerance=1e-6):
    from .motion import move,collisions
    closure=assembly.closure
    if closure is None or driver not in assembly.parts or driver in closure.passive or assembly.parts[driver][2] not in ('slider','revolute'):
        raise ValueError('Select an independent scalar loop driver')
    n=len(assembly.parts)
    if type(samples) is not int or not 2<=samples<=101 or n>30 or samples*n*(n-1)//2>10000:raise ValueError('Closed-loop scan exceeds sample budget')
    start,end=val(start),val(end);tol=val(tolerance);part=assembly.parts[driver]
    if tol<0 or min(start,end)<part[6] or max(start,end)>part[7]:raise ValueError('Invalid loop scan range or tolerance')
    frames=[];seed=None
    for i in range(samples):
        q=start+(end-start)*i/(samples-1)
        try:steps,values,receipt=closure.solve({driver:q},seed)
        except ClosureFailure as exc:
            frames.append({'value':q,'closure':exc.receipt,'interferences':None});break
        seed=receipt['passive_values'];hits=collisions({j:move(part[0],steps[j]) for j,part in assembly.parts.items()},tol)
        frames.append({'value':q,'closure':receipt,'joint_values':values,'interferences':hits})
    return {'frames':frames,'passed':len(frames)==samples and all(f['closure']['passed'] and not f['interferences'] for f in frames),'sampled_only':True,'requested_samples':samples,'closed_samples':sum(f['closure']['passed'] for f in frames)}
