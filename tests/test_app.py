"""Gradio callback integration checks without live provider calls or HTTP launch."""
from __future__ import annotations

import copy
import json
import os
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree

os.environ.setdefault("GRADIO_ANALYTICS_ENABLED", "False")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import ai_client
import app
from core import solve_case
from forms import SPECS, DEFAULT_LOADS, DEFAULT_BRANCHES


class AppTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scratch = tempfile.TemporaryDirectory(prefix="circuit-app-check-", dir=ROOT.parent)
        cls.private_backup = Path(cls.scratch.name) / "private" / "backup.json"
        cls.demo = app.build_app(cls.scratch.name, backup_path=cls.private_backup)
        cls.callbacks = {item.fn.__name__: item for item in cls.demo.fns.values()}

    @classmethod
    def tearDownClass(cls):
        cls.demo.close()
        cls.scratch.cleanup()

    def invoke(self, name, *arguments):
        return self.callbacks[name].fn(*arguments)

    def analyzed_sample(self, index=None):
        if index is None:
            index = next(i for i, sample in enumerate(app.SAMPLES) if sample["topic"] == "nodal")
        selected = self.invoke("choose", str(index))
        analysis = self.invoke("analyze", selected[0], True, *selected[1:5])
        return selected, analysis

    def test_manual_five_topics_use_tool_results(self):
        expected = {
            "nodal": ("voltage_A", 4, "branch_omission_candidate"),
            "ohm": ("current", 0.0025, "unit_scale"),
            "divider": ("loaded_voltage", 4, "loaded_as_unloaded"),
            "rc": ("capacitor_voltage", 3.1606027941427883, "early_steady_state"),
            "power_factor": ("power_factor", 0.899167489733161, "pf_average"),
        }
        for index, source in enumerate(app.SAMPLES):
            with self.subTest(topic=source["topic"]):
                selected, outputs = self.analyzed_sample(index)
                self.assertEqual(len(selected), len(self.callbacks["choose"].outputs))
                self.assertEqual(len(outputs), len(self.callbacks["analyze"].outputs))
                state, hint, report, raw = outputs
                if source["topic"] not in expected:
                    # New-template mathematics has independent reference tests
                    # in test_core_semester. Here verify the UI routes unchanged
                    # case data into that solver and renders the returned values.
                    reference_result = solve_case(source)["result"]
                    self.assertEqual(state["analysis"]["result"], reference_result)
                    self.assertEqual(state["case"]["params"], source["params"])
                    self.assertEqual(json.loads(raw), state["analysis"])
                    continue
                key, reference, category = expected[source["topic"]]
                self.assertAlmostEqual(state["analysis"]["result"][key]["value"], reference)
                self.assertEqual(state["analysis"]["verdict"], "數值不符")
                self.assertIn(category, [f["category"] for f in state["analysis"]["findings"]])
                self.assertIn("待驗證", hint)
                self.assertEqual(json.loads(raw), state["analysis"])
                self.assertIn("參考數值", report)
                self.assertFalse(selected[5], "Selecting a sample must require confirmation again")
                self.assertIsNone(selected[8], "Selecting a sample must clear the previous state")

    def test_unconfirmed_case_is_rejected(self):
        selected = self.invoke("choose", "0")
        with self.assertRaisesRegex(app.gr.Error, "確認"):
            self.invoke("analyze", selected[0], False, *selected[1:5])

    def test_no_answer_produces_reference_without_error_claim(self):
        selected = self.invoke("choose", "0")
        state, _, _, _ = self.invoke("analyze", selected[0], True, "", 0, "V", "")
        self.assertEqual(state["analysis"]["verdict"], "待補解題過程")
        self.assertNotIn("student_answer", state["case"])

    def test_changed_json_cannot_save_previous_analysis(self):
        selected, outputs = self.analyzed_sample()
        sid = uuid.uuid4().hex
        with self.assertRaisesRegex(app.gr.Error, "重新驗算"):
            self.invoke("save_wrong", sid, outputs[0], selected[0] + "\n", "漏掉支路", "重新核對所有支路。")
        rows, _ = self.invoke("listing", sid)
        self.assertEqual(rows, [])

    def test_counterexample_requires_prediction_and_current_json(self):
        selected, outputs = self.analyzed_sample()
        state = outputs[0]
        with self.assertRaisesRegex(app.gr.Error, "預測"):
            self.invoke("counterexample", state, selected[0], "R3", 4, "kΩ", "")
        with self.assertRaisesRegex(app.gr.Error, "修改"):
            self.invoke("counterexample", state, selected[0] + "\n", "R3", 4, "kΩ", "我預測升高。")
        report = self.invoke("counterexample", state, selected[0], "R3", 4, "kΩ", "我預測升高，接地總電導降低。")
        self.assertIn("4.8", report)
        self.assertEqual(state["analysis"]["result"]["voltage_A"]["value"], 4)

    def test_save_status_export_import_cards_and_report(self):
        selected, outputs = self.analyzed_sample()
        state = outputs[0]
        sid = uuid.uuid4().hex
        message, rows, _ = self.invoke("save_wrong", sid, state, selected[0], "漏掉支路", "原式漏掉 R3，下次逐條列電流。")
        self.assertIn("已記錄", message)
        self.assertEqual(len(rows), 1)
        record_id = rows[0][0]
        _, updated_rows, _ = self.invoke("set_status", sid, record_id, "已掌握")
        self.assertEqual(updated_rows[0][3], "已掌握")
        report_message, reports_text = self.invoke("submit_report", sid, "公式或計算", "漏了 R3 的電流", "補上 VA/2000", "KCL 需包括三條支路。", state)
        self.assertIn("未處理", report_message)
        self.assertEqual(len(json.loads(reports_text)), 1)
        backup = self.invoke("export_data", sid)
        exported = json.loads(Path(backup).read_text(encoding="utf-8"))
        self.assertEqual(exported["wrong_answers"][0]["status"], "已掌握")
        self.assertEqual(len(exported["reports"]), 1)
        self.assertEqual(exported["wrong_answers"][0]["case"], state["case"])
        new_sid = uuid.uuid4().hex
        _, imported_rows, _ = self.invoke("import_data", new_sid, backup)
        self.assertEqual(len(imported_rows), 1)
        self.invoke("import_data", new_sid, backup)
        again = json.loads(Path(self.invoke("export_data", new_sid)).read_text(encoding="utf-8"))
        self.assertEqual(len(again["wrong_answers"]), 1, "Importing the same backup must not duplicate records")
        self.assertEqual(len(again["reports"]), 1)
        preview, html_file = self.invoke("cards", new_sid, "已掌握")
        self.assertIn('<iframe sandbox=""', preview)
        self.assertIn("<html", Path(html_file).read_text(encoding="utf-8"))
        svg_file = self.invoke("single_card", new_sid, record_id)
        self.assertTrue(ElementTree.fromstring(Path(svg_file).read_text(encoding="utf-8")).tag.endswith("svg"))

    def test_recognition_draft_clears_old_answer_and_confirmation(self):
        draft_case = copy.deepcopy(app.SAMPLES[0])
        draft_case.pop("student_answer")
        draft = {"case": draft_case, "notes": "待人工核對。", "uncertainties": ["確認 R3 的阻值。"]}
        with patch.object(app, "extract_case", return_value=draft):
            outputs = self.invoke("recognize", "sample.png", True, "test-key", "test-model")
        self.assertEqual(len(outputs), len(self.callbacks["recognize"].outputs))
        self.assertEqual(json.loads(outputs[0]), draft_case)
        self.assertEqual(outputs[1:5], ("", 0, "V", ""))
        self.assertFalse(outputs[5])
        self.assertIsNone(outputs[7])

    def test_missing_key_fails_gracefully_without_provider_request(self):
        _, outputs = self.analyzed_sample()
        with patch.dict(os.environ, {"GROQ_API_KEY": ""}), patch.object(ai_client, "_chat", side_effect=AssertionError("No provider request expected")) as request:
            with self.assertRaisesRegex(app.gr.Error, "金鑰"):
                self.invoke("recognize", "not-opened.png", True, "", "configured-model")
            with self.assertRaisesRegex(app.gr.Error, "金鑰"):
                self.invoke("ai_explanation", outputs[0], True, "", "configured-model")
            self.assertEqual(request.call_count, 0)

    def test_ai_requires_explicit_consent(self):
        _, outputs = self.analyzed_sample()
        with patch.object(ai_client, "_chat", side_effect=AssertionError("No provider request expected")) as request:
            with self.assertRaisesRegex(app.gr.Error, "確認"):
                self.invoke("recognize", "not-opened.png", False, "test-key", "test-model")
            with self.assertRaisesRegex(app.gr.Error, "確認"):
                self.invoke("ai_explanation", outputs[0], False, "test-key", "test-model")
            self.assertEqual(request.call_count, 0)

    def guided_callback(self, level):
        named = self.callbacks.get(f"guided_{level}")
        if named:
            return named.fn
        for callback in self.demo.fns.values():
            if getattr(callback.fn, "__kwdefaults__", None) == {"l": level}:
                return callback.fn
        self.fail(f"Guided hint level {level} is not registered")

    def test_offline_guided_levels_require_confirmation_and_attempt(self):
        first = self.guided_callback(1)
        self.assertIn("第 1 層", first(None, 8, "", False, False, False, "", ""))
        for level in (2, 3):
            callback = self.guided_callback(level)
            with self.assertRaisesRegex(app.gr.Error, "核對"):
                callback(None, 8, "已算出 α", False, False, False, "", "")
            with self.assertRaisesRegex(app.gr.Error, "作答|列式"):
                callback(None, 8, "", False, True, False, "", "")
            text = callback(None, 8, "先寫初始條件，再算 α 與 ω0。", False, True, False, "", "")
            self.assertIn(f"第 {level} 層", text)
            self.assertIn("離線", text)

    def test_all_form_callbacks_preserve_model_and_clear_analysis(self):
        for topic, specs in SPECS.items():
            with self.subTest(topic=topic):
                updates = self.invoke("form_change", topic)
                self.assertEqual(len(updates), 15)
                values = [s["default"] for s in specs] + [0] * (5 - len(specs))
                units = [s["units"][0] for s in specs] + ["1"] * (5 - len(specs))
                outputs = self.invoke("apply_form", topic, *values, *units, "Y", "aiding",
                                      copy.deepcopy(DEFAULT_LOADS), copy.deepcopy(DEFAULT_BRANCHES), "A", "依題意核對。")
                self.assertEqual(len(outputs), 8)
                converted = json.loads(outputs[0])
                self.assertEqual(converted["topic"], topic)
                self.assertIn(outputs[1], solve_case(converted)["result"])
                self.assertFalse(outputs[5])
                self.assertIsNone(outputs[6])

    def test_private_backup_overwrites_updated_status_and_restores(self):
        selected, outputs = self.analyzed_sample()
        sid = uuid.uuid4().hex
        _, rows, _ = self.invoke("save_wrong", sid, outputs[0], selected[0], "漏掉支路", "補上R3支路。")
        rid = rows[0][0]
        self.invoke("private_save", sid)
        self.invoke("set_status", sid, rid, "已掌握")
        self.invoke("private_save", sid)
        saved = json.loads(self.private_backup.read_text(encoding="utf-8"))
        record = next(r for r in saved["wrong_answers"] if r["id"] == rid)
        self.assertEqual(record["status"], "已掌握")
        new_sid = uuid.uuid4().hex
        _, restored, _ = self.invoke("private_restore", new_sid)
        restored_record = next(row for row in restored if row[0] == rid)
        self.assertEqual(restored_record[3], "已掌握")

    def test_report_resolution_attempt_and_due_flow(self):
        selected, outputs = self.analyzed_sample()
        sid = uuid.uuid4().hex
        _, rows, _ = self.invoke("save_wrong", sid, outputs[0], selected[0], "漏掉支路", "重新核對。")
        rid = rows[0][0]
        self.assertIn("1 題", self.invoke("due_cards", sid)[0])
        attempt = self.invoke("retry", sid, rid, "VA=4V", "三條支路皆納入KCL。", "正確")
        self.assertIn("下次複習", attempt)
        self.assertIn("0 題", self.invoke("due_cards", sid)[0])
        exported = json.loads(Path(self.invoke("export_data", sid)).read_text(encoding="utf-8"))
        self.assertEqual(exported["wrong_answers"][0]["attempts"][0]["outcome"], "正確")
        self.assertEqual(exported["wrong_answers"][0]["status"], "待釐清")
        self.invoke("submit_report", sid, "公式或計算", "漏支路", "補上R3", "回代KCL", outputs[0])
        reports, _ = self.invoke("report_list", sid)
        report_id = json.loads(reports)[0]["id"]
        with self.assertRaisesRegex(app.gr.Error, "依據"):
            self.invoke("resolve_report", sid, report_id, "已修正", "")
        resolved = json.loads(self.invoke("resolve_report", sid, report_id, "已修正", "重新驗算三支路，已確認。"))
        self.assertEqual(resolved[0]["status"], "已修正")
        self.assertIn("三支路", resolved[0]["resolution"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
