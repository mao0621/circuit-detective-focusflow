# 電路錯因鑑識所｜開發規則

## 專案目的與目前階段

這是 Circuit Tutor 的期末專案討論版。核心流程是確認題目、保留學生解題過程、用工具驗算、對照 KCL 或單一電阻反例，再把訂正整理成錯題與圖卡。使用者觀察同學平均約 40 分，這項觀察是發想動機，不能寫成已驗證的班級統計或本工具的成效。

保留「電路錯因鑑識所」的名稱、KCL 殘差與反例實驗。`samples.json` 的錯答皆為合成資料。沒有實際執行的模型呼叫、學生試用與成績改善，不得寫成已完成。本階段保留討論版狀態，發布最終 GitHub 版本以後續任務為準。

## 先讀的檔案

| 檔案 | 責任 |
| --- | --- |
| `app.py` | Gradio 6 介面、確認狀態、工作階段與匯出流程 |
| `core.py` | 單位、10種理想電路計算、答案比較、KCL 與反例 |
| `storage.py` | 版本化錯題／回報 JSON、狀態更新與圖卡 |
| `ai_client.py` | 選用的圖片草稿辨識、依工具結果解釋及 API 錯誤處理 |
| `samples.json` | 10種固定模型的可重現合成範例 |
| `tests/test_core.py` | 計算、輸入與分析的回歸測試 |
| `tests/test_storage.py` | 儲存、匯入、併發與文字跳脫的回歸測試 |
| `docs/UPLOAD_GUIDE.md` | 桌面與 Colab 題圖使用說明 |

依現有模組擴充。公式保持可由 Python 直接驗算，模型產生的程式碼不能當作執行來源。

## 題目與單位格式

題目使用 JSON 物件，主要欄位如下。

```json
{
  "id": "ohm-demo",
  "title": "歐姆定律練習",
  "topic": "ohm",
  "question": "5 V 加在 2 kΩ 電阻兩端，求電流。",
  "params": {
    "voltage": {"value": 5, "unit": "V"},
    "resistance": {"value": 2, "unit": "kΩ"}
  },
  "student_answer": {
    "quantity": "current",
    "value": 2.5,
    "unit": "mA",
    "reasoning": "先把 2 kΩ 換成 2000 Ω，再使用 I = V/R。"
  },
  "source_note": "自製練習"
}
```

- `id`、`title`、`question` 供識別與顯示，`topic` 選擇計算模型，`params` 保存題目條件。
- `student_answer` 可省略。`quantity` 必須對應該題 `result` 的鍵，`value` 與 `unit` 保留學生原答案，`reasoning` 保存學生列式。不能把學生錯答改寫成題目條件。
- 一般物理量使用 `{ "value": 數值, "unit": "單位" }`。`value` 必須為有限數值，不能接受布林值、NaN 或 Infinity。
- 單位白名單以 `core.INPUT_UNITS` 與 `ANSWER_UNITS` 為準，先換 SI 單位再計算。不得將不支援的單位默認成另一單位。
- R、C、頻率等正值限制沿用各題函式。RC 的時間可為 0，目前模型假設初始電容電壓為 0 V。
- 節點題的 `known_voltages` 值直接使用 V 的數值，`unknown_nodes` 列出 1～3 個未知節點。`resistors` 的每項有唯一 `id`、`n1`、`n2` 與 `resistance` 物理量。兩端節點必須已宣告，未知節點須連到已知電壓參考。

10種固定模型的欄位與輸出保持一致。

| `topic` | `params` 內容 | 可比較的 `result` 鍵 |
| --- | --- | --- |
| `ohm` | `voltage`、`resistance` | `current`、`power` |
| `divider` | `voltage`、`r1`、`r2`，選填 `load` | `unloaded_voltage`、`loaded_voltage` |
| `rc` | `voltage`、`resistance`、`capacitance`、`time` | `tau`、`capacitor_voltage`、`charge_fraction` |
| `power_factor` | `voltage`、`frequency`、`loads` | `active_power`、`reactive_power`、`apparent_power`、`power_factor`、`capacitor` |
| `nodal` | `known_voltages`、`unknown_nodes`、`resistors` | `voltage_<節點名稱>` |

