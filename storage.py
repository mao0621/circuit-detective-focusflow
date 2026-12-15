"""Local study records, validated JSON import, and printable revision cards."""
from __future__ import annotations

import copy
import html
import json
import math
import os
import re
import tempfile
import threading
import unicodedata
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path


MAX_BYTES = 5 * 1024 * 1024
WRONG_STATUSES = {"待釐清", "練習中", "已掌握"}
REPORT_KINDS = {"圖片識別", "公式或計算", "文字解釋", "其他"}
REPORT_STATUSES = {"未處理", "已確認", "已修正", "無法重現"}
ATTEMPT_OUTCOMES = {"正確", "錯誤", "待確認"}
_LOCKS: dict[str, threading.RLock] = {}
_LOCKS_GUARD = threading.Lock()
_SECRET_KEYS = {"password", "passwd", "apikey", "geminiapikey", "googleapikey", "openaiapikey", "accesstoken", "refreshtoken", "authorization"}
_SECRET_VALUE = re.compile(r"AIza[0-9A-Za-z_-]{35}|\bsk-(?:proj-)?[A-Za-z0-9_-]{20,}")
_WRONG_FIELDS = {"id", "created_at", "status", "case", "analysis", "reflection", "category"}
_REPORT_FIELDS = {"id", "created_at", "status", "kind", "original", "correction", "reason", "case_id"}
_WRONG_OPTIONAL = {"attempts", "reviewed_at", "next_review_at"}
_REPORT_OPTIONAL = {"resolution", "updated_at"}


def _empty_state():
    return {"version": 1, "wrong_answers": [], "reports": []}


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _utc_date(value, label):
    if not isinstance(value, str):
        raise ValueError(f"{label} 必須為 UTC 時間文字。")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.utcoffset() is None or parsed.utcoffset().total_seconds() != 0:
            raise ValueError("時間必須包含 UTC 時區。")
    except (ValueError, OverflowError) as exc:
        raise ValueError(f"{label} 必須為有效的 UTC 時間。") from exc
    return parsed


def _check_json(value):
    """Reject non-JSON values and credential fields before any persistence."""
    if value is None or type(value) in (bool, int):
        return
    if isinstance(value, str):
        if _SECRET_VALUE.search(value):
            raise ValueError("資料含 API 金鑰，請移除後再儲存。")
        return
    if type(value) is float:
        if not math.isfinite(value):
            raise ValueError("JSON 數值必須為有限值。")
        return
    if isinstance(value, list):
        for item in value:
            _check_json(item)
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise ValueError("JSON 物件的欄位名稱必須是字串。")
            if re.sub(r"[^a-z0-9]", "", key.lower()) in _SECRET_KEYS:
                raise ValueError("資料含密碼或憑證欄位，請移除後再儲存。")
            _check_json(item)
        return
    raise ValueError("資料只能包含 JSON 支援的型別。")


def _encode(value):
    try:
        _check_json(value)
        text = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        size = len(text.encode("utf-8"))
    except (TypeError, RecursionError, UnicodeError) as exc:
        raise ValueError("資料無法轉成有效的 UTF-8 JSON。") from exc
    if size > MAX_BYTES:
        raise ValueError("資料超過 5 MB 上限。")
    return text


def _parse(text):
    if not isinstance(text, str):
        raise ValueError("匯入內容必須是 JSON 文字。")
    try:
        if len(text.encode("utf-8")) > MAX_BYTES:
            raise ValueError("資料超過 5 MB 上限。")
        return json.loads(text)
    except (json.JSONDecodeError, RecursionError, UnicodeError) as exc:
        raise ValueError("JSON 格式無法讀取。") from exc


