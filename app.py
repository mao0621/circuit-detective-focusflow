"""電路錯因鑑識所：本機 / Colab 共用介面。"""
from __future__ import annotations
import copy
import hashlib
import html
import json
import os
from pathlib import Path
import tempfile
import uuid
from focusflow import SessionStore
from focus_ui import build_focus_tab
from study_bundle import export_bundle, import_bundle, merge_snapshot

os.environ.setdefault("GRADIO_ANALYTICS_ENABLED", "False")
import gradio as gr
from core import solve_case, analyze_case, perturb_resistor
from storage import StudyStore, flashcard_svg, export_flashcards_html, due_records
from ai_client import extract_case, explain_with_ai, AIClientError, tutor_from_image
from curriculum import chapter_choices, get_chapter, offline_hint
from forms import SPECS, TOPICS, CHAPTERS, RESULT_LABELS, DEFAULT_LOADS, DEFAULT_BRANCHES, build_case
from learning import review_numeric_steps, review_nodal_branches

ROOT = Path(__file__).resolve().parent
SAMPLES = json.loads((ROOT / "samples.json").read_text(encoding="utf-8"))
CSS = """
.gradio-container {max-width:1180px!important; background:#f7f8f5;}
#hero {padding:24px;border-radius:20px;background:#143f3a;color:white;margin-bottom:16px;}
#hero h1,#hero p {color:white!important;} .muted {color:#536863;}
"""


def pretty(obj):
    return json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False)


def read_case(text):
    if not isinstance(text, str) or len(text.encode("utf-8")) > 100_000:
        raise ValueError("題目 JSON 需小於 100 KB。")
    case = json.loads(text)
    if not isinstance(case, dict):
        raise ValueError("題目需要是 JSON 物件。")
    return case


def report_markdown(analysis):
    lines = [f"### {analysis.get('title', '驗算結果')}",
             f"**判定：{analysis.get('verdict', '參考解')}**", "", "#### 參考數值"]
    for key, q in analysis.get("result", {}).items():
        lines.append(f"- `{key}`：{q['value']:.8g} {q['unit']}")
    lines += ["", "#### 驗算過程"]
    lines += [f"{i}. {s}" for i, s in enumerate(analysis.get("steps", []), 1)]
    lines += ["", "#### 錯因候選與依據"]
    findings = analysis.get("findings", [])
    if not findings:
        lines.append("目前沒有足夠證據指定錯因；可補上列式與中間步驟。")
    for f in findings:
        lines += [f"- **{f.get('category', '待釐清')}**：{f.get('evidence', '')}",
                  f"  建議：{f.get('suggestion', '')}"]
    if analysis.get("kcl_residuals"):
        lines += ["", "#### KCL 殘差", "電流正方向以流出節點為正。"]
        for n, q in analysis["kcl_residuals"].items():
            lines.append(f"- {n}：{q['value']:.8g} {q['unit']}")
    lines += ["", "#### 使用條件"] + [f"- {s}" for s in analysis.get("assumptions", [])]
    return "\n".join(lines)


