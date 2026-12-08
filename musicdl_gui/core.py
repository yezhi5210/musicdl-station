# -*- coding: utf-8 -*-
"""musicdl 封装层：音源目录加载、并行多源搜索、带进度回调的下载、日志。

目录结构约定（相对项目根）：
  音源清单.json   全部内置音源，供界面与后期脚本共用
  settings.json   用户配置（首次运行自动生成）
  logs/           运行日志（滚动，单文件 2MB，保留 5 份）
  Downloads/      默认下载目录
"""
import json
import logging
import re
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from logging.handlers import RotatingFileHandler
from pathlib import Path

import requests

BASE_DIR = Path(__file__).resolve().parent.parent
SOURCES_FILE = BASE_DIR / "音源清单.json"
SETTINGS_FILE = BASE_DIR / "settings.json"
LOG_DIR = BASE_DIR / "logs"

DEFAULT_SOURCES = [
    # 国内主流（公开平台）
    "NeteaseMusicClient", "QQMusicClient", "KugouMusicClient", "KuwoMusicClient",
    "MiguMusicClient", "QianqianMusicClient", "BodianMusicClient", "BilibiliMusicClient",
    # 开放 / 免版权资源
    "JamendoMusicClient", "AudiusMusicClient", "WikimediaCommonsMusicClient",
    "OpenGameArtMusicClient",
]

AUDIO_EXTS = {".mp3", ".flac", ".wav", ".m4a", ".ogg", ".aac", ".ape", ".wma"}

BAD_CHARS = re.compile(r'[\\/:*?"<>|\r\n\t]')


# ---------------------------------------------------------------- 日志
def setup_logging(level=logging.INFO):
    """滚动文件日志。返回根业务 logger。"""
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    logfile = LOG_DIR / "musicdl_gui.log"
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    handler = RotatingFileHandler(logfile, maxBytes=2 * 1024 * 1024, backupCount=5, encoding="utf-8")
    handler.setFormatter(fmt)

    app_log = logging.getLogger("musicdl_gui")
    app_log.setLevel(level)
    if not app_log.handlers:
        app_log.addHandler(handler)
    app_log.propagate = False

    # musicdl 内部日志同样落入文件，便于排查单个音源的问题
    md_log = logging.getLogger("musicdl")
    md_log.setLevel(logging.WARNING)
    if not md_log.handlers:
        md_log.addHandler(handler)
    md_log.propagate = False
    return app_log


class StdoutTee:
    """pythonw 下 sys.stdout/sys.stderr 为 None，musicdl 内部 print 会直接崩溃；
    统一重定向到日志文件。"""

    def __init__(self, logger=None):
        self.logger = logger or logging.getLogger("musicdl_gui.stdout")

    def write(self, text):
        text = str(text).rstrip()
        if text:
            self.logger.info(text)
        return len(text)

    def flush(self):
        pass

    def isatty(self):
        return False

    @property
    def encoding(self):
        return "utf-8"

    @property
    def errors(self):
        return "replace"

    @property
    def buffer(self):
        return None


log = logging.getLogger("musicdl_gui.core")


# ---------------------------------------------------------------- 工具
def sanitize_filename(name):
    name = BAD_CHARS.sub("_", str(name or "")).strip().strip(".")
    return name or "未知"


def _read_settings_raw() -> dict:
    """读取 settings.json 原始内容，解析失败返回空 dict。"""
    if not SETTINGS_FILE.exists():
        return {}
    try:
        return json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except Exception as e:
        log.warning("settings.json 解析失败，使用默认配置: %s", e)
        return {}


def load_source_catalog():
    """合并内置音源清单与 settings 里保存的自定义音源。

    内置条目优先；自定义条目按 musicdl 类名去重补充，标记 custom=True。
    返回 {"sources": [...]}。
    """
    catalog = {"sources": []}
    try:
        catalog = json.loads(SOURCES_FILE.read_text(encoding="utf-8"))
    except Exception as e:
        log.warning("内置音源清单读取失败: %s", e)
    sources = list(catalog.get("sources", []))

    custom = _read_settings_raw().get("custom_sources") or []
    existing = {s.get("musicdl") for s in sources if isinstance(s, dict)}
    for item in custom:
        norm = normalize_source_item(item)
        if norm and norm["musicdl"] not in existing:
            sources.append(norm)
            existing.add(norm["musicdl"])
    catalog["sources"] = sources
    return catalog


