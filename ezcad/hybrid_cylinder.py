"""Conservative recognition of straight, Z-axis, two-ring circular cylinders."""
import numpy as np

def fit_cylinder(mesh, tolerance):
    if not np.isfinite(tolerance) or not 0 < tolerance <= 1:
        raise ValueError("Cylinder tolerance must be between 0 and 1 mm")
    if not mesh.is_volume:
        raise ValueError("Cylinder requires closed positive volume")
    v=np.asarray(mesh.vertices)
    lo,hi=mesh.bounds
    height=hi[2]-lo[2]
    if height<=2*tolerance:
        raise ValueError("Cylinder height too small")
    # Cap interiors may contain center vertices; side faces identify the rings.
    tri=np.asarray(mesh.triangles)
    side=np.ptp(tri[:,:,2],axis=1)>tolerance
    if not side.any():
        raise ValueError("No cylinder side faces")
    ring=np.unique(mesh.faces[side].ravel())
    q=v[ring]
    if np.any(np.minimum(abs(q[:,2]-lo[2]),abs(q[:,2]-hi[2]))>1e-7):
        raise ValueError("Only straight two-ring cylinders are supported")
    xy=q[:,:2]
    origin=xy.mean(axis=0)
    xy=xy-origin
    a=np.column_stack((2*xy,np.ones(len(xy))))
    sol,_,rank,_=np.linalg.lstsq(a,np.sum(xy*xy,axis=1),rcond=None)
    if rank!=3:
        raise ValueError("Degenerate circular fit")
    center=sol[:2]+origin
    radius=float(np.sqrt(sol[2]+np.dot(sol[:2],sol[:2])))
    if not np.isfinite(radius) or radius<=tolerance:
        raise ValueError("Invalid cylinder radius")
    radial=np.linalg.norm(q[:,:2]-center,axis=1)
    residual=float(np.max(abs(radial-radius)))
    if residual>1e-7:
        raise ValueError("Side vertices are not on a common circle")
    # Bound the chord sagitta for every side triangle, including diagonals.
    edges=tri[side,:,:2]-center
    chord=max(float(np.max(np.linalg.norm(edges[:,i]-edges[:,(i+1)%3],axis=1))) for i in range(3))
    sagitta=radius-np.sqrt(max(0,radius*radius-chord*chord/4))
    deviation=float(sagitta+residual)
    if deviation>tolerance or chord>=2*radius:
        raise ValueError("Cylinder chord deviation exceeds tolerance")
    # Reject missing sectors, holes and non-cylinder cap topology by volume.
    volume=np.pi*radius**2*height
    if not 0<=volume-mesh.volume<=volume*min(.1,2*tolerance/radius)+1e-7:
        raise ValueError("Cylinder volume differs excessively")
    return dict(center=center.tolist(),radius_mm=radius,height_mm=float(height),
                base_z_mm=float(lo[2]),max_side_deviation_mm=deviation)
