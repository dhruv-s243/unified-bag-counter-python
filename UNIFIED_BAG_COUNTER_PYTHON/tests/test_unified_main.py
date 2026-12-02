"""
Unit tests for Unified Main Entry Point (main.py).
Verifies application selection, plant validation, parameter parsing,
and strict rejection of invalid combinations.
"""

import unittest
from main import validate_selection, VALID_COMBINATIONS


class TestUnifiedMain(unittest.TestCase):
    def test_valid_combinations(self):
        # WLM Bokaro
        app, plant = validate_selection("WLM", "BOKARO")
        self.assertEqual(app, "WLM")
        self.assertEqual(plant, "BOKARO")

        # TLM JK Lakshmi
        app, plant = validate_selection("TLM", "JK_LAKSHMI")
        self.assertEqual(app, "TLM")
        self.assertEqual(plant, "JK_LAKSHMI")

        # TLM Patratu
        app, plant = validate_selection("TLM", "PATRATU")
        self.assertEqual(app, "TLM")
        self.assertEqual(plant, "PATRATU")

    def test_case_and_formatting_tolerance(self):
        app, plant = validate_selection("wlm", "bokaro")
        self.assertEqual(app, "WLM")
        self.assertEqual(plant, "BOKARO")

        app, plant = validate_selection("tlm", "jk-lakshmi")
        self.assertEqual(app, "TLM")
        self.assertEqual(plant, "JK_LAKSHMI")

        app, plant = validate_selection("tlm", "jk lakshmi")
        self.assertEqual(app, "TLM")
        self.assertEqual(plant, "JK_LAKSHMI")

    def test_invalid_combinations_rejected(self):
        # WLM cannot run JK Lakshmi
        with self.assertRaises(ValueError) as ctx:
            validate_selection("WLM", "JK_LAKSHMI")
        self.assertIn("Invalid combination", str(ctx.exception))

        # WLM cannot run Patratu
        with self.assertRaises(ValueError) as ctx:
            validate_selection("WLM", "PATRATU")
        self.assertIn("Invalid combination", str(ctx.exception))

        # TLM cannot run Bokaro
        with self.assertRaises(ValueError) as ctx:
            validate_selection("TLM", "BOKARO")
        self.assertIn("Invalid combination", str(ctx.exception))

        # Unknown application
        with self.assertRaises(ValueError) as ctx:
            validate_selection("INVALID_APP", "BOKARO")
        self.assertIn("Unsupported application", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