def normalize_source_item(item):
    """规整单条音源记录，缺类名返回 None。"""
    if not isinstance(item, dict):
        return None
    mid = str(item.get("musicdl") or "").strip()
    if not mid:
        return None
    return {
        "musicdl": mid,
        "name": str(item.get("name") or mid).strip(),
        "site": str(item.get("site") or "").strip(),
        "category": str(item.get("category") or "自定义").strip(),
        "note": str(item.get("note") or "").strip(),
        "custom": True,
    }


def import_sources_from_data(data):
    """解析外部音源清单（兼容 {"sources": [...]} 与直接 [...] 两种格式）。

    返回 (items, skipped)：items 为规整后的条目，skipped 为被跳过的原始片段。
    """
    if isinstance(data, dict):
        raw = data.get("sources") or []
    elif isinstance(data, list):
        raw = data
    else:
        return [], ["清单格式无法识别"]

    items, skipped, seen = [], [], set()
    for it in raw:
        norm = normalize_source_item(it)
        if not norm:
            skipped.append(str(it)[:40])
            continue
        if norm["musicdl"] in seen:
            continue
        seen.add(norm["musicdl"])
        items.append(norm)
    return items, skipped


def add_custom_sources(items):
    """导入外部音源：与内置及已有自定义去重合并并持久化。

    内置条目不被覆盖；返回合并后的完整 sources 列表。
    """
    catalog = load_source_catalog()
    existing = {s["musicdl"]: s for s in catalog["sources"]}
    for norm in items:
        if norm["musicdl"] not in existing:
            existing[norm["musicdl"]] = norm
    merged = list(existing.values())
    save_custom_sources([s for s in merged if s.get("custom")])
    return merged


def save_custom_sources(items):
    """把自定义音源写入 settings.json，不影响其他配置项。"""
    settings = load_settings()
    settings["custom_sources"] = items
    save_settings(settings)


def load_settings():
    default = {
        "download_dir": str(BASE_DIR / "Downloads"),
        "size_per_source": 6,
        "sources": DEFAULT_SOURCES,
        "custom_sources": [],
        "volume": 80,
        "loop_mode": "list",  # list / single
    }
    cfg = _read_settings_raw()
    default.update({k: v for k, v in cfg.items() if k in default})

    # 清单里已移除的源不再保留在勾选列表里；全部失效时回退默认源
    valid_ids = {s["musicdl"] for s in load_source_catalog()["sources"]}
    valid = [s for s in default["sources"] if s in valid_ids]
    default["sources"] = valid or list(DEFAULT_SOURCES)

    Path(default["download_dir"]).mkdir(parents=True, exist_ok=True)
    return default


def save_settings(cfg):
    SETTINGS_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), "utf-8")
    log.info("配置已保存: 下载目录=%s, 音源=%d 个, 自定义音源=%d 个",
             cfg.get("download_dir"), len(cfg.get("sources", [])),
             len(cfg.get("custom_sources", [])))


def _human_size(num):
    num = float(num or 0)
    for unit in ("B", "KB", "MB", "GB"):
        if num < 1024:
            return f"{num:.1f} {unit}" if unit != "B" else f"{int(num)} B"
        num /= 1024
    return f"{num:.1f} TB"


def song_to_dict(info):
    """把 musicdl 的 SongInfo 压平成普通 dict，方便界面与 JSON 存取。"""
    return {
        "source": info.source or "",
        "song_name": info.song_name or "未知",
        "singers": info.singers or "未知",
        "album": info.album or "",
        "ext": info.ext or "mp3",
        "file_size": info.file_size or "",
        "file_size_bytes": int(info.file_size_bytes or 0),
        "duration": info.duration or "",
        "duration_s": int(info.duration_s or 0),
        "cover_url": info.cover_url or "",
        "lyric": info.lyric or "",
        "download_url": info.download_url or "",
        "identifier": str(info.identifier or ""),
        "dl_headers": dict(getattr(info, "default_download_headers", None) or {}),
    }


