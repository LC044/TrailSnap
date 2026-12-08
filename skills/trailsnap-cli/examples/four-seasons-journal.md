# 四时手账：用季节时间窗、分类标签与 AI 配文编纂年度日记本

> 在浏览器中直接打开成品体验：[**《四时手账 · 岁时风物日记本》**](demos/four-seasons-journal.html)  
> 效果包含：春夏秋冬丝带书签翻页、桌面端实体双页手账、和纸胶带照片、节气朱砂邮戳、同行人与风物分类筛选，支持打印/导出 PDF。

---

## 核心思路

好照片常常散落在按年月日堆叠的时间轴里。想为自己做一本可以反复翻阅的年度日记本，可以按照 **“四时节气 → 高记忆分精选 → 细节与人物回溯 → 真实照片落盘 → 回写手记”** 五步流水线自动生成：

1. **按四季时间窗切片**：避开聊天截图，只筛真实相机拍摄（`--image-type Camera`），按 `memory_score` 挑出每个季节最有故事感的那几天。
2. **补全每一天的记忆线索**：用 `photos info` 取出详细拍摄地址 `address`、同行人物 `faces_identities`、分类标签 `tags` 与 AI 生成的 `description.narrative`。
3. **导出真实照片构建离线手账**：用 `medias get --format file` 下载缩略图到局部 `assets/`，确保生成的 HTML 日记本可随时离线打开、发给亲友或直接打印成纸质小册。
4. **回写平台每日手记（可选）**：若令牌具备 `stories:write` 权限，可将润色后的每日手记导语写回行影集时间轴。

---

## 步骤拆解与 CLI 实操

### 1. 按春夏秋冬四季分别拉取代表性瞬间

```bash
# 春季（3 月—5 月）高记忆分相机照片
trailsnap photos list --start-date 2025-03-01 --end-date 2025-05-31 --image-type Camera --order_by memory_score --limit 30 --format json

# 夏季（6 月—8 月）
trailsnap photos list --start-date 2025-06-01 --end-date 2025-08-31 --image-type Camera --order_by memory_score --limit 30 --format json

# 秋季（9 月—11 月）
trailsnap photos list --start-date 2025-09-01 --end-date 2025-11-30 --image-type Camera --order_by memory_score --limit 30 --format json

# 冬季（12 月—次年 2 月）
trailsnap photos list --start-date 2025-12-01 --end-date 2026-02-28 --image-type Camera --order_by memory_score --limit 30 --format json
```

### 2. 查询分类标签并获取单张完整故事背景

```bash
# 查看库内已有的分类标签（用于风物分类筛选，如山川、古镇、烟火等）
trailsnap tags list --all --format json

# 获取入选照片的完整地址、同框人物、标签与 AI 叙事
trailsnap photos info --photo-id <PHOTO_UUID> --format json
```

### 3. 下载精选照片并打包为离线可读手账

```bash
# 下载中等尺寸图到本地 assets 目录，保证双页手账离线直开
trailsnap medias get --photo-id <PHOTO_UUID> --size medium --format file --output ./assets/<slug>.webp
```

### 4. 自动聚合四季手账素材脚本（Python 示例）

```python
import json
import subprocess
from pathlib import Path

SEASONS = [
    ("spring", "春 · 烟雨新绿", "2025-03-01", "2025-05-31"),
    ("summer", "夏 · 旷野海风", "2025-06-01", "2025-08-31"),
    ("autumn", "秋 · 丹霞灯火", "2025-09-01", "2025-11-30"),
    ("winter", "冬 · 晴雪归途", "2025-12-01", "2026-02-28"),
]

def run_cli(args):
    res = subprocess.run(
        ["trailsnap", "--format", "json", *args],
        capture_output=True, text=True, check=True, encoding="utf-8"
    )
    return json.loads(res.stdout)

assets_dir = Path("assets")
assets_dir.mkdir(exist_ok=True)
journal_entries = []

for key, label, start, end in SEASONS:
    photos = run_cli([
        "photos", "list",
        "--start-date", start, "--end-date", end,
        "--image-type", "Camera", "--order_by", "memory_score",
        "--limit", "20"
    ])
    # 每个季节按日期去重挑出最打动人的 3 天
    seen_days = set()
    for p in photos:
        day = (p.get("photo_time") or "")[:10]
        if not day or day in seen_days:
            continue
        seen_days.add(day)
        info = run_cli(["photos", "info", "--photo-id", p["id"]])
        out_file = assets_dir / f"{day}_{p['id'][:8]}.jpg"
        subprocess.run([
            "trailsnap", "medias", "get",
            "--photo-id", p["id"], "--size", "medium",
            "--format", "file", "--output", str(out_file)
        ], check=True)
        journal_entries.append({
            "season": key,
            "seasonLabel": label,
            "date": day,
            "city": info.get("address") or p.get("address", ""),
            "companions": [f.get("identity_name") for f in info.get("faces_identities", []) if f.get("identity_name")],
            "tags": info.get("tags", []),
            "quote": (info.get("description") or {}).get("narrative") or p["description"].get("narrative", ""),
            "img": str(out_file),
            "photo_id": p["id"],
        })
        if len(seen_days) >= 3:
            break

Path("journal_data.json").write_text(json.dumps(journal_entries, ensure_ascii=False, indent=2), encoding="utf-8")
```

### 5. 将“年度十二帖”沉淀回行影集相册或回写每日导语

```bash
# 创建一个普通相册，收齐全年十二帖照片
trailsnap albums create --name "2025 四时手账 · 十二帖" --type normal --description "历经春夏秋冬的年度精华记忆"
trailsnap albums photos add --id <ALBUM_ID> --photo-id <ID1,ID2,...>
trailsnap albums cover --id <ALBUM_ID> --photo-id <COVER_ID>
```

若拥有 `stories:write` 权限，还可通过 `PUT /moments/day-captions/{YYYY-MM-DD}`（详见 [../reference.md](../reference.md)）把写好的日期手记导语写回行影集时间轴首页。
