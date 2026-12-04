"""Deterministic separation of disjoint closed STL shells in CAD coordinates."""
import numpy as np
import trimesh

MAX_COMPONENTS = 8


def components(mesh):
    if not mesh.is_volume:
        return []
    groups = trimesh.graph.connected_components(mesh.face_adjacency,
                 nodes=np.arange(len(mesh.faces)), engine='scipy')
    if not 2 <= len(groups) <= MAX_COMPONENTS:
        return []
    groups = sorted((np.sort(g) for g in groups), key=lambda g: int(g[0]))
    result = []
    for group in groups:
        part = mesh.submesh([group], append=True, repair=False)
        if not part.is_volume:
            return []
        # Fail closed on touching, nested or potentially overlapping shells.
        if any(np.all(part.bounds[0] <= p.bounds[1] + 1e-8) and
               np.all(p.bounds[0] <= part.bounds[1] + 1e-8) for _, p in result):
            return []
        result.append((int(group[0]), part))
    return result


def extract_component(mesh, seed):
    if type(seed) is not int:
        raise ValueError('Invalid component seed')
    for index, part in components(mesh):
        if index == seed:
            return part
    raise ValueError('Component is missing or shells are not independently separable')


def split_options(body, mesh):
    if (body.get('format') != 'stl' or body.get('mesh_operation', 'separate') != 'separate'
            or len(body.get('mesh_edits', [])) >= 64):
        return []
    return [{'seed': seed, 'volume_mm3': float(part.volume), 'bounds_mm': part.bounds.tolist()}
            for seed, part in components(mesh)]
