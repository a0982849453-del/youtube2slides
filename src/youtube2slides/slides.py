"""投影片：每句字幕在中間點用 ffmpeg 截一張圖，畫面幾乎相同的就合併。"""

from __future__ import annotations

import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

from PIL import Image

from .subtitles import Line

SAME_SCENE = 6  # dHash 漢明距離 ≤ 這個值就視為同一個畫面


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


def dhash(path: Path) -> int:
    """縮成 9×8 灰階，每列相鄰像素比亮暗，得到 64 bit 的畫面指紋。"""
    px = Image.open(path).convert("L").resize((9, 8)).tobytes()
    bits = 0
    for row in range(8):
        for col in range(8):
            bits = bits << 1 | (px[row * 9 + col] > px[row * 9 + col + 1])
    return bits


def merge(lines: list[Line], img_dir: Path) -> list[dict[str, Any]]:
    """依序比對：和目前投影片的代表圖幾乎相同，就把字幕併進去並刪掉這張圖。"""
    slides: list[dict[str, Any]] = []
    ref = 0
    for i, line in enumerate(lines):
        img = img_dir / f"{i:04d}.jpg"
        h = dhash(img)
        if slides and (h ^ ref).bit_count() <= SAME_SCENE:
            slides[-1]["lines"].append(i)
            slides[-1]["end"] = line["end"]
            img.unlink()
        else:
            slides.append({"image": f"img/{img.name}", "start": line["start"], "end": line["end"], "lines": [i]})
            ref = h
    return slides
