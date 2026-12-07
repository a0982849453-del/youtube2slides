"""投影片：每句字幕在中間點用 ffmpeg 截一張圖，一句一張，不跳過。"""

from __future__ import annotations

import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

from .subtitles import Line

def capture(video: Path, lines: list[Line], img_dir: Path, height: int, on_progress: Callable[[int], None]) -> None:
    img_dir.mkdir(parents=True, exist_ok=True)

    def shot(i: int) -> None:
        mid = (lines[i]["start"] + lines[i]["end"]) / 2
        subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-ss", f"{mid:.3f}", "-i", str(video), "-frames:v", "1",
             # JPEG 而非 WebP：瀏覽器列印成 PDF 時 JPEG 會原樣放入，WebP 會被轉成無損格式、PDF 大約 20 倍
             "-vf", f"scale=-2:{height}", "-q:v", "3", str(img_dir / f"{i:04d}.jpg")],
            check=True, capture_output=True,
        )

    with ThreadPoolExecutor(4) as pool:
        for n, _ in enumerate(pool.map(shot, range(len(lines))), 1):
            on_progress(n * 100 // len(lines))


def build(lines: list[Line]) -> list[dict[str, Any]]:
    """每句字幕各自一張投影片，用自己中間點的截圖（不合併，避免截圖和字幕對不上）。"""
    return [{"image": f"img/{i:04d}.jpg", "start": x["start"], "end": x["end"], "lines": [i]} for i, x in enumerate(lines)]
