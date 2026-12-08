# TrailSnap CLI 命令说明书

本文档详细说明 `trailsnap` CLI 的所有命令、参数、输出格式及对应的 Agent Token 权限要求。命令结构遵循 `trailsnap [全局参数] <command> <subcommand> [options]`。

> **全局参数**（可放在主命令前）：
> - `--format {json,pretty,table,ndjson,csv}`：输出格式（默认 `json`）
> - `--json-errors`：以 JSON 结构输出错误信息
> - `-v, --version`：查看版本号
>
> 注：多数子命令末尾也支持 `--format` 和 `--all`（自动翻页拉取全部结果）。

---

# 一、配置与诊断 (`config`)

| 子命令 | 功能 | 关键参数 | Token 权限 |
| --- | --- | --- | --- |
| `config set` | 保存访问地址与 Token 到本地 `.env` | `--url`, `--token` | 本地写入 |
| `config get` | 查看当前已配置的 URL 与脱敏 Token | 无 | 本地读取 |
| `config login` | 邮箱密码登录并换取 JWT | `--email`, `--password`, `[--url]` | 用户账号密码 |
| `config whoami` | 查看当前 Token 所属用户信息 | 无 | 无需额外 scope |
| `config test` | 测试服务器连通性与认证状态 | 无 | 无需额外 scope |

```bash
trailsnap config set --url http://localhost:3180 --token ts_xxxxxxxx
trailsnap config test
trailsnap config whoami
```

---

# 二、照片管理 (`photos`)

## 2.1 `photos list` — 多维检索照片（`photos:read`）

```bash
trailsnap photos list [options]
```

常用参数：
- 分页与拉取：`--skip N`（默认 0）、`--limit N`（默认 10）、`--all`（自动翻页拉取全部）
- 排序：`--order_by {memory_score,quality_score,photo_time}`（默认 `memory_score`）
- 媒体类型：`--image-type Camera,Screenshot,Other`
- 时间范围：`--start-date YYYY-MM-DD`、`--end-date YYYY-MM-DD`、`--start-time HH:MM:SS`、`--end-time HH:MM:SS`
- 关联维度（支持逗号分隔多值）：`--album-id`、`--people-id`、`--tag-id`
- 地理维度（支持逗号分隔）：`--city`、`--province`、`--scene`
- 设备维度（支持逗号分隔）：`--make`（品牌）、`--model`（型号）

## 2.2 `photos info` — 获取单张照片完整详情（`photos:read`）

```bash
trailsnap photos info --photo-id <UUID> [--format pretty]
```

返回字段包含精确拍摄地址 `address`、所属相册 `albums`、标签 `tags`、人脸身份 `faces_identities`，以及 AI 生成的 `description`、`memory_score`、`quality_score`、`narrative`。

## 2.3 `photos update` / `photos location-batch` / `photos tags` — 编辑元数据与标签（`photos:write`）

- 更新单张照片时间、描述或文件名：`trailsnap photos update --id <UUID> [--photo-time ...] [--description ...] [--filename ...]`
- 按 CSV 批量回填照片经纬度/地址：`trailsnap photos location-batch --csv <路径>`
- 照片标签操作：
  - `trailsnap photos tags list --photo-id <UUID>`（`photos:read`）
  - `trailsnap photos tags add --photo-id <UUID> --tag-id <UUID>`（`photos:write`）
  - `trailsnap photos tags remove --photo-id <UUID> --tag-id <UUID>`（`photos:write`）

## 2.4 `photos delete` / `photos trash` / `photos batch` — 删除与回收站（高危）

| 命令 | 功能 | 关键参数 | 所需权限 |
| --- | --- | --- | --- |
| `photos delete` | 软删除单张照片进回收站 | `--photo-id` | `photos:delete` |
| `photos batch delete` | 批量软删除进回收站 | `--ids id1,id2` `[--delete-file]` | `photos:delete` |
| `photos batch transfer` | 批量转移照片到指定相册/目录 | `--ids id1,id2` `--target-album` | `toolbox:execute` |
| `photos trash list` | 查看回收站列表 | `[--skip] [--limit] [--all]` | `photos:read` |
| `photos trash restore` | 从回收站恢复照片 | `--ids id1,id2` | `photos:delete` |
| `photos trash purge` | **永久销毁回收站照片** | `--ids id1,id2` | **仅限 JWT（禁止 `ts_` Token）** |

---

# 三、标签、相册与存储目录 (`tags` / `albums` / `folders`)

## 3.1 `tags list` — 查询分类标签（`photos:read`）

```bash
trailsnap tags list [--skip 0] [--limit 100] [--all] [--format table]
```

## 3.2 `albums` — 相册查询与管理

