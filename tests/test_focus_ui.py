"""Exercise registered FocusFlow callbacks and the shared backup entry points."""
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

os.environ.setdefault("GRADIO_ANALYTICS_ENABLED", "False")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import app


class FocusUIIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scratch = tempfile.TemporaryDirectory(prefix="focus-ui-check-", dir=ROOT.parent)
        cls.base = Path(cls.scratch.name)
        cls.private_backup = cls.base / "private" / "study-backup.json"
        cls.demo = app.build_app(cls.base, backup_path=cls.private_backup)
        cls.callbacks = {item.fn.__name__: item for item in cls.demo.fns.values()}
        cls.timer_callbacks = {}
        for item in cls.demo.fns.values():
            defaults = getattr(item.fn, "__defaults__", None)
            if item.fn.__name__ == "<lambda>" and defaults in [("start",), ("pause",), ("resume",), ("finish",)]:
                cls.timer_callbacks[defaults[0]] = item

    @classmethod
    def tearDownClass(cls):
        cls.demo.close()
        cls.scratch.cleanup()

    def call(self, name, *args):
        return self.callbacks[name].fn(*args)

    def clock_call(self, seconds, name, *args):
        with patch("focusflow.time.monotonic", return_value=float(seconds)):
            return self.call(name, *args)

    def timer_call(self, seconds, action, timer):
        with patch("focusflow.time.monotonic", return_value=float(seconds)):
            return self.timer_callbacks[action].fn(timer)

    def timer_view(self, seconds, timer):
        previous = copy.deepcopy(timer)
        output = self.clock_call(seconds, "focus_tick", timer)
        self.assertIsInstance(output, str)
        self.assertEqual(timer, previous, "A display tick must not overwrite a concurrent timer action")
        self.assertEqual(len(self.callbacks["focus_tick"].outputs), 1)
        return timer, output

    def plan(self, sid, *, review_id="", chapter=10):
        outputs = self.clock_call(100, "focus_plan", sid, chapter, "分清阻抗與相位，先自行列式。",
                                  "普通", "圖書館", 25, review_id, None)
        self.assertEqual(len(outputs), len(self.callbacks["focus_plan"].outputs))
        return outputs[0], outputs[1], outputs

    def finished_plan(self, sid, *, review_id=""):
        plan, timer, _ = self.plan(sid, review_id=review_id)
        timer, _ = self.timer_call(100, "start", timer)
        timer, _ = self.timer_call(160, "finish", timer)
        return plan, timer

    def save(self, sid, plan, timer, *, saved_id=None, outcome="正確"):
        return self.call("focus_save", sid, plan, timer,
                         "KCL 需要包括節點上的所有支路。", "(VA-12)/2000+VA/2000+VA/2000=0，VA=4V。",
                         "原式漏了 R3，重答時先逐條寫出電流。", outcome, saved_id)

    def backup(self, sid):
        path = Path(self.call("export_data", sid))
        return path, json.loads(path.read_text(encoding="utf-8"))

    def add_wrong(self, sid):
        index = next(i for i, case in enumerate(app.SAMPLES) if case["topic"] == "nodal")
        selected = self.call("choose", str(index))
        state, _, _, _ = self.call("analyze", selected[0], True, *selected[1:5])
        _, rows, _ = self.call("save_wrong", sid, state, selected[0], "漏掉支路", "下次先數節點的支路。")
        return rows[0][0]

    def test_real_callbacks_cover_plan_pause_resume_and_finish(self):
        sid = uuid.uuid4().hex
        plan, ready, outputs = self.plan(sid)
        self.assertEqual(ready["remaining_seconds"], 25 * 60)
        self.assertEqual(plan["time_check"]["total_minutes"], 25)
        self.assertIn("離線", outputs[2])
        running, rendered = self.timer_call(100, "start", ready)
        self.assertIn("進行中", rendered)
        self.assertEqual(ready["status"], "ready")
        running, rendered = self.timer_view(175, running)
        self.assertIn("23:45", rendered)
        paused, _ = self.timer_call(190, "pause", running)
        waiting, rendered = self.timer_view(490, paused)
        self.assertEqual(waiting["elapsed_seconds"], 90)
        self.assertIn("23:30", rendered)
        resumed, _ = self.timer_call(500, "resume", waiting)
        finished, rendered = self.timer_call(575, "finish", resumed)
        self.assertEqual(finished["elapsed_seconds"], 165)
        self.assertEqual(finished["remaining_seconds"], 1335)
        self.assertIn("已結束", rendered)
        with self.assertRaises(app.gr.Error):
            self.timer_call(576, "resume", finished)

    def test_active_plan_cannot_be_replaced_and_new_plan_clears_work(self):
        sid = uuid.uuid4().hex
        _, timer, _ = self.plan(sid)
        running, _ = self.timer_call(100, "start", timer)
        with self.assertRaisesRegex(app.gr.Error, "結束"):
            self.clock_call(110, "focus_plan", sid, 8, "新目標", "普通", "圖書館", 25, "", running)
        finished, _ = self.timer_call(160, "finish", running)
        outputs = self.clock_call(170, "focus_plan", sid, 8, "新目標", "普通", "圖書館", 25, "", finished)
        self.assertEqual(outputs[5:10], ("", "", "", None, ""))

    def test_finish_and_all_learning_fields_are_required_before_saving(self):
        sid = uuid.uuid4().hex
        plan, timer, _ = self.plan(sid)
        with self.assertRaisesRegex(app.gr.Error, "結束"):
            self.save(sid, plan, timer)
        timer, _ = self.timer_call(100, "start", timer)
        timer, _ = self.timer_call(160, "finish", timer)
        good = ["先回想 KCL。", "VA=4V。", "補上漏掉的支路。"]
        for missing in range(3):
            fields = good.copy()
            fields[missing] = "  "
            with self.subTest(missing=missing), self.assertRaises(app.gr.Error):
                self.call("focus_save", sid, plan, timer, *fields, "正確", None)
        self.assertEqual(self.call("focus_history", sid)[0], [])
        self.assertNotIn("focusflow", self.backup(sid)[1])

    def test_linked_wrong_answer_attempt_schedule_and_bundle_roundtrip(self):
        sid = uuid.uuid4().hex
        rid = self.add_wrong(sid)
        choices, note = self.call("focus_reviews", sid)
        self.assertIn(rid, [value for _, value in choices["choices"]])
        self.assertIn("1 題", note)
        plan, timer = self.finished_plan(sid, review_id=rid)
        self.assertEqual(plan["selected_review_id"], rid)
        self.assertEqual(plan["chapter"], 3)
        saved = self.save(sid, plan, timer)
        self.assertEqual(len(saved), len(self.callbacks["focus_save"].outputs))
        self.assertIn("同步錯題重做", saved[0])
        path, exported = self.backup(sid)
        self.assertEqual(set(exported), {"version", "wrong_answers", "reports", "focusflow"})
        record = exported["wrong_answers"][0]
        self.assertEqual(record["id"], rid)
        self.assertEqual(record["status"], "待釐清")
        self.assertEqual(record["attempts"][-1]["outcome"], "正確")
        self.assertIn("next_review_at", record)
        session = exported["focusflow"]["sessions"][0]
        self.assertEqual(session["linked_wrong_id"], rid)
        self.assertEqual(session["elapsed_seconds"], 60)
        new_sid = uuid.uuid4().hex
        self.call("import_data", new_sid, str(path))
        self.call("import_data", new_sid, str(path))
        restored = self.backup(new_sid)[1]
        self.assertEqual(restored, exported)
        self.assertEqual(self.call("focus_reviews", new_sid)[0]["choices"], [("本次練新題", "")])
        with self.assertRaisesRegex(app.gr.Error, "已保存"):
            self.save(sid, plan, timer, saved_id=saved[3])

    def test_same_plan_cannot_be_saved_twice_even_with_stale_browser_state(self):
        sid = uuid.uuid4().hex
        plan, timer = self.finished_plan(sid)
        self.save(sid, plan, timer)
        with self.assertRaises(app.gr.Error):
            self.save(sid, plan, timer, saved_id=None)
        self.assertEqual(len(self.backup(sid)[1]["focusflow"]["sessions"]), 1)

    def test_history_rows_match_the_registered_dataframe_columns(self):
        sid = uuid.uuid4().hex
        plan, timer = self.finished_plan(sid)
        self.save(sid, plan, timer)
        rows, _ = self.call("focus_history", sid)
        component = self.callbacks["focus_history"].outputs[0]
        self.assertEqual(len(rows[0]), len(component.headers))

    def test_linked_question_loads_into_tool_without_the_previous_answer(self):
        sid = uuid.uuid4().hex
        rid = self.add_wrong(sid)
        plan, _, outputs = self.plan(sid, review_id=rid, chapter=10)
        self.assertEqual(plan["chapter"], 3)
        self.assertIn("不看答案重做", plan["goal"])
        selected_case = outputs[10]
        self.assertEqual(selected_case["topic"], "nodal")
        self.assertNotIn("student_answer", selected_case)
        loaded = self.call("focus_load_case", selected_case)
        self.assertEqual(len(loaded), len(self.callbacks["focus_load_case"].outputs))
        self.assertEqual(json.loads(loaded[0]), selected_case)
        self.assertEqual(loaded[2], 0)
        self.assertEqual(loaded[4], "")
        self.assertFalse(loaded[5])
        self.assertIsNone(loaded[6])
        with self.assertRaises(app.gr.Error):
            self.call("focus_load_case", None)

    def test_partial_wrong_sync_failure_returns_saved_id_and_prevents_retry_duplicates(self):
        sid = uuid.uuid4().hex
        rid = self.add_wrong(sid)
        plan, timer = self.finished_plan(sid, review_id=rid)
        with patch("storage.StudyStore.add_attempt", side_effect=OSError("模擬錯題檔案無法寫入")):
            outputs = self.save(sid, plan, timer)
        self.assertIn("本輪已保存", outputs[0])
        self.assertIn("同步未完成", outputs[0])
        self.assertTrue(outputs[3])
        exported = self.backup(sid)[1]
        self.assertEqual(len(exported["focusflow"]["sessions"]), 1)
        self.assertEqual(exported["focusflow"]["sessions"][0]["id"], outputs[3])
        self.assertEqual(exported["wrong_answers"][0].get("attempts", []), [])
        for stale_saved_id in [outputs[3], None]:
            with self.subTest(saved_id=stale_saved_id), self.assertRaises(app.gr.Error):
                self.save(sid, plan, timer, saved_id=stale_saved_id)
        self.assertEqual(len(self.backup(sid)[1]["focusflow"]["sessions"]), 1)

    def test_private_backup_keeps_updated_wrong_state_and_focus_history(self):
        sid = uuid.uuid4().hex
        rid = self.add_wrong(sid)
        plan, timer = self.finished_plan(sid, review_id=rid)
        self.save(sid, plan, timer)
        self.call("private_save", sid)
        self.call("set_status", sid, rid, "練習中")
        self.call("private_save", sid)
        saved = json.loads(self.private_backup.read_text(encoding="utf-8"))
        self.assertEqual(next(r for r in saved["wrong_answers"] if r["id"] == rid)["status"], "練習中")
        self.assertTrue(any(s["linked_wrong_id"] == rid for s in saved["focusflow"]["sessions"]))
        restored_sid = uuid.uuid4().hex
        self.call("private_restore", restored_sid)
        restored = self.backup(restored_sid)[1]
        self.assertEqual(next(r for r in restored["wrong_answers"] if r["id"] == rid)["status"], "練習中")
        self.assertTrue(any(s["linked_wrong_id"] == rid for s in restored["focusflow"]["sessions"]))

    def test_legacy_v1_remains_three_keys_and_import_preserves_existing_focus(self):
        old_sid = uuid.uuid4().hex
        self.add_wrong(old_sid)
        path, old = self.backup(old_sid)
        self.assertEqual(set(old), {"version", "wrong_answers", "reports"})
        fresh_sid = uuid.uuid4().hex
        self.call("import_data", fresh_sid, str(path))
        self.assertEqual(self.backup(fresh_sid)[1], old)
        plan, timer = self.finished_plan(fresh_sid)
        self.save(fresh_sid, plan, timer)
        before = copy.deepcopy(self.backup(fresh_sid)[1]["focusflow"])
        self.call("import_data", fresh_sid, str(path))
        self.assertEqual(self.backup(fresh_sid)[1]["focusflow"], before)

    def test_malformed_focus_import_cannot_change_existing_wrong_answers(self):
        incoming_sid = uuid.uuid4().hex
        self.add_wrong(incoming_sid)
        _, incoming = self.backup(incoming_sid)
        for invalid in [{"version": 1, "sessions": [{"id": "incomplete"}]}, None, []]:
            with self.subTest(invalid=invalid):
                target_sid = uuid.uuid4().hex
                self.add_wrong(target_sid)
                original = copy.deepcopy(self.backup(target_sid)[1])
                malformed = dict(incoming, focusflow=invalid)
                path = self.base / f"bad-{uuid.uuid4().hex}.json"
                path.write_text(json.dumps(malformed, ensure_ascii=False), encoding="utf-8")
                with self.assertRaises(app.gr.Error):
                    self.call("import_data", target_sid, str(path))
                self.assertEqual(self.backup(target_sid)[1], original)


if __name__ == "__main__":
    unittest.main(verbosity=2)
