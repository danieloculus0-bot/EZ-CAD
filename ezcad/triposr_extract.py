"""Bounded extraction controls for the pinned local TripoSR CLI.

Run only in the isolated inference subprocess. No user data is retained.
The upstream mesh extraction is unchanged except for the requested isovalue.
"""
import argparse
import json
import math
import runpy
import sys
from pathlib import Path


def validate_threshold(value):
    if type(value) not in (int, float) or not math.isfinite(value) or not 10 <= value <= 60:
        raise ValueError("Density threshold must be between 10 and 60")
    return float(value)


def boundary_statistics(values, threshold):
    """Summarize one sampled domain face; do not alter the field."""
    threshold = validate_threshold(threshold)
    values = list(values)
    if not values or not all(math.isfinite(v) for v in values):
        raise ValueError("Non-finite or empty boundary density")
    occupied = sum(v >= threshold for v in values)
    return {"samples": len(values), "at_or_above_threshold": occupied,
            "fraction": occupied / len(values), "max_density": max(values)}


def run():
    parser = argparse.ArgumentParser()
    parser.add_argument("--upstream", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--density-threshold", type=float, required=True)
    args, upstream_args = parser.parse_known_args()
    threshold = validate_threshold(args.density_threshold)
    upstream = args.upstream.resolve()
    sys.path.insert(0, str(upstream.parent))
    import torch
    from tsr.system import TSR
    original = TSR.extract_mesh

    def extract(self, scene_codes, has_vertex_color, resolution=256, **kwargs):
        # Sample 33 x 33 points per face within the actual learned field domain.
        # This diagnostic is not a complete full-resolution clipping test.
        radius = float(self.renderer.cfg.radius)
        grid = torch.linspace(-radius, radius, 33, device=scene_codes.device)
        u, v = torch.meshgrid(grid, grid, indexing="ij")
        reports = []
        with torch.no_grad():
            for scene_code in scene_codes:
                faces = {}
                for axis, name in enumerate("xyz"):
                    for side, sign in (("min", -1), ("max", 1)):
                        columns = [u.flatten(), v.flatten()]
                        columns.insert(axis, torch.full_like(columns[0], sign * radius))
                        pts = torch.stack(columns, dim=-1)
                        density = self.renderer.query_triplane(self.decoder, pts, scene_code)["density_act"]
                        faces[name + side] = boundary_statistics(density.detach().cpu().reshape(-1).tolist(), threshold)
                reports.append(faces)
        meshes = original(self, scene_codes, has_vertex_color, resolution=resolution, threshold=threshold)
        args.receipt.write_text(json.dumps({"density_threshold": threshold,
            "domain_radius": radius, "boundary_grid_per_axis": 33,
            "boundary_faces": reports}, allow_nan=False), encoding="utf-8")
        return meshes

    TSR.extract_mesh = extract
    sys.argv = [str(upstream), *upstream_args]
    try:
        runpy.run_path(str(upstream), run_name="__main__")
    finally:
        TSR.extract_mesh = original


if __name__ == "__main__":
    run()
