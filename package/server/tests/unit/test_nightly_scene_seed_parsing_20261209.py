"""Nightly watch 2026-12-09 · app/service/scene_seed.py 的解析与状态盲区。

内置景区种子（``#562``）的 CSV 解析、投影摘要文件与几何判定此前只在
端到端路径上被间接覆盖，以下分支没有直接断言：

- CSV 行缺字段 / 字段非法（id、level、经纬度、半径）时的降级取值；
- 空名称行必须被跳过；缺失的 CSV 文件不得报错；
- ``scenes-seed-state.json`` 的写入 / 读取，以及内容损坏、schema 版本不符
  时的容错（返回 None，触发重新回填）；
- ``_parse_polygon`` 对非法 JSON、点数不足、非有限坐标的拒绝；
- 半径型景区的就近匹配必须落在半径内。
"""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

import app.db.models  # noqa: F401  register all ORM models
from app.db.base import Base
from app.db.models.scene import Scene
from app.service import scene_seed

pytestmark = [pytest.mark.smoke, pytest.mark.module_system]

CSV_FIELDS = [
    "id",
    "name",
    "description",
    "level",
    "address",
    "latitude",
    "longitude",
    "radius",
    "polygon",
]


@pytest.fixture
def scene_db(tmp_path: Path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'scene-seed.sqlite').as_posix()}")
    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as db:
        yield db
    engine.dispose()


def _write_csv(path: Path, rows: list[dict[str, object]]) -> Path:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    return path


def test_seed_default_scenes_returns_zero_when_the_csv_is_missing(scene_db, tmp_path: Path):
    result = scene_seed.seed_default_scenes(scene_db, csv_path=tmp_path / "missing.csv")

    assert result == {"inserted": 0, "total_csv": 0}
    assert scene_db.query(Scene).count() == 0


def test_seed_default_scenes_skips_blank_names_and_degrades_invalid_columns(scene_db, tmp_path: Path):
    csv_path = _write_csv(
        tmp_path / "scenes.csv",
        [
            {"id": "", "name": "  ", "description": "", "level": "5", "address": "", "latitude": "39.9",
             "longitude": "116.4", "radius": "100", "polygon": ""},
            {"id": "not-a-uuid", "name": "无合法 id 的景区", "description": "d", "level": "abc",
             "address": "a", "latitude": "not-a-number", "longitude": "also-bad", "radius": "oops",
             "polygon": ""},
            {"id": str(uuid4()), "name": "正常景区", "description": "", "level": "5A",
             "address": "北京", "latitude": "39.9", "longitude": "116.4", "radius": "120",
             "polygon": "[[39.8, 116.3], [39.8, 116.5], [40.0, 116.5]]"},
        ],
    )

    result = scene_seed.seed_default_scenes(scene_db, csv_path=csv_path)

    # 空名称行不计入 CSV 总体，其余两行都被种入。
    assert result == {"inserted": 2, "total_csv": 2}
    scenes = scene_db.query(Scene).order_by(Scene.name).all()
    assert [scene.name for scene in scenes] == ["无合法 id 的景区", "正常景区"]

    broken = scenes[0]
    # 非法 id 被替换为新生成的 UUID；非法数值列一律降级为空值。
    assert isinstance(broken.id, UUID)
    assert broken.level is None
    assert broken.latitude is None
    assert broken.longitude is None
    assert broken.radius == 0
    assert broken.polygon is None
    assert broken.is_custom is False
    assert broken.owner_id is None

    valid = scenes[1]
    assert valid.level == 5
    assert float(valid.latitude) == pytest.approx(39.9)
    assert valid.radius == 120
    assert valid.polygon == [[39.8, 116.3], [39.8, 116.5], [40.0, 116.5]]


