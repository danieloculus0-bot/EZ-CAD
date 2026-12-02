"""Bounded region smoothing without changing topology or protected creases."""
import numpy as np

def smooth_vertices(mesh, indices, strength, iterations, angle_deg, max_mm):
    if not np.isfinite([strength, angle_deg, max_mm]).all() or not 0 < strength <= 0.5 or not 0 < angle_deg <= 90 or not 0 < max_mm <= 1e6:
        raise ValueError("Invalid smoothing limits")
    if type(iterations) is not int or not 1 <= iterations <= 20:
        raise ValueError("Smoothing requires 1–20 iterations")
    edges = mesh.edges_unique
    counts = np.bincount(mesh.edges_unique_inverse, minlength=len(edges))
    protected = set(edges[counts != 2].ravel().tolist())
    sharp = mesh.face_adjacency_edges[mesh.face_adjacency_angles >= np.deg2rad(angle_deg)]
    protected.update(sharp.ravel().tolist())
    selected = set(map(int, indices))
    neighbors = mesh.vertex_neighbors
    movable = sorted(i for i in selected if i not in protected and neighbors[i]
                     and all(j in selected for j in neighbors[i]))
    if not movable:
        raise ValueError("No interior vertices outside protected edges in selection")
    original = mesh.vertices.copy()
    vertices = original.copy()
    for _ in range(iterations):
        candidate = vertices.copy()
        for i in movable:
            candidate[i] += strength * (vertices[neighbors[i]].mean(axis=0) - vertices[i])
        if np.any(np.linalg.norm(candidate-original, axis=1) > max_mm + 1e-12):
            raise ValueError("Smoothing exceeds maximum displacement")
        vertices = candidate
    return vertices