def _validate_record(record, collection):
    fields = _WRONG_FIELDS if collection == "wrong_answers" else _REPORT_FIELDS
    optional = _WRONG_OPTIONAL if collection == "wrong_answers" else _REPORT_OPTIONAL
    if not isinstance(record, dict) or not fields <= set(record) <= fields | optional:
        raise ValueError(f"{collection} 紀錄欄位不完整或含不支援的欄位。")
    if not isinstance(record["id"], str) or not record["id"].strip():
        raise ValueError("紀錄 ID 必須為非空字串。")
    created = _utc_date(record["created_at"], "created_at")
    statuses = WRONG_STATUSES if collection == "wrong_answers" else REPORT_STATUSES
    if not isinstance(record["status"], str) or record["status"] not in statuses:
        raise ValueError("紀錄狀態不受支援。")
    if collection == "wrong_answers":
        if not isinstance(record["case"], dict) or not isinstance(record["analysis"], dict):
            raise ValueError("case 與 analysis 必須是 JSON 物件。")
        strings = ("reflection", "category")
        if "attempts" in record:
            if not isinstance(record["attempts"], list):
                raise ValueError("attempts 必須為陣列。")
            previous = created
            for attempt in record["attempts"]:
                if not isinstance(attempt, dict) or set(attempt) != {"created_at", "answer", "reasoning", "outcome"}:
                    raise ValueError("複習紀錄欄位不完整或不受支援。")
                if any(not isinstance(attempt[key], str) for key in ("answer", "reasoning", "outcome")):
                    raise ValueError("複習紀錄內容必須為字串。")
                if attempt["outcome"] not in ATTEMPT_OUTCOMES:
                    raise ValueError("複習結果須為正確、錯誤或待確認。")
                when = _utc_date(attempt["created_at"], "attempt.created_at")
                if when < previous:
                    raise ValueError("複習時間不可早於建立時間或上一筆複習。")
                previous = when
        for key in ("reviewed_at", "next_review_at"):
            if key in record and _utc_date(record[key], key) < created:
                raise ValueError(f"{key} 不可早於建立時間。")
        if "reviewed_at" in record and "next_review_at" in record:
            if _utc_date(record["next_review_at"], "next_review_at") < _utc_date(record["reviewed_at"], "reviewed_at"):
                raise ValueError("下次複習不可早於本次複習。")
        if record.get("attempts") and "reviewed_at" in record:
            if _utc_date(record["reviewed_at"], "reviewed_at") != _utc_date(record["attempts"][-1]["created_at"], "attempt.created_at"):
                raise ValueError("reviewed_at 必須對應最後一筆複習時間。")
    else:
        if not isinstance(record["kind"], str) or record["kind"] not in REPORT_KINDS:
            raise ValueError("回報種類不受支援。")
        strings = ("original", "correction", "reason", "case_id")
        if "resolution" in record and not isinstance(record["resolution"], str):
            raise ValueError("resolution 必須是字串。")
        if "updated_at" in record and _utc_date(record["updated_at"], "updated_at") < created:
            raise ValueError("updated_at 不可早於建立時間。")
    if any(not isinstance(record[key], str) for key in strings):
        raise ValueError("紀錄中的文字欄位必須是字串。")


def _validate_state(state, allow_duplicate_ids=False):
    if not isinstance(state, dict) or set(state) != {"version", "wrong_answers", "reports"}:
        raise ValueError("資料須包含 version、wrong_answers 與 reports。")
    if type(state["version"]) is not int or state["version"] != 1:
        raise ValueError("只支援 version 1。")
    identifiers = set()
    for collection in ("wrong_answers", "reports"):
        if not isinstance(state[collection], list):
            raise ValueError(f"{collection} 必須為陣列。")
        for record in state[collection]:
            _validate_record(record, collection)
            if record["id"] in identifiers and not allow_duplicate_ids:
                raise ValueError("儲存檔含重複 ID。")
            identifiers.add(record["id"])
    _encode(state)
    return state


