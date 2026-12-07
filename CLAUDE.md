# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 專案現況

- Web 應用程式：貼 YouTube 網址 → 每句字幕截一張圖 → 「截圖 + 雙語字幕」閱讀頁。規格在 **SPEC.md**，與它不同的做法要先問使用者。
- 舊的 CLI 版（字幕 → `claude -p` → pptx）已移除，保存在 git 第一個 commit；README.md 與 `examples/` 仍是 CLI 版內容。
- ch09.md 是課程講義（本章的操作步驟），不是程式需求。

## 常用指令

```powershell
uv sync
uv run youtube2slides        # 啟動 http://127.0.0.1:8000，需要 ffmpeg 在 PATH
uv run pyright src           # type checking（完成條件之一）
```

沒有測試與 lint 設定。ffmpeg 由 winget 安裝（Gyan.FFmpeg），只寫在使用者 PATH；在安裝前就開著的行程看不到它，`.claude/launch.json` 因此先從登錄檔重新讀 PATH 再啟動。

## 架構

`app.py` 的 `run_job()` 在背景執行緒依序跑：`youtube.py`（yt-dlp 取資訊、挑原文字幕軌、下載純影像）→ `subtitles.py`（json3 解析、自動字幕依逐字時間重新斷句、Google 翻譯；選 AI 引擎時改用 `ai.py`，四家官方 SDK）→ `slides.py`（每句字幕中間點 ffmpeg 截 JPEG，一句一張不合併；不用 WebP：列印成 PDF 會膨脹約 20 倍）。工作狀態只存在記憶體，一次只跑一部。

快取靠 `data/{video_id}/` 下的檔案是否存在，每步產物存在就跳過：
- `info.json`、`lines.json`（原文）與畫質無關；`lines.json` 最後寫，它存在代表前面都完成
- `tr.{lang}.json`（`{engine, lines}`，lines 與 `lines.json` 逐句對應）與畫質無關；翻譯失敗不寫檔，下次送出只重試翻譯；送出的引擎或模型與 `engine` 不同也會重翻並覆蓋
- `{quality}/slides.json`（每句一張，存字幕索引）與語言無關；它存在代表截圖已完成，所以截圖與 `slides.json` 要一起重做
- 快取不會因程式修改而失效：改了 `subtitles.py` 的解析或斷句後，要刪掉該影片的 `info.json`、`lines.json`、`tr.*.json`、`*/slides.json`、`*/img`（`slides.json` 存的是字幕索引，句子一變就對不上）；改了截圖格式則刪 `*/slides.json` 與 `*/img`。影片檔可保留

`GET /api/slides/...` 每次把上面三者組合成閱讀頁要的 JSON，不另存檔。`GET /api/history`（首頁側邊欄）同樣直接掃描 `data/`，沒有另存紀錄檔。

已知限制：YouTube 字幕內建翻譯（`tlang`）在這台電腦一律回 429，所以改用 Google 翻譯端點；yt-dlp 會警告沒有 JS 執行環境（deno），目前不影響下載。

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
