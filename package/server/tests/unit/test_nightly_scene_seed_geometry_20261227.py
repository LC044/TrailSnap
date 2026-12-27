"""Nightly watch 2026-12-27 · app/service/scene_seed.py 的几何匹配盲区。

内置景区种子（``#562``）的多边形 / 半径判定此前只在端到端回填路径上被间接覆盖，
以下分支没有直接断言：

- ``_point_in_polygon`` 对点数不足、多边形外侧以及西侧边界点的判定；
- ``_haversine_meters`` 的零距离、1° 纬度距离与调用对称性；
- ``_match_compiled_scene`` 的外接矩形快速排除、多边形命中以及半径命中 / 落空。
"""

from __future__ import annotations

import math
from uuid import uuid4

import pytest

from app.service import scene_seed

pytestmark = [pytest.mark.smoke, pytest.mark.module_system]

# 多边形顶点按 (lat, lng) 给出，覆盖 [0,1] x [0,1] 的正方形。
SQUARE = ((0.0, 0.0), (0.0, 1.0), (1.0, 1.0), (1.0, 0.0))


def test_point_in_polygon_rejects_degenerate_and_reports_outside():
    # 少于 3 个顶点不构成多边形。
    assert scene_seed._point_in_polygon(0.5, 0.5, ()) is False
    assert scene_seed._point_in_polygon(0.5, 0.5, SQUARE[:2]) is False
    # 正方形内部命中，外部（东侧与北侧）不命中。
    assert scene_seed._point_in_polygon(0.5, 0.5, SQUARE) is True
    assert scene_seed._point_in_polygon(0.5, 1.5, SQUARE) is False
    assert scene_seed._point_in_polygon(2.0, 0.5, SQUARE) is False
    # 西侧边界（lng 等于最小边）不计入命中。
    assert scene_seed._point_in_polygon(0.5, 0.0, SQUARE) is False


def test_haversine_meters_measures_known_distance():
    assert scene_seed._haversine_meters(30.0, 120.0, 30.0, 120.0) == 0.0
    # 赤道上 1° 纬度约为 111.19 km。
    one_degree = scene_seed._haversine_meters(0.0, 0.0, 1.0, 0.0)
    assert math.isclose(one_degree, 111194.9, rel_tol=1e-4)
    # 距离与参数顺序无关。
    forward = scene_seed._haversine_meters(30.0, 120.0, 31.0, 121.0)
    backward = scene_seed._haversine_meters(31.0, 121.0, 30.0, 120.0)
    assert forward == backward
    assert forward > 1000.0


def test_match_compiled_scene_prefers_polygon_and_honours_radius():
    polygon_id = uuid4()
    radius_id = uuid4()
    compiled = [
        scene_seed._CompiledScene(
            scene_id=polygon_id,
            min_lat=0.0,
            max_lat=1.0,
            min_lng=0.0,
            max_lng=1.0,
            polygon=SQUARE,
        ),
        scene_seed._CompiledScene(
            scene_id=radius_id,
            min_lat=29.0,
            max_lat=31.0,
            min_lng=119.0,
            max_lng=121.0,
            center_lat=30.0,
            center_lng=120.0,
            radius_meters=1000.0,
        ),
    ]

    # 多边形景区命中内部点。
    assert scene_seed._match_compiled_scene(0.5, 0.5, compiled) == polygon_id
    # 半径景区：圆心与约 556m（0.005° 纬度）处命中。
    assert scene_seed._match_compiled_scene(30.0, 120.0, compiled) == radius_id
    assert scene_seed._match_compiled_scene(30.005, 120.0, compiled) == radius_id
    # 约 2.2km 处超出 1km 半径，不命中任何景区。
    assert scene_seed._match_compiled_scene(30.02, 120.0, compiled) is None
    # 外接矩形之外的点直接跳过。
    assert scene_seed._match_compiled_scene(5.0, 5.0, compiled) is None
