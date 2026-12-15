"""Reference values, malformed input and tentative review behavior."""
import copy
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core import analyze_case, kcl_residuals, perturb_resistor, solve_case


def q(value, unit):
    return {"value": value, "unit": unit}


def case(topic, **params):
    return {"id": "test", "title": "測試案例", "topic": topic, "params": params,
            "question": "計算並核對理論值。"}


def nodal():
    return case("nodal", known_voltages={"0": 0, "S": 12}, unknown_nodes=["A"], resistors=[
        {"id": "R1", "n1": "S", "n2": "A", "resistance": q(2, "kΩ")},
        {"id": "R2", "n1": "A", "n2": "0", "resistance": q(2, "kΩ")},
        {"id": "R3", "n1": "A", "n2": "0", "resistance": q(2, "kΩ")},
    ])


def pf_case():
    return case("power_factor", voltage=q(120, "V"), frequency=q(60, "Hz"), loads=[
        {"power": q(24, "kW"), "pf": 0.8, "mode": "lagging"},
        {"power": q(40, "kW"), "pf": 0.95, "mode": "lagging"},
    ])


def answer(data, quantity, value, unit, reasoning="先換算單位，再代入公式。"):
    result = copy.deepcopy(data)
    result["student_answer"] = {"quantity": quantity, "value": value, "unit": unit, "reasoning": reasoning}
    return result


