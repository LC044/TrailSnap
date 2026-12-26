"""Cover the pure footprint route helpers that the SQL-level tests cannot reach.

``app.crud.footprint`` derives map routes from already-fetched visit rows, so
the sampling, gap and viewport rules live in plain functions. These cases
exercise them directly -- no database, no user data.
"""

from datetime import datetime, timedelta

import pytest

from app.crud.footprint import _as_dt, _point_in_bbox, _routes_from_visit_rows

pytestmark = [pytest.mark.smoke, pytest.mark.module_album]


def visit(key, name, start_lat, start_lng, start_at, end_at, photo_count=1):
    """Build one visit row shaped like the mapping rows returned by the DB."""
    return {
        "key": key,
        "name": name,
        "start_lat": start_lat,
        "start_lng": start_lng,
        "start_at": start_at,
        "end_at": end_at,
        "photo_count": photo_count,
    }


def test_point_in_bbox_accepts_normal_and_antimeridian_bounds():
    bounds = (10.0, 20.0, 30.0, 40.0)
    assert _point_in_bbox(25.0, 15.0, bounds) is True
    assert _point_in_bbox(20.0, 30.0, bounds) is True
    assert _point_in_bbox(19.9, 15.0, bounds) is False
    assert _point_in_bbox(25.0, 9.9, bounds) is False

    # west > east crosses the antimeridian: both edges belong to the window.
    crossing = (170.0, -20.0, -170.0, 20.0)
    assert _point_in_bbox(0.0, 175.0, crossing) is True
    assert _point_in_bbox(0.0, -175.0, crossing) is True
    assert _point_in_bbox(0.0, 0.0, crossing) is False
    assert _point_in_bbox(25.0, 175.0, crossing) is False


def test_as_dt_accepts_datetime_and_iso_string():
    stamp = datetime(2024, 5, 1, 8, 30)
    assert _as_dt(stamp) is stamp
    assert _as_dt("2024-05-01T08:30:00") == stamp


def test_routes_skip_same_key_overlap_and_gaps_over_seven_days():
    base = datetime(2024, 5, 1, 8, 0)
    rows = [
        visit("a", "A", 30.0, 104.0, base, base + timedelta(hours=2)),
        # same city key -> no invented edge
        visit("a", "A", 30.1, 104.1, base + timedelta(hours=3), base + timedelta(hours=4)),
        # overlapping window -> no direction invented
        visit("b", "B", 31.0, 105.0, base + timedelta(hours=1), base + timedelta(hours=5)),
        # gap beyond seven days -> visit broken
        visit("c", "C", 32.0, 106.0, base + timedelta(days=13), base + timedelta(days=13, hours=1)),
    ]
    routes, truncated = _routes_from_visit_rows(rows, max_points=10)
    assert routes == []
    assert truncated is False


def test_routes_link_consecutive_visits_inside_the_gap_limit():
    base = datetime(2024, 5, 1, 8, 0)
    rows = [
        visit("a", "A", 30.0, 104.0, base, base + timedelta(hours=2), photo_count=3),
        visit("b", "B", 31.0, 105.0, base + timedelta(days=2), base + timedelta(days=2, hours=2), photo_count=5),
    ]
    routes, truncated = _routes_from_visit_rows(rows, max_points=10)
    assert truncated is False
    assert len(routes) == 1
    route = routes[0]
    assert route["from"] == [104.0, 30.0]
    assert route["to"] == [105.0, 31.0]
    assert route["from_name"] == "A"
    assert route["to_name"] == "B"
    assert route["photo_count"] == 5
    assert route["id"].startswith("route_")
    assert len(route["id"]) == len("route_") + 20


def test_routes_keep_edges_touching_the_viewport_and_report_sampling():
    base = datetime(2024, 5, 1,  8, 0)
    rows = [
        visit("a", "A", 30.0, 104.0, base, base + timedelta(hours=2)),
        visit("b", "B", 31.0, 105.0, base + timedelta(days=1), base + timedelta(days=1, hours=2)),
        visit("c", "C", 32.0, 106.0, base + timedelta(days=2), base + timedelta(days=2, hours=2)),
        visit("d", "D", 33.0, 107.0, base + timedelta(days=3), base + timedelta(days=3, hours=2)),
        visit("e", "E", 34.0, 108.0, base + timedelta(days=4), base + timedelta(days=4, hours=2)),
    ]
    # The viewport only covers city B, so both edges touching B survive.
    bounds = (104.5, 30.5, 105.5, 31.5)
    routes, truncated = _routes_from_visit_rows(rows, max_points=10, bounds=bounds)
    assert truncated is False
    assert [route["from_name"] for route in routes] == ["A", "B"]
    assert [route["to_name"] for route in routes] == ["B", "C"]

    # Without viewport filtering every consecutive pair becomes an edge.
    routes, truncated = _routes_from_visit_rows(rows, max_points=3)
    assert truncated is True
    assert len(routes) == 3
    assert routes[0]["from_name"] == "A"
    assert routes[-1]["to_name"] == "E"
