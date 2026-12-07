# YouTube2Slides 規格文件

把 YouTube 影片轉成「截圖 + 雙語字幕」的靜態閱讀版本，在本機瀏覽器使用。

## 1. 決策摘要（訪談結果）

| 項目 | 決定 |
|---|---|
| 既有 CLI（字幕 → Claude 大綱 → pptx） | 由本 Web 專案取代。動手前先 `git commit` 保存現狀，再移除 `outline.py`、`render.py`、`transcript.py` |
| 技術架構 | FastAPI + 原生 HTML/JS（無 Node 工具鏈），uv 管理環境 |
| 取得影片 | yt-dlp 下載「純影像」串流（不含音訊），本機 ffmpeg 截圖 |
| 截圖密度 | 每句字幕一張，不跳過。原訂「畫面幾乎相同就合併」，但被併掉的句子沒有自己的截圖，造成截圖與字幕時間對不上，已取消 |
| 截圖時間點 | 字幕時間的中間點 `(start + end) / 2` |
| 自動字幕 | 用 json3 格式取得逐字時間，去重並重新斷句 |
| 翻譯 | 預設 Google 翻譯免費端點（`translate.googleapis.com`），不需金鑰。原訂的 YouTube 內建翻譯（`tlang`）實測一律回 429，已改。也可選 AI 翻譯（OpenAI / Claude / Gemini / 本機 Ollama），見 4.4 |
| 翻譯顯示 | 雙語並列（原文在上、譯文在下），可切換隱藏任一種 |
| 語言選擇 | 原文字幕自動挑選；譯文語言由使用者選（zh-TW / zh-CN / en / ja / ko，預設 zh-TW） |
| 使用情境 | 本機單人使用，一次處理一部；已處理過直接讀快取 |
| 圖片格式 | JPEG（ffmpeg `-q:v 3`，約等於品質 80）。原訂 WebP，但瀏覽器列印時會把 WebP 轉成無損格式，PDF 變大約 20 倍，已改 |
| 閱讀版面 | 垂直捲動文章式 |
| 匯出 | PDF（瀏覽器列印 → 另存 PDF） |
| 檔案保留 | 保留下載的影片檔（之後換譯文語言不必重新下載） |
| 機器人檢查 | 不使用 cookie，失敗時顯示原因與建議 |
| 無字幕影片 | 顯示錯誤；AI 語音辨識留待第 9-4 節 |

## 2. 系統需求

- Python ≥ 3.12、uv
- ffmpeg（`scoop install ffmpeg`），伺服器啟動時檢查 `ffmpeg` 是否在 PATH，沒有就印出安裝指令並結束
- 套件：`fastapi`、`uvicorn`、`yt-dlp`
- 移除套件：`python-pptx`、`youtube-transcript-api`

## 3. 專案結構

```
src/youtube2slides/
  __init__.py      main()：檢查 ffmpeg 後啟動 uvicorn（http://127.0.0.1:8000）
  app.py           FastAPI 路由、背景工作狀態
  youtube.py       yt-dlp：影片資訊、字幕軌挑選、下載字幕 json3、下載影片
  subtitles.py     json3 解析、自動字幕斷句、Google 翻譯
  ai.py            AI 翻譯：OpenAI / Claude / Gemini / Ollama
  slides.py        ffmpeg 截圖、產生 slides.json
  static/
    index.html     首頁：輸入網址、選項、進度
    view.html      閱讀頁
    style.css      含列印樣式（JS 直接寫在兩個 HTML 裡）
data/                         （加入 .gitignore）
  {video_id}/
    info.json                 標題、時長、縮圖網址、頻道、上傳日期、原文語言
    lines.json                原文字幕 [{start, end, text}]
    tr.{lang}.json            譯文 {engine, lines}：engine 為 "google" 或 "{provider}:{model}"，lines 與 lines.json 逐句對應（舊版只存陣列，視為 google）
    {quality}/                360p / 480p / 720p / 1080p
      video.{ext}
      img/{index:04d}.jpg
      slides.json             分組結果 [{image, start, end, lines: [字幕索引]}]，與語言無關
```