| 子命令 | 功能 | 关键参数 | 所需权限 |
| --- | --- | --- | --- |
| `albums list` | 列出相册 | `[--skip] [--limit] [--all]` | `albums:read` |
| `albums info` | 查看相册详情 | `--id` | `albums:read` |
| `albums photos list` | 列出相册内照片 | `--id` `[--skip] [--limit] [--all]` | `albums:read` |
| `albums create` | 创建相册 | `--name` `--type {normal,smart}` `[--description]` | `albums:write` |
| `albums update` | 更新相册信息 | `--id` `[--name] [--description] [--type]` | `albums:write` |
| `albums delete` | 删除相册（不删原图） | `--id` `[--yes]` | `albums:write` |
| `albums cover` | 设置相册封面 | `--id` `--photo-id` | `albums:write` |
| `albums photos add` | 向相册批量添加照片 | `--id` `--photo-id id1,id2` | `albums:write` |
| `albums photos remove` | 从相册移除照片 | `--id` `--photo-id` | `albums:write` |

## 3.3 `folders list` — 查询挂载的存储目录（`tasks:read`）

```bash
trailsnap folders list [--format pretty]
```

---

# 四、足迹与位置 (`locations`)

| 子命令 | 功能 | 关键参数 | 所需权限 |
| --- | --- | --- | --- |
| `locations list` | 统计各省/市/区/5A 景区照片分布 | `--level {city,province,district,scene}` `[--start-date] [--end-date] [--all]` | `photos:read` |
| `locations timeline` | 查询按时间与地点聚合的足迹时间轴 | `--level {city,province,district,scene}` `[--start-date] [--end-date] [--start-time] [--end-time] [--all]` | `photos:read` |
| `locations scenes list/info` | 查询景区列表或详情 | `[--start-date] [--end-date] [--all]` / `--id` | `photos:read` |
| `locations scenes create/update/delete` | 创建、修改或删除景区 | `--name` `[--level] [--province] [--city]` / `--id` | `photos:write` |

---

# 五、人物与人脸 (`people`)

| 子命令 | 功能 | 关键参数 | 所需权限 |
| --- | --- | --- | --- |
| `people list` | 查询人物列表 | `[--types named,unnamed,hidden] [--limit] [--all]` | `people:read` |
| `people info` | 查看人物详情 | `--id` | `people:read` |
| `people create / update / delete` | 新建、重命名或删除人物分组 | `--name` / `--id` | `people:write` |
| `people merge` | 将多个源人物合并至目标人物 | `--target <ID>` `--sources <id1,id2>` | `people:write` |
| `people cover` | 设置人物封面 | `--id` `--photo-id` | `people:write` |
| `people rescan` | 触发重新扫描匹配人物人脸 | `--id` | `people:write` |
| `people photos add / remove` | 向人物添加或移出照片 | `--id` `--photo-id id1,id2` | `people:write` |

---

# 六、媒体导出 (`medias`)

`medias get` 需要 `photos:read` 权限：

```bash
# 获取缩略图 / 原图可访问 URL（适合写入 Markdown 或 HTML）
trailsnap medias get --photo-id <UUID> --size medium --format url

# 获取 Base64 编码缩略图
trailsnap medias get --photo-id <UUID> --size small --format base64

# 下载原图到本地文件
trailsnap medias get --photo-id <UUID> --size large --format file --output ./output.jpg
```

---

# 七、后台任务 (`tasks`)

- **只读（`tasks:read`）**：`tasks list [--status] [--type] [--limit]`、`tasks info --id <UUID>`、`tasks status`、`tasks grouped`
- **调度与控制（`tasks:write`）**：
  - `tasks create --type <TYPE> [--payload-json '...' | --payload-file path]`
  - `tasks wait --id <UUID>`（轮询直至完成；内部读取状态，需 `tasks:read`）
  - `tasks cancel --id <UUID>`、`tasks retry --id <UUID>`
  - `tasks retry-all-failed [--types ...]`、`tasks clear-failed [--types ...]`
  - `tasks pause --category <CAT>`、`tasks resume --category <CAT>`

---

# 八、整理工具箱 (`toolbox`)

> 注意：`toolbox organize` 与 `toolbox rename` 会直接移动或重命名磁盘上的物理文件，需 `toolbox:execute` 权限，且务必先预览再由用户确认执行。

| 子命令 | 功能 | 关键参数 | 所需权限 |
| --- | --- | --- | --- |
| `toolbox duplicates scan / list` | 扫描或列出完全重复照片 | 无 | `toolbox:execute`（`list` 亦支持 `tasks:read`） |
| `toolbox similar scan / status / result / cancel` | 相似照片聚类扫描与管理 | `[--threshold 0.9]` / `--task-id` | 扫描/取消 `toolbox:execute`；查询支持 `tasks:read` |
| `toolbox cleanup list` | 列出低质量/建议清理照片 | `[--sort-by asc\|desc] [--limit] [--all]` | `toolbox:execute` 或 `tasks:read` |
| `toolbox organize preview-options / start / status` | 按时间/分类/人物/地点整理磁盘目录 | `--strategy {time,category,person,location}` `--target-root` `[--action copy\|move]` | 启动 `toolbox:execute` |
| `toolbox rename start / status` | 按模板批量重命名磁盘文件 | `--target-root` `[--template IMG_{date}_{time}]` | 启动 `toolbox:execute` |
| `toolbox time-from-filename start / status` | 从文件名解析并回填拍摄时间 | `--target-root` `[--only-missing-metadata] [--make] [--model] [--time-mode auto\|custom]` | 启动 `toolbox:execute` |


