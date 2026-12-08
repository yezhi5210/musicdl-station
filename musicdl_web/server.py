# -*- coding: utf-8 -*-
"""musicdl Web 服务后端。

复用 musicdl_gui.core 的搜索、歌词、下载、解析能力，对外提供 JSON 接口和
音频代理流，供手机浏览器访问。直链与请求头只保存在服务端会话里，不下发到前端。

启动：uvicorn musicdl_web.server:app --host 0.0.0.0 --port 8000
"""
import json as jsonlib
import queue
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import quote

import requests
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from musicdl_gui import core

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15"

app = FastAPI(title="MusicDL Web", docs_url="/docs", redoc_url=None)

# ---------------------------------------------------------------- 会话缓存
_SESSIONS: dict[str, dict] = {}
_SESS_LOCK = threading.Lock()
_SESS_TTL = 30 * 60  # 秒


def _gc_sessions() -> None:
    now = time.time()
    for key in [k for k, v in _SESSIONS.items() if now - v["created"] > _SESS_TTL]:
        _SESSIONS.pop(key, None)


def _new_session(songs: list[dict]) -> str:
    sid = uuid.uuid4().hex
    with _SESS_LOCK:
        _gc_sessions()
        _SESSIONS[sid] = {"songs": songs, "created": time.time()}
    return sid


def _get_song(sid: str, idx: int) -> dict:
    with _SESS_LOCK:
        sess = _SESSIONS.get(sid)
    if not sess:
        raise HTTPException(404, "会话已过期，请重新搜索")
    songs = sess["songs"]
    if not (0 <= idx < len(songs)):
        raise HTTPException(404, "条目不存在")
    return songs[idx]


def _public_song(song: dict) -> dict:
    """下发给前端的字段，直链与请求头只留在服务端会话里。"""
    return {k: v for k, v in song.items() if k not in ("dl_headers", "download_url")}


# ---------------------------------------------------------------- 配置与音源
@app.get("/api/config")
def get_config():
    settings = core.load_settings()
    catalog = core.load_source_catalog()["sources"]
    checked = set(settings["sources"])
    return {
        "size_per_source": settings["size_per_source"],
        "download_dir": settings["download_dir"],
        "sources": [{**item, "checked": item["musicdl"] in checked} for item in catalog],
    }


@app.post("/api/config")
def save_config(payload: dict):
    settings = core.load_settings()
    if isinstance(payload.get("sources"), list):
        settings["sources"] = [s for s in payload["sources"] if isinstance(s, str)]
    if payload.get("size_per_source") is not None:
        try:
            settings["size_per_source"] = max(1, min(50, int(payload["size_per_source"])))
        except (TypeError, ValueError):
            pass
    core.save_settings(settings)
    return {"ok": True, "sources": settings["sources"]}


@app.post("/api/sources/import")
def import_sources(payload: dict):
    """导入外部音源清单 JSON，与内置清单去重合并并持久化。"""
    items, skipped = core.import_sources_from_data(payload)
    if not items:
        raise HTTPException(400, "清单里没有可识别的音源条目")
    merged = core.add_custom_sources(items)
    settings = core.load_settings()
    checked = set(settings["sources"])
    return {
        "ok": True,
        "imported": len(items),
        "skipped": len(skipped),
        "sources": [{**item, "checked": item["musicdl"] in checked} for item in merged],
    }


# ---------------------------------------------------------------- 搜索
@app.get("/api/search/stream")
def search_stream(request: Request, keyword: str = Query(..., min_length=1),
                  size: int = Query(6, ge=1, le=50)):
    """逐源推送搜索结果（SSE）：哪个源先返回就先推哪批，全部完成后下发 sid。"""
    keyword = keyword.strip()
    if not keyword:
        raise HTTPException(400, "关键词为空")
    settings = core.load_settings()
    sources = settings["sources"]
    msg_queue: queue.Queue = queue.Queue()
    _DONE = object()
    sid = _new_session([])

    def worker():
        songs_all, failed = [], {}
        workers = min(8, len(sources) or 1)
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futs = {ex.submit(core._search_one, s, keyword, size): s for s in sources}
            for fut in as_completed(futs):
                source, items, err = fut.result()
                if err:
                    failed[source] = err
                if items:
                    songs_all.extend(items)
                    with _SESS_LOCK:
                        _SESSIONS[sid]["songs"] = songs_all
                    msg_queue.put({"event": "batch", "sid": sid, "source": source,
                                   "items": [_public_song(x) for x in items]})
        msg_queue.put({"event": "done", "sid": sid, "total": len(songs_all), "failed": failed})
        msg_queue.put(_DONE)

    threading.Thread(target=worker, daemon=True).start()

    def gen():
        while True:
            msg = msg_queue.get()
            if msg is _DONE:
                break
            yield f"data: {jsonlib.dumps(msg, ensure_ascii=False)}\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream",
                            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/api/lyrics")
