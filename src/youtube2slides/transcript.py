"""第 1 步：從 YouTube 網址取得影片標題與字幕。"""

from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request
from dataclasses import dataclass

from youtube_transcript_api import YouTubeTranscriptApi
from youtube_transcript_api._errors import CouldNotRetrieveTranscript

# 字幕語言的優先順序：繁中 → 中文 → 英文
PREFERRED_LANGS = ["zh-TW", "zh-Hant", "zh-HK", "zh", "zh-Hans", "zh-CN", "en", "en-US", "en-GB"]

_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")


@dataclass
class Snippet:
    start: float  # 秒
    text: str


@dataclass
class Video:
    video_id: str
    url: str
    title: str
    channel: str
    language: str
    snippets: list[Snippet]

    def timed_text(self, block_seconds: int = 30) -> str:
        """把字幕併成每 ~30 秒一段，前面加上 [mm:ss]，讓 Claude 知道每句話的時間點。"""
        lines: list[str] = []
        buf: list[str] = []
        block_start = 0.0
        for s in self.snippets:
            if buf and s.start - block_start >= block_seconds:
                lines.append(f"[{fmt_time(block_start)}] {' '.join(buf)}")
                buf = []
            if not buf:
                block_start = s.start
            buf.append(s.text.replace("\n", " ").strip())
        if buf:
            lines.append(f"[{fmt_time(block_start)}] {' '.join(buf)}")
        return "\n".join(lines)


def fmt_time(seconds: float) -> str:
    seconds = int(seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def parse_time(stamp: str | None) -> int | None:
    """'03:12' 或 '1:03:12' → 秒數；格式不對就回傳 None。"""
    if not stamp:
        return None
    parts = stamp.strip().split(":")
    if not all(p.isdigit() for p in parts) or not 1 <= len(parts) <= 3:
        return None
    total = 0
    for p in parts:
        total = total * 60 + int(p)
    return total


def extract_video_id(url_or_id: str) -> str:
    """支援 watch?v=、youtu.be/、shorts/、embed/、live/ 與 11 碼影片 ID。"""
    text = url_or_id.strip()
    if _ID_RE.match(text):
        return text
    parsed = urllib.parse.urlparse(text if "://" in text else "https://" + text)
    host = (parsed.hostname or "").lower()
    if host.endswith("youtu.be"):
        candidate = parsed.path.lstrip("/").split("/")[0]
    elif "youtube" in host:
        qs = urllib.parse.parse_qs(parsed.query)
        if "v" in qs:
            candidate = qs["v"][0]
        else:
            parts = [p for p in parsed.path.split("/") if p]
            candidate = parts[1] if len(parts) >= 2 and parts[0] in {"shorts", "embed", "live", "v"} else ""
    else:
        candidate = ""
    if not _ID_RE.match(candidate):
        raise ValueError(f"看不出這是 YouTube 影片網址：{url_or_id}")
    return candidate


def fetch_metadata(video_id: str) -> tuple[str, str]:
    """用 YouTube 公開的 oEmbed 取得標題與頻道名稱（不需要 API 金鑰）。"""
    url = "https://www.youtube.com/oembed?format=json&url=" + urllib.parse.quote(
        f"https://www.youtube.com/watch?v={video_id}", safe=""
    )
    try:
        with urllib.request.urlopen(url, timeout=15) as resp:
            data = json.load(resp)
        return data.get("title", video_id), data.get("author_name", "")
    except Exception:
        return video_id, ""


def fetch_video(url_or_id: str) -> Video:
    video_id = extract_video_id(url_or_id)
    title, channel = fetch_metadata(video_id)
    api = YouTubeTranscriptApi()
    try:
        transcripts = list(api.list(video_id))
    except CouldNotRetrieveTranscript as e:
        raise RuntimeError(f"這部影片拿不到字幕（{type(e).__name__}）。請換一部有字幕的影片。") from e
    if not transcripts:
        raise RuntimeError("這部影片沒有任何字幕。請換一部有字幕的影片。")

    # 先找偏好語言的「人工字幕」，再找自動字幕，最後隨便拿第一個
    def rank(t) -> tuple[int, int]:
        lang = PREFERRED_LANGS.index(t.language_code) if t.language_code in PREFERRED_LANGS else len(PREFERRED_LANGS)
        return (lang, 1 if t.is_generated else 0)

    chosen = min(transcripts, key=rank)
    fetched = chosen.fetch()
    snippets = [Snippet(start=s.start, text=s.text) for s in fetched if s.text.strip()]
    return Video(
        video_id=video_id,
        url=f"https://www.youtube.com/watch?v={video_id}",
        title=title,
        channel=channel,
        language=chosen.language,
        snippets=snippets,
    )
