# NAS / Docker 部署说明（Web 版）

把 musicdl 封装成 Docker 容器在 NAS 上运行，手机用浏览器访问，在线试听、下载歌曲和歌词。本方案按**局域网**使用设计，不暴露到公网。

## 1. 组成

| 部分 | 位置 | 说明 |
|---|---|---|
| Web 后端 | `musicdl_web/server.py` | FastAPI 服务，搜索、代理流、下载、歌词落盘 |
| Web 前端 | `musicdl_web/static/` | 手机浏览器页面，搜索列表、播放条、同步歌词 |
| 封装层 | `musicdl_gui/core.py` | 复用桌面版的搜索、歌词、下载、LRC 解析逻辑 |
| 打包文件 | `Dockerfile`、`docker-compose.yml`、`requirements.txt` | 容器构建与端口、目录挂载 |

容器内已安装 ffmpeg，用于部分 HLS / 封装音频的探测与转封装。

## 2. 部署前确认

- NAS 已安装「容器」（Docker）应用。
- NAS 能正常访问外网音乐站点；手机与 NAS 连同一个局域网。
- 8000 端口未被其他服务占用（占用了可在 `docker-compose.yml` 里改左侧端口，例如 `8001:8000`）。

## 3. 目录与挂载

| 容器路径 | 宿主机路径 | 说明 |
|---|---|---|
| `/app/Downloads` | `./Downloads` | 歌曲、歌词落盘目录，持久保留 |
| `/app/logs` | `./logs` | 运行日志 |
| `/app/settings.json` | `./settings.json` | 勾选的音源、每源条数等配置 |
| `/app/音源清单.json` | 镜像内置 | 内置音源目录，一般不用改 |

## 4. 部署步骤

1. 把项目目录上传到 NAS 共享目录，例如 `/vol1/docker/musicdl-web`。`venv`、历史 `Downloads` 大文件不用上传。
2. SSH 登录 NAS，进入项目目录：

   ```bash
   cd /vol1/docker/musicdl-web
   ```

3. 首次部署先确认 `settings.json` 存在，内容为 `{}`。如果该路径不存在，Docker 会把它当成目录挂载，导致配置写不进去：

   ```bash
   [ -f settings.json ] || echo '{}' > settings.json
   ```

4. 构建并启动容器：

   ```bash
   docker compose up -d --build
   ```

5. 在 NAS「容器」页面确认 `musicdl-web` 状态为 Up；端口映射为 `8000:8000`。
6. 查看 NAS 内网 IP（NAS 控制台「网络」或路由器后台），手机 Safari 打开：

   ```
   http://NAS_IP:8000
   ```

## 5. 手机端使用

![NAS 下载目录](images/nas-downloads.png)

- **搜歌曲**：关键词多源并行搜索，结果边搜边出；每行展示歌手、来源、格式、大小、时长。点「播放」在线试听，音频只走代理流转发，不在 NAS 落盘；「存歌」才把歌曲写入 NAS `Downloads` 并下发手机保存，「存词」保存同名 `.lrc`。
- **搜歌词**：只列出带歌词的条目。
- **本地曲库**：浏览已下载到 NAS 的音频，可直接播放、补存歌词。
- **歌词**：逐行高亮，当前唱的一句居中并自动滚动；点某一句可跳转到对应位置。
- **音源管理**：右上角「音源」，勾选启用的音源、调整每源条数，保存后生效；抽屉里「导入清单」可上传外部音源 JSON，与内置目录去重合并并持久保存。
- **下载到手机**：接口以附件流（`application/octet-stream`）交付，iOS Safari 点「存歌 / 存词」一般直接进入下载，可在「文件」App 的下载项里找到；若个别机型仍先打开预览页，用页面底部「分享 → 存储到文件」存到手机「文件」App。歌曲和歌词在 NAS 上也保留一份副本，存放在 `Downloads` 目录，同名 `.lrc` 与歌曲同目录。

## 6. 日常运维

```bash
# 查看容器实时日志
docker logs -f musicdl-web

# 重启容器
docker compose restart

# 停止 / 停止并删除容器
docker compose stop
docker compose down

# 更新代码后重新构建
docker compose up -d --build
```

- 业务日志在宿主机 `./logs/musicdl_gui.log`。
- 备份只需保留 `Downloads` 目录和 `settings.json` 文件。

## 7. 后端接口（便于二次开发）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/config` | 读取音源清单、勾选状态、每源条数 |
| POST | `/api/config` | 保存音源勾选与条数 |
| POST | `/api/sources/import` | 导入外部音源清单 JSON，去重合并并持久化 |
| GET | `/api/search/stream?keyword=&size=` | SSE 逐源推送歌曲结果，完成后下发会话 sid |
| GET | `/api/lyrics?keyword=&size=` | 歌词搜索，仅返回带歌词条目 |
| GET | `/api/lyric/fetch?keyword=` | 网易云 → QQ → 酷狗顺序直取歌词 |
| GET | `/api/stream?sid=&idx=` | 代理音频流，支持 Range 拖动进度 |
| GET | `/api/download?sid=&idx=` | 下载歌曲到 `Downloads` |
| GET | `/api/lyric/save?sid=&idx=` | 保存歌词到 `Downloads`，与歌曲同目录 |
| GET | `/api/library` | 本地曲库列表（含歌词是否存在） |
| GET | `/files/<路径>` | 下载目录内的静态文件 |

会话 sid 只在服务端保存搜索结果，直链和请求头不下发到浏览器；会话 30 分钟过期，过期后重新搜索即可。

## 8. 常见问题

- **页面打不开**：先确认容器状态 Up、8000 端口未被占用、手机和 NAS 在同一局域网；容器日志用 `docker logs musicdl-web` 查看。
- **在线播放无声**：多半是该源直链已失效或需要登录 cookies；换一首或换个音源试听。本地曲库能正常播放，就说明服务和网络链路没问题。
- **搜索一直出结果**：部分音源接口响应慢，结果是边搜边出；长时间无响应的源可以在「音源」管理里取消勾选，搜索会更快。
- **文件存到哪里**：NAS 项目目录的 `Downloads` 下；手机端通过 Safari 分享按钮存到「文件」App。
- **外网访问**：本方案按局域网设计。外网使用需要另行配置反向代理、内网穿透并加上访问密码，不建议把端口裸暴露到公网。
- **付费 / 无损**：能否拿到高品质取决于各音源背后的解析接口；部分源的 FLAC 走夸克网盘，需要在 musicdl 层配置 `quark_parser_config` cookies，容器内暂未接入。