class StudyStore:
    """A file-backed version-1 store; mutations reload while holding a path lock."""

    def __init__(self, path: Path):
        self.path = Path(path).resolve()
        with _LOCKS_GUARD:
            self._lock = _LOCKS.setdefault(str(self.path), threading.RLock())

    def _read(self):
        if not self.path.exists():
            return _empty_state()
        try:
            if self.path.stat().st_size > MAX_BYTES:
                raise ValueError("儲存檔超過 5 MB 上限。")
            state = _parse(self.path.read_text(encoding="utf-8"))
            return _validate_state(state)
        except (UnicodeError, OSError) as exc:
            raise ValueError("無法讀取儲存檔，原檔已保留。") from exc

    def _save(self, state):
        text = _encode(_validate_state(state))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, name = tempfile.mkstemp(prefix=f".{self.path.name}.", suffix=".tmp", dir=self.path.parent)
        temporary = Path(name)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(text)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, self.path)
        finally:
            if temporary.exists():
                temporary.unlink()

    def load(self):
        with self._lock:
            return copy.deepcopy(self._read())

    def add_wrong_answer(self, case: dict, analysis: dict, reflection: str, category: str):
        record = {
            "id": str(uuid.uuid4()), "created_at": _now(), "status": "待釐清",
            "case": copy.deepcopy(case), "analysis": copy.deepcopy(analysis),
            "reflection": reflection, "category": category,
        }
        with self._lock:
            state = self._read()
            state["wrong_answers"].append(record)
            self._save(state)
        return copy.deepcopy(record)

    def update_status(self, record_id, status):
        if not isinstance(status, str) or status not in WRONG_STATUSES:
            raise ValueError("錯題狀態須為待釐清、練習中或已掌握。")
        with self._lock:
            state = self._read()
            record = next((item for item in state["wrong_answers"] if item["id"] == record_id), None)
            if record is None:
                raise ValueError("找不到這筆錯題。")
            record["status"] = status
            self._save(state)
            return copy.deepcopy(record)

    def add_report(self, kind, original, correction, reason, case_id=""):
        record = {
            "id": str(uuid.uuid4()), "created_at": _now(), "status": "未處理",
            "kind": kind, "original": original, "correction": correction,
            "reason": reason, "case_id": case_id,
        }
        with self._lock:
            state = self._read()
            state["reports"].append(record)
            self._save(state)
        return copy.deepcopy(record)

    def update_report(self, report_id, status, resolution=""):
        if not isinstance(status, str) or status not in REPORT_STATUSES:
            raise ValueError("回報狀態須為未處理、已確認、已修正或無法重現。")
        if not isinstance(resolution, str):
            raise ValueError("處理說明必須是字串。")
        with self._lock:
            state = self._read()
            record = next((item for item in state["reports"] if item["id"] == report_id), None)
            if record is None:
                raise ValueError("找不到這筆回報。")
            record.update(status=status, resolution=resolution, updated_at=_now())
            self._save(state)
            return copy.deepcopy(record)

    def add_attempt(self, record_id, answer: str, reasoning: str, outcome: str):
        if not isinstance(answer, str) or not isinstance(reasoning, str):
            raise ValueError("複習答案與列式必須是字串。")
        if not isinstance(outcome, str) or outcome not in ATTEMPT_OUTCOMES:
            raise ValueError("請自行選擇正確、錯誤或待確認。")
        with self._lock:
            state = self._read()
            record = next((item for item in state["wrong_answers"] if item["id"] == record_id), None)
            if record is None:
                raise ValueError("找不到這筆錯題。")
            when = _now()
            attempts = record.setdefault("attempts", [])
            attempts.append({"created_at": when, "answer": answer, "reasoning": reasoning, "outcome": outcome})
            consecutive = 0
            for attempt in reversed(attempts):
                if attempt["outcome"] != "正確":
                    break
                consecutive += 1
            days = (1, 3, 7)[min(consecutive, 3) - 1] if consecutive else 1
            try:
                next_review = _utc_date(when, "reviewed_at") + timedelta(days=days)
            except OverflowError as exc:
                raise ValueError("複習日期超出可表示範圍。") from exc
            record["reviewed_at"] = when
            record["next_review_at"] = next_review.isoformat(timespec="seconds").replace("+00:00", "Z")
            self._save(state)
            return copy.deepcopy(record)

    def export_json(self):
        with self._lock:
            return _encode(self._read())

    def import_json(self, text, merge=True):
        if type(merge) is not bool:
            raise ValueError("merge 必須是布林值。")
        incoming = _validate_state(_parse(text), allow_duplicate_ids=True)
        with self._lock:
            existing = self._read()  # Corrupt existing data is never overwritten.
            state = existing if merge else _empty_state()
            known = {item["id"]: (collection, item) for collection in ("wrong_answers", "reports") for item in state[collection]}
            stats = {"added_wrong_answers": 0, "added_reports": 0, "duplicates": 0, "conflicts": 0}
            for collection in ("wrong_answers", "reports"):
                for record in incoming[collection]:
                    previous = known.get(record["id"])
                    if previous is not None:
                        key = "duplicates" if previous == (collection, record) else "conflicts"
                        stats[key] += 1
                        continue
                    new_record = copy.deepcopy(record)
                    state[collection].append(new_record)
                    known[record["id"]] = (collection, new_record)
                    stats[f"added_{collection}"] += 1
            self._save(state)
            stats["total_wrong_answers"] = len(state["wrong_answers"])
            stats["total_reports"] = len(state["reports"])
            return stats


def due_records(records, now=None):
    """Return independent due records, including legacy records without a schedule."""
    if now is None:
        current = datetime.now(timezone.utc)
    elif isinstance(now, str):
        current = _utc_date(now, "now")
    elif isinstance(now, datetime) and now.utcoffset() is not None:
        current = now.astimezone(timezone.utc)
    else:
        raise ValueError("now 必須是含時區的 datetime 或 UTC 時間文字。")
    result = []
    for record in records:
        _validate_record(record, "wrong_answers")
        scheduled = record.get("next_review_at")
        if scheduled is None or _utc_date(scheduled, "next_review_at") <= current:
            result.append(copy.deepcopy(record))
    return sorted(result, key=lambda item: _utc_date(item.get("next_review_at", item["created_at"]), "review time"))