class CoreTests(unittest.TestCase):
    def test_ohm_and_kilo_units(self):
        results = solve_case(case("ohm", voltage=q(6, "V"), resistance=q(2, "kΩ")))["result"]
        self.assertAlmostEqual(results["current"]["value"], 0.003)
        self.assertAlmostEqual(results["power"]["value"], 0.018)
        self.assertEqual(results["current"]["unit"], "A")

    def test_megaohm_and_zero_voltage(self):
        self.assertAlmostEqual(solve_case(case("ohm", voltage=q(9, "V"), resistance=q(3, "MΩ")))["result"]["current"]["value"], 3e-6)
        zero = solve_case(case("ohm", voltage=q(0, "V"), resistance=q(100, "Ω")))
        self.assertEqual(zero["result"]["power"]["value"], 0)

    def test_divider_empty_load_and_loaded_reference(self):
        data = case("divider", voltage=q(9, "V"), r1=q(20, "kΩ"), r2=q(10, "kΩ"))
        result = solve_case(data)["result"]
        self.assertEqual(result["unloaded_voltage"]["value"], 3)
        self.assertEqual(result["loaded_voltage"]["value"], 3)
        data["params"]["load"] = q(10, "kΩ")
        self.assertAlmostEqual(solve_case(data)["result"]["loaded_voltage"]["value"], 1.8)

    def test_rc_si_and_micro_units(self):
        data = case("rc", voltage=q(5, "V"), resistance=q(20, "kΩ"), capacitance=q(50, "μF"), time=q(1, "s"))
        result = solve_case(data)["result"]
        self.assertAlmostEqual(result["tau"]["value"], 1)
        self.assertAlmostEqual(result["capacitor_voltage"]["value"], 3.1606027941427883)
        self.assertAlmostEqual(result["charge_fraction"]["value"], 0.6321205588285577)

    def test_rc_milliseconds_nano_and_zero_time(self):
        data = case("rc", voltage=q(10, "V"), resistance=q(10, "kΩ"), capacitance=q(100, "nF"), time=q(1, "ms"))
        self.assertAlmostEqual(solve_case(data)["result"]["capacitor_voltage"]["value"], 6.321205588285577)
        data["params"]["time"] = q(0, "s")
        self.assertEqual(solve_case(data)["result"]["capacitor_voltage"]["value"], 0)

    def test_power_factor_screenshot_reference(self):
        results = solve_case(pf_case())["result"]
        self.assertEqual(results["active_power"]["value"], 64000)
        self.assertAlmostEqual(results["reactive_power"]["value"], 31147.364207154526, places=6)
        self.assertAlmostEqual(results["apparent_power"]["value"], 71176.95060237641, places=6)
        self.assertAlmostEqual(results["power_factor"]["value"], 0.899167489733161)
        self.assertAlmostEqual(results["capacitor"]["value"], 0.005737565946588213)

    def test_leading_reactive_power_and_unity(self):
        data = pf_case()
        data["params"]["loads"] = [{"power": q(100, "W"), "pf": 1, "mode": "leading"}]
        self.assertEqual(solve_case(data)["result"]["capacitor"]["value"], 0)
        data["params"]["loads"][0]["pf"] = 0.8
        with self.assertRaisesRegex(ValueError, "電感"):
            solve_case(data)

    def test_input_type_nonfinite_and_missing_fields(self):
        for invalid in (True, False, float("nan"), float("inf"), "6", None):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError):
                    solve_case(case("ohm", voltage=q(invalid, "V"), resistance=q(1, "kΩ")))
        with self.assertRaisesRegex(ValueError, "resistance"):
            solve_case(case("ohm", voltage=q(6, "V")))
        with self.assertRaises(ValueError):
            solve_case({"topic": "unknown", "params": {}})

    def test_positive_values_and_units(self):
        for resistance in (0, -1):
            with self.assertRaises(ValueError):
                solve_case(case("ohm", voltage=q(5, "V"), resistance=q(resistance, "Ω")))
        with self.assertRaises(ValueError):
            solve_case(case("ohm", voltage=q(5, "mV"), resistance=q(1, "Ω")))
        data = pf_case()
        for invalid in (0, 1.1, True, float("nan")):
            data["params"]["loads"][0]["pf"] = invalid
            with self.assertRaises(ValueError):
                solve_case(data)

    def test_nodal_reference_and_kcl(self):
        solved = solve_case(nodal())
        self.assertAlmostEqual(solved["result"]["voltage_A"]["value"], 4)
        self.assertAlmostEqual(solved["kcl_residuals"]["A"]["value"], 0)
        self.assertAlmostEqual(kcl_residuals(nodal(), {"A": 6})["A"]["value"], 0.003)

    def test_two_unknown_nodal_system(self):
        data = case("nodal", known_voltages={"0": 0, "S": 12}, unknown_nodes=["A", "B"], resistors=[
            {"id": "R1", "n1": "S", "n2": "A", "resistance": q(1, "kΩ")},
            {"id": "R2", "n1": "A", "n2": "B", "resistance": q(1, "kΩ")},
            {"id": "R3", "n1": "B", "n2": "0", "resistance": q(1, "kΩ")},
        ])
        results = solve_case(data)
        self.assertAlmostEqual(results["result"]["voltage_A"]["value"], 8)
        self.assertAlmostEqual(results["result"]["voltage_B"]["value"], 4)
        self.assertTrue(all(abs(r["value"]) < 1e-12 for r in results["kcl_residuals"].values()))

    def test_nodal_floating_duplicate_and_unknown_nodes_rejected(self):
        base = nodal()
        cases = []
        floating = copy.deepcopy(base)
        floating["params"]["resistors"] = [{"id": "R1", "n1": "0", "n2": "S", "resistance": q(1, "kΩ")}]
        cases.append(floating)
        duplicate = copy.deepcopy(base)
        duplicate["params"]["resistors"][1]["id"] = "R1"
        cases.append(duplicate)
        bad_node = copy.deepcopy(base)
        bad_node["params"]["resistors"][0]["n1"] = "undeclared"
        cases.append(bad_node)
        too_many = copy.deepcopy(base)
        too_many["params"]["unknown_nodes"] = ["A", "B", "C", "D"]
        cases.append(too_many)
        for data in cases:
            with self.assertRaises(ValueError):
                solve_case(data)

    def test_counterexample_changes_only_one_resistor(self):
        original = nodal()
        saved = copy.deepcopy(original)
        changed = perturb_resistor(original, "R3", q(4, "kΩ"))
        self.assertEqual(original, saved)
        self.assertAlmostEqual(solve_case(changed)["result"]["voltage_A"]["value"], 4.8)
        expected = copy.deepcopy(original)
        expected["params"]["resistors"][2]["resistance"] = q(4, "kΩ")
        self.assertEqual(changed, expected)
        with self.assertRaises(ValueError):
            perturb_resistor(original, "missing", q(4, "kΩ"))

    def test_nodal_candidate_is_explicitly_tentative(self):
        result = analyze_case(answer(nodal(), "voltage_A", 6, "V"))
        self.assertEqual(result["verdict"], "數值不符")
        self.assertAlmostEqual(result["kcl_residuals"]["A"]["value"], 0.003)
        finding = next(f for f in result["findings"] if f["category"] == "branch_omission_candidate")
        self.assertIn("R2", finding["evidence"])
        self.assertIn("R3", finding["evidence"])
        self.assertIn("候選", finding["evidence"])
        self.assertIn(finding["suggestion"], result["review_hint"])
        self.assertIn("待驗證", result["review_hint"])

    def test_no_answer_and_no_reasoning(self):
        data = case("ohm", voltage=q(6, "V"), resistance=q(2, "kΩ"))
        result = analyze_case(data)
        self.assertEqual(result["verdict"], "待補解題過程")
        self.assertIn("無法辨認", result["findings"][0]["evidence"])
        result = analyze_case(answer(data, "current", 3, "mA", ""))
        self.assertEqual(result["verdict"], "數值符合")
        self.assertIn("reasoning_missing", [f["category"] for f in result["findings"]])

    def test_answer_unit_conversion_and_wrong_scale(self):
        data = case("ohm", voltage=q(6, "V"), resistance=q(2, "kΩ"))
        self.assertEqual(analyze_case(answer(data, "current", 3, "mA"))["verdict"], "數值符合")
        wrong = analyze_case(answer(data, "current", 3, "A"))
        self.assertIn("unit_scale", [f["category"] for f in wrong["findings"]])

    def test_loaded_as_unloaded_candidate(self):
        data = case("divider", voltage=q(9, "V"), r1=q(20, "kΩ"), r2=q(10, "kΩ"), load=q(10, "kΩ"))
        wrong = analyze_case(answer(data, "loaded_voltage", 3, "V"))
        self.assertIn("loaded_as_unloaded", [f["category"] for f in wrong["findings"]])

    def test_rc_initial_and_one_tau_candidates(self):
        data = case("rc", voltage=q(5, "V"), resistance=q(20, "kΩ"), capacitance=q(50, "μF"), time=q(0, "s"))
        wrong = analyze_case(answer(data, "capacitor_voltage", 5, "V"))
        self.assertIn("rc_initial_condition", [f["category"] for f in wrong["findings"]])
        data["params"]["time"] = q(2, "s")
        wrong = analyze_case(answer(data, "capacitor_voltage", 3.160602794, "V"))
        self.assertIn("rc_one_tau_assumption", [f["category"] for f in wrong["findings"]])

    def test_pf_direct_average_candidate(self):
        wrong = analyze_case(answer(pf_case(), "power_factor", 0.875, "1"))
        self.assertEqual(wrong["verdict"], "數值不符")
        self.assertIn("pf_average", [f["category"] for f in wrong["findings"]])

    def test_rc_early_steady_state_needs_numeric_and_text_evidence(self):
        data = case("rc", voltage=q(5, "V"), resistance=q(10, "kΩ"), capacitance=q(100, "uF"), time=q(1, "s"))
        result = analyze_case(answer(data, "capacitor_voltage", 5, "V", "一個時間常數後已充飽。"))
        finding = next(f for f in result["findings"] if f["category"] == "early_steady_state")
        self.assertIn("可能", finding["evidence"])
        numeric_only = analyze_case(answer(data, "capacitor_voltage", 5, "V", ""))
        self.assertNotIn("early_steady_state", [f["category"] for f in numeric_only["findings"]])
        data["params"]["time"] = q(5, "s")
        near_final = analyze_case(answer(data, "capacitor_voltage", 5, "V", "使用穩態近似。"))
        self.assertNotIn("early_steady_state", [f["category"] for f in near_final["findings"]])

    def test_pf_capacitance_missing_factors(self):
        data = pf_case()
        for erroneous in (31147.364207154526 / 120 ** 2,
                          31147.364207154526 / (2 * math.pi * 60)):
            wrong = analyze_case(answer(data, "capacitor", erroneous, "F"))
            self.assertIn("pf_capacitance_formula", [f["category"] for f in wrong["findings"]])

    def test_invalid_student_answers_rejected(self):
        data = case("ohm", voltage=q(6, "V"), resistance=q(2, "kΩ"))
        for quantity, value, unit in (("missing", 1, "A"), ("current", True, "A"),
                                      ("current", float("nan"), "A"), ("current", 3, "V")):
            with self.assertRaises(ValueError):
                analyze_case(answer(data, quantity, value, unit))

    def test_matching_nodal_value_has_zero_residual(self):
        result = analyze_case(answer(nodal(), "voltage_A", 4, "V"))
        self.assertEqual(result["verdict"], "數值符合")
        self.assertAlmostEqual(result["kcl_residuals"]["A"]["value"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
