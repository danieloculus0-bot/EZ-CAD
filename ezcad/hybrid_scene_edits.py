"""Replay welded CAD vertex displacements on original GLB scene instances."""
import numpy as np
import trimesh
from scipy.spatial import cKDTree


def deform_scene(scene, before, after):
    """Return a scene with original UVs, materials, faces and node transforms.

    CAD vertices are welded, so all coincident texture-seam vertices receive
    the same displacement. Shared geometry is copied per changed instance.
    Never guess a mapping outside the floating-point welding tolerance.
    """
    if not np.array_equal(before.faces, after.faces) or before.vertices.shape != after.vertices.shape:
        raise ValueError('Scene deformation requires unchanged topology')
    tree = cKDTree(before.vertices)
    displacement = after.vertices - before.vertices
    tolerance = max(1e-7, float(np.max(np.abs(before.vertices))) * 1e-12)
    result = scene.copy()
    for node in list(scene.graph.nodes_geometry):
        world, name = scene.graph[node]
        mesh = scene.geometry[name]
        xyz = trimesh.transform_points(mesh.vertices, world)
        distances, indices = tree.query(xyz, k=2)
        second = distances[:, 1]
        distances, indices = distances[:, 0], indices[:, 0]
        if not np.isfinite(distances).all() or np.any(distances > tolerance):
            raise ValueError('Cannot map original GLB vertices to CAD selection')
        delta = displacement[indices]
        # Reject ambiguous nearby vertices with incompatible displacements.
        for i in np.flatnonzero(second <= tolerance):
            near = tree.query_ball_point(xyz[i], tolerance)
            if any(not np.array_equal(displacement[j], delta[i]) for j in near):
                raise ValueError('Ambiguous GLB vertex mapping')
        if not np.any(delta):
            continue
        edited = mesh.copy()
        try:
            inverse = np.linalg.inv(world[:3, :3])
        except np.linalg.LinAlgError as exc:
            raise ValueError('Singular GLB scene transform') from exc
        edited.vertices = mesh.vertices + delta @ inverse.T
        if not np.isfinite(edited.vertices).all():
            raise ValueError('Invalid edited GLB vertices')
        # Preserve the original graph (including nested node transforms).
        parent = scene.graph.transforms.parents[node]
        edge = scene.graph.transforms.edge_data[(parent, node)]
        new_name = str(name) + '__ezcad_edit'
        while new_name in result.geometry:
            new_name += '_'
        result.geometry[new_name] = edited
        result.graph.update(frame_from=parent, frame_to=node,
                            matrix=edge['matrix'], geometry=new_name,
                            metadata=edge.get('metadata'))
    used = {result.graph[node][1] for node in result.graph.nodes_geometry}
    for name in list(result.geometry):
        if name not in used:
            del result.geometry[name]
    return result
