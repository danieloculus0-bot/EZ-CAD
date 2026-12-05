"""Run the mechanical design acceptance benchmarks end to end.

For each request: interpret → generate native parts/assembly → verify →
correct → re-verify → realism → export the full design package. Writes
``results.json`` with counts, corrections, timings and package manifests.

    python tools/mechdesign_benchmarks.py OUTPUT_DIR [--only A,B,...]
"""
import argparse
import json
import sys
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ezcad.mechdesign import engine                      # noqa: E402
from ezcad.mechdesign.package import export_package      # noqa: E402
from ezcad.mechdesign.realism import analyse             # noqa: E402

BENCHMARKS = {
    'A_toilet': 'Create a realistic 90 mm tall miniature toilet with an independently articulating seat and lid, functional '
                'spring-loaded flush lever, snap-fit assembly, hollow storage tank, removable tank cover, realistic floor '
                'flange, mounting bolt details, and an open drain passage. All components must be printable in PLA.',
    'B_vise': 'Design an adjustable bench vise with 2.5 in wide fixed and moving jaws, a threaded lead screw, guided linear '
              'motion on two rails, and a rotating T-handle. Verify assembly clearances. Print in PLA.',
    'C_enclosure': 'Snap-fit electronics enclosure for a 70 x 50 mm PCB with a removable lid, internal PCB mounting bosses for '
                   'M2.5 screws, a USB-C connector opening and a DC barrel jack opening, cable routing, and functional '
                   'snap-fit retention. Print in PETG.',
    'D_linkage': 'Articulating robotic arm linkage with three revolute joints, rotation limits, M3 fastener interfaces at each '
                 'joint, and motion and interference verification. PLA.',
    'E_fume_extractor': 'Modular fume extractor for a 120 mm fan with parametric fan mounting interfaces, a transition plenum, '
                        'replaceable filter cartridges, gasket interfaces, and modular printable components sized to fit a '
                        'Bambu Lab A1 mini.',
    'F_unseen_hinged_box': 'Make a 3 x 2 x 1.25 in hinged storage box with a pin-hinged lid that opens 110 degrees, a snap '
                           'latch, and two internal dividers, in PETG.',
    'G_unsupported': 'Design a desk lamp with an adjustable head and a weighted base.',
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('out')
    ap.add_argument('--only')
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    keys = [k for k in BENCHMARKS if not a.only or k.split('_')[0] in a.only.split(',')]
    results = json.loads((out / 'results.json').read_text()) if (out / 'results.json').exists() else {}
    for key in keys:
        text = BENCHMARKS[key]
        t0 = time.time()
        row = {'request': text}
        try:
            d, rep = engine.generate(text)
            row.update(archetype=d.archetype, units=d.units, components=[c['id'] for c in d.components],
                       counts=rep['counts'], passes=rep['passes'], seconds_generate_verify=round(time.time() - t0, 1),
                       requirements={k: sum(1 for r in d.requirements if r['kind'] == k) for k in ('explicit', 'inferred', 'uncertain')},
                       history=d.history, failing=[c for c in rep['checks'] if c['status'] == 'FAIL'],
                       unverified=[{'id': c['id'], 'check': c['check'], 'note': c.get('note')} for c in rep['checks'] if c['status'] == 'UNVERIFIED'])
            t1 = time.time()
            m = export_package(d, rep, out / key, zip_name=key + '.zip')
            row.update(package_files=len(m['files']), plates=m.get('plates'), realism=m.get('realism'),
                       seconds_package=round(time.time() - t1, 1), zip=m.get('zip'))
        except LookupError as exc:
            row.update(result='UNSUPPORTED', message=str(exc), seconds=round(time.time() - t0, 1))
        except Exception as exc:  # report, never hide
            row.update(result='ERROR', message=f'{type(exc).__name__}: {exc}', trace=traceback.format_exc()[-2000:])
        results[key] = row
        (out / 'results.json').write_text(json.dumps(results, indent=1, default=str))
        print(key, row.get('counts') or row.get('result'), row.get('seconds_generate_verify'), flush=True)


if __name__ == '__main__':
    main()
