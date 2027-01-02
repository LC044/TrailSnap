"""回归测试：离线逆地理编码的可信距离守卫（TrailSnap #659 的 _is_within_max_distance）。

端到端的 reverse_geocode 用例见 test_reverse_geocode_overseas.py；这里只补纯函数
守卫本身未被覆盖的分支：距离阈值闭区间，以及命中行没有可用坐标时的旧行为。
"""
import pytest

from app.utils import exif

pytestmark = [pytest.mark.smoke]


def test_max_distance_threshold_is_thirty_kilometers():
    assert exif.MAX_REVERSE_GEOCODE_DISTANCE_KM == 30.0


def test_is_within_max_distance_accepts_nearby_row():
    """同一坐标点（距离约 0 km）判定为可信。"""
    row = {"latitude": "31.2397", "longitude": "121.4900"}
    assert exif._is_within_max_distance(31.2397, 121.4900, row) is True


def test_is_within_max_distance_rejects_far_row():
    """首尔 → 丹东 约 300 km，超出可信距离，拒绝写入该命中行。"""
    row = {"latitude": "40.0", "longitude": "124.4"}
    assert exif._is_within_max_distance(37.5796, 126.9770, row) is False


def test_is_within_max_distance_boundary_is_inclusive(monkeypatch):
    """距离恰好等于阈值时仍视为可信（<= 判定），略超则拒绝。"""
    row = {"latitude": "31.24", "longitude": "121.49"}

    monkeypatch.setattr(exif, "calculate_haversine_distance", lambda *a, **k: 30.0)
    assert exif._is_within_max_distance(31.2397, 121.4900, row) is True

    monkeypatch.setattr(exif, "calculate_haversine_distance", lambda *a, **k: 30.0001)
    assert exif._is_within_max_distance(31.2397, 121.4900, row) is False


def test_is_within_max_distance_keeps_old_behavior_without_usable_coordinates():
    """自定义数据源不返回可用经纬度时无法校验，保持旧行为（放行）。"""
    # 完全没有坐标字段
    assert exif._is_within_max_distance(37.5796, 126.9770, {"admin_1": "辽宁省"}) is True
    # 空字符串 / None
    assert exif._is_within_max_distance(
        37.5796, 126.9770, {"latitude": "", "longitude": ""}
    ) is True
    assert exif._is_within_max_distance(
        37.5796, 126.9770, {"latitude": None, "longitude": None}
    ) is True
    # 坐标无法转换成浮点数
    assert exif._is_within_max_distance(
        37.5796, 126.9770, {"latitude": "abc", "longitude": "121.49"}
    ) is True
