"""
Master Test Runner for Unified Bag Counter.
Executes all test suites across Common Services, WLM Bokaro,
TLM JK Lakshmi, TLM Patratu, and Main Entrypoint.
"""

import sys
import unittest

from tests.test_common_services import TestCommonServices
from tests.test_wlm_bokaro import TestWLMBokaro
from tests.test_tlm_jk_lakshmi import TestTLMJKLakshmi
from tests.test_tlm_patratu import TestTLMPatratu
from tests.test_unified_main import TestUnifiedMain


def run_all():
    suite = unittest.TestSuite()
    loader = unittest.TestLoader()

    suite.addTests(loader.loadTestsFromTestCase(TestCommonServices))
    suite.addTests(loader.loadTestsFromTestCase(TestWLMBokaro))
    suite.addTests(loader.loadTestsFromTestCase(TestTLMJKLakshmi))
    suite.addTests(loader.loadTestsFromTestCase(TestTLMPatratu))
    suite.addTests(loader.loadTestsFromTestCase(TestUnifiedMain))

    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)

    print("\n" + "=" * 60)
    print("UNIFIED BAG COUNTER TEST EXECUTION SUMMARY")
    print("=" * 60)
    print(f"Total Tests Run: {result.testsRun}")
    print(f"Total Failures:  {len(result.failures)}")
    print(f"Total Errors:    {len(result.errors)}")
    print("=" * 60)

    if result.wasSuccessful():
        print("ALL TESTS PASSED SUCCESSFULLY.")
        return 0
    else:
        print("SOME TESTS FAILED.")
        return 1


if __name__ == "__main__":
    sys.exit(run_all())
