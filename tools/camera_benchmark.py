"""Camera-estimation benchmark on the synthetic parametric head (no real person).

Runs ezcad.auto_camera.auto_bootstrap on known-camera captures of the
synthetic head across mesh spacing, landmark noise and seeds, and reports
whether cameras were produced, how many views were accepted, and focal error
against the true 1000 px focal length.

    python -m tools.camera_benchmark                 # default shared-focal model
    python -m tools.camera_benchmark --per-view      # previous independent model
"""
import argparse
import json
import time

import numpy as np

from ezcad.auto_camera import auto_bootstrap
from tools.synthetic_head import STABLE, scene

TRUE_FOCAL = 1000.


def run(spacings=(2., 3.), noises=(.3, 1.), seeds=range(5), shared='auto', max_error_px=2.):
    rows = []
    for spacing in spacings:
        for noise in noises:
            for seed in seeds:
                _, _, views = scene(spacing, noise, seed)
                req = [{'dimensions': [600, 800], 'observations': v['observations']} for v in views]
                start = time.perf_counter()
                row = {'spacing_mm': spacing, 'noise_px': noise, 'seed': seed, 'views': len(views)}
                try:
                    r = auto_bootstrap(req, list(STABLE), list(range(len(views))), max_error_px=max_error_px, shared_focal=shared)
                    accepted = [c for c in r['camera_estimates'] if c['accepted']]
                    err = [abs(c['focal_px']-TRUE_FOCAL) for c in accepted]
                    row.update(ok=True, camera_model=r['camera_model'], accepted=len(accepted),
                               focal_mean_abs_err_px=round(float(np.mean(err)), 1), focal_max_abs_err_px=round(float(np.max(err)), 1))
                except ValueError as exc:
                    row.update(ok=False, error=str(exc))
                row['seconds'] = round(time.perf_counter()-start, 2)
                rows.append(row)
    ok = [r for r in rows if r['ok']]
    summary = {'scenarios': len(rows), 'succeeded': len(ok), 'all_views_accepted': sum(r['accepted'] == r['views'] for r in ok),
               'median_focal_err_px': float(np.median([r['focal_mean_abs_err_px'] for r in ok])) if ok else None,
               'max_focal_err_px': max((r['focal_max_abs_err_px'] for r in ok), default=None)}
    return rows, summary


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--per-view', action='store_true', help='Disable the shared-focal model')
    parser.add_argument('--max-error-px', type=float, default=2.)
    a = parser.parse_args()
    rows, summary = run(shared=False if a.per_view else 'auto', max_error_px=a.max_error_px)
    for r in rows:
        print(json.dumps(r))
    print(json.dumps({'summary': summary, 'subject': 'synthetic parametric head (no real person)'}))
