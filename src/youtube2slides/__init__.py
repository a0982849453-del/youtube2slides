"""youtube2slides：把 YouTube 影片轉成「截圖 + 雙語字幕」的閱讀版本（本機網頁）。

流程：影片資訊與字幕（youtube.py）→ 斷句與翻譯（subtitles.py）→ 截圖與合併（slides.py），由 app.py 串起來。
"""

from __future__ import annotations

import shutil
import socket
import sys

HOST, PORT = "127.0.0.1", 8000


def main() -> int:
    # Windows 終端機預設編碼可能不是 UTF-8，先設好避免中文變亂碼
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
        except Exception:
            pass

    if not shutil.which("ffmpeg"):
        print("✗ 找不到 ffmpeg。請先安裝後重開終端機：winget install Gyan.FFmpeg（或 scoop install ffmpeg）", file=sys.stderr)
        return 1

    with socket.socket() as s:
        try:
            s.bind((HOST, PORT))
        except OSError:
            print(f"✗ {PORT} port 已被占用，可能已經有一個 youtube2slides 在執行。"
                  f"請直接開啟 http://{HOST}:{PORT}，或先關掉那個視窗再重新執行。", file=sys.stderr)
            return 1

    import uvicorn

    print(f"開啟瀏覽器前往 http://{HOST}:{PORT}")
    uvicorn.run("youtube2slides.app:app", host=HOST, port=PORT)
    return 0
