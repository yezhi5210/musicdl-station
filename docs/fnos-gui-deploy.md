# 飞牛 OS 图形界面部署（无 SSH）

适用场景：NAS 上没有开放 SSH / 命令行权限，只能通过飞牛 Docker 图形界面完成部署。项目目录为 `/vol1/1000/Docker/music-fnos`。

整套流程不敲命令，全部在文件管理和 Docker 应用里点选完成。

## 一、先核对目录文件

在文件管理打开 `/vol1/1000/Docker/music-fnos`，目录内应包含以下文件和文件夹：

| 文件 / 目录 | 用途 |
|---|---|
| `Dockerfile` | 镜像构建脚本，安装基础环境、ffmpeg 与 Python 依赖 |
| `docker-compose.yml` | 项目编排：容器名、端口、目录挂载、重启策略 |
| `requirements.txt` | Python 依赖清单（musicdl、FastAPI、uvicorn、requests） |
| `音源清单.json` | 内置音源目录 |
| `musicdl_gui/` | 封装层：搜索、下载、歌词解析、配置读写 |
| `musicdl_web/` | Web 后端 `server.py` 与 `static/` 手机端页面 |

容器构建只读取上面这些；`main.py`、桌面界面、说明文档、许可证等文件放在目录里不影响构建。

**版本核对**：`音源清单.json` 里应为 16 个内置音源（国内主流 10 个 + 开放/免版权 6 个）。如果目录里是较早的打包快照，建议用最新代码重新上传覆盖，避免旧清单里残留已失效音源。

## 二、目录内做两项准备

1. **`settings.json` 必须是一个文件，不是文件夹**
   - 确认目录下存在 `settings.json`，用文本打开内容为 `{}`。
   - 这个文件被挂载进容器保存音源勾选等配置。如果部署前该路径不存在，Docker 会把它当成空目录自动创建，容器内配置就写不进去；发现被建成文件夹时，先删掉文件夹，再新建内容为 `{}` 的 `settings.json`。
2. **`Downloads`、`logs` 两个空文件夹**
   - 分别用于保存下载的歌曲歌词和运行日志。可以提前在目录里建好；不建也没关系，容器首次运行会自动创建。

## 三、启动 Docker 服务

1. 打开桌面的 **Docker** 应用，默认停在「概览」页。
2. 打开右侧 **Docker 服务** 开关；若提示选择存储位置，选一块有剩余空间的磁盘目录。
3. 「开机自动开启」按需打开：希望 NAS 重启后容器自动起来，就打开。
4. 等概览状态从「服务未启动」变为运行状态，左侧「容器」「Compose」等菜单可用。

## 四、用 Compose 创建项目

1. 左侧菜单进入 **Compose**，点 **新建项目**（创建项目）。
2. **项目名称** 填 `musicdl-web`（名字自定义即可）。
3. **路径** 选择 `/vol1/1000/Docker/music-fnos`——选 `docker-compose.yml` 所在的这个文件夹，不要选到它下面的子目录。
4. 界面提示「所选择的路径已包含 docker-compose 配置文件」时，确认创建。

## 五、构建镜像

项目创建后，在项目条目上点 **构建**（Build）。`docker-compose.yml` 里 `build: .` 会读取目录内的 `Dockerfile` 自动完成镜像构建，过程依次是：

1. 拉取基础镜像 `python:3.11-slim`；
2. 安装 ffmpeg（部分 HLS / 封装音频的探测与转封装需要）；
3. 按 `requirements.txt` 安装 Python 依赖；
4. 复制 `musicdl_gui`、`musicdl_web` 和音源清单到镜像内。

首次构建需要几分钟到十几分钟，耗时主要取决于 NAS 网络拉取基础镜像和依赖的速度。构建过程中不要关闭 Docker 应用；进度和报错可以在项目构建窗口或容器详情的日志里查看。

## 六、启动容器

构建完成后启动该 Compose 项目，容器按编排自动创建并运行。确认以下配置与 `docker-compose.yml` 一致：

| 配置项 | 值 |
|---|---|
| 容器名 | `musicdl-web` |
| 端口映射 | `8000:8000`（宿主机 8000 → 容器 8000） |
| 挂载 1 | `./Downloads` → `/app/Downloads` |
| 挂载 2 | `./logs` → `/app/logs` |
| 挂载 3 | `./settings.json` → `/app/settings.json` |
| 重启策略 | `unless-stopped`（容器异常退出或 NAS 重启后自动拉起） |

## 七、访问页面

1. 在 NAS 控制面板「网络」里查看内网 IP，或从路由器后台已设备列表里找到这台 NAS。
2. 手机和电脑连接与 NAS 同一个局域网，浏览器打开：

   ```
   http://NAS_IP:8000
   ```

3. 页面打开后即可搜歌、在线试听、存歌存词；右上角「音源」可勾选音源、调整每源条数，也可导入外部音源清单 JSON。

## 八、日常运维（图形界面）

- **启停 / 重启 / 删除**：左侧「容器」列表里找到 `musicdl-web`，右键或操作栏选择对应动作。
- **看日志**：容器详情里的「日志」页，启动报错、搜索失败原因都在这里排查。
- **更新代码**：在文件管理替换目录内的源码文件，回到 Compose 项目重新构建并启动即可，`Downloads` 和 `settings.json` 不受影响。
- **备份**：保留目录下的 `Downloads` 文件夹和 `settings.json` 文件，就是全部个人数据和配置。

## 九、常见问题

- **页面打不开**：先看容器是否处于运行状态；确认宿主机 8000 端口没被其他服务占用；手机和 NAS 必须在同一局域网。容器日志里有报错先按报错排查。
- **8000 端口被占用**：用文件管理编辑 `docker-compose.yml`，把左侧端口改成未占用的，例如 `8001:8000`，保存后重新构建并启动，访问地址端口同步改成 8001。
- **构建卡在下载基础镜像**：NAS 网络拉取 `python:3.11-slim` 较慢时，可先在「镜像仓库」里搜索并拉取该基础镜像，再回到 Compose 项目构建；仍失败则检查 NAS 外网连通性。
- **配置保存不上**：检查宿主机 `settings.json` 是文件而不是文件夹；被误建成文件夹就删除后新建内容为 `{}` 的文件，再重启容器。
- **搜索不到结果 / 播放无声**：多为对应音源直链失效或该站点当前不可达，换一首或换个音源试听；本地曲库能正常播放，说明服务和网络链路没问题。
- **外网访问**：本方案按局域网使用设计。需要外网访问时，另配反向代理或内网穿透并加上访问密码，不建议把 8000 端口直接暴露到公网。

## 附：编排文件与构建脚本说明

`docker-compose.yml`：

```yaml
services:
  musicdl-web:
    build: .
    container_name: musicdl-web
    restart: unless-stopped
    ports:
      - "8000:8000"
    volumes:
      - ./Downloads:/app/Downloads
      - ./logs:/app/logs
      - ./settings.json:/app/settings.json
    environment:
      - TZ=Asia/Shanghai
```

- `build: .`：以当前目录的 `Dockerfile` 构建镜像。
- `ports`：冒号左侧是 NAS 端口，可改；右侧容器内端口固定 8000，不要改。
- `volumes`：左侧是 NAS 项目目录下的相对路径，右侧容器内路径保持不变。
- `TZ`：容器时区，对齐北京时间。

`Dockerfile` 基础步骤：基于 `python:3.11-slim`，安装 ffmpeg，安装 `requirements.txt` 依赖，复制源码与音源清单，启动命令为 `uvicorn musicdl_web.server:app --host 0.0.0.0 --port 8000`。
