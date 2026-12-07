"""FastAPI：網頁、建立處理工作、查進度、取投影片資料。"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any, Literal, get_args

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import slides, subtitles, youtube

DATA = Path("data").resolve()
DATA.mkdir(exist_ok=True)
STATIC = Path(__file__).parent / "static"
HEIGHTS = {"360p": 360, "480p": 480, "720p": 720, "1080p": 1080}

Quality = Literal["360p", "480p", "720p", "1080p"]
Lang = Literal["zh-TW", "zh-CN", "en", "ja", "ko"]

app = FastAPI()
app.mount("/static", StaticFiles(directory=STATIC), name="static")
app.mount("/data", StaticFiles(directory=DATA), name="data")

# 工作狀態只放在記憶體：伺服器重啟就消失，已完成的結果靠 data/ 裡的檔案
jobs: dict[str, dict[str, Any]] = {}
lock = threading.Lock()


class JobIn(BaseModel):
    url: str
    quality: Quality = "720p"
    target_lang: Lang = "zh-TW"


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def needs_translation(vid: str, lang: str) -> bool:
    return subtitles.normalize_lang(read_json(DATA / vid / "info.json")["source_lang"]) != lang


def is_done(vid: str, quality: str, lang: str) -> bool:
    folder = DATA / vid
    if not (folder / quality / "slides.json").exists():
        return False
    return not needs_translation(vid, lang) or (folder / f"tr.{lang}.json").exists()


def run_job(job: dict[str, Any], vid: str, quality: str, lang: str) -> None:
    """每一步的產物已存在就跳過：換譯文語言不重新下載，換畫質不重抓字幕。"""
    folder, qdir = DATA / vid, DATA / vid / quality

    def progress(p: int) -> None:
        job["progress"] = p

    try:
        if not (folder / "lines.json").exists():
            job.update(step="info")
            info = youtube.get_info(vid)
            src_lang, auto, url = youtube.pick_track(info)
            job.update(step="subtitles")
            parsed = subtitles.parse(youtube.fetch_json(url), auto, src_lang)
            write_json(folder / "info.json", {
                "id": vid, "url": f"https://www.youtube.com/watch?v={vid}", "title": info.get("title"),
                "channel": info.get("channel"), "duration": info.get("duration"), "thumbnail": info.get("thumbnail"),
                "upload_date": info.get("upload_date"), "source_lang": src_lang, "auto_captions": auto,
            })
            write_json(folder / "lines.json", parsed)  # 最後寫：它存在代表 info.json 也已寫好
        lines: list[subtitles.Line] = read_json(folder / "lines.json")

        if needs_translation(vid, lang) and not (folder / f"tr.{lang}.json").exists():
            job.update(step="translate")
            try:
                write_json(folder / f"tr.{lang}.json", subtitles.translate([x["text"] for x in lines], lang))
            except Exception as e:  # 翻譯失敗不中斷，閱讀頁會顯示原文並提示
                job["message"] = f"翻譯取得失敗：{e}"

        if not (qdir / "slides.json").exists():
            job.update(step="download", progress=0)
            video = youtube.download_video(vid, HEIGHTS[quality], qdir, progress)
            job.update(step="capture", progress=0)
            slides.capture(video, lines, qdir / "img", HEIGHTS[quality], progress)
            write_json(qdir / "slides.json", slides.build(lines))

        job.update(status="done", step="done", progress=100)
    except Exception as e:
        job.update(status="error", message=str(e))


@app.post("/api/jobs")
def create_job(body: JobIn) -> dict[str, Any]:
    try:
        vid = youtube.extract_video_id(body.url)
    except ValueError as e:
        raise HTTPException(400, str(e))
    job_id = f"{vid}_{body.quality}_{body.target_lang}"
    result_url = f"/view/{vid}/{body.quality}/{body.target_lang}"
    with lock:
        if job_id in jobs and jobs[job_id]["status"] == "running":
            return {"job_id": job_id, **jobs[job_id]}
        if any(j["status"] == "running" for j in jobs.values()):
            raise HTTPException(409, "已經有一部影片在處理中，請等它完成再送出。")
        if is_done(vid, body.quality, body.target_lang):
            jobs[job_id] = {"status": "done", "step": "done", "progress": 100, "message": "", "result_url": result_url}
        else:
            jobs[job_id] = {"status": "running", "step": "info", "progress": 0, "message": "", "result_url": result_url}
            threading.Thread(target=run_job, args=(jobs[job_id], vid, body.quality, body.target_lang), daemon=True).start()
    return {"job_id": job_id, **jobs[job_id]}


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str) -> dict[str, Any]:
    if job_id not in jobs:
        raise HTTPException(404, "找不到這個工作（伺服器可能重新啟動過），請重新送出。")
    return {"job_id": job_id, **jobs[job_id]}


@app.get("/api/slides/{vid}/{quality}/{lang}")
def get_slides(vid: str, quality: Quality, lang: Lang) -> dict[str, Any]:
    folder = DATA / vid
    if not (folder / quality / "slides.json").exists():
        raise HTTPException(404, "這部影片還沒有用這個畫質處理過。")
    lines: list[subtitles.Line] = read_json(folder / "lines.json")
    tr_path = folder / f"tr.{lang}.json"
    translate = needs_translation(vid, lang)
    tr: list[str] | None = read_json(tr_path) if translate and tr_path.exists() else None
    return {
        "video": read_json(folder / "info.json"),
        "quality": quality,
        "target_lang": lang,
        "translated": tr is not None,
        "translation_error": "翻譯取得失敗，可回首頁重新送出同一網址重試。" if translate and tr is None else None,
        "slides": [
            {**g, "image": f"/data/{vid}/{quality}/{g['image']}",
             "lines": [{**lines[i], "translation": tr[i] if tr else ""} for i in g["lines"]]}
            for g in read_json(folder / quality / "slides.json")
        ],
    }


@app.get("/api/history")
def get_history() -> list[dict[str, Any]]:
    """處理過的影片：直接掃 data/，每部影片一筆，列出可開啟的畫質 × 語言組合，最近處理的在前。"""
    videos = []
    for info_path in DATA.glob("*/info.json"):
        folder = info_path.parent
        qualities = [q for q in HEIGHTS if (folder / q / "slides.json").exists()]
        if not qualities:
            continue
        info = read_json(info_path)
        langs = [x for x in get_args(Lang) if (folder / f"tr.{x}.json").exists() or not needs_translation(folder.name, x)]
        files = [folder / q / "slides.json" for q in qualities] + list(folder.glob("tr.*.json"))
        videos.append({
            "id": folder.name, "title": info.get("title"), "duration": info.get("duration"), "thumbnail": info.get("thumbnail"),
            "updated": max(f.stat().st_mtime for f in files),
            "items": [{"quality": q, "lang": x, "url": f"/view/{folder.name}/{q}/{x}"} for q in qualities for x in langs],
        })
    return sorted(videos, key=lambda v: v["updated"], reverse=True)


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


@app.get("/view/{vid}/{quality}/{lang}")
def view(vid: str, quality: str, lang: str) -> FileResponse:
    return FileResponse(STATIC / "view.html")
