"""Conservative recognition of straight, arbitrarily oriented two-ring cylinders."""
import numpy as np

def _fit_aligned(mesh, tolerance):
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

def fit_cylinder(mesh, tolerance):
    """Try cap-normal axes; retain the strict aligned fit and source geometry."""
    if not np.isfinite(tolerance) or not 0 < tolerance <= 1:
        raise ValueError("Cylinder tolerance must be between 0 and 1 mm")
    if not mesh.is_volume or len(mesh.split(only_watertight=False)) != 1:
        raise ValueError("Cylinder requires one closed positive-volume shell")
    # Caps have parallel normals and typically dominate individual triangle area.
    # Bound candidate count; this is recognition, not unrestricted surface fitting.
    # Rank parallel normal groups by total area, not individual triangle area.
    # This keeps heavily triangulated caps eligible on long cylinders.
    groups = {}
    for normal, area in zip(mesh.face_normals, mesh.area_faces):
        axis = np.asarray(normal, dtype=float)
        if not np.isfinite(axis).all() or np.linalg.norm(axis) < .99:
            continue
        axis = axis / np.linalg.norm(axis)
        if axis[np.argmax(abs(axis))] < 0:
            axis = -axis
        key = tuple(np.round(axis, 7))
        total, _ = groups.get(key, (0., axis))
        groups[key] = (total + float(area), axis)
    ranked = sorted(groups.values(), key=lambda item: item[0], reverse=True)
    axes = [np.array([0., 0., 1.])]
    # A long cylinder's principal vertex axis is a useful independent candidate.
    centered = np.asarray(mesh.vertices) - np.asarray(mesh.vertices).mean(axis=0)
    _, _, principal = np.linalg.svd(centered, full_matrices=False)
    axes.extend(principal)
    for _, axis in ranked:
        if not np.isfinite(axis).all() or np.linalg.norm(axis) < .99:
            continue
        if any(abs(np.dot(axis, old)) > 1 - 1e-9 for old in axes):
            continue
        axes.append(axis)
        if len(axes) >= 32:
            break
    origin = np.asarray(mesh.vertices).mean(axis=0)
    for axis in axes:
        axis = axis / np.linalg.norm(axis)
        ref = np.eye(3)[np.argmin(abs(axis))]
        x = np.cross(ref, axis)
        x /= np.linalg.norm(x)
        y = np.cross(axis, x)
        basis = np.column_stack((x, y, axis))
        local = mesh.copy()
        local.vertices = (np.asarray(mesh.vertices) - origin) @ basis
        try:
            fit = _fit_aligned(local, tolerance)
        except ValueError:
            continue
        base = origin + basis @ np.array([*fit["center"], fit["base_z_mm"]])
        fit["base_point_mm"] = base.tolist()
        fit["axis"] = axis.tolist()
        # Preserve legacy fields for Z-aligned callers.
        if np.allclose(axis, [0, 0, 1]):
            fit["center"] = base[:2].tolist()
            fit["base_z_mm"] = float(base[2])
        return fit
    raise ValueError("No supported circular cylinder fit within tolerance")
