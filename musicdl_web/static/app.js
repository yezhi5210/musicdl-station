/* 音乐台 Web 前端逻辑：搜索、播放、同步歌词、下载、音源管理。 */
"use strict";

const $ = (id) => document.getElementById(id);

const state = {
  tab: "song",
  songs: [],
  sid: "",
  list: [],            // 当前可上下首切换的列表（在线结果或本地曲库）
  kind: "online",      // online / local
  current: -1,
  lyricLines: [],
  lyricSynced: false,
  activeLine: -1,
  sources: [],
  sourceMap: {},
  es: null,
};

const audio = $("audio");

// ---------------------------------------------------------------- 工具
function fmtTime(sec) {
  if (!isFinite(sec) || sec < 0) sec = 0;
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return `${m}:${String(s).padStart(2, "0")}`;
}

async function api(url, options) {
  const resp = await fetch(url, options);
  if (!resp.ok) {
    const msg = await resp.text().catch(() => "");
    throw new Error(msg || `HTTP ${resp.status}`);
  }
  return resp.json();
}

function escapeHtml(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}

// 音源类名 -> 中文名，找不到时原样返回类名
function sourceName(id) {
  return (state.sourceMap[id] || id || "未知源");
}

// 统一格式标签：flac -> FLAC，mp3 -> MP3
function extLabel(ext) {
  const v = String(ext || "").replace(/^\./, "").toUpperCase();
  return v || "—";
}

// 先以 Blob 方式取文件，避免手机浏览器把音频链接当成页面跳转打开；
// 取不到 Blob 时回退为直链下载。
async function saveFile(url, filename) {
  try {
    const resp = await fetch(url);
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    const blob = await resp.blob();
    const objUrl = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = objUrl;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(objUrl), 1500);
  } catch (e) {
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
  }
}

// ---------------------------------------------------------------- 歌词解析
const LRC_RE = /\[(\d{1,2}):(\d{1,2})(?:[.:](\d{1,3}))?\]/g;

function parseLrc(text) {
  const entries = [];
  const plain = [];
  for (const raw of (text || "").split(/\r?\n/)) {
    const line = raw.trim();
    if (!line) continue;
    LRC_RE.lastIndex = 0;
    const stamps = [];
    let m;
    while ((m = LRC_RE.exec(line))) stamps.push(m);
    const content = line.replace(LRC_RE, "").trim();
    if (stamps.length && content) {
      for (const s of stamps) {
        const frac = (s[3] || "0").padEnd(3, "0").slice(0, 3);
        const ms = +s[1] * 60000 + +s[2] * 1000 + parseInt(frac, 10);
        entries.push({ ms, text: content });
      }
    } else if (!stamps.length) {
      plain.push(line);
    }
  }
  if (entries.length) {
    entries.sort((a, b) => a.ms - b.ms);
    return { synced: true, lines: entries };
  }
  return { synced: false, lines: plain.map((t) => ({ ms: 0, text: t })) };
}

function renderLyric(lyricText) {
  const list = $("lyric-list");
  list.innerHTML = "";
  state.activeLine = -1;
  if (!lyricText || !lyricText.trim()) {
    list.innerHTML = '<div class="lyric-plain">暂无歌词</div>';
    state.lyricLines = [];
    state.lyricSynced = false;
    return;
  }
  const parsed = parseLrc(lyricText);
  state.lyricLines = parsed.lines;
  state.lyricSynced = parsed.synced;
  if (!parsed.synced) {
    for (const l of parsed.lines) {
      const div = document.createElement("div");
      div.className = "lyric-plain";
      div.textContent = l.text;
      list.appendChild(div);
    }
    return;
  }
  parsed.lines.forEach((l, i) => {
    const div = document.createElement("div");
    div.className = "lyric-line";
    div.textContent = l.text;
    div.addEventListener("click", () => {
      if (state.lyricSynced) audio.currentTime = l.ms / 1000;
    });
    list.appendChild(div);
  });
}

function updateLyric(timeSec) {
  if (!state.lyricSynced || !state.lyricLines.length) return;
  const t = timeSec * 1000;
  let active = -1;
  for (let i = 0; i < state.lyricLines.length; i++) {
    if (state.lyricLines[i].ms <= t) active = i;
    else break;
  }
  if (active === state.activeLine) return;
  state.activeLine = active;
  const nodes = $("lyric-list").children;
  for (let i = 0; i < nodes.length; i++) nodes[i].classList.toggle("active", i === active);
  if (active >= 0) nodes[active].scrollIntoView({ block: "center", behavior: "smooth" });
}

