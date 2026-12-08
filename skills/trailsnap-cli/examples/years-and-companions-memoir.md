# 流年回忆录：围绕人像识别与共同足迹装订跨年岁月成书

> 在浏览器中直接打开成品体验：[**《流年记 · 岁月与同行人回忆录》**](demos/years-and-companions-memoir.html)  
> 效果包含：亚麻布面烫金封面翻开动效、同行人像关系筛选栏、2021—2025 四段人生篇章、以及“那年今日 · 跨年回响”对比专栏。

---

## 核心思路

旅行的风景之所以会发亮，很多时候是因为镜头里站着谁，或者举起相机的那个人身旁是谁。结合行影集的人像识别（`people`）与时间线能力，Agent 可以替你按**“一起走过的人 + 跨年人生章节”**装订出一本只属于你们的回忆录：

1. **梳理重要同行者**：用 `people list` 找出已命名的家人、伴侣、挚友及其出现频次 `face_count`。
2. **回溯共同走过的年岁与城市**：用 `photos list --people-id <ID> --order_by photo_time --all` 拉出某个人物（或多人物）跨年份的完整轨迹。
3. **提取“独行”与“同框”并行的双重视角**：既还原家人团圆与挚友公路片，也保留没有别人同框、独自站在雪山草甸的静谧篇章。
4. **编排跨年回响（那年今日）**：挑选不同年份同一季节或同一月份的瞬间并置，让时间跨度产生温柔的回响。

---

## 步骤拆解与 CLI 实操

### 1. 查询核心人物列表与同框体量

```bash
# 查看所有已命名人物及其照片数（需 people:read）
trailsnap people list --types named --all --format json

# 查看单个人物详情与时间线概要
trailsnap people info --id <PERSON_UUID> --format json
```

### 2. 按人物拉取跨年时间线与城市分布

```bash
# 按拍摄时间顺序列出与某位挚友/伴侣同行的全部瞬间
trailsnap photos list --people-id <PERSON_UUID> --order_by photo_time --all --format json

# 若想查多个人物（支持逗号分隔），也可锁定特定年份窗口
trailsnap photos list --people-id <ID1,ID2> --start-date 2021-01-01 --end-date 2025-12-31 --order_by memory_score --limit 50 --format json

# 查询单张详情中的 faces_identities（同框名单）与 narrative（AI 回忆配文）
trailsnap photos info --photo-id <PHOTO_UUID> --format json
```

### 3. 联动人物关系图谱与共同记忆（同一 `ts_` Token 可选）

如果同时需要统计“某人去过哪些城市排行”或“哪几位好友最常一起旅行”，可配合 [../reference.md](../reference.md) 中的只读接口：
- `GET /location-stats/person-places`：获取指定人物去过的所有城市与照片数量排行。
- `GET /relations/neighbors?root=person:<ID>&types=person,place,memory`：获取与该人物关联最紧密的其他人物、地点和记忆节点。
- `GET /relations/common-memories`：直接检索多人共同经历过的历史事件。

### 4. 按年份与同行人分章编纂回忆录脚本（Python 示例）

```python
import json
import subprocess
from collections import defaultdict
from pathlib import Path

def cli(args):
    out = subprocess.check_output(["trailsnap", "--format", "json", *args], text=True, encoding="utf-8")
    return json.loads(out)

people = sorted(cli(["people", "list", "--types", "named", "--all"]), key=lambda x: x.get("face_count", 0), reverse=True)
top_companions = people[:4]

memoir = []
for person in top_companions:
    photos = cli(["photos", "list", "--people-id", person["id"], "--order_by", "photo_time", "--all"])
    by_year = defaultdict(list)
    cities = set()
    for p in photos:
        year = (p.get("photo_time") or "未知")[:4]
        if p.get("address"):
            cities.add(p["address"].split("市")[0] + "市" if "市" in p["address"] else p["address"])
        by_year[year].append(p)

    highlights = []
    for yr in sorted(by_year.keys()):
        best = max(by_year[yr], key=lambda x: (x.get("description") or {}).get("memory_score", 0))
        info = cli(["photos", "info", "--photo-id", best["id"]])
        highlights.append({
            "year": yr,
            "photo_id": best["id"],
            "date": (best.get("photo_time") or "")[:10],
            "place": info.get("address") or best.get("address", ""),
            "quote": (info.get("description") or {}).get("narrative", ""),
        })

    memoir.append({
        "person_id": person["id"],
        "name": person["name"],
        "total_photos": len(photos),
        "city_count": len(cities),
        "yearly_highlights": highlights,
    })

Path("companions_memoir.json").write_text(json.dumps(memoir, ensure_ascii=False, indent=2), encoding="utf-8")
```

### 5. 将回忆录同步为相册或永久章节（可选）

```bash
# 1. 为最重要的同行人创建一个专属纪念相册
trailsnap albums create --name "流年记 · 与林夏走过的 9 座城" --type normal --description "2021—2025 岁月与同行人合集"
trailsnap albums photos add --id <ALBUM_ID> --photo-id <ID1,ID2,...>
trailsnap albums cover --id <ALBUM_ID> --photo-id <COVER_ID>
```

若拥有 `stories:write` 权限，还可以调用 `POST /memories` 与 `POST /chapters`（参见 [../reference.md](../reference.md)）直接在行影集“人生章节”中生成正式书册。
