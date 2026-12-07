"""youtube2slides：貼上 YouTube 網址，產生一份 PowerPoint 重點簡報。

流程：字幕（transcript.py）→ Claude 整理大綱（outline.py）→ 畫成 .pptx（render.py）
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from .outline import ClaudeError, make_outline
from .render import render
from .transcript import fetch_video


def safe_filename(name: str) -> str:
    name = re.sub(r'[\\/:*?"<>|\r\n]+', " ", name).strip()
    return name[:60] or "slides"


def main(argv: list[str] | None = None) -> int:
    # Windows 終端機預設編碼可能不是 UTF-8，先設好避免中文變亂碼
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass

    ap = argparse.ArgumentParser(
        prog="youtube2slides",
        description="把 YouTube 影片變成 PowerPoint 重點簡報",
    )
    ap.add_argument("url", nargs="?", help="YouTube 影片網址或 11 碼影片 ID")
    ap.add_argument("-n", "--slides", type=int, default=12, help="大約要幾張內容頁（預設 12）")
    ap.add_argument("--lang", default="繁體中文", help="簡報語言（預設 繁體中文）")
    ap.add_argument("--model", help="指定 Claude 模型，例如 sonnet、opus")
    ap.add_argument("-o", "--out", default="output", help="輸出資料夾（預設 output）")
    ap.add_argument("--outline", help="跳過字幕與 Claude，直接用現有的 outline.json 重畫投影片")
    args = ap.parse_args(argv)

    if not args.url and not args.outline:
        ap.print_help()
        return 1

    try:
        if args.outline:
            outline_path = Path(args.outline)
            outline = json.loads(outline_path.read_text(encoding="utf-8"))
            folder = outline_path.parent
        else:
            print("① 讀取影片字幕……")
            video = fetch_video(args.url)
            print(f"   《{video.title}》 字幕：{video.language}，共 {len(video.snippets)} 句")
            folder = Path(args.out) / video.video_id
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "transcript.txt").write_text(video.timed_text(), encoding="utf-8")

            print(f"② 請 Claude 整理成約 {args.slides} 張投影片的大綱（約需 1~3 分鐘）……")
            outline = make_outline(video, n_slides=args.slides, lang=args.lang, model=args.model)
            outline_path = folder / "outline.json"
            outline_path.write_text(json.dumps(outline, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"   大綱已存到 {outline_path}")

        print("③ 產生 PowerPoint……")
        out = render(outline, folder / f"{safe_filename(outline.get('title', 'slides'))}.pptx")
    except (ValueError, RuntimeError, ClaudeError) as e:
        print(f"\n✗ {e}", file=sys.stderr)
        return 1
    except PermissionError as e:
        print(f"\n✗ 無法寫入檔案，是不是 PowerPoint 還開著同名簡報？（{e.filename}）", file=sys.stderr)
        return 1

    print(f"\n✓ 完成：{out.resolve()}")
    print("  想修改內容？編輯 outline.json 後執行：")
    print(f'  uv run youtube2slides --outline "{outline_path}"')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
