"""Export one evaluated mesh body without altering the project or its sources."""
from pathlib import Path
import math
import trimesh


def write_body(results, body_id, path, fmt):
    if not isinstance(body_id, str) or not body_id or fmt not in ('STL', 'OBJ', 'GLB'):
        raise ValueError('Select a mesh body and STL, OBJ or GLB format')
    matches = [(feature, out, mode) for feature, _, out, _, mode, _ in results if feature['id'] == body_id]
    if len(matches) != 1:
        raise ValueError('Selected mesh body is missing or suppressed')
    feature, body, mode = matches[0]
    if not isinstance(body, trimesh.Trimesh) or not len(body.faces):
        raise ValueError('Selected body has no exportable geometry')
    if fmt == 'GLB':
        if mode == 'separate':
            # Keep the source scene, including instancing, UVs and materials.
            from .hybrid import load_body
            _, _, scene = load_body(feature, retain_scene=True)
        else:
            # Booleans change topology and have no material remapping.
            scene = trimesh.Scene(body.copy())
        scene.apply_scale(.001)
        scene.apply_transform(trimesh.transformations.rotation_matrix(-math.pi/2, [1, 0, 0]))
        data = scene.export(file_type='glb')
    else:
        data = body.export(file_type=fmt.lower())
    Path(path).write_bytes(data.encode() if isinstance(data, str) else data)


def export_body(model, body_id, path, fmt):
    from .hybrid_bodies import evaluate_bodies
    results, _, _ = evaluate_bodies(model)
    write_body(results, body_id, path, fmt)