功率因數題的電壓使用有效值。`loads` 每項含 `power` 物理量、`pf` 數值及 `mode`，`mode` 為 `lagging` 或 `leading`。先加總有功與帶符號的無功功率。電容量是理想單相並聯補償至總功率因數 1 的理論值，總無功為負的情況沿用核心程式的拒絕處理。

## 工具結果與錯因證據

`solve_case()` 回傳 `result`、`steps`、`formulas`、`assumptions` 與 `review_hint`。`result` 的每項保持 `{value, unit}`，介面和圖卡都依此讀取。`analyze_case()` 加入答案判定、`findings` 與適用時的 KCL 殘差。

數字吻合某種錯法時，只能提出候選原因。每個候選要包含 `category`、`evidence`、`suggestion`，以學生列式或可檢查的條件說明依據。只有最後答案或缺少條件時，提示補充過程。

KCL 以流出節點為正。多節點檢查需交代學生提供與參考解補入的節點值。非零殘差代表這組值不滿足原模型，不能直接推斷學生究竟漏了哪一步。反例實驗保留先預測、一次改一個電阻、再比較結果的順序。

## 圖片與選用 AI 流程

1. 題圖可由桌面或 Colab 上傳 PNG／JPEG。上傳先提供預覽。
2. 選用辨識需要本次傳送確認、API key 與使用者輸入的模型 ID。模型名稱不寫死在程式、範例或文件中。
3. 辨識回傳題目草稿與不確定項目。題目確認狀態要重設為未確認。
4. 使用者核對接線、數值、單位、有效值／峰值及已知條件後，才能工具驗算。
5. 題目內容再變動時，清除舊驗算及確認狀態。存入錯題與反例分析必須對應目前題目。
6. 文字教學以工具結果為基礎。API 失敗要顯示實際狀態，人工輸入、計算與錯題功能仍可使用。

API key 只用於目前呼叫或環境變數，不能進入題目、報表、日誌、範例或 JSON 備份。不得把無 key 的人工模式描述成已完成模型辨識。

## 錯題、圖卡與回報

- `StudyStore` 的根格式為 `version: 1`、`wrong_answers`、`reports`。新增錯題保存題目、分析、個人反思及分類的深拷貝，狀態由「待釐清」開始，可改為「練習中」或「已掌握」。
- `add_attempt()` 保存使用者本次答案、列式及自行選定的「正確」「錯誤」「待確認」。`attempts`、`reviewed_at`、`next_review_at` 是版本 1 的選填欄位，舊備份可直接讀取。連續標記正確時，複習間隔依序為 1、3、7 天，之後維持 7 天；錯誤或待確認排 1 天。錯題的掌握狀態仍由使用者手動設定。
- `due_records()` 列出已到期或尚未排程的紀錄。儲存時間使用 UTC，匯入時驗證時間、順序及最後複習紀錄的一致性。
- 回報類型為「圖片識別」「公式或計算」「文字解釋」「其他」，保存 `original`、`correction`、`reason`、`case_id`，初始狀態「未處理」。`update_report()` 可標為「已確認」「已修正」「無法重現」或回到「未處理」，並保存選填的 `resolution`、`updated_at`。回報供人工整理，不自動訓練或更新模型。
- 匯入需驗證版本、欄位、狀態及大小，合併保留已有 ID，並回報重複與衝突數。損毀資料不得被後續儲存覆蓋。
- 檔案寫入保持暫存檔加原子替換，所有讀改寫流程保留路徑鎖。
- SVG 圖卡以文字與原生向量元件呈現題目、分類、反思、答案與預防提示。文字經 XML／HTML 跳脫並換行。HTML 圖卡可離線展開及列印。
- 資料放在工作階段暫存目錄，使用者透過 JSON 匯出與匯入延續複習。原始題圖與 API key 不寫入錯題備份。
- `export_json()` 保持純讀取，不為備份時間新增儲存欄位或改寫檔案；最後備份時間由介面或 Drive 備份流程管理。
- 不把本機私人課堂截圖放入公開素材。120 V rms、60 Hz 與兩個負載的示例採數據重述及重新繪圖，保留資料來源註記。

## 新增題型或介面區段

新增題型時依序完成以下工作。