`pyproject.toml` 的 `youtube2slides = "youtube2slides:main"` 保留，改成啟動網頁伺服器：`uv run youtube2slides`。

## 4. 處理流程

一個工作（job）由 `video_id + quality + target_lang` 決定。各步驟若產物已存在就跳過，因此換譯文語言只會重跑字幕與輸出，不會重新下載與截圖。

### 4.1 影片資訊

- `yt_dlp.YoutubeDL({"skip_download": True}).extract_info(url)` 取得 title、duration、thumbnail、channel、upload_date、`subtitles`（人工）、`automatic_captions`（自動）。
- 支援的網址：`watch?v=`、`youtu.be/`、`shorts/`、`embed/`、`live/`。直播中（`is_live`）的影片直接拒絕。

### 4.2 原文字幕挑選

依序：

1. 影片音訊語言（info 的 `language`）的人工字幕
2. 任一人工字幕（依 zh-TW、zh-CN、en、ja、ko 順序，再來是其他語言）
3. 自動字幕的原始語言軌（優先 `xx-orig`，其次 URL 不含 `tlang` 的那一軌）
4. 都沒有 → 錯誤「這部影片沒有字幕」

下載格式一律用 `fmt=json3`。

### 4.3 字幕處理（`subtitles.py`）

輸出統一格式：`[{start: 秒, end: 秒, text: str}]`。

- **人工字幕**：每個 event 一句，`text` 由 `segs[].utf8` 串起來；去掉只有換行的 event；`end = start + dDurationMs`。
- **自動字幕**（json3 有逐字 `tOffsetMs`）：
  1. 丟掉 `aAppend == 1` 與只含換行的 event（這就是 VTT 格式中「滾動重複」的來源，json3 本身不重複）。
  2. 把所有字攤平成 `(時間, 字)` 序列。
  3. 斷句：字與字的間隔 > 0.8 秒且這句已滿 8 個字（中日韓為 15 字），或累積長度超過 80 字元（中日韓為 40 字）就切一句。只看停頓會切出「fibers in the」這種 1~3 字的碎句（測試影片 184 句中有 77 句），翻譯也跟著錯。
  4. 每句 `end` 取下一句 `start`，最後一句取 event 結束時間。
- **重疊修正**：若某句 `end > 下一句 start`，把 `end` 截到下一句 `start`。

### 4.4 翻譯

- POST `translate.googleapis.com/translate_a/single?client=gtx`，多句以換行串成一批（每批 ≤ 4000 字元），譯文依換行拆回，與原文逐句對應，不需時間對齊；句數對不上就視為失敗。
- 目標語言與原文相同（zh-TW 對 zh-Hant 視為相同）就不翻譯。
- AI 翻譯（`ai.py`，用各家官方 SDK）：每批 50 句，以 JSON 陣列送出，用 JSON Schema 要求回傳 `{"translations": [...]}`，句數對不上重試一次、再錯就視為失敗。雲端四批並行，Ollama 一次一批。
  | 引擎 | 呼叫方式 | 預設模型 |
  |---|---|---|
  | `openai` | Responses API，`text.format` json_schema strict | `gpt-6.2-sol` |
  | `anthropic` | Messages API，`output_config.format` | `claude-haiku-5-5` |
  | `gemini` | Interactions API，`response_format`、`store=false` | `gemini-4-hydrogen` |
  | `ollama` | 本機 `/api/chat`，`format` 為 schema | 無，必須指定（`GET /api/ollama/models` 列出本機模型） |
- API Key 隨每次 `POST /api/jobs` 送來，只交給翻譯函式，不放進工作狀態、不寫檔；沒填時由 SDK 讀環境變數（`OPENAI_API_KEY` 等）。
- 每份譯文記下引擎與模型；送出時引擎或模型不同就重新翻譯並覆蓋（截圖不重做）。
- 翻譯失敗不中斷整個工作：slides 照樣產生，頁面提示「翻譯取得失敗」；因為沒有 `tr.{lang}.json`，重新送出同一網址只會重試翻譯這一步。

