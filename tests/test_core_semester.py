"""Hand-checkable chapter 8–13 ideal-model calculations and input boundaries."""
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core import analyze_case, solve_case


def q(value, unit):
    return {"value": value, "unit": unit}


def case(topic, **params):
    return {"id": "semester-test", "title": "學期題型驗算", "topic": topic, "params": params}


def rlc(resistance, time=1):
    return case("second_order_rlc", voltage=q(1, "V"), resistance=q(resistance, "Ω"),
                inductance=q(1, "H"), capacitance=q(1, "F"), time=q(time, "s"))


def ac(resistance=3, capacitance=0.2):
    return case("ac_rlc", voltage=q(100, "V"), frequency=q(1 / (2 * math.pi), "Hz"),
                resistance=q(resistance, "Ω"), inductance=q(1, "H"), capacitance=q(capacitance, "F"))


def three_phase(connection="Y", reactance=4):
    return case("balanced_three_phase", line_voltage=q(100 * math.sqrt(3), "V"), connection=connection,
                phase_resistance=q(3, "Ω"), phase_reactance=q(reactance, "Ω"))


def coils(orientation="aiding"):
    return case("coupled_inductors", inductance_1=q(4, "H"), inductance_2=q(9, "H"), coupling=0.5,
                orientation=orientation, frequency=q(50, "Hz"), current_rms=q(2, "A"))


