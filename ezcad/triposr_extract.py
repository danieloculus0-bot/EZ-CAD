"""Bounded extraction controls for the pinned local TripoSR CLI.

Run only in the isolated inference subprocess. No user data is retained.
Compare upstream and Lewiner extraction from one unchanged neural density field.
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


def density_grid_blocks(resolution, block_size=65536):
    """Yield flattened XYZ grid blocks in upstream ij order, without Nx3 allocation."""
    import torch
    if type(resolution) is not int or not 2<=resolution<=384:
        raise ValueError("Grid resolution must be 2–384")
    if type(block_size) is not int or not 1<=block_size<=65536:
        raise ValueError("Invalid grid block size")
    axis=torch.linspace(0.,1.,resolution,dtype=torch.float32)
    plane=resolution*resolution
    for start in range(0,resolution**3,block_size):
        ids=torch.arange(start,min(start+block_size,resolution**3),dtype=torch.int64)
        yield start,torch.stack((axis[ids//plane],axis[(ids//resolution)%resolution],axis[ids%resolution]),dim=1)


def evaluate_density_grid(resolution, query):
    """Store only scalar float32 density; validate every bounded query."""
    import torch
    field=torch.empty(resolution**3,dtype=torch.float32,device="cpu")
    for start,pts in density_grid_blocks(resolution):
        values=query(pts).detach().to(device="cpu",dtype=torch.float32).reshape(-1)
        if len(values)!=len(pts) or not torch.isfinite(values).all():
            raise ValueError("Invalid neural density block")
        field[start:start+len(values)]=values
    return field.reshape(resolution,resolution,resolution)


def grid_self_test():
    import torch
    import numpy as np
    import trimesh
    n=17
    axis=torch.linspace(0.,1.,n)
    expected=torch.stack(torch.meshgrid(axis,axis,axis,indexing="ij"),dim=-1).reshape(-1,3)
    actual=torch.cat([pts for _,pts in density_grid_blocks(n,37)])
    assert torch.equal(expected,actual)
    field=evaluate_density_grid(n,lambda p:p[:,0]+2*p[:,1]+3*p[:,2])
    assert torch.equal(field.reshape(-1),expected[:,0]+2*expected[:,1]+3*expected[:,2])
    # Known scalar field, not a neural-quality claim.
    errors=[]
    counts=[]
    target=4/3*math.pi*.65**3
    for size in (32,96):
        f=evaluate_density_grid(size,lambda p:25+10*(.65**2-((2*p-1)**2).sum(dim=1)))
        v,faces=lewiner_surface(f.numpy(),25,1)
        mesh=trimesh.Trimesh(vertices=v,faces=faces,process=False)
        assert mesh.is_volume
        errors.append(abs(mesh.volume-target))
        counts.append(len(faces))
    assert errors[1]<errors[0] and counts[1]>counts[0]
    return {"grid_order_exact":True,"block_points_max":65536,"sphere_volume_error":errors,"sphere_faces":counts,"actual_neural_inference":False}


def lewiner_surface(density, threshold, radius):
    """Extract the same sampled neural field using ambiguity-resolving marching cubes."""
    import numpy as np
    from skimage.measure import marching_cubes
    field = np.asarray(density, dtype=np.float32)
    if field.ndim != 3 or len(set(field.shape)) != 1 or not np.isfinite(field).all():
        raise ValueError("Invalid cubic density field")
    if not float(field.min()) < threshold < float(field.max()):
        raise ValueError("No surface crosses the requested density threshold")
    step = 2 * radius / (field.shape[0] - 1)
    vertices, faces, _, _ = marching_cubes(field, level=threshold, spacing=(step,)*3,
        gradient_direction="ascent", method="lewiner", allow_degenerate=False)
    return vertices - radius, faces


def mesh_statistics(mesh):
    import numpy as np
    counts = np.bincount(mesh.edges_unique_inverse, minlength=len(mesh.edges_unique))
    return {"vertices": len(mesh.vertices), "triangles": len(mesh.faces),
        "boundary_edges": int(np.count_nonzero(counts == 1)),
        "nonmanifold_edges": int(np.count_nonzero(counts > 2)),
        "watertight": bool(mesh.is_watertight), "positive_volume": bool(mesh.is_volume),
        "winding_consistent": bool(mesh.is_winding_consistent),
        "components": int(mesh.body_count), "bounds": mesh.bounds.tolist()}


def extraction_self_test():
    import numpy as np
    import trimesh
    axis = np.linspace(-1, 1, 32)
    x, y, z = np.meshgrid(axis, axis, axis, indexing="ij")
    field = 25 + 10 * (.65**2 - x*x - y*y - z*z)
    v, f = lewiner_surface(field, 25, 1)
    m = trimesh.Trimesh(vertices=v, faces=f, process=False)
    result = mesh_statistics(m)
    assert result["positive_volume"] and result["boundary_edges"] == 0
    assert result["nonmanifold_edges"] == 0 and result["components"] == 1
    assert abs(m.volume - 4/3*math.pi*.65**3) < .03
    assert np.max(np.abs(m.bounds - np.array([[-.65]*3,[.65]*3]))) < .01
    return result


def run():
    parser = argparse.ArgumentParser()
    parser.add_argument("--upstream", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--density-threshold", type=float, required=True)
    parser.add_argument("--geometry-only", action="store_true")
    parser.add_argument("--export-only", action="store_true")
    parser.add_argument("--adaptive-field", action="store_true")
    parser.add_argument("--local-detail", action="store_true")
    args, upstream_args = parser.parse_known_args()
    threshold = validate_threshold(args.density_threshold)
    if args.export_only and not args.geometry_only:raise ValueError("High-detail export requires geometry-only mode")
    if args.adaptive_field and not args.export_only:raise ValueError("Adaptive field requires explicit export-only mode")
    if args.local_detail and not args.export_only:raise ValueError("Local detail requires explicit export-only mode")
    upstream = args.upstream.resolve()
    sys.path.insert(0, str(upstream.parent))
    import torch
    from refine_surface import refine_surface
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
        import numpy as np
        import io
        import trimesh
        from tsr.utils import scale_tensor
        self.set_marching_cubes_resolution(resolution)
        helper = self.isosurface_helper
        meshes, comparisons, sampling_reports = [], [], []
        if args.adaptive_field and resolution!=384:raise ValueError('Adaptive export requires resolution 384')
        # Evaluate once, using the pinned engine grid and unchanged density.
        # Bound query batches independently of the extraction resolution.
        with torch.no_grad():
            for scene_code in scene_codes:
                def query(block):
                    pts=scale_tensor(block.to(scene_codes.device),helper.points_range,(-radius,radius))
                    return self.renderer.query_triplane(self.decoder,pts,scene_code)["density_act"]
                if args.adaptive_field:
                    from adaptive_field import sample_field
                    adaptive, sampling = sample_field(resolution, lambda points:query(torch.from_numpy(points)).detach().cpu().numpy(), threshold)
                    field=torch.from_numpy(adaptive)
                    sampling_reports.append(sampling)
                else:
                    field=evaluate_density_grid(resolution,query)
                    sampling_reports.append({'method':'uniform_grid','grid_resolution':resolution,'query_samples':resolution**3,'uniform_samples':resolution**3})
                def query_world(points):
                    pts=torch.as_tensor(points,dtype=torch.float32,device=scene_codes.device)
                    return self.renderer.query_triplane(self.decoder,pts,scene_code)['density_act'].detach().cpu().numpy()
                def refine(vertices, faces):
                    return refine_surface(vertices,faces,query_world,radius,resolution,threshold)
                def colored(vertices, faces):
                    colors = None
                    if has_vertex_color and not args.geometry_only:
                        colors = torch.cat([self.renderer.query_triplane(self.decoder, b, scene_code)["color"].detach().cpu() for b in torch.as_tensor(vertices, dtype=torch.float32, device=scene_codes.device).split(65536)]).numpy()
                    return trimesh.Trimesh(vertices=vertices, faces=faces, vertex_colors=colors, process=True)
                if resolution==384:
                    # Use the already verified ambiguity-resolving extractor.
                    # Avoid an unnecessary second high-resolution extraction.
                    lv,lf=lewiner_surface(field.numpy(),threshold,radius)
                    if len(lf)>(1_000_000 if args.export_only else 250000):
                        raise ValueError("High-detail mesh exceeds the selected triangle budget")
                    if args.export_only and len(lf)>250000:
                        from large_refine import refine_large
                        baseline=trimesh.Trimesh(vertices=lv,faces=lf,process=False)
                        if not baseline.is_volume:raise ValueError("High-detail export requires a closed positive-volume isosurface")
                        rv,refinement=refine_large(lv,lf,query_world,radius,resolution,threshold)
                        candidate=trimesh.Trimesh(vertices=rv,faces=lf,process=False)
                        if candidate.is_volume and candidate.body_count==baseline.body_count and candidate.euler_number==baseline.euler_number and .85<=candidate.volume/baseline.volume<=1.15:
                            alternative=candidate
                            refinement['selected']=refinement['moved_vertices']>0
                        else:
                            alternative=baseline
                            refinement['selected']=False
                            refinement['rejection']='Large refinement topology or volume gate failed'
                    else:
                        original_vertices=lv.copy()
                        lv,refinement=refine(lv,lf)
                        alternative=colored(lv,lf)
                        baseline=colored(original_vertices,lf)
                        if baseline.is_volume and not alternative.is_volume or len(alternative.faces)!=len(baseline.faces) or alternative.body_count!=baseline.body_count:
                            alternative=baseline
                            refinement['selected']=False
                            refinement['rejection']='Topology or positive volume changed during mesh construction'
                        else:
                            refinement['selected']=refinement['moved_vertices']>0
                    detail=None
                    if args.local_detail:
                        from local_detail import refine_local
                        step=2*radius/(resolution-1)
                        if not alternative.is_volume or np.max(np.abs(alternative.vertices))+.5*step>radius:
                            detail={"accepted":False,"reason":"Closed in-domain surface required"}
                        elif len(alternative.faces)>=1_000_000:
                            detail={"accepted":False,"reason":"Export face budget exhausted"}
                        else:
                            alternative,detail=refine_local(alternative,query_world,threshold,.5*step,.0005*step)
                    metrics=mesh_statistics(alternative)
                    meshes.append(alternative)
                    comparisons.append({"selected":"lewiner","lewiner":{"raw":metrics},
                        "same_density_field":not args.adaptive_field,"artificial_hole_fill":False,
                        "upstream_comparison_skipped":"High-resolution resource bound","refinement":refinement,"local_detail":detail})
                    continue
                uv, uf = helper(-(field.to(scene_codes.device) - threshold))
                uv = scale_tensor(uv, helper.points_range, (-radius, radius)).cpu().numpy()
                upstream_mesh = colored(uv, uf.cpu().numpy())
                lv, lf = lewiner_surface(field.numpy(), threshold, radius)
                alternative = colored(lv, lf)
                def measure(mesh):
                    raw = mesh_statistics(mesh)
                    restored = trimesh.load_scene(io.BytesIO(mesh.export(file_type="glb")), file_type="glb", process=False)
                    joined = trimesh.util.concatenate(restored.dump())
                    joined = trimesh.Trimesh(vertices=joined.vertices, faces=joined.faces, vertex_colors=joined.visual.vertex_colors if joined.visual.kind=="vertex" else None, process=True)
                    return {"raw":raw,"glb_roundtrip":mesh_statistics(joined)}
                old, new = measure(upstream_mesh), measure(alternative)
                # Only prefer the alternate extraction when the topology improves
                # without significant extent change or a native mesh-budget breach.
                extent_delta = float(np.max(np.abs(alternative.bounds-upstream_mesh.bounds)))
                within_domain = extent_delta <= 2*radius/(resolution-1)*2
                choose = (not old["glb_roundtrip"]["positive_volume"] and new["glb_roundtrip"]["positive_volume"]
                    and new["raw"]["positive_volume"] and len(alternative.faces)<=250000 and within_domain)
                refinement=None
                if choose and resolution==256 and args.geometry_only:
                    rv,refinement=refine(lv,lf)
                    refined=colored(rv,lf)
                    if refined.is_volume and len(refined.faces)==len(alternative.faces) and refined.body_count==alternative.body_count:
                        alternative=refined
                        refinement['selected']=refinement['moved_vertices']>0
                    else:
                        refinement['selected']=False
                        refinement['rejection']='Topology or positive volume changed during mesh construction'
                meshes.append(alternative if choose else upstream_mesh)
                comparisons.append({"upstream":old,"lewiner":new,"selected":"lewiner" if choose else "upstream",
                    "max_bound_delta":extent_delta,"within_two_grid_steps":bool(within_domain),
                    "same_density_field":True,"artificial_hole_fill":False,"refinement":refinement})
        args.receipt.write_text(json.dumps({"density_threshold": threshold,
            "domain_radius": radius, "boundary_grid_per_axis": 33,
            "boundary_faces": reports,"extractor_comparison":comparisons,
            "grid_resolution":resolution,"grid_samples":resolution**3,
            "grid_spacing_engine_units":2*radius/(resolution-1),
            "geometry_only":args.geometry_only,"export_only":args.export_only,"adaptive_field_requested":args.adaptive_field,
            "density_sampling":sampling_reports,"density_storage_bytes":4*resolution**3,
            "query_block_points_max":65536}, allow_nan=False), encoding="utf-8")
        return meshes

    TSR.extract_mesh = extract
    sys.argv = [str(upstream), *upstream_args]
    try:
        runpy.run_path(str(upstream), run_name="__main__")
    finally:
        TSR.extract_mesh = original


if __name__ == "__main__":
    if sys.argv[1:]==["--self-test"]:
        print(json.dumps({"extraction":extraction_self_test(),"grid":grid_self_test()},indent=2))
    else:
        run()