# ---------------------------------------------------------------- 搜索
def _search_one(source, keyword, size):
    """单源搜索。musicdl 的 search 对单源异常不总是兜底，这里逐源隔离，
    避免一个音源挂掉拖垮全部结果。"""
    from musicdl import musicdl

    t0 = time.monotonic()
    try:
        # 搜索阶段的索引/暂存文件落到系统临时目录，不写入下载目录；
        # 只有显式调用 download() 才会把音频保存到下载目录。
        scratch = tempfile.mkdtemp(prefix="musicdl_scratch_")
        client = musicdl.MusicClient(music_sources=[source],
                                     init_music_clients_cfg={source: {"search_size_per_source": int(size), "work_dir": scratch}})
        res = client.search(keyword=keyword) or {}
        items = []
        for info in res.get(source, []) or []:
            try:
                d = song_to_dict(info)
            except Exception:
                continue
            if d["download_url"]:
                items.append(d)
        log.info("搜索[%s] '%s' -> %d 条, 耗时 %.1fs", source, keyword, len(items), time.monotonic() - t0)
        return source, items, None
    except Exception as e:
        log.error("搜索[%s] '%s' 失败: %s: %s", source, keyword, type(e).__name__, e)
        return source, [], f"{type(e).__name__}: {e}"


def search(keyword, sources=None, size_per_source=6):
    """多源并行搜索。返回 (songs, failed)，failed = {音源: 错误信息}。"""
    sources = list(sources or DEFAULT_SOURCES)
    if not sources:
        raise RuntimeError("未选择任何音源")
    log.info("开始搜索 '%s'，音源: %s，每源 %d 条", keyword, ",".join(sources), size_per_source)
    t0 = time.monotonic()
    failed = {}
    songs = []
    workers = min(8, len(sources))
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for source, items, err in ex.map(lambda s: _search_one(s, keyword, size_per_source), sources):
            if err:
                failed[source] = err
            songs.extend(items)
    songs.sort(key=lambda d: (d["singers"], d["song_name"]))
    log.info("搜索 '%s' 完成: 共 %d 条, %d 个音源失败, 总耗时 %.1fs",
             keyword, len(songs), len(failed), time.monotonic() - t0)
    return songs, failed


# ---------------------------------------------------------------- 歌词搜索
def _search_one_fast(source, keyword, size):
    """歌词专用快速搜索：替换下载直链探测为空操作（歌词用不到直链），
    只影响本次搜索的客户端实例，不影响正常搜歌下载。仅返回带歌词的结果。"""
    from musicdl import musicdl

    t0 = time.monotonic()
    try:
        # 搜索阶段的索引/暂存文件落到系统临时目录，不写入下载目录；
        # 只有显式调用 download() 才会把音频保存到下载目录。
        scratch = tempfile.mkdtemp(prefix="musicdl_scratch_")
        client = musicdl.MusicClient(music_sources=[source],
                                     init_music_clients_cfg={source: {"search_size_per_source": int(size), "work_dir": scratch}})

        def _fake_test(_self, url=None, request_overrides=None, **kwargs):
            return {"ok": True, "ext": "mp3", "file_size": "0 B", "file_size_bytes": 0}

        for c in client.music_clients.values():
            for attr in ("audio_link_tester", "quark_audio_link_tester"):
                tester = getattr(c, attr, None)
                if tester is not None:
                    tester.test = _fake_test.__get__(tester)  # 实例级替换

        res = client.search(keyword=keyword) or {}
        items = []
        for info in res.get(source, []) or []:
            try:
                d = song_to_dict(info)
            except Exception:
                continue
            if d["lyric"]:
                items.append(d)
        log.info("歌词搜索[%s] '%s' -> %d 条带歌词, 耗时 %.1fs", source, keyword, len(items), time.monotonic() - t0)
        return source, items, None
    except Exception as e:
        log.error("歌词搜索[%s] '%s' 失败: %s: %s", source, keyword, type(e).__name__, e)
        return source, [], f"{type(e).__name__}: {e}"


def search_lyrics(keyword, sources=None, size_per_source=4):
    """多源并行歌词搜索（快速模式）。返回 (songs, failed)，songs 仅含带歌词条目。"""
    sources = list(sources or DEFAULT_SOURCES)
    if not sources:
        raise RuntimeError("未选择任何音源")
    log.info("开始歌词搜索 '%s'，音源: %s", keyword, ",".join(sources))
    t0 = time.monotonic()
    songs, failed = [], {}
    with ThreadPoolExecutor(max_workers=min(8, len(sources))) as ex:
        for source, items, err in ex.map(lambda s: _search_one_fast(s, keyword, size_per_source), sources):
            if err:
                failed[source] = err
            songs.extend(items)
    log.info("歌词搜索 '%s' 完成: %d 条带歌词, %d 个音源失败, 耗时 %.1fs",
             keyword, len(songs), len(failed), time.monotonic() - t0)
    return songs, failed


