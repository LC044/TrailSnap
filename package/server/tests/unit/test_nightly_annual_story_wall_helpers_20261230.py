"""Unit tests for the annual-report wall-card presentation helpers.

`annual_story` picks the photos that end up on the annual wall and on the
highlights page. The helpers below decide how a photo is bucketed, labelled
and described, and every one of them is a pure function over plain dicts, so
their rules can be pinned down without a database.
"""

from app.service import annual_story


def _photo(**kwargs):
    """A photo dict shaped like the ones `_load_photos` builds."""
    photo = {
        "tags": [],
        "description": "",
        "narrative": "",
        "city": "",
        "month": 1,
    }
    photo.update(kwargs)
    return photo


def test_wall_family_buckets_the_card_by_its_dominant_subject():
    assert annual_story._wall_family(_photo(tags=["猫咪", "美食"])) == "life"
    assert annual_story._wall_family(_photo(tags=["烤串"])) == "food"
    assert annual_story._wall_family(_photo(tags=["家庭聚会"])) == "people"
    assert annual_story._wall_family(_photo(tags=["随手拍"])) == "other"


def test_wall_family_keeps_moonlit_nights_away_from_the_scene_bucket():
    moonlit = _photo(tags=["夜景"], description="月夜下的江边")
    assert annual_story._wall_family(moonlit) == "moon"

    travelled = _photo(tags=["夜景", "旅行"], description="月夜下的江边")
    assert annual_story._wall_family(travelled) == "scene"


def test_wall_ratio_groups_photos_into_four_aspect_buckets():
    assert annual_story._wall_ratio(1600, 900) == "wide"
    assert annual_story._wall_ratio(1200, 1000) == "square"
    assert annual_story._wall_ratio(800, 1000) == "portrait"
    assert annual_story._wall_ratio(500, 900) == "tall"


def test_wall_ratio_falls_back_to_the_default_aspect_for_broken_sizes():
    assert annual_story._wall_ratio(0, 0) == "wide"
    assert annual_story._wall_ratio(1200, 0) == "wide"


def test_distinct_tags_drops_empty_and_overlapping_labels():
    assert annual_story._distinct_tags(["海边", "海", "沙滩", "旅行", "美食"]) == [
        "海边",
        "沙滩",
        "旅行",
    ]
    assert annual_story._distinct_tags(["海边", "", "  "]) == ["海边"]
    assert annual_story._distinct_tags(["海边", "沙滩"], limit=1) == ["海边"]


def test_short_desc_collapses_whitespace_and_truncates_with_an_ellipsis():
    assert annual_story._short_desc("海   边\n日出") == "海 边 日出"
    assert annual_story._short_desc("a" * 50) == "a" * 42 + "…"
    assert annual_story._short_desc("短描述") == "短描述"


def test_meaningful_clauses_skips_the_lead_in_of_a_generated_sentence():
    assert annual_story._meaningful_clauses("看到海边。真的很好！") == ["真的很好"]
    assert annual_story._meaningful_clauses("海边") == ["海边"]


def test_wall_label_prefers_the_narrative_and_falls_back_to_the_city():
    assert annual_story._wall_label(_photo(narrative="海边日出的早晨。")) == "海边日出的早晨"
    assert annual_story._wall_label(_photo(narrative="看到海边。真的很好！")) == "真的很好"
    assert annual_story._wall_label(_photo(city="杭州市", tags=["旅行"])) == "杭州的一帧"
    assert annual_story._wall_label(_photo(tags=["旅行"])) == "旅行的一帧"
    assert annual_story._wall_label(_photo()) == "日常的一帧"


def test_highlight_subject_falls_back_from_specific_animals_to_the_bucket():
    assert annual_story._highlight_subject(_photo(tags=["熊猫"])) == "wildlife"
    assert annual_story._highlight_subject(_photo(tags=["猫咪"])) == "pet"
    assert annual_story._highlight_subject(_photo(tags=["孩子"])) == "people"
    assert annual_story._highlight_subject(_photo(tags=["月亮"])) == "moon"
    assert annual_story._highlight_subject(_photo(tags=["海边"])) == "scene"
    assert annual_story._highlight_subject(_photo(tags=["随手拍"])) == "other"


def test_is_visual_twin_only_flags_near_identical_frames():
    same = {"bits": 0, "rgb": (10, 10, 10)}
    assert annual_story._is_visual_twin(_photo(), same, {"bits": 0, "rgb": (10, 10, 10)}) is True

    near = {"bits": 0b1111111111111111, "rgb": (10, 10, 10)}
    assert annual_story._is_visual_twin(_photo(), same, near) is True

    different_colour = {"bits": 0b1111111111111111, "rgb": (250, 250, 250)}
    assert annual_story._is_visual_twin(_photo(), same, different_colour) is False

    far = {"bits": 0b11111111111111111111111111111, "rgb": (10, 10, 10)}
    assert annual_story._is_visual_twin(_photo(), same, far) is False

    assert annual_story._is_visual_twin(_photo(), None, same) is False



