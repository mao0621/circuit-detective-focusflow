"""Structured forms and supplied step checks never execute equation strings."""
import math
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core import solve_case
from forms import SPECS, build_case, default_case
from learning import review_nodal_branches, review_numeric_steps


class FormsLearningTests(unittest.TestCase):
    def test_default_forms_cover_all_ten_supported_models(self):
        self.assertEqual(len(SPECS), 10)
        for topic in SPECS:
            with self.subTest(topic=topic):
                data = default_case(topic)
                self.assertEqual(data["topic"], topic)
                result = solve_case(data)["result"]
                self.assertTrue(result)
                self.assertTrue(all(math.isfinite(q["value"]) for q in result.values()))

    def test_forms_reject_incomplete_values_wrong_units_and_invalid_numbers(self):
        for values, units in (([5], ["V"]), ([5, 2], ["V", "F"]),
                              ([True, 2], ["V", "kΩ"]), ([5, float("nan")], ["V", "kΩ"])):
            with self.assertRaises(ValueError):
                build_case("ohm", values, units)

    def test_numeric_steps_find_earliest_mismatch_after_unit_conversion(self):
        data = default_case("ohm")  # 5V/2kOhm = 2.5mA, P=12.5mW.
        rows = [["先算電流", "current", 2.5, "mA", "5/2000"],
                ["再算功率", "power", 125, "mW", "誤移小數點"],
                ["另一個錯答", "current", 2.5, "A", "尚未換單位"]]
        result = review_numeric_steps(data, rows)
        self.assertEqual(result["first_numeric_mismatch"], 2)
        self.assertEqual([c["matched"] for c in result["checks"]], [True, False, False])

    def test_equation_notes_are_preserved_without_execution(self):
        malicious = "__import__('os').system('unexpected-command')"
        data = default_case("ohm")
        with patch("os.system", side_effect=AssertionError("Equation text must not execute")) as command:
            result = review_numeric_steps(data, [["輸入文字", "current", 2.5, "mA", malicious]])
            self.assertEqual(result["checks"][0]["reasoning"], malicious)
            with self.assertRaises(ValueError):
                review_numeric_steps(data, [["不可執行", "current", malicious, "A", ""]])
            with self.assertRaises(ValueError):
                review_numeric_steps(data, [["不可當量名", malicious, 1, "A", ""]])
            command.assert_not_called()

    def test_nodal_missing_branch_and_outward_current_signs(self):
        data = default_case("nodal")
        rows = [["R1", -4, "mA", "(VA-12)/2000"], ["R2", 2, "mA", "VA/2000"]]
        result = review_nodal_branches(data, "A", 4, rows)
        self.assertEqual(result["missing_branches"], ["R3"])
        self.assertIsNone(result["first_current_mismatch"])
        self.assertAlmostEqual(result["checks"][0]["expected_outward_current_A"], -.004)
        rows[0][1] = 4
        self.assertEqual(review_nodal_branches(data, "A", 4, rows)["first_current_mismatch"], 1)

    def test_nodal_equation_text_does_not_execute_and_duplicate_ids_rejected(self):
        malicious = "__import__('os').system('unexpected-command')"
        data = default_case("nodal")
        with patch("os.system", side_effect=AssertionError("Equation text must not execute")) as command:
            result = review_nodal_branches(data, "A", 4, [["R1", -4, "mA", malicious]])
            self.assertEqual(result["checks"][0]["written_equation"], malicious)
            command.assert_not_called()
        with self.assertRaises(ValueError):
            review_nodal_branches(data, "A", 4, [["R1", -4, "mA"], ["R1", -4, "mA"]])


if __name__ == "__main__":
    unittest.main(verbosity=2)
