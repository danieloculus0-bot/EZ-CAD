"""Run the complete bundled-runtime suite and record an exact failure receipt.

Strict by default. Candidate packaging may acknowledge one documented
experimental accuracy failure, never a crash or a new failure. This is not
a release qualification waiver.
"""
import argparse
import json
import re
import sys
import unittest
from pathlib import Path

KNOWN_TEST = ('test_joint_camera.HeadPipeline.'
              'test_full_photo_pipeline_geometry_at_detector_noise')
KNOWN_ASSERTION = re.compile(
    r'^AssertionError: (\d+(?:\.\d+)?) not less than 1\.3\s*$')


def candidate_exception(result, candidate=False, windows=False):
    if not candidate or not windows or result.errors or result.unexpectedSuccesses:
        return False
    if len(result.failures) != 1:
        return False
    case, traceback = result.failures[0]
    last = traceback.strip().splitlines()[-1]
    match = KNOWN_ASSERTION.fullmatch(last)
    return (case.id() == KNOWN_TEST and match is not None
            and float(match.group(1)) >= 1.3)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--internal-candidate', action='store_true')
    parser.add_argument('--receipt', required=True, type=Path)
    args = parser.parse_args()
    import ezcad
    assert Path(ezcad.__file__).resolve().is_relative_to(
        Path(sys.executable).resolve().parent), ezcad.__file__
    # Use the checkout for tests and source-only verification helpers, not
    # the CAD runtime, which must be the embedded copy.
    sys.path.insert(0, str(Path('tests').resolve()))
    sys.path.append(str(Path.cwd()))
    result = unittest.TextTestRunner(verbosity=2).run(
        unittest.defaultTestLoader.discover('tests'))
    qualified = result.wasSuccessful()
    exception = candidate_exception(result, args.internal_candidate,
                                    sys.platform == 'win32')
    receipt = {
        'strict_suite_passed': qualified,
        'internal_candidate_only': args.internal_candidate,
        'known_experimental_failure_acknowledged': exception,
        'tests_run': result.testsRun,
        'skipped': [{'test': case.id(), 'reason': reason}
                    for case, reason in result.skipped],
        'failures': [{'test': case.id(), 'traceback': trace}
                     for case, trace in result.failures],
        'errors': [{'test': case.id(), 'traceback': trace}
                   for case, trace in result.errors],
        'unexpected_successes': [case.id() for case in result.unexpectedSuccesses],
    }
    args.receipt.parent.mkdir(parents=True, exist_ok=True)
    args.receipt.write_text(json.dumps(receipt, indent=2), encoding='utf-8')
    if exception:
        print('INTERNAL TEST PACKAGE ONLY: experimental reconstruction '
              'accuracy gate FAILED; public release not qualified.', flush=True)
    return 0 if qualified or exception else 1


if __name__ == '__main__':
    sys.exit(main())