def test_seed_default_scenes_does_not_duplicate_an_existing_public_name(scene_db, tmp_path: Path):
    scene_id = uuid4()
    csv_path = _write_csv(
        tmp_path / "scenes.csv",
        [{"id": str(scene_id), "name": "重复景区", "description": "", "level": "5", "address": "",
          "latitude": "39.9", "longitude": "116.4", "radius": "10", "polygon": ""}],
    )
    scene_db.add(Scene(id=scene_id, name="重复景区", is_custom=False, owner_id=None))
    scene_db.commit()

    result = scene_seed.seed_default_scenes(scene_db, csv_path=csv_path)

    assert result == {"inserted": 0, "total_csv": 1}
    assert scene_db.query(Scene).count() == 1


def test_projected_digest_round_trip_and_corruption_tolerance(tmp_path: Path):
    assert scene_seed.read_projected_digest(tmp_path) is None

    scene_seed.write_projected_digest("abc123", tmp_path)
    assert scene_seed.read_projected_digest(tmp_path) == "abc123"

    state_file = tmp_path / scene_seed.STATE_FILENAME
    assert json.loads(state_file.read_text(encoding="utf-8"))["schema_version"] == scene_seed.STATE_SCHEMA_VERSION

    # 损坏的 JSON 文件不能抛异常，必须退回 None 以触发重新回填。
    state_file.write_text("{not json", encoding="utf-8")
    assert scene_seed.read_projected_digest(tmp_path) is None

    # schema 版本不符同样视为无有效状态。
    state_file.write_text(json.dumps({"schema_version": 999, "csv_sha256": "abc123"}), encoding="utf-8")
    assert scene_seed.read_projected_digest(tmp_path) is None

    # 缺字段或类型不对也不能返回脏值。
    state_file.write_text(json.dumps({"schema_version": scene_seed.STATE_SCHEMA_VERSION}), encoding="utf-8")
    assert scene_seed.read_projected_digest(tmp_path) is None


def test_compute_file_sha256_matches_hashlib(tmp_path: Path):
    target = tmp_path / "scenes_5A.csv"
    target.write_text("name,level\n某景区,5\n", encoding="utf-8")

    expected = hashlib.sha256(target.read_bytes()).hexdigest()

    assert scene_seed.compute_file_sha256(target) == expected


def test_parse_polygon_rejects_malformed_input():
    assert scene_seed._parse_polygon("") is None
    assert scene_seed._parse_polygon(None) is None
    assert scene_seed._parse_polygon("{not json") is None
    assert scene_seed._parse_polygon('{"lat": 1}') is None
    assert scene_seed._parse_polygon("[[1.0]]") is None
    assert scene_seed._parse_polygon('[[1.0, "x"]]') is None
    assert scene_seed._parse_polygon("[[1.0, null]]") is None


def test_parse_polygon_accepts_json_strings_and_pairs():
    assert scene_seed._parse_polygon("[[1.5, 2.5], [3.5, 4.5]]") == [[1.5, 2.5], [3.5, 4.5]]
    assert scene_seed._parse_polygon([[1.5, 2.5], (3.5, 4.5)]) == [[1.5, 2.5], [3.5, 4.5]]
    assert scene_seed._parse_polygon([[1.5, 2.5, 9.9]]) == [[1.5, 2.5]]


def test_match_compiled_scene_respects_the_radius():
    scene_id = uuid4()
    compiled = scene_seed._compile_scenes(
        [Scene(id=scene_id, name="半径景区", latitude=39.9, longitude=116.4, radius=1000)]
    )

    assert len(compiled) == 1
    inside = scene_seed._match_compiled_scene(39.9, 116.4, compiled)
    assert inside == scene_id

    # 距中心约 2 公里，超出 1 公里半径，不得匹配。
    assert scene_seed._match_compiled_scene(39.918, 116.4, compiled) is None
    # 纬度落在包围盒之外，直接跳过。
    assert scene_seed._match_compiled_scene(40.5, 116.4, compiled) is None


def test_compile_scenes_skips_scenes_without_usable_geometry():
    unusable = [
        Scene(id=uuid4(), name="无坐标", latitude=None, longitude=None, radius=1000),
        Scene(id=uuid4(), name="非法半径", latitude=39.9, longitude=116.4, radius=0),
        Scene(id=uuid4(), name="负半径", latitude=39.9, longitude=116.4, radius=-5),
    ]

    assert scene_seed._compile_scenes(unusable) == []