def _display(value, limit=900):
    if not isinstance(value, str):
        value = json.dumps(value, ensure_ascii=False, default=str, allow_nan=False)
    value = "".join(char for char in value if char in "\n\t" or 0x20 <= ord(char) <= 0xD7FF or 0xE000 <= ord(char) <= 0xFFFD or 0x10000 <= ord(char) <= 0x10FFFF)
    return value if len(value) <= limit else value[:limit - 1] + "…"


def _wrap(text, width=48, max_lines=10):
    lines, current, used = [], "", 0
    for character in _display(text):
        amount = 2 if unicodedata.east_asian_width(character) in ("W", "F") else 1
        if character == "\n" or used + amount > width:
            lines.append(current)
            current, used = "", 0
            if character == "\n":
                continue
        current += " " if character == "\t" else character
        used += amount
    if current or not lines:
        lines.append(current)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1][:-1].rstrip() + "…"
    return lines


def _quantity_label(key):
    key = _display(key, 100)
    labels = {
        "current": "電流", "power": "功率", "unloaded_voltage": "空載電壓",
        "loaded_voltage": "帶載電壓", "tau": "時間常數", "capacitor_voltage": "電容電壓",
        "charge_fraction": "充電比例", "active_power": "有功功率", "reactive_power": "無功功率",
        "apparent_power": "視在功率", "power_factor": "功率因數", "capacitor": "補償電容量",
    }
    if key.startswith("voltage_"):
        return "節點 " + key[len("voltage_"):] + " 電壓"
    return labels.get(key, str(key))


def _readable_answer(value, depth=0):
    if depth > 3:
        return "詳細內容請回錯題本查看。"
    if type(value) in (int, float):
        return f"{value:.8g}"
    if isinstance(value, dict):
        if "value" in value and "unit" in value:
            return _readable_answer(value["value"], depth + 1) + " " + str(value["unit"])
        return "\n".join(_quantity_label(key) + " = " + _readable_answer(item, depth + 1) for key, item in value.items())
    if isinstance(value, list):
        return "\n".join(_readable_answer(item, depth + 1) for item in value)
    return _display(value)


def _question_and_work(record):
    case = record.get("case", {})
    question = _display(case.get("question") or "回想題目條件與所求的量。", 360)
    answer = case.get("student_answer", {})
    if not isinstance(answer, dict) or "value" not in answer:
        return question, "尚未記錄原作答數值。", "尚未記錄原列式。"
    quantity = _quantity_label(answer.get("quantity", "答案"))
    original = quantity + " = " + _readable_answer(answer["value"]) + " " + str(answer.get("unit", ""))
    reasoning = answer.get("reasoning") or "尚未記錄原列式。"
    return question, _display(original, 180), _display(reasoning, 300)


def _first_evidence(record):
    findings = record.get("analysis", {}).get("findings", [])
    if isinstance(findings, list) and findings and isinstance(findings[0], dict):
        return _display(findings[0].get("evidence") or "請對照原列式補上可核對的證據。", 450)
    return "尚無可核對的錯因證據，請補上原列式與中間步驟。"


def _review_line(record):
    attempts = record.get("attempts", [])
    count = len(attempts) if isinstance(attempts, list) else 0
    scheduled = record.get("next_review_at")
    next_text = str(scheduled).replace("T", " ").replace("Z", " UTC") if scheduled else "尚未排程"
    return f"複習 {count} 次 · 下次 {next_text}"


def _card_parts(record):
    case, analysis = record.get("case", {}), record.get("analysis", {})
    topic_names = {"nodal": "節點電壓與 KCL", "ohm": "歐姆定律", "divider": "帶負載分壓器", "rc": "RC 充電", "power_factor": "並聯負載功率因數"}
    topic = case.get("title") or topic_names.get(_display(case.get("topic"))) or case.get("circuit_type") or case.get("type") or "電路練習"
    answer = next((analysis[key] for key in ("reference_answer", "correct_answer", "reference_result", "reference", "result") if key in analysis), analysis)
    hint = analysis.get("review_hint") or "再次作答時，先寫單位與適用條件，再逐步核對公式和中間值。"
    return _display(topic), _display(record.get("category") or "待分類"), _display(record.get("reflection") or "請補上自己的反思。"), _display(_readable_answer(answer)), _display(hint)


