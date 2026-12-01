"""Inspect connected shells and explicitly select a derivative, never mutate the source."""
import math
import trimesh
from .mesh_repair import load, digest, metrics


def _parts(raw):
    mesh=load(raw)
    mesh.merge_vertices(merge_tex=True,merge_norm=True,digits_vertex=8)
    pieces=mesh.split(only_watertight=False,repair=False)
    if not 1<=len(pieces)<=1000:
        raise ValueError('Unsupported number of connected shells')
    return sorted(pieces,key=lambda p:(-abs(float(p.volume)),-len(p.faces),tuple(p.bounds.ravel())))


def inspect(raw):
    parts=_parts(raw)
    total=sum(abs(float(p.volume)) for p in parts)
    if not math.isfinite(total):raise ValueError('Nonfinite shell volume')
    shells=[]
    for i,p in enumerate(parts,1):
        m=metrics(p);v=float(p.volume)
        shells.append({'id':i,**m,'signed_volume':v,'volume_fraction':abs(v)/total if total else None})
    return {'schema':'ezcad.mesh-components.v1','source_sha256':digest(raw),
            'count':len(parts),'shells':shells,'single_closed_shell':len(parts)==1 and shells[0]['positive_volume'],
            'all_shells_positive_volume':all(s['positive_volume'] for s in shells),
            'self_intersection_independently_checked':False,'printability_confirmed':False,
            'scale_calibrated':False,'selection_required':len(parts)>1}


def select(raw,ids,source_sha256,*,allow_discard=False):
    if source_sha256!=digest(raw):raise ValueError('Mesh selection source changed')
    if allow_discard is not True:raise ValueError('Explicit component removal approval required')
    parts=_parts(raw)
    if not isinstance(ids,list) or not ids or any(type(i) is not int or not 1<=i<=len(parts) for i in ids) or len(set(ids))!=len(ids):
        raise ValueError('Select valid unique component IDs')
    if len(ids)==len(parts):raise ValueError('No components removed; keep original source')
    chosen=trimesh.util.concatenate([parts[i-1] for i in sorted(ids)])
    data=chosen.export(file_type='glb');after=inspect(data)
    if after['count']!=len(ids) or (any(p.visual.kind=='vertex' for p in parts) and chosen.visual.kind!='vertex'):
        raise ValueError('Selection altered shell count or lost vertex colors')
    return data,{'schema':'ezcad.mesh-component-selection.v1','source_sha256':source_sha256,
                 'output_sha256':digest(data),'retained_ids':sorted(ids),'removed_ids':[i for i in range(1,len(parts)+1) if i not in ids],
                 'result':after,'native_import':len(data)<=8_000_000 and len(chosen.faces)<=250_000}
