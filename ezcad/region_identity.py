"""Conservative source-edge identity for unsplit straight-line closed regions."""
import math
from collections import Counter

def _signatures(entities,rows):
    if not isinstance(entities,list) or not isinstance(rows,list) or not 1<=len(entities)<=500 or len(rows)>32:
        return {}
    if any(not isinstance(e,list) or len(e)!=2 for e in entities):
        return {}
    def same(p,q):return math.dist(p,q)<=1e-7
    def boundary(loop):
        if not isinstance(loop,list) or len(loop)<3:return None
        indices=[]
        for p,q in zip(loop,loop[1:]+loop[:1]):
            matches=[i for i,(a,b) in enumerate(entities) if (same(p,a) and same(q,b)) or (same(p,b) and same(q,a))]
            if len(matches)!=1:return None
            indices.append(matches[0])
        if len(set(indices))!=len(indices):return None
        return tuple(sorted(indices))
    out={}
    for row in rows:
        outer=boundary(row['outer'])
        holes=[boundary(h) for h in row.get('holes',[])]
        if outer is not None and all(h is not None for h in holes):
            out[row['id']]=(outer,tuple(sorted(holes)))
    return out

def retain_line_region_ids(old_entities,old_rows,new_entities,new_rows):
    """Only transfer IDs for a unique full-edge signature and unchanged partition.
    
    Caller must preserve source entity order and identity; never use after trim,
    deletion, insertion, or arbitrary replacement of entity lists.
    """
    if not isinstance(old_entities,list) or len(old_entities)!=len(new_entities):
        return new_rows
    old=_signatures(old_entities,old_rows)
    new=_signatures(new_entities,new_rows)
    if len(old)!=len(old_rows) or len(new)!=len(new_rows):
        return new_rows
    if Counter(old.values())!=Counter(new.values()) or len(set(old.values()))!=len(old):
        return new_rows
    ids={signature:key for key,signature in old.items()}
    return [{**row,'id':ids[new[row['id']]]} for row in new_rows]
