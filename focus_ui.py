"""Circuit learning session UI; deterministic planning is labelled explicitly."""
from __future__ import annotations

import html
import copy
import gradio as gr
from curriculum import chapter_choices, get_chapter
from focusflow import (make_plan, plan_markdown, new_timer, timer_action,
                       timer_snapshot, create_session, session_summary, session_rows)
from storage import due_records


def timer_markdown(state):
    if not state:
        return '先依現在的精神、環境與時間產生計畫。'
    left = int(state['remaining_seconds'])
    status = {'ready': '尚未開始', 'running': '進行中', 'paused': '已暫停', 'finished': '已結束'}[state['status']]
    segment = state.get('current_segment') or {}
    label = segment.get('label', '') if isinstance(segment, dict) else str(segment)
    return (f'### {left // 60:02d}:{left % 60:02d}　{status}\n\n'
            f'目前階段：{html.escape(label)}\n\n'
            '倒數包含計畫內休息，手動暫停不計時；切換分頁仍繼續。計時無法判斷是否真的專心。')


def build_focus_tab(sid, study_store, focus_store, current, backup_info, backup_banner, mark_dirty):
    def focus_reviews(session_id):
        records = due_records(study_store(session_id).load()['wrong_answers'])
        choices = [('本次練新題', '')] + [(r['case'].get('title', '錯題') + ' · ' + r['id'][:8], r['id']) for r in records]
        return gr.update(choices=choices, value=''), f'目前有 {len(records)} 題到期或尚未排程。選一題後，本次作答與反思可接到它的重做紀錄。'

    def focus_plan(session_id, chapter, goal, energy, environment, minutes, review_id, old_timer):
        if old_timer and old_timer.get('status') in ('running', 'paused'):
            raise gr.Error('請先結束目前這輪，再產生新計畫。')
        try:
            records = study_store(session_id).load()['wrong_answers']
            selected = [r for r in due_records(records) if r['id'] == review_id] if review_id else []
            if review_id and not selected:
                raise ValueError('所選錯題已不在到期清單，請重新整理。')
            if selected:
                from forms import CHAPTERS
                chapter = selected[0]['case'].get('chapter') or CHAPTERS.get(selected[0]['case'].get('topic'), chapter)
                goal = '不看答案重做：' + selected[0]['case'].get('title', '所選錯題') + '；釐清「' + selected[0].get('category', '待釐清') + '」。'
            plan = make_plan(int(chapter), goal, energy, environment, minutes, selected)
            # The explicit choice, never an unrelated automatically inferred ID.
            plan['selected_review_id'] = review_id or ''
            timer = new_timer(plan)
        except (ValueError, TypeError, KeyError) as exc:
            raise gr.Error(str(exc)) from None
        question = selected[0]['case'].get('question', '') if selected else ''
        prompt = '### 先不看答案\n\n' + html.escape(plan['retrieval_prompt'])
        if question:
            prompt += '\n\n**這次的原題：** ' + html.escape(question)
        prompt += '\n\n作答後到「看圖練習」或「表單與工具驗算」核對；回來留下自己的訂正。'
        original_case = copy.deepcopy(selected[0]['case']) if selected else None
        if original_case:
            original_case.pop('student_answer', None)
        return plan, timer, plan_markdown(plan), timer_markdown(timer), prompt, '', '', '', None, '', original_case

    def focus_timer_action(timer, action):
        if not timer:
            raise gr.Error('請先產生計畫。')
        try:
            updated = timer_action(timer, action)
        except (ValueError, TypeError) as exc:
            raise gr.Error(str(exc)) from None
        return updated, timer_markdown(updated)

    def focus_tick(timer):
        if not timer:
            return timer_markdown(timer)
        updated = timer_snapshot(timer)
        return timer_markdown(updated)

    def focus_history(session_id):
        records = focus_store(session_id).load()['sessions']
        summary = session_summary(records)
        return session_rows(records), ('已保存 ' + str(len(records)) + ' 輪。\n\n'
                '紀錄保留回想、實際作答與訂正；自評與計時都不能代替學習成效驗證。\n\n' +
                '```json\n' + __import__('json').dumps(summary, ensure_ascii=False, indent=2) + '\n```')

    def focus_save(session_id, plan, timer, recall, attempt, reflection, outcome, saved_id):
        if saved_id:
            raise gr.Error('這輪已保存；請產生下一輪計畫，避免重複記錄。')
        try:
            record = create_session(plan, timer, recall, attempt, reflection, outcome,
                                    linked_wrong_id=(plan or {}).get('selected_review_id', ''))
            target = study_store(session_id)
            rid = record.get('linked_wrong_id', '')
            if rid and not any(r['id'] == rid for r in target.load()['wrong_answers']):
                raise ValueError('找不到連結的錯題，請先恢復原備份。')
            if any(r['plan']['id'] == plan['id'] for r in focus_store(session_id).load()['sessions']):
                raise ValueError('這輪計畫已保存，請產生下一輪，避免重複記錄。')
            focus_store(session_id).add(record)
            note = '已保存這輪回想、作答與反思。'
            if rid:
                try:
                    updated = target.add_attempt(rid, attempt, reflection, outcome)
                    note += ' 已同步錯題重做；下次複習：' + updated['next_review_at'] + '。'
                except (ValueError, OSError) as exc:
                    note += ' 本輪已保存，但錯題重做同步未完成：' + str(exc) + '。請到錯題本確認並補記本次重做。'
            rows, summary = focus_history(session_id)
            return note + ' 離開前請匯出完整學習備份。', rows, summary, record['id']
        except (ValueError, TypeError, KeyError) as exc:
            raise gr.Error(str(exc)) from None

    def focus_copy_work(recall, attempt):
        if not str(recall).strip() and not str(attempt).strip():
            raise gr.Error('請先留下閉卷回想或作答。')
        return '閉卷回想：\n' + recall + '\n\n我的作答：\n' + attempt

    with gr.Tab('00 FocusFlow 電路學習'):
        plan_state = gr.State(None)
        timer_state = gr.State(None)
        saved_state = gr.State(None)
        selected_case = gr.State(None)
        gr.Markdown('### 把可用時間，變成一輪可回頭檢查的學習\n延續第八週 FocusFlow 的情境排程與反思：先安排、檢查、修訂，再動手做題。此處使用可離線執行的規則式規劃與檢查，並保留初稿及修訂；沒有在背景呼叫語言模型。')
        with gr.Row():
            focus_chapter = gr.Dropdown(chapter_choices(), value=10, label='這次章節（本學期8～13章優先）')
            energy = gr.Radio(['好', '普通', '累'], value='普通', label='目前精神')
            environment = gr.Radio(['圖書館', '宿舍', '通勤'], value='圖書館', label='學習環境')
        goal = gr.Textbox(value='分清楚串聯 RLC 的阻抗、電流與相位，避免把 RMS 當成峰值。', label='這輪只想釐清的一件事')
        minutes = gr.Slider(5, 180, value=25, step=1, precision=0, label='這次可用時間（含休息，分鐘）')
        refresh = gr.Button('讀取到期錯題')
        review_id = gr.Dropdown([('本次練新題', '')], value='', label='新題，或選一筆到期錯題（以原題章節為準）')
        review_note = gr.Markdown('已有錯題時先讀取到期清單；新題可直接開始。')
        generate = gr.Button('產生初稿 → 檢查環境與時間 → 修訂', variant='primary')
        plan_view = gr.Markdown()
        timer_view = gr.Markdown(timer_markdown(None))
        with gr.Row():
            start = gr.Button('開始')
            pause = gr.Button('暫停')
            resume = gr.Button('繼續')
            finish = gr.Button('結束這輪，填寫反思')
        prompt = gr.Markdown('閉卷回想會隨計畫顯示。')
        load_review = gr.Button('把這輪所選錯題載入工具頁（清除舊答案，請重新核對）')
        recall = gr.Textbox(lines=3, label='① 不看答案，我記得的觀念／公式與適用條件')
        attempt = gr.Textbox(lines=5, label='② 我的列式、答案與卡住的步驟（通勤可先心算，安全停下後記錄）')
        copy_btn = gr.Button('整理這份作答（可貼到看圖練習的作答區）')
        copied = gr.Textbox(lines=4, label='可複製的作答文字', interactive=False)
        reflection = gr.Textbox(lines=3, label='③ 核對後：我修正了什麼？下次先檢查什麼？')
        outcome = gr.Radio(['正確', '錯誤', '待確認'], value='待確認', label='這次自評（不會自動標為已掌握）')
        save = gr.Button('保存這輪；若連結錯題，同步重做與複習日期')
        save_note = gr.Markdown()
        history_btn = gr.Button('查看學習紀錄')
        history = gr.Dataframe(headers=['時間 UTC', '章節', '目標', '學習活動分鐘（扣計畫休息）', '完成狀態', '自評', '反思'], interactive=False, type='array')
        summary = gr.Markdown()
        ticker = gr.Timer(value=1, active=True)
        refresh.click(focus_reviews, sid, [review_id, review_note])
        generate.click(focus_plan, [sid, focus_chapter, goal, energy, environment, minutes, review_id, timer_state],
                       [plan_state, timer_state, plan_view, timer_view, prompt, recall, attempt, reflection, saved_state, save_note, selected_case])
        for button, action in [(start, 'start'), (pause, 'pause'), (resume, 'resume'), (finish, 'finish')]:
            button.click(lambda state, a=action: focus_timer_action(state, a), timer_state, [timer_state, timer_view])
        ticker.tick(focus_tick, timer_state, timer_view, show_progress='hidden')
        save.click(focus_save, [sid, plan_state, timer_state, recall, attempt, reflection, outcome, saved_state],
                   [save_note, history, summary, saved_state]).success(mark_dirty, backup_info, [backup_info, backup_banner])
        history_btn.click(focus_history, sid, [history, summary])
        copy_btn.click(focus_copy_work, [recall, attempt], copied)
    return load_review, selected_case
