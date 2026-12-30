# TrailSnap Backend Service

TrailSnap 的后端核心服务，基于 FastAPI 构建，负责业务逻辑处理、数据存储与检索、以及与 AI 服务的交互。

## 目录
1. [前置条件](#前置条件)
2. [快速开始](#快速开始)
3. [数据库配置](#数据库配置)
4. [配置说明](#配置说明)
5. [开发指南](#开发指南)

## 前置条件

生产部署推荐 PostgreSQL + `pgvector`。本地网页调试也可使用 SQLite；SQLite
只改变 Server 的持久化方式，Vue 网页仍通过 HTTP API 访问 Server。

### 数据库启动 (Docker Compose)

推荐使用 Docker Compose 启动数据库，已配置好 `pgvector` 环境。

1. **配置文件**: 参考[`docker-compose-pg.yml`](../../docker-compose/docker-compose-pg.yml)。

3. **启动命令**:
   ```bash
   docker-compose -f docker-compose-pg.yml up -d
   ```

## 快速开始

### 1. 安装依赖

Python 版本要求: >=3.10 (推荐使用 3.12)

推荐使用 `uv` 包管理器：
```bash
pip install uv
uv sync
```

### 2. 环境变量配置

在 `package/server/data` 目录下创建 `.env` 文件，写入以下配置：

```env
# 主数据库 (根据实际情况修改 host, user, password)
DB_URL=postgresql://msi:msi4090@localhost:5532/trailsnap

# 铁路数据库
RAILWAY_DB_URL=postgresql://msi:msi4090@localhost:5532/railway

# AI 服务地址
AI_API_URL=http://127.0.0.1:8001
```

本地无 PostgreSQL 调试时可改为：

```env
# TS_DB_URL 优先于兼容变量 DB_URL
TS_DB_URL=sqlite:///./data/trailsnap.sqlite
# Railway 仍有独立数据库配置
RAILWAY_DB_URL=sqlite:///./data/railway.sqlite
AI_API_URL=http://127.0.0.1:8001
```

`start.py` 会根据 URL 方言自动选择迁移：PostgreSQL 使用 `alembic/`，SQLite
使用 `alembic_sqlite/`。更换 URL 后必须重启 Server；这不是运行中热切换。

### 3. 运行服务

建议使用 `start.py` 脚本启动服务，它会自动执行以下操作：
1. 检查数据库连接
2. 自动创建数据库（如果不存在）
3. 启用 pgvector 扩展
4. 执行 Alembic 数据库迁移
5. 导入景区数据并启动 Uvicorn 服务
6. 在后台初始化 Railway 模块数据库和导入铁路数据

铁路数据导入期间，登录、首次注册和其他主服务接口可正常使用；铁路接口返回
HTTP 503 和“铁路数据正在初始化”的提示。可通过 `/api/railway/status` 查看
`pending`、`ready` 或 `failed` 状态。导入成功后保存完成标记；中断或失败后，
重启服务会补齐缺失记录，不清空已有铁路数据。失败详情见服务器日志。

如果前端先于 API 启动，登录和注册页会提示连接状态并自动重试；API 可用后，
尚无用户的服务会自动进入注册页。

```bash
# 启动服务（包含自动初始化和迁移），需要在任务管理器手动关闭进程
python -m uv run start.py
```

如果你是在开发环境中需要热重载，可以手动运行：

```bash
# 每次热重载都会先执行数据库迁移，避免拉取新代码后仍使用旧表结构
python -m uv run start.py --reload --reload-dir app --reload-dir alembic --reload-dir alembic_sqlite
```

关闭或热重载时最多等待现有请求 15 秒，随后取消未结束的请求，避免长连接使旧进程一直等待、阻止新进程接收请求。`start.py` 和桌面启动入口也使用此上限。

启动后访问 Swagger 文档: http://localhost:8000/docs

### 外部图库自动扫描

服务启动约 30 秒后会为已注册的外部图库安排一次增量扫描。运行期间，文件监控会合并短时间内的变动并安排增量扫描。监控不可用时会降低频率检查图库，离线目录会保留照片记录。扫描可在任务管理页查看。

两项功能默认开启。「自动监控文件夹变动」（`watch_external_galleries`）可由管理员在「设置 → 照片文件夹」中直接开关并即时生效；也可在服务数据目录的 `system_config.json` 中将 `scan_on_startup` 或 `watch_external_galleries` 设为 `false`。启动扫描补录新增文件，已有局部扫描时会等待其完成。运行期监控将已见过的挂载记录保存在数据目录的 `gallery-watch/` 下。首次启用时，已有索引但当前无法确认的文件会保留记录，直到再次看到原文件或由用户手动确认清理。

## 数据库迁移

本项目使用 **Alembic** 进行数据库版本控制。

- **初始化/生成迁移脚本**:
  ```bash
  alembic revision --autogenerate -m "描述"
  ```
- **执行迁移**:
  ```bash
  alembic upgrade head
  ```

SQLite 的迁移说明和命令见 [`alembic_sqlite/README.md`](alembic_sqlite/README.md)。

## 一日一帧影片生成

选帧和日历功能不依赖编码器。生成预览及 MP4 需要 FFmpeg、同目录或 PATH 中的 FFprobe、libx264 编码器和中文字体；Docker 镜像已包含软件编解码版 FFmpeg 与 Noto 简体中文常规字体。

Docker 中的视频尺寸、时长和缩略图由 FFprobe/FFmpeg 读取，不重复安装 OpenCV；原生及桌面环境继续支持 OpenCV。镜像保留常用视频解码器和所需滤镜，省去设备采集、图形播放和 GPU 加速依赖。离线定位种子在镜像中压缩保存，首次启动解压到持久数据目录；用户删除后的行为保持不变。镜像精简的测量口径和验证结果见[优化记录](../../doc/server_image_optimization.md)。

原生部署可以设置 `TS_FFMPEG_PATH` 为 FFmpeg 可执行文件完整路径，设置 `TS_VIDEO_FONT` 为中文 TTF/TTC/OTF 字体文件路径，配置后重启服务。未配置字体时会尝试 Windows 微软雅黑、macOS 苹方和 Linux Noto CJK。缺少依赖时，制作页会显示原因并禁用生成。

生成任务使用持久任务队列；预览和作品文件写入应用数据目录的 `users/<user-id>/daily-frame/`。输出为静音 H.264 MP4、30 fps，每个有效日期一秒；源素材在生成前及发布前都进行权限和可用性检查。

## 目录结构

铁路参考数据统一由 `resources/railway-history/` 的版本化快照离线初始化，并可从 GitHub 增量更新；不再打包或导入铁路 CSV。`resources/railway-stations.json` 补充站点行政区资料和旧名，用户已有铁路数据保留。按乘车日期查询及更新内置快照的命令见[铁路历史数据说明](../../doc/railway_history.md)。

- `app/`: 应用代码
  - `api/`: 路由接口
  - `core/`: 核心配置
  - `crud/`: 数据库操作
  - `db/`: 数据库模型
  - `schemas/`: Pydantic 验证模型
  - `service/`: 业务服务
- `alembic/`: Alembic 数据库迁移配置
- `railway/`: 铁路数据相关逻辑
- `data/`: 配置文件与数据存储
- `reverse_geocode/`: 逆地理编码服务

### 飞牛环境标识

设置 `TS_FNOS=1`（也支持 `true`、`yes`、`on`）可启用飞牛环境标识。外部图库候选接口返回 `deployment: fnos`，网页提供飞牛运行设置的接入指引；默认返回 `server`，保留通用 Docker 说明。飞牛 `.fpk` 已自动注入此变量。此标识只控制引导文案，不改变文件权限。
