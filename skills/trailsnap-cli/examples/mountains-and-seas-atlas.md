# 山海行旅册：用省市景区足迹与时间轴制作中国地图旅行画册

> 在浏览器中直接打开成品体验：[**《山海行旅册 · 千山万海足迹地图集》**](demos/mountains-and-seas-atlas.html)  
> 效果包含：真实中国点阵足迹星图与南海诸岛插图、跨城旅途光弧、点击城市浮现拍立得明信片并直达当日图文画册，附 5A 景区纪念邮戳墙。

---

## 核心思路

走过的路如果不连成线，就只是孤零零的文件夹。利用 `trailsnap locations` 家族命令，我们可以一次性提取**点亮过的省份、抵达城市、解锁的 5A 景区、以及按时间顺序串起来的跨城行程轨迹**，再为每一程配上代表照片与文学化游记，做一本属于自己的“山海行旅地图集”：

1. **清点足迹版图**：用 `locations list --level province/city/scene` 分别统计省份、城市与 5A 景区解锁数。
2. **还原真实行旅路线**：用 `locations timeline --level city --all` 把跨天连续出行自动切分成一条条有起止日期的旅程（例如苏州 → 黄山 → 景德镇 → 舟山）。
3. **抽取每座城市的招牌画面**：按 `--city` 或 `--scene` 过滤出该站记忆分最高的照片，配以经纬度坐标与城市手记。
4. **回存为旅程相册**：为每条大路线在行影集中自动创建实体相册，作为旅行归来的永久档案。

---

## 步骤拆解与 CLI 实操

### 1. 拉取省份、城市与 5A 景区三维足迹统计

```bash
# 查看已点亮的省份分布
trailsnap locations list --level province --all --format json

# 查看抵达的城市分布
trailsnap locations list --level city --all --format json

# 查看已经解锁的 5A 景区足迹
trailsnap locations list --level scene --all --format json
```

### 2. 查询连续时间轴，自动识别每一趟跨城旅行

```bash
# 拉取全量足迹时间轴（包含每站的 startDate、endDate、locationName、count）
trailsnap locations timeline --level city --all --format json

# 若只聚焦某一年的旅行，可加日期窗口
trailsnap locations timeline --level city --start-date 2025-01-01 --end-date 2025-12-31 --all --format json
```

### 3. 按站点捞取代表照并导出图文素材

```bash
# 拉取指定城市最值得回忆的照片
trailsnap photos list --city "张掖市" --image-type Camera --order_by memory_score --limit 10 --format json

# 或直接按 5A 景区名称筛选
trailsnap photos list --scene "苏州园林景区" --order_by memory_score --limit 10 --format json

# 查看单张详情（取 narrative、address 与同框人像）
trailsnap photos info --photo-id <PHOTO_UUID> --format json

# 下载高清图到本地用于画册排版
trailsnap medias get --photo-id <PHOTO_UUID> --size medium --format file --output ./assets/zhangye.webp
```

> **提示**：如果需要将每个城市串联成地理弧线坐标、生成 3D/点阵航线图或查看某地跨年对比照片，可使用同一 `ts_` Token 调用 `GET /location-stats/places`、`GET /locations/trajectory` 与 `GET /locations/time-compare`（详见 [../reference.md](../reference.md)）。

### 4. 自动切分连续旅程并汇编地图集数据（Python 示例）

```python
import json
import subprocess
from datetime import datetime
from pathlib import Path

def cli(args):
    out = subprocess.check_output(["trailsnap", "--format", "json", *args], text=True, encoding="utf-8")
    return json.loads(out)

provinces = cli(["locations", "list", "--level", "province", "--all"])
cities = cli(["locations", "list", "--level", "city", "--all"])
scenes = cli(["locations", "list", "--level", "scene", "--all"])
timeline = sorted(cli(["locations", "timeline", "--level", "city", "--all"]), key=lambda x: x["startDate"])

# 将相邻间隔 <= 2 天的城市节点聚类为同一趟“跨城旅行”
trips, current = [], []
for node in timeline:
    if not current:
        current.append(node)
        continue
    prev_end = datetime.strptime(current[-1]["endDate"], "%Y-%m-%d")
    cur_start = datetime.strptime(node["startDate"], "%Y-%m-%d")
    if (cur_start - prev_end).days <= 2:
        current.append(node)
    else:
        trips.append(current)
        current = [node]
if current:
    trips.append(current)

# 筛选跨越 2 座城以上的路线并抽取代表照
multi_city_routes = []
for trip in trips:
    unique_cities = list(dict.fromkeys(n["locationName"] for n in trip))
    if len(unique_cities) < 2:
        continue
    stops = []
    for c in unique_cities:
        photos = cli(["photos", "list", "--city", c, "--start-date", trip[0]["startDate"], "--end-date", trip[-1]["endDate"], "--order_by", "memory_score", "--limit", "3"])
        stops.append({"city": c, "photos": photos})
    multi_city_routes.append({
        "span": f"{trip[0]['startDate']} — {trip[-1]['endDate']}",
        "cities": unique_cities,
        "stops": stops,
    })

Path("atlas_summary.json").write_text(json.dumps({
    "province_count": len(provinces),
    "city_count": len(cities),
    "scene_count": len(scenes),
    "routes": multi_city_routes,
}, ensure_ascii=False, indent=2), encoding="utf-8")
```

### 5. 将长途路线自动归纳为行影集旅途相册

```bash
trailsnap albums create --name "河西走廊与雪域线" --type normal --description "西安 · 西宁 · 张掖 · 敦煌 · 拉萨"
trailsnap albums photos add --id <ALBUM_ID> --photo-id <ID1,ID2,...>
trailsnap albums cover --id <ALBUM_ID> --photo-id <HERO_ID>
```
