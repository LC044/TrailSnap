---
name: trailsnap-cli
description: 操作 TrailSnap（行影集）命令行工具 trailsnap，围绕图库中的足迹与地图、春夏秋冬四时时间轴、分类标签与场景、人像识别与同行人故事，制作日记本、山海行旅册、流年回忆录与风物画册等有温度的图文作品。
---

# TrailSnap CLI Skill

使用 `trailsnap` CLI 访问本地或远程 TrailSnap（行影集）图库，挖掘相册中沉睡的**山海足迹、四时流转、人像故事与风物分类**，替用户编纂值得长久保存的日记本、旅行地图册、回忆录与个人摄影画集。

## 1. 环境与凭证定位

- 首次使用请先通过 `trailsnap -v` 检查安装（未安装参见 [install.md](install.md)），并用 `trailsnap config set --url <URL> --token <TS_TOKEN>` 完成配置（切勿将 Token 输出到日志或提交到仓库）。
- CLI 配置文件默认位于：
  - **Windows**：`%APPDATA%\trailsnap\.env`
  - **macOS / Linux**：`~/.config/trailsnap\.env`
- 核心环境变量：`TRAILSNAP_API_URL`（服务端地址）与 `TRAILSNAP_API_TOKEN`（`ts_` 前缀 Agent Token）。
- 全局输出参数：`--format {json,pretty,table,ndjson,csv}`、`--json-errors`、`-v / --version`。
- 推荐使用 `--format json` 供脚本或 Agent 解析，配合 `--all` 或分页参数拉取完整结果。

## 2. 相册里最珍贵的五大素材维度

| 素材维度 | 核心 CLI 命令与参数 | 能创作出什么 |
| --- | --- | --- |
| **山海足迹与地图** | `locations list --level {province,city,district,scene}`、`locations timeline --level city` | 跨越千山万海的中国足迹星图、多城旅行手账与 5A 景区纪念邮戳墙 |
| **春夏秋冬与时间轴** | `photos list --start-date ... --end-date ... --image-type Camera --order_by memory_score` | 按二十四节气或四季分章的实体双页日记本、年度回顾长卷 |
| **风物分类与场景** | `tags list`、`photos list --tag-id ...`、`photos list --scene ...`、`--order_by quality_score` | 按雪山、江海、古镇、烟火等母题编排的美术馆级个人摄影选集 |
| **人像与同行故事** | `people list --types named`、`photos list --people-id <id> --order_by photo_time` | 围绕伴侣、家人、挚友与独行时光装订而成的跨年精装回忆录 |
| **故事手记与真实照片** | `photos info --photo-id <UUID>`（提取 `address`、`tags`、`faces_identities`、`description.narrative`）、`medias get` | 将真实高清图片连同天气、地点、同伴与温暖配文放进可打印的纸本页面 |

> 除了原生 CLI，脚本还可复用同一 `.env` 中的 `ts_` Token 调用精选分析与创作接口（如 `GET /location-stats/person-places`、`GET /relations/common-memories`、`GET /locations/time-compare`、`POST /memories`、`PUT /moments/day-captions/{day}` 等），详见 [reference.md](reference.md#九进阶数据接口联动复用-cli-env-中的-ts_-token)。

---

## 3. 图文纪念册创作准则

为用户制作日记本、旅行册、回忆录或摄影画集时，请遵守以下原则：
1. **成品即礼物，拒绝工程感**：输出的 HTML/Markdown 作品中，**不要**出现终端命令、代码片段、`CLI Demo` 标识或后台仪表盘图表；把页面做成温暖、可静下心翻阅的书本、手账或画册。
2. **必须嵌入真实照片**：通过 `trailsnap medias get --format file`（生成可离线发送给亲友的自包含目录）或 `--format url` 获取真实照片，并结合 `photos info` 中的地点、时间、人物与 `narrative` 写出真实自然的文字。
3. **纸本质感与人文版式**：推荐宣纸/棉纸暖白底色、衬线书刊标题字体、节气邮戳或经纬度铭牌，配合灯箱大图放大查看与 `@media print` 打印样式，方便随时导出 PDF 收藏。

---

## 4. 创意示例与可交互成品馆

以下实战剧本与可直接用浏览器打开的真实图文成品均位于 [`examples/`](examples/) 与 [`examples/demos/`](examples/demos/)：

| 作品名称 | 聚焦的用户资产 | 实战教程 | 可直接打开的 HTML 成品 |
| --- | --- | --- | --- |
| **国庆七日江南环线** | 足迹时间轴 + 日记编排入门 | [simple.md](examples/simple.md) | — |
| **《四时手账 · 岁时风物日记本》** | 春夏秋冬时间窗 + 风物分类 + 节气手记 | [four-seasons-journal.md](examples/four-seasons-journal.md) | [four-seasons-journal.html](examples/demos/four-seasons-journal.html) |
| **《山海行旅册 · 足迹地图集》** | 省市/5A景区足迹 + 中国点阵星图 + 路线画册 | [mountains-and-seas-atlas.md](examples/mountains-and-seas-atlas.md) | [mountains-and-seas-atlas.html](examples/demos/mountains-and-seas-atlas.html) |
| **《流年记 · 岁月与同行人回忆录》** | 人像识别 + 跨年人生章节 + 那年今日回响 | [years-and-companions-memoir.md](examples/years-and-companions-memoir.md) | [years-and-companions-memoir.html](examples/demos/years-and-companions-memoir.html) |
| **《人间风物志 · 分类珍藏画册》** | 分类标签 + 景区/画质精选 + 拾光画廊墙 | [curated-life-anthology.md](examples/curated-life-anthology.md) | [curated-life-anthology.html](examples/demos/curated-life-anthology.html) |

## 5. 完整命令参考

- 全量命令组（`config` / `photos` / `tags` / `albums` / `folders` / `locations` / `people` / `medias` / `tasks` / `toolbox`）、所需权限 scope 与进阶 REST 接口清单，请查阅 [reference.md](reference.md)。
