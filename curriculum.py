"""Original study guidance aligned with Alexander and Sadiku, 7th edition.

Chapter titles and printed-page ranges were checked against the user's local
ISBN 9781260226409 PDF. No textbook pages or exercise bank are distributed.
"""
from __future__ import annotations

from copy import deepcopy


TEXTBOOK = {"title": "Fundamentals of Electric Circuits", "edition": 7,
            "authors": "Charles K. Alexander / Matthew N. O. Sadiku",
            "isbn": "9781260226409", "checked": "2026-12-09"}


def _chapter(number, title, english_title, pages, concepts, goals, misconceptions, needs, hints):
    return {"number": number, "title": title, "english_title": english_title,
            "pages": pages, "focus": 8 <= number <= 13, "concepts": concepts,
            "goals": goals, "misconceptions": misconceptions, "needs": needs,
            "hints": dict(zip((1, 2, 3), hints))}


CHAPTERS = [
    _chapter(1, "基本概念", "Basic Concepts", "3–28",
        ["電荷與電流", "電壓與參考方向", "功率與能量", "被動符號慣例"],
        ["區分電流、電壓、功率的單位", "由參考方向判斷吸收或供應功率"],
        ["把電流方向當成已知正負號", "把功率 W 與能量 J 混用"],
        ["量測兩端與極性", "電流箭頭", "時間及單位"],
        ["先指出電流流入元件的哪一端，再判斷要採用哪個功率正負號。",
         "把已知量寫成數值與單位，依電流參考方向寫出 p 與 v、i 的關係。",
         "檢查所有元件的供應與吸收功率是否平衡，能量計算另核對時間單位。"]),
    _chapter(2, "基本定律", "Basic Laws", "29–78",
        ["歐姆定律", "KCL 與 KVL", "串並聯", "分壓與分流"],
        ["按節點連接辨認串並聯", "一致地列出支路電流與迴路電壓"],
        ["只看元件位置判斷並聯", "接負載仍使用空載分壓"],
        ["完整接線", "電阻與單位", "電源極性"],
        ["先標出節點，確認共用兩個節點的元件才是並聯。",
         "選定流出節點為正，逐條支路寫電壓差除以電阻，再列 KCL。",
         "將你的結果代回全部支路，檢查 KCL、KVL 及功率是否同時成立。"]),
    _chapter(3, "分析方法", "Methods of Analysis", "79–124",
        ["節點分析", "超節點", "網目分析", "超網目"],
        ["選參考節點並計算未知節點數", "處理理想電壓源或電流源造成的約束"],
        ["漏掉連至已知電壓的支路", "把超節點電壓約束漏掉"],
        ["接地", "支路兩端節點", "所有源方向"],
        ["先決定用節點或網目，列出未知量與獨立方程的數量。",
         "每列一個 KCL 就回看圖中的支路，遇到浮接電壓源另寫電壓約束。",
         "把解回代原方程，非零殘差先定位在哪個節點，再核對漏項與符號。"]),
    _chapter(4, "電路定理", "Circuit Theorems", "125–172",
        ["疊加", "源轉換", "戴維寧與諾頓", "最大功率傳輸"],
        ["求等效電路的端口量", "保留受控源並明確選擇測試源"],
        ["疊加時直接相加功率", "關掉受控源求等效電阻"],
        ["指定端口", "獨立與受控源", "負載條件"],
        ["先圈出觀察端口，想清楚要求的是開路電壓、短路電流或等效阻抗。",
         "求等效電阻時只關閉獨立源，若仍有受控源，考慮在端口加測試源。",
         "將等效電路接回原負載，比對端口電壓與電流，並核對適用條件。"]),
    _chapter(5, "運算放大器", "Operational Amplifiers", "173–212",
        ["理想運放", "負回授", "反相與非反相", "飽和"],
        ["辨認負回授與線性工作區", "由輸入端 KCL 推導增益"],
        ["所有情況都假設虛短", "忽略供電軌而接受超範圍輸出"],
        ["正負輸入端", "回授連接", "供應電壓"],
        ["先確認回授方向與供電，再判斷是否可以採用理想線性運放模型。",
         "在已確認負回授線性條件下，用輸入電流近零與兩端電壓相等列式。",
         "算出輸出後回查供電軌與回授假設，飽和時要重新檢討線性模型。"]),
    _chapter(6, "電容與電感", "Capacitors and Inductors", "213–250",
        ["元件微分關係", "初始儲能", "串並聯等效", "電壓電流連續性"],
        ["用 i=C dv/dt 與 v=L di/dt 判斷變化", "區分初始值與直流穩態"],
        ["把電容電壓或電感電流瞬間改掉", "所有時刻都把電容開路或電感短路"],
        ["初始電壓或電流", "C 與 L 的單位", "參考方向"],
        ["先辨識儲能變數是電容電壓或電感電流，寫清楚其初始條件。",
         "依元件方向寫微分關係，只有符合直流穩態時再採用開路或短路等效。",
         "核對切換前後連續性與儲能非負，並檢查導數與單位是否相符。"]),
    _chapter(7, "一階電路", "First-Order Circuits", "251–310",
        ["自然與步階響應", "時間常數", "初始值", "最終值"],
        ["求電容或電感看到的等效電阻", "由初始與最終值建立一階響應"],
        ["把一個時間常數當成充飽", "求等效電阻時忽略源處理"],
        ["開關切換前後", "初始儲能", "所求時刻"],
        ["先分別畫出切換前與切換後的電路，確認初始值與長時間後的值。",
         "求儲能元件看到的等效電阻，再寫出最終值加上衰減差值的形式。",
         "檢查 t=0 與 t→∞ 是否回到原條件，並檢查 τ 的單位為秒。"]),
    _chapter(8, "二階電路", "Second-Order Circuits", "311–366",
        ["初始與最終值", "串並聯 RLC", "阻尼分類", "步階響應"],
        ["由 α 與 ω₀ 區分三種阻尼", "利用兩個獨立初始條件求常數"],
        ["串聯與並聯的 α 公式混用", "只用一個初始條件決定兩個常數"],
        ["串聯或並聯拓樸", "vC(0−) 與 iL(0−)", "輸入與切換時刻"],
        ["先確認串並聯與儲能初始值，再比較阻尼係數與自然頻率。",
         "從切換後電路列二階方程，先分辨欠阻尼、臨界或過阻尼，再代入兩個初始條件。",
         "將你的解代回微分方程，核對 vC 與 iL 連續性、初始導數及最終值。"]),
    _chapter(9, "正弦波與相量", "Sinusoids and Phasors", "367–410",
        ["正弦參考", "相位", "相量", "阻抗與導納"],
        ["統一正弦或餘弦參考", "區分峰值、有效值與角頻率"],
        ["峰值相量與 rms 相量混用", "把 Hz 直接當成 rad/s"],
        ["振幅定義", "相位單位", "頻率或角頻率"],
        ["先把所有波形改成同一種餘弦參考，標清楚振幅使用峰值還是 rms。",
         "寫出 ω=2πf，再把元件換成 R、jωL 或 1/(jωC)，保持相量慣例一致。",
         "將相量轉回時域，檢查振幅倍率、相位正負與波形是否吻合原題。"]),
    _chapter(10, "正弦穩態分析", "Sinusoidal Steady-State Analysis", "411–454",
        ["交流節點與網目", "複數阻抗", "交流等效電路", "不同頻率疊加"],
        ["在同一頻率下列複數方程", "把相量解轉回時域並檢查支路"],
        ["把不同頻率相量直接相加", "將阻抗當成只有實部的電阻"],
        ["同一源頻率", "元件值與拓樸", "相量參考"],
        ["先確認所有源的頻率，畫出同頻率的阻抗等效電路。",
         "選節點或網目法列複數方程；不同頻率先各自求解，再回時域相加。",
         "用原複數方程回代解，並核對實部、虛部、相角與時域單位。"]),
    _chapter(11, "交流功率分析", "AC Power Analysis", "455–500",
        ["瞬時與平均功率", "rms", "複功率", "功率因數補償"],
        ["用 S=VI* 區分 P、Q 與 |S|", "由總 P、Q 推得總功率因數"],
        ["直接平均不同負載的功率因數", "複功率計算漏掉電流共軛"],
        ["有效值或峰值", "超前或落後", "單相或三相及頻率"],
        ["先區分題目要瞬時、平均、視在或無功功率，確認數值是否為有效值。",
         "每個負載先換成帶符號的 P 與 Q，再相加；補償題先決定要消去多少無功。",
         "檢查 P²+Q²=|S|²、pf=P/|S|，並確認補償只改變理想無功與供應電流。"]),
    _chapter(12, "三相電路", "Three-Phase Circuits", "501–552",
        ["平衡三相", "Y 與 Δ", "線量與相量", "三相功率"],
        ["依接法換算線電壓與相電壓", "明確區分平衡與不平衡條件"],
        ["Y 與 Δ 的 √3 倍率混用", "不平衡系統直接套平衡總功率式"],
        ["相序", "Y 或 Δ 接法", "線量或相量及中性線"],
        ["先確認系統是否平衡，再分清輸入是線電壓還是相電壓。",
         "依 Y 或 Δ 轉換為每相電路，求每相電流，再轉回題目所求的線電流。",
         "以每相功率乘三與 √3 倍線量功率式交叉檢查，核對相序與 30° 相移。"]),
    _chapter(13, "磁耦合電路", "Magnetically Coupled Circuits", "553–610",
        ["互感與點標記", "耦合係數", "儲能", "線性與理想變壓器"],
        ["由點標記與參考方向判斷互感項正負", "區分耦合電感與理想變壓器假設"],
        ["只看線圈畫向判斷互感正負", "忘記 k 與互感的物理限制"],
        ["同名端點標記", "電流與電壓方向", "L1、L2、M 或 k 與匝數比"],
        ["先標出兩線圈的點端與電流箭頭，判斷電流是否同時流入同名端。",
         "寫下自感與互感電壓項，保留方向符號；若題目指定理想變壓器，再使用匝數比約束。",
         "核對 M=k√(L1L2) 與 0≤k≤1，並以能量或理想功率平衡檢查符號與倍率。"]),
]