// ---------------------------------------------------------------- 渲染结果
function songRow(song, idx) {
  const li = document.createElement("li");
  li.className = "song-row";
  li.dataset.idx = idx;

  const cover = document.createElement("div");
  cover.className = "cover";
  if (song.cover_url) {
    const img = document.createElement("img");
    img.src = song.cover_url;
    img.alt = "";
    img.onerror = () => { cover.textContent = "♪"; };
    cover.appendChild(img);
  } else {
    cover.textContent = "♪";
  }

  const meta = document.createElement("div");
  meta.className = "song-meta";
  const line1 = [song.singers, sourceName(song.source)].filter(Boolean).join(" · ");
  const line2 = [extLabel(song.ext), song.file_size, song.duration].filter(Boolean).join(" · ");
  meta.innerHTML = `<div class="song-title">${escapeHtml(song.song_name)}</div>` +
    `<div class="song-sub">${escapeHtml(line1)}</div>` +
    `<div class="song-meta2">${escapeHtml(line2)}</div>`;

  const actions = document.createElement("div");
  actions.className = "row-actions";

  const btnPlay = document.createElement("button");
  btnPlay.className = "ghost-btn";
  btnPlay.textContent = "播放";
  btnPlay.addEventListener("click", () => playOnline(idx));

  const btnSong = document.createElement("button");
  btnSong.className = "ghost-btn";
  btnSong.textContent = "存歌";
  btnSong.addEventListener("click", () => downloadOnlineSong(idx));

  const btnLrc = document.createElement("button");
  btnLrc.className = "ghost-btn";
  btnLrc.textContent = "存词";
  btnLrc.addEventListener("click", () => downloadOnlineLyric(idx));

  actions.append(btnPlay, btnSong, btnLrc);
  li.append(cover, meta, actions);
  return li;
}

function renderSongs(list) {
  const ul = $("result-list");
  ul.innerHTML = "";
  if (!list.length) {
    $("empty-tip").classList.remove("hidden");
    return;
  }
  $("empty-tip").classList.add("hidden");
  list.forEach((s, i) => ul.appendChild(songRow(s, i)));
}

function markPlaying(idx) {
  document.querySelectorAll(".song-row").forEach((row) => {
    row.classList.toggle("playing", Number(row.dataset.idx) === idx);
  });
}

// ---------------------------------------------------------------- 播放控制
function playOnline(idx) {
  const song = state.songs[idx];
  if (!song) return;
  state.kind = "online";
  state.list = state.songs;
  state.current = idx;
  audio.src = `/api/stream?sid=${state.sid}&idx=${idx}`;
  $("now-title").textContent = song.song_name;
  $("now-singer").textContent = song.singers;
  renderLyric(song.lyric || "");
  audio.play().catch((e) => console.warn("播放失败", e));
  markPlaying(idx);
}

function playLocal(idx) {
  const song = state.list[idx];
  if (!song) return;
  state.kind = "local";
  state.current = idx;
  audio.src = song.file_url;
  $("now-title").textContent = song.title;
  $("now-singer").textContent = song.singer;
  renderLyric("");
  if (song.lrc_url) {
    fetch(song.lrc_url).then((r) => r.text()).then((t) => renderLyric(t)).catch(() => {});
  }
  audio.play().catch((e) => console.warn("播放失败", e));
  markPlaying(idx);
}

function playCurrent() {
  if (state.current < 0) return;
  if (state.kind === "online") playOnline(state.current);
  else playLocal(state.current);
}

function prev() {
  if (!state.list.length) return;
  state.current = (state.current - 1 + state.list.length) % state.list.length;
  playCurrent();
}

function next() {
  if (!state.list.length) return;
  state.current = (state.current + 1) % state.list.length;
  playCurrent();
}

// ---------------------------------------------------------------- 下载
function downloadOnlineSong(idx) {
  const song = state.songs[idx];
  if (!song) return;
  const name = `${song.singers} - ${song.song_name}.${song.ext || "mp3"}`;
  saveFile(`/api/download?sid=${state.sid}&idx=${idx}`, name);
}

function downloadOnlineLyric(idx) {
  const song = state.songs[idx];
  if (!song) return;
  const name = `${song.singers} - ${song.song_name}.lrc`;
  saveFile(`/api/lyric/save?sid=${state.sid}&idx=${idx}`, name);
}

function downloadLocalLyric(song) {
  if (!song.lrc_url) return;
  saveFile(song.lrc_url, `${song.singer} - ${song.title}.lrc`);
}

