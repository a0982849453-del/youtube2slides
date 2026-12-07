"""第 2 步：把字幕交給 Claude（claude -p），整理成投影片大綱 JSON。"""

from __future__ import annotations

import json
import shutil
import subprocess

from .transcript import Video

# 每張投影片的版型。Claude 只能從這幾種裡挑，程式才知道怎麼畫。
SLIDE_TYPES = """\
- "section"：章節分隔頁。欄位：title
- "bullets"：重點條列。欄位：title、bullets（3~5 點，每點 ≤ 40 字）
- "steps"：流程／步驟。欄位：title、steps（3~5 個 {title ≤ 8 字, text ≤ 30 字}）
- "compare"：左右比較。欄位：title、left / right（各為 {heading ≤ 10 字, points: 2~4 點，每點 ≤ 25 字}）
- "stats"：數字重點。欄位：title、stats（2~4 個 {value ≤ 8 字元, label ≤ 20 字}）——只能用影片裡真的講到的數字
- "quote"：金句。欄位：quote（≤ 60 字）、speaker
所有內容頁（section 以外）都要有：
- timestamp：這段內容在影片中開始的時間，照字幕的 [mm:ss] 填
- notes：講者備忘稿，用 2~4 句話說明這張投影片要講什麼（≤ 150 字）"""

SCHEMA = {
    "type": "object",
    "required": ["title", "subtitle", "slides", "takeaways"],
    "properties": {
        "title": {"type": "string"},
        "subtitle": {"type": "string"},
        "slides": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["type", "title"],
                "properties": {
                    "type": {"enum": ["section", "bullets", "steps", "compare", "stats", "quote"]},
                    "title": {"type": "string"},
                    "timestamp": {"type": "string"},
                    "notes": {"type": "string"},
                    "bullets": {"type": "array", "items": {"type": "string"}},
                    "steps": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {"title": {"type": "string"}, "text": {"type": "string"}},
                        },
                    },
                    "left": {"type": "object"},
                    "right": {"type": "object"},
                    "stats": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {"value": {"type": "string"}, "label": {"type": "string"}},
                        },
                    },
                    "quote": {"type": "string"},
                    "speaker": {"type": "string"},
                },
            },
        },
        "takeaways": {"type": "array", "items": {"type": "string"}},
    },
}


def build_prompt(video: Video, n_slides: int, lang: str) -> str:
    return f"""你是一位擅長把影片內容整理成簡報的老師。請根據下面的 YouTube 影片字幕，做出一份約 {n_slides} 張內容頁的簡報大綱。

影片標題：{video.title}
頻道：{video.channel}
字幕語言：{video.language}

規則：
1. 簡報文字一律使用「{lang}」，即使字幕是其他語言也要翻譯。
2. title：簡報標題（≤ 20 字）；subtitle：一句話說明這部影片在講什麼（≤ 30 字）。
3. slides：依影片順序排列。內容較長時用 2~4 個 "section" 分章。版型要有變化，不要全部都是 bullets。
4. 每張投影片只講一個重點，標題 ≤ 18 字、不要加句號。
5. 只寫影片裡真的有講的內容，不要自己補充或編造數字。
6. takeaways：3~5 點「看完這部影片要帶走的重點」，每點 ≤ 30 字。

可用的投影片版型：
{SLIDE_TYPES}

只輸出 JSON，不要有任何說明文字。

===== 字幕開始 =====
{video.timed_text()}
===== 字幕結束 =====
"""


class ClaudeError(RuntimeError):
    pass


def _parse_json_text(text: str) -> dict:
    """從 Claude 的文字回覆中取出 JSON（容忍前後多了 ```json 等文字）。"""
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ClaudeError("Claude 的回覆裡找不到 JSON：\n" + text[:500])
    return json.loads(text[start : end + 1])


def ask_claude(prompt: str, model: str | None = None, timeout: int = 600) -> dict:
    exe = shutil.which("claude")
    if not exe:
        raise ClaudeError("找不到 claude 指令。請先安裝 Claude Code，並在終端機執行一次 claude 完成登入。")
    cmd = [
        exe, "-p",
        "--output-format", "json",
        "--json-schema", json.dumps(SCHEMA),
        "--tools", "",                 # 只要它寫大綱，不需要讀檔或上網
        "--no-session-persistence",
    ]
    if model:
        cmd += ["--model", model]
    # 字幕很長，用 stdin 傳進去（Windows 命令列長度有上限）
    proc = subprocess.run(
        cmd, input=prompt, capture_output=True, text=True, encoding="utf-8", timeout=timeout
    )
    try:
        envelope = json.loads(proc.stdout)
    except json.JSONDecodeError:
        raise ClaudeError(f"claude 沒有回傳 JSON（exit {proc.returncode}）：\n{proc.stdout[:500]}{proc.stderr[:500]}")

    if envelope.get("is_error"):
        msg = str(envelope.get("result", ""))
        if "authenticate" in msg.lower() or "login" in msg.lower():
            msg += "\n→ 請在終端機執行 claude，用 /login 重新登入後再試一次。"
        raise ClaudeError("Claude 回報錯誤：" + msg)

    if isinstance(envelope.get("structured_output"), dict):
        return envelope["structured_output"]
    return _parse_json_text(str(envelope.get("result", "")))


def make_outline(video: Video, n_slides: int = 12, lang: str = "繁體中文", model: str | None = None) -> dict:
    outline = ask_claude(build_prompt(video, n_slides, lang), model=model)
    # 把影片資訊一起存進大綱，之後只用 outline.json 也能重畫投影片
    outline["video"] = {"id": video.video_id, "url": video.url, "title": video.title, "channel": video.channel}
    return outline