# ---------------------------------------------------------------- 快速歌词直取
_LYRIC_UA = {"user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124.0.0.0 Safari/537.36"}


def _netease_lyric(keyword, timeout=8):
    """网易云公开接口直取歌词（VIP 歌曲歌词也可获取）。"""
    r = requests.get("https://music.163.com/api/search/get/web",
                     params={"s": keyword, "type": 1, "offset": 0, "limit": 5},
                     headers={**_LYRIC_UA, "referer": "https://music.163.com/"}, timeout=timeout)
    songs = ((r.json().get("result") or {}).get("songs")) or []
    for s in songs:
        try:
            name = s.get("name") or ""
            singers = "/".join(a.get("name", "") for a in (s.get("artists") or []))
            lr = requests.get("https://music.163.com/api/song/lyric",
                              params={"id": s["id"], "lv": 1, "kv": 1, "tv": -1},
                              headers={**_LYRIC_UA, "referer": "https://music.163.com/"}, timeout=timeout)
            lyric = ((lr.json().get("lrc") or {}).get("lyric")) or ""
            if lyric.strip():
                return {"song_name": name, "singers": singers, "lyric": lyric}
        except Exception as e:
            log.debug("网易云歌词单曲失败: %s", e)
    return None


def _qq_lyric(keyword, timeout=8):
    """QQ 音乐公开接口直取歌词。"""
    h = {**_LYRIC_UA, "referer": "https://y.qq.com/"}
    r = requests.get("https://c.y.qq.com/soso/fcgi-bin/client_search_cp",
                     params={"w": keyword, "format": "json", "n": 5}, headers=h, timeout=timeout)
    songs = ((((r.json().get("data") or {}).get("song") or {}).get("list")) or [])
    for s in songs:
        try:
            singers = "/".join(x.get("name", "") for x in (s.get("singer") or []))
            lr = requests.get("https://c.y.qq.com/lyric/fcgi-bin/fcg_query_lyric_new.fcg",
                              params={"songmid": s["songmid"], "g_tk": "5381", "format": "json",
                                      "loginUin": "0", "hostUin": 0, "inCharset": "utf8",
                                      "outCharset": "utf-8", "notice": 0, "platform": "yqq.json",
                                      "needNewCode": 0}, headers=h, timeout=timeout)
            import base64
            lyric = base64.b64decode(lr.json().get("lyric") or "").decode("utf-8", errors="ignore")
            if lyric.strip():
                return {"song_name": s.get("songname") or "", "singers": singers, "lyric": lyric}
        except Exception as e:
            log.debug("QQ音乐歌词单曲失败: %s", e)
    return None


def _kugou_lyric(keyword, timeout=8):
    """酷狗移动端接口直取歌词。"""
    r = requests.get("http://mobilecdnbj.kugou.com/api/v3/search/song",
                     params={"keyword": keyword, "pagesize": 5, "page": 1},
                     headers=_LYRIC_UA, timeout=timeout)
    info = (((r.json().get("data") or {}).get("info")) or [])
    for s in info:
        try:
            lr = requests.get("http://m.kugou.com/app/i/krc.php",
                              params={"cmd": 100, "hash": s["hash"],
                                      "timelength": s.get("timelength") or 0},
                              headers=_LYRIC_UA, timeout=timeout)
            lyric = lr.text if lr.ok else ""
            if "[" in lyric and "]" in lyric:
                return {"song_name": s.get("songname") or "", "singers": s.get("singername") or "",
                        "lyric": lyric}
        except Exception as e:
            log.debug("酷狗歌词单曲失败: %s", e)
    return None


def fetch_lyric_fast(keyword, timeout=8):
    """按 网易云 -> QQ -> 酷狗 顺序直取歌词，秒级返回。
    返回 {source, song_name, singers, lyric} 或 None。"""
    for label, fn in (("快搜-网易云", _netease_lyric), ("快搜-QQ音乐", _qq_lyric), ("快搜-酷狗", _kugou_lyric)):
        try:
            r = fn(keyword, timeout)
            if r:
                r["source"] = label
                log.info("快速歌词命中[%s] %s - %s", label, r["singers"], r["song_name"])
                return r
        except Exception as e:
            log.warning("快速歌词[%s]异常: %s: %s", label, type(e).__name__, e)
    return None


