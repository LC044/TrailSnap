"""Reverse geocoder keeps loaded place rows compact but returns the same dicts."""
from __future__ import annotations

import pytest

import reverse_geocoder as rg

HEADER = "longitude,latitude,country,admin_1,admin_2,admin_3,admin_4\n"


@pytest.fixture
def geocoder(tmp_path):
    instance = rg.RGeocoder()
    saved = (instance.mode, instance.stream, instance.data_dir)
    instance.unload()
    instance.mode, instance.stream, instance.data_dir = 1, None, str(tmp_path)
    yield instance, tmp_path
    instance.unload()
    instance.mode, instance.stream, instance.data_dir = saved


def test_compact_rows_round_trip_as_dicts(geocoder):
    instance, data_dir = geocoder
    (data_dir / "GB.csv").write_text(
        HEADER
        + "-0.12765,51.50735,英国,England,Greater London,London,Westminster\n"
        + "-2.24455,53.48095,英国,England,Greater Manchester,Manchester,\n",
        encoding="utf-8",
    )
    (data_dir / "CN.csv").write_text(
        HEADER + '116.39723,39.90750,中国,北京市,北京市,"东城区, 北京",东华门街道\n',
        encoding="utf-8",
    )

    london, manchester, beijing = rg.search(
        [(51.5, -0.12), (53.48, -2.24), (39.9, 116.4)], mode=1, data_dir=str(data_dir)
    )

    assert london == {
        "longitude": "-0.12765", "latitude": "51.50735", "country": "英国",
        "admin_1": "England", "admin_2": "Greater London", "admin_3": "London",
        "admin_4": "Westminster",
    }
    assert manchester["admin_3"] == "Manchester" and manchester["admin_4"] == ""
    assert beijing["admin_3"] == "东城区, 北京" and beijing["admin_4"] == "东华门街道"
    assert len(instance.locations) == 3
    assert not isinstance(instance.locations, list)


def test_rows_with_bad_coordinates_and_bad_files_are_skipped(geocoder):
    instance, data_dir = geocoder
    (data_dir / "DE.csv").write_text(
        HEADER
        + "not-a-number,48.13743,德国,Bavaria,,Munich,\n"
        + "13.40495,52.52000,德国,Berlin,,Berlin,\n",
        encoding="utf-8",
    )
    (data_dir / "bad.csv").write_text("lat,lng\n1,2\n", encoding="utf-8")

    (berlin,) = rg.search([(48.1, 11.6)], mode=1, data_dir=str(data_dir))

    assert berlin["admin_3"] == "Berlin"
    assert len(instance.locations) == 1


def test_unload_releases_loaded_rows(geocoder):
    instance, data_dir = geocoder
    (data_dir / "FR.csv").write_text(HEADER + "2.35222,48.85661,法国,Île-de-France,,Paris,\n", encoding="utf-8")

    rg.search([(48.85, 2.35)], mode=1, data_dir=str(data_dir))
    rg.unload()

    assert instance.tree is None and instance.locations is None
