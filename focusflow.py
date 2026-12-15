"""Context-aware circuit practice plans and private FocusFlow session records.

The original HW8 Writer -> time check -> Reviewer -> revision idea is adapted
here as explicit, deterministic rules. No model is called by this module.
The timer measures running wall-clock duration, not attention or mastery.
"""
from __future__ import annotations

import copy
from datetime import datetime, timezone
import html
import json
import math
import os
from pathlib import Path
import re
import threading
import time
import uuid

from curriculum import get_chapter

MAX_BYTES = 5_000_000
ENERGIES = ("好", "普通", "累")
ENVIRONMENTS = ("圖書館", "宿舍", "通勤")
OUTCOMES = ("正確", "錯誤", "待確認")
KINDS = ("recall", "practice", "check", "reflect", "break")
_LOCKS: dict[str, threading.RLock] = {}
_LOCKS_GUARD = threading.Lock()
_TOPIC_CHAPTER = {"second_order_rlc": 8, "phasor": 9, "ac_rlc": 10,
                  "power_factor": 11, "balanced_three_phase": 12,
                  "coupled_inductors": 13, "ohm": 2, "divider": 2,
                  "nodal": 3, "rc": 7}


def _number(value, label, low=0, high=10**15):
    if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f"{label} 必須是範圍內的有限數值。")
    return value


def _text(value, label, *, empty=False, limit=10000):
    if not isinstance(value, str) or len(value) > limit or (not empty and not value.strip()):
        raise ValueError(f"{label} 需為{'可留空的' if empty else '非空白'}文字，最多 {limit} 字。")
    if re.search(r"\b(?:gsk_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9_-]{20,})\b", value):
        raise ValueError("學習紀錄不能包含 API 金鑰。")
    return value


def _timestamp(now=None):
    return float(_number(time.monotonic() if now is None else now, "計時時間"))


def _utc(now=None):
    if now is None:
        value = datetime.now(timezone.utc)
    elif isinstance(now, datetime) and now.utcoffset() is not None:
        value = now.astimezone(timezone.utc)
    elif isinstance(now, str):
        try:
            value = datetime.fromisoformat(now.replace("Z", "+00:00"))
        except ValueError:
            raise ValueError("紀錄時間必須包含時區。") from None
        if value.utcoffset() is None:
            raise ValueError("紀錄時間必須包含時區。")
        value = value.astimezone(timezone.utc)
    else:
        raise ValueError("紀錄時間必須是含時區的 datetime 或時間文字。")
    return value.isoformat(timespec="seconds").replace("+00:00", "Z")


def _segment(kind, minutes, label, instruction):
    return {"kind": kind, "minutes": minutes, "label": label, "instruction": instruction}


def _check_segments(segments):
    if not isinstance(segments, list) or not 4 <= len(segments) <= 100:
        raise ValueError("學習計畫需要 4～100 個區段。")
    for s in segments:
        if not isinstance(s, dict) or set(s) != {"kind", "minutes", "label", "instruction"}:
            raise ValueError("學習區段欄位不完整。")
        if s["kind"] not in KINDS or type(s["minutes"]) is not int or not 1 <= s["minutes"] <= 180:
            raise ValueError("區段種類或分鐘數無效。")
        _text(s["label"], "區段名稱", limit=200)
        _text(s["instruction"], "區段說明", limit=2000)
    if not {"recall", "practice", "check", "reflect"}.issubset(s["kind"] for s in segments):
        raise ValueError("計畫須包含回想、練習、核對與反思。")
    return sum(s["minutes"] for s in segments)


def check_time(segments, budget_minutes):
    total = _check_segments(segments)
    if type(budget_minutes) is not int or not 5 <= budget_minutes <= 180:
        raise ValueError("可用時間須為 5～180 的整數分鐘。")
    rests = sum(s["minutes"] for s in segments if s["kind"] == "break")
    return {"budget_minutes": budget_minutes, "focus_minutes": total - rests,
            "break_minutes": rests, "total_minutes": total,
            "within_budget": total <= budget_minutes, "exact_budget": total == budget_minutes}


