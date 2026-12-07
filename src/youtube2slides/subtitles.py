"""字幕：解析 YouTube json3、自動字幕重新斷句、Google 翻譯。"""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from typing import Any, TypedDict


class Line(TypedDict):
    start: float  # 秒
    end: float
    text: str


def parse(data: dict[str, Any], auto: bool, lang: str) -> list[Line]:
    events = [e for e in data.get("events", []) if e.get("segs") and not e.get("aAppend")]
    lines = _parse_auto(events, lang) if auto else _parse_manual(events)
    # 時間重疊時，把前一句的結束截到下一句開始
    for a, b in zip(lines, lines[1:]):
        a["end"] = min(a["end"], b["start"])
    return lines


def _parse_manual(events: list[dict[str, Any]]) -> list[Line]:
    lines: list[Line] = []
    for e in events:
        text = "".join(s.get("utf8", "") for s in e["segs"]).replace("\n", " ").strip()
        if text:
            start = e["tStartMs"] / 1000
            lines.append({"start": start, "end": start + e.get("dDurationMs", 0) / 1000, "text": text})
    return lines


def _parse_auto(events: list[dict[str, Any]], lang: str) -> list[Line]:
    """自動字幕的每個字都有時間：攤平成字串流，再依停頓或長度切句。
    停頓只在句子夠長時才切，否則講話稍一停頓就會切出「fibers in the」這種碎句。"""
    words: list[tuple[float, str]] = []
    last_end = 0.0
    for e in events:
        for s in e["segs"]:
            if w := s.get("utf8", "").strip():
                words.append(((e["tStartMs"] + s.get("tOffsetMs", 0)) / 1000, w))
        last_end = max(last_end, (e["tStartMs"] + e.get("dDurationMs", 0)) / 1000)

    cjk = lang.split("-")[0] in ("zh", "ja", "ko")
    limit, sep = (40, "") if cjk else (80, " ")
    lines: list[Line] = []
    buf: list[str] = []
    start = prev = 0.0
    for t, w in words:
        long_enough = len("".join(buf)) >= 15 if cjk else len(buf) >= 8
        if buf and ((t - prev > 0.8 and long_enough) or len(sep.join(buf)) >= limit):
            lines.append({"start": start, "end": t, "text": sep.join(buf)})
            buf = []
        if not buf:
            start = t
        buf.append(w)
        prev = t
    if buf:
        lines.append({"start": start, "end": max(last_end, prev), "text": sep.join(buf)})
    return lines


def normalize_lang(code: str) -> str:
    """把 YouTube 的語言代碼對到介面上的 zh-TW / zh-CN / en / ja / ko。"""
    c = code.lower()
    if c.startswith("zh"):
        return "zh-TW" if c in ("zh-tw", "zh-hant", "zh-hk") else "zh-CN"
    return c.split("-")[0]


def translate(texts: list[str], target: str) -> list[str]:
    """Google 翻譯免費端點：多句用換行串成一批（每批 ≤ 4000 字元），譯文依換行拆回來。"""
    out: list[str] = []
    batch: list[str] = []
    for t in texts + [""]:  # 最後的空字串用來送出最後一批
        if batch and (not t or sum(len(x) + 1 for x in batch) + len(t) > 4000):
            out += _translate_batch(batch, target)
            batch = []
        if t:
            batch.append(t.replace("\n", " "))
    return out


def _translate_batch(lines: list[str], target: str) -> list[str]:
    body = urllib.parse.urlencode({"client": "gtx", "sl": "auto", "tl": target, "dt": "t", "q": "\n".join(lines)})
    req = urllib.request.Request("https://translate.googleapis.com/translate_a/single", data=body.encode())
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.load(resp)
    result = "".join(part[0] for part in data[0]).split("\n")
    if len(result) != len(lines):
        raise RuntimeError(f"譯文句數對不上（原文 {len(lines)} 句，譯文 {len(result)} 句）")
    return [r.strip() for r in result]
