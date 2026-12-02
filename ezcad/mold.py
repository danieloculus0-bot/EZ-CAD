"""Parametric two-piece negative mold; all dimensions in millimeters."""
import math
import cadquery as cq


def parameters(f):
    def n(k,default,lo,hi):
        v=float(f.get(k,default))
        if not math.isfinite(v) or not lo<=v<=hi:raise ValueError('Invalid mold '+k)
        return v
    axis=f.get('axis','Z');piece=f.get('piece','both')
    if axis not in ('X','Y','Z') or piece not in ('both','lower','upper'):
        raise ValueError('Choose mold axis and output half')
    return ('XYZ'.index(axis),piece,n('wall',10,.1,10000),n('split_fraction',.5,.01,.99),
            n('gap',10,0,10000),n('clearance',0,0,100),n('allowance_percent',0,-10,20))


def boxes(lo,hi,axis,wall,fraction):
    lo=list(lo);hi=list(hi)
    split=lo[axis]+(hi[axis]-lo[axis])*fraction
    low=[v-wall for v in lo];high=[v+wall for v in hi]
    result=[]
    for side in ('lower','upper'):
        a,b=low.copy(),high.copy()
        if side=='lower':b[axis]=split
        else:a[axis]=split
        result.append((a,b))
    return result,split


def native(shape,f):
    if shape is None or not shape.isValid() or len(shape.Solids())!=1 or shape.Volume()<=0:
        raise ValueError('Mold requires one valid source solid')
    axis,piece,wall,fraction,gap,clearance,allowance=parameters(f)
    source=shape.copy()
    if allowance:
        center=source.BoundingBox().center
        source=source.translate(-center).scale(1+allowance/100).translate(center)
    if clearance:
        from OCP.BRepOffsetAPI import BRepOffsetAPI_MakeOffsetShape
        from OCP.BRepOffset import BRepOffset_Skin
        from OCP.GeomAbs import GeomAbs_Arc
        builder=BRepOffsetAPI_MakeOffsetShape()
        builder.PerformByJoin(source.wrapped,clearance,1e-6,BRepOffset_Skin,False,False,GeomAbs_Arc,True)
        if not builder.IsDone():raise ValueError('Mold clearance offset failed')
        expanded=cq.Shape.cast(builder.Shape())
        if (not expanded.isValid() or len(expanded.Solids())!=1 or expanded.Volume()<=source.Volume()
            or abs(expanded.intersect(source).Volume()-source.Volume())>max(1e-6,source.Volume()*1e-6)):
            raise ValueError('Mold clearance offset failed containment validation')
        source=expanded
    bb=source.BoundingBox()
    ranges,split=boxes((bb.xmin,bb.ymin,bb.zmin),(bb.xmax,bb.ymax,bb.zmax),axis,wall,fraction)
    halves=[];removed=0.
    for index,(lo,hi) in enumerate(ranges):
        stock=cq.Solid.makeBox(*(b-a for a,b in zip(lo,hi)),cq.Vector(*lo))
        expected=source.intersect(stock).Volume()
        cut=stock.cut(source).clean()
        actual=stock.Volume()-cut.Volume()
        if (not cut.isValid() or len(cut.Solids())!=1 or cut.Volume()<=0 or expected<=1e-8
            or not math.isclose(actual,expected,rel_tol=1e-6,abs_tol=1e-6)):
            raise ValueError('Negative cavity failed solid or volume validation; adjust split plane')
        removed+=actual
        if piece=='both':
            shift=[0.,0.,0.];shift[axis]=gap/2*(2*index-1)
            cut=cut.translate(tuple(shift))
        halves.append(cut)
    if not math.isclose(removed,source.Volume(),rel_tol=1e-6,abs_tol=1e-6):
        raise ValueError('Mold does not account for the complete source volume')
    return cq.Compound.makeCompound(halves) if piece=='both' else halves[0 if piece=='lower' else 1]


def mesh_negative(master,f):
    """Use the source mesh directly rather than converting organic faces to STEP."""
    import numpy as np
    import trimesh
    if 'manifold' not in trimesh.boolean.engines_available:
        raise ValueError('Organic mold generation requires Manifold3D')
    if not master.is_volume or len(master.split(only_watertight=False,repair=False))!=1:
        raise ValueError('Mold requires one closed positive-volume mesh')
    axis,piece,wall,fraction,gap,clearance,allowance=parameters(f)
    if clearance:
        raise ValueError('Uniform surface clearance requires a native B-rep; mesh molds support scale allowance')
    if piece=='both' and gap<=0:
        raise ValueError('Use a positive separation for two mesh mold halves')
    source=master.copy()
    if allowance:
        center=source.bounds.mean(axis=0)
        source.apply_translation(-center);source.apply_scale(1+allowance/100);source.apply_translation(center)
    ranges,_=boxes(*source.bounds,axis,wall,fraction)
    halves=[];removed=0.
    for index,(lo,hi) in enumerate(ranges):
        lo=np.asarray(lo);hi=np.asarray(hi)
        stock=trimesh.creation.box(extents=hi-lo)
        stock.apply_translation((hi+lo)/2)
        cut=trimesh.boolean.difference([stock,source],engine='manifold',check_volume=True)
        if not isinstance(cut,trimesh.Trimesh) or not cut.is_volume or len(cut.split(only_watertight=False,repair=False))!=1:
            raise ValueError('Mesh cavity failed closed-shell validation; adjust split plane')
        actual=stock.volume-cut.volume
        if actual<=1e-8:raise ValueError('Mold half does not intersect the source')
        removed+=actual
        if piece=='both':
            shift=np.zeros(3);shift[axis]=gap/2*(2*index-1);cut.apply_translation(shift)
        halves.append(cut)
    if not math.isclose(removed,float(source.volume),rel_tol=1e-5,abs_tol=1e-5):
        raise ValueError('Mesh negative failed cavity volume conservation')
    result=trimesh.util.concatenate(halves) if piece=='both' else halves[0 if piece=='lower' else 1]
    if not result.is_volume:raise ValueError('Mesh mold is not a closed positive volume')
    return result
