"""Meaningful persistence, import, and injection regression tests."""
import copy
import json
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from storage import MAX_BYTES, StudyStore, due_records, export_flashcards_html, flashcard_svg


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="study-store-", dir=Path(__file__).resolve().parents[1])
        self.root = Path(self.temporary.name).resolve()
        assert self.root.is_relative_to(Path(__file__).resolve().parents[1])
        self.path = self.root / "study.json"
        self.store = StudyStore(self.path)

    def tearDown(self):
        self.temporary.cleanup()

    def add(self, store=None):
        return (store or self.store).add_wrong_answer({"topic": "歐姆定律", "V": 5, "R": 1000}, {"reference_answer": "5 mA", "review_hint": "先換成 Ω。"}, "我漏了單位倍率。", "單位")

    def test_persistence_and_defensive_copies(self):
        self.assertEqual(self.store.load(), {"version": 1, "wrong_answers": [], "reports": []})
        case, analysis = {"topic": "RC", "values": [1, 2]}, {"result": {"voltage": 3.16}}
        record = self.store.add_wrong_answer(case, analysis, "先看初值", "初始條件")
        case["values"].append(3)
        analysis["result"]["voltage"] = 99
        record["case"]["values"].append(4)
        saved = StudyStore(self.path).load()["wrong_answers"][0]
        self.assertEqual(saved["case"]["values"], [1, 2])
        self.assertEqual(saved["analysis"]["result"]["voltage"], 3.16)
        self.assertTrue(saved["created_at"].endswith("Z"))
        self.assertEqual(self.store.update_status(saved["id"], "練習中")["status"], "練習中")
        self.assertEqual(self.store.update_status(saved["id"], "已掌握")["status"], "已掌握")

    def test_invalid_status_and_unknown_id_preserve_file(self):
        record = self.add()
        before = self.path.read_bytes()
        for record_id, status in ((record["id"], "已刪除"), ("missing", "練習中")):
            with self.assertRaises(ValueError):
                self.store.update_status(record_id, status)
            self.assertEqual(self.path.read_bytes(), before)

    def test_reports_and_json_round_trip(self):
        self.add()
        report = self.store.add_report("圖片識別", "R = 1 Ω", "R = 1 kΩ", "圖片的 k 字被漏讀", "case-01")
        self.assertEqual(report["status"], "未處理")
        other = StudyStore(self.root / "second.json")
        stats = other.import_json(self.store.export_json())
        self.assertEqual(stats["added_wrong_answers"], 1)
        self.assertEqual(stats["added_reports"], 1)
        self.assertEqual(other.load(), self.store.load())

    def test_merge_deduplicates_and_keeps_existing_on_conflict(self):
        record = self.add()
        payload = self.store.load()
        conflict = copy.deepcopy(record)
        conflict["reflection"] = "不應覆寫原紀錄"
        payload["wrong_answers"] += [copy.deepcopy(record), conflict]
        stats = self.store.import_json(json.dumps(payload, ensure_ascii=False))
        self.assertEqual(stats["duplicates"], 2)
        self.assertEqual(stats["conflicts"], 1)
        self.assertEqual(stats["total_wrong_answers"], 1)
        self.assertEqual(self.store.load()["wrong_answers"][0], record)

    def test_invalid_imports_preserve_previous_data(self):
        self.add()
        original = self.path.read_bytes()
        samples = ["{bad", "[]", "x" * (MAX_BYTES + 1)]
        for mutation in (lambda d: d.update(version=2), lambda d: d["wrong_answers"][0].update(status="陌生狀態"), lambda d: d["wrong_answers"][0].update(created_at="yesterday"), lambda d: d.update(path="../../other.json"), lambda d: d["wrong_answers"][0]["case"].update(api_key="example-key")):
            data = self.store.load()
            mutation(data)
            samples.append(json.dumps(data, ensure_ascii=False))
        for text in samples:
            with self.subTest(text=text[:65]):
                with self.assertRaises(ValueError):
                    self.store.import_json(text)
                self.assertEqual(self.path.read_bytes(), original)

    def test_corrupt_existing_file_is_not_overwritten(self):
        self.path.write_text("{damaged", encoding="utf-8")
        original = self.path.read_bytes()
        valid = json.dumps({"version": 1, "wrong_answers": [], "reports": []})
        for action in (self.store.load, lambda: self.add(), lambda: self.store.import_json(valid, merge=False)):
            with self.assertRaises(ValueError):
                action()
            self.assertEqual(self.path.read_bytes(), original)

    def test_atomic_replace_failure_keeps_previous_data(self):
        self.add()
        original = self.path.read_bytes()
        with mock.patch("storage.os.replace", side_effect=OSError("simulated replace failure")):
            with self.assertRaises(OSError):
                self.add()
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(list(self.root.glob("*.tmp")), [])

    def test_credential_and_nonfinite_values_are_rejected(self):
        self.add()
        before = self.path.read_bytes()
        for case in ({"password": "example"}, {"V": float("nan")}, {"V": float("inf")}):
            with self.assertRaises(ValueError):
                self.store.add_wrong_answer(case, {}, "", "")
            self.assertEqual(self.path.read_bytes(), before)

    def test_parallel_instances_do_not_lose_records(self):
        def add_one(_):
            self.add(StudyStore(self.path))
        with ThreadPoolExecutor(max_workers=4) as executor:
            list(executor.map(add_one, range(12)))
        self.assertEqual(len(self.store.load()["wrong_answers"]), 12)

    def test_svg_and_html_escape_injection(self):
        attack = '<script>alert("x")</script><img src=x onerror=alert(1)>'
        record = self.store.add_wrong_answer({"topic": "nodal", "title": attack, "question": attack, "student_answer": {"quantity": attack, "value": 6, "unit": attack, "reasoning": attack}}, {"reference_answer": attack, "review_hint": attack, "findings": [{"evidence": attack}]}, attack, attack)
        svg = flashcard_svg(record)
        ET.fromstring(svg)
        page = export_flashcards_html([record])
        self.assertNotIn("<script", page)
        self.assertNotIn("<img", page)
        self.assertIn("&lt;script&gt;", page)
        self.assertIn("<details>", page)
        self.assertIn('class="print-card"', page)
        self.assertIn("@media print", page)
        self.assertIn("答案與驗算", svg)
        self.assertIn("我的反思", svg)

    def test_flashcard_contains_question_original_work_and_readable_result(self):
        record = self.store.add_wrong_answer(
            {"topic": "nodal", "title": "漏掉接地支路", "question": "12 V 經三個電阻接至節點 A，求 VA。",
             "student_answer": {"quantity": "voltage_A", "value": 6, "unit": "V", "reasoning": "我只列了兩條支路。"}},
            {"result": {"voltage_A": {"value": 4, "unit": "V"}},
             "findings": [{"evidence": "代回原電路的 KCL 殘差為 0.003 A。"}], "review_hint": "逐一勾選所有支路。"},
            "下次先標節點。", "漏掉支路")
        svg = flashcard_svg(record)
        ET.fromstring(svg)
        self.assertIn("漏掉接地支路", svg)
        self.assertIn("12 V 經三個電阻", svg)
        self.assertIn("節點 A 電壓 = 6 V", svg)
        self.assertIn("我只列了兩條支路。", svg)
        self.assertIn("節點 A 電壓 = 4 V", svg)
        self.assertNotIn('&quot;value&quot;', svg)
        self.assertIn("0.003 A", svg)
        self.assertIn('viewBox="0 0 960 800"', svg)
        page = export_flashcards_html([record])
        summary = page.split("</summary>", 1)[0]
        self.assertIn("12 V 經三個電阻", summary)
        self.assertNotIn("節點 A 電壓 = 4 V", summary)

    def test_legacy_version_one_import_needs_no_new_fields(self):
        with mock.patch("storage._now", return_value="2026-12-01T00:00:00Z"):
            record = self.add()
            report = self.store.add_report("文字解釋", "原文", "修正", "依據")
        data = self.store.export_json()
        other = StudyStore(self.root / "legacy.json")
        other.import_json(data)
        self.assertEqual(other.load()["wrong_answers"], [record])
        self.assertEqual(other.load()["reports"], [report])
        self.assertNotIn("attempts", other.load()["wrong_answers"][0])
        self.assertNotIn("resolution", other.load()["reports"][0])

    def test_report_status_resolution_and_persistence(self):
        with mock.patch("storage._now", return_value="2026-12-01T00:00:00Z"):
            report = self.store.add_report("圖片識別", "1 Ω", "1 kΩ", "圖中有 k")
        for status in ("已確認", "已修正", "無法重現", "未處理"):
            with mock.patch("storage._now", return_value="2026-12-02T03:00:00Z"):
                updated = self.store.update_report(report["id"], status, "人工核對紀錄")
            self.assertEqual(updated["status"], status)
            self.assertEqual(updated["resolution"], "人工核對紀錄")
            self.assertEqual(updated["original"], "1 Ω")
            self.assertEqual(StudyStore(self.path).load()["reports"][0], updated)
        before = self.path.read_bytes()
        for identifier, status, resolution in ((report["id"], "不存在", ""), ("missing", "已確認", ""), (report["id"], "已確認", 2)):
            with self.assertRaises(ValueError):
                self.store.update_report(identifier, status, resolution)
            self.assertEqual(self.path.read_bytes(), before)

    def test_attempt_schedule_uses_user_outcomes_and_resets_streak(self):
        with mock.patch("storage._now", return_value="2026-12-01T00:00:00Z"):
            record = self.add()
        self.store.update_status(record["id"], "練習中")
        stages = [
            ("2026-12-01T01:00:00Z", "正確", "2026-12-02T01:00:00Z"),
            ("2026-12-02T01:00:00Z", "正確", "2026-12-05T01:00:00Z"),
            ("2026-12-05T01:00:00Z", "正確", "2026-12-12T01:00:00Z"),
            ("2026-12-12T01:00:00Z", "錯誤", "2026-12-13T01:00:00Z"),
            ("2026-12-13T01:00:00Z", "正確", "2026-12-14T01:00:00Z"),
            ("2026-12-14T01:00:00Z", "待確認", "2026-12-15T01:00:00Z"),
        ]
        for index, (when, outcome, next_time) in enumerate(stages, 1):
            with mock.patch("storage._now", return_value=when):
                reviewed = self.store.add_attempt(record["id"], "我自己的答案", "本次列式", outcome)
            self.assertEqual(len(reviewed["attempts"]), index)
            self.assertEqual(reviewed["attempts"][-1]["outcome"], outcome)
            self.assertEqual(reviewed["reviewed_at"], when)
            self.assertEqual(reviewed["next_review_at"], next_time)
            self.assertEqual(reviewed["status"], "練習中")
        self.assertEqual(StudyStore(self.path).load()["wrong_answers"][0], reviewed)
        self.assertIn("複習 6 次", flashcard_svg(reviewed))
        self.assertIn("2026-12-15", flashcard_svg(reviewed))

    def test_due_records_handles_legacy_boundary_and_copies(self):
        with mock.patch("storage._now", return_value="2026-12-01T00:00:00Z"):
            legacy = self.add()
            scheduled = self.add()
            self.store.add_attempt(scheduled["id"], "5 mA", "先換算", "正確")
        records = self.store.load()["wrong_answers"]
        before = due_records(records, "2026-12-01T12:00:00Z")
        self.assertEqual([item["id"] for item in before], [legacy["id"]])
        at_due = due_records(records, datetime(2026, 12, 2, tzinfo=timezone.utc))
        self.assertEqual(len(at_due), 2)
        at_due[0]["reflection"] = "changed"
        self.assertNotEqual(records[0]["reflection"], "changed")
        with self.assertRaises(ValueError):
            due_records(records, datetime(2026, 12, 2))

    def test_optional_field_validation_preserves_import_target(self):
        with mock.patch("storage._now", return_value="2026-12-01T00:00:00Z"):
            record = self.add()
            self.store.add_report("其他", "原文", "修正", "依據")
        with mock.patch("storage._now", return_value="2026-12-02T00:00:00Z"):
            self.store.add_attempt(record["id"], "5 mA", "先換算", "正確")
        before = self.path.read_bytes()
        mutations = [
            lambda d: d["wrong_answers"][0].update(attempts={}),
            lambda d: d["wrong_answers"][0]["attempts"][0].update(outcome="自動掌握"),
            lambda d: d["wrong_answers"][0]["attempts"][0].update(answer=5),
            lambda d: d["wrong_answers"][0]["attempts"][0].update(created_at="2026-12-02"),
            lambda d: d["wrong_answers"][0].update(next_review_at="2026-11-30T00:00:00Z"),
            lambda d: d["wrong_answers"][0].update(reviewed_at="2026-12-02T01:00:00Z"),
            lambda d: d["reports"][0].update(resolution=1),
            lambda d: d["reports"][0].update(updated_at="not-a-date"),
            lambda d: d["reports"][0].update(updated_at="2026-12-02T00:00:00+08:00"),
        ]
        for mutation in mutations:
            data = self.store.load()
            mutation(data)
            with self.assertRaises(ValueError):
                self.store.import_json(json.dumps(data, ensure_ascii=False))
            self.assertEqual(self.path.read_bytes(), before)
        for answer, reasoning, outcome in ((3, "", "正確"), ("", "", "不支援")):
            with self.assertRaises(ValueError):
                self.store.add_attempt(record["id"], answer, reasoning, outcome)
            self.assertEqual(self.path.read_bytes(), before)

    def test_export_has_no_storage_side_effects(self):
        self.add()
        before = self.path.read_bytes()
        modified = self.path.stat().st_mtime_ns
        self.store.export_json()
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(self.path.stat().st_mtime_ns, modified)


if __name__ == "__main__":
    unittest.main(verbosity=2)
