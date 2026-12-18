# 迴路城 × FocusFlow｜114504513 資電二 黃宣貿

[線上遊玩](https://mao0621.github.io/circuit-detective-focusflow/CircuitCity.html) · [影片（2 分 55 秒）](https://youtu.be/o3xdRKzy0WU) · [25 頁簡報 PDF](https://drive.google.com/file/d/1nQsNA-Bik9e2kg48kKZQlTMhSkXgC_LF/view?usp=sharing) · [Colab](https://colab.research.google.com/drive/1_OaxIjyzcP3xYI1fGeQifkNGDwBM4OgT) · [GitHub](https://github.com/mao0621/circuit-detective-focusflow)

我提出電路錯因整理、讀書排程與組隊學習的需求。Claude 和 ChatGPT（Codex）協助撰寫程式、測試及整理文件，Gemini 參與範例推導與反例討論。簡報第 5–7、22–24 頁附提示、回覆與採用理由。

## 測試與版本說明

影片約 2 分 44 秒的功能、單元及資料庫規則為 46、79、78 項。v1.3 原簡報另記 50、79、110 項，皆為歷史紀錄。

本次重測通過 pytest 175 項及 224 個子測試、圖書館 4,752 組排程。未重跑線上資料庫規則。

使用 requirements.txt 和 Node.js 24，在原始碼目錄執行以下命令。

- python -m pytest -q 檢查程式與題庫。這次指定電路、微積分和範例資料，避免誤讀 Firebase 檢舉類別。各科書架另有獨立測試。
- node library_check.cjs 核對排程、專注時間、重複領獎、快答加成、擊破獎勵、練習模式及家具碰撞。測試載入遊戲的快答公式，使用未裝備加成的角色。

以上驗證程式行為。尚未透過同學前後測確認學習效果。
