"""Bounded, deterministic joint-space search with sampled native interference checks."""
import heapq
import itertools
import math
from .modeling import val
from .cylindrical_joint import KEYS, coordinates
from .motion import collisions
from .motion_clearance import validate,measure


class SearchBudget(Exception):
    pass


def plan(a, goal, resolution, search_bounds=None, max_checks=1200, volume_tolerance_mm3=1e-6, minimum_clearance_mm=0., clearance_pairs=None, trace_component=None):
    if a.closure is not None or a.couplings:
        raise ValueError('Trajectory planning currently requires independent open-chain joints')
    if not isinstance(goal,dict) or not goal or not isinstance(resolution,dict) or set(goal)!=set(resolution):
        raise ValueError('Specify goal and resolution for the same independent joints')
    if search_bounds is not None and (not isinstance(search_bounds,dict) or set(search_bounds)!=set(goal)):
        raise ValueError('Search bounds must cover selected joints')
    n=len(a.parts);tol=val(volume_tolerance_mm3)
    if type(max_checks) is not int or not 2<=max_checks<=5000 or n>20 or max_checks*n*(n-1)//2>100000 or tol<0:
        raise ValueError('Invalid trajectory search budget or tolerance')
    minimum,pairs=validate(a,minimum_clearance_mm,clearance_pairs,trace_component)
    _,current=a.frames();channels=[];start=[];finish=[];steps=[];low=[];high=[]
    def scalar(v):
        if type(v) not in (int,float):raise ValueError('Expected numeric joint coordinate')
        return val(v)
    for j in sorted(goal):
        if j not in a.parts or a.parts[j][2] not in ('slider','revolute','cylindrical'):
            raise ValueError('Select independent moving joints')
        part=a.parts[j];cyl=part[2]=='cylindrical'
        g=coordinates(goal[j]) if cyl else scalar(goal[j]);s=coordinates(resolution[j]) if cyl else scalar(resolution[j])
        l,h=part[6:8]
        if search_bounds is not None:
            b=search_bounds[j]
            if not isinstance(b,dict) or set(b)!={'min','max'}:raise ValueError('Invalid search bounds')
            l,h=(coordinates(b['min']),coordinates(b['max'])) if cyl else (scalar(b['min']),scalar(b['max']))
        for k in KEYS if cyl else (None,):
            get=lambda v:v[k] if k else v
            x,y,d,lo,hi=map(get,(current[j],g,s,l,h))
            if not get(part[6])<=lo<=min(x,y)<=max(x,y)<=hi<=get(part[7]) or d<=0:
                raise ValueError('Invalid goal, resolution or search bounds')
            channels.append((j,k));start.append(float(x));finish.append(float(y));steps.append(float(d));low.append(float(lo));high.append(float(hi))
    if len(channels)>6:raise ValueError('Plan up to six independent coordinates')
    start,finish=tuple(start),tuple(finish)
    def unpack(q):
        out={}
        for (j,k),v in zip(channels,q):
            if k:out.setdefault(j,{})[k]=v
            else:out[j]=v
        return out
    cache={};expanded=0;direct_blocked=False
    def clear(q):
        if q not in cache:
            if len(cache)>=max_checks:raise SearchBudget()
            shapes=a.pose(unpack(q));cache[q]={'interferences':collisions(shapes,tol),**measure(shapes,minimum,pairs)}
            if trace_component is not None:cache[q]['trace_mm']=list(shapes[trace_component].Center().toTuple())
        return not cache[q]['interferences'] and not cache[q]['clearance_violations']
    def segment(x,y):
        count=max(2,math.ceil(2*max(abs(b-a)/s for a,b,s in zip(x,y,steps))))
        if count>max_checks:raise SearchBudget()
        return [x]+[tuple(a+(b-a)*i/count for a,b in zip(x,y)) for i in range(1,count)]+[y]
    def edge(x,y):return all(clear(q) for q in segment(x,y))
    def result(path=None,reason=None,blocked=None):
        if path is None:
            return {'passed':False,'failure_reason':reason,'blocked_pose':blocked,'pose_checks':len(cache),'expanded_nodes':expanded,'sampled_only':True,'direct_blocked':direct_blocked,'frames':[],'keyframes':[]}
        frames=[path[0]]
        for x,y in zip(path,path[1:]):frames.extend(segment(x,y)[1:])
        if not all(clear(q) for q in frames):raise RuntimeError('Trajectory verification failed')
        return {'passed':True,'failure_reason':None,'pose_checks':len(cache),'expanded_nodes':expanded,'sampled_only':True,'direct_blocked':direct_blocked,
                'keyframes':[unpack(q) for q in path],'frames':[{'joints':unpack(q),**cache[q]} for q in frames],
                'resolution':resolution,'sample_spacing_factor':.5,
                'samples_per_segment':max([len(segment(x,y)) for x,y in zip(path,path[1:])]+[2]),
                'required_clearance_mm':minimum,'clearance_pairs':[list(p) for p in pairs],'trace_component':trace_component}
    try:
        if not clear(start):return result(reason='start_interference' if cache[start]['interferences'] else 'start_clearance',blocked=cache[start])
        if not clear(finish):return result(reason='goal_interference' if cache[finish]['interferences'] else 'goal_clearance',blocked=cache[finish])
        if start==finish:return result([start])
        if edge(start,finish):return result([start,finish])
        direct_blocked=True
        # Include exact start and goal on each axis without rounding their coordinates.
        axes=[];size=1
        for l,h,d,x,y in zip(low,high,steps,start,finish):
            count=math.ceil((h-l)/d)
            if count>20000:return result(reason='grid_budget_exceeded')
            grid=sorted(set([l,h,x,y]+[l+(h-l)*i/count for i in range(1,count)]))
            size*=len(grid)
            if size>20000:return result(reason='grid_budget_exceeded')
            axes.append(grid)
        si=tuple(grid.index(v) for grid,v in zip(axes,start));gi=tuple(grid.index(v) for grid,v in zip(axes,finish))
        def point(i):return tuple(grid[k] for grid,k in zip(axes,i))
        def cost(x,y):return sum(abs(b-a)/s for a,b,s in zip(x,y,steps))
        serial=itertools.count();queue=[(cost(start,finish),next(serial),0.,si)];best={si:0.};parents={};closed=set()
        while queue:
            _,_,g,i=heapq.heappop(queue)
            if i in closed:continue
            closed.add(i);expanded+=1
            if i==gi:
                path=[finish]
                while i!=si:i=parents[i];path.append(point(i))
                path.reverse()
                # Greedy verified shortcuts are optional; exhausting the budget here
                # must not discard an already checked route.
                shortened=[path[0]];k=0
                while k<len(path)-1:
                    chosen=k+1
                    for z in range(len(path)-1,k+1,-1):
                        try:
                            if edge(path[k],path[z]):chosen=z;break
                        except SearchBudget:break
                    shortened.append(path[chosen]);k=chosen
                return result(shortened)
            x=point(i)
            for axis,grid in enumerate(axes):
                for sign in (-1,1):
                    k=i[axis]+sign
                    if not 0<=k<len(grid):continue
                    nxt=i[:axis]+(k,)+i[axis+1:]
                    if nxt in closed:continue
                    y=point(nxt);ng=g+cost(x,y)
                    if ng>=best.get(nxt,math.inf)-1e-12:continue
                    if not edge(x,y):continue
                    best[nxt]=ng;parents[nxt]=i;heapq.heappush(queue,(ng+cost(y,finish),next(serial),ng,nxt))
        return result(reason='no_route_on_sampled_grid')
    except SearchBudget:
        return result(reason='pose_check_budget_exhausted')