class SemesterCoreTests(unittest.TestCase):
    def test_second_order_critical_double_root(self):
        solved = solve_case(rlc(2))
        self.assertEqual(solved["damping"], "critical")
        self.assertEqual(solved["result"]["alpha"]["value"], 1)
        self.assertEqual(solved["result"]["omega0"]["value"], 1)
        self.assertAlmostEqual(solved["result"]["capacitor_voltage"]["value"], 1 - 2 / math.e)

    def test_second_order_underdamped_first_peak(self):
        solved = solve_case(rlc(1, 2 * math.pi / math.sqrt(3)))
        self.assertEqual(solved["damping"], "underdamped")
        # At wd*t=pi, sin=0 and cos=-1, so the first peak is 1+exp(-pi/sqrt(3)).
        self.assertAlmostEqual(solved["result"]["capacitor_voltage"]["value"], 1 + math.exp(-math.pi / math.sqrt(3)))

    def test_second_order_overdamped_two_distinct_roots(self):
        # R=3,L=C=1 gives roots (-3 +/- sqrt(5))/2.
        slow = (-3 + math.sqrt(5)) / 2
        fast = (-3 - math.sqrt(5)) / 2
        reference = 1 + (fast * math.exp(slow) - slow * math.exp(fast)) / math.sqrt(5)
        solved = solve_case(rlc(3))
        self.assertEqual(solved["damping"], "overdamped")
        self.assertAlmostEqual(solved["result"]["capacitor_voltage"]["value"], reference)

    def test_second_order_zero_initial_undamped_and_small_time(self):
        self.assertEqual(solve_case(rlc(3, 0))["result"]["capacitor_voltage"]["value"], 0)
        self.assertAlmostEqual(solve_case(rlc(0, math.pi))["result"]["capacitor_voltage"]["value"], 2)
        tiny = solve_case(rlc(2, 1e-9))["result"]["capacitor_voltage"]["value"]
        self.assertAlmostEqual(tiny / 5e-19, 1, places=7)
        self.assertEqual(solve_case(rlc(2, 1e6))["result"]["capacitor_voltage"]["value"], 1)

    def test_second_order_near_critical_is_finite(self):
        expected = 1 - 2 / math.e
        for resistance in (2 - 1e-8, 2 + 1e-8):
            actual = solve_case(rlc(resistance))["result"]["capacitor_voltage"]["value"]
            self.assertTrue(math.isfinite(actual))
            self.assertAlmostEqual(actual, expected, places=7)

    def test_phasor_peak_rms_and_rectangular_components(self):
        data = case("phasor", voltage_peak=q(10 * math.sqrt(2), "V"), phase=q(45, "deg"), frequency=q(60, "Hz"))
        results = solve_case(data)["result"]
        self.assertAlmostEqual(results["voltage_rms"]["value"], 10)
        self.assertAlmostEqual(results["phasor_real"]["value"], 5 * math.sqrt(2))
        self.assertAlmostEqual(results["phasor_imag"]["value"], 5 * math.sqrt(2))
        self.assertAlmostEqual(results["omega"]["value"], 120 * math.pi)

    def test_phasor_negative_quarter_turn_and_zero_magnitude(self):
        data = case("phasor", voltage_peak=q(2, "V"), phase=q(-90, "°"), frequency=q(50, "Hz"))
        results = solve_case(data)["result"]
        self.assertAlmostEqual(results["phasor_real"]["value"], 0)
        self.assertAlmostEqual(results["phasor_imag"]["value"], -math.sqrt(2))
        data["params"]["voltage_peak"] = q(0, "V")
        self.assertEqual(solve_case(data)["result"]["phasor_imag"]["value"], 0)

    def test_ac_series_capacitive_345_impedance_triangle(self):
        results = solve_case(ac())["result"]
        expected = {"real_impedance": 3, "imag_impedance": -4, "impedance_magnitude": 5,
                    "current_rms": 20, "power_factor": 0.6, "active_power": 1200,
                    "reactive_power": -1600, "apparent_power": 2000}
        for key, value in expected.items():
            self.assertAlmostEqual(results[key]["value"], value, msg=key)
        self.assertAlmostEqual(results["phase_angle"]["value"], -53.13010235415598)

    def test_ac_resonance_and_zero_impedance_rejection(self):
        results = solve_case(ac(resistance=10, capacitance=1))["result"]
        self.assertAlmostEqual(results["current_rms"]["value"], 10)
        self.assertAlmostEqual(results["power_factor"]["value"], 1)
        self.assertAlmostEqual(results["active_power"]["value"], 1000)
        self.assertAlmostEqual(results["reactive_power"]["value"], 0)
        with self.assertRaises(ValueError):
            solve_case(ac(resistance=0, capacitance=1))

    def test_balanced_star_line_phase_and_total_power(self):
        results = solve_case(three_phase())["result"]
        expected = {"phase_voltage": 100, "phase_current": 20, "line_current": 20,
                    "active_power": 3600, "reactive_power": 4800, "apparent_power": 6000, "power_factor": 0.6}
        for key, value in expected.items():
            self.assertAlmostEqual(results[key]["value"], value, msg=key)

    def test_balanced_delta_capacitive_load(self):
        data = three_phase("Delta", -4)
        data["params"]["line_voltage"] = q(100, "V")
        results = solve_case(data)["result"]
        self.assertAlmostEqual(results["phase_voltage"]["value"], 100)
        self.assertAlmostEqual(results["phase_current"]["value"], 20)
        self.assertAlmostEqual(results["line_current"]["value"], 20 * math.sqrt(3))
        self.assertAlmostEqual(results["active_power"]["value"], 3600)
        self.assertAlmostEqual(results["reactive_power"]["value"], -4800)

    def test_coupled_inductors_aiding_and_opposing(self):
        for orientation, equivalent in (("aiding", 19), ("opposing", 7)):
            results = solve_case(coils(orientation))["result"]
            self.assertAlmostEqual(results["mutual_inductance"]["value"], 3)
            self.assertAlmostEqual(results["equivalent_inductance"]["value"], equivalent)
            self.assertAlmostEqual(results["induced_voltage_rms"]["value"], 600 * math.pi)

    def test_coupled_millihenry_and_full_cancellation(self):
        data = coils("opposing")
        data["params"].update(inductance_1=q(10, "mH"), inductance_2=q(40, "mH"), coupling=1,
                              frequency=q(1000 / (2 * math.pi), "Hz"), current_rms=q(1000, "mA"))
        results = solve_case(data)["result"]
        self.assertAlmostEqual(results["mutual_inductance"]["value"], 0.02)
        self.assertAlmostEqual(results["equivalent_inductance"]["value"], 0.01)
        self.assertAlmostEqual(results["induced_voltage_rms"]["value"], 20)
        data["params"]["inductance_2"] = q(10, "mH")
        self.assertEqual(solve_case(data)["result"]["equivalent_inductance"]["value"], 0)

    def test_new_topics_validate_boundaries_and_missing_fields(self):
        invalids = []
        for key, quantity in (("inductance", q(0, "H")), ("capacitance", q(-1, "F")),
                              ("time", q(-1, "s")), ("voltage", q(True, "V"))):
            data = rlc(2)
            data["params"][key] = quantity
            invalids.append(data)
        phase = case("phasor", voltage_peak=q(1, "V"), phase=q(1, "rad"), frequency=q(50, "Hz"))
        invalids.append(phase)
        invalids.append(case("phasor", voltage_peak=q(1, "V"), phase=q(0, "deg"), frequency=q(0, "Hz")))
        invalids.append(case("ac_rlc", voltage=q(100, "V")))
        three = three_phase()
        three["params"]["connection"] = "unknown"
        invalids.append(three)
        for coupling in (True, -0.1, 1.1, float("nan")):
            data = coils()
            data["params"]["coupling"] = coupling
            invalids.append(data)
        for data in invalids:
            with self.subTest(topic=data["topic"], params=data["params"]):
                with self.assertRaises(ValueError):
                    solve_case(data)

    def test_new_answer_units_and_generic_comparison(self):
        data = coils()
        data["student_answer"] = {"quantity": "mutual_inductance", "value": 3000, "unit": "mH", "reasoning": "M = k√(L1L2)。"}
        self.assertEqual(analyze_case(data)["verdict"], "數值符合")
        data = ac()
        data["student_answer"] = {"quantity": "phase_angle", "value": -0.9272952180016122, "unit": "rad", "reasoning": "θ = atan2(-4,3)。"}
        self.assertEqual(analyze_case(data)["verdict"], "數值符合")


if __name__ == "__main__":
    unittest.main(verbosity=2)