def build_app(data_root=None, backup_path=None):
    base = Path(data_root or tempfile.mkdtemp(prefix="circuit-detective-"))
    base.mkdir(parents=True, exist_ok=True)
    private_backup = Path(backup_path) if backup_path else None

    def store(sid):
        # sid 由伺服器產生，不接受使用者的檔案路徑。
        if not isinstance(sid, str) or len(sid) != 32 or any(c not in "0123456789abcdef" for c in sid):
            raise ValueError("工作階段已失效，請重新整理。")
        return StudyStore(base / sid / "study.json")

    def downloads(sid):
        path = base / sid / "downloads"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def focus_store(sid):
        return SessionStore(store(sid).path.parent / 'focusflow.json')

    def choose(index):
        c = copy.deepcopy(SAMPLES[int(index)])
        a = c.pop("student_answer", {})
        diagram = ROOT / "assets" / {"power_factor": "power-factor.png", "nodal": "node-demo.png", "second_order_rlc":"second-order-demo.png"}.get(c["topic"], "no-diagram")
        return (pretty(c), a.get("quantity", ""), a.get("value", 0), a.get("unit", "V"),
                a.get("reasoning", ""), False, str(diagram) if diagram.exists() else None,
                "已載入範例。請核對題目與單位，再勾選確認。", None, "", "", "")

    def recognize(path, consent, key, model):
        if not path:
            raise gr.Error("請先上傳 PNG 或 JPEG 題圖。")
        if not consent:
            raise gr.Error("請先勾選本次將題圖傳送至 Groq 的確認欄位。")
        try:
            draft = extract_case(path, key.strip() or os.environ.get("GROQ_API_KEY", ""), model.strip())
        except (AIClientError, ValueError) as exc:
            raise gr.Error(str(exc)) from None
        notes = "辨識草稿完成，尚未驗算。\n\n" + draft.get("notes", "")
        notes += "\n\n待確認：\n" + "\n".join("- " + s for s in draft.get("uncertainties", []))
        return pretty(draft["case"]), "", 0, "V", "", False, notes, None, "", "", ""

    def analyze(text, confirmed, quantity, value, unit, reasoning):
        if not confirmed:
            raise gr.Error("請先確認題目數據、接線、RMS/峰值與單位。")
        try:
            case = read_case(text)
            case.pop("student_answer", None)
            if quantity.strip():
                case["student_answer"] = {"quantity": quantity.strip(), "value": value,
                                          "unit": unit.strip(), "reasoning": reasoning.strip()}
            analysis = analyze_case(case)
        except (ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
            raise gr.Error(f"題目需要修正：{exc}") from None
        return ({"case": case, "analysis": analysis, "source_hash": hashlib.sha256(text.encode()).hexdigest()},
                analysis.get("review_hint", "先核對各支路與單位。"), report_markdown(analysis),
                pretty(analysis))

    def ai_explanation(current, consent, key, model):
        if not current:
            raise gr.Error("請先完成題目確認與工具驗算。")
        if not consent:
            raise gr.Error("請先確認將本題文字與驗算結果傳送至 Groq。")
        try:
            return explain_with_ai(current["case"], current["analysis"],
                                   key.strip() or os.environ.get("GROQ_API_KEY", ""), model.strip())
        except (AIClientError, ValueError) as exc:
            raise gr.Error(str(exc)) from None

    def counterexample(current, text, resistor, value, unit, prediction):
        if not current or current["case"].get("topic") != "nodal":
            raise gr.Error("請先驗算節點電路範例，再改一個電阻。")
        if hashlib.sha256(text.encode()).hexdigest() != current["source_hash"]:
            raise gr.Error("題目已修改，請先重新確認並驗算。")
        if not prediction.strip():
            raise gr.Error("先寫下你的預測，再開啟反例結果。")
        try:
            c = perturb_resistor(current["case"], resistor.strip(), {"value": value, "unit": unit.strip()})
            c.pop("student_answer", None)
            result = solve_case(c)
        except (ValueError, KeyError, TypeError) as exc:
            raise gr.Error(str(exc)) from None
        return "你的預測：" + prediction + "\n\n" + report_markdown(result)

    def listing(sid, status_filter="全部"):
        data = store(sid).load()
        records = [r for r in data["wrong_answers"] if status_filter == "全部" or r["status"] == status_filter]
        rows = [[r["id"], r["case"].get("title", "未命名"), r["category"], r["status"], r["reflection"]] for r in records]
        choices = [(r["case"].get("title", "題目") + " · " + r["id"][:8], r["id"]) for r in records]
        return rows, gr.update(choices=choices, value=records[0]["id"] if records else None)

    def save_wrong(sid, current, text, category, reflection):
        if not current:
            raise gr.Error("請先完成一題驗算。")
        if hashlib.sha256(text.encode()).hexdigest() != current["source_hash"]:
            raise gr.Error("題目已修改，請重新驗算後存入錯題本。")
        if not reflection.strip():
            raise gr.Error("請寫下這次錯在哪裡，或仍需要釐清的地方。")
        record = store(sid).add_wrong_answer(current["case"], current["analysis"], reflection.strip(), category)
        rows, choices = listing(sid)
        return f"已記錄：{record['id'][:8]}。離開前請匯出備份。", rows, choices

    def set_status(sid, record_id, status):
        if not record_id:
            raise gr.Error("請先選一筆錯題。")
        try:
            store(sid).update_status(record_id, status)
        except (ValueError, KeyError) as exc:
            raise gr.Error(str(exc)) from None
        rows, choices = listing(sid)
        return "已更新複習狀態。", rows, choices

    def export_data(sid):
        path = downloads(sid) / "我的電路學習備份.json"
        path.write_text(export_bundle(store(sid), focus_store(sid)), encoding="utf-8")
        return str(path)

    def import_data(sid, path):
        if not path:
            raise gr.Error("請選擇之前匯出的 JSON。")
        p = Path(path)
        if p.stat().st_size > 5_000_000:
            raise gr.Error("備份檔需小於 5 MB。")
        try:
            stats = import_bundle(store(sid), focus_store(sid), p.read_text(encoding="utf-8"), merge=True)
        except (ValueError, UnicodeError) as exc:
            raise gr.Error(f"未匯入：{exc}") from None
        rows, choices = listing(sid)
        return "匯入結果：" + pretty(stats), rows, choices

    def cards(sid, status_filter):
        records = [r for r in store(sid).load()["wrong_answers"] if status_filter == "全部" or r["status"] == status_filter]
        # sandbox iframe 阻止備份中的文字變成可執行網頁。
        document = export_flashcards_html(records)
        path = downloads(sid) / "考前複習圖卡.html"
        path.write_text(document, encoding="utf-8")
        preview = '<iframe sandbox="" style="width:100%;height:520px;border:1px solid #c8d6d0;border-radius:14px" srcdoc="' + html.escape(document, quote=True) + '"></iframe>'
        return preview, str(path)

    def single_card(sid, record_id):
        if not record_id:
            raise gr.Error("請先選一筆錯題。")
        record = next((r for r in store(sid).load()["wrong_answers"] if r["id"] == record_id), None)
        if record is None:
            raise gr.Error("找不到這筆錯題。")
        path = downloads(sid) / ("錯因圖卡_" + record_id[:8] + ".svg")
        path.write_text(flashcard_svg(record), encoding="utf-8")
        return str(path)

    def submit_report(sid, kind, original, correction, reason, current):
        if not all(s.strip() for s in (original, correction, reason)):
            raise gr.Error("請填入原始內容、修正內容與判斷依據。")
        record = store(sid).add_report(kind, original.strip(), correction.strip(), reason.strip(),
                                      current["case"].get("id", "") if current else "")
        return f"回報 {record['id'][:8]} 已存入此工作階段，狀態：未處理。匯出 JSON 可一併保留。", pretty(store(sid).load()["reports"])

    def chapter_info(chapter):
        c=get_chapter(int(chapter))
        return f"### 第{c['number']}章｜{c['title']}\n\n"+"\n".join("- "+x for x in c['goals'])+"\n\n本學期重點：第8～13章。題圖、學生步驟與模型假設皆需核對。"

    def guided(path, chapter, work, level, use_ai, confirmed_image, consent_value, key_value, model_value):
        if int(level)>1 and not confirmed_image:
            raise gr.Error("請先核對題目與已知條件，勾選確認後再繼續。")
        if int(level)>1 and not work.strip():
            raise gr.Error("先寫下你的列式、已知條件或卡住的步驟，再展開說明。")
        try:
            if use_ai:
                if not path:raise ValueError("請先上傳題圖。")
                if not consent_value:raise ValueError("請先確認本次將題圖與作答內容送至 Groq。")
                result=tutor_from_image(path,int(chapter),work,int(level),key_value.strip() or os.environ.get('GROQ_API_KEY',''),model_value.strip())
            else:
                result=offline_hint(int(chapter),int(level),work)
        except (ValueError,AIClientError) as exc:raise gr.Error(str(exc)) from None
        knowns=result.get('knowns',[]); unknowns=result.get('unknowns',[])
        if isinstance(knowns,dict):knowns=[f"{k}：{v}" for k,v in knowns.items()]
        if isinstance(unknowns,str):unknowns=[unknowns]
        lines=[f"### 第 {level} 層提示",str(result.get('question_summary','章節觀念練習')),
               "", "**已知條件（請核對）**"]+["- "+str(x) for x in knowns]
        lines += ["", "**待求／待確認**"]+["- "+str(x) for x in unknowns+result.get('uncertainties',[])]
        lines += ["",str(result.get('hint','')),"", "**現在輪到你：** "+str(result.get('next_action','先寫下你知道的條件。')),
                  "",str(result.get('verification','離線章節提示；未辨識圖片，也未驗算這張題圖。'))]
        return "\n".join(lines)

    def form_change(topic):
        specs=SPECS[topic];updates=[]
        for i in range(5):
            s=specs[i] if i<len(specs) else None
            updates += [gr.update(label=s['label'] if s else '參數',value=s['default'] if s else 0,visible=bool(s)),gr.update(choices=s['units'] if s else ['1'],value=s['units'][0] if s else '1',visible=bool(s))]
        return (*updates,gr.update(visible=topic=='power_factor'),gr.update(visible=topic=='nodal'),gr.update(visible=topic=='nodal'),gr.update(visible=topic=='balanced_three_phase'),gr.update(visible=topic=='coupled_inductors'))

    def apply_form(topic,*args):
        vals=list(args[:5]);units=list(args[5:10]);connection,orientation,loads,branches,unknowns,question=args[10:]
        try:c=build_case(topic,vals,units,connection,orientation,loads,branches,unknowns,question)
        except (ValueError,TypeError,KeyError) as exc:raise gr.Error(str(exc)) from None
        qkey=next(iter(solve_case(c)['result']))
        return pretty(c),qkey,0,solve_case(c)['result'][qkey]['unit'],'',False,None,'已套用表單，請與題圖核對後勾選確認。'

    def step_check(current,rows,node,voltage,branch_rows):
        if not current:raise gr.Error("請先確認題目並驗算，讓工具有明確的參考模型。")
        try:
            result={'numeric_steps':review_numeric_steps(current['case'],rows)}
            if current['case']['topic']=='nodal' and any(r and str(r[0]).strip() for r in branch_rows or []):
                result['branch_steps']=review_nodal_branches(current['case'],node,voltage,branch_rows)
        except (ValueError,TypeError,KeyError) as exc:raise gr.Error(str(exc)) from None
        return pretty(result)

    def due_cards(sid):
        records=due_records(store(sid).load()['wrong_answers'])
        path=downloads(sid)/'今日到期複習.html'
        path.write_text(export_flashcards_html(records),encoding='utf-8')
        return f"今日需複習 {len(records)} 題。先重新作答，再記錄結果。",str(path)

    def retry(sid,rid,answer_text,reasoning_text,outcome):
        if not rid:raise gr.Error("先在錯題本選一題。")
        if not answer_text.strip() or not reasoning_text.strip():raise gr.Error("請留下本次答案與推理。")
        r=store(sid).add_attempt(rid,answer_text,reasoning_text,outcome)
        return f"已保存本次自評：{outcome}。下次複習：{r['next_review_at']}。掌握狀態仍由你確認。"

    def report_list(sid):
        rs=store(sid).load()['reports']
        return pretty(rs),gr.update(choices=[(r['kind']+' · '+r['id'][:8],r['id']) for r in rs],value=rs[0]['id'] if rs else None)

    def resolve_report(sid,rid,status,resolution):
        if not rid:raise gr.Error("先重新整理並選一筆回報。")
        if status!='未處理' and not resolution.strip():raise gr.Error("請留下確認、修正或無法重現的依據。")
        store(sid).update_report(rid,status,resolution)
        return pretty(store(sid).load()['reports'])

    def mark_dirty(info):
        info=dict(info or {});info['dirty']=True
        return info,"**尚有未備份的學習紀錄變更。** 離開前請匯出，或存入已設定的私人 Drive 備份。"

    def mark_exported(info):
        from datetime import datetime,timezone
        info={'dirty':False,'last_export_at':datetime.now(timezone.utc).isoformat()}
        return info,"備份操作已完成。匯出 JSON 請點擊下載；私人備份請確認 Drive 檔案。時間（UTC）："+info['last_export_at']

    def private_save(sid):
        if private_backup is None:raise gr.Error("尚未設定私人備份路徑，請依 Colab 的 Drive 掛載格設定。")
        existing=private_backup.read_text(encoding='utf-8') if private_backup.exists() else pretty({'version':1,'wrong_answers':[],'reports':[]})
        snapshot=merge_snapshot(existing, export_bundle(store(sid), focus_store(sid)))
        private_backup.parent.mkdir(parents=True,exist_ok=True)
        temporary=private_backup.with_name(private_backup.name+'.'+uuid.uuid4().hex+'.tmp')
        try:
            temporary.write_text(snapshot,encoding='utf-8')
            os.replace(temporary,private_backup)
        finally:
            temporary.unlink(missing_ok=True)
        return "已存入私人備份，保留舊題並更新本次錯題、回報與 FocusFlow 紀錄。"

    def private_restore(sid):
        if private_backup is None or not private_backup.exists():raise gr.Error("尚無私人備份檔；可以先使用 JSON 匯入。")
        stats=import_bundle(store(sid),focus_store(sid),private_backup.read_text(encoding='utf-8'),merge=True)
        rows,choices=listing(sid)
        return '已恢復私人備份：'+pretty(stats),rows,choices

    first = copy.deepcopy(SAMPLES[0]); answer = first.pop("student_answer")
    with gr.Blocks(title="電路錯因鑑識所 · 討論版") as demo:
        sid = gr.State(value=lambda: uuid.uuid4().hex)
        current = gr.State(None)
        backup_info=gr.State({'dirty':False,'last_export_at':None})
        gr.HTML('<div id="hero"><p>黃宣貿 · 期末專案討論版</p><h1>電路錯因鑑識所</h1><p>把錯誤留下來，讓下一次的解題更有依據。</p></div>')
        gr.Markdown("**FocusFlow 排程 → 閉卷回想 → 動手作答 → 工具核對 → 錯因訂正 → 到期重做**\n\n資料保存在本次工作階段；關閉 Colab 前請匯出完整學習 JSON，下次可以匯入繼續複習。")
        backup_banner=gr.Markdown("本次尚未產生備份。讀取舊資料可到錯題本匯入 JSON，或恢復已設定的私人 Drive 備份。")
        with gr.Accordion("選用：Groq 模型設定（只在按下 AI 按鈕時送出）",open=False):
            key=gr.Textbox(type='password',label='Groq API key（不寫入錯題備份）')
            model=gr.Textbox(label='帳號可用的視覺模型 ID')
            consent=gr.Checkbox(label='本次同意將題圖、作答文字或工具證據送至 Groq',value=False)
        focus_load_btn, focus_selected_case = build_focus_tab(sid, store, focus_store, current, backup_info, backup_banner, mark_dirty)
        with gr.Tab("01 看圖練習 · 8～13章優先"):
            chapter=gr.Dropdown(choices=chapter_choices(),value=8,label='教材章節（本學期第8～13章）')
            chapter_description=gr.Markdown(chapter_info(8))
            with gr.Row():
                image=gr.Image(type='filepath',sources=['upload'],label='上傳完整題目與電路圖（PNG/JPEG）')
                with gr.Column():
                    gr.Markdown('電腦可從「圖片 → 螢幕擷取畫面」選圖。請保留接點、單位、初始條件、電源方向與題幹；裁去無關個人資訊。')
                    use_ai=gr.Checkbox(value=False,label='使用 AI 看圖提示（需上方模型設定）；未勾選使用離線章節提示')
                    image_confirmed=gr.Checkbox(label='我已核對題圖、題意、已知條件與不確定處')
                    student_work=gr.Textbox(lines=7,label='我的動手作答區：已知條件、列式、計算過程、卡住的地方',placeholder='例如先寫初始條件，再算 α 與 ω0 判斷阻尼。之後也可貼上自己的錯誤計算過程。')
            with gr.Row():
                hint_one=gr.Button('① 先給觀念提示',variant='primary')
                hint_two=gr.Button('② 我試過了，給下一步')
                hint_three=gr.Button('③ 已作答，展開推導說明')
            guided_output=gr.Markdown('先選章節、上傳題圖。離線模式提供章節通用提示，不會辨識這張圖片。AI 看圖的內容仍需核對，不能當作已驗證答案。')
        with gr.Tab("02 表單與工具驗算"):
            with gr.Accordion('中文參數表單：先選相符模型，再填數值與單位',open=True):
                form_topic=gr.Dropdown(choices=[(v,k) for k,v in TOPICS.items()],value='second_order_rlc',label='驗算模型（有明確範圍限制）')
                form_values=[];form_units=[]
                for spec in SPECS['second_order_rlc']:
                    with gr.Row():
                        form_values.append(gr.Number(value=spec['default'],label=spec['label']))
                        form_units.append(gr.Dropdown(spec['units'],value=spec['units'][0],label='單位'))
                form_connection=gr.Dropdown(['Y','Delta'],value='Y',visible=False,label='平衡三相負載接法')
                form_orientation=gr.Dropdown([('串聯助磁','aiding'),('串聯反磁','opposing')],value='aiding',visible=False,label='依點標示確認的串聯方向')
                form_unknowns=gr.Textbox(value='A',visible=False,label='未知節點，以逗號分隔，最多3個')
                form_loads=gr.Dataframe(headers=['有效功率','W/kW','功率因數','lagging/leading'],value=DEFAULT_LOADS,type='array',interactive=True,visible=False,label='並聯負載')
                form_branches=gr.Dataframe(headers=['支路ID','起點','終點','阻值','單位'],value=DEFAULT_BRANCHES,type='array',interactive=True,visible=False,label='已知節點為 S、0；電阻連接清單')
                form_question=gr.Textbox(label='題目要問什麼？請保留初始條件與限制')
                form_apply=gr.Button('套用表單 → 核對題目資料')
            sample = gr.Dropdown(choices=[(s["title"], str(i)) for i, s in enumerate(SAMPLES)], value="0", label="先試一個範例（示範錯答均為合成）")
            with gr.Row():
                with gr.Column():
                    gr.Markdown('可把第一頁上傳的題圖整理為工具資料。一般第1～13章圖片提示請用第一頁；工具草稿辨識只接受明列的模型。')
                    recognize_btn = gr.Button("選用：把題圖辨識成工具資料草稿")
                    recognition = gr.Markdown("沒有 API key 也能使用：選範例，或人工編輯右側資料。上傳圖片本身不會自動傳送。")
                with gr.Column():
                    with gr.Accordion('進階：核對／修正 JSON（一般操作可用上方表單）',open=False):
                        case_json = gr.Code(value=pretty(first), language="json", label="確認 / 修正題目資料", interactive=True, lines=16)
                    confirmed = gr.Checkbox(label="我已核對元件接線、數據、單位及 RMS / 峰值；資料與題圖一致")
                    quantity = gr.Dropdown(choices=[(v,k) for k,v in RESULT_LABELS.items()]+[('只看參考解','')],value=answer['quantity'],allow_custom_value=True,label="我的答案項目（僅選本模型的量）")
                    with gr.Row():
                        value = gr.Number(value=answer["value"], label="我的數值")
                        unit = gr.Dropdown(['V','mV','A','mA','uA','W','kW','var','kvar','VA','kVA','Ω','kΩ','H','mH','F','mF','uF','s','ms','1','%','rad/s','1/s','deg','°'],value=answer['unit'],allow_custom_value=True,label="答案單位")
                    reasoning = gr.Textbox(value=answer["reasoning"], label="我的列式 / 中間步驟 / 想法", lines=3)
                    analyze_btn = gr.Button("確認題目並驗算", variant="primary")
            hint = gr.Markdown()
            with gr.Accordion("我想看完整驗算與證據", open=False):
                report = gr.Markdown()
                raw = gr.Code(language="json", label="工具的結構化結果", interactive=False)
            ai_btn = gr.Button("選用：請 AI 依工具結果解釋（需上方確認）")
            ai_text = gr.Markdown()
            with gr.Accordion('逐步核對：保留自己的過程，定位第一個可查證的差異',open=False):
                gr.Markdown('中間量名稱可從工具結果查看。只比較工具支援的數值；任意公式文字不會被執行或視為已證明正確。')
                step_rows=gr.Dataframe(headers=['步驟名稱','工具量名','我的數值','單位','我的列式／理由'],value=[['','','','','']],type='array',interactive=True,label='按原本計算順序輸入中間量')
                step_node=gr.Textbox(value='A',label='節點支路檢查：節點名稱')
                step_voltage=gr.Number(value=6,label='我算出的節點電壓 V')
                branch_steps=gr.Dataframe(headers=['支路ID','我列的向外電流','A/mA/uA','原列式（保存文字）'],value=[['','','','']],type='array',interactive=True,label='節點題可逐條填入；未填完整時會列出缺少的支路')
                step_btn=gr.Button('核對已提供的步驟')
                step_output=gr.Code(language='json',label='首個數值差異／漏列支路與證據',interactive=False)
            with gr.Accordion("反例實驗台：一次改一個電阻", open=False):
                gr.Markdown("節點範例可將 R3 從 2 kΩ 改成 4 kΩ。先預測 VA 升高、降低或不變，再比較結果。")
                with gr.Row():
                    resistor = gr.Textbox(value="R3", label="電阻 ID")
                    new_value = gr.Number(value=4, label="新阻值")
                    new_unit = gr.Textbox(value="kΩ", label="阻值單位")
                prediction = gr.Textbox(label="我的預測與理由")
                perturb_btn = gr.Button("驗證我的預測")
                perturb_output = gr.Markdown()
            gr.Markdown("### 記下這次的錯誤")
            category = gr.Dropdown(["漏掉支路", "單位換算", "負載效應", "暫態與穩態", "功率因數", "符號方向", "待釐清", "其他"], value="待釐清", label="我整理的錯因")
            reflection = gr.Textbox(label="我錯在哪裡？下次要先檢查什麼？", lines=3)
            save_btn = gr.Button("加入錯題本")
            save_status = gr.Markdown()
        with gr.Tab("03 錯題本與再次練習"):
            gr.Markdown("保留原題、原答案、工具證據與自己的訂正；不把原始圖片或 API key 寫入錯題備份。")
            refresh_btn = gr.Button("重新整理錯題")
            table = gr.Dataframe(headers=["ID", "題目", "錯因", "狀態", "反思"], datatype=["str"]*5, interactive=False)
            record_id = gr.Dropdown(choices=[], label="選擇一筆錯題")
            status = gr.Radio(["待釐清", "練習中", "已掌握"], value="練習中", label="複習狀態")
            status_btn = gr.Button("更新狀態")
            book_status = gr.Markdown()
            export_btn = gr.Button("匯出完整學習 JSON（錯題、回報、FocusFlow）")
            data_file = gr.File(label="下載備份")
            import_file = gr.File(file_types=[".json"], type="filepath", label="上傳舊備份")
            import_btn = gr.Button("合併匯入（保留已有紀錄）")
            with gr.Accordion('選用：私人 Google Drive 備份（需 Notebook 掛載設定）',open=False):
                gr.Markdown('啟動 build_app(backup_path=私人檔案路徑) 才會啟用。只在按下按鈕時保存／恢復；錯題不會寫入公開 GitHub。')
                private_save_btn=gr.Button('儲存至已設定的私人備份')
                private_restore_btn=gr.Button('恢復私人備份')
                private_status=gr.Markdown()
            gr.Markdown('### 重做所選錯題\n先自行完成，再自評；不會因為按了「正確」就自動標為已掌握。')
            retry_answer=gr.Textbox(label='這次重新作答的答案')
            retry_reason=gr.Textbox(label='這次的推理／和上次不同之處',lines=3)
            retry_outcome=gr.Radio(['正確','錯誤','待確認'],value='待確認',label='我的自評結果')
            retry_btn=gr.Button('記錄重做結果並排下次複習')
            retry_status=gr.Markdown()
        with gr.Tab("04 考前圖卡與到期複習"):
            card_filter = gr.Radio(["全部", "待釐清", "練習中", "已掌握"], value="全部", label="複習範圍")
            card_btn = gr.Button("產生翻面複習卡")
            card_view = gr.HTML()
            card_file = gr.File(label="下載整份圖卡 HTML（可離線開啟、列印）")
            svg_btn = gr.Button("下載錯題本所選題目的 SVG 圖卡")
            svg_file = gr.File(label="單張 SVG 圖卡")
            due_btn=gr.Button('產生今日到期複習卡')
            due_status=gr.Markdown()
            due_file=gr.File(label='今日複習 HTML')
        with gr.Tab("05 指正模型與追蹤"):
            gr.Markdown("當題圖看錯、公式有問題或解釋不合理，可以留下可核對的修正。回報會存入本次錯題備份，供人工整理；不會直接訓練模型。")
            kind = gr.Radio(["圖片識別", "公式或計算", "文字解釋", "其他"], value="圖片識別", label="回報類型")
            original = gr.Textbox(label="原本哪一段有問題？", lines=3)
            correction = gr.Textbox(label="你認為應改成什麼？", lines=3)
            reason = gr.Textbox(label="修正依據（題圖文字、課本公式或重新驗算）", lines=3)
            report_btn = gr.Button("儲存回報")
            report_status = gr.Markdown()
            reports = gr.Code(language="json", label="本次回報紀錄", interactive=False)
            report_refresh=gr.Button('重新整理回報／選擇處理項目')
            report_id=gr.Dropdown(choices=[],label='回報紀錄')
            report_state=gr.Radio(['未處理','已確認','已修正','無法重現'],value='已確認',label='人工處理狀態')
            resolution=gr.Textbox(lines=3,label='處理依據、修正內容或無法重現的條件')
            resolution_btn=gr.Button('保存處理狀態')
        with gr.Tab("06 迴路城 3D"):
            import arena
            gr.Markdown("先在 03 儲存或匯入錯題，再讀取題庫。重新讀取會結束本局。個人版含題目資料，請勿公開。")
            refresh_game = gr.Button("讀取我的錯題並產生離線版")
            game_file = gr.File(label="私人離線闖關檔，下載後以瀏覽器開啟")
            game_view = gr.HTML(arena.city_frame())

            def load_game(session):
                source = store(session)
                records = source.load()['wrong_answers']
                path = source.path.parent / 'CircuitCity.html'
                path.parent.mkdir(exist_ok=True, parents=True)
                path.write_text(arena.city(records), encoding='utf8')
                return arena.city_frame(records), str(path)

            refresh_game.click(load_game, sid, [game_view, game_file])
        sample.change(choose, sample, [case_json, quantity, value, unit, reasoning, confirmed, image, recognition, current, hint, report, raw])
        def focus_load_case(case):
            if not case:
                raise gr.Error('請先在 FocusFlow 選一筆到期錯題並產生計畫。')
            c = copy.deepcopy(case)
            c.pop('student_answer', None)
            result = solve_case(c)['result']
            qkey = next(iter(result))
            return pretty(c), qkey, 0, result[qkey]['unit'], '', False, None, '已載入本輪原題。請到「02 表單與工具驗算」核對資料，填入這次的答案；上一題題圖已清除，錯題備份不包含原圖。', '', '', '', None, False
        focus_load_btn.click(focus_load_case, focus_selected_case, [case_json, quantity, value, unit, reasoning, confirmed, current, recognition, hint, report, raw, image, image_confirmed])
        case_json.input(lambda: (False, None, "", "", ""), outputs=[confirmed, current, hint, report, raw])
        confirmed.input(lambda: (None, "", "", ""), outputs=[current, hint, report, raw])
        for answer_input in (quantity, value, unit, reasoning):
            answer_input.input(lambda: (None, "", "", ""), outputs=[current, hint, report, raw])
        image.input(lambda: (False, None, "已更換題圖。請人工更新題目資料，或按辨識按鈕產生新草稿。", "", "", ""), outputs=[confirmed, current, recognition, hint, report, raw])
        recognize_btn.click(recognize, [image, consent, key, model], [case_json, quantity, value, unit, reasoning, confirmed, recognition, current, hint, report, raw])
        analyze_btn.click(analyze, [case_json, confirmed, quantity, value, unit, reasoning], [current, hint, report, raw])
        ai_btn.click(ai_explanation, [current, consent, key, model], ai_text)
        perturb_btn.click(counterexample, [current, case_json, resistor, new_value, new_unit, prediction], perturb_output)
        save_btn.click(save_wrong, [sid, current, case_json, category, reflection], [save_status, table, record_id]).success(mark_dirty,backup_info,[backup_info,backup_banner])
        refresh_btn.click(listing, sid, [table, record_id])
        status_btn.click(set_status, [sid, record_id, status], [book_status, table, record_id]).success(mark_dirty,backup_info,[backup_info,backup_banner])
        export_btn.click(export_data, sid, data_file).success(mark_exported,backup_info,[backup_info,backup_banner])
        import_btn.click(import_data, [sid, import_file], [book_status, table, record_id]).success(mark_dirty,backup_info,[backup_info,backup_banner])
        card_btn.click(cards, [sid, card_filter], [card_view, card_file])
        svg_btn.click(single_card, [sid, record_id], svg_file)
        report_btn.click(submit_report, [sid, kind, original, correction, reason, current], [report_status, reports]).success(mark_dirty,backup_info,[backup_info,backup_banner])
        current.change(lambda: ("", "", ""), outputs=[ai_text, perturb_output,step_output])
        chapter.change(lambda c:(chapter_info(c),False,''),chapter,[chapter_description,image_confirmed,guided_output])
        image.input(lambda:(False,''),outputs=[image_confirmed,guided_output])
        for button,level in [(hint_one,1),(hint_two,2),(hint_three,3)]:
            button.click(lambda *a,l=level:guided(a[0],a[1],a[2],l,*a[3:]),[image,chapter,student_work,use_ai,image_confirmed,consent,key,model],guided_output)
        form_outputs=[component for pair in zip(form_values,form_units) for component in pair]+[form_loads,form_branches,form_unknowns,form_connection,form_orientation]
        form_topic.change(form_change,form_topic,form_outputs)
        form_apply.click(apply_form,[form_topic]+form_values+form_units+[form_connection,form_orientation,form_loads,form_branches,form_unknowns,form_question],[case_json,quantity,value,unit,reasoning,confirmed,current,recognition])
        step_btn.click(step_check,[current,step_rows,step_node,step_voltage,branch_steps],step_output)
        retry_btn.click(retry,[sid,record_id,retry_answer,retry_reason,retry_outcome],retry_status).success(mark_dirty,backup_info,[backup_info,backup_banner])
        due_btn.click(due_cards,sid,[due_status,due_file])
        report_refresh.click(report_list,sid,[reports,report_id])
        resolution_btn.click(resolve_report,[sid,report_id,report_state,resolution],reports).success(mark_dirty,backup_info,[backup_info,backup_banner])
        private_save_btn.click(private_save,sid,private_status).success(mark_exported,backup_info,[backup_info,backup_banner])
        private_restore_btn.click(private_restore,sid,[private_status,table,record_id])
    return demo


if __name__ == "__main__":
    build_app().launch(share=False, server_name="127.0.0.1", css=CSS, theme=gr.themes.Soft(primary_hue="teal"))
