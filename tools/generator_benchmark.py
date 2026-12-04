"""Generator geometric-fidelity benchmark CLI.

Self-test (synthetic, no neural inference)::

    python tools/generator_benchmark.py --self-test

Evaluate a real reconstruction against a reference (file or corpus shape)::

    python tools/generator_benchmark.py --candidate out.glb --reference corpus:box_100x60x40 \
        --alignment axes_icp --scale rms_radius --output report.json

The candidate is only read; reports never include source image bytes. Any
real-weight numbers must come from running this on actual generator output;
this tool fabricates nothing and labels every self-test result
``actual_neural_inference: false``.
"""
import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np
import trimesh

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ezcad import generator_acceptance as ga  # noqa: E402


def _case(name, candidate, reference, expect, **kw):
    report = ga.evaluate(candidate, reference, **kw)
    m = report['metrics']
    checks = []
    for key, (target, tol) in expect.items():
        if key == 'chamfer_l1_mm':
            value = m['deviation']['chamfer_l1_mm']
        elif key == 'hausdorff_mm':
            value = m['deviation']['hausdorff_mm']
        elif key == 'completeness':
            value = m['deviation']['coverage'][0]['completeness']
        elif key == 'accuracy':
            value = m['deviation']['coverage'][0]['accuracy']
        elif key == 'scale_ratio':
            value = m['physical_scale']['rms_radius_ratio']
        elif key == 'components':
            value = m['candidate']['topology']['components']
        elif key == 'boundary_edges':
            value = m['candidate']['topology']['boundary_edges']
        else:
            raise KeyError(key)
        checks.append({'metric': key, 'expected': target, 'tolerance': tol, 'measured': value,
                       'passed': abs(value - target) <= tol})
    return {'case': name, 'reference': reference if isinstance(reference, str) else None,
            'alignment': kw.get('alignment', 'centroid'), 'scale': kw.get('scale', 'none'),
            'physical_scale_status': m['physical_scale']['status'],
            'watertight': m['candidate']['topology']['watertight'],
            'checks': checks, 'passed': all(c['passed'] for c in checks),
            'metrics_sha256': report['metrics_sha256'],
            'metric_wall_s': report['runtime']['metric_wall_s']}


def self_test(samples=2048):
    """Known synthetic perturbations with analytic expected metrics."""
    c = ga.corpus()
    box = c['box_100x60x40']['mesh']
    cases = []
    for offset in (0.5, 2.0):
        cases.append(_case('sphere_offset_%gmm' % offset, ga.make_uv_sphere(50 + offset), 'sphere_r50',
                           {'chamfer_l1_mm': (offset, 1e-3 * offset),
                            'hausdorff_mm': (offset, 1e-3 * offset),
                            'scale_ratio': ((50 + offset) / 50, 1e-9)},
                           alignment='none', samples=samples, thresholds_mm=[offset * 1.5]))
    cases.append(_case('sphere_scaled_rms_normalized', ga.make_uv_sphere(60.0), 'sphere_r50',
                       {'chamfer_l1_mm': (0.0, 1e-9), 'scale_ratio': (1.2, 1e-9)},
                       scale='rms_radius', samples=samples))
    top = [i for i, f in enumerate(box.faces) if np.all(box.vertices[f][:, 2] == 40)]
    opened = trimesh.Trimesh(box.vertices, np.delete(box.faces, top, axis=0), process=False)
    cases.append(_case('box_missing_top_face', opened, 'box_100x60x40',
                       {'completeness': (1 - 90 * 50 / 24800, 0.03), 'accuracy': (1.0, 0.0),
                        'hausdorff_mm': (30.0, 2.0), 'boundary_edges': (4, 0)},
                       alignment='none', samples=samples, thresholds_mm=[5.0]))
    stray = ga.make_box((10, 10, 10))
    stray.apply_translation([300, 0, 0])
    cases.append(_case('box_with_stray_component', trimesh.util.concatenate([box, stray]),
                       'box_100x60x40',
                       {'accuracy': (1 - 600 / 25400, 0.015), 'completeness': (1.0, 0.0),
                        'components': (2, 0)},
                       alignment='none', samples=samples, thresholds_mm=[1.0]))
    moved = box.copy()
    moved.apply_transform(trimesh.transformations.rotation_matrix(math.pi / 2, [1, 0, 0]))
    moved.apply_translation([12, -30, 4])
    cases.append(_case('box_rotated_90_translated', moved, 'box_100x60x40',
                       {'chamfer_l1_mm': (0.0, 1e-9)}, alignment='axes', samples=samples))
    tilted = box.copy()
    tilted.apply_transform(trimesh.transformations.rotation_matrix(math.radians(8), [.3, .2, 1]))
    cases.append(_case('box_tilted_8deg_icp', tilted, 'box_100x60x40',
                       {'chamfer_l1_mm': (0.0, 0.02)}, alignment='axes_icp', samples=samples))
    return {'actual_neural_inference': False, 'method_version': ga.METHOD_VERSION,
            'corpus': {k: {'fingerprint': v['fingerprint'],
                           'pinned': v['fingerprint'] == ga.CORPUS_FINGERPRINTS[k],
                           'analytic_volume_mm3': v['analytic_volume_mm3'],
                           'analytic_area_mm2': v['analytic_area_mm2'],
                           'triangles': len(v['mesh'].faces)} for k, v in c.items()},
            'cases': cases,
            'passed': all(x['passed'] for x in cases)
            and all(v['fingerprint'] == ga.CORPUS_FINGERPRINTS[k] for k, v in c.items())}


def _load(spec):
    if spec.startswith('corpus:'):
        return spec.split(':', 1)[1]
    path = Path(spec)
    return ga.load_mesh(path.read_bytes(), path.suffix)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--self-test', action='store_true')
    p.add_argument('--candidate', help='Generated mesh (GLB/STL/OBJ/PLY/3MF)')
    p.add_argument('--reference', help='Reference mesh file or corpus:<name>')
    p.add_argument('--alignment', choices=ga.ALIGNMENTS, default='centroid')
    p.add_argument('--scale', choices=ga.SCALES, default='none')
    p.add_argument('--samples', type=int, default=ga.DEFAULT_SAMPLES)
    p.add_argument('--threshold', type=float, action='append', dest='thresholds',
                   help='Coverage threshold in mm (repeatable); default 0.5/1/2%% of diagonal')
    p.add_argument('--output', type=Path, help='Write the JSON report here (must not exist)')
    a = p.parse_args(argv)
    if a.self_test:
        result = self_test()
    else:
        if not a.candidate or not a.reference:
            p.error('--candidate and --reference are required unless --self-test')
        report = ga.evaluate(_load(a.candidate), _load(a.reference), alignment=a.alignment,
                             scale=a.scale, samples=a.samples, thresholds_mm=a.thresholds)
        report['gate'] = ga.gate(report) if a.thresholds is None else None
        result = report
    text = json.dumps(result, indent=2, allow_nan=False)
    if a.output:
        if a.output.exists():
            p.error('Choose an unused output path')
        a.output.write_text(text)
    print(text)
    if a.self_test and not result['passed']:
        raise SystemExit('Generator benchmark self-test failed')


if __name__ == '__main__':
    main()
