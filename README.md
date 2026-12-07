# CH9 youtube2slides：把 YouTube 影片變成簡報

貼上一個 YouTube 網址，自動產生一份 PowerPoint 重點簡報：

```
YouTube 網址
   │  ① transcript.py   抓影片標題與字幕（不需要 API 金鑰）
   ▼
transcript.txt（每 30 秒一段，附 [mm:ss] 時間）
   │  ② outline.py      交給 Claude（claude -p）整理成大綱
   ▼
outline.json（可以自己修改）
   │  ③ render.py       用 python-pptx 畫成投影片
   ▼
簡報.pptx
```

做出來的簡報包含：封面、章節目錄、章節頁、重點條列、流程步驟、左右比較、數字重點、金句，以及最後的「帶走重點」。
每張投影片左下角都有 **▶ 影片 mm:ss**，點下去會直接跳到影片的那個時間點；講者備忘稿也已經寫好放在備註欄。

範例：[examples/karpathy-llm-intro/](examples/karpathy-llm-intro/) 是 Andrej Karpathy〈Intro to Large Language Models〉做出來的 17 頁簡報。

---

## 事前準備

1. **uv**：管理 Python 環境（前幾章已經裝過）
2. **Claude Code**：終端機輸入 `claude` 能開啟，而且已經登入
3. **PowerPoint**（或任何能開 .pptx 的軟體）

## 使用方式

在 `CH9` 資料夾開啟終端機：

```powershell
uv sync
uv run youtube2slides "https://www.youtube.com/watch?v=zjkBMFhNj_g"
```

執行完會看到：

```
① 讀取影片字幕……
② 請 Claude 整理成約 12 張投影片的大綱（約需 1~3 分鐘）……
③ 產生 PowerPoint……
✓ 完成：C:\course\CH9\output\zjkBMFhNj_g\大型語言模型入門.pptx
```

`output\<影片ID>\` 資料夾裡會有三個檔案：

| 檔案 | 內容 |
|---|---|
| `transcript.txt` | 字幕（每 30 秒一段，附時間） |
| `outline.json` | Claude 整理好的大綱 |
| `*.pptx` | 簡報 |

### 常用選項

| 選項 | 說明 | 範例 |
|---|---|---|
| `-n` / `--slides` | 大約要幾張內容頁（預設 12） | `-n 8` |
| `--lang` | 簡報語言（預設 繁體中文） | `--lang English` |
| `--model` | 指定 Claude 模型 | `--model sonnet` |
| `-o` / `--out` | 輸出資料夾（預設 output） | `-o 我的簡報` |
| `--outline` | 不重新呼叫 Claude，直接用 outline.json 重畫 | 見下方 |

### 自己修改內容後重畫

Claude 整理的內容不滿意？直接用編輯器打開 `outline.json` 改文字、刪投影片、換順序，然後：

```powershell
uv run youtube2slides --outline "output\zjkBMFhNj_g\outline.json"
```

這一步不會呼叫 Claude，幾秒鐘就完成。（記得先關掉 PowerPoint 裡開著的同名簡報，否則無法覆寫。）

---

## outline.json 格式

```json
{
  "title": "簡報標題",
  "subtitle": "一句話說明",
  "slides": [
    { "type": "section", "title": "章節名稱", "timestamp": "00:00" },
    { "type": "bullets", "title": "…", "bullets": ["…", "…"], "timestamp": "01:32", "notes": "講者備忘稿" },
    { "type": "steps",   "title": "…", "steps": [{ "title": "…", "text": "…" }] },
    { "type": "compare", "title": "…", "left": { "heading": "…", "points": ["…"] }, "right": { "heading": "…", "points": ["…"] } },
    { "type": "stats",   "title": "…", "stats": [{ "value": "6,000", "label": "顆 GPU" }] },
    { "type": "quote",   "quote": "…", "speaker": "…" }
  ],
  "takeaways": ["重點一", "重點二"],
  "video": { "id": "…", "url": "…", "title": "…", "channel": "…" }
}
```

- 有 2 個以上 `section` 時會自動加上「今天的內容」目錄頁
- `timestamp` 寫 `mm:ss` 或 `h:mm:ss`，會變成可點擊的影片連結
- `notes` 會放進 PowerPoint 的備註欄

## 程式在哪裡

| 檔案 | 做什麼 | 想改什麼就看這裡 |
|---|---|---|
| [src/youtube2slides/transcript.py](src/youtube2slides/transcript.py) | 解析網址、抓標題與字幕 | 字幕語言優先順序 `PREFERRED_LANGS` |
| [src/youtube2slides/outline.py](src/youtube2slides/outline.py) | 組 prompt、呼叫 `claude -p` | 給 Claude 的規則 `build_prompt()` |
| [src/youtube2slides/render.py](src/youtube2slides/render.py) | 把大綱畫成投影片 | 配色與字型 `THEME`、各版型的函式 |
| [src/youtube2slides/\_\_init\_\_.py](src/youtube2slides/__init__.py) | 命令列入口 | 選項與輸出資料夾 |

## 常見問題

**✗ 這部影片拿不到字幕**
影片沒有字幕（連自動字幕都沒有）、是會員限定，或 YouTube 暫時擋了你的網路。換一部影片，或過一陣子再試。

**✗ Claude 回報錯誤：Failed to authenticate**
在終端機輸入 `claude`，用 `/login` 重新登入後再執行一次。

**✗ 找不到 claude 指令**
還沒安裝 Claude Code，或安裝後沒有重開終端機。

**簡報裡的字太小 / 被擠在一起**
程式會依字數自動縮小字級；內容太多時請到 `outline.json` 把句子改短，或拆成兩張投影片。

## 延伸練習

1. 改 `THEME`，換成你自己的配色
2. 在 `build_prompt()` 的規則裡加一條，例如「每張投影片都要附一個生活中的例子」
3. 新增一種版型（例如 `"timeline"` 時間軸）：在 `outline.py` 的 `SLIDE_TYPES` 和 `SCHEMA` 加上說明，再在 `render.py` 寫一個對應的函式
4. 把 `--lang English` 做出來的英文版和中文版比一比