def get_chapter(chapter: int) -> dict:
    if isinstance(chapter, bool) or not isinstance(chapter, int) or not 1 <= chapter <= 13:
        raise ValueError("請選擇第 1～13 章。")
    return deepcopy(CHAPTERS[chapter - 1])


def chapter_choices(focus_first: bool = True) -> list[tuple[str, int]]:
    chapters = CHAPTERS[7:] + CHAPTERS[:7] if focus_first else CHAPTERS
    return [(f"第 {item['number']} 章　{item['title']}", item["number"]) for item in chapters]


def validate_tutoring_request(chapter: int, student_work: str, level: int) -> dict:
    selected = get_chapter(chapter)
    if isinstance(level, bool) or not isinstance(level, int) or level not in (1, 2, 3):
        raise ValueError("提示層級必須為 1、2 或 3。")
    if not isinstance(student_work, str) or len(student_work) > 6000:
        raise ValueError("解題過程請使用 6000 字以內文字。")
    if level == 3 and not student_work.strip():
        raise ValueError("請先寫下你的嘗試，再開啟第 3 級解說。")
    return selected


def offline_hint(chapter: int, level: int = 1, student_work: str = "") -> dict:
    selected = validate_tutoring_request(chapter, student_work, level)
    return {"question_summary": f"第 {chapter} 章　{selected['title']}的章節提示",
            "knowns": [], "unknowns": selected["needs"],
            "uncertainties": ["離線提示尚未讀取題圖，請自行核對本題條件。"],
            "hint": selected["hints"][level],
            "next_action": "請寫下這一步的列式與單位，再核對題目。",
            "concepts": selected["concepts"], "verification": "離線章節提示，尚未工具驗證"}