def _select_review(records, chapter):
    if records is None:
        return None
    if not isinstance(records, list):
        raise ValueError("到期錯題需為清單。")
    for record in records:
        if not isinstance(record, dict) or not isinstance(record.get("case"), dict):
            continue
        case = record["case"]
        if record.get("status") == "已掌握":
            continue
        if case.get("chapter", _TOPIC_CHAPTER.get(case.get("topic"))) == chapter:
            rid = record.get("id")
            if isinstance(rid, str) and rid.strip():
                return {"id": rid, "title": str(case.get("title", "到期錯題"))[:200]}
    return None


def make_plan(chapter: int, goal: str, energy: str, environment: str, minutes: int,
              due_records: list | None = None):
    """Build a rule-based draft, review it, and return an exact-budget revision."""
    if type(chapter) is not int:
        raise ValueError("章節須為 1～13 的整數。")
    c = get_chapter(chapter)
    goal = _text(goal, "本次目標", limit=1000).strip()
    if energy not in ENERGIES or environment not in ENVIRONMENTS:
        raise ValueError("請選擇有效的精神狀態與環境。")
    if type(minutes) is not int or not 5 <= minutes <= 180:
        raise ValueError("可用時間須為 5～180 的整數分鐘。")
    review = _select_review(due_records, chapter)
    recall = f"先不看答案，說明「{c['concepts'][0]}」的意義、適用條件與單位；再說一個容易弄錯的地方。"
    practice = f"圍繞「{goal}」挑一題，先列已知條件、所求量和第一條方程，再保留自己的計算過程。"
    if review:
        practice = f"先重做同章到期錯題「{review['title']}」，遮住舊解，留下本次列式；再對照本次目標。"
    check = "作答後到「看圖練習／工具驗算」核對假設、單位和中間值；有差異時先找證據，再記下待釐清處。"
    reflect = "寫下原先的想法、卡點與下次預防步驟；錯題保存後，以本次重做結果安排 1／3／7 天複習。"
    rest = "暫停看題，放鬆眼睛與肩頸；休息結束只回到本次的一個目標。"

    # The visible draft is intentionally context-neutral; review rules explain
    # why its methods or block lengths need adjustment.
    initial_break = min(5, minutes // 6) if minutes >= 15 else 0
    initial_focus = minutes - initial_break
    a = max(1, min(5, initial_focus // 8))
    b = max(1, min(8, initial_focus // 5))
    d = max(1, min(5, initial_focus // 8))
    initial = [_segment("recall", a, "閉卷回想", recall),
               _segment("practice", initial_focus-a-b-d, "紙筆練習", practice)]
    if initial_break:
        initial.append(_segment("break", initial_break, "休息", rest))
    initial += [_segment("check", b, "核對與訂正", check), _segment("reflect", d, "反思與下次複習", reflect)]
    issues = []
    if environment == "通勤":
        issues.append("通勤時不安排紙筆計算、上傳圖片或操作複雜電路圖；改為口頭／心中回想與解題順序，完整驗算留待可坐定時。")
        recall = f"不看解答，在心中回想「{c['concepts'][0]}」的定義、條件與單位。"
        practice = f"在心中演練「{goal}」的解題順序，逐項說出已知、未知及要用的定律；此時不操作題圖、不做完整數值計算。"
        check = f"對照心中流程，檢查是否忽略「{c['misconceptions'][0]}」；不確定處先記住，抵達後再用工具驗算。"
        reflect = "在心中整理一個卡點與一個待驗證的問題，抵達後再填寫本次紀錄與錯題訂正。"
    if environment == "圖書館":
        issues.append("圖書館採默想與紙筆練習，不要求出聲講解或播放聲音。")
        recall = recall.replace("說明", "默想並簡記").replace("再說一個", "再簡記一個")
    if energy == "累":
        issues.append("精神較累時將連續練習拆成最多 8 分鐘的小段，增加短休息；本次只處理一個目標。")
    if minutes <= 10:
        issues.append("短時段只完成一個觀念／一個關鍵步驟，不承諾做完一整題。")
        practice += " 本次只完成一個關鍵步驟即可。"
    if initial[1]["minutes"] > 20:
        issues.append("初稿練習連續時間過長，修訂版切成小段並分散休息。")
    if review:
        issues.append("已有同章到期錯題，優先重做該題；顯示排程與自評，不能據此宣稱已掌握。")
    if not issues:
        issues.append("初稿時間加總符合需求；仍保留先回想、自己作答、核對及反思的次序。")

    break_budget = (minutes // 5 if energy == "累" else minutes // 6) if minutes >= 15 else 0
    focus = minutes - break_budget
    a = max(1, min(5, focus // 8))
    b = max(1, min(8, focus // 5))
    d = max(1, min(5, focus // 8))
    practice_minutes = focus-a-b-d
    block_limit = 8 if energy == "累" else 20
    count = max(1, math.ceil(practice_minutes / block_limit))
    blocks = [practice_minutes // count + (i < practice_minutes % count) for i in range(count)]
    # One rest slot follows each practice block; allocation remains exact even
    # when the available rest budget is smaller than the number of blocks.
    breaks = [break_budget // count + (i < break_budget % count) for i in range(count)]
    revised = [_segment("recall", a, "閉卷回想", recall)]
    for i, (amount, pause) in enumerate(zip(blocks, breaks), 1):
        label = "心中演練" if environment == "通勤" else "自己動手練習"
        revised.append(_segment("practice", amount, label + (f" {i}" if count > 1 else ""), practice))
        if pause:
            revised.append(_segment("break", pause, "短休息", rest))
    revised += [_segment("check", b, "檢查與釐清", check), _segment("reflect", d, "反思與複習安排", reflect)]
    result = {"version": 1, "id": uuid.uuid4().hex, "chapter": chapter,
              "chapter_title": c["title"], "goal": goal,
              "context": {"energy": energy, "environment": environment, "minutes": minutes},
              "provenance": "離線規則式 Writer→Python 時間核對→Reviewer→修訂，未呼叫模型",
              "initial_plan": initial, "review_issues": issues, "revised_plan": revised,
              "time_check": check_time(revised, minutes), "retrieval_prompt": recall,
              "practice_hint": practice, "selected_review_id": review["id"] if review else ""}
    _validate_plan(result)
    return result


def _validate_plan(plan):
    keys = {"version", "id", "chapter", "chapter_title", "goal", "context", "provenance",
            "initial_plan", "review_issues", "revised_plan", "time_check", "retrieval_prompt",
            "practice_hint", "selected_review_id"}
    if not isinstance(plan, dict) or set(plan) != keys or type(plan["version"]) is not int or plan["version"] != 1:
        raise ValueError("FocusFlow 計畫格式或版本不正確。")
    if not isinstance(plan["id"], str) or not re.fullmatch(r"[0-9a-f]{32}", plan["id"]):
        raise ValueError("計畫識別碼不正確。")
    if type(plan["chapter"]) is not int:
        raise ValueError("章節須為整數。")
    c = get_chapter(plan["chapter"])
    if plan["chapter_title"] != c["title"]:
        raise ValueError("章節標題不符。")
    context = plan["context"]
    if not isinstance(context, dict) or set(context) != {"energy", "environment", "minutes"}:
        raise ValueError("計畫情境欄位不正確。")
    if context["energy"] not in ENERGIES or context["environment"] not in ENVIRONMENTS:
        raise ValueError("計畫情境不正確。")
    expected = check_time(plan["revised_plan"], context["minutes"])
    if not expected["exact_budget"] or plan["time_check"] != expected:
        raise ValueError("計畫時間加總與核對結果不一致。")
    if check_time(plan["initial_plan"], context["minutes"])["total_minutes"] != context["minutes"]:
        raise ValueError("初稿時間不符合預算。")
    for name in ("goal", "provenance", "retrieval_prompt", "practice_hint"):
        _text(plan[name], name, limit=2000)
    _text(plan["selected_review_id"], "錯題識別碼", empty=True, limit=100)
    if not isinstance(plan["review_issues"], list) or not 1 <= len(plan["review_issues"]) <= 20:
        raise ValueError("Reviewer 意見需為清單。")
    for issue in plan["review_issues"]:
        _text(issue, "Reviewer 意見", limit=2000)
    return copy.deepcopy(plan)


def plan_markdown(plan):
    plan = _validate_plan(plan)
    esc = lambda s: html.escape(str(s), quote=True).replace("|", "&#124;")
    def table(segments):
        lines = ["| 區段 | 分鐘 | 現在做什麼 |", "|---|---:|---|"]
        lines += [f"| {esc(s['label'])} | {s['minutes']} | {esc(s['instruction'])} |" for s in segments]
        return "\n".join(lines)
    c = plan["context"]
    t = plan["time_check"]
    return (f"### FocusFlow × 電路學｜第 {plan['chapter']} 章 {esc(plan['chapter_title'])}\n\n"
            f"**本次目標：** {esc(plan['goal'])}\n\n"
            f"精神：{c['energy']}／環境：{c['environment']}／可用 {c['minutes']} 分鐘\n\n"
            "#### Writer 初稿（離線規則式）\n\n" + table(plan["initial_plan"]) +
            "\n\n#### Reviewer 檢查\n\n" + "\n".join("- " + esc(x) for x in plan["review_issues"]) +
            "\n\n#### 修訂後的學習安排\n\n" + table(plan["revised_plan"]) +
            f"\n\n**Python 核對：** 專注活動 {t['focus_minutes']} + 休息 {t['break_minutes']}"
            f" = {t['total_minutes']}／{t['budget_minutes']} 分鐘。\n\n"
            "計時包含排定休息，暫停不計入；時間紀錄無法證明實際專心或已學會。"
            "這是本次新增的離線規則流程，沒有進行 FocusFlow 模型呼叫。")


def new_timer(plan, now=None):
    plan = _validate_plan(plan)
    return {"plan_id": plan["id"], "status": "ready", "elapsed_seconds": 0.0,
            "started_at": None, "last_timestamp": _timestamp(now),
            "total_seconds": plan["context"]["minutes"] * 60,
            "segments": copy.deepcopy(plan["revised_plan"]), "remaining_seconds": plan["context"]["minutes"] * 60,
            "active_seconds": 0.0, "current_segment": copy.deepcopy(plan["revised_plan"][0])}


def _validate_timer(state):
    expected = {"plan_id", "status", "elapsed_seconds", "started_at", "last_timestamp",
                "total_seconds", "segments", "remaining_seconds", "active_seconds", "current_segment"}
    if not isinstance(state, dict) or set(state) != expected:
        raise ValueError("計時狀態不完整。")
    if not isinstance(state["plan_id"], str) or not re.fullmatch(r"[0-9a-f]{32}", state["plan_id"]):
        raise ValueError("計時器缺少計畫識別碼。")
    total = _check_segments(state["segments"]) * 60
    if type(state["total_seconds"]) is not int or state["total_seconds"] != total or not 300 <= total <= 10800:
        raise ValueError("計時總長不正確。")
    if state["status"] not in ("ready", "running", "paused", "finished"):
        raise ValueError("計時狀態不正確。")
    _number(state["elapsed_seconds"], "經過秒數", high=total)
    _number(state["active_seconds"], "學習活動秒數", high=state["elapsed_seconds"])
    _number(state["last_timestamp"], "最後計時時間")
    if state["status"] == "running":
        _number(state["started_at"], "開始時間", high=state["last_timestamp"])
    elif state["started_at"] is not None:
        raise ValueError("未運行的計時器不能保留開始時間。")
    if state["status"] == "ready" and state["elapsed_seconds"] != 0:
        raise ValueError("未開始的計時器不能有累積時間。")
    if type(state["remaining_seconds"]) is not int or state["remaining_seconds"] != math.ceil(total-state["elapsed_seconds"]):
        raise ValueError("剩餘時間與累積時間不符。")
    return copy.deepcopy(state)


def timer_snapshot(state, now=None):
    """Return a new snapshot; callers keep it as their next state each tick."""
    state = _validate_timer(state)
    stamp = _timestamp(now)
    if stamp < state["last_timestamp"]:
        raise ValueError("計時時間不能倒退。")
    if state["status"] == "running":
        state["elapsed_seconds"] = min(state["total_seconds"], state["elapsed_seconds"] + stamp-state["started_at"])
        if state["elapsed_seconds"] >= state["total_seconds"]:
            state["status"] = "finished"
            state["started_at"] = None
        else:
            state["started_at"] = stamp
    state["last_timestamp"] = stamp
    state["remaining_seconds"] = math.ceil(state["total_seconds"]-state["elapsed_seconds"])
    active, cursor, current = 0.0, 0, None
    for segment in state["segments"]:
        length = segment["minutes"] * 60
        overlap = max(0.0, min(length, state["elapsed_seconds"]-cursor))
        if segment["kind"] != "break":
            active += overlap
        if current is None and state["elapsed_seconds"] < cursor+length:
            current = copy.deepcopy(segment)
        cursor += length
    state["active_seconds"] = active
    state["current_segment"] = current
    return state


def timer_action(state, action, now=None):
    state = timer_snapshot(state, now)
    allowed = {"start": ("ready",), "pause": ("running",),
               "resume": ("paused",), "finish": ("running", "paused", "finished")}
    if not isinstance(action, str) or action not in allowed or state["status"] not in allowed[action]:
        raise ValueError("目前狀態不能執行這個計時操作。")
    if action in ("start", "resume"):
        state["status"] = "running"
        state["started_at"] = state["last_timestamp"]
    else:
        state["status"] = "paused" if action == "pause" else "finished"
        state["started_at"] = None
    return state


def create_session(plan, timer, recall, attempt, reflection, outcome, linked_wrong_id="", now=None):
    plan = _validate_plan(plan)
    timer = _validate_timer(timer)
    if timer["plan_id"] != plan["id"] or timer["segments"] != plan["revised_plan"]:
        raise ValueError("計時器與本次計畫不一致。")
    if timer["status"] != "finished":
        raise ValueError("請先結束本次專注時段，再記錄反思。")
    record = {"id": str(uuid.uuid4()), "created_at": _utc(now), "chapter": plan["chapter"],
              "goal": plan["goal"], "context": copy.deepcopy(plan["context"]), "plan": plan,
              "elapsed_seconds": timer["elapsed_seconds"], "active_seconds": timer["active_seconds"],
              "status": "完成時段" if timer["remaining_seconds"] == 0 else "提前結束",
              "recall": _text(recall, "閉卷回想").strip(), "attempt": _text(attempt, "本次作答").strip(),
              "reflection": _text(reflection, "本次反思").strip(), "outcome": outcome,
              "linked_wrong_id": linked_wrong_id}
    return _validate_session(record)


def _validate_session(record):
    expected = {"id", "created_at", "chapter", "goal", "context", "plan", "elapsed_seconds",
                "active_seconds", "status", "recall", "attempt", "reflection", "outcome", "linked_wrong_id"}
    if not isinstance(record, dict) or set(record) != expected:
        raise ValueError("專注紀錄欄位不正確。")
    try:
        if str(uuid.UUID(record["id"])) != record["id"]:
            raise ValueError()
    except (ValueError, TypeError, AttributeError):
        raise ValueError("專注紀錄識別碼不正確。") from None
    if _utc(record["created_at"]) != record["created_at"]:
        raise ValueError("紀錄時間需為標準 UTC 格式。")
    plan = _validate_plan(record["plan"])
    if type(record["chapter"]) is not int or record["chapter"] != plan["chapter"] or record["goal"] != plan["goal"] or record["context"] != plan["context"]:
        raise ValueError("專注紀錄與計畫內容不一致。")
    total = plan["context"]["minutes"] * 60
    elapsed = _number(record["elapsed_seconds"], "累積秒數", high=total)
    _number(record["active_seconds"], "學習活動秒數", high=elapsed)
    expected_active, cursor = 0.0, 0
    for s in plan["revised_plan"]:
        length = s["minutes"] * 60
        if s["kind"] != "break":
            expected_active += max(0.0, min(length, elapsed-cursor))
        cursor += length
    if not math.isclose(record["active_seconds"], expected_active, rel_tol=0, abs_tol=1e-6):
        raise ValueError("學習活動秒數未扣除排定休息。")
    if record["status"] != ("完成時段" if elapsed == total else "提前結束"):
        raise ValueError("時段完成狀態與時間不符。")
    for name in ("recall", "attempt", "reflection"):
        _text(record[name], name)
    if record["outcome"] not in OUTCOMES:
        raise ValueError("結果須自行選擇正確、錯誤或待確認。")
    _text(record["linked_wrong_id"], "連結錯題識別碼", empty=True, limit=100)
    return copy.deepcopy(record)


def _encode(data):
    try:
        text = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)
    except (ValueError, TypeError):
        raise ValueError("專注紀錄必須是有限值 JSON。") from None
    if len(text.encode("utf-8")) > MAX_BYTES:
        raise ValueError("專注紀錄備份需小於 5 MB。")
    return text


def _validate_state(state, allow_duplicates=False):
    if not isinstance(state, dict) or set(state) != {"version", "sessions"} or type(state["version"]) is not int or state["version"] != 1:
        raise ValueError("FocusFlow 備份格式或版本不正確。")
    if not isinstance(state["sessions"], list) or len(state["sessions"]) > 10000:
        raise ValueError("專注紀錄需為清單且不可超過 10000 筆。")
    ids = set()
    for r in state["sessions"]:
        _validate_session(r)
        if r["id"] in ids and not allow_duplicates:
            raise ValueError("專注紀錄識別碼重複。")
        ids.add(r["id"])
    _encode(state)
    return copy.deepcopy(state)


class SessionStore:
    """Atomic private storage independent from the legacy StudyStore v1 format."""
    def __init__(self, path):
        self.path = Path(path)
        key = str(self.path.resolve()).casefold()
        with _LOCKS_GUARD:
            self._lock = _LOCKS.setdefault(key, threading.RLock())

    def _read(self):
        if not self.path.exists():
            return {"version": 1, "sessions": []}
        if self.path.stat().st_size > MAX_BYTES:
            raise ValueError("專注紀錄需小於 5 MB。")
        try:
            return _validate_state(json.loads(self.path.read_text(encoding="utf-8")))
        except (ValueError, UnicodeError) as exc:
            raise ValueError(f"專注紀錄損毀，未覆寫：{exc}") from None

    def _save(self, state):
        text = _encode(_validate_state(state))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_name(self.path.name + "." + uuid.uuid4().hex + ".tmp")
        try:
            temporary.write_text(text, encoding="utf-8")
            os.replace(temporary, self.path)
        finally:
            if temporary.exists():
                temporary.unlink()

    def load(self):
        with self._lock:
            return self._read()

    def add(self, record):
        record = _validate_session(record)
        with self._lock:
            state = self._read()
            if any(r["id"] == record["id"] for r in state["sessions"]):
                raise ValueError("此時段已經保存，請勿重複記錄。")
            if any(r["plan"]["id"] == record["plan"]["id"] for r in state["sessions"]):
                raise ValueError("這輪計畫已保存，請產生下一輪計畫後再記錄。")
            state["sessions"].append(record)
            self._save(state)
        return copy.deepcopy(record)

    def export_json(self):
        with self._lock:
            return _encode(self._read())

    def import_json(self, text, merge=True):
        if type(merge) is not bool or not isinstance(text, str) or len(text.encode("utf-8")) > MAX_BYTES:
            raise ValueError("匯入需為小於 5 MB 的 JSON 文字，merge 為布林值。")
        try:
            incoming = _validate_state(json.loads(text), allow_duplicates=True)
        except (ValueError, TypeError) as exc:
            raise ValueError(f"未匯入 FocusFlow：{exc}") from None
        with self._lock:
            existing = self._read()  # Corrupted existing files are never replaced.
            state = existing if merge else {"version": 1, "sessions": []}
            known = {r["id"]: r for r in state["sessions"]}
            stats = {"added_sessions": 0, "duplicates": 0, "conflicts": 0}
            for record in incoming["sessions"]:
                if record["id"] in known:
                    stats["duplicates" if known[record["id"]] == record else "conflicts"] += 1
                    continue
                state["sessions"].append(copy.deepcopy(record))
                known[record["id"]] = record
                stats["added_sessions"] += 1
            self._save(state)
            stats["total_sessions"] = len(state["sessions"])
            return stats


def session_summary(records):
    if not isinstance(records, list):
        raise ValueError("專注紀錄需為清單。")
    valid = [_validate_session(r) for r in records]
    return {"sessions": len(valid), "completed_sessions": sum(r["status"] == "完成時段" for r in valid),
            "elapsed_minutes": round(sum(r["elapsed_seconds"] for r in valid)/60, 1),
            "active_minutes": round(sum(r["active_seconds"] for r in valid)/60, 1),
            "self_reported_correct": sum(r["outcome"] == "正確" for r in valid),
            "pending_or_wrong": sum(r["outcome"] != "正確" for r in valid)}


def session_rows(records):
    session_summary(records)
    return [[r["created_at"], f"第 {r['chapter']} 章", r["goal"],
             round(r["active_seconds"]/60, 1), r["status"], r["outcome"], r["reflection"]]
            for r in reversed(records)]