// ---------------------------------------------------------------- 搜索
function doSearch() {
  const keyword = $("keyword").value.trim();
  if (!keyword) return;
  if (state.es) { state.es.close(); state.es = null; }
  state.songs = [];
  state.list = [];
  state.current = -1;
  const ul = $("result-list");
  ul.innerHTML = "";
  $("empty-tip").classList.add("hidden");
  $("status-line").textContent = "搜索中…";

  if (state.tab === "lyric") {
    doLyricSearch(keyword);
    return;
  }

  const es = new EventSource(`/api/search/stream?keyword=${encodeURIComponent(keyword)}&size=6`);
  state.es = es;
  es.onmessage = (ev) => {
    const msg = JSON.parse(ev.data);
    if (msg.event === "batch") {
      state.sid = msg.sid;
      const base = state.songs.length;
      state.songs.push(...msg.items);
      msg.items.forEach((s, i) => ul.appendChild(songRow(s, base + i)));
      $("empty-tip").classList.add("hidden");
      $("status-line").textContent = `已出 ${state.songs.length} 条…`;
    } else if (msg.event === "done") {
      state.sid = msg.sid;
      state.list = state.songs;
      const failed = Object.keys(msg.failed || {}).length;
      $("status-line").textContent = `共 ${msg.total} 条` + (failed ? `，${failed} 个音源无响应` : "");
      es.close();
      state.es = null;
    }
  };
  es.onerror = () => {
    $("status-line").textContent = "搜索中断，请重试";
    es.close();
    state.es = null;
  };
}

async function doLyricSearch(keyword) {
  try {
    const data = await api(`/api/lyrics?keyword=${encodeURIComponent(keyword)}&size=4`);
    state.songs = data.songs || [];
    state.sid = data.sid || "";
    state.list = state.songs;
    state.current = -1;
    renderSongs(state.songs);
    const failed = Object.keys(data.failed || {}).length;
    $("status-line").textContent = `共 ${data.total} 条` + (failed ? `，${failed} 个音源无响应` : "");
  } catch (e) {
    $("status-line").textContent = `搜索失败：${e.message}`;
    renderSongs([]);
  }
}

// ---------------------------------------------------------------- 本地曲库
async function loadLibrary() {
  $("status-line").textContent = "读取本地曲库…";
  try {
    const items = await api("/api/library");
    state.list = items;
    state.kind = "local";
    state.current = -1;
    const ul = $("result-list");
    ul.innerHTML = "";
    if (!items.length) {
      $("empty-tip").classList.remove("hidden");
      $("empty-tip").textContent = "下载目录暂无音频文件";
      $("status-line").textContent = "";
      return;
    }
    $("empty-tip").classList.add("hidden");
    items.forEach((song, idx) => {
      const li = document.createElement("li");
      li.className = "song-row";
      li.dataset.idx = idx;

      const cover = document.createElement("div");
      cover.className = "cover";
      cover.textContent = "♪";

      const meta = document.createElement("div");
      meta.className = "song-meta";
      const lrcTag = song.has_lrc ? '<span class="lrc-tag">词</span>' : "";
      const libLine1 = song.singer || "";
      const libLine2 = [extLabel(song.ext), song.size || ""].filter(Boolean).join(" · ");
      meta.innerHTML = `<div class="song-title">${escapeHtml(song.title)}${lrcTag}</div>` +
        `<div class="song-sub">${escapeHtml(libLine1)}</div>` +
        `<div class="song-meta2">${escapeHtml(libLine2)}</div>`;

      const actions = document.createElement("div");
      actions.className = "row-actions";
      const btnPlay = document.createElement("button");
      btnPlay.className = "ghost-btn";
      btnPlay.textContent = "播放";
      btnPlay.addEventListener("click", () => playLocal(idx));
      const btnSong = document.createElement("button");
      btnSong.className = "ghost-btn";
      btnSong.textContent = "存歌";
      btnSong.addEventListener("click", () => {
        const ext = (song.ext || "mp3").replace(/^\./, "");
        saveFile(song.file_url, `${song.singer} - ${song.title}.${ext}`);
      });
      const btnLrc = document.createElement("button");
      btnLrc.className = "ghost-btn";
      btnLrc.textContent = "存词";
      btnLrc.disabled = !song.has_lrc;
      btnLrc.addEventListener("click", () => downloadLocalLyric(song));
      actions.append(btnPlay, btnSong, btnLrc);
      li.append(cover, meta, actions);
      ul.appendChild(li);
    });
    $("status-line").textContent = `共 ${items.length} 首`;
  } catch (e) {
    $("status-line").textContent = `读取曲库失败：${e.message}`;
  }
}

