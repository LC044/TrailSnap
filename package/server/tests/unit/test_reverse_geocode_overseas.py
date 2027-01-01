"""回归测试：境外照片不被离线逆地理编码错标成中国（TrailSnap #659）。

覆盖点：
* 最近邻结果超出可信距离时不再写入境外地点（保留空字段结果，GPS 仍可入库）；
* 只有 country、没有任何省/市/县地名的边境行被跳过/拒绝；
* GeoNames 下载数据里的 ISO 国家代码归一化成中文国名；
* 下载数据里 admin_4 的 geonameId 数字不再被当成地名拼进地址；
* 逆地理编码数据目录变化（下载/上传/删除 CSV）后自动重建索引，无需重启进程。
"""
import pytest

from app.utils import exif
from app.utils.rg_country_names import localize_country_name

pytestmark = [pytest.mark.smoke]

_CSV_HEADER = "longitude,latitude,country,admin_1,admin_2,admin_3,admin_4\n"


def _row(lat, lng, **overrides):
    row = {
        "latitude": str(lat),
        "longitude": str(lng),
        "country": "中国",
        "admin_1": "",
        "admin_2": "",
        "admin_3": "",
        "admin_4": "",
    }
    row.update(overrides)
    return row


def test_reverse_geocode_rejects_far_nearest_match(monkeypatch):
    """首尔坐标最近命中 300 km 外的丹东边境点时，不写入任何地址。"""
    import reverse_geocoder

    dandong = _row(
        40.0, 124.4,
        admin_1="辽宁省", admin_2="丹东市", admin_3="宽甸满族自治县", admin_4="振江镇",
    )
    monkeypatch.setattr(reverse_geocoder, "search", lambda *a, **k: [dandong])

    out = exif.reverse_geocode(37.5796, 126.9770)

    assert out == {"district": "", "city": "", "province": "", "country": "", "address": ""}


def test_reverse_geocode_accepts_near_match(monkeypatch):
    """距离范围内的正常命中保持原有输出。"""
    import reverse_geocoder

    pudong = _row(
        31.2397, 121.4900,
        admin_1="上海市", admin_2="上海市", admin_3="浦东新区", admin_4="陆家嘴街道",
    )
    monkeypatch.setattr(reverse_geocoder, "search", lambda *a, **k: [pudong])

    out = exif.reverse_geocode(31.2397, 121.4900)

    assert out["province"] == "上海市"
    assert out["city"] == "上海市"
    assert out["district"] == "浦东新区"
    assert out["country"] == "中国"
    assert out["address"] == "上海市上海市浦东新区陆家嘴街道"


def test_reverse_geocode_rejects_country_only_row(monkeypatch):
    """只有 country=中国、admin 字段全空的边境行即使很近也不构成地点。"""
    import reverse_geocoder

    country_only = _row(21.03, 105.86, country="中国")
    monkeypatch.setattr(reverse_geocoder, "search", lambda *a, **k: [country_only])

    out = exif.reverse_geocode(21.0285, 105.8542)

    assert out == {"district": "", "city": "", "province": "", "country": "", "address": ""}


def test_reverse_geocode_localizes_geoname_country_code(monkeypatch):
    """下载的 KR.csv 存 ISO 代码，输出时统一成中文国名。"""
    import reverse_geocoder

    seoul = _row(
        37.5796, 126.9770,
        country="KR", admin_1="Seoul", admin_2="Jongno-gu", admin_3="Gyeongbokgung",
    )
    monkeypatch.setattr(reverse_geocoder, "search", lambda *a, **k: [seoul])

    out = exif.reverse_geocode(37.5796, 126.9770)

    assert out["country"] == "韩国"
    assert out["province"] == "Seoul"
    assert out["city"] == "Jongno-gu"
    assert out["district"] == "Gyeongbokgung"
    assert out["address"] == "SeoulJongno-guGyeongbokgung"


def test_reverse_geocode_ignores_numeric_admin4_code(monkeypatch):
    """旧下载数据 admin_4 里的 geonameId 数字不应出现在地址中。"""
    import reverse_geocoder

    sri_lanka = _row(
        8.90928, 80.0145,
        country="LK", admin_1="Northern Province", admin_2="Mannar District",
        admin_3="Karunkandalvannakulam", admin_4="4206150",
    )
    monkeypatch.setattr(reverse_geocoder, "search", lambda *a, **k: [sri_lanka])

    out = exif.reverse_geocode(8.90928, 80.0145)

    assert out["country"] == "斯里兰卡"
    assert out["district"] == "Karunkandalvannakulam"
    assert "4206150" not in out["address"]


def test_localize_country_name_keeps_chinese_and_unknown_codes():
    assert localize_country_name("中国") == "中国"
    assert localize_country_name("KR") == "韩国"
    assert localize_country_name("kr") == "韩国"
    assert localize_country_name("ZZ") == "ZZ"
    assert localize_country_name("") == ""


def test_geocoder_skips_country_only_rows_and_reloads_after_data_change(tmp_path):
    """加载时过滤 country-only 行；目录新增 CSV 后下一次查询自动重建索引。"""
    import reverse_geocoder as rg

    data_dir = tmp_path / "rg_data"
    data_dir.mkdir()
    (data_dir / "CN.csv").write_text(
        _CSV_HEADER
        + "121.49,31.24,中国,,,,\n"
        + "121.50,31.25,中国,上海市,上海市,浦东新区,陆家嘴街道\n",
        encoding="utf-8",
    )

    try:
        first = rg.search([(31.24, 121.49)], mode=1, verbose=False, data_dir=str(data_dir))
        assert first[0]["admin_1"] == "上海市"
        assert first[0]["admin_3"] == "浦东新区"

        # 新增一个国家文件后，无需重启或手动 unload 就能命中新数据
        (data_dir / "KR.csv").write_text(
            _CSV_HEADER + "126.977,37.5796,KR,Seoul,Jongno-gu,Gyeongbokgung,\n",
            encoding="utf-8",
        )
        second = rg.search([(37.5796, 126.9770)], mode=1, verbose=False, data_dir=str(data_dir))
        assert second[0]["country"] == "KR"
        assert second[0]["admin_3"] == "Gyeongbokgung"
    finally:
        rg.unload()


def test_convert_geonames_to_csv_clears_admin4_code_and_localizes_country(tmp_path):
    from reverse_geocoder import convert_geonames_to_csv

    txt_path = tmp_path / "KR.txt"
    txt_path.write_text(
        "\t".join([
            "1835848", "Seoul", "Seoul", "서울", "37.566", "126.978",
            "P", "PPLC", "KR", "", "11", "", "", "4180000", "10349312",
            "", "", "Asia/Seoul", "2024-01-01",
        ]) + "\n",
        encoding="utf-8",
    )
    csv_path = tmp_path / "KR.csv"

    convert_geonames_to_csv(
        str(txt_path), str(csv_path), {"KR.11": "Seoul"}, {}, verbose=False,
        country_name="韩国",
    )

    lines = csv_path.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "longitude,latitude,country,admin_1,admin_2,admin_3,admin_4"
    assert lines[1] == "126.978,37.566,韩国,Seoul,,Seoul,"
