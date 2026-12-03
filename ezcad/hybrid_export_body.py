"""Export one evaluated mesh body without altering the project or its sources."""
from pathlib import Path
import trimesh


def write_body(results, body_id, path, fmt):
    if not isinstance(body_id, str) or not body_id or fmt not in ('STL', 'OBJ'):
        raise ValueError('Select a mesh body and STL or OBJ format')
    matches = [out for feature, _, out, _, _, _ in results if feature['id'] == body_id]
    if len(matches) != 1:
        raise ValueError('Selected mesh body is missing or suppressed')
    body = matches[0]
    if not isinstance(body, trimesh.Trimesh) or not len(body.faces):
        raise ValueError('Selected body has no exportable geometry')
    data = body.export(file_type=fmt.lower())
    Path(path).write_bytes(data.encode() if isinstance(data, str) else data)


def export_body(model, body_id, path, fmt):
    from .hybrid_bodies import evaluate_bodies
    results, _, _ = evaluate_bodies(model)
    write_body(results, body_id, path, fmt)
