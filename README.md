# MusicDL 音乐台

基于 [musicdl](https://github.com/CharlesPikachu/musicdl) 封装的聚合音乐台，提供两套形态：

- **桌面版**：PySide6 界面，多音源并行搜索、流式试听、批量下载、同步歌词、本地曲库管理。
- **Web 版**：FastAPI 后端 + 移动端页面，可打成 Docker 容器部署到 NAS，手机浏览器在局域网内试听、存歌、存词。

## 功能特性

### 桌面版
- 关键词多音源聚合搜索，逐源隔离，单源异常不拖垮整体。
- 试听走流式播放，不在本地落盘；勾选结果后批量下载，逐条显示进度。
- LRC 逐行同步高亮、当前句居中平滑滚动；歌词仅在手动保存时写入文件。
- 扫描下载目录下的音频，自动加载同名 `.lrc`，支持过滤与双击播放。
- 音源勾选、每源返回条数、下载目录、音量与循环模式可配置。

### Web 版
- SSE 逐源推送，哪个源先返回就先出结果，无需等待全部完成。
- 音频由服务端代理转发，支持 Range 拖动进度；直链与请求头只保留在服务端会话，不下发到浏览器。
- 手机端在线试听、保存歌曲与歌词，浏览已下载到 NAS 的本地曲库。
- 支持导入外部音源清单 JSON，与内置目录去重合并并持久保存。
- 深色移动优先界面，适配 iPhone Safari。

## 界面预览

### 桌面版

![桌面版界面](docs/images/desktop.png)

### 手机 Web 端

![手机 Web 端](docs/images/web-mobile.png)

### NAS 部署后的下载目录

![NAS 下载目录](docs/images/nas-downloads.png)

## 目录结构

```
.
├── main.py                  # 桌面版入口
├── requirements.txt         # 基础依赖 + Web 依赖
├── requirements-desktop.txt # 桌面版额外依赖（PySide6）
├── Dockerfile               # Web 版容器构建
├── docker-compose.yml       # 端口与目录挂载
├── settings.example.json     # 配置模板，复制为 settings.json 使用
├── 音源清单.json             # 内置音源目录（类名、中文名、分类、限制说明）
├── musicdl_gui/             # 封装层 + PySide6 桌面界面
│   ├── core.py              # 搜索 / 下载 / 本地库扫描 / 配置 / 歌词解析
│   └── app.py               # 桌面界面
├── musicdl_web/             # FastAPI 后端 + 手机端静态页面
│   ├── server.py
│   └── static/              # index.html / app.js / style.css
└── docs/
    ├── desktop-usage.md      # 桌面版使用说明
    ├── nas-deploy.md         # NAS / Docker 命令行部署说明
    └── fnos-gui-deploy.md    # 飞牛 OS 图形界面部署（无 SSH）
```

## 环境要求

- Python 3.11+
- Web 容器内已安装 ffmpeg，用于部分 HLS / 封装音频的探测与转封装
- 桌面版需要 PySide6（含 QtMultimedia）

## 快速开始

### 桌面版

```bash
python -m venv venv
# Windows
venv\Scripts\activate
# Linux / macOS
# source venv/bin/activate

pip install -r requirements.txt -r requirements-desktop.txt
python main.py
```

### Web 版（本地运行）

```bash
pip install -r requirements.txt
uvicorn musicdl_web.server:app --host 0.0.0.0 --port 8000
```

浏览器访问 `http://127.0.0.1:8000`。

### Web 版（Docker 部署）

```bash
docker compose up -d --build
```

默认映射 `8000:8000`，挂载 `Downloads`、`logs` 与 `settings.json`。局域网内手机浏览器访问 `http://NAS_IP:8000`。

- 有 SSH / 命令行：见 [docs/nas-deploy.md](docs/nas-deploy.md)。
- 只有飞牛 Docker 图形界面、无 SSH：见 [docs/fnos-gui-deploy.md](docs/fnos-gui-deploy.md)。

## 配置

首次运行会在项目目录生成 `settings.json`（该文件不纳入版本管理）。可先复制模板：

```bash
cp settings.example.json settings.json
```

| 字段 | 说明 |
|---|---|
| `download_dir` | 歌曲与歌词保存目录，留空使用程序默认 `Downloads` |
| `size_per_source` | 每个音源返回的条数 |
| `sources` | 启用的音源类名列表；留空使用程序内置默认音源 |
| `custom_sources` | 从外部清单导入的自定义音源，随配置持久保存 |
| `volume` | 桌面版默认音量 |
| `loop_mode` | 循环模式：`list` 列表循环 / `single` 单曲循环 |

## 音源清单

`音源清单.json` 内置音源只收录公开平台与开放 / CC 协议资源，字段含义：

- `musicdl`：音源类名，可直接用于 `MusicClient(music_sources=[...])` 或命令行参数
- `name` / `site`：中文名与官方站点
- `category`：国内主流 / 开放/免版权
- `note`：使用限制与来源说明

除内置清单外，可在桌面版「设置」或 Web 端音源抽屉里导入外部音源 JSON（格式与内置清单一致，兼容 `{"sources": [...]}` 或直接 `[...]`）。导入条目按类名去重合并，内置条目不被覆盖，自定义条目保存在 `settings.json` 的 `custom_sources` 中，下次启动自动加载。

部分音源能否返回高品质取决于各解析接口的实际返回；需要登录 cookies、网盘解析或额外解密工具的源未纳入内置清单。

## 接口一览（Web 版）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/config` | 读取音源清单、勾选状态、每源条数 |
| POST | `/api/config` | 保存音源勾选与条数 |
| POST | `/api/sources/import` | 导入外部音源清单 JSON，去重合并并持久化 |
| GET | `/api/search/stream?keyword=&size=` | SSE 逐源推送歌曲结果 |
| GET | `/api/lyrics?keyword=&size=` | 歌词搜索，仅返回带歌词条目 |
| GET | `/api/lyric/fetch?keyword=` | 顺序直取歌词 |
| GET | `/api/stream?sid=&idx=` | 代理音频流，支持 Range 拖动 |
| GET | `/api/download?sid=&idx=` | 下载歌曲到下载目录 |
| GET | `/api/lyric/save?sid=&idx=` | 保存歌词到下载目录 |
| GET | `/api/library` | 本地曲库列表 |
| GET | `/files/<路径>` | 下载目录内的静态文件 |

搜索会话 sid 只在服务端保存结果，30 分钟过期，过期后重新搜索即可。

## 免责声明

本项目仅用于 Python 音乐数据处理与界面学习研究。音源解析能力来自上游 musicdl 及其对应站点接口，请遵守相关站点服务条款与著作权法律法规，请勿用于商业用途或绕过付费、登录限制。下载的音频文件版权归原版权方所有。

## 许可证

[MIT](LICENSE)