1. 先定義理想模型、假設、`topic`、`params`、輸出鍵及單位。在 `samples.json` 加入明確標示的合成案例。
2. 在 `core.py` 實作驗算並加入題型分派。回傳沿用共用結果格式，所有輸入與輸出檢查有限值。
3. 若要新增候選錯因，列出可查證的證據與容易混淆的原因，保留證據不足的提示。
4. 同步更新題圖草稿規格、介面提示、答案項目及本文件，確保人工模式也能完成流程。
5. 加入已知答案、邊界值、錯誤單位、缺值，以及對應的候選錯因測試。既有模型需維持通過。

新增頁籤或頁面時，先指明輸入、狀態與輸出，沿用 `build_app()` 的工作階段隔離與現有元件。涉及題目修改時要清除舊結果。下載內容先完成文字跳脫與安全檔名，檔案路徑由伺服器建立。新區段另加一段 README 操作說明。

## 驗收與執行

```bash
python -m pip install -r requirements.txt
python -m pytest -q
python app.py
```

依 `requirements.txt` 的 Gradio 6 介面開發，`css` 與 `theme` 的傳入位置對照現有 `.launch()`。測試涵蓋數值、KCL、反例、錯誤輸入、儲存保全、匯入去重與輸出跳脫。模型回覆需另記錄使用者實際選用的模型 ID、呼叫結果及限制。

介面驗收至少走過人工範例、未確認草稿阻擋驗算、修改後重算、錯題狀態、JSON 匯出匯入、圖卡下載及回報保存。Colab 若建立 `share=True` 連結，要使用私人的 `auth` 帳密。只記錄實際執行過的驗收結果。

## 本版補充規則：第1～13章與本學期8～13章

課本對照見docs/TEXTBOOK_SCOPE.md、curriculum.py。一般圖片討論保留AI草稿狀態。第2/3級UI要求先有作答及題目確認，第3級API也在HTTP前檢查作答；第1/2級不直接給最終答案由提示規範約束，不能宣稱已完全阻止模型提前洩漏。

core新增second_order_rlc、phasor、ac_rlc、balanced_three_phase、coupled_inductors，精確params見forms.SPECS和tests/test_core_semester.py；沿用有限值與單位白名單。新增模型時同步表單、AI草稿規格、測試與教材範圍。

forms.py提供中文表單，learning.py只核對支援的數值與支路，不執行學生公式。真實錯誤計算過程由使用者之後提供，現階段不捏造定位成功率。AI候選原因須引用工具證據ID，顯示證據從原analysis取出。

回報可人工確認/修正/無法重現；重做結果為自評，排程不是成效證明。備份以明確設定的私人路徑、點擊保存/恢復為限；維持舊版version1兼容，不將學習紀錄、金鑰、PDF掃描頁放公開套件。

## FocusFlow學習循環（v0.4）

參考第八週真實交付物，保留任務、精神、環境及5～180分鐘輸入，以及初稿→時間檢查→審查→修訂的可見過程。`focusflow.py` 本版使用離線規則；不得描述為本次已呼叫Writer／Reviewer模型。原作與新增功能對照見`docs/FOCUSFLOW_DESIGN.md`。

- `make_plan()` 保留回想、練習、核對、反思及適用的休息，時間加總不能超出預算。通勤不安排紙筆／題圖操作，圖書館不要求出聲，疲累時拆短練習。
- `focus_ui.py` 在每個工作階段使用`SessionStore`，保存回想、實際作答、訂正及自評。選到期錯題時以原題章節、目標及ID為準，載入工具時清除舊答案及確認狀態。
- 計時採單調時鐘；暫停不計，計畫休息從活動時間扣除。計時器不測量注意力，提前結束須如實記錄。結束、足時或自評正確都不能自動變更掌握狀態。
- 完整備份由`study_bundle.py`整合。原StudyStore根格式不變；有學習紀錄時由完整備份增加選填`focusflow`物件。匯入先驗證兩部分，舊備份可直接讀取。只備份資料，不保存執行中的單調時鐘。
- 新增情境或排程規則需檢查最短5分鐘、最長180分鐘、疲累／通勤、計時暫停與資料匯入邊界，並同步Notebook、說明與測試。不要把合成示範紀錄冒稱真實學生使用結果。
