"""Public test selection. The historical archive tests have separate byte scopes."""
import unittest

ARCHIVE_ONLY = {
    'tests.test_custody.ResilientCustodyTests.test_historical_evidence_is_intact',
    'tests.test_layers.LayeredOrganizationTests.test_old_evidence_digests',
    'tests.test_role_shift.RoleShiftTests.test_old_evidence',
    'tests.independent_replication.test_replication.ReplicationTest.test_freeze_and_catalogue_are_separate',
}


def iter_tests(suite):
    for entry in suite:
        if isinstance(entry, unittest.TestSuite):
            yield from iter_tests(entry)
        else:
            yield entry


if __name__ == '__main__':
    all_tests = list(iter_tests(unittest.defaultTestLoader.discover('.')))
    suite = unittest.TestSuite(test for test in all_tests if test.id() not in ARCHIVE_ONLY)
    print('Excluded historical identity checks:', *sorted(ARCHIVE_ONLY), sep='\n', flush=True)
    if not unittest.TextTestRunner().run(suite).wasSuccessful():
        raise SystemExit(1)