// ---------------------------------------------------------------- 音源管理
async function loadSources() {
  const cfg = await api("/api/config");
  state.sources = cfg.sources || [];
  state.sourceMap = Object.fromEntries(state.sources.map((s) => [s.musicdl, s.name]));
  $("size-per-source").value = cfg.size_per_source || 6;
  const groups = {};
  for (const s of state.sources) {
    (groups[s.category] = groups[s.category] || []).push(s);
  }
  const box = $("source-groups");
  box.innerHTML = "";
  for (const [cat, items] of Object.entries(groups)) {
    const g = document.createElement("div");
    g.className = "source-group";
    g.innerHTML = `<div class="source-group-title">${escapeHtml(cat)}</div>`;
    for (const s of items) {
      const row = document.createElement("label");
      row.className = "source-item";
      const tag = s.custom ? ` <span class="custom-tag">自定义</span>` : "";
      row.innerHTML = `<input type="checkbox" value="${escapeHtml(s.musicdl)}" ${s.checked ? "checked" : ""}>` +
        `<span>${escapeHtml(s.name)}</span>${tag}`;
      g.appendChild(row);
    }
    box.appendChild(g);
  }
}

async function saveSources() {
  const checked = [...document.querySelectorAll("#source-groups input:checked")].map((i) => i.value);
  const size = parseInt($("size-per-source").value, 10) || 6;
  await api("/api/config", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ sources: checked, size_per_source: size }),
  });
  closeDrawer();
  $("status-line").textContent = `已保存 ${checked.length} 个音源`;
}

async function importSourcesFile(file) {
  if (!file) return;
  let data;
  try {
    data = JSON.parse(await file.text());
  } catch (e) {
    $("status-line").textContent = `清单解析失败：${e.message}`;
    return;
  }
  try {
    const r = await api("/api/sources/import", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    await loadSources();
    $("status-line").textContent = `已导入 ${r.imported} 个音源`;
  } catch (e) {
    $("status-line").textContent = `导入失败：${e.message}`;
  }
}

function openDrawer() { $("source-drawer").classList.remove("hidden"); $("drawer-mask").classList.remove("hidden"); }
function closeDrawer() { $("source-drawer").classList.add("hidden"); $("drawer-mask").classList.add("hidden"); }

// ---------------------------------------------------------------- 事件绑定
$("btn-search").addEventListener("click", doSearch);
$("keyword").addEventListener("keydown", (e) => { if (e.key === "Enter") doSearch(); });

document.querySelectorAll(".tab").forEach((tab) => {
  tab.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach((t) => t.classList.remove("active"));
    tab.classList.add("active");
    state.tab = tab.dataset.tab;
    if (state.tab === "library") loadLibrary();
    else { $("status-line").textContent = ""; $("empty-tip").classList.remove("hidden"); $("empty-tip").textContent = "输入关键词开始搜索"; }
  });
});

$("btn-play").addEventListener("click", () => {
  if (audio.paused) audio.play().catch(() => {});
  else audio.pause();
});
$("btn-prev").addEventListener("click", prev);
$("btn-next").addEventListener("click", next);

$("btn-lyric").addEventListener("click", () => $("lyric-panel").classList.toggle("hidden"));
$("btn-dl-song").addEventListener("click", () => {
  if (state.current < 0) return;
  if (state.kind === "online") downloadOnlineSong(state.current);
});
$("btn-dl-lyric").addEventListener("click", () => {
  if (state.current < 0) return;
  if (state.kind === "online") downloadOnlineLyric(state.current);
});

$("btn-sources").addEventListener("click", openDrawer);
$("btn-drawer-close").addEventListener("click", closeDrawer);
$("drawer-mask").addEventListener("click", closeDrawer);
$("btn-save-sources").addEventListener("click", saveSources);
$("btn-import-sources").addEventListener("click", () => $("import-file").click());
$("import-file").addEventListener("change", (e) => {
  importSourcesFile(e.target.files[0]);
  e.target.value = "";
});

audio.addEventListener("play", () => { $("btn-play").textContent = "❚❚"; });
audio.addEventListener("pause", () => { $("btn-play").textContent = "▶"; });
audio.addEventListener("timeupdate", () => {
  const cur = audio.currentTime || 0;
  const dur = audio.duration || 0;
  $("cur-time").textContent = fmtTime(cur);
  $("dur-time").textContent = fmtTime(dur);
  $("progress-fill").style.width = dur ? `${(cur / dur) * 100}%` : "0%";
  updateLyric(cur);
});
audio.addEventListener("ended", next);
audio.addEventListener("loadedmetadata", () => { $("dur-time").textContent = fmtTime(audio.duration || 0); });

$("progress").addEventListener("click", (e) => {
  if (!audio.duration) return;
  const rect = e.currentTarget.getBoundingClientRect();
  audio.currentTime = ((e.clientX - rect.left) / rect.width) * audio.duration;
});

// 初始化
loadSources().catch(() => {});