### 4.5 下載影片

- format：`bv*[height<={h}][vcodec^=avc1]/bv*[height<={h}]/b[height<={h}]`（優先 H.264，ffmpeg 解碼快；AV1 解碼較慢只作備案）。
- 用 yt-dlp `progress_hooks` 回報下載百分比。

### 4.6 截圖（`slides.py`）

1. 對每句字幕在中間點截一張：
   `ffmpeg -ss {mid} -i video -frames:v 1 -vf scale=-2:{h} -q:v 3 img/{i:04d}.jpg`
   `-ss` 放在 `-i` 前面以快速跳轉。用 4 個執行緒並行。
2. 每句字幕各自一張投影片，使用自己的截圖，輸出 `{quality}/slides.json`。`GET /api/slides` 再把分組、原文與譯文組成以下格式回傳：

```json
{
  "video": {"id": "...", "title": "...", "duration": 1234, "thumbnail": "...", "channel": "...", "upload_date": "20240101", "url": "..."},
  "quality": "720p",
  "target_lang": "en",
  "translated": true,
  "translated_by": "anthropic:claude-haiku-5-5",
  "translation_error": null,
  "slides": [
    {"image": "/data/{id}/720p/img/0001.jpg", "start": 4.0, "end": 36.2,
     "lines": [{"start": 4.0, "end": 7.1, "text": "原文", "translation": "譯文"}]}
  ]
}
```

## 5. API

| 方法 | 路徑 | 說明 |
|---|---|---|
| GET | `/` | 首頁 |
| GET | `/view/{video_id}/{quality}/{lang}` | 閱讀頁（讀取下方 JSON） |
| POST | `/api/jobs` | body `{url, quality, target_lang, engine?, model?, api_key?}`，engine 預設 `google`。已有快取 → 回 `{job_id, status:"done"}`；已有工作在跑 → 409；Ollama 沒指定模型 → 400 |
| GET | `/api/jobs/{job_id}` | `{status: queued/running/done/error, step, progress: 0~100, message, result_url}` |
| GET | `/api/slides/{video_id}/{quality}/{lang}` | 回傳 slides JSON |
| GET | `/api/ollama/models` | 本機 Ollama 已下載的模型名稱；連不到 Ollama → 503 |
| GET | `/api/history` | 處理紀錄：掃描 `data/`，每部影片一筆（id、標題、時長、縮圖、可開啟的畫質 × 語言組合），最近處理的在前 |
| GET | `/data/...` | 靜態檔（截圖） |

工作狀態存在記憶體中的 dict，以 `threading.Thread` 執行；伺服器重啟後進行中的工作就消失，已完成的靠檔案快取仍可讀取。

`step` 依序為：`info` → `subtitles` → `translate` → `download` → `capture` → `done`。

## 6. 前端

### 首頁（index.html）

- 網址輸入框、畫質下拉（360p / 480p / **720p** 預設 / 1080p）、譯文語言下拉（**zh-TW** 預設 / zh-CN / en / ja / ko）、「開始」按鈕。
- 翻譯引擎下拉（**Google 翻譯** 預設 / OpenAI / Claude / Gemini / 本機 Ollama）。選 AI 引擎才顯示「模型」（可自填，附建議清單，留空用預設）與「API Key」（密碼欄）；Ollama 不顯示 Key，模型清單由 `/api/ollama/models` 取得並預選第一個，連不到時顯示提示、模型必填。隱藏的欄位同時 disabled，不會送出。
- 引擎、各引擎的模型與 Key 存在瀏覽器 localStorage（`y2s.engine`、`y2s.model.{engine}`、`y2s.key.{engine}`），下次開啟自動帶入。
- 送出後每秒輪詢 `/api/jobs/{id}`，顯示目前步驟與進度條（AI 翻譯也顯示百分比）；完成自動跳到閱讀頁；失敗顯示錯誤訊息與建議。工作完成但翻譯失敗（例如 API Key 錯誤）時不自動跳轉，留在首頁顯示原因與「仍然開啟閱讀頁（只有原文）」連結。
- 左側邊欄「處理紀錄」：每部影片一筆，顯示縮圖、標題、時長，以及各組合的小標籤（例如「720p · English」），點標籤開啟閱讀頁。不提供刪除。窄螢幕（≤ 800px）時移到表單下方。