def flashcard_svg(record):
    """Return one original vector card with front and back, with escaped text."""
    topic, category, reflection, answer, hint = _card_parts(record)
    question, original, reasoning = _question_and_work(record)
    evidence = _first_evidence(record)

    def text_lines(value, x, y, max_lines=10, size=17):
        return "".join(f'<text x="{x}" y="{y + index * 25}" font-size="{size}">{html.escape(line, quote=True)}</text>' for index, line in enumerate(_wrap(value, width=int(48 * 17 / size), max_lines=max_lines)))

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 800" role="img" aria-label="電路錯題複習卡，包含題目、原作答、反思、答案與預防建議">
<title>{html.escape(topic, quote=True)} 複習卡</title>
<rect width="960" height="800" rx="20" fill="#f7f6f0"/>
<g fill="#173d35" font-family="system-ui, sans-serif">
<rect x="20" y="20" width="445" height="760" rx="14" fill="white" stroke="#d7ddd4"/>
<rect x="485" y="20" width="455" height="760" rx="14" fill="white" stroke="#d7ddd4"/>
<text x="42" y="55" font-size="15">正面 · 回想解題過程</text>
<text x="507" y="55" font-size="15">背面 · 核對與預防</text>
<path d="M45 93h80m0-13v26m8-20v14m0-7h30l8-9 12 18 12-18 12 18 12-18 8 9h75" fill="none" stroke="#173d35" stroke-width="3"/>
{text_lines(topic, 42, 130, 2, 20)}
<text x="42" y="190" font-size="15" fill="#66736c">題目線索</text>
{text_lines(question, 42, 217, 4)}
<text x="42" y="335" font-size="15" fill="#66736c">原作答與列式</text>
{text_lines(original, 42, 362, 2)}
{text_lines(reasoning, 42, 416, 3)}
<text x="42" y="518" font-size="15" fill="#66736c">錯因分類</text>
{text_lines(category, 42, 545, 1)}
<text x="42" y="590" font-size="15" fill="#66736c">我的反思</text>
{text_lines(reflection, 42, 618, 5)}
<text x="507" y="100" font-size="15" fill="#66736c">答案與驗算</text>
{text_lines(answer, 507, 132, 9)}
<path d="M507 370h410" stroke="#dedfd5"/>
<text x="507" y="400" font-size="15" fill="#66736c">第一項證據摘要</text>
{text_lines(evidence, 507, 428, 5)}
<text x="507" y="590" font-size="15" fill="#66736c">下次的預防步驟</text>
{text_lines(hint, 507, 618, 5)}
<text x="42" y="758" font-size="12" fill="#66736c">長內容以 … 表示摘要，完整紀錄見錯題本。</text>
{text_lines(_review_line(record), 507, 758, 1, 12)}
</g></svg>'''


def export_flashcards_html(records):
    """Return a script-free printable page; each answer opens with details."""
    cards = []
    for record in records:
        topic, category, reflection, _, _ = _card_parts(record)
        question, original, _ = _question_and_work(record)
        svg = flashcard_svg(record)
        cards.append(f'''<article><details><summary><strong>{html.escape(topic)}</strong><span>{html.escape(category)}</span><p>{html.escape(question)}</p><p>原作答：{html.escape(original)}</p><p>我的反思：{html.escape(reflection)}</p><p>{html.escape(_review_line(record))}</p><small>展開答案與預防步驟</small></summary>{svg}</details><div class="print-card">{svg}</div></article>''')
    return f'''<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>考前錯題複習圖卡</title><style>
body{{margin:0;background:#f7f6f0;color:#173d35;font:16px/1.6 system-ui,sans-serif}}main{{max-width:1050px;margin:30px auto;padding:0 18px}}article{{margin:22px 0;background:white;border:1px solid #d7ddd4;border-radius:12px;overflow:hidden}}summary{{padding:20px;cursor:pointer;overflow-wrap:anywhere}}summary strong{{display:inline-block;margin-right:20px}}summary span,small{{color:#66736c}}summary p{{white-space:pre-wrap;overflow-wrap:anywhere}}svg{{display:block;width:100%;height:auto}}.print-card{{display:none}}@media print{{body{{background:white}}main{{margin:0;padding:0}}header,details{{display:none}}article{{break-inside:avoid;border:0;margin:0 0 12px}}.print-card{{display:block}}}}
</style></head><body><main><header><h1>考前錯題複習圖卡</h1><p>共 {len(cards)} 張。先回想自己的解法，再展開答案核對。</p></header>{''.join(cards)}</main></body></html>'''
