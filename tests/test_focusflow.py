"""Behavioral regressions for context plans, elapsed time and private records."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from focusflow import (SessionStore, check_time, create_session, make_plan,
                       new_timer, plan_markdown, session_rows, session_summary,
                       timer_action, timer_snapshot)


class FocusFlowTests(unittest.TestCase):
    def plan(self, **kwargs):
        values = dict(chapter=9, goal="區分峰值與 RMS", energy="普通", environment="宿舍", minutes=25)
        values.update(kwargs)
        return make_plan(**values)

    def record(self, plan=None, seconds=300):
        plan = plan or self.plan()
        timer = timer_action(new_timer(plan, now=0), "start", now=0)
        timer = timer_action(timer, "finish", now=seconds)
        return create_session(plan, timer, "V_rms=V_peak/√2，先統一餘弦參考。",
                              "12 V peak 換成約 8.49 V rms。", "先標明振幅定義，避免套錯倍率。",
                              "正確", now="2026-12-11T00:00:00Z")

    def test_all_context_budgets_and_chapters_have_exact_time(self):
        for chapter in (1, 8, 9, 10, 11, 12, 13):
            for minutes in (5, 15, 25, 45, 180):
                for energy in ("好", "普通", "累"):
                    with self.subTest(chapter=chapter, minutes=minutes, energy=energy):
                        p = self.plan(chapter=chapter, minutes=minutes, energy=energy)
                        checked = check_time(p["revised_plan"], minutes)
                        self.assertTrue(checked["exact_budget"])
                        self.assertEqual(checked["focus_minutes"] + checked["break_minutes"], minutes)
                        self.assertTrue(all(type(s["minutes"]) is int and s["minutes"] > 0 for s in p["revised_plan"]))
                        self.assertTrue({"recall", "practice", "check", "reflect"}.issubset(s["kind"] for s in p["revised_plan"]))
                        if energy == "累":
                            self.assertTrue(all(s["minutes"] <= 8 for s in p["revised_plan"] if s["kind"] == "practice"))

    def test_context_review_changes_actual_revised_instructions(self):
        commute = self.plan(environment="通勤")
        self.assertEqual(commute["initial_plan"][1]["label"], "紙筆練習")
        self.assertEqual(commute["revised_plan"][1]["label"], "心中演練")
        self.assertIn("不操作題圖", commute["revised_plan"][1]["instruction"])
        self.assertIn("抵達後", commute["revised_plan"][-1]["instruction"])
        quiet = self.plan(environment="圖書館")
        self.assertIn("默想", quiet["retrieval_prompt"])
        self.assertIn("不要求出聲", "".join(quiet["review_issues"]))
        self.assertIn("一個關鍵步驟", self.plan(minutes=5)["practice_hint"])

    def test_matching_due_review_is_preferred_and_mastered_is_skipped(self):
        records = [{"id": "wrong-other", "status": "待釐清", "case": {"topic": "ac_rlc", "title": "交流題"}},
                   {"id": "mastered", "status": "已掌握", "case": {"topic": "phasor", "title": "舊題"}},
                   {"id": "due-phasor", "status": "練習中", "case": {"topic": "phasor", "title": "峰值錯題"}}]
        p = self.plan(due_records=records)
        self.assertEqual(p["selected_review_id"], "due-phasor")
        self.assertIn("峰值錯題", p["practice_hint"])
        self.assertEqual(self.plan(chapter=11, due_records=records)["selected_review_id"], "")

    def test_input_validation_and_safe_markdown(self):
        for changes in ({"minutes": True}, {"minutes": 4}, {"minutes": 181}, {"minutes": float("nan")},
                        {"chapter": True}, {"chapter": 14}, {"energy": "亢奮"},
                        {"environment": "浴室"}, {"goal": " "}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.plan(**changes)
        rendered = plan_markdown(self.plan(goal="<script>alert(1)</script>|RMS"))
        self.assertNotIn("<script>", rendered)
        self.assertIn("&lt;script&gt;", rendered)
        self.assertIn("未呼叫模型", self.plan()["provenance"])

    def test_timer_pause_resume_is_pure_and_excludes_paused_time(self):
        plan = self.plan()
        ready = new_timer(plan, now=100)
        running = timer_action(ready, "start", now=110)
        paused = timer_action(running, "pause", now=170)
        self.assertEqual(ready["status"], "ready")
        self.assertEqual(running["elapsed_seconds"], 0)
        self.assertEqual(paused["elapsed_seconds"], 60)
        later = timer_snapshot(paused, now=1000)
        self.assertEqual(later["elapsed_seconds"], 60)
        resumed = timer_action(later, "resume", now=1200)
        updated = timer_snapshot(resumed, now=1230.2)
        self.assertAlmostEqual(updated["elapsed_seconds"], 90.2)
        self.assertEqual(updated["remaining_seconds"], 1410)
        self.assertEqual(updated["status"], "running")

    def test_timer_completion_caps_duration_and_deducts_planned_breaks(self):
        plan = self.plan()
        timer = timer_action(new_timer(plan, now=0), "start", now=0)
        finished = timer_snapshot(timer, now=99999)
        self.assertEqual(finished["status"], "finished")
        self.assertEqual(finished["elapsed_seconds"], 1500)
        self.assertEqual(finished["remaining_seconds"], 0)
        self.assertEqual(finished["active_seconds"], plan["time_check"]["focus_minutes"]*60)
        self.assertIsNone(finished["current_segment"])

    def test_timer_break_phase_and_early_finish(self):
        plan = self.plan()
        first_rest = next(i for i, s in enumerate(plan["revised_plan"]) if s["kind"] == "break")
        before = sum(s["minutes"] for s in plan["revised_plan"][:first_rest])*60
        timer = timer_action(new_timer(plan, now=0), "start", now=0)
        rest = timer_snapshot(timer, now=before+30)
        self.assertEqual(rest["current_segment"]["kind"], "break")
        self.assertEqual(rest["active_seconds"], before)
        ended = timer_action(rest, "finish", now=before+60)
        record = create_session(plan, ended, "回想", "列式", "卡點", "待確認")
        self.assertEqual(record["status"], "提前結束")
        self.assertEqual(record["active_seconds"], before)

    def test_timer_invalid_transitions_and_stamps(self):
        ready = new_timer(self.plan(), now=10)
        for action in ("pause", "resume", "finish", "oops", None, []):
            with self.subTest(action=action), self.assertRaises(ValueError):
                timer_action(ready, action, now=10)
        for stamp in (float("nan"), float("inf"), -1, True, 9):
            with self.subTest(stamp=stamp), self.assertRaises(ValueError):
                timer_snapshot(ready, now=stamp)
        with self.assertRaises(ValueError):
            timer_action(timer_action(ready, "start", now=10), "start", now=11)

    def test_record_requires_attempt_reflection_and_matching_finished_plan(self):
        plan = self.plan()
        timer = new_timer(plan, now=0)
        with self.assertRaises(ValueError):
            create_session(plan, timer, "回想", "作答", "反思", "正確")
        timer = timer_action(timer_action(timer, "start", now=0), "finish", now=10)
        for fields in (("", "作答", "反思", "正確"), ("回想", "", "反思", "正確"),
                       ("回想", "作答", " ", "正確"), ("回想", "作答", "反思", "模型判定正確")):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                create_session(plan, timer, *fields)
        with self.assertRaises(ValueError):
            create_session(self.plan(), timer, "回想", "作答", "反思", "正確")

    def test_record_store_roundtrip_and_duplicate_conflict_merge(self):
        with tempfile.TemporaryDirectory() as root:
            store = SessionStore(Path(root)/"focus.json")
            record = self.record()
            self.assertEqual(store.load(), {"version": 1, "sessions": []})
            store.add(record)
            other = SessionStore(Path(root)/"other.json")
            self.assertEqual(other.import_json(store.export_json())["added_sessions"], 1)
            self.assertEqual(other.load(), store.load())
            conflict = copy.deepcopy(record)
            conflict["reflection"] = "保留原來的反思"
            payload = {"version": 1, "sessions": [record, conflict]}
            stats = other.import_json(json.dumps(payload, ensure_ascii=False))
            self.assertEqual(stats["duplicates"], 1)
            self.assertEqual(stats["conflicts"], 1)
            self.assertEqual(other.load()["sessions"][0]["reflection"], record["reflection"])
            with self.assertRaises(ValueError):
                store.add(record)
            record["reflection"] = "外部更動"
            self.assertNotEqual(store.load()["sessions"][0]["reflection"], record["reflection"])

    def test_invalid_imports_do_not_damage_existing_records(self):
        with tempfile.TemporaryDirectory() as root:
            store = SessionStore(Path(root)/"focus.json")
            store.add(self.record())
            before = store.path.read_bytes()
            base = store.load()
            payloads = []
            for change in ({"active_seconds": float("nan")}, {"active_seconds": 0},
                           {"outcome": "AI確認"}, {"status": "完成時段"},
                           {"created_at": "2026-12-11"}, {"api_key": "secret"}):
                damaged = copy.deepcopy(base)
                damaged["sessions"][0].update(change)
                payloads.append(json.dumps(damaged))
            damaged = copy.deepcopy(base)
            damaged["sessions"][0]["plan"]["context"]["minutes"] = 180
            payloads += [json.dumps(damaged), "{", json.dumps({"version": True, "sessions": []})]
            for text in payloads:
                with self.subTest(text=text[:100]), self.assertRaises(ValueError):
                    store.import_json(text)
                self.assertEqual(store.path.read_bytes(), before)
            store.path.write_text("{broken", encoding="utf-8")
            with self.assertRaises(ValueError):
                store.add(self.record())
            self.assertEqual(store.path.read_text(encoding="utf-8"), "{broken")

    def test_session_summary_counts_records_without_claiming_mastery(self):
        records = [self.record(seconds=1500), self.record(seconds=60)]
        summary = session_summary(records)
        self.assertEqual(summary["sessions"], 2)
        self.assertEqual(summary["completed_sessions"], 1)
        self.assertEqual(summary["self_reported_correct"], 2)
        self.assertLess(summary["active_minutes"], summary["elapsed_minutes"])
        self.assertEqual(len(session_rows(records)[0]), 7)
        self.assertEqual(session_rows(records)[0][-1], records[-1]["reflection"])

    def test_concurrent_adds_are_preserved(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/"focus.json"
            records = [self.record(seconds=i+1) for i in range(6)]
            with ThreadPoolExecutor(max_workers=3) as pool:
                list(pool.map(lambda r: SessionStore(path).add(r), records))
            self.assertEqual(len(SessionStore(path).load()["sessions"]), 6)

    def test_same_plan_cannot_be_saved_twice_even_with_distinct_record_ids(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/"focus.json"
            plan = self.plan()
            records = [self.record(plan=plan, seconds=60), self.record(plan=plan, seconds=90)]
            self.assertNotEqual(records[0]["id"], records[1]["id"])
            def save(record):
                try:
                    SessionStore(path).add(record)
                    return "saved"
                except ValueError as exc:
                    return str(exc)
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(save, records))
            self.assertEqual(results.count("saved"), 1)
            self.assertTrue(any("這輪計畫已保存" in result for result in results))
            self.assertEqual(len(SessionStore(path).load()["sessions"]), 1)


if __name__ == "__main__":
    unittest.main()