---

# 九、进阶数据接口联动（复用 CLI .env 中的 `ts_` Token）

除 `trailsnap` 原生子命令外，外部脚本可直接读取同一 `.env` 文件中的 `TRAILSNAP_API_URL` 与 `TRAILSNAP_API_TOKEN`（`Bearer ts_...`），调用已对外部令牌开放的核心分析、票夹、图谱与创作接口。

## 1. 跨平台读取 CLI 凭证（Python 示例）

```python
import os
from pathlib import Path
import requests

def load_trailsnap_client():
    env_path = (
        Path(os.environ.get("APPDATA", "")) / "trailsnap" / ".env"
        if os.name == "nt"
        else Path.home() / ".config" / "trailsnap" / ".env"
    )
    cfg = {}
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                cfg[k.strip()] = v.strip().strip('"').strip("'")
    base_url = cfg["TRAILSNAP_API_URL"].rstrip("/")
    headers = {"Authorization": f"Bearer {cfg['TRAILSNAP_API_TOKEN']}"}
    return base_url, headers
```

## 2. 已授权的只读分析接口（需 `photos:read`）

| 接口路径 | 核心用途 | 关键参数 / 返回字段 | 创意联动场景 |
| --- | --- | --- | --- |
| `GET /stats/emotion-calendar` | 每日照片情绪与色彩聚合 | 返回日期维度的情绪倾向与频次 | 年度情绪年轮、四时手账心情底色 |
| `GET /stats/heatmap` | 每日拍摄密度热力图 | 按日历返回拍摄数量 | 年度拍摄节奏对比 |
| `GET /ocr?photo_id=<UUID>` | 单张照片 OCR 识别文本 | 返回 `count`、`records`（文字框与识别内容） | 旅行店招/路牌回忆注脚 |
| `GET /ticket-wallet` | 个人高铁/航班电子票夹 | 火车票含 `train_code`、`carriage`、`seat_num`、`total_mileage`、`stop_stations` 等 | 旅行册车票凭证插页 |
| `GET /locations/time-compare` | 同一地点跨时间对比照片 | 按位置聚集不同年份的影像 | 那年今日、旧地重游前后对照 |
| `GET /locations/trajectory` | 时序空间移动轨迹 | 按时间排序的经纬度与地点节点 | 山海行旅地图弧线串联 |
| `GET /location-stats/places` | 城市/区域足迹统计 | 各地照片数与经纬度中心点 | 中国点阵足迹地图点亮 |
| `GET /location-stats/person-places` | 特定人物去过的地点排行 | 人物维度足迹分布 | 回忆录“共同走过的城市”清单 |
| `GET /relations/neighbors` | 人物与地点/记忆关联邻接 | `?root=person:<id>&types=person,place,memory` | 发掘最常与谁同行看风景 |
| `GET /relations/common-memories` | 多人共同经历的记忆集合 | 人物 ID 组合查询共同事件 | 挚友/伴侣/家庭回忆录策展 |
| `GET /memories` | 记忆事件流列表 | 记忆标题、时间窗、关联照片与故事 | 个人年度回忆录骨架 |
| `GET /agent/artifacts` | 获取 AI 策展产物列表与详情 | `GET /agent/artifacts/{id}` 与 `/export/html` | 读取草稿并二次排版导出 |

## 3. 已授权的创作与关联写接口（需 `stories:write`）

| 接口路径 | 核心用途 | 请求要点 | 说明 |
| --- | --- | --- | --- |
| `POST /memories` | 创建一条新记忆故事 | 传入标题、时间、地点、叙事与关联照片 ID | 将散落照片升格为结构化记忆卡片 |
| `POST /chapters` | 创建人生篇章 | 组织跨月/跨年的阶段性主题篇章 | 配合 `memories` 编排流年回忆录 |
| `PUT /moments/day-captions/{day}` | 为指定日期撰写手记导语 | 路径参数 `day`（如 `YYYY-MM-DD`） | 给时间轴的某一天补全日记旁白 |
| `POST /ticket-wallet/links` | 将车票/机票关联到相册或记忆 | `{"tickets":[{"type":"train","id":...}],"context_kind":"album"\|"memory","context_id":...,"linked":true}` | 实现"车票即相册入口"的沉浸串联 |
| `PUT /agent/artifacts/{artifact_id}` | 更新已有 AI 策展产物内容 | 更新标题、HTML/Markdown 正文或配置 | 将外部 Agent 生成的手账/画册回写平台 |
| `POST /agent/artifacts/{artifact_id}/share` | 为产物开启公开访问链接 | 返回 `share_path`；取消分享可调 `DELETE /agent/artifacts/{artifact_id}/share` | 一键生成可分享链接发给同行亲友 |

> **权限说明**：`GET /guess-city/*` 等前端专用互动接口当前未纳入外部 `ts_` Token 白名单；如要基于地点出题或按地区串联，请使用 `trailsnap locations list`、`trailsnap photos list` 与 `/locations/time-compare` 在本地完成筛选（示例见 [years-and-companions-memoir.md](examples/years-and-companions-memoir.md)）。