# ---------------------------------------------------------------- 下载
def download(song, save_dir, on_progress=None, chunk_size=1024 * 512):
    """单文件下载。

    song: song_to_dict 产出的 dict
    on_progress(done_bytes, total_bytes)，total 为 0 表示长度未知
    返回实际落盘文件路径；失败抛异常。
    """
    save_dir = Path(save_dir)
    save_dir.mkdir(parents=True, exist_ok=True)

    base = f"{sanitize_filename(song['singers'])} - {sanitize_filename(song['song_name'])}"
    ext = str(song.get("ext") or "mp3").lower().strip(".")
    target = save_dir / f"{base}.{ext}"
    log.info("开始下载[%s] %s (%s) -> %s", song["source"], base, song["file_size"] or "未知大小", target)

    headers = dict(song.get("dl_headers") or {})
    headers.setdefault("user-agent", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124.0.0.0 Safari/537.36")

    resp = requests.get(song["download_url"], headers=headers, stream=True, timeout=60)
    if not resp.ok:
        # 部分直链校验 referer，去掉自定义头再试一次
        resp = requests.get(song["download_url"], stream=True, timeout=60)
        resp.raise_for_status()

    total = int(resp.headers.get("content-length") or 0) or int(song.get("file_size_bytes") or 0)
    done = 0
    last_report = 0.0
    tmp = target.with_suffix(target.suffix + ".part")
    with open(tmp, "wb") as f:
        for chunk in resp.iter_content(chunk_size=chunk_size):
            if chunk:
                f.write(chunk)
                done += len(chunk)
                if on_progress:
                    on_progress(done, total)
                # 每约 5 秒往日志写一条进度，避免刷屏
                now = time.monotonic()
                if now - last_report > 5:
                    last_report = now
                    if total:
                        log.debug("下载进度[%s] %s: %d%%", song["source"], base, int(done * 100 / total))
    tmp.rename(target)

    log.info("下载完成[%s] %s, %s", song["source"], target.name, _human_size(done))
    return target


def scan_library(download_dir):
    """扫描下载目录下的音频文件，返回 [{path, title, singer, size, mtime}]。"""
    items = []
    root = Path(download_dir)
    if not root.exists():
        return items
    for p in sorted(root.rglob("*")):
        if p.is_file() and p.suffix.lower() in AUDIO_EXTS:
            stem = p.stem
            if " - " in stem:
                singer, title = stem.split(" - ", 1)
            else:
                singer, title = "", stem
            st = p.stat()
            items.append({
                "path": str(p),
                "title": title.strip(),
                "singer": singer.strip(),
                "size": _human_size(st.st_size),
                "mtime": st.st_mtime,
            })
    return items


# ---------------------------------------------------------------- 歌词
LRC_STAMP = re.compile(r"\[(\d{1,2}):(\d{1,2})(?:[.:](\d{1,3}))?\]")


def parse_lrc(text):
    """解析 LRC 文本。返回 (synced, lines)：
    synced=True  时 lines=[(时间ms, 内容)] 按时间排序（多时间戳行已拆分）；
    synced=False 时 lines=[(0, 内容)]，纯文本逐行。"""
    entries, plain = [], []
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        stamps = LRC_STAMP.findall(line)
        content = LRC_STAMP.sub("", line).strip()
        if stamps and content:
            for m, s, frac in stamps:
                ms = int(m) * 60000 + int(s) * 1000 + int((frac or "0").ljust(3, "0")[:3])
                entries.append((ms, content))
        elif stamps:
            continue
        else:
            plain.append(line)
    if entries:
        entries.sort(key=lambda x: x[0])
        return True, entries
    return False, [(0, t) for t in plain]


def find_local_lrc(audio_path):
    """取音频同目录同名 .lrc，没有返回空串。"""
    p = Path(audio_path).with_suffix(".lrc")
    return p.read_text("utf-8", errors="ignore") if p.exists() else ""


def save_lyric(lyric_text, singer, title, download_dir, overwrite=True):
    """歌词保存为 '歌手 - 歌名.lrc'，与歌曲同目录。返回落盘路径。
    overwrite=False 时已存在则跳过。"""
    text = (lyric_text or "").strip()
    if not text:
        raise RuntimeError("没有可保存的歌词")
    d = Path(download_dir)
    d.mkdir(parents=True, exist_ok=True)
    base = f"{sanitize_filename(singer)} - {sanitize_filename(title)}"
    target = d / f"{base}.lrc"
    if target.exists() and not overwrite:
        log.debug("歌词已存在，跳过保存: %s", target)
        return target
    target.write_text(text, "utf-8")
    log.info("歌词已保存: %s", target)
    return target