### 閱讀頁（view.html）

- 頁首：縮圖、標題、頻道、時長、上傳日期、原文/譯文語言與翻譯來源（「Google 翻譯」或模型名稱）。
- 工具列：「原文 / 譯文 / 雙語」切換、「匯出 PDF」按鈕（呼叫 `window.print()`）。
- 內容：每張投影片一個區塊 —— 截圖（`loading="lazy"`）、右上角時間戳 `mm:ss`（連到 `https://youtu.be/{id}?t={秒}`，另開分頁）、下方逐句字幕（原文在上、譯文較淡色在下）。
- 列印樣式：隱藏工具列與按鈕、每個區塊 `break-inside: avoid`、圖片寬度 100%、白底黑字。

## 7. 錯誤處理

只處理實際會發生的情況，訊息用繁體中文：

| 情況 | 訊息重點 |
|---|---|
| 網址不是 YouTube 影片 | 「看不出這是 YouTube 影片網址」 |
| yt-dlp 出現 `Sign in to confirm` / 年齡限制 / 私人影片 | 說明原因；建議 `uv lock --upgrade-package yt-dlp` 更新後重試，或稍後再試 |
| 沒有任何字幕 | 「這部影片沒有字幕」（語音辨識待第 9-4 節） |
| 直播中 | 「不支援直播中的影片」 |
| 翻譯取得失敗 | 不中斷，見 4.4 |
| ffmpeg 未安裝 | 啟動時檢查，見第 2 節 |

## 8. 已知難點與風險

- **硬碟用量**：保留影片檔，1 小時 1080p 純影像約 1~2 GB。`data/` 需要時可手動刪除。
- **處理時間**：1 小時影片約 1000 句字幕 → 1000 次 ffmpeg，以 4 執行緒預估 2~5 分鐘（另加下載時間）。
- **yt-dlp 會隨 YouTube 改版失效**：這是最常見的故障原因，錯誤訊息要引導更新。
- **翻譯端點非官方**：Google 可能限流或改版，影響範圍限定在譯文；第 9-4 節改用 AI 翻譯。
- **yt-dlp 警告沒有 JavaScript 執行環境**：目前仍能取得各畫質格式；若之後格式變少或下載失敗，安裝 deno 即可。
- **投影片數量**：每句一張，1 小時影片約 1000 張；畫面靜止的影片會有很多張相似的截圖。

## 9. 不在本版範圍

AI 語音辨識字幕（第 9-4 節）；多工作佇列、登入、部署、HTML / Markdown 匯出。

## 10. 實作計畫與驗證

1. 保存舊 CLI（git commit）、移除舊模組與套件、加入新套件 → 驗證：`uv sync` 成功、`uv run python -c "import yt_dlp, fastapi"` 成功
2. `youtube.py` + `subtitles.py` → 驗證：對 `I40S5yBmaiw`（人工字幕）與 `9prXuVwptQ0`（自動字幕）印出前 20 句，自動字幕沒有重複文字，譯文對到正確句子
3. `slides.py` → 驗證：對短影片產生 `img/*.jpg` 與 `slides.json`，張數等於字幕句數，抽看幾張截圖與字幕內容相符
4. `app.py` API → 驗證：用 curl 走完 POST → 輪詢 → GET slides；第二次 POST 同參數立即回 `done`；處理中再 POST 得到 409
5. 前端 → 驗證：Playwright 開首頁、送出網址、等待完成、閱讀頁有圖與雙語字幕、切換按鈕有效、列印預覽版面正常
6. 完成條件：後端所有 API 端點可正常回應，且 Python type checking（pyright）通過
