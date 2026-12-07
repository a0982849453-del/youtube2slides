"""yt-dlp：影片資訊、挑選原文字幕軌、下載字幕與影片。"""

from __future__ import annotations

import json
import re
import urllib.parse
from pathlib import Path
from typing import Any, Callable

import yt_dlp
from yt_dlp.utils import DownloadError

# 沒有影片語言資訊時，人工字幕的挑選順序
PREFERRED_LANGS = ["zh-TW", "zh-Hant", "zh-HK", "zh-CN", "zh-Hans", "zh", "en", "ja", "ko"]

_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")


class YouTubeError(RuntimeError):
    pass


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


def _ydl(opts: dict[str, Any] | None = None) -> yt_dlp.YoutubeDL:
    params: Any = {"quiet": True, "no_warnings": True, "noprogress": True, **(opts or {})}
    return yt_dlp.YoutubeDL(params)


def _friendly(e: Exception) -> YouTubeError:
    msg = str(e)
    if "not a bot" in msg:
        hint = "YouTube 要求驗證「不是機器人」，暫時擋下了下載。"
    elif "confirm your age" in msg:
        hint = "這是年齡限制影片，需要登入才能觀看，目前不支援。"
    elif "Private video" in msg:
        hint = "這是私人影片。"
    elif "unavailable" in msg.lower():
        hint = "影片無法觀看（可能已刪除或有地區限制）。"
    else:
        hint = "yt-dlp 下載失敗。"
    return YouTubeError(f"{hint}\n建議：執行 uv lock --upgrade-package yt-dlp && uv sync 更新 yt-dlp，或稍後再試。\n（{msg[:300]}）")


def get_info(video_id: str) -> dict[str, Any]:
    try:
        with _ydl({"skip_download": True}) as ydl:
            info: Any = ydl.extract_info(f"https://www.youtube.com/watch?v={video_id}", download=False)
    except DownloadError as e:
        raise _friendly(e) from e
    if info.get("is_live"):
        raise YouTubeError("不支援直播中的影片。")
    return info


def _json3_url(formats: list[dict[str, Any]]) -> str | None:
    return next((f["url"] for f in formats if f.get("ext") == "json3"), None)


def pick_track(info: dict[str, Any]) -> tuple[str, bool, str]:
    """挑原文字幕軌，回傳 (語言代碼, 是否為自動字幕, json3 網址)。"""
    manual = {k: v for k, v in (info.get("subtitles") or {}).items() if k != "live_chat"}
    audio_lang = info.get("language") or ""
    order = [k for k in manual if audio_lang and k.split("-")[0] == audio_lang.split("-")[0]]
    order += [k for k in PREFERRED_LANGS if k in manual] + list(manual)
    for lang in order:
        if url := _json3_url(manual[lang]):
            return lang, False, url

    # 自動字幕裡大多是翻譯軌（網址帶 tlang），原始語音辨識軌是 xx-orig 或不帶 tlang 的那一軌
    auto = info.get("automatic_captions") or {}
    for lang in sorted(auto, key=lambda k: not k.endswith("-orig")):
        url = _json3_url(auto[lang])
        if url and "tlang=" not in url:
            return lang.removesuffix("-orig"), True, url
    raise YouTubeError("這部影片沒有字幕（AI 語音辨識尚未支援）。")


def fetch_json(url: str) -> dict[str, Any]:
    try:
        with _ydl() as ydl:
            return json.loads(ydl.urlopen(url).read())
    except Exception as e:
        raise YouTubeError(f"字幕下載失敗：{e}") from e


def download_video(video_id: str, height: int, folder: Path, on_progress: Callable[[int], None]) -> Path:
    """只下載影像（不含音訊），優先 H.264。已下載過就直接回傳。"""
    done = [p for p in folder.glob("video.*") if p.suffix not in (".part", ".ytdl")]
    if done:
        return done[0]

    def hook(d: dict[str, Any]) -> None:
        total = d.get("total_bytes") or d.get("total_bytes_estimate")
        if d.get("status") == "downloading" and total:
            on_progress(int(d.get("downloaded_bytes", 0) * 100 / total))

    opts = {
        "format": f"bv*[height<={height}][vcodec^=avc1]/bv*[height<={height}]/b[height<={height}]",
        "outtmpl": str(folder / "video.%(ext)s"),
        "progress_hooks": [hook],
    }
    try:
        with _ydl(opts) as ydl:
            info: Any = ydl.extract_info(f"https://www.youtube.com/watch?v={video_id}", download=True)
    except DownloadError as e:
        raise _friendly(e) from e
    return Path(info["requested_downloads"][0]["filepath"])
