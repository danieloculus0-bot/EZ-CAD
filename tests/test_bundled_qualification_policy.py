"""The candidate exception is intentionally narrower than a skipped test."""
import unittest
from types import SimpleNamespace
from installer.verify_bundled_tests import candidate_exception, KNOWN_TEST


def result(test=KNOWN_TEST, trace='AssertionError: 1.5441646765472095 not less than 1.3',
           errors=(), extra=(), unexpected=()):
    case = SimpleNamespace(id=lambda: test)
    return SimpleNamespace(failures=[(case, trace), *extra],
                           errors=list(errors), unexpectedSuccesses=list(unexpected))


class BundledQualificationPolicy(unittest.TestCase):
    def test_exact_known_failure_only_in_windows_internal_mode(self):
        self.assertTrue(candidate_exception(result(), True, True))
        self.assertFalse(candidate_exception(result(), False, True))
        self.assertFalse(candidate_exception(result(), True, False))

    def test_no_other_test_or_assertion_allowed(self):
        self.assertFalse(candidate_exception(result(test='test_other.Failure.test'), True, True))
        self.assertFalse(candidate_exception(result(trace='AssertionError: wrong view count'), True, True))
        self.assertFalse(candidate_exception(result(trace='AssertionError: 0.5 not less than 1.3'), True, True))

    def test_new_failures_and_errors_are_fatal(self):
        self.assertFalse(candidate_exception(result(extra=[('other', 'failure')]), True, True))
        self.assertFalse(candidate_exception(result(errors=[('other', 'error')]), True, True))
        self.assertFalse(candidate_exception(result(unexpected=['other']), True, True))

    def test_success_is_not_a_waiver(self):
        clean = SimpleNamespace(failures=[], errors=[], unexpectedSuccesses=[])
        self.assertFalse(candidate_exception(clean, True, True))


if __name__ == '__main__':
    unittest.main()
