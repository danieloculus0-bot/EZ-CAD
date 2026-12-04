"""Exact native closed-chain offsets. Fail closed on splitting or collapse."""
import math
import cadquery as cq
from .curved_arrangement import _edge, _loop

def offset_closed_chain(entities, distance, side=1):
    if not isinstance(entities,list) or not 1<=len(entities)<=100:
        raise ValueError('Select 1–100 edges in one closed chain')
    if type(distance) not in (int,float) or not math.isfinite(distance) or not 1e-6<distance<=1e6 or side not in (1,-1):
        raise ValueError('Invalid offset distance or side')
    edges=[_edge(e) for e in entities]
    try:
        wire=cq.Wire.assembleEdges(edges)
        if not wire.IsClosed() or not wire.isValid() or len(wire.Edges())!=len(edges):
            raise ValueError('Selection must form a single closed nonbranching wire')
        if not math.isclose(wire.Length(),sum(e.Length() for e in edges),rel_tol=1e-9,abs_tol=1e-7):
            raise ValueError('Not all selected edges belong to the wire')
        source=cq.Face.makeFromWires(wire)
        if not source.isValid() or source.Area()<=1e-9:
            raise ValueError('Invalid closed chain')
        offsets=wire.offset2D(side*distance,kind='intersection')
        if len(offsets)!=1 or not offsets[0].IsClosed() or not offsets[0].isValid():
            raise ValueError('Offset collapses or splits the chain')
        result=offsets[0]
        target=cq.Face.makeFromWires(result)
        before,after=source.Area(),target.Area()
        if not target.isValid() or after<=1e-9 or (after-before)*side<=1e-9:
            raise ValueError('Invalid offset area')
        overlap=source.intersect(target).Area()
        if not math.isclose(overlap,min(before,after),rel_tol=1e-8,abs_tol=1e-7):
            raise ValueError('Offset crosses the original chain')
        if not math.isclose(wire.distance(result),distance,rel_tol=1e-7,abs_tol=1e-6):
            raise ValueError('Offset boundary distance could not be verified')
        loop=_loop(result)
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError('Native offset failed; repair the chain or reduce distance') from exc
    if 'circle' in loop:return [loop]
    a=loop['start'];out=[]
    for s in loop['segments']:
        if 'line' in s:
            b=s['line'];out.append([a,b])
        else:
            m,b=s['arc'];out.append({'arc':[a,m,b]})
        a=b
    return out
