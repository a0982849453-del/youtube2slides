# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 專案現況

- 目前程式碼是 **CLI 版**：YouTube 字幕 → `claude -p` 整理大綱 → python-pptx 產生 .pptx（使用說明見 README.md）。
- **SPEC.md** 是已和使用者訪談定案的 **Web 版**規格（FastAPI + 原生 HTML/JS、yt-dlp + ffmpeg 截圖、雙語字幕），將取代 CLI 版。實作 Web 版時以 SPEC.md 為準，與它不同的做法要先問使用者。
- 舊檔案尚未進 git：移除 CLI 模組前先 commit 保存。
- ch09.md 是課程講義（本章的操作步驟），不是程式需求。

## 常用指令

```powershell
uv sync
uv run youtube2slides "https://www.youtube.com/watch?v=<id>"        # 完整流程，輸出到 output\<影片ID>\
uv run youtube2slides --outline "output\<影片ID>\outline.json"      # 不呼叫 Claude，只依 outline.json 重畫 pptx
```

目前沒有測試、lint 或 type checking 設定。

## CLI 版架構

三步管線，入口在 `src/youtube2slides/__init__.py:main`：

1. `transcript.py`：解析網址 → oEmbed 取標題（免金鑰）→ youtube-transcript-api 取字幕（人工優先，語言順序 `PREFERRED_LANGS`）→ `Video.timed_text()` 併成每 30 秒一段 `[mm:ss]` 文字。
2. `outline.py`：以子行程執行 `claude -p --output-format json --json-schema <SCHEMA> --tools ""`，prompt 由 stdin 傳入（避開 Windows 命令列長度限制），從回傳的 `structured_output` 取大綱。需要本機 `claude` 已登入；登入過期時錯誤為 `Failed to authenticate`。
3. `render.py`：`Deck` 依 slide `type` 分派到各版型函式畫成 16:9 投影片。

`outline.json` 是第 2、3 步之間的契約。新增投影片版型要同時改三處：`outline.py` 的 `SLIDE_TYPES`（給 Claude 的說明）與 `SCHEMA`（enum 與欄位），以及 `render.py` `Deck.build()` 的 `draw` 對照表加上新函式。

Windows 注意：主控台預設 cp950，`main()` 會把 stdout/stderr 改成 UTF-8；自己寫的 `uv run python -c` 印中文或特殊符號時也要處理編碼。

## 行為準則

### 1. 寫程式前先思考

- 實作前請務必釐清使用者需求，不要在不確定的狀況下進行開發。
- 對於需求如果有多種解決方法，請列出來讓使用者選擇。
- 如果有更簡單的方法，請直接指出來。必要時應該提出反對意見。
- 如果某件事不清楚，就暫停撰寫程式碼。說明困惑點，並向使用者提出問題。

### 2. 簡單優先

- 不加入任何未被要求的功能。
- 不要過度工程化或加入不必要的抽象層。
- 不要為不可能發生的情況寫錯誤處理。
- 請以 「精簡」 為標準。如果你寫了 200 行，但其實 50 行就能完成，就重寫。

### 3. 精確修改

- 請精確更動與需求直接相關的程式碼，不要順手改善旁邊的程式、註解或排版。
- 不要重構沒有錯誤的部分。
- 即使你有不同偏好，也要遵循現有風格。
- 如果你發現無關的程式碼，可以提出，但不要自行刪除。

### 4. 目標導向執行

把任務轉換成可驗證的目標：

「加入驗證」→「先寫出非法輸入的測試，再讓測試通過」
「修 bug」→「先寫出能重現問題的測試，再修到測試通過」
「重構 X」→「確認修改前後測試都通過」

對於多步驟任務，先給出簡短計畫：

1. [步驟] → 驗證：[檢查方式]
2. [步驟] → 驗證：[檢查方式]
3. [步驟] → 驗證：[檢查方式]

## 環境管理

- 使用 uv 管理 Python 環境
- 如果專案尚未建立虛擬環境，請使用 uv init 初始化環境
- 如果要執行 python 程式，使用 uv run 執行
