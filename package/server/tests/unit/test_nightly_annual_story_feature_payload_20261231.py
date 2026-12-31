"""Unit tests for the annual-report photo presentation payload.

`_feature_payload` turns a stored photo into the object the annual report
renders on the highlight wall, and `_wall_row_to_photo` turns the lightweight
wall query rows into the photo dicts that payload builder expects. Both are
pure functions over plain data, so their field mapping can be pinned down
without touching the database.
"""

from datetime import datetime

from app.db.models.photo import ImageType
from app.service import annual_story


class _FakeRenderer:
    """Minimal stand-in for `_PhotoRenderer` (no thumbnail URLs involved)."""

    def asset(self, photo):
        return {
            "src": f"/thumb/{photo['id']}",
            "width": photo.get("width") or 1200,
            "height": photo.get("height") or 900,
            "alt": photo.get("description") or "相册照片",
        }


def _photo(**kwargs):
    photo = {
        "id": "abcd1234-0000-0000-0000-000000000000",
        "width": 1600,
        "height": 1200,
        "month": 3,
        "hour": 9,
        "minute": 5,
        "dateDot": "2026.03.05",
        "dateFull": "2026.03.05 / 09:05:00",
        "dateShort": "03.05",
        "tags": ["海边", "美食", "旅行"],
        "model": "Canon EOS",
        "city": "杭州市",
        "description": "海边的早晨",
        "narrative": "海边日出",
        "shootingParams": {},
    }
    photo.update(kwargs)
    return photo


def _row(*args):
    """Build a wall query row: (id, time, w, h, city, desc, narrative, tags, quality, memory, image_type)."""
    return list(args)


def test_feature_payload_builds_the_exif_chips_from_shooting_params():
    photo = _photo(shootingParams={
        "focal_length_35mm": 50,
        "f_number": 1.8,
        "exposure_time": 0.005,
        "iso": 400,
    })
    payload = annual_story._feature_payload(photo, _FakeRenderer(), 1200)

    assert payload["exif"] == ["50mm", "f/1.8", "1/200s", "ISO 400"]


def test_feature_payload_formats_long_exposures_without_the_reciprocal():
    photo = _photo(shootingParams={"exposure_time": 2.5})
    payload = annual_story._feature_payload(photo, _FakeRenderer(), 10)

    assert payload["exif"] == ["2.5s"]


def test_feature_payload_drops_unparsable_exif_values_instead_of_failing():
    photo = _photo(shootingParams={
        "focal_length_35mm": "abc",
        "f_number": "x",
        "exposure_time": 0,
        "iso": None,
    })
    payload = annual_story._feature_payload(photo, _FakeRenderer(), 10)

    # Every chip was skipped, so the payload falls back to size + aspect.
    assert payload["exif"] == ["1600×1200", "1.3:1"]


def test_feature_payload_falls_back_to_the_size_when_shooting_params_is_not_a_mapping():
    photo = _photo(shootingParams=["50mm"])
    payload = annual_story._feature_payload(photo, _FakeRenderer(), 10)

    assert payload["exif"] == ["1600×1200", "1.3:1"]


def test_feature_payload_labels_the_aspect_ratio_by_orientation():
    wide = annual_story._feature_payload(_photo(width=1600, height=900), _FakeRenderer(), 10)
    assert wide["exif"] == ["1600×900", "1.8:1"]

    portrait = annual_story._feature_payload(_photo(width=900, height=1600), _FakeRenderer(), 10)
    assert portrait["exif"] == ["900×1600", "1:1.8"]

    square = annual_story._feature_payload(_photo(width=1200, height=1100), _FakeRenderer(), 10)
    assert square["exif"] == ["1200×1100", "1:1"]


def test_feature_payload_escapes_the_title_for_html_output():
    photo = _photo(narrative="", description="A&B<C")
    payload = annual_story._feature_payload(photo, _FakeRenderer(), 10)

    assert payload["title"] == "A&B<C"
    assert payload["titleHtml"] == "A&amp;B&lt;C"


def test_feature_payload_fills_the_captions_and_the_footer():
    photo = _photo()
    payload = annual_story._feature_payload(photo, _FakeRenderer(), 1234)

    assert payload["code"] == "FRAME ABCD"
    assert payload["captionLeft"] == "Canon EOS · 1600 × 1200"
    assert payload["captionRight"] == "杭州"
    assert payload["dateLine"] == "2026.03.05 / 09:05 / 杭州"
    assert payload["desc"] == "海边日出"
    assert payload["note"] == "海边、美食、旅行"
    assert any("1,234" in line for line in payload["foot"])


def test_feature_payload_omits_the_parts_that_are_not_known():
    photo = _photo(model="", city="", narrative="", description="")
    payload = annual_story._feature_payload(photo, _FakeRenderer(), 10)

    assert payload["captionLeft"] == "1600 × 1200"
    assert payload["captionRight"] == ""
    assert payload["dateLine"] == "2026.03.05 / 09:05"
    assert payload["desc"] == ""


def test_wall_row_to_photo_maps_every_column_of_the_wall_query():
    row = _row(
        "photo-1",
        datetime(2026, 3, 5, 14, 7, 9),
        1600,
        900,
        " 杭州市 ",
        " 一段描述 ",
        " 一段旁白 ",
        '["海边", "海边", " 美食 ", "", {"a": 1}, ["x"], "旅行"]',
        0.8,
        0.4,
        ImageType.CAMERA,
        0.12,
        0.34,
    )
    photo = annual_story._wall_row_to_photo(row, datetime(2026, 1, 1))

    assert photo["id"] == "photo-1"
    assert (photo["year"], photo["month"], photo["day"]) == (2026, 3, 5)
    assert (photo["hour"], photo["minute"], photo["second"]) == (14, 7, 9)
    assert photo["dateKey"] == "2026-03-05"
    assert photo["dateShort"] == "03.05"
    assert photo["dateDot"] == "2026.03.05"
    assert photo["dateFull"] == "2026.03.05 / 14:07:09"
    assert photo["fileType"] == "image"
    assert photo["isScreenshot"] is False
    assert photo["camera"] is True
    assert (photo["width"], photo["height"]) == (1600, 900)
    assert photo["city"] == "杭州市"
    assert photo["description"] == "一段描述"
    assert photo["narrative"] == "一段旁白"
    assert photo["pass_prob"] == 0.12
    assert photo["reject_prob"] == 0.34
    assert photo["quality"] == 0.8
    assert photo["memory"] == 0.4
    assert photo["tags"] == ["海边", "美食", "旅行"]


def test_wall_row_to_photo_falls_back_to_the_wall_start_when_the_time_is_missing():
    row = _row("photo-2", None, 0, 0, None, None, None, None, None, None, None)
    photo = annual_story._wall_row_to_photo(row, datetime(2026, 1, 1))

    assert (photo["year"], photo["month"], photo["day"]) == (2026, 1, 1)
    assert photo["dateKey"] == "2026-01-01"
    assert (photo["width"], photo["height"]) == (0, 0)
    assert photo["quality"] == 0.0
    assert photo["memory"] == 0.0
    assert photo["pass_prob"] is None
    assert photo["reject_prob"] is None
    assert photo["tags"] == []


def test_wall_row_to_photo_ignores_unparsable_tag_json():
    row = _row("photo-3", datetime(2026, 3, 5, 14, 7, 9), 800, 600, "", "", "", "not-json", 0, 0, ImageType.OTHER)
    photo = annual_story._wall_row_to_photo(row, datetime(2026, 1, 1))

    assert photo["tags"] == []
    assert photo["camera"] is False
