"""Unit tests for the annual-report revisit matcher.

`_revisit` is a pure function over the location rows collected by
`_day_frames`, so every rule it enforces (distance budget, shared-subject
requirement, preference ordering) can be pinned down without a database.
"""

from datetime import date

from app.service import annual_story


def _loc(lat, lng, day, city="", tags=(), rank=0, asset="frame"):
    """One location row shaped like the dict `_day_frames` builds."""
    return {
        "lat": lat,
        "lng": lng,
        "date": day,
        "city": city,
        "tags": set(tags),
        "rank": rank,
        "asset": asset,
    }


def test_revisit_needs_more_than_a_year_apart():
    before = _loc(31.2, 121.5, date(2023, 12, 31), tags={"海边"})
    after = _loc(31.2, 121.5, date(2024, 12, 29), tags={"海边"}, asset="after")
    assert annual_story._revisit([before, after], 2024) is None


def test_revisit_rejects_pairs_farther_than_the_distance_budget():
    before = _loc(31.2, 121.5, date(2020, 1, 1), tags={"海边"})
    after = _loc(31.201, 121.5, date(2024, 1, 1), tags={"海边"}, asset="after")
    assert annual_story._revisit([before, after], 2024) is None


def test_revisit_requires_a_shared_subject_when_both_sides_are_tagged():
    before = _loc(31.2, 121.5, date(2020, 1, 1), tags={"海边"})
    after = _loc(31.2, 121.5, date(2024, 1, 1), tags={"街拍"}, asset="after")
    assert annual_story._revisit([before, after], 2024) is None


def test_revisit_allows_untagged_pairs_only_inside_the_tight_budget():
    near = _loc(31.2, 121.5, date(2020, 1, 1))
    after = _loc(31.2, 121.5, date(2024, 1, 1), tags={"街拍"}, asset="after")
    assert annual_story._revisit([near, after], 2024)["days"] == 1461

    far_before = _loc(31.20027, 121.5, date(2020, 1, 1))
    far_after = _loc(31.2, 121.5, date(2024, 1, 1), asset="after")
    assert annual_story._revisit([far_before, far_after], 2024) is None


def test_revisit_reports_distance_rounded_up_to_ten_metres():
    before = _loc(31.2, 121.5, date(2020, 1, 1), tags={"海边"})
    after = _loc(31.2005, 121.5, date(2024, 1, 1), tags={"海边"}, asset="after")
    result = annual_story._revisit([before, after], 2024)
    assert result["withinMeters"] == 60

    same = _loc(31.2, 121.5, date(2020, 1, 1), tags={"海边"})
    same_after = _loc(31.2, 121.5, date(2024, 1, 1), tags={"海边"}, asset="after")
    assert annual_story._revisit([same, same_after], 2024)["withinMeters"] == 10


def test_revisit_names_the_city_only_when_both_photos_agree():
    before = _loc(31.2, 121.5, date(2020, 1, 1), city="杭州", tags={"海边"})
    after = _loc(31.2, 121.5, date(2024, 1, 1), city="杭州", tags={"海边"}, asset="after")
    assert annual_story._revisit([before, after], 2024)["city"] == "杭州"

    other_before = _loc(31.2, 121.5, date(2020, 1, 1), city="北京", tags={"海边"})
    other_after = _loc(31.2, 121.5, date(2024, 1, 1), city="上海", tags={"海边"}, asset="after")
    assert annual_story._revisit([other_before, other_after], 2024)["city"] == ""


def test_revisit_prefers_the_candidate_with_more_shared_subjects():
    one = _loc(31.2, 121.5, date(2020, 1, 1), tags={"海边"}, asset="one")
    three = _loc(31.2, 121.5, date(2021, 1, 1), tags={"海边", "沙滩", "日落"}, asset="three")
    after = _loc(31.2, 121.5, date(2024, 1, 1), tags={"海边", "沙滩", "日落"}, asset="after")
    result = annual_story._revisit([one, three, after], 2024)
    assert result["frames"] == ["three", "after"]


def test_revisit_prefers_infrequent_places_over_busy_ones():
    busy = [
        _loc(31.2, 121.5, date(2020, 1, i + 1), tags={"海边"}, asset=f"busy{i}")
        for i in range(12)
    ]
    rare = _loc(31.20001, 121.5, date(2021, 1, 1), tags={"海边"}, asset="rare")
    after = _loc(31.2, 121.5, date(2024, 6, 1), tags={"海边"}, asset="after")
    result = annual_story._revisit(busy + [rare, after], 2024)
    assert result["frames"][0] == "rare"


def test_revisit_only_compares_the_first_four_photos_of_a_place_and_year():
    behind = [
        _loc(31.2, 121.5, date(2022, 1, i + 1), tags={"街拍"}, asset=f"behind{i}")
        for i in range(4)
    ]
    match = _loc(31.2, 121.5, date(2022, 1, 5), tags={"海边"}, asset="match")
    after = _loc(31.2, 121.5, date(2024, 1, 1), tags={"海边"}, asset="after")
    assert annual_story._revisit(behind + [match, after], 2024) is None

    reordered = [match] + behind
    result = annual_story._revisit(reordered + [after], 2024)
    assert result["frames"] == ["match", "after"]


def test_revisit_matches_locations_across_the_date_line():
    before = _loc(31.2, 179.9995, date(2020, 1, 1), tags={"海边"})
    after = _loc(31.2, -179.9995, date(2024, 1, 1), tags={"海边"}, asset="after")
    result = annual_story._revisit([before, after], 2024)
    assert result["withinMeters"] == 100
    assert result["frames"] == ["frame", "after"]