def lyrics(keyword: str = Query(..., min_length=1), size: int = Query(4, ge=1, le=20)):
    keyword = keyword.strip()
    if not keyword:
        raise HTTPException(400, "关键词为空")
    settings = core.load_settings()
    songs, failed = core.search_lyrics(keyword, settings["sources"], size)
    sid = _new_session(songs)
    return {"sid": sid, "songs": [_public_song(s) for s in songs], "failed": failed, "total": len(songs)}


@app.get("/api/lyric/fetch")
def lyric_fetch(keyword: str = Query(..., min_length=1)):
    result = core.fetch_lyric_fast(keyword.strip())
    return result or {"lyric": ""}


# ---------------------------------------------------------------- 播放代理
def _upstream_request(song: dict, range_header: str | None):
    headers = dict(song.get("dl_headers") or {})
    headers.setdefault("user-agent", UA)
    if range_header:
        headers["Range"] = range_header
    resp = requests.get(song["download_url"], headers=headers, stream=True, timeout=30)
    if not resp.ok:
        # 部分直链校验 referer，去掉自定义头再试一次
        resp = requests.get(song["download_url"], stream=True, timeout=30)
        resp.raise_for_status()
    return resp


@app.get("/api/stream")
def stream(request: Request, sid: str, idx: int):
    song = _get_song(sid, idx)
    resp = _upstream_request(song, request.headers.get("range"))
    headers = {
        "Accept-Ranges": resp.headers.get("Accept-Ranges", "bytes"),
        "Cache-Control": "no-store",
    }
    for h in ("Content-Length", "Content-Range"):
        if resp.headers.get(h):
            headers[h] = resp.headers[h]
    return StreamingResponse(
        resp.iter_content(chunk_size=1024 * 64),
        status_code=resp.status_code,
        media_type=resp.headers.get("content-type") or "audio/mpeg",
        headers=headers,
    )


# ---------------------------------------------------------------- 下载与歌词落盘
@app.get("/api/download")
def download(sid: str, idx: int):
    song = _get_song(sid, idx)
    settings = core.load_settings()
    path = core.download(song, settings["download_dir"])
    # 用 octet-stream 交付，避免手机浏览器把音频当成内嵌播放器直接打开
    return FileResponse(str(path), filename=path.name, media_type="application/octet-stream")


@app.get("/api/lyric/save")
def lyric_save(sid: str, idx: int):
    song = _get_song(sid, idx)
    lyric = (song.get("lyric") or "").strip()
    if not lyric:
        fast = core.fetch_lyric_fast(f"{song['singers']} {song['song_name']}")
        if fast:
            lyric = (fast.get("lyric") or "").strip()
    if not lyric:
        raise HTTPException(404, "未获取到可用歌词")
    settings = core.load_settings()
    path = core.save_lyric(lyric, song["singers"], song["song_name"], settings["download_dir"])
    return FileResponse(str(path), filename=path.name, media_type="application/octet-stream")


# ---------------------------------------------------------------- 本地曲库
@app.get("/api/library")
def library():
    settings = core.load_settings()
    root = Path(settings["download_dir"])
    items = core.scan_library(str(root))
    for it in items:
        p = Path(it["path"])
        it["has_lrc"] = p.with_suffix(".lrc").exists()
        it["ext"] = p.suffix.lstrip(".").lower()
        rel = p.relative_to(root)
        it["file_url"] = "/files/" + quote(str(rel).replace("\\", "/"))
        lrc_rel = p.with_suffix(".lrc").name
        it["lrc_url"] = "/files/" + quote(lrc_rel) if it["has_lrc"] else ""
        it.pop("path", None)
    return items


@app.get("/files/{rel:path}")
def files(rel: str):
    settings = core.load_settings()
    root = Path(settings["download_dir"]).resolve()
    target = (root / rel).resolve()
    if not target.is_relative_to(root):
        raise HTTPException(403, "禁止访问下载目录之外的文件")
    if not target.exists():
        raise HTTPException(404, "文件不存在")
    return FileResponse(str(target))


# ---------------------------------------------------------------- 页面
STATIC_DIR = Path(__file__).resolve().parent / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
def index():
    return FileResponse(str(STATIC_DIR / "index.html"))


@app.on_event("startup")
def _startup():
    core.setup_logging()
