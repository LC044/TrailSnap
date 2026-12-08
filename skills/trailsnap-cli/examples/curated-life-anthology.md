# 人间风物志：基于分类标签与场景维度编排个人摄影珍藏画册

> 在浏览器中直接打开成品体验：[**《人间风物志 · 分类珍藏画册》**](demos/curated-life-anthology.html)  
> 效果包含：米白宣纸画廊框格、四大主题分卷（群山雪线 / 江湖海岸 / 古镇屋檐 / 烟火夜色）、细分场景标签即时筛选与瀑布流拾光画廊墙切换。

---

## 核心思路

时间轴回答了“什么时候拍”，地图回答了“在哪里拍”，而**分类标签与场景识别（`tags` / `--scene` / `--make` / `quality_score`）**则能把数年积累的几万张照片按审美母题重新编目——就像一位美术馆策展人，把同一种光影与风物装订成一本百看不厌的个人摄影画集：

1. **摸清图库的分类母题**：先用 `tags list --all` 和 `locations list --level scene --all` 查看图库自然沉淀了哪些高频题材。
2. **按画质与记忆双重筛选**：切换 `--order_by quality_score` 挑出构图最稳妥的作品，再结合 `memory_score` 保留烟火人情。
3. **分卷策展与标签交叉索引**：把“雪山、丹霞、日出、古镇、鱼灯、夜景”聚拢成四大主题卷轴，让观者既可以按卷翻阅，也能按 `#非遗灯火`、`#湖泊倒影` 任意串联。
4. **导出原图级精装画册**：对最终入选的 20~30 帧使用 `medias get --size large` 导出高清母版，适合排版打印或展示在大屏上。

---

## 步骤拆解与 CLI 实操

### 1. 盘点全库分类标签与景点题材

```bash
# 列出全部分类标签与各自包含的照片数量
trailsnap tags list --all --format json

# 按照片数量排序查看涵盖的景区题材
trailsnap locations list --level scene --all --format json
```

### 2. 按标签、景区、甚至相机型号拉取代表作品

```bash
# 按标签 ID 拉取高清画质优先的作品（如日出、雪山、古镇等标签）
trailsnap photos list --tag-id <TAG_UUID> --image-type Camera --order_by quality_score --limit 20 --format json

# 按景区筛选代表作
trailsnap photos list --scene "张掖七彩丹霞" --order_by quality_score --limit 10 --format json

# 也可结合相机设备筛选出“某个镜头视角下的世界”
trailsnap photos list --make "FUJIFILM,SONY" --order_by quality_score --limit 20 --format json
```

### 3. 拉取每幅作品的题跋与导出高清大图

```bash
# 读取照片详情里的描述、标签组与地址，用于生成画册题跋
trailsnap photos info --photo-id <PHOTO_UUID> --format json

# 导出大图到本地目录，供画册展示与印刷打印使用
trailsnap medias get --photo-id <PHOTO_UUID> --size large --format file --output ./anthology/<id>.jpg
```

### 4. 按母题分卷筛选并产出画册清单（Python 示例）

```python
import json
import subprocess
from pathlib import Path

def cli(args):
    out = subprocess.check_output(["trailsnap", "--format", "json", *args], text=True, encoding="utf-8")
    return json.loads(out)

tags = cli(["tags", "list", "--all"])
tag_map = {t["name"]: t["id"] for t in tags}

VOLUMES = [
    ("群山与雪线", ["雪山", "日照金山", "丹霞", "山峰"]),
    ("江湖与海岸", ["海边", "日出", "日落", "湖泊", "大桥"]),
    ("古镇与屋檐", ["古镇", "园林", "水乡", "建筑"]),
    ("烟火与夜色", ["夜景", "灯笼", "烟花", "夜市"]),
]

anthology = []
seen_ids = set()

for vol_title, keywords in VOLUMES:
    matched_ids = [tid for name, tid in tag_map.items() if any(k in name for k in keywords)]
    if not matched_ids:
        continue
    candidates = cli([
        "photos", "list",
        "--tag-id", ",".join(matched_ids[:5]),
        "--image-type", "Camera",
        "--order_by", "quality_score",
        "--limit", "24",
    ])
    works = []
    for p in candidates:
        if p["id"] in seen_ids:
            continue
        seen_ids.add(p["id"])
        info = cli(["photos", "info", "--photo-id", p["id"]])
        works.append({
            "id": p["id"],
            "place": info.get("address") or p.get("address", ""),
            "tags": info.get("tags", []),
            "note": (info.get("description") or {}).get("narrative") or (info.get("description") or {}).get("description", ""),
        })
        if len(works) >= 6:
            break
    anthology.append({"volume": vol_title, "works": works})

Path("anthology_manifest.json").write_text(json.dumps(anthology, ensure_ascii=False, indent=2), encoding="utf-8")
```

### 5. 为每一卷创建对应的精选展馆相册

```bash
trailsnap albums create --name "人间风物志 · 卷一 群山与雪线" --type normal --description "按自然风物标签精选的年度代表作品"
trailsnap albums photos add --id <ALBUM_ID> --photo-id <ID1,ID2,...>
trailsnap albums cover --id <ALBUM_ID> --photo-id <BEST_SHOT_ID>
```
